"""Manual outreach: one human-confirmed email for one lead (constitution v1.1.0, Principle IV).

All rules live here, so the dashboard and the CLI share one checked path:
`prepare()` (checks, then builds the exact message) → `send_outreach()` (re-checks under a lock,
sends, records). Nothing here sends on its own: a caller acts on a person's confirmation.
"""

import hashlib
import re
import smtplib
import threading
from dataclasses import dataclass
from datetime import datetime, time
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr

from sqlalchemy.engine import Engine
from sqlmodel import Session, col, func, select

from friction.config import Settings
from friction.models import Company, OutreachMessage, Run, utcnow
from friction.outreach.sender import Sender, scrub, smtp_problems
from friction.outreach.suppression import find_suppression
from friction.review.service import get_review, lead_draft, set_status, status_of
from friction.scoring.service import CLOSED

SENDABLE_STATUS = "to_contact"
MAX_SUBJECT = 200
MAX_ADDRESS = 254
OPT_OUT = ('If you would rather not hear from me again, reply "no thanks" and I will not '
           "contact you again.")
_ADDRESS = re.compile(r"^[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[^@\s,;<>\"]+$")
_LOCK = threading.Lock()


class SendRefused(Exception):
    """A rule stopped the send before anything was sent or stored."""

    def __init__(self, reason: str, http_status: int = 400):
        super().__init__(reason)
        self.reason = reason
        self.http_status = http_status


@dataclass(frozen=True)
class Preview:
    company: Company
    to: str
    sender: str  # "Name <address>"
    subject: str
    body: str
    digest: str
    already_sent_at: datetime | None


# --- composition (research R6, R7) -----------------------------------------------------------

def default_subject(company: Company) -> str:
    return f"A quick note about {company.name}"[:MAX_SUBJECT]


NAME_PLACEHOLDER = "[Your name]"  # written by scoring/drafts.py for copy-and-paste use


def compose_body(draft: str, settings: Settings) -> str:
    draft = draft.replace(NAME_PLACEHOLDER, settings.smtp_from_name or NAME_PLACEHOLDER)
    lines = [draft.rstrip(), "", "--", settings.smtp_from_name or "", settings.smtp_from or ""]
    if settings.smtp_postal_address and settings.smtp_postal_address.strip():
        lines.append(settings.smtp_postal_address.strip())
    lines += ["", OPT_OUT]
    return "\n".join(lines) + "\n"


def validate_recipient(to: str) -> str:
    to = (to or "").strip()
    if not to:
        raise SendRefused("Enter the recipient's email address.")
    if (len(to) > MAX_ADDRESS or not _ADDRESS.match(to) or parseaddr(to)[1] != to):
        raise SendRefused("Enter exactly one valid email address.")
    return to


def validate_subject(subject: str) -> str:
    if "\r" in (subject or "") or "\n" in (subject or ""):
        raise SendRefused("The subject must be one line.")
    subject = (subject or "").strip()
    if not subject:
        raise SendRefused("Enter a subject.")
    if len(subject) > MAX_SUBJECT:
        raise SendRefused(f"The subject is longer than {MAX_SUBJECT} characters.")
    return subject


def sender_line(settings: Settings) -> str:
    return formataddr((settings.smtp_from_name or "", settings.smtp_from or ""))


def build_message(settings: Settings, to: str, subject: str, body: str, *,
                  in_reply_to: str | None = None,
                  references: list[str] | None = None) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender_line(settings)
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=False, usegmt=True)
    domain = (settings.smtp_from or "").rpartition("@")[2] or None
    msg["Message-ID"] = make_msgid(domain=domain)
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
    if references:
        msg["References"] = " ".join(references)
    msg.set_content(body)
    return msg


def digest(to: str, subject: str, body: str) -> str:
    return hashlib.sha256(f"{to}\x00{subject}\x00{body}".encode()).hexdigest()


# --- queries ----------------------------------------------------------------------------------

def sent_today(session: Session) -> int:
    midnight = datetime.combine(utcnow().date(), time.min, tzinfo=utcnow().tzinfo)
    return session.exec(select(func.count()).select_from(OutreachMessage)
                        .where(OutreachMessage.status == "sent",
                               OutreachMessage.sent_at >= midnight)).one()


def already_sent(session: Session, company_id: int) -> datetime | None:
    """When the newest successfully sent message for this lead went out, if any."""
    return session.exec(select(OutreachMessage.sent_at)
                        .where(OutreachMessage.company_id == company_id,
                               OutreachMessage.status == "sent")
                        .order_by(col(OutreachMessage.sent_at).desc())).first()


