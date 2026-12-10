"""Follow-up rules and the confirmed, threaded send (spec 010). FakeSender only: no socket."""

import smtplib
from datetime import timedelta

import pytest
from sqlmodel import Session, select

from friction.models import (
    Company,
    InboxMessage,
    LeadReview,
    OutreachMessage,
    Run,
    utcnow,
)
from friction.outreach.follow_up import (
    OFF,
    due_follow_ups,
    follow_up_state,
    follow_up_subject,
    prepare_follow_up,
    send_follow_up,
)
from friction.outreach.service import OPT_OUT, SendRefused, build_message, send_outreach
from friction.outreach.suppression import add_suppression
from friction.review.service import save_follow_up_draft, set_review
from friction.scoring.service import run_scoring

from .fakes import FakeSender, smtp_settings
from .test_scoring import seed

TO = "owner@slow.co.tz"
FIRST_ID = "<first-1@example.com>"


@pytest.fixture
def settings():
    return smtp_settings()


def add_send(engine, cid, *, days_ago=6.0, recipient=TO, subject="A quick note about Slow",
             message_id=FIRST_ID, kind="initial", status="sent", parent_id=None) -> int:
    with Session(engine) as s:
        m = OutreachMessage(company_id=cid, recipient=recipient, subject=subject, body="Hello",
                            status=status, message_id=message_id, kind=kind,
                            parent_id=parent_id, sent_at=utcnow() - timedelta(days=days_ago))
        s.add(m)
        s.commit()
        return m.id


def add_inbox(engine, cid, kind, *, days_ago=1.0, key=None):
    with Session(engine) as s:
        run = Run(stage="inbox")
        s.add(run)
        s.flush()
        s.add(InboxMessage(key=key or f"<{kind}-{days_ago}@x>", run_id=run.id, company_id=cid,
                           kind=kind, sender=TO, received_at=utcnow() - timedelta(days=days_ago)))
        s.commit()


def make_lead(engine) -> int:
    """A scored, contacted lead whose first email went out 6 days ago."""
    cid = seed(engine, "Slow", [("slow_mobile", 8), ("no_whatsapp", 5)])
    run_scoring(engine)
    with Session(engine) as s:
        set_review(s, cid, "contacted")
    add_send(engine, cid)
    return cid


@pytest.fixture
def lead(engine):
    return make_lead(engine)


def state(engine, cid, settings, **kw):
    with Session(engine) as s:
        st = follow_up_state(s, settings, s.get(Company, cid), **kw)
        return st.due, st.reason


def rows(engine, model):
    with Session(engine) as s:
        return s.exec(select(model).order_by(model.id)).all()


def follow_up_runs(engine):
    return [r for r in rows(engine, Run) if r.stage == "follow_up"]


def status(engine, cid):
    with Session(engine) as s:
        return s.exec(select(LeadReview).where(LeadReview.company_id == cid)).one().status


# --- the due rule (US1, FR-001) ----------------------------------------------------------------

def test_due_after_waiting_time(engine, lead, settings):
    assert state(engine, lead, settings) == (True, None)


def test_not_due_before_waiting_time(engine, settings):
    cid = seed(engine, "Fresh")
    with Session(engine) as s:
        set_review(s, cid, "contacted")
    add_send(engine, cid, days_ago=2)
    due, reason = state(engine, cid, settings)
    assert not due and reason.startswith("Not due yet: due on ") and "5 days" in reason
    assert state(engine, cid, smtp_settings(FRICTION_FOLLOW_UP_DAYS=1))[0]


@pytest.mark.parametrize("kind", ["reply", "opt_out", "bounce"])
def test_reply_opt_out_or_bounce_blocks(engine, lead, settings, kind):
    add_inbox(engine, lead, kind)
    due, reason = state(engine, lead, settings)
    article = "An" if kind == "opt_out" else "A"
    assert not due and reason.startswith(f"{article} {kind.replace('_', '-')} was received on ")


@pytest.mark.parametrize("kind", ["auto_reply", "soft_bounce"])
def test_auto_reply_and_soft_bounce_do_not_block(engine, lead, settings, kind):
    add_inbox(engine, lead, kind)
    assert state(engine, lead, settings) == (True, None)


def test_reply_before_a_new_first_message_does_not_block(engine, lead, settings):
    add_inbox(engine, lead, "reply", days_ago=5)  # answered the old conversation
    assert not state(engine, lead, settings)[0]
    add_send(engine, lead, days_ago=3, message_id="<again@example.com>")  # "send again"
    assert state(engine, lead, smtp_settings(FRICTION_FOLLOW_UP_DAYS=2)) == (True, None)


