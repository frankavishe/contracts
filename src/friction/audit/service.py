"""Audit stage: check company websites, record Audit rows and sync Signals, recording a Run."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta

import httpx
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from friction.audit.detectors import DETECTORS, Finding, detect
from friction.audit.fetch import SiteSnapshot, fetch_site
from friction.audit.pagespeed import PageSpeedClient, PageSpeedError
from friction.audit.robots import RobotsChecker
from friction.models import Audit, Company, Run, Signal, utcnow

ALL_CODES = frozenset(d.__name__ for d in DETECTORS)  # detector name == signal code


@dataclass
class AuditOutcome:
    snapshot: SiteSnapshot | None
    findings: list[Finding]
    notes: list[str] = field(default_factory=list)
    unchecked: frozenset[str] = frozenset()  # codes not evaluated: existing signals are kept


class Auditor:
    """Runs fetch, robots, PageSpeed and the detectors for one company."""

    def __init__(self, client: httpx.Client, *, robots: RobotsChecker | None = None,
                 pagespeed: PageSpeedClient | None = None, pacer=None,
                 sleep: Callable[[float], None] = time.sleep):
        self.client = client
        self.robots = robots
        self.pagespeed = pagespeed
        self.pacer = pacer
        self.sleep = sleep

    def audit(self, company: Company) -> AuditOutcome:
        if not company.website:
            return AuditOutcome(None, detect(company, None, None))
        snap = fetch_site(self.client, company.website, self.robots, self.pacer, self.sleep)
        if snap.blocked_by_robots:
            return AuditOutcome(snap, [], ["blocked by robots.txt"], ALL_CODES)
        psi, notes = None, []
        if self.pagespeed is not None and snap.reachable:
            try:
                psi = self.pagespeed.run(snap.final_url or snap.requested_url)
            except PageSpeedError as exc:
                notes.append(str(exc))
        unchecked = frozenset({"slow_mobile"}) if snap.reachable and psi is None else frozenset()
        return AuditOutcome(snap, detect(company, snap, psi), notes, unchecked)


def select_companies(session: Session, *, limit: int, company_id: int | None = None,
                     force: bool = False, stale_days: int = 7) -> list[Company]:
    """Companies due for an audit: not permanently closed and not audited recently."""
    stmt = select(Company).where((Company.business_status != "CLOSED_PERMANENTLY")
                                 | col(Company.business_status).is_(None))
    if company_id is not None:
        stmt = stmt.where(Company.id == company_id)
    if not force:
        cutoff = utcnow() - timedelta(days=stale_days)
        recent = select(Audit.company_id).where(Audit.audited_at >= cutoff)
        stmt = stmt.where(col(Company.id).not_in(recent))
    stmt = stmt.order_by(col(Company.review_count).desc(), col(Company.id)).limit(limit)
    return list(session.exec(stmt).all())


def sync_signals(session: Session, company_id: int, audit_id: int,
                 outcome: AuditOutcome) -> tuple[int, int]:
    """Upsert detected signals and delete ones no longer detected. Returns (new, updated)."""
    existing = {s.code: s for s in session.exec(
        select(Signal).where(Signal.company_id == company_id)).all()}
    new = updated = 0
    for f in outcome.findings:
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
        if code not in outcome.unchecked:
            session.delete(sig)
    return new, updated


def run_audit(engine: Engine, auditor: Auditor, *, limit: int = 20,
              company_id: int | None = None, force: bool = False,
              stale_days: int = 7) -> Run:
    """Audit due companies, one commit per company. One company's error does not fail the run."""
    with Session(engine) as session:
        query = f"company #{company_id}" if company_id is not None else f"limit={limit}"
        run = Run(stage="audit", query=query + (" force" if force else ""))
        session.add(run)
        session.commit()
        session.refresh(run)
        notes: list[str] = []
        try:
            companies = select_companies(session, limit=limit, company_id=company_id,
                                         force=force, stale_days=stale_days)
            for company in companies:
                cid = company.id
                try:
                    outcome = auditor.audit(company)
                    snap = outcome.snapshot
                    errors = [e for e in (snap.error, snap.ssl_error) if e] if snap else []
                    audit = Audit(
                        company_id=cid, run_id=run.id,
                        requested_url=snap.requested_url if snap else None,
                        final_url=snap.final_url if snap else None,
                        http_status=snap.status if snap else None,
                        error="; ".join(errors + outcome.notes)[:500] or None,
                    )
                    session.add(audit)
                    session.flush()
                    new, updated = sync_signals(session, cid, audit.id, outcome)
                    run.found += 1
                    run.new += new
                    run.updated += updated
                    notes.extend(f"#{cid}: {n}" for n in outcome.notes
                                 if n != "blocked by robots.txt")
                    session.add(run)
                    session.commit()
                except Exception as exc:  # isolate per-company failures (FR-010)
                    session.rollback()
                    run.skipped += 1
                    notes.append(f"#{cid}: {type(exc).__name__}: {exc}")
            run.status = "success"
        except Exception as exc:
            session.rollback()
            run.status = "failed"
            notes.append(str(exc))
            raise
        finally:
            run.error = "; ".join(notes)[:500] or None
            run.finished_at = utcnow()
            session.add(run)
            session.commit()
            session.refresh(run)
            session.expunge(run)
        return run
