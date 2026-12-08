"""Outreach service rules (spec 006). A FakeSender is used: no socket is ever opened."""

import smtplib
from datetime import timedelta

import pytest
from sqlmodel import Session, select

from friction.models import Company, LeadReview, OutreachMessage, Run, utcnow
from friction.outreach.sender import scrub, smtp_problems
from friction.outreach.service import (OPT_OUT, SendRefused, already_sent, build_message,
                                       compose_body, default_subject, history, last_recipient,
                                       mark_replied, prepare, send_outreach, sent_today)
from friction.review.service import save_draft, set_review
from friction.scoring.service import run_scoring

from .fakes import FakeSender, smtp_settings
from .test_scoring import seed

TO = "owner@slow.co.tz"


@pytest.fixture
def settings():
    return smtp_settings()


@pytest.fixture
def lead(engine):
    """A scored lead marked to_contact, with a note."""
    cid = seed(engine, "Slow", [("slow_mobile", 8), ("no_whatsapp", 5)])
    run_scoring(engine)
    with Session(engine) as s:
        set_review(s, cid, "to_contact", "call Monday")
    return cid


def rows(engine, model):
    with Session(engine) as s:
        return s.exec(select(model)).all()


def status(engine, cid):
    with Session(engine) as s:
        return s.exec(select(LeadReview).where(LeadReview.company_id == cid)).one().status


def send_runs(engine):
    return [r for r in rows(engine, Run) if r.stage == "send"]


# --- composition ------------------------------------------------------------------------------

def test_body_has_draft_signature_and_opt_out():
    body = compose_body("Hello there.\n\n", smtp_settings())
    assert body.startswith("Hello there.\n\n--\nMe\nme@example.com\n")
    assert OPT_OUT in body and "PO Box" not in body
    with_postal = compose_body("Hi", smtp_settings(SMTP_POSTAL_ADDRESS="PO Box 1, Dar"))
    assert "me@example.com\nPO Box 1, Dar\n\n" + OPT_OUT in with_postal


def test_name_placeholder_replaced(engine, lead, settings):
    with Session(engine) as s:
        body = prepare(s, settings, lead, TO).body
    assert "[Your name]" not in body and "Best regards,\nMe\n" in body


def test_message_headers():
    msg = build_message(smtp_settings(), TO, "Hi", "Body\n")
    assert msg["From"] == "Me <me@example.com>"
    assert (msg["To"], msg["Subject"]) == (TO, "Hi")
    assert msg["Message-ID"].endswith("@example.com>") and msg["Date"]
    assert msg.get_content() == "Body\n" and msg.get_content_type() == "text/plain"


def test_default_subject(engine):
    cid = seed(engine, "Slow", [])
    with Session(engine) as s:
        assert default_subject(s.get(Company, cid)) == "A quick note about Slow"


def test_prepare_builds_exact_message(engine, lead, settings):
    with Session(engine) as s:
        p = prepare(s, settings, lead, f"  {TO} ", "")
        assert (p.to, p.subject, p.sender) == (TO, "A quick note about Slow", "Me <me@example.com>")
        assert "Slow" in p.body and OPT_OUT in p.body and p.already_sent_at is None
    assert rows(engine, OutreachMessage) == [] and send_runs(engine) == []


def test_smtp_problems_names_only():
    s = smtp_settings(SMTP_HOST="", SMTP_FROM_NAME="")
    assert smtp_problems(s) == ["SMTP_HOST", "SMTP_FROM_NAME"]
    s = smtp_settings(SMTP_USER="me", SMTP_PASSWORD="hunter2", SMTP_SECURITY="none")
    assert any("SMTP_SECURITY=none" in p for p in smtp_problems(s))
    assert smtp_problems(smtp_settings(SMTP_USER="me", SMTP_SECURITY="starttls")) == \
        ["SMTP_PASSWORD"]
    assert smtp_problems(smtp_settings()) == []


# --- refusals: nothing sent, nothing stored ----------------------------------------------------

@pytest.mark.parametrize("to, subject, code", [
    ("", "", 400),
    ("a@b.com, c@d.com", "", 400),
    ("a@b.com\r\nBcc: x@y.com", "", 400),
    ("Name <a@b.com>", "", 400),
    ("not-an-address", "", 400),
    (TO, "Hi\r\nBcc: x@y.com", 400),
    (TO, "x" * 201, 400),
])
def test_invalid_input_refused(engine, lead, settings, to, subject, code):
    sender = FakeSender()
    with pytest.raises(SendRefused) as exc:
        send_outreach(engine, sender, settings, lead, to, subject)
    assert exc.value.http_status == code
    assert sender.sent == [] and rows(engine, OutreachMessage) == [] and send_runs(engine) == []