def test_limit_reached_and_off(engine, lead, settings):
    add_send(engine, lead, days_ago=5.5, kind="follow_up", message_id="<fu@example.com>")
    due, reason = state(engine, lead, settings, now=utcnow() + timedelta(days=30))
    assert not due and reason == "The follow-up limit (1) for this lead is reached."
    assert state(engine, lead, smtp_settings(FRICTION_MAX_FOLLOW_UPS=2),
                 now=utcnow() + timedelta(days=30)) == (True, None)
    assert state(engine, lead, smtp_settings(FRICTION_MAX_FOLLOW_UPS=0)) == (False, OFF)


def test_failed_follow_up_does_not_count(engine, lead, settings):
    add_send(engine, lead, days_ago=1, kind="follow_up", status="failed", message_id=None)
    assert state(engine, lead, settings) == (True, None)


def test_waiting_time_counts_from_the_newest_send(engine, lead):
    add_send(engine, lead, days_ago=1, kind="follow_up", message_id="<fu@example.com>")
    due, reason = state(engine, lead, smtp_settings(FRICTION_MAX_FOLLOW_UPS=2))
    assert not due and reason.startswith("Not due yet")


def test_suppressed_closed_status_and_nothing_sent(engine, lead, settings):
    with Session(engine) as s:
        add_suppression(s, "slow.co.tz", "manual")
    assert "is on the suppression list (domain slow.co.tz" in state(engine, lead, settings)[1]

    closed = seed(engine, "Gone", business_status="CLOSED_PERMANENTLY")
    with Session(engine) as s:
        set_review(s, closed, "contacted")
    add_send(engine, closed, recipient="a@gone.co.tz")
    assert state(engine, closed, settings) == (False, "This business is permanently closed.")

    for st in ("replied", "rejected", "to_contact"):
        with Session(engine) as s:
            set_review(s, closed, st)
        with Session(engine) as s:
            s.get(Company, closed).business_status = None
            s.commit()
        assert state(engine, closed, settings) == (
            False, 'Only "contacted" leads can be followed up.')

    unsent = seed(engine, "Unsent")
    with Session(engine) as s:
        set_review(s, unsent, "contacted")
    assert state(engine, unsent, settings) == (False, "No email has been sent to this lead yet.")


def test_due_list_longest_waiting_first(engine, lead, settings):
    other = seed(engine, "Older")
    with Session(engine) as s:
        set_review(s, other, "contacted")
    add_send(engine, other, days_ago=9, recipient="a@older.co.tz", message_id="<o@x>")
    quiet = seed(engine, "Recent")
    with Session(engine) as s:
        set_review(s, quiet, "contacted")
    add_send(engine, quiet, days_ago=1, recipient="a@recent.co.tz", message_id="<r@x>")
    with Session(engine) as s:
        due = due_follow_ups(s, settings)
        assert [d.company.id for d in due] == [other, lead]
        assert [d.days_waiting() for d in due] == [9, 6]
        assert due_follow_ups(s, smtp_settings(FRICTION_MAX_FOLLOW_UPS=0)) == []


# --- composition (US2, R3) ---------------------------------------------------------------------

def test_subject_gets_one_re_and_is_cut():
    assert follow_up_subject("Hello") == "Re: Hello"
    assert follow_up_subject("RE: Hello") == "RE: Hello"
    assert len(follow_up_subject("x" * 200)) == 200


def test_threading_headers():
    msg = build_message(smtp_settings(), TO, "Re: Hi", "Body\n", in_reply_to="<a@x>",
                        references=["<a@x>", "<b@x>"])
    assert msg["In-Reply-To"] == "<a@x>" and msg["References"] == "<a@x> <b@x>"
    plain = build_message(smtp_settings(), TO, "Hi", "Body\n")
    assert plain["In-Reply-To"] is None and plain["References"] is None


def test_preview_uses_follow_up_draft_signature_and_opt_out(engine, lead, settings):
    with Session(engine) as s:
        p = prepare_follow_up(s, settings, lead)
    assert p.to == TO and p.subject == "Re: A quick note about Slow"
    assert p.in_reply_to == FIRST_ID and p.references == [FIRST_ID]
    assert p.body.startswith("Hello Slow team,\n\nI wrote to you on ")
    assert "slow mobile load" in p.body and "[Your name]" not in p.body
    assert "\n--\nMe\nme@example.com\n" in p.body and OPT_OUT in p.body
    with Session(engine) as s:
        save_follow_up_draft(s, lead, "Just checking in.")
        assert prepare_follow_up(s, settings, lead).body.startswith("Just checking in.\n\n--\n")


def test_preview_refusals(engine, lead, settings):
    with Session(engine) as s:
        with pytest.raises(SendRefused) as e:
            prepare_follow_up(s, settings, 999)
        assert e.value.http_status == 404
        with pytest.raises(SendRefused, match="Sending is not configured"):
            prepare_follow_up(s, smtp_settings(SMTP_HOST=""), lead)
        with pytest.raises(SendRefused, match="one line"):
            prepare_follow_up(s, settings, lead, "a\nb")
        save_follow_up_draft(s, lead, "   ")  # blank restores the generated draft
        assert prepare_follow_up(s, settings, lead).body.startswith("Hello Slow team,")
        set_review(s, lead, "replied")
        with pytest.raises(SendRefused, match='Only "contacted"') as e:
            prepare_follow_up(s, settings, lead)
        assert e.value.http_status == 409