def history(session: Session, company_id: int) -> list[OutreachMessage]:
    return list(session.exec(select(OutreachMessage)
                             .where(OutreachMessage.company_id == company_id)
                             .order_by(col(OutreachMessage.sent_at).desc(),
                                       col(OutreachMessage.id).desc())).all())


def last_recipient(session: Session, company_id: int) -> str | None:
    newest = history(session, company_id)
    return newest[0].recipient if newest else None


def cap_reached(session: Session, settings: Settings) -> bool:
    return settings.send_daily_cap > 0 and sent_today(session) >= settings.send_daily_cap


def cap_message(settings: Settings) -> str:
    return (f"Daily limit of {settings.send_daily_cap} sent emails reached; it resets at "
            "00:00 UTC.")


def block_reason(session: Session, settings: Settings, company: Company) -> str | None:
    """Why the lead cannot be sent to right now (for the page), or None. SMTP is separate."""
    if company.business_status == CLOSED:
        return "This business is permanently closed."
    if status_of(get_review(session, company.id)) != SENDABLE_STATUS:
        return 'Mark the lead "to_contact" to send an email.'
    if cap_reached(session, settings):
        return cap_message(settings)
    return None


# --- the checked path -------------------------------------------------------------------------

def prepare(session: Session, settings: Settings, company_id: int, to: str,
            subject: str | None = None) -> Preview:
    """Apply every rule (FR-002) and build the exact message. Sends and stores nothing."""
    company = session.get(Company, company_id)
    if company is None:
        raise SendRefused("Unknown lead.", 404)
    problems = smtp_problems(settings)
    if problems:
        raise SendRefused("Sending is not configured: missing or invalid "
                          + ", ".join(problems) + ".", 400)
    if company.business_status == CLOSED:
        raise SendRefused("This business is permanently closed.", 409)
    if status_of(get_review(session, company_id)) != SENDABLE_STATUS:
        raise SendRefused('Only leads with status "to_contact" can be emailed.', 409)
    to = validate_recipient(to)
    entry = find_suppression(session, to)
    if entry is not None:
        raise SendRefused(f"{to} is on the suppression list ({entry.kind} {entry.value}, "
                          f"{entry.reason}, added {entry.added_at:%Y-%m-%d}).", 409)
    subject = validate_subject(subject if (subject or "").strip() else default_subject(company))
    draft = lead_draft(session, company)
    if not draft.strip():
        raise SendRefused("The draft is empty. Write a draft first.")
    if cap_reached(session, settings):
        raise SendRefused(cap_message(settings), 429)
    body = compose_body(draft, settings)
    return Preview(company=company, to=to, sender=sender_line(settings), subject=subject,
                   body=body, digest=digest(to, subject, body),
                   already_sent_at=already_sent(session, company_id))


def send_outreach(engine: Engine, sender: Sender, settings: Settings, company_id: int, to: str,
                  subject: str | None = None, *, expected_digest: str | None = None,
                  again: bool = False) -> OutreachMessage:
    """Send one confirmed message and record the attempt (sent or failed) with a `send` run.

    Raises SendRefused (nothing sent or stored) when a rule fails, when the message differs
    from the confirmed one, or when the lead was already emailed and `again` is not set.
    """
    with _LOCK, Session(engine) as session:
        preview = prepare(session, settings, company_id, to, subject)
        if expected_digest is not None and expected_digest != preview.digest:
            raise SendRefused("The message changed. Review it again.", 409)
        if preview.already_sent_at is not None and not again:
            raise SendRefused(f"This lead was already emailed on "
                              f"{preview.already_sent_at:%Y-%m-%d %H:%M} UTC. Tick "
                              '"send again" to send another message.', 409)
        run = Run(stage="send", query=f"company:{company_id}")
        session.add(run)
        session.commit()
        session.refresh(run)
        message = OutreachMessage(company_id=company_id, run_id=run.id, recipient=preview.to,
                                  subject=preview.subject, body=preview.body, status="sent")
        run.found = 1
        msg = build_message(settings, preview.to, preview.subject, preview.body)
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
        if message.status == "sent":
            set_status(session, company_id, "contacted")
        session.refresh(message)
        session.expunge(message)
        return message


def mark_replied(session: Session, company_id: int) -> None:
    if session.get(Company, company_id) is None:
        raise SendRefused("Unknown lead.", 404)
    if status_of(get_review(session, company_id)) != "contacted":
        raise SendRefused('Only "contacted" leads can be marked replied.', 409)
    set_status(session, company_id, "replied")
