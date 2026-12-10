import pytest
from sqlmodel import Session, select
from typer.testing import CliRunner

from friction import cli
from friction.discovery.places import Page, PlaceResult, PlacesClient

runner = CliRunner()


def _env(monkeypatch, tmp_path, key="KEY"):
    monkeypatch.chdir(tmp_path)  # keep away from a real .env
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.setenv("FRICTION_DB", str(tmp_path / "cli.db"))
    if key is None:
        monkeypatch.delenv("GOOGLE_PLACES_API_KEY", raising=False)
    else:
        monkeypatch.setenv("GOOGLE_PLACES_API_KEY", key)


def test_missing_key_exits_2(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, key=None)
    result = runner.invoke(cli.app, ["discover", "clinic", "-l", "Dar es Salaam"])
    assert result.exit_code == 2
    assert "GOOGLE_PLACES_API_KEY" in result.output


def test_discover_then_leads(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)

    def fake_iter_pages(self, keyword, location, *, limit, region):
        yield Page(results=[
            PlaceResult(place_id="A", name="Small Clinic", review_count=3),
            PlaceResult(place_id="B", name="Big Clinic", review_count=900, website="https://b.x"),
            PlaceResult(place_id="C", name="Closed Clinic", review_count=50,
                        business_status="CLOSED_PERMANENTLY"),
        ], invalid=1)

    monkeypatch.setattr(PlacesClient, "iter_pages", fake_iter_pages)
    result = runner.invoke(cli.app, ["discover", "clinic", "-l", "Dar es Salaam", "-n", "5"])
    assert result.exit_code == 0, result.output
    assert "found=3 new=3 updated=0 skipped=1" in result.output

    result = runner.invoke(cli.app, ["leads"])
    assert result.exit_code == 0
    assert result.output.index("Big Clinic") < result.output.index("Small Clinic")
    assert "Closed Clinic" not in result.output
    assert "Closed Clinic" in runner.invoke(cli.app, ["leads", "--all"]).output

    result = runner.invoke(cli.app, ["runs"])
    assert "success" in result.output


def _seed(tmp_path):
    from sqlmodel import Session

    from friction.db import init_db, make_engine
    from friction.models import Company

    engine = make_engine(str(tmp_path / "cli.db"))
    init_db(engine)
    with Session(engine) as s:
        s.add(Company(place_id="A", name="No Site Clinic", review_count=10))
        s.add(Company(place_id="B", name="Old Clinic", review_count=5,
                      website="https://old.co.tz"))
        s.commit()


def _fake_web(monkeypatch):
    import httpx

    from .test_audit_service import FakeWeb

    web = FakeWeb({"old.co.tz": "site_no_viewport.html"}, psi="psi_mobile_slow.json")

    def fake_make_client(**kwargs):
        kwargs.pop("headers", None)
        return httpx.Client(transport=httpx.MockTransport(web), **kwargs)

    monkeypatch.setattr(cli, "make_client", fake_make_client)
    monkeypatch.setenv("FRICTION_MIN_INTERVAL", "0")