def test_no_message_id_means_no_threading_headers(engine, settings):
    cid = seed(engine, "Old")
    with Session(engine) as s:
        set_review(s, cid, "contacted")
    add_send(engine, cid, recipient="a@old.co.tz", message_id=None)
    sender = FakeSender()
    send_follow_up(engine, sender, settings, cid)
    [msg] = sender.sent
    assert msg["In-Reply-To"] is None and msg["References"] is None
    assert msg["Subject"] == "Re: A quick note about Slow"


# --- the send (US2, FR-004..FR-010) ------------------------------------------------------------

def test_confirmed_send_is_threaded_recorded_and_keeps_status(engine, lead, settings):
    sender = FakeSender()
    with Session(engine) as s:
        p = prepare_follow_up(s, settings, lead)
    message = send_follow_up(engine, sender, settings, lead, p.subject, expected_digest=p.digest)
    [msg] = sender.sent
    assert msg["To"] == TO and msg["Subject"] == "Re: A quick note about Slow"
    assert msg["In-Reply-To"] == FIRST_ID and msg["References"] == FIRST_ID
    assert msg.get_content() == p.body
    assert message.status == "sent" and message.kind == "follow_up"
    assert message.message_id == msg["Message-ID"]
    first = rows(engine, OutreachMessage)[0]
    assert message.parent_id == first.id
    [run] = follow_up_runs(engine)
    assert (run.status, run.found, run.new, run.query) == ("success", 1, 1, f"company:{lead}")
    assert message.run_id == run.id
    assert status(engine, lead) == "contacted"
    # no longer due: a second confirm is refused and nothing more is sent
    with pytest.raises(SendRefused, match="limit"):
        send_follow_up(engine, sender, settings, lead, p.subject, expected_digest=p.digest)
    assert len(sender.sent) == 1


def test_second_follow_up_references_the_whole_chain(engine, lead):
    settings = smtp_settings(FRICTION_MAX_FOLLOW_UPS=2)
    fu = add_send(engine, lead, days_ago=5.5, kind="follow_up", message_id="<fu-1@example.com>",
                  subject="Re: A quick note about Slow")
    sender = FakeSender()
    message = send_follow_up(engine, sender, settings, lead)
    [msg] = sender.sent
    assert msg["In-Reply-To"] == "<fu-1@example.com>"
    assert msg["References"] == f"{FIRST_ID} <fu-1@example.com>"
    assert msg["Subject"] == "Re: A quick note about Slow" and message.parent_id == fu


def test_digest_mismatch_refused(engine, lead, settings):
    sender = FakeSender()
    with Session(engine) as s:
        p = prepare_follow_up(s, settings, lead)
        save_follow_up_draft(s, lead, "Changed after the preview.")
    with pytest.raises(SendRefused, match="changed"):
        send_follow_up(engine, sender, settings, lead, p.subject, expected_digest=p.digest)
    assert sender.sent == [] and follow_up_runs(engine) == []
    assert len(rows(engine, OutreachMessage)) == 1


def test_not_due_refused_with_nothing_stored(engine, lead, settings):
    add_inbox(engine, lead, "reply")
    sender = FakeSender()
    with pytest.raises(SendRefused, match="A reply was received"):
        send_follow_up(engine, sender, settings, lead)
    assert sender.sent == [] and follow_up_runs(engine) == []


def test_failed_send_recorded_and_lead_stays_due(engine, lead, settings):
    sender = FakeSender(fail=smtplib.SMTPServerDisconnected("gone"))
    message = send_follow_up(engine, sender, settings, lead)
    assert message.status == "failed" and "SMTPServerDisconnected: gone" in message.error
    assert message.message_id is None and message.kind == "follow_up"
    [run] = follow_up_runs(engine)
    assert run.status == "failed" and run.new == 0
    assert state(engine, lead, settings) == (True, None)
    assert status(engine, lead) == "contacted"


def test_follow_ups_count_toward_the_daily_cap(engine, lead):
    settings = smtp_settings(FRICTION_SEND_DAILY_CAP=1)
    other = seed(engine, "Other", [("no_whatsapp", 5)])
    run_scoring(engine)
    with Session(engine) as s:
        set_review(s, other, "to_contact")
    sender = FakeSender()
    send_outreach(engine, sender, settings, other, "a@other.co.tz")
    with pytest.raises(SendRefused, match="Daily limit") as e:
        send_follow_up(engine, sender, settings, lead)
    assert e.value.http_status == 429 and len(sender.sent) == 1
