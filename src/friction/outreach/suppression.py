"""Suppression list: addresses and domains that must never be emailed (phase 8, research R1–R8).

`outreach/service.py` imports `find_suppression` from here; this module never imports
`outreach/service.py`, so there is no import cycle.
"""

import re

from sqlmodel import Session, col, select

from friction.audit.emails import found_emails
from friction.models import Company, ContactEmail, OutreachMessage, Suppression

REASONS = ("opt_out", "bounce", "manual")
MAX_NOTE = 500
MAX_ADDRESS = 254
MAX_DOMAIN = 253
SHARED_DOMAINS = frozenset({"gmail.com", "googlemail.com", "yahoo.com", "outlook.com",
                            "hotmail.com", "live.com", "icloud.com"})

_ADDRESS = re.compile(r"^[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[^@\s,;<>\"]+$")
_DOMAIN = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")

INVALID = "Enter an email address or a domain such as spa.co.tz."
NO_WWW = 'Enter the bare domain without "www.", e.g. spa.co.tz.'
NO_URL = "Enter the bare domain, e.g. spa.co.tz, not a web address."


def _valid_domain(value: str) -> bool:
    return len(value) <= MAX_DOMAIN and bool(_DOMAIN.match(value))


def normalize_value(raw: str) -> tuple[str, str]:
    """Return (value, kind) for an address or a bare domain, or raise ValueError (R2)."""
    value = (raw or "").strip().lower()
    if "@" in value:
        value = value.removeprefix("mailto:").split("?", 1)[0].strip()
        domain = value.rpartition("@")[2]
        if (len(value) > MAX_ADDRESS or not _ADDRESS.match(value)
                or not _valid_domain(domain)):
            raise ValueError(INVALID)
        return value, "address"
    if "://" in value or "/" in value:
        raise ValueError(NO_URL)
    if value.startswith("www."):
        raise ValueError(NO_WWW)
    if not _valid_domain(value):
        raise ValueError(INVALID)
    return value, "domain"


def _candidates(address: str) -> list[str]:
    """The address, its domain and each parent domain with at least two labels (R3)."""
    domain = address.rpartition("@")[2]
    labels = domain.split(".")
    return [address] + [".".join(labels[i:]) for i in range(len(labels) - 1)]


def _normalized_address(address: str) -> str | None:
    try:
        value, kind = normalize_value(address)
    except ValueError:
        return None
    return value if kind == "address" else None


def _best_match(candidates: list[str], entries: dict[str, Suppression]) -> Suppression | None:
    for value in candidates:  # address first, then the most specific domain
        if value in entries:
            return entries[value]
    return None


def suppression_map(session: Session, addresses) -> dict[str, Suppression]:
    """Map each suppressed address (lowercased as given) to its matching entry, in one query."""
    wanted: dict[str, list[str]] = {}
    for address in addresses:
        value = _normalized_address(address or "")
        if value is not None:
            wanted[(address or "").strip().lower()] = _candidates(value)
    every = {v for cands in wanted.values() for v in cands}
    if not every:
        return {}
    entries = {e.value: e for e in session.exec(
        select(Suppression).where(col(Suppression.value).in_(every))).all()}
    result = {}
    for key, cands in wanted.items():
        match = _best_match(cands, entries)
        if match is not None:
            result[key] = match
    return result


def find_suppression(session: Session, address: str) -> Suppression | None:
    """The entry that blocks this address, or None (FR-004)."""
    return suppression_map(session, [address]).get((address or "").strip().lower())


def add_suppression(session: Session, raw: str, reason: str, note: str | None = None,
                    company_id: int | None = None) -> tuple[Suppression, bool]:
    """Store an entry; an existing value is returned unchanged with False (FR-003)."""
    value, kind = normalize_value(raw)
    if reason not in REASONS:
        raise ValueError(f"Unknown reason {reason!r}. Use one of: {', '.join(REASONS)}.")
    note = (note or "").strip() or None
    if note is not None and len(note) > MAX_NOTE:
        raise ValueError(f"The note is longer than {MAX_NOTE} characters.")
    if company_id is not None and session.get(Company, company_id) is None:
        raise ValueError(f"Unknown lead {company_id}.")
    existing = session.exec(select(Suppression).where(Suppression.value == value)).first()
    if existing is not None:
        return existing, False
    entry = Suppression(value=value, kind=kind, reason=reason, note=note, company_id=company_id)
    session.add(entry)
    session.commit()
    session.refresh(entry)
    return entry, True


def remove_suppression(session: Session, raw: str) -> bool:
    try:
        value, _ = normalize_value(raw)
    except ValueError:
        return False
    entry = session.exec(select(Suppression).where(Suppression.value == value)).first()
    if entry is None:
        return False
    session.delete(entry)
    session.commit()
    return True


def remove_by_id(session: Session, entry_id: int) -> Suppression | None:
    entry = session.get(Suppression, entry_id)
    if entry is None:
        return None
    session.delete(entry)
    session.commit()
    return entry


def list_suppressions(session: Session, limit: int = 200) -> list[Suppression]:
    return list(session.exec(select(Suppression)
                             .order_by(col(Suppression.added_at).desc(),
                                       col(Suppression.id).desc())
                             .limit(limit)).all())


def domain_warning(entry: Suppression) -> str | None:
    """What a domain entry blocks (FR-012); None for addresses."""
    if entry.kind != "domain":
        return None
    text = f"Every address at {entry.value} and its subdomains is now blocked."
    if entry.value in SHARED_DOMAINS:
        text += (f" {entry.value} is a shared mail service: this blocks every business that "
                 "uses it.")
    return text


# --- recipient choice (R5) -------------------------------------------------------------------

def _last_recipient(session: Session, company_id: int) -> str | None:
    return session.exec(select(OutreachMessage.recipient)
                        .where(OutreachMessage.company_id == company_id)
                        .order_by(col(OutreachMessage.sent_at).desc(),
                                  col(OutreachMessage.id).desc())).first()


def best_sendable_email(session: Session, company_id: int) -> ContactEmail | None:
    emails = found_emails(session, company_id)
    blocked = suppression_map(session, [e.address for e in emails])
    return next((e for e in emails if e.address not in blocked), None)


def recipient_prefill(session: Session, company_id: int) -> str:
    """Last recipient if not suppressed, else the best sendable found email, else ""."""
    last = _last_recipient(session, company_id)
    if last and find_suppression(session, last) is None:
        return last
    best = best_sendable_email(session, company_id)
    return best.address if best else ""
