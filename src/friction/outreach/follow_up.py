"""Follow-ups: one human-confirmed, threaded reminder for one quiet lead (constitution v1.2.0).

Rules live here so the dashboard and the CLI share one path, as for first messages:
`follow_up_state()` (due, or why not) → `prepare_follow_up()` (checks, builds the exact message)
→ `send_follow_up()` (re-checks under the outreach lock, sends, records). Nothing here sends on
its own: a caller acts on a person's confirmation.
"""

import hashlib
import smtplib
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from friction.config import Settings
from friction.models import Company, InboxMessage, OutreachMessage, Run, utcnow
from friction.outreach.sender import Sender, scrub, smtp_problems
from friction.outreach.service import (
    _LOCK,
    MAX_SUBJECT,
    SendRefused,
    build_message,
    cap_message,
    cap_reached,
    compose_body,
    sender_line,
    validate_subject,
)
from friction.outreach.suppression import find_suppression
from friction.review.service import get_review, lead_follow_up_draft, status_of
from friction.scoring.service import CLOSED

FOLLOW_UP = "follow_up"
BLOCKING_KINDS = ("reply", "opt_out", "bounce")  # auto_reply and soft_bounce do not block (R2)
OFF = "Follow-ups are turned off (FRICTION_MAX_FOLLOW_UPS=0)."


