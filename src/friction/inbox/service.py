"""Inbox intake: read the mailbox once, record each message once, suppress bounces and opt-outs.

Research R1 (matching), R6 (each message once), R7 (the run and its summary), R8 (suppressing).
Nothing here sends, moves, flags or deletes mail, and lead status is never changed (FR-016).
"""

import hashlib
import threading
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, func, select

from friction.config import Settings
from friction.inbox.classify import KINDS, Parsed, parse
from friction.inbox.mailbox import Mailbox, MailboxError, imap_problems, scrub_imap
from friction.models import InboxMessage, OutreachMessage, Run, utcnow
from friction.outreach.suppression import add_suppression
from friction.review.service import get_review, status_of

DEFAULT_LIMIT = 500
_LOCK = threading.Lock()
_REASON = {"bounce": "bounce", "opt_out": "opt_out"}


class InboxError(Exception):
    """The intake cannot start (settings missing). Nothing is read or stored."""


@dataclass
class InboxSummary:
    run_id: int | None = None
    read: int = 0
    already_processed: int = 0
    bounce: int = 0
    soft_bounce: int = 0
    opt_out: int = 0
    auto_reply: int = 0
    reply: int = 0
    unmatched: int = 0
    suppressed: list[tuple[str, str, int]] = field(default_factory=list)  # value, reason, lead
    already_suppressed: int = 0
    error: str | None = None
    nothing_sent: bool = False

    @property
    def matched(self) -> int:
        return sum(getattr(self, kind) for kind in KINDS)


NOTHING_SENT = "No outreach sent yet; nothing to match."


def not_configured(problems: list[str]) -> str:
    return "Inbox not configured: missing " + ", ".join(problems) + "."


def summary_lines(s: InboxSummary) -> list[str]:
    """The summary, worded the same for the CLI and the dashboard (contracts/cli.md)."""
    lines = [(f"Inbox checked (run #{s.run_id}): {s.read} read, "
              f"{s.already_processed} already processed."),
             (f"  bounces {s.bounce}, soft bounces {s.soft_bounce}, opt-outs {s.opt_out}, "
              f"auto-replies {s.auto_reply}, replies {s.reply}, unmatched {s.unmatched}"),
             f"  suppressed {len(s.suppressed)} new, {s.already_suppressed} already suppressed"]
    lines += [f"  Suppressed {value} ({reason}, lead #{lead})."
              for value, reason, lead in s.suppressed]
    return lines


# --- matching (R1) ---------------------------------------------------------------------------

def _newest_sent(session: Session, *where) -> OutreachMessage | None:
    return session.exec(select(OutreachMessage)
                        .where(OutreachMessage.status == "sent", *where)
                        .order_by(col(OutreachMessage.sent_at).desc(),
                                  col(OutreachMessage.id).desc())).first()


def _by_recipient(session: Session, addresses) -> OutreachMessage | None:
    addresses = [a.lower() for a in addresses if a]
    if not addresses:
        return None
    return _newest_sent(session, func.lower(OutreachMessage.recipient).in_(addresses))


def _match(session: Session, parsed: Parsed) -> OutreachMessage | None:
    """Threading first, then the failed recipients (bounces) or the sender (others)."""
    if parsed.kind not in KINDS:
        return None
    if parsed.references:
        found = _newest_sent(session, col(OutreachMessage.message_id).in_(parsed.references))
        if found is not None:
            return found
    if parsed.kind in ("bounce", "soft_bounce"):
        return _by_recipient(session, [address for address, _ in parsed.failed])
    return _by_recipient(session, [parsed.sender])


def _was_sent_to(session: Session, address: str) -> bool:
    return _by_recipient(session, [address]) is not None


# --- suppressing (R8) ------------------------------------------------------------------------

def _suppress(session: Session, row: InboxMessage, match: OutreachMessage, parsed: Parsed,
              summary: InboxSummary) -> tuple[list[str], int]:
    """Suppress the message's targets; returns (new entry values, count already suppressed)."""
    when = f"{row.received_at:%Y-%m-%d}"
    if parsed.kind == "bounce":
        targets = [(address, f"bounce {status}, inbox message {when}")
                   for address, status in parsed.failed if _was_sent_to(session, address)]
    elif parsed.kind == "opt_out":
        note = f"opt-out reply, inbox message {when}"
        targets = [(parsed.sender, note)] if parsed.sender else []
        if match.recipient.lower() != (parsed.sender or ""):
            targets.append((match.recipient, note))
    else:
        return [], 0
    reason = _REASON[parsed.kind]
    added, already = [], 0
    for address, note in targets:
        try:
            entry, created = add_suppression(session, address, reason, note=note,
                                             company_id=match.company_id)
        except ValueError:  # not a valid address: nothing to suppress
            continue
        if created:
            added.append(entry.value)
            summary.suppressed.append((entry.value, reason, match.company_id))
        else:
            already += 1
    summary.already_suppressed += already
    return added, already


# --- the check (R6, R7) ----------------------------------------------------------------------

def _parse(raw: bytes) -> Parsed | None:
    try:
        return parse(raw)
    except Exception:  # noqa: BLE001  (an unreadable message is stored unmatched, not fatal)
        return None


