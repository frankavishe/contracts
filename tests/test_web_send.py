"""Dashboard send / replied routes (contracts/http.md, spec 006). FakeSender only."""

import re
import smtplib

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from friction.models import LeadReview, OutreachMessage, Run
from friction.review.service import save_draft, set_review
from friction.scoring.service import run_scoring

from .fakes import FakeSender, smtp_settings
from .test_scoring import seed
from .test_web import EVIL, SAME, read_csv

TO = "owner@slow.co.tz"


@pytest.fixture
def sender():
    return FakeSender()


def make_client(engine, settings, sender):
    from friction.web.app import create_app
    return TestClient(create_app(engine, settings, sender=sender), follow_redirects=False)


@pytest.fixture
def client(engine, tmp_path, sender):
    return make_client(engine, smtp_settings(tmp_path), sender)


@pytest.fixture
def lead(engine):
    cid = seed(engine, "Slow", [("slow_mobile", 8), ("no_whatsapp", 5)])
    run_scoring(engine)
    with Session(engine) as s:
        set_review(s, cid, "to_contact", "call Monday")
    return cid


def form_values(html: str) -> dict:
    return dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', html))


def preview(client, cid, to=TO, subject=""):
    return client.get(f"/leads/{cid}/send", params={"to": to, "subject": subject})


def confirm(client, cid, headers=SAME, **overrides):
    page = preview(client, cid)
    assert page.status_code == 200, page.text
    data = form_values(page.text) | overrides
    return client.post(f"/leads/{cid}/send", data=data, headers=headers)


def status(engine, cid):
    with Session(engine) as s:
        return s.exec(select(LeadReview).where(LeadReview.company_id == cid)).one().status


def stored(engine):
    with Session(engine) as s:
        return s.exec(select(OutreachMessage)).all()


# --- US1 --------------------------------------------------------------------------------------

def test_lead_page_send_form(client, lead):
    html = client.get(f"/leads/{lead}").text
    assert f'action="/leads/{lead}/send"' in html and "A quick note about Slow" in html
    assert "Nothing is sent from here" not in html
    assert "<fieldset disabled" not in html.replace(" >", ">")


def test_preview_shows_message_and_has_no_side_effects(client, engine, lead, sender):
    page = preview(client, lead)
    assert page.status_code == 200
    html = page.text
    assert TO in html and "Me &lt;me@example.com&gt;" in html
    assert "A quick note about Slow" in html and "no thanks" in html
    assert "Nothing has been sent yet" in html and 'name="again"' not in html
    assert sender.sent == [] and stored(engine) == []
    with Session(engine) as s:
        assert [r for r in s.exec(select(Run)).all() if r.stage == "send"] == []


def test_confirm_sends_previewed_message(client, engine, lead, sender):
    body_html = preview(client, lead).text
    r = confirm(client, lead)
    assert r.status_code == 303 and r.headers["location"] == f"/leads/{lead}?sent=1"
    [mail] = sender.sent
    body = mail.get_content()
    assert body.splitlines()[0] in body_html and "no thanks" in body
    assert status(engine, lead) == "contacted"
    page = client.get(f"/leads/{lead}?sent=1").text
    assert "Email sent" in page and TO in page and "Mark replied" in page


def test_wrong_status_refused(client, engine, sender):
    cid = seed(engine, "New", [("no_whatsapp", 5)])
    run_scoring(engine)
    html = client.get(f"/leads/{cid}").text
    assert "Mark the lead" in html and "<fieldset disabled" in html
    assert preview(client, cid).status_code == 409
    r = client.post(f"/leads/{cid}/send", data={"to": TO, "digest": "x"}, headers=SAME)
    assert r.status_code == 409 and sender.sent == []


def test_not_configured(engine, tmp_path, lead, sender):
    settings = smtp_settings(tmp_path, SMTP_HOST="", SMTP_USER="me", SMTP_PASSWORD="hunter2",
                             SMTP_SECURITY="starttls")
    c = make_client(engine, settings, sender)
    html = c.get(f"/leads/{lead}").text
    assert "Sending is not configured" in html and "SMTP_HOST" in html
    assert "hunter2" not in html and "<fieldset disabled" in html
    r = c.post(f"/leads/{lead}/send", data={"to": TO, "digest": "x"}, headers=SAME)
    assert r.status_code == 400 and "hunter2" not in r.text and sender.sent == []


def test_cross_origin_refused(client, engine, lead, sender):
    r = confirm(client, lead, headers=EVIL)
    assert r.status_code == 403 and sender.sent == [] and stored(engine) == []


def test_tampered_digest_and_changed_draft_refused(client, engine, lead, sender):
    assert confirm(client, lead, digest="0" * 64).status_code == 409
    data = form_values(preview(client, lead).text)
    with Session(engine) as s:
        save_draft(s, lead, "Edited in another tab")
    r = client.post(f"/leads/{lead}/send", data=data, headers=SAME)
    assert r.status_code == 409 and "changed" in r.text
    assert sender.sent == [] and stored(engine) == []


def test_tampered_body_cannot_be_injected(client, lead, sender):
    confirm(client, lead, body="Buy crypto now")
    assert "Buy crypto" not in sender.sent[0].get_content()


def test_unknown_lead(client):
    assert preview(client, 9999).status_code == 404
    assert client.post("/leads/9999/send", data={"to": TO}, headers=SAME).status_code == 404
    assert client.post("/leads/9999/replied", headers=SAME).status_code == 404


def test_invalid_recipient(client, lead, sender):
    r = preview(client, lead, to="a@b.com, c@d.com")
    assert r.status_code == 400 and "exactly one" in r.text and sender.sent == []


# --- US2 --------------------------------------------------------------------------------------