def test_wrong_status_closed_unknown_and_unconfigured_refused(engine, lead, settings):
    sender = FakeSender()
    new = seed(engine, "New", [("no_whatsapp", 5)])
    closed = seed(engine, "Closed", [("no_whatsapp", 5)], business_status="CLOSED_PERMANENTLY")
    with Session(engine) as s:
        set_review(s, closed, "to_contact")
    cases = [(new, settings, 409), (closed, settings, 409), (9999, settings, 404),
             (lead, smtp_settings(SMTP_HOST=""), 400)]
    for cid, st, code in cases:
        with pytest.raises(SendRefused) as exc:
            send_outreach(engine, sender, st, cid, TO)
        assert exc.value.http_status == code, cid
    assert sender.sent == [] and rows(engine, OutreachMessage) == [] and send_runs(engine) == []


def test_empty_draft_refused(engine, settings):
    cid = seed(engine, "Nothing", [])
    with Session(engine) as s:
        set_review(s, cid, "to_contact")
    import friction.outreach.service as svc
    orig = svc.lead_draft
    svc.lead_draft = lambda session, company: "   "
    try:
        with pytest.raises(SendRefused, match="draft is empty"):
            send_outreach(engine, FakeSender(), settings, cid, TO)
    finally:
        svc.lead_draft = orig


# --- success ----------------------------------------------------------------------------------

def test_successful_send_records_and_sets_contacted(engine, lead, settings):
    sender = FakeSender()
    with Session(engine) as s:
        save_draft(s, lead, "My edited draft.")
        expected = prepare(s, settings, lead, TO, "Hello")
    msg = send_outreach(engine, sender, settings, lead, TO, "Hello",
                        expected_digest=expected.digest)
    [mail] = sender.sent
    assert mail.get_content() == expected.body and expected.body.startswith("My edited draft.")
    assert (msg.status, msg.recipient, msg.subject, msg.error) == ("sent", TO, "Hello", None)
    [run] = send_runs(engine)
    assert (run.status, run.found, run.new, run.query) == ("success", 1, 1, f"company:{lead}")
    assert msg.run_id == run.id and run.finished_at is not None
    assert status(engine, lead) == "contacted"
    with Session(engine) as s:
        review = s.exec(select(LeadReview).where(LeadReview.company_id == lead)).one()
        assert (review.note, review.draft) == ("call Monday", "My edited draft.")


def test_digest_mismatch_refused(engine, lead, settings):
    sender = FakeSender()
    with Session(engine) as s:
        p = prepare(s, settings, lead, TO)
        save_draft(s, lead, "Changed after preview")
    with pytest.raises(SendRefused, match="changed") as exc:
        send_outreach(engine, sender, settings, lead, TO, expected_digest=p.digest)
    assert exc.value.http_status == 409 and sender.sent == []


# --- US2: failures, again, cap, history --------------------------------------------------------

@pytest.mark.parametrize("error", [
    smtplib.SMTPRecipientsRefused({TO: (550, b"no such user")}),
    OSError("timed out"),
])
def test_failed_send_recorded_status_unchanged(engine, lead, settings, error):
    msg = send_outreach(engine, FakeSender(fail=error), settings, lead, TO)
    assert msg.status == "failed" and msg.error.startswith(type(error).__name__)
    [run] = send_runs(engine)
    assert run.status == "failed" and run.error == msg.error and run.new == 0
    assert status(engine, lead) == "to_contact"


def test_password_scrubbed_from_errors(engine, lead):
    st = smtp_settings(SMTP_USER="me", SMTP_PASSWORD="hunter2", SMTP_SECURITY="starttls")
    error = smtplib.SMTPAuthenticationError(535, b"bad credentials for hunter2")
    msg = send_outreach(engine, FakeSender(fail=error), st, lead, TO)
    assert "hunter2" not in msg.error and "***" in msg.error
    assert "hunter2" not in send_runs(engine)[0].error
    assert scrub("x" * 900, st) == "x" * 500


def test_second_send_needs_again(engine, lead, settings):
    sender = FakeSender()
    send_outreach(engine, sender, settings, lead, TO)
    with Session(engine) as s:
        set_review(s, lead, "to_contact")  # e.g. a follow-up
        assert already_sent(s, lead) is not None
    with pytest.raises(SendRefused, match="already emailed") as exc:
        send_outreach(engine, sender, settings, lead, TO)
    assert exc.value.http_status == 409 and len(sender.sent) == 1
    send_outreach(engine, sender, settings, lead, TO, again=True)
    assert len(sender.sent) == 2


def test_double_confirm_sends_once(engine, lead, settings):
    sender = FakeSender()
    with Session(engine) as s:
        d = prepare(s, settings, lead, TO).digest
    send_outreach(engine, sender, settings, lead, TO, expected_digest=d)
    with pytest.raises(SendRefused):  # status is now contacted
        send_outreach(engine, sender, settings, lead, TO, expected_digest=d)
    assert len(sender.sent) == 1


def test_failed_attempt_does_not_block_retry(engine, lead, settings):
    send_outreach(engine, FakeSender(fail=OSError("down")), settings, lead, TO)
    msg = send_outreach(engine, FakeSender(), settings, lead, TO)  # no `again` needed
    assert msg.status == "sent"