def as_utc(value: datetime) -> datetime:
    """SQLite returns naive datetimes; every stored time is UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


@dataclass
class FollowUpState:
    company: Company
    due: bool = False
    reason: str | None = None  # why it is not due; None when due
    anchor: OutreachMessage | None = None  # the newest sent first message (R1)
    chain: list[OutreachMessage] = field(default_factory=list)  # anchor + follow-ups, oldest first
    blocker: InboxMessage | None = None

    @property
    def parent(self) -> OutreachMessage | None:
        """The message being followed up: the newest of the chain."""
        return self.chain[-1] if self.chain else None

    @property
    def follow_ups_sent(self) -> int:
        return max(len(self.chain) - 1, 0)

    def due_at(self, settings: Settings) -> datetime | None:
        parent = self.parent
        return as_utc(parent.sent_at) + timedelta(days=settings.follow_up_days) if parent else None

    def days_waiting(self, now: datetime | None = None) -> int | None:
        parent = self.parent
        return ((now or utcnow()) - as_utc(parent.sent_at)).days if parent else None


@dataclass(frozen=True)
class FollowUpPreview:
    company: Company
    parent: OutreachMessage
    to: str
    sender: str
    subject: str
    body: str
    in_reply_to: str | None
    references: list[str]
    digest: str


# --- state (R1, R2) ---------------------------------------------------------------------------

def _anchor(session: Session, company_id: int) -> OutreachMessage | None:
    return session.exec(select(OutreachMessage)
                        .where(OutreachMessage.company_id == company_id,
                               OutreachMessage.status == "sent",
                               OutreachMessage.kind != FOLLOW_UP)
                        .order_by(col(OutreachMessage.sent_at).desc(),
                                  col(OutreachMessage.id).desc())).first()


def _chain(session: Session, anchor: OutreachMessage) -> list[OutreachMessage]:
    follow_ups = session.exec(select(OutreachMessage)
                              .where(OutreachMessage.company_id == anchor.company_id,
                                     OutreachMessage.status == "sent",
                                     OutreachMessage.kind == FOLLOW_UP,
                                     col(OutreachMessage.sent_at) >= anchor.sent_at)
                              .order_by(col(OutreachMessage.sent_at),
                                        col(OutreachMessage.id))).all()
    return [anchor, *follow_ups]


def _blocker(session: Session, anchor: OutreachMessage) -> InboxMessage | None:
    return session.exec(select(InboxMessage)
                        .where(InboxMessage.company_id == anchor.company_id,
                               col(InboxMessage.kind).in_(BLOCKING_KINDS),
                               col(InboxMessage.received_at) > anchor.sent_at)
                        .order_by(col(InboxMessage.received_at).desc(),
                                  col(InboxMessage.id).desc())).first()


def follow_up_state(session: Session, settings: Settings, company: Company,
                    now: datetime | None = None) -> FollowUpState:
    """Whether the lead is due for a follow-up, or the first reason it is not (FR-001)."""
    state = FollowUpState(company=company)
    anchor = _anchor(session, company.id)
    if anchor is not None:
        state.anchor, state.chain = anchor, _chain(session, anchor)
    if settings.max_follow_ups == 0:
        state.reason = OFF
    elif company.business_status == CLOSED:
        state.reason = "This business is permanently closed."
    elif status_of(get_review(session, company.id)) != "contacted":
        state.reason = 'Only "contacted" leads can be followed up.'
    elif anchor is None:
        state.reason = "No email has been sent to this lead yet."
    elif (blocker := _blocker(session, anchor)) is not None:
        state.blocker = blocker
        kind = blocker.kind.replace("_", "-")
        article = "An" if kind[0] in "aeiou" else "A"
        state.reason = (f"{article} {kind} was received on {as_utc(blocker.received_at):%Y-%m-%d}; "
                        "no follow-up.")
    elif state.follow_ups_sent >= settings.max_follow_ups:
        state.reason = (f"The follow-up limit ({settings.max_follow_ups}) for this lead is "
                        "reached.")
    elif (entry := find_suppression(session, state.parent.recipient)) is not None:
        state.reason = (f"{state.parent.recipient} is on the suppression list ({entry.kind} "
                        f"{entry.value}, {entry.reason}).")
    elif (now or utcnow()) < state.due_at(settings):
        state.reason = (f"Not due yet: due on {state.due_at(settings):%Y-%m-%d} "
                        f"({settings.follow_up_days} days after the last email).")
    else:
        state.due = True
    return state


def due_follow_ups(session: Session, settings: Settings, limit: int = 100,
                   now: datetime | None = None) -> list[FollowUpState]:
    """Due leads, the longest-waiting first."""
    if settings.max_follow_ups == 0:
        return []
    ids = session.exec(select(OutreachMessage.company_id)
                       .where(OutreachMessage.status == "sent").distinct()).all()
    states = []
    for company_id in ids:
        company = session.get(Company, company_id)
        if company is None:
            continue
        state = follow_up_state(session, settings, company, now)
        if state.due:
            states.append(state)
    states.sort(key=lambda s: (as_utc(s.parent.sent_at), s.company.id))
    return states[:limit]


# --- composition (R3) -------------------------------------------------------------------------

def follow_up_subject(subject: str) -> str:
    subject = (subject or "").strip()
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    return subject[:MAX_SUBJECT]


def _digest(to: str, subject: str, body: str, parent_id: int) -> str:
    return hashlib.sha256(f"{to}\x00{subject}\x00{body}\x00{parent_id}".encode()).hexdigest()


def prepare_follow_up(session: Session, settings: Settings, company_id: int,
                      subject: str | None = None, now: datetime | None = None
                      ) -> FollowUpPreview:
    """Apply every rule (FR-009) and build the exact follow-up. Sends and stores nothing."""
    company = session.get(Company, company_id)
    if company is None:
        raise SendRefused("Unknown lead.", 404)
    problems = smtp_problems(settings)
    if problems:
        raise SendRefused("Sending is not configured: missing or invalid "
                          + ", ".join(problems) + ".", 400)
    state = follow_up_state(session, settings, company, now)
    if not state.due:
        raise SendRefused(state.reason or "This lead is not due for a follow-up.", 409)
    parent = state.parent
    subject = validate_subject(subject if (subject or "").strip()
                               else follow_up_subject(parent.subject))
    draft = lead_follow_up_draft(session, company, as_utc(state.anchor.sent_at).date())
    if not draft.strip():
        raise SendRefused("The follow-up draft is empty. Write a draft first.")
    if cap_reached(session, settings):
        raise SendRefused(cap_message(settings), 429)
    body = compose_body(draft, settings)
    references = [m.message_id for m in state.chain if m.message_id]
    return FollowUpPreview(company=company, parent=parent, to=parent.recipient,
                           sender=sender_line(settings), subject=subject, body=body,
                           in_reply_to=parent.message_id, references=references,
                           digest=_digest(parent.recipient, subject, body, parent.id))


# --- the checked send (R4, R6) ----------------------------------------------------------------

def send_follow_up(engine: Engine, sender: Sender, settings: Settings, company_id: int,
                   subject: str | None = None, *,
                   expected_digest: str | None = None) -> OutreachMessage:
    """Send one confirmed follow-up and record the attempt with a `follow_up` run.

    Raises SendRefused (nothing sent or stored) when a rule fails or when the message differs
    from the confirmed one. The lead's review status is never changed (FR-010).
    """
    with _LOCK, Session(engine) as session:
        preview = prepare_follow_up(session, settings, company_id, subject)
        if expected_digest is not None and expected_digest != preview.digest:
            raise SendRefused("The message changed. Review it again.", 409)
        run = Run(stage=FOLLOW_UP, query=f"company:{company_id}")
        session.add(run)
        session.commit()
        session.refresh(run)
        message = OutreachMessage(company_id=company_id, run_id=run.id, recipient=preview.to,
                                  subject=preview.subject, body=preview.body, status="sent",
                                  kind=FOLLOW_UP, parent_id=preview.parent.id)
        run.found = 1
        msg = build_message(settings, preview.to, preview.subject, preview.body,
                            in_reply_to=preview.in_reply_to, references=preview.references)
        try:
            sender.send(msg)
        except (smtplib.SMTPException, OSError) as exc:
            error = scrub(f"{type(exc).__name__}: {exc}", settings)
            message.status, message.error = "failed", error
            run.status, run.error = "failed", error
        else:
            run.new, run.status = 1, "success"
            message.message_id = msg["Message-ID"]
        run.finished_at = utcnow()
        session.add(message)
        session.add(run)
        session.commit()
        session.refresh(message)
        session.expunge(message)
        return message