def test_failure_shown_status_kept(engine, tmp_path, lead):
    failing = FakeSender(fail=smtplib.SMTPRecipientsRefused({TO: (550, b"no such user")}))
    c = make_client(engine, smtp_settings(tmp_path), failing)
    r = confirm(c, lead)
    assert r.headers["location"] == f"/leads/{lead}?failed=1"
    assert status(engine, lead) == "to_contact"
    html = c.get(r.headers["location"]).text
    assert "Sending failed: SMTPRecipientsRefused" in html
    assert f'value="{TO}"' in html  # prefilled from the last attempt
    [m] = stored(engine)
    assert m.status == "failed"


def test_send_again_required(client, engine, lead, sender):
    confirm(client, lead)
    with Session(engine) as s:
        set_review(s, lead, "to_contact")
    page = preview(client, lead).text
    assert "already emailed" in page and 'name="again"' in page
    r = client.post(f"/leads/{lead}/send", data=form_values(page), headers=SAME)
    assert r.status_code == 409 and len(sender.sent) == 1
    r = client.post(f"/leads/{lead}/send", data=form_values(page) | {"again": "1"},
                    headers=SAME)
    assert r.status_code == 303 and len(sender.sent) == 2
    html = client.get(f"/leads/{lead}").text
    assert html.count("<td>sent") == 2


def test_double_submit_sends_once(client, lead, sender):
    data = form_values(preview(client, lead).text)
    first = client.post(f"/leads/{lead}/send", data=data, headers=SAME)
    second = client.post(f"/leads/{lead}/send", data=data, headers=SAME)
    assert (first.status_code, second.status_code) == (303, 409)
    assert len(sender.sent) == 1


def test_daily_cap_on_page(engine, tmp_path, lead, sender):
    other = seed(engine, "Other", [("no_whatsapp", 5)])
    run_scoring(engine)
    with Session(engine) as s:
        set_review(s, other, "to_contact")
    c = make_client(engine, smtp_settings(tmp_path, FRICTION_SEND_DAILY_CAP=1), sender)
    confirm(c, lead)
    html = c.get(f"/leads/{other}").text
    assert "Daily limit of 1" in html and "<fieldset disabled" in html
    assert preview(c, other).status_code == 429 and len(sender.sent) == 1


# --- US3 --------------------------------------------------------------------------------------

def test_mark_replied_flow_and_filters(client, engine, lead):
    rejected = seed(engine, "Rejected", [("no_whatsapp", 5)])
    contacted = seed(engine, "Contacted", [("no_whatsapp", 5)])
    run_scoring(engine)
    with Session(engine) as s:
        set_review(s, rejected, "rejected")
        set_review(s, contacted, "contacted")
    assert client.post(f"/leads/{lead}/replied", headers=SAME).status_code == 409
    confirm(client, lead)
    assert client.post(f"/leads/{lead}/replied", headers=EVIL).status_code == 403
    assert status(engine, lead) == "contacted"
    r = client.post(f"/leads/{lead}/replied", headers=SAME)
    assert r.status_code == 303 and status(engine, lead) == "replied"
    html = client.get("/?status=replied").text
    assert ">Slow</a>" in html and ">Contacted</a>" not in html
    exported = {row["name"]: row["status"] for row in read_csv(client.get("/export.csv").content)}
    assert exported == {"Slow": "replied", "Contacted": "contacted"}


# --- 007: contact emails ----------------------------------------------------------------------

def add_emails(engine, cid, rows):
    """rows: (address, method, source_url) in rank order."""
    from friction.audit.emails import EmailHit, sync_emails
    from friction.models import Audit
    with Session(engine) as s:
        audit = Audit(company_id=cid)
        s.add(audit)
        s.flush()
        sync_emails(s, cid, audit.id, [EmailHit(*r) for r in rows])
        s.commit()


def to_value(html: str) -> str:
    return re.search(r'<input type="email" name="to" value="([^"]*)"', html).group(1)


def test_lead_page_lists_found_emails_in_rank_order(client, engine, lead):
    add_emails(engine, lead, [("info@slow.co.tz", "mailto", "https://slow.co.tz/"),
                              ("owner@gmail.com", "text", "javascript:alert(1)")])
    html = client.get(f"/leads/{lead}").text
    assert "Contact emails" in html
    assert html.index("info@slow.co.tz") < html.index("owner@gmail.com")
    assert ('<a href="https://slow.co.tz/" rel="noreferrer noopener" target="_blank">'
            in html)
    assert 'href="javascript:' not in html and "javascript:alert(1)" in html
    assert to_value(html) == "info@slow.co.tz"  # prefilled with the best email


def test_lead_page_without_found_emails(client, lead):
    html = client.get(f"/leads/{lead}").text
    assert "None found on the website. Run an audit to look again." in html
    assert to_value(html) == ""


def test_last_recipient_wins_over_found_email(client, engine, lead):
    add_emails(engine, lead, [("info@slow.co.tz", "mailto", "https://slow.co.tz/")])
    assert confirm(client, lead).status_code == 303
    assert to_value(client.get(f"/leads/{lead}").text) == TO


# --- Phase 8: suppression list ------------------------------------------------------------------

def test_suppressed_recipient_refused_on_preview_and_confirm(client, engine, lead, sender):
    from friction.outreach.suppression import add_suppression

    page = preview(client, lead)
    data = form_values(page.text)
    with Session(engine) as s:
        add_suppression(s, "slow.co.tz", "bounce")
    refused = preview(client, lead)
    assert refused.status_code == 409 and "is on the suppression list" in refused.text
    r = client.post(f"/leads/{lead}/send", data=data, headers=SAME)
    assert r.status_code == 409 and "domain slow.co.tz, bounce" in r.text
    assert sender.sent == [] and stored(engine) == []