def test_history_newest_first_and_last_recipient(engine, lead, settings):
    send_outreach(engine, FakeSender(fail=OSError("down")), settings, lead, "first@x.co.tz")
    send_outreach(engine, FakeSender(), settings, lead, "second@x.co.tz")
    with Session(engine) as s:
        assert [m.recipient for m in history(s, lead)] == ["second@x.co.tz", "first@x.co.tz"]
        assert last_recipient(s, lead) == "second@x.co.tz"
        assert last_recipient(s, 9999) is None


def test_daily_cap(engine, lead, settings):
    other = seed(engine, "Other", [("no_whatsapp", 5)])
    run_scoring(engine)
    with Session(engine) as s:
        set_review(s, other, "to_contact")
    capped = smtp_settings(FRICTION_SEND_DAILY_CAP=1)
    send_outreach(engine, FakeSender(fail=OSError("down")), capped, lead, TO)  # not counted
    send_outreach(engine, FakeSender(), capped, lead, TO)
    with pytest.raises(SendRefused, match="Daily limit of 1") as exc:
        send_outreach(engine, FakeSender(), capped, other, TO)
    assert exc.value.http_status == 429
    send_outreach(engine, FakeSender(), smtp_settings(FRICTION_SEND_DAILY_CAP=0), other, TO)


def test_sent_today_ignores_yesterday(engine, lead):
    with Session(engine) as s:
        s.add(OutreachMessage(company_id=lead, recipient=TO, subject="s", body="b",
                              status="sent", sent_at=utcnow() - timedelta(days=1, hours=1)))
        s.commit()
        assert sent_today(s) == 0


# --- US3: replies -----------------------------------------------------------------------------

def test_mark_replied_only_from_contacted(engine, lead, settings):
    with Session(engine) as s:
        with pytest.raises(SendRefused) as exc:
            mark_replied(s, lead)
        assert exc.value.http_status == 409
        with pytest.raises(SendRefused):
            mark_replied(s, 9999)
    send_outreach(engine, FakeSender(), settings, lead, TO)
    with Session(engine) as s:
        mark_replied(s, lead)
    assert status(engine, lead) == "replied"


# --- Phase 8: suppression list ------------------------------------------------------------------

@pytest.mark.parametrize("entry, to", [
    ("owner@slow.co.tz", "Owner@Slow.co.tz"),
    ("slow.co.tz", "owner@slow.co.tz"),
    ("slow.co.tz", "info@mail.slow.co.tz"),
])
def test_suppressed_recipient_refused(engine, lead, settings, entry, to):
    from friction.outreach.suppression import add_suppression

    with Session(engine) as s:
        add_suppression(s, entry, "opt_out")
        with pytest.raises(SendRefused) as err:
            prepare(s, settings, lead, to)
    assert err.value.http_status == 409
    assert "is on the suppression list (" in err.value.reason and entry in err.value.reason
    assert "opt_out, added " in err.value.reason


def test_suppressed_after_preview_refused_at_send(engine, lead, settings):
    from friction.models import LeadScore
    from friction.outreach.suppression import add_suppression

    sender = FakeSender()
    with Session(engine) as s:
        preview = prepare(s, settings, lead, TO)
        score_before = s.exec(select(LeadScore.score).where(LeadScore.company_id == lead)).one()
        add_suppression(s, TO, "opt_out")
    with pytest.raises(SendRefused, match="suppression list"):
        send_outreach(engine, sender, settings, lead, TO, expected_digest=preview.digest)
    assert sender.sent == [] and rows(engine, OutreachMessage) == [] and send_runs(engine) == []
    assert status(engine, lead) == "to_contact"
    with Session(engine) as s:
        assert s.exec(select(LeadScore.score).where(LeadScore.company_id == lead)).one() \
            == score_before


def test_unrelated_address_still_sends(engine, lead, settings):
    from friction.outreach.suppression import add_suppression

    with Session(engine) as s:
        add_suppression(s, "owner@slow.co.tz", "opt_out")
    msg = send_outreach(engine, FakeSender(), settings, lead, "other@slow.co.tz")
    assert msg.status == "sent"


# --- phase 9: the sent Message-ID is stored --------------------------------------------------

def test_successful_send_stores_message_id(engine, lead, settings):
    sender = FakeSender()
    message = send_outreach(engine, sender, settings, lead, TO)
    assert message.message_id == sender.sent[0]["Message-ID"]
    assert message.message_id.startswith("<") and message.message_id.endswith("@example.com>")
    assert rows(engine, OutreachMessage)[0].message_id == message.message_id


def test_failed_send_stores_no_message_id(engine, lead, settings):
    message = send_outreach(engine, FakeSender(fail=smtplib.SMTPException("down")), settings,
                            lead, TO)
    assert message.status == "failed" and message.message_id is None
