"""Inbox intake service: matching, suppression, idempotency, failures, the run (spec 009)."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlmodel import Session, select

from friction.inbox.mailbox import MailboxError
from friction.inbox.service import (
    InboxError,
    check_inbox,
    lead_inbox,
    reply_received,
    run_summary,
    summary_lines,
)
from friction.models import InboxMessage, LeadReview, OutreachMessage, Run, Suppression
from friction.outreach.suppression import add_suppression
from friction.review.service import set_review

from .fakes import FakeMailbox, imap_settings, load_eml
from .test_scoring import seed

FIRST_SEND = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)


@pytest.fixture
def settings():
    return imap_settings()


def add_send(engine, cid, recipient, message_id, sent_at, status="sent"):
    with Session(engine) as s:
        s.add(OutreachMessage(company_id=cid, recipient=recipient, subject="A quick note",
                              body="Hello", status=status, message_id=message_id,
                              sent_at=sent_at))
        s.commit()


@pytest.fixture
def leads(engine):
    return seed_sends(engine)


def seed_sends(engine):
    """Sends 1–3 with their Message-IDs; both leads are `contacted`."""
    clinic, spa = seed(engine, "Clinic"), seed(engine, "Spa")
    with Session(engine) as s:
        set_review(s, clinic, "contacted")
        set_review(s, spa, "contacted")
    add_send(engine, clinic, "info@clinic.co.tz", "<sent-1@example.com>", FIRST_SEND)
    add_send(engine, spa, "info@spa.co.tz", "<sent-3@example.com>",
             FIRST_SEND + timedelta(minutes=30))
    add_send(engine, spa, "owner@spa.co.tz", "<sent-2@example.com>",
             FIRST_SEND + timedelta(hours=1))
    return {"clinic": clinic, "spa": spa}


def run(engine, settings, *names, **kwargs):
    box = FakeMailbox([load_eml(n) for n in names], **kwargs.pop("box", {}))
    return check_inbox(engine, box, settings, **kwargs), box


def all_rows(engine, model):
    with Session(engine) as s:
        return s.exec(select(model).order_by(model.id)).all()


def suppressions(engine):
    return {e.value: e for e in all_rows(engine, Suppression)}


def inbox_runs(engine):
    return [r for r in all_rows(engine, Run) if r.stage == "inbox"]


# --- core (T010) -----------------------------------------------------------------------------

def test_missing_settings_refused_without_run(engine, leads):
    with pytest.raises(InboxError, match=r"^Inbox not configured: missing IMAP_HOST, "
                                         r"IMAP_PASSWORD\.$"):
        check_inbox(engine, FakeMailbox([]), imap_settings(IMAP_HOST="", IMAP_PASSWORD=""))
    assert inbox_runs(engine) == []


def test_nothing_sent_returns_without_run(engine, settings):
    box = FakeMailbox([load_eml("newsletter.eml")])
    summary = check_inbox(engine, box, settings)
    assert summary.nothing_sent and summary.run_id is None and box.calls == []
    assert inbox_runs(engine) == [] and all_rows(engine, InboxMessage) == []


def test_failed_sends_only_count_as_nothing_sent(engine, settings):
    cid = seed(engine, "Clinic")
    add_send(engine, cid, "info@clinic.co.tz", None, FIRST_SEND, status="failed")
    assert check_inbox(engine, FakeMailbox([]), settings).nothing_sent


def test_since_defaults_to_first_send_and_limit_is_passed(engine, leads, settings):
    _, box = run(engine, settings, "newsletter.eml", limit=7)
    assert box.calls == [(date(2026, 12, 7), 7)]
    _, box = run(engine, settings, since=date(2026, 1, 2))
    assert box.calls == [(date(2026, 1, 2), 500)]


def test_unmatched_newsletter_stores_minimum(engine, leads, settings):
    summary, _ = run(engine, settings, "newsletter.eml")
    assert summary.unmatched == 1 and summary.matched == 0
    row = all_rows(engine, InboxMessage)[0]
    assert row.key == "<newsletter-1@shop.example>" and row.run_id == summary.run_id
    assert row.examined_at is not None
    assert (row.company_id, row.kind, row.sender, row.subject, row.excerpt, row.received_at,
            row.outreach_message_id, row.status_code, row.suppressed) == (
        None, None, None, None, None, None, None, None, [])


ALL = ("dsn_hard.eml", "dsn_soft.eml", "bounce_text.eml", "dsn_unknown_recipient.eml",
       "optout_reply.eml", "quoted_only_no_thanks.eml", "colleague_optout.eml",
       "reply_ordinary.eml", "auto_reply.eml", "newsletter.eml", "no_message_id.eml")


def test_second_run_stores_nothing(engine, leads, settings):
    first, _ = run(engine, settings, *ALL)
    rows, entries = len(all_rows(engine, InboxMessage)), len(all_rows(engine, Suppression))
    second, _ = run(engine, settings, *ALL)
    assert first.read == second.read == len(ALL)
    assert second.already_processed == len(ALL) and second.matched == 0
    assert second.suppressed == [] and second.unmatched == 0
    assert len(all_rows(engine, InboxMessage)) == rows == len(ALL)
    assert len(all_rows(engine, Suppression)) == entries


def test_message_without_id_processed_once(engine, leads, settings):
    first, _ = run(engine, settings, "no_message_id.eml", "no_message_id.eml")
    assert first.reply == 1 and first.already_processed == 1
    row = all_rows(engine, InboxMessage)[0]
    assert row.key.startswith("sha256:") and row.company_id == leads["spa"]


def test_failure_keeps_earlier_rows_and_scrubs(engine, leads, settings):
    summary, _ = run(engine, settings, "optout_reply.eml", "reply_ordinary.eml",
                     box={"fail": MailboxError("LOGIN lost, password s3cret-imap"),
                          "fail_after": 1})
    assert summary.read == 1 and summary.opt_out == 1
    assert summary.error and "s3cret-imap" not in summary.error and "***" in summary.error
    (r,) = inbox_runs(engine)
    assert r.status == "failed" and r.error == summary.error and r.finished_at is not None
    assert len(all_rows(engine, InboxMessage)) == 1
    assert "owner@spa.co.tz" in suppressions(engine)


def test_immediate_failure_records_failed_run(engine, leads, settings):
    summary, _ = run(engine, settings, box={"fail": MailboxError("timed out")})
    assert summary.error == "timed out" and summary.read == 0
    assert inbox_runs(engine)[0].status == "failed"


def test_run_counts(engine, leads, settings):
    run(engine, settings, "reply_ordinary.eml")
    summary, _ = run(engine, settings, "reply_ordinary.eml", "dsn_hard.eml", "optout_reply.eml",
                     "newsletter.eml")
    r = inbox_runs(engine)[-1]
    assert (r.stage, r.status, r.query) == ("inbox", "success", "since:2026-12-07")
    assert (r.found, r.new, r.skipped, r.updated) == (4, 2, 1, 2)
    assert summary.read == 4 and summary.already_processed == 1 and summary.unmatched == 1
    assert run_summary_equal(engine, summary)


def run_summary_equal(engine, summary):
    with Session(engine) as s:
        return summary_lines(run_summary(s, summary.run_id)) == summary_lines(summary)


def test_run_summary_ignores_other_runs(engine, leads):
    with Session(engine) as s:
        s.add(Run(stage="send"))
        s.commit()
        assert run_summary(s, 1) is None and run_summary(s, 999) is None


# --- US1: bounces ----------------------------------------------------------------------------

def test_hard_bounce_suppresses_address(engine, leads, settings):
    summary, _ = run(engine, settings, "dsn_hard.eml", "dsn_soft.eml",
                     "dsn_unknown_recipient.eml")
    assert (summary.bounce, summary.soft_bounce, summary.unmatched) == (1, 1, 1)
    entries = suppressions(engine)
    assert list(entries) == ["info@clinic.co.tz"]
    entry = entries["info@clinic.co.tz"]
    assert entry.reason == "bounce" and entry.company_id == leads["clinic"]
    assert entry.note == "bounce 5.1.1, inbox message 2026-12-07"
    assert summary.suppressed == [("info@clinic.co.tz", "bounce", leads["clinic"])]
    hard, soft, unknown = all_rows(engine, InboxMessage)
    assert (hard.kind, hard.status_code, hard.suppressed) == ("bounce", "5.1.1",
                                                              ["info@clinic.co.tz"])
    assert hard.company_id == leads["clinic"] and hard.outreach_message_id == 1
    assert (soft.kind, soft.status_code, soft.suppressed) == ("soft_bounce", None, [])
    assert unknown.company_id is None and unknown.kind is None
    again, _ = run(engine, settings, "dsn_hard.eml", "dsn_soft.eml",
                   "dsn_unknown_recipient.eml")
    assert again.already_processed == 3 and again.suppressed == []
    assert list(suppressions(engine)) == ["info@clinic.co.tz"]


def test_soft_bounce_alone_suppresses_nothing(engine, leads, settings):
    summary, _ = run(engine, settings, "dsn_soft.eml")
    assert summary.soft_bounce == 1 and suppressions(engine) == {}


def test_already_suppressed_entry_unchanged(engine, leads, settings):
    with Session(engine) as s:
        add_suppression(s, "info@clinic.co.tz", "manual", note="asked by phone")
    summary, _ = run(engine, settings, "dsn_hard.eml")
    assert summary.bounce == 1 and summary.suppressed == [] and summary.already_suppressed == 1
    entry = suppressions(engine)["info@clinic.co.tz"]
    assert (entry.reason, entry.note, entry.company_id) == ("manual", "asked by phone", None)
    assert all_rows(engine, InboxMessage)[0].suppressed == []
    assert run_summary_equal(engine, summary)


def test_text_bounce_matched_by_failed_address(engine, leads, settings):
    summary, _ = run(engine, settings, "bounce_text.eml")
    assert summary.bounce == 1
    entry = suppressions(engine)["info@clinic.co.tz"]
    assert entry.note == "bounce 5.0.0, inbox message 2026-12-07"
    assert all_rows(engine, InboxMessage)[0].company_id == leads["clinic"]


def test_bounce_without_any_send_is_unmatched(engine, settings):
    cid = seed(engine, "Other")
    add_send(engine, cid, "someone@else.co.tz", "<other@example.com>", FIRST_SEND)
    summary, _ = run(engine, settings, "dsn_hard.eml", "bounce_text.eml")
    assert summary.unmatched == 2 and suppressions(engine) == {}


# --- US2: opt-outs ---------------------------------------------------------------------------

def test_opt_out_reply_suppresses_sender(engine, leads, settings):
    summary, _ = run(engine, settings, "optout_reply.eml")
    entry = suppressions(engine)["owner@spa.co.tz"]
    assert entry.reason == "opt_out" and entry.company_id == leads["spa"]
    assert entry.note == "opt-out reply, inbox message 2026-12-08"
    assert entry.kind == "address" and "spa.co.tz" not in suppressions(engine)
    row = all_rows(engine, InboxMessage)[0]
    assert row.kind == "opt_out" and row.suppressed == ["owner@spa.co.tz"]
    assert summary.suppressed == [("owner@spa.co.tz", "opt_out", leads["spa"])]


def test_quote_only_reply_suppresses_nothing(engine, leads, settings):
    summary, _ = run(engine, settings, "quoted_only_no_thanks.eml")
    assert summary.reply == 1 and suppressions(engine) == {}


def test_colleague_opt_out_matched_by_references(engine, leads, settings):
    summary, _ = run(engine, settings, "colleague_optout.eml")
    assert summary.opt_out == 1
    entries = suppressions(engine)
    assert set(entries) == {"manager@spa.co.tz", "info@spa.co.tz"}
    assert all(e.reason == "opt_out" and e.company_id == leads["spa"] for e in entries.values())
    row = all_rows(engine, InboxMessage)[0]
    assert row.outreach_message_id == 2 and row.suppressed == ["manager@spa.co.tz",
                                                               "info@spa.co.tz"]
    assert run_summary_equal(engine, summary)


# --- US3: replies on the lead ----------------------------------------------------------------

def statuses(engine):
    return {r.company_id: r.status for r in all_rows(engine, LeadReview)}


def test_replies_and_auto_replies_suppress_nothing_and_keep_status(engine, leads, settings):
    before = statuses(engine)
    summary, _ = run(engine, settings, *ALL)
    assert summary.reply == 3 and summary.auto_reply == 1
    assert statuses(engine) == before
    assert set(suppressions(engine)) == {"info@clinic.co.tz", "owner@spa.co.tz",
                                         "manager@spa.co.tz", "info@spa.co.tz"}


def test_lead_inbox_order_and_reply_received(engine, leads, settings):
    run(engine, settings, "reply_ordinary.eml", "auto_reply.eml", "no_message_id.eml")
    with Session(engine) as s:
        rows = lead_inbox(s, leads["spa"])
        assert [r.kind for r in rows] == ["reply", "reply", "auto_reply"]
        assert [r.received_at.hour for r in rows] == [12, 10, 7]
        assert lead_inbox(s, leads["clinic"]) == []
        newest = reply_received(s, leads["spa"])
        assert newest.received_at == datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
        set_review(s, leads["spa"], "replied")
        assert reply_received(s, leads["spa"]) is None


def test_no_reply_notice_when_reply_older_than_last_send(engine, leads, settings):
    run(engine, settings, "reply_ordinary.eml")
    add_send(engine, leads["spa"], "owner@spa.co.tz", "<sent-4@example.com>",
             datetime(2026, 12, 9, 8, 0, tzinfo=UTC))
    with Session(engine) as s:
        assert reply_received(s, leads["spa"]) is None


# --- convergence (T029, T030) ----------------------------------------------------------------

def two_recipient_dsn() -> bytes:
    """`dsn_hard` with a second failed recipient we also emailed (send 3)."""
    raw = load_eml("dsn_hard.eml").replace(b"<dsn-hard-1@", b"<dsn-hard-2@")
    extra = (b"\r\n\r\nFinal-Recipient: rfc822; info@spa.co.tz\r\nAction: failed\r\n"
             b"Status: 5.1.2\r\n")
    marker = b"Diagnostic-Code: smtp; 550 5.1.1 User unknown"
    raw = raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    assert marker in raw
    return raw.replace(marker, marker + extra, 1)


def test_run_summary_matches_live_counts_for_multi_recipient_bounce(engine, leads, settings):
    with Session(engine) as s:
        add_suppression(s, "info@spa.co.tz", "manual")
    summary = check_inbox(engine, FakeMailbox([two_recipient_dsn()]), settings)
    assert summary.bounce == 1
    assert summary.suppressed == [("info@clinic.co.tz", "bounce", leads["clinic"])]
    assert summary.already_suppressed == 1
    assert all_rows(engine, InboxMessage)[0].already_suppressed == 1
    assert run_summary_equal(engine, summary)


def test_unexpected_error_marks_run_failed_and_reraises(engine, leads, settings, monkeypatch):
    from friction.inbox import service

    def boom(raw):
        raise RuntimeError("disk is full s3cret-imap")

    monkeypatch.setattr(service, "_parse", boom)
    with pytest.raises(RuntimeError):
        check_inbox(engine, FakeMailbox([load_eml("newsletter.eml")]), settings)
    (only,) = inbox_runs(engine)
    assert only.status == "failed" and only.finished_at is not None
    assert "RuntimeError" in only.error and "s3cret-imap" not in only.error
    assert all_rows(engine, InboxMessage) == []


# --- phase 10: replies to follow-ups ------------------------------------------------------------

def test_reply_to_a_follow_up_matches_and_stops_follow_ups(engine, settings):
    from email.utils import formatdate

    from friction.models import Company, utcnow
    from friction.outreach.follow_up import follow_up_state

    cid = seed(engine, "Gym")
    with Session(engine) as s:
        set_review(s, cid, "contacted")
    now = utcnow()
    add_send(engine, cid, "info@gym.co.tz", "<gym-1@example.com>", now - timedelta(days=12))
    with Session(engine) as s:
        s.add(OutreachMessage(company_id=cid, recipient="info@gym.co.tz", subject="Re: A quick "
                              "note", body="Hi", status="sent", kind="follow_up",
                              message_id="<gym-fu@example.com>", sent_at=now - timedelta(days=6)))
        s.commit()
    raw = ("From: Coach <coach@elsewhere.example>\r\nTo: me@example.com\r\n"
           "Subject: Re: A quick note\r\nMessage-ID: <answer@elsewhere.example>\r\n"
           "In-Reply-To: <gym-fu@example.com>\r\n"
           f"Date: {formatdate(usegmt=True)}\r\n\r\nYes, let's talk.\r\n").encode()
    box = FakeMailbox([raw])
    summary = check_inbox(engine, box, settings, since=date(2026, 1, 1))
    assert summary.reply == 1
    [row] = [r for r in all_rows(engine, InboxMessage) if r.company_id == cid]
    assert row.kind == "reply"
    with Session(engine) as s:
        follow_up = follow_up_state(s, imap_settings(FRICTION_MAX_FOLLOW_UPS=3), s.get(Company, cid))
    assert not follow_up.due and follow_up.reason.startswith("A reply was received on ")