def _handle(session: Session, run_id: int, raw: bytes, summary: InboxSummary) -> None:
    parsed = _parse(raw)
    key = parsed.key if parsed else "sha256:" + hashlib.sha256(raw).hexdigest()
    if session.exec(select(InboxMessage.id).where(InboxMessage.key == key)).first():
        summary.already_processed += 1
        return
    match = _match(session, parsed) if parsed else None
    now = utcnow()
    if match is None:
        row = InboxMessage(key=key, run_id=run_id, examined_at=now)
    else:
        status = parsed.failed[0][1] if parsed.kind == "bounce" and parsed.failed else None
        row = InboxMessage(key=key, run_id=run_id, examined_at=now, company_id=match.company_id,
                           outreach_message_id=match.id, kind=parsed.kind, sender=parsed.sender,
                           subject=parsed.subject,
                           received_at=parsed.received_at or now,
                           excerpt=parsed.excerpt or None, status_code=status)
    session.add(row)
    try:
        session.flush()
    except IntegrityError:  # another check stored it first
        session.rollback()
        summary.already_processed += 1
        return
    if match is None:
        session.commit()
        summary.unmatched += 1
        return
    added, already = _suppress(session, row, match, parsed, summary)  # commits the row with it
    if added or already:
        row.suppressed, row.already_suppressed = added, already
        session.add(row)
    session.commit()
    setattr(summary, parsed.kind, getattr(summary, parsed.kind) + 1)


def first_send_date(session: Session) -> date | None:
    first = session.exec(select(func.min(OutreachMessage.sent_at))
                         .where(OutreachMessage.status == "sent")).one()
    if first is None:
        return None
    return first.date() if isinstance(first, datetime) else datetime.fromisoformat(first).date()


def check_inbox(engine: Engine, mailbox: Mailbox, settings: Settings, since: date | None = None,
                limit: int = DEFAULT_LIMIT) -> InboxSummary:
    """Read up to `limit` messages received on or after `since` and handle each new one once."""
    problems = imap_problems(settings)
    if problems:
        raise InboxError(not_configured(problems))
    with _LOCK, Session(engine) as session:
        if since is None:
            since = first_send_date(session)
            if since is None:
                return InboxSummary(nothing_sent=True)
        run = Run(stage="inbox", query=f"since:{since}")
        session.add(run)
        session.commit()
        session.refresh(run)
        run_id = run.id
        summary = InboxSummary(run_id=run_id)
        unexpected = None
        try:
            for raw in mailbox.messages(since, limit):
                summary.read += 1
                _handle(session, run_id, raw, summary)
        except MailboxError as exc:
            summary.error = scrub_imap(str(exc), settings)
        except Exception as exc:  # noqa: BLE001  (recorded on the run, then re-raised)
            session.rollback()
            unexpected = exc
            summary.error = scrub_imap(f"{type(exc).__name__}: {exc}", settings)
        run = session.get(Run, run_id)
        run.found, run.new = summary.read, summary.matched
        run.skipped, run.updated = summary.already_processed, len(summary.suppressed)
        run.status = "failed" if summary.error else "success"
        run.error = summary.error
        run.finished_at = utcnow()
        session.add(run)
        session.commit()
        if unexpected is not None:
            raise unexpected
        return summary


def run_summary(session: Session, run_id: int) -> InboxSummary | None:
    """The summary of a past `inbox` run, rebuilt from its rows; None for any other run."""
    run = session.get(Run, run_id)
    if run is None or run.stage != "inbox":
        return None
    summary = InboxSummary(run_id=run.id, read=run.found, already_processed=run.skipped,
                           error=run.error)
    rows = session.exec(select(InboxMessage).where(InboxMessage.run_id == run_id)
                        .order_by(col(InboxMessage.id))).all()
    for row in rows:
        if row.company_id is None or row.kind not in KINDS:
            summary.unmatched += 1
            continue
        setattr(summary, row.kind, getattr(summary, row.kind) + 1)
        if row.kind not in _REASON:
            continue
        summary.suppressed += [(v, _REASON[row.kind], row.company_id) for v in row.suppressed]
        summary.already_suppressed += row.already_suppressed
    return summary


# --- views (US3) -----------------------------------------------------------------------------

def lead_inbox(session: Session, company_id: int) -> list[InboxMessage]:
    return list(session.exec(select(InboxMessage).where(InboxMessage.company_id == company_id)
                             .order_by(col(InboxMessage.received_at).desc(),
                                       col(InboxMessage.id).desc())).all())


def recent_inbox(session: Session, limit: int = 100,
                 company_id: int | None = None) -> list[InboxMessage]:
    query = select(InboxMessage).where(col(InboxMessage.company_id).is_not(None))
    if company_id is not None:
        query = query.where(InboxMessage.company_id == company_id)
    return list(session.exec(query.order_by(col(InboxMessage.received_at).desc(),
                                            col(InboxMessage.id).desc()).limit(limit)).all())


def reply_received(session: Session, company_id: int) -> InboxMessage | None:
    """The newest reply after the lead's last send, while the lead is still `contacted`."""
    if status_of(get_review(session, company_id)) != "contacted":
        return None
    last = _newest_sent(session, OutreachMessage.company_id == company_id)
    if last is None:
        return None
    return session.exec(select(InboxMessage)
                        .where(InboxMessage.company_id == company_id,
                               InboxMessage.kind == "reply",
                               col(InboxMessage.received_at) > last.sent_at)
                        .order_by(col(InboxMessage.received_at).desc(),
                                  col(InboxMessage.id).desc())).first()
