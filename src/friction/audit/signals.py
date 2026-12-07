"""Signal sync shared by the audit stages (Constitution III).

Each stage owns a fixed set of signal codes and only inserts, updates or deletes those, so one
stage's re-run never prunes another stage's signals.
"""

from collections.abc import Iterable

from sqlmodel import Session, select

from friction.audit.detectors import Finding
from friction.models import Signal, utcnow


def sync_signals(session: Session, company_id: int, audit_id: int, findings: Iterable[Finding],
                 *, owned: frozenset[str],
                 unchecked: frozenset[str] = frozenset()) -> tuple[int, int]:
    """Upsert detected owned signals and delete owned ones no longer detected.

    Codes in `unchecked` were not evaluated this time, so their existing signals are kept.
    Returns (new, updated).
    """
    existing = {s.code: s for s in session.exec(
        select(Signal).where(Signal.company_id == company_id)).all() if s.code in owned}
    new = updated = 0
    for f in findings:
        if f.code not in owned:
            raise ValueError(f"signal {f.code!r} is not owned by this stage")
        sig = existing.pop(f.code, None)
        if sig is None:
            session.add(Signal(company_id=company_id, audit_id=audit_id, code=f.code,
                               severity=f.severity, evidence=dict(f.evidence)))
            new += 1
        else:
            sig.severity, sig.evidence, sig.audit_id = f.severity, dict(f.evidence), audit_id
            sig.detected_at = utcnow()
            session.add(sig)
            updated += 1
    for code, sig in existing.items():
        if code not in unchecked:
            session.delete(sig)
    return new, updated