def test_audit_without_pagespeed_key_warns(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    monkeypatch.delenv("PAGESPEED_API_KEY", raising=False)
    _seed(tmp_path)
    _fake_web(monkeypatch)
    result = runner.invoke(cli.app, ["audit"])
    assert result.exit_code == 0, result.output
    assert "PAGESPEED_API_KEY" in result.output
    assert "audited=2 signals=2 new=2 emails=0 skipped=0" in result.output

    again = runner.invoke(cli.app, ["audit"])
    assert "Nothing to audit" in again.output

    quiet = runner.invoke(cli.app, ["audit", "--force", "--no-pagespeed"])
    assert "PAGESPEED_API_KEY" not in quiet.output
    assert "new=0" in quiet.output


def test_audit_with_pagespeed_then_signals_and_leads(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    monkeypatch.setenv("PAGESPEED_API_KEY", "PSIKEY")
    _seed(tmp_path)
    _fake_web(monkeypatch)
    result = runner.invoke(cli.app, ["audit", "-n", "5"])
    assert result.exit_code == 0, result.output
    assert "signals=3" in result.output
    assert "PSIKEY" not in result.output

    out = runner.invoke(cli.app, ["signals"]).output
    assert out.index("no_website") < out.index("slow_mobile") < out.index("no_mobile_viewport")
    assert "3 signal(s)" in out
    assert "PSIKEY" not in out

    out = runner.invoke(cli.app, ["signals", "--code", "slow_mobile"]).output
    assert "1 signal(s)" in out and "score=27" in out

    out = runner.invoke(cli.app, ["leads"]).output
    no_site_row = next(line for line in out.splitlines() if "No Site Clinic" in line)
    old_row = next(line for line in out.splitlines() if "Old Clinic" in line)
    assert " 1 " in no_site_row and " 2 " in old_row


# --- Phase 3: dom-audit / dom-audits ---------------------------------------------------------

def _fake_renderer(monkeypatch, pages):
    from contextlib import nullcontext

    from .fakes import FakeRenderer

    renderer = FakeRenderer(pages)
    monkeypatch.setattr(cli, "_make_renderer", lambda timeout: nullcontext(renderer))
    return renderer


def test_dom_audit_end_to_end(monkeypatch, tmp_path):
    from .test_dom_service import html

    _env(monkeypatch, tmp_path)
    monkeypatch.setenv("FRICTION_SCREENSHOT_DIR", str(tmp_path / "shots"))
    _seed(tmp_path)
    _fake_web(monkeypatch)
    assert runner.invoke(cli.app, ["audit", "--no-pagespeed"]).exit_code == 0

    renderer = _fake_renderer(monkeypatch, {"https://old.co.tz/": html("dom_wordpress.html")})
    result = runner.invoke(cli.app, ["dom-audit"])
    assert result.exit_code == 0, result.output
    assert "checked=1 signals=2 new=2 skipped=0" in result.output
    assert renderer.calls == ["https://old.co.tz/"]  # the no-website lead is not rendered
    assert list((tmp_path / "shots").glob("*.png"))

    result = runner.invoke(cli.app, ["dom-audits"])
    assert result.exit_code == 0
    assert "Old Clinic" in result.output and "WordPress" in result.output
    assert " no " in result.output  # WhatsApp column

    result = runner.invoke(cli.app, ["signals", "--code", "no_whatsapp"])
    assert "no_whatsapp" in result.output and "1 signal(s)" in result.output

    again = runner.invoke(cli.app, ["dom-audit"])
    assert "Nothing to check" in again.output

    # the basic audit re-run keeps the DOM signals (FR-008)
    assert runner.invoke(cli.app, ["audit", "--no-pagespeed", "--force"]).exit_code == 0
    result = runner.invoke(cli.app, ["signals", "--code", "no_online_booking"])
    assert "1 signal(s)" in result.output


def test_dom_audit_browser_missing_exits_1_without_run(monkeypatch, tmp_path):
    from sqlmodel import Session, select

    from friction.db import make_engine
    from friction.dom.render import BrowserMissing
    from friction.models import Run

    _env(monkeypatch, tmp_path)
    _seed(tmp_path)
    _fake_web(monkeypatch)

    def missing(timeout):
        raise BrowserMissing("Executable doesn't exist")

    monkeypatch.setattr(cli, "_make_renderer", missing)
    result = runner.invoke(cli.app, ["dom-audit"])
    assert result.exit_code == 1
    assert "playwright install chromium" in result.output
    with Session(make_engine(str(tmp_path / "cli.db"))) as s:
        assert s.exec(select(Run).where(Run.stage == "dom-audit")).all() == []


# --- Phase 4: score, scores, export ------------------------------------------------------------

def _seed_leads(tmp_path):
    from friction.db import init_db, make_engine

    from .test_scoring import seed

    engine = make_engine(str(tmp_path / "cli.db"))
    init_db(engine)
    seed(engine, "Slow Clinic", [("slow_mobile", 8), ("no_whatsapp", 5)])
    seed(engine, "Bare Clinic", [("no_website", 9)])
    seed(engine, "Fine Clinic")
    return engine


def test_scores_before_scoring(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    result = runner.invoke(cli.app, ["scores"])
    assert result.exit_code == 0, result.output
    assert "No scored leads. Run the audits, then 'friction score'." in result.output


def test_score_then_scores(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    _seed_leads(tmp_path)
    result = runner.invoke(cli.app, ["score"])
    assert result.exit_code == 0, result.output
    assert "scored=3 leads=2 changed=3" in result.output
    result = runner.invoke(cli.app, ["scores", "--min-score", "1"])
    assert result.exit_code == 0, result.output
    assert result.output.index("Slow Clinic") < result.output.index("Bare Clinic")
    assert "slow_mobile, no_whatsapp" in result.output
    assert "Fine Clinic" not in result.output
    assert "2 lead(s)" in result.output


def test_export_default_path_and_message(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    _seed_leads(tmp_path)
    monkeypatch.setenv("FRICTION_EXPORT_DIR", str(tmp_path / "ex"))
    result = runner.invoke(cli.app, ["export", "-n", "1"])
    assert result.exit_code == 0, result.output
    assert "Exported 1 lead(s) to" in result.output
    files = list((tmp_path / "ex").glob("leads-*.csv"))
    assert len(files) == 1
    assert "Slow Clinic" in files[0].read_text(encoding="utf-8-sig")


def test_export_nothing_and_unwritable(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    out = tmp_path / "empty.csv"
    result = runner.invoke(cli.app, ["export", "-o", str(out)])
    assert result.exit_code == 0, result.output
    assert "Exported 0 lead(s)" in result.output
    assert "No leads to export" in result.output
    (tmp_path / "adir").mkdir()
    result = runner.invoke(cli.app, ["export", "-o", str(tmp_path / "adir")])
    assert result.exit_code == 1
    assert "Could not write" in result.output


def test_dashboard_runs_uvicorn_on_localhost(monkeypatch, tmp_path):
    import uvicorn
    from fastapi import FastAPI

    _env(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: calls.append((app, kw)))
    result = runner.invoke(cli.app, ["dashboard"])
    assert result.exit_code == 0, result.output
    assert "Dashboard on http://127.0.0.1:8000" in result.output
    assert "only when you confirm" in result.output and "Warning" not in result.output
    [(served, kw)] = calls
    assert isinstance(served, FastAPI) and kw == {"host": "127.0.0.1", "port": 8000}


def test_dashboard_marks_unfinished_runs_interrupted(monkeypatch, tmp_path):
    import uvicorn
    from sqlmodel import Session

    from friction.db import init_db, make_engine
    from friction.models import Run

    _env(monkeypatch, tmp_path)
    engine = make_engine(str(tmp_path / "cli.db"))
    init_db(engine)
    with Session(engine) as s:
        s.add(Run(stage="dom-audit", status="running"))
        s.commit()
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: None)
    result = runner.invoke(cli.app, ["dashboard"])
    assert "Marked 1 unfinished run(s) as interrupted." in result.output
    assert "Marked" not in runner.invoke(cli.app, ["dashboard"]).output


def test_dashboard_warns_on_public_host(monkeypatch, tmp_path):
    import uvicorn

    _env(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: calls.append(kw))
    result = runner.invoke(cli.app, ["dashboard", "--host", "0.0.0.0", "--port", "9000"])
    assert result.exit_code == 0
    assert "no login" in result.output
    assert calls == [{"host": "0.0.0.0", "port": 9000}]
    assert runner.invoke(cli.app, ["dashboard", "--port", "0"]).exit_code == 2


# --- Phase 6: send ------------------------------------------------------------------------------

def _send_env(monkeypatch, tmp_path, **extra):
    from friction.review.service import set_review
    from friction.scoring.service import run_scoring

    from .fakes import FakeSender

    _env(monkeypatch, tmp_path)
    for k, v in {"SMTP_HOST": "localhost", "SMTP_PORT": "1025", "SMTP_SECURITY": "none",
                 "SMTP_FROM": "me@example.com", "SMTP_FROM_NAME": "Me", **extra}.items():
        monkeypatch.setenv(k, v)
    engine = _seed_leads(tmp_path)
    run_scoring(engine)
    with Session(engine) as s:
        set_review(s, 1, "to_contact")
    sender = FakeSender()
    monkeypatch.setattr(cli, "_make_sender", lambda settings: sender)
    return engine, sender


def _sends(engine):
    from friction.models import OutreachMessage

    with Session(engine) as s:
        return s.exec(select(OutreachMessage)).all()


def test_send_declined_stores_nothing(monkeypatch, tmp_path):
    engine, sender = _send_env(monkeypatch, tmp_path)
    result = runner.invoke(cli.app, ["send", "--company", "1", "--to", "a@b.co.tz"], input="n\n")
    assert result.exit_code == 0, result.output
    assert "Subject: A quick note about Slow Clinic" in result.output
    assert "no thanks" in result.output and "Not sent." in result.output
    assert sender.sent == [] and _sends(engine) == []


def test_send_yes_sends_and_records(monkeypatch, tmp_path):
    from friction.models import LeadReview

    engine, sender = _send_env(monkeypatch, tmp_path)
    result = runner.invoke(cli.app, ["send", "--company", "1", "--to", "a@b.co.tz",
                                     "--subject", "Hi", "--yes"])
    assert result.exit_code == 0, result.output
    assert "Sent to a@b.co.tz (run #" in result.output and "contacted" in result.output
    [mail] = sender.sent
    assert mail["Subject"] == "Hi"
    with Session(engine) as s:
        assert s.exec(select(LeadReview).where(LeadReview.company_id == 1)).one().status == \
            "contacted"
    assert "send" in runner.invoke(cli.app, ["runs"]).output


def test_send_refusals_exit_2(monkeypatch, tmp_path):
    engine, sender = _send_env(monkeypatch, tmp_path)
    assert runner.invoke(cli.app, ["send", "--company", "2", "--to", "a@b.co.tz",
                                   "--yes"]).exit_code == 2  # status new
    assert runner.invoke(cli.app, ["send", "--company", "1", "--to", "bad",
                                   "--yes"]).exit_code == 2
    monkeypatch.setenv("SMTP_HOST", "")
    result = runner.invoke(cli.app, ["send", "--company", "1", "--to", "a@b.co.tz", "--yes"])
    assert result.exit_code == 2 and "SMTP_HOST" in result.output
    assert sender.sent == [] and _sends(engine) == []


def test_send_failure_exit_1_hides_password(monkeypatch, tmp_path):
    import smtplib

    engine, sender = _send_env(monkeypatch, tmp_path, SMTP_SECURITY="starttls",
                               SMTP_USER="me", SMTP_PASSWORD="hunter2")
    sender.fail = smtplib.SMTPAuthenticationError(535, b"rejected hunter2")
    result = runner.invoke(cli.app, ["send", "--company", "1", "--to", "a@b.co.tz", "--yes"])
    assert result.exit_code == 1 and "Sending failed" in result.output
    assert "hunter2" not in result.output
    [m] = _sends(engine)
    assert m.status == "failed"


# --- Phase 7: contact emails --------------------------------------------------------------------

def _add_emails(engine, cid, rows):
    from friction.audit.emails import EmailHit, sync_emails
    from friction.models import Audit

    with Session(engine) as s:
        audit = Audit(company_id=cid)
        s.add(audit)
        s.flush()
        sync_emails(s, cid, audit.id, [EmailHit(*r) for r in rows])
        s.commit()


def test_emails_lists_filters_and_empty(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    engine = _seed_leads(tmp_path)
    empty = runner.invoke(cli.app, ["emails"])
    assert empty.exit_code == 0 and "No contact emails stored. Run friction audit" in empty.output

    _add_emails(engine, 1, [("info@slow.co.tz", "mailto", "https://slow.co.tz/"),
                            ("owner@gmail.com", "text", "https://slow.co.tz/contact")])
    _add_emails(engine, 2, [("hi@two.co.tz", "text", "https://two.co.tz/")])
    result = runner.invoke(cli.app, ["emails"])
    assert result.exit_code == 0, result.output
    out = result.output
    assert out.index("info@slow.co.tz") < out.index("owner@gmail.com") < out.index("hi@two.co.tz")
    assert "mailto" in out and "3 email(s)" in out

    only = runner.invoke(cli.app, ["emails", "--company", "2"]).output
    assert "hi@two.co.tz" in only and "info@slow.co.tz" not in only
    assert "1 email(s)" in runner.invoke(cli.app, ["emails", "-n", "1"]).output


def test_send_without_to_uses_found_email(monkeypatch, tmp_path):
    engine, sender = _send_env(monkeypatch, tmp_path)
    _add_emails(engine, 1, [("info@slow.co.tz", "mailto", "https://slow.co.tz/")])

    declined = runner.invoke(cli.app, ["send", "--company", "1"], input="n\n")
    assert declined.exit_code == 0, declined.output
    assert "To address found on https://slow.co.tz/ (mailto)." in declined.output
    assert "To:      info@slow.co.tz" in declined.output
    assert sender.sent == [] and _sends(engine) == []

    result = runner.invoke(cli.app, ["send", "--company", "1", "--yes"])
    assert result.exit_code == 0, result.output
    assert "Sent to info@slow.co.tz" in result.output
    assert sender.sent[0]["To"] == "info@slow.co.tz"


def test_send_to_overrides_found_email(monkeypatch, tmp_path):
    engine, _ = _send_env(monkeypatch, tmp_path)
    _add_emails(engine, 1, [("info@slow.co.tz", "mailto", "https://slow.co.tz/")])
    result = runner.invoke(cli.app, ["send", "--company", "1", "--to", "a@b.co.tz", "--yes"])
    assert result.exit_code == 0, result.output
    assert "To address found" not in result.output and "Sent to a@b.co.tz" in result.output


def test_send_without_to_and_no_found_email_exits_2(monkeypatch, tmp_path):
    engine, sender = _send_env(monkeypatch, tmp_path)
    result = runner.invoke(cli.app, ["send", "--company", "1", "--yes"])
    assert result.exit_code == 2
    assert "No contact email found for this lead. Use --to." in result.output
    assert sender.sent == [] and _sends(engine) == []


# --- Phase 8: suppression list ------------------------------------------------------------------

def test_send_to_suppressed_exits_2(monkeypatch, tmp_path):
    from friction.outreach.suppression import add_suppression

    engine, sender = _send_env(monkeypatch, tmp_path)
    with Session(engine) as s:
        add_suppression(s, "a@b.co.tz", "opt_out")
    result = runner.invoke(cli.app, ["send", "--company", "1", "--to", "A@b.co.tz", "--yes"])
    assert result.exit_code == 2
    assert "Not sent:" in result.output and "is on the suppression list" in result.output
    assert sender.sent == [] and _sends(engine) == []


def _suppressions(engine):
    from friction.models import Suppression

    with Session(engine) as s:
        return s.exec(select(Suppression)).all()


def test_suppress_add_list_remove(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    engine = _seed_leads(tmp_path)
    assert "The suppression list is empty." in runner.invoke(cli.app, ["suppress", "list"]).output

    result = runner.invoke(cli.app, ["suppress", "add", "Info@Slow.co.tz", "--reason", "opt_out",
                                     "--note", "asked by reply", "--company", "1"])
    assert result.exit_code == 0, result.output
    assert "Suppressed address info@slow.co.tz (opt_out)." in result.output
    [entry] = _suppressions(engine)
    assert (entry.note, entry.company_id) == ("asked by reply", 1)

    result = runner.invoke(cli.app, ["suppress", "add", "spa.co.tz"])
    assert result.exit_code == 0
    assert "Suppressed domain spa.co.tz (manual)." in result.output
    assert "Every address at spa.co.tz and its subdomains is now blocked." in result.output
    assert "shared mail service" in runner.invoke(cli.app, ["suppress", "add",
                                                            "gmail.com"]).output

    again = runner.invoke(cli.app, ["suppress", "add", "info@slow.co.tz", "--reason", "bounce"])
    assert again.exit_code == 0
    assert "Already suppressed: info@slow.co.tz (opt_out, added " in again.output
    assert "Nothing changed." in again.output

    listed = runner.invoke(cli.app, ["suppress", "list"]).output
    assert listed.index("gmail.com") < listed.index("spa.co.tz") < listed.index("info@slow.co.tz")
    assert "asked by reply" in listed and "opt_out" in listed

    removed = runner.invoke(cli.app, ["suppress", "remove", "GMAIL.com"])
    assert removed.exit_code == 0 and "Removed gmail.com from the suppression list." in removed.output
    unknown = runner.invoke(cli.app, ["suppress", "remove", "gmail.com"])
    assert unknown.exit_code == 2 and "Not on the suppression list: gmail.com" in unknown.output
    assert len(_suppressions(engine)) == 2


@pytest.mark.parametrize("args, message", [
    (["www.spa.co.tz"], 'without "www."'),
    (["https://spa.co.tz/"], "not a web address"),
    (["a@b.co.tz", "--reason", "spam"], "Unknown reason"),
    (["a@b.co.tz", "--company", "99"], "Unknown lead 99"),
])
def test_suppress_add_refused(monkeypatch, tmp_path, args, message):
    _env(monkeypatch, tmp_path)
    engine = _seed_leads(tmp_path)
    result = runner.invoke(cli.app, ["suppress", "add", *args])
    assert result.exit_code == 2
    assert "Not added:" in result.output and message in result.output
    assert _suppressions(engine) == []


def test_emails_flags_suppressed(monkeypatch, tmp_path):
    from friction.outreach.suppression import add_suppression

    _env(monkeypatch, tmp_path)
    engine = _seed_leads(tmp_path)
    _add_emails(engine, 1, [("info@slow.co.tz", "mailto", "https://slow.co.tz/"),
                            ("owner@gmail.com", "text", "https://slow.co.tz/")])
    with Session(engine) as s:
        add_suppression(s, "info@slow.co.tz", "bounce")
    out = runner.invoke(cli.app, ["emails"]).output
    assert "suppressed" in out
    [info_line] = [line for line in out.splitlines() if "info@slow.co.tz" in line]
    [owner_line] = [line for line in out.splitlines() if "owner@gmail.com" in line]
    assert "bounce" in info_line and "bounce" not in owner_line


def test_send_without_to_skips_suppressed(monkeypatch, tmp_path):
    from friction.outreach.suppression import add_suppression

    engine, sender = _send_env(monkeypatch, tmp_path)
    _add_emails(engine, 1, [("info@slow.co.tz", "mailto", "https://slow.co.tz/"),
                            ("owner@gmail.com", "text", "https://slow.co.tz/contact")])
    with Session(engine) as s:
        add_suppression(s, "info@slow.co.tz", "opt_out")
    result = runner.invoke(cli.app, ["send", "--company", "1", "--yes"])
    assert result.exit_code == 0, result.output
    assert "To address found on https://slow.co.tz/contact (text)." in result.output
    assert sender.sent[0]["To"] == "owner@gmail.com"


def test_send_without_to_all_suppressed_exits_2(monkeypatch, tmp_path):
    from friction.outreach.suppression import add_suppression

    engine, sender = _send_env(monkeypatch, tmp_path)
    _add_emails(engine, 1, [("info@slow.co.tz", "mailto", "https://slow.co.tz/")])
    with Session(engine) as s:
        add_suppression(s, "slow.co.tz", "manual")
    result = runner.invoke(cli.app, ["send", "--company", "1", "--yes"])
    assert result.exit_code == 2
    assert ("Not sent: Every contact email found for this lead is suppressed. Use --to."
            in result.output)
    assert sender.sent == [] and _sends(engine) == []


# --- Phase 9: inbox intake ----------------------------------------------------------------------

def _inbox_env(monkeypatch, tmp_path, names=(), seed=True, **mailbox_kwargs):
    from friction.db import init_db, make_engine

    from .fakes import FakeMailbox, load_eml
    from .test_inbox import seed_sends

    _env(monkeypatch, tmp_path)
    for k, v in {"IMAP_HOST": "localhost", "IMAP_USER": "me@example.com",
                 "IMAP_PASSWORD": "s3cret-imap"}.items():
        monkeypatch.setenv(k, v)
    engine = make_engine(str(tmp_path / "cli.db"))
    init_db(engine)
    leads = seed_sends(engine) if seed else {}
    box = FakeMailbox([load_eml(n) for n in names], **mailbox_kwargs)
    monkeypatch.setattr(cli, "_make_mailbox", lambda settings: box)
    return engine, leads, box


def _inbox_runs(engine):
    from friction.models import Run

    with Session(engine) as s:
        return [r for r in s.exec(select(Run)).all() if r.stage == "inbox"]


INBOX_NAMES = ("dsn_hard.eml", "optout_reply.eml", "reply_ordinary.eml", "newsletter.eml")


def test_inbox_check_prints_summary_and_suppressions(monkeypatch, tmp_path):
    _, leads, box = _inbox_env(monkeypatch, tmp_path, INBOX_NAMES)
    result = runner.invoke(cli.app, ["inbox", "check", "--limit", "10"])
    assert result.exit_code == 0, result.output
    assert box.calls[0][1] == 10
    assert "Inbox checked (run #1): 4 read, 0 already processed." in result.output
    assert ("  bounces 1, soft bounces 0, opt-outs 1, auto-replies 0, replies 1, unmatched 1"
            in result.output)
    assert "  suppressed 2 new, 0 already suppressed" in result.output
    assert f"  Suppressed info@clinic.co.tz (bounce, lead #{leads['clinic']})." in result.output
    assert f"  Suppressed owner@spa.co.tz (opt_out, lead #{leads['spa']})." in result.output
    again = runner.invoke(cli.app, ["inbox", "check"])
    assert "4 read, 4 already processed." in again.output
    assert "inbox" in runner.invoke(cli.app, ["runs"]).output


def test_inbox_check_since_option(monkeypatch, tmp_path):
    from datetime import date

    _, _, box = _inbox_env(monkeypatch, tmp_path)
    assert runner.invoke(cli.app, ["inbox", "check", "--since", "2026-11-30"]).exit_code == 0
    assert box.calls == [(date(2026, 11, 30), 500)]
    assert runner.invoke(cli.app, ["inbox", "check", "--since", "30/11/2026"]).exit_code == 2
    assert runner.invoke(cli.app, ["inbox", "check", "--limit", "0"]).exit_code == 2


def test_inbox_check_not_configured(monkeypatch, tmp_path):
    engine, _, box = _inbox_env(monkeypatch, tmp_path, INBOX_NAMES)
    monkeypatch.setenv("IMAP_HOST", "")
    monkeypatch.setenv("IMAP_PASSWORD", "")
    result = runner.invoke(cli.app, ["inbox", "check"])
    assert result.exit_code == 2
    assert "Inbox not configured: missing IMAP_HOST, IMAP_PASSWORD." in result.output
    assert box.calls == [] and _inbox_runs(engine) == []


def test_inbox_check_nothing_sent(monkeypatch, tmp_path):
    engine, _, _ = _inbox_env(monkeypatch, tmp_path, INBOX_NAMES, seed=False)
    result = runner.invoke(cli.app, ["inbox", "check"])
    assert result.exit_code == 0
    assert "No outreach sent yet; nothing to match." in result.output
    assert _inbox_runs(engine) == []


def test_inbox_check_failure_hides_password(monkeypatch, tmp_path):
    from friction.inbox.mailbox import MailboxError

    engine, _, _ = _inbox_env(monkeypatch, tmp_path, INBOX_NAMES,
                              fail=MailboxError("login failed for s3cret-imap"), fail_after=2)
    result = runner.invoke(cli.app, ["inbox", "check"])
    assert result.exit_code == 2
    assert "Inbox check failed: login failed for ***" in result.output
    assert "s3cret-imap" not in result.output
    [r] = _inbox_runs(engine)
    assert r.status == "failed" and r.found == 2


def test_inbox_list(monkeypatch, tmp_path):
    _, leads, _ = _inbox_env(monkeypatch, tmp_path, INBOX_NAMES)
    empty = runner.invoke(cli.app, ["inbox", "list"])
    assert empty.exit_code == 0 and "No inbox messages recorded." in empty.output
    runner.invoke(cli.app, ["inbox", "check"])
    result = runner.invoke(cli.app, ["inbox", "list"])
    assert result.exit_code == 0, result.output
    assert "received" in result.output and "suppressed" in result.output
    assert "owner@spa.co.tz" in result.output and "info@clinic.co.tz" in result.output
    assert "news@shop.example" not in result.output  # unmatched rows are not listed
    lines = [ln for ln in result.output.splitlines() if "2026-12-0" in ln]
    assert len(lines) == 3 and "2026-12-08 10:00" in lines[0]  # newest first
    spa = runner.invoke(cli.app, ["inbox", "list", "--company", str(leads["spa"])])
    assert "owner@spa.co.tz" in spa.output and "bounce" not in spa.output
    assert len(runner.invoke(cli.app, ["inbox", "list", "-n", "1"]).output.splitlines()) < \
        len(result.output.splitlines())
    unknown = runner.invoke(cli.app, ["inbox", "list", "--company", "999"])
    assert unknown.exit_code == 2 and "Unknown lead: 999" in unknown.output


# --- Phase 10: follow-ups ------------------------------------------------------------------------

def _follow_up_env(monkeypatch, tmp_path, days_ago=6, **extra):
    from datetime import timedelta

    from friction.models import OutreachMessage
    from friction.review.service import set_review

    utcnow = cli.utcnow
    engine, sender = _send_env(monkeypatch, tmp_path, **extra)
    with Session(engine) as s:
        set_review(s, 1, "contacted")
        s.add(OutreachMessage(company_id=1, recipient="a@slow.co.tz", subject="A quick note",
                              body="Hello", status="sent", message_id="<first@example.com>",
                              sent_at=utcnow() - timedelta(days=days_ago)))
        s.commit()
    return engine, sender


def test_follow_ups_lists_due_leads(monkeypatch, tmp_path):
    _follow_up_env(monkeypatch, tmp_path)
    result = runner.invoke(cli.app, ["follow-ups"])
    assert result.exit_code == 0, result.output
    assert "Slow Clinic" in result.output and "a@slow.co.tz" in result.output
    assert "0/1" in result.output


def test_follow_ups_empty_and_off(monkeypatch, tmp_path):
    _follow_up_env(monkeypatch, tmp_path, days_ago=1)
    assert "No leads are due for a follow-up." in runner.invoke(cli.app, ["follow-ups"]).output
    monkeypatch.setenv("FRICTION_MAX_FOLLOW_UPS", "0")
    assert "Follow-ups are turned off" in runner.invoke(cli.app, ["follow-ups"]).output


def test_follow_up_declined_stores_nothing(monkeypatch, tmp_path):
    engine, sender = _follow_up_env(monkeypatch, tmp_path)
    result = runner.invoke(cli.app, ["follow-up", "--company", "1"], input="n\n")
    assert result.exit_code == 0, result.output
    assert "Subject: Re: A quick note" in result.output
    assert "In-Reply-To: <first@example.com>" in result.output
    assert "Not sent." in result.output
    assert sender.sent == [] and len(_sends(engine)) == 1


def test_follow_up_yes_sends_threaded(monkeypatch, tmp_path):
    engine, sender = _follow_up_env(monkeypatch, tmp_path)
    result = runner.invoke(cli.app, ["follow-up", "--company", "1", "--yes"])
    assert result.exit_code == 0, result.output
    assert "Follow-up sent to a@slow.co.tz" in result.output
    [msg] = sender.sent
    assert msg["In-Reply-To"] == "<first@example.com>"
    assert [m.kind for m in _sends(engine)] == ["initial", "follow_up"]
    assert "follow_up" in runner.invoke(cli.app, ["runs"]).output
    again = runner.invoke(cli.app, ["follow-up", "--company", "1", "--yes"])
    assert again.exit_code == 2 and len(sender.sent) == 1


def test_follow_up_not_due_exit_2(monkeypatch, tmp_path):
    engine, sender = _follow_up_env(monkeypatch, tmp_path, days_ago=1)
    result = runner.invoke(cli.app, ["follow-up", "--company", "1", "--yes"])
    assert result.exit_code == 2
    assert sender.sent == [] and len(_sends(engine)) == 1


def test_follow_up_failure_exit_1(monkeypatch, tmp_path):
    import smtplib

    engine, sender = _follow_up_env(monkeypatch, tmp_path)
    sender.fail = smtplib.SMTPServerDisconnected("gone")
    result = runner.invoke(cli.app, ["follow-up", "--company", "1", "--yes"])
    assert result.exit_code == 1
    assert [m.status for m in _sends(engine)] == ["sent", "failed"]
