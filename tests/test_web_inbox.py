"""Dashboard inbox: lead section, "Reply received" notice, /inbox routes (spec 009)."""

import re
from datetime import UTC, datetime

from sqlmodel import Session, select

from friction.inbox.mailbox import MailboxError
from friction.inbox.service import check_inbox
from friction.models import InboxMessage, Run
from friction.review.service import set_review

from .fakes import FakeMailbox, FakeSender, imap_settings, load_eml
from .test_inbox import add_send, seed_sends
from .test_web import EVIL, SAME


def make_client(engine, settings, mailbox):
    from fastapi.testclient import TestClient

    from friction.web.app import create_app
    return TestClient(create_app(engine, settings, sender=FakeSender(), mailbox=mailbox),
                      follow_redirects=False)


def box(*names, **kwargs):
    return FakeMailbox([load_eml(n) for n in names], **kwargs)


def text(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def rows(engine, model):
    with Session(engine) as s:
        return s.exec(select(model)).all()


# --- lead page (US3) ---------------------------------------------------------------------------

def test_lead_page_inbox_section_and_notice(engine, tmp_path):
    leads = seed_sends(engine)
    settings = imap_settings(tmp_path)
    check_inbox(engine, box("reply_ordinary.eml", "auto_reply.eml", "optout_reply.eml"),
                settings)
    client = make_client(engine, settings, box())
    page = client.get(f"/leads/{leads['spa']}").text
    body = text(page)
    assert "Inbox" in body and "Call me Tuesday." in body
    assert "auto_reply" in body and "opt_out" in body and "owner@spa.co.tz" in body
    assert body.index("Message history") < body.index("Call me Tuesday.")
    notice = "Reply received 2026-12-08 10:00 UTC from owner@spa.co.tz."
    assert notice in body
    assert body.index(notice) < body.index("Mark replied")
    empty = text(client.get(f"/leads/{leads['clinic']}").text)
    assert "No inbox messages for this lead." in empty and "Reply received" not in empty


def test_no_notice_when_replied_or_reply_older_than_last_send(engine, tmp_path):
    leads = seed_sends(engine)
    settings = imap_settings(tmp_path)
    check_inbox(engine, box("reply_ordinary.eml"), settings)
    client = make_client(engine, settings, box())
    with Session(engine) as s:
        set_review(s, leads["spa"], "replied")
    assert "Reply received" not in client.get(f"/leads/{leads['spa']}").text
    with Session(engine) as s:
        set_review(s, leads["spa"], "contacted")
    assert "Reply received" in client.get(f"/leads/{leads['spa']}").text
    add_send(engine, leads["spa"], "owner@spa.co.tz", "<sent-9@example.com>",
             datetime(2026, 12, 9, tzinfo=UTC))
    assert "Reply received" not in client.get(f"/leads/{leads['spa']}").text


# --- /inbox (US4) ------------------------------------------------------------------------------

NAMES = ("dsn_hard.eml", "optout_reply.eml", "reply_ordinary.eml", "newsletter.eml")


def test_check_redirects_and_shows_counts(engine, tmp_path):
    leads = seed_sends(engine)
    client = make_client(engine, imap_settings(tmp_path), box(*NAMES))
    response = client.post("/inbox/check", headers=SAME)
    assert response.status_code == 303
    assert response.headers["location"] == "/inbox?run=1"
    body = text(client.get("/inbox?run=1").text)
    assert "Inbox checked (run #1): 4 read, 0 already processed." in body
    assert ("bounces 1, soft bounces 0, opt-outs 1, auto-replies 0, replies 1, unmatched 1"
            in body)
    assert "suppressed 2 new, 0 already suppressed" in body
    assert f"Suppressed owner@spa.co.tz (opt_out, lead #{leads['spa']})." in body
    page = client.get("/inbox").text
    assert f'href="/leads/{leads["spa"]}">Spa</a>' in page
    assert f'href="/leads/{leads["clinic"]}">Clinic</a>' in page
    assert "news@shop.example" not in page and "Inbox checked" not in page
    again = client.post("/inbox/check", headers=SAME)
    assert again.headers["location"] == "/inbox?run=2"
    assert "4 read, 4 already processed." in text(client.get("/inbox?run=2").text)


def test_page_counts_match_cli_wording(engine, tmp_path):
    from friction.inbox.service import summary_lines

    seed_sends(engine)
    summary = check_inbox(engine, box(*NAMES), imap_settings(tmp_path))
    body = text(make_client(engine, imap_settings(tmp_path), box())
                .get(f"/inbox?run={summary.run_id}").text)
    for line in summary_lines(summary):
        assert " ".join(line.split()) in body


def test_check_not_configured(engine, tmp_path):
    seed_sends(engine)
    mailbox = box(*NAMES)
    client = make_client(engine, imap_settings(tmp_path, IMAP_USER=""), mailbox)
    page = client.get("/inbox").text
    assert "Inbox not configured: missing IMAP_USER" in page and "Check inbox" in page
    response = client.post("/inbox/check", headers=SAME)
    assert response.status_code == 400
    assert "Inbox not configured: missing IMAP_USER." in response.text
    assert mailbox.calls == [] and rows(engine, InboxMessage) == [] and rows(engine, Run) == []


def test_check_nothing_sent(engine, tmp_path):
    response = make_client(engine, imap_settings(tmp_path), box(*NAMES)).post(
        "/inbox/check", headers=SAME)
    assert response.status_code == 200
    assert "No outreach sent yet; nothing to match." in response.text
    assert rows(engine, Run) == []


def test_check_failure_shows_scrubbed_error(engine, tmp_path):
    seed_sends(engine)
    mailbox = box(*NAMES, fail=MailboxError("LOGIN failed s3cret-imap"), fail_after=1)
    client = make_client(engine, imap_settings(tmp_path), mailbox)
    response = client.post("/inbox/check", headers=SAME)
    assert response.status_code == 303
    page = client.get(response.headers["location"]).text
    assert "Inbox check failed: LOGIN failed ***" in page and "s3cret-imap" not in page
    assert len(rows(engine, InboxMessage)) == 1


def test_cross_origin_check_refused(engine, tmp_path):
    seed_sends(engine)
    mailbox = box(*NAMES)
    response = make_client(engine, imap_settings(tmp_path), mailbox).post(
        "/inbox/check", headers=EVIL)
    assert response.status_code == 403
    assert mailbox.calls == [] and rows(engine, Run) == [] and rows(engine, InboxMessage) == []


def test_empty_page_unknown_run_and_nav_link(engine, tmp_path):
    client = make_client(engine, imap_settings(tmp_path), box())
    page = client.get("/inbox?run=42")
    assert page.status_code == 200
    assert "No inbox messages recorded yet." in page.text and "Inbox checked" not in page.text
    assert '<a href="/inbox">Inbox</a>' in client.get("/").text
