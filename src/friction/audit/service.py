"""Audit stage: check company websites, record Audit rows and sync Signals, recording a Run."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import urljoin

import httpx
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from friction.audit.detectors import DETECTORS, Finding, detect
from friction.audit.emails import (
    EmailHit,
    extract_emails,
    find_contact_link,
    rank_emails,
    site_host,
    sync_emails,
)
from friction.audit.fetch import MAX_BYTES, SiteSnapshot, fetch_site
from friction.audit.pagespeed import PageSpeedClient, PageSpeedError
from friction.audit.robots import RobotsChecker
from friction.audit.signals import sync_signals
from friction.models import Audit, Company, Run, utcnow
from friction.net import request_with_retry
from friction.progress import Progress, ShouldStop

MAX_CONTACT_HOPS = 3  # same-site redirects followed for the contact page

AUDIT_CODES = frozenset(d.__name__ for d in DETECTORS)  # detector name == signal code


@dataclass
class AuditOutcome:
    snapshot: SiteSnapshot | None
    findings: list[Finding]
    notes: list[str] = field(default_factory=list)
    unchecked: frozenset[str] = frozenset()  # codes not evaluated: existing signals are kept
    emails: list[EmailHit] = field(default_factory=list)  # ranked; not signals (phase 7)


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
            return AuditOutcome(snap, [], ["blocked by robots.txt"], AUDIT_CODES)
        psi, notes = None, []
        if self.pagespeed is not None and snap.reachable:
            try:
                psi = self.pagespeed.run(snap.final_url or snap.requested_url)
            except PageSpeedError as exc:
                notes.append(str(exc))
        unchecked = frozenset({"slow_mobile"}) if snap.reachable and psi is None else frozenset()
        emails, email_notes = self._collect_emails(snap)
        return AuditOutcome(snap, detect(company, snap, psi), notes + email_notes, unchecked,
                            emails)

    def _collect_emails(self, snap: SiteSnapshot) -> tuple[list[EmailHit], list[str]]:
        """Home page addresses plus at most one same-site contact page (research R5)."""
        if snap.html is None:
            return [], []
        home = snap.final_url or snap.requested_url
        hits = extract_emails(snap.html, home)
        link = find_contact_link(snap.html, home)
        notes: list[str] = []
        if link is not None:
            html, final_url, problem = self._fetch_page(link)
            if html is not None:
                hits += extract_emails(html, final_url)
            else:
                notes.append(f"contact page {link}: {problem}")
        return rank_emails(hits, home), notes

    def _fetch_page(self, url: str) -> tuple[str | None, str, str | None]:
        """Fetch one page, following redirects only within its own site (FR-015, Principle I).

        Returns (html, final_url, problem). Another host is never requested.
        """
        host = site_host(url)
        for _ in range(MAX_CONTACT_HOPS + 1):
            if self.robots is not None and not self.robots.allowed(url):
                return None, url, "blocked by robots.txt"
            try:
                resp = request_with_retry(self.client, "GET", url, pacer=self.pacer,
                                          max_attempts=2, sleep=self.sleep,
                                          follow_redirects=False)
            except httpx.HTTPError as exc:
                return None, url, (str(exc) or type(exc).__name__)[:200]
            location = resp.headers.get("location")
            if not (resp.is_redirect and location):
                break
            url = urljoin(url, location).split("#", 1)[0]
            if site_host(url) != host:
                return None, url, f"redirected off-site ({site_host(url)})"
        else:
            return None, url, "too many redirects"
        ctype = resp.headers.get("content-type", "").lower()
        if not 200 <= resp.status_code < 300:
            return None, url, f"HTTP {resp.status_code}"
        if ctype and "html" not in ctype:
            return None, url, f"not HTML ({ctype[:50]})"
        return (resp.content[:MAX_BYTES].decode(resp.encoding or "utf-8", errors="replace"),
                url, None)


def select_companies(session: Session, *, limit: int | None, company_id: int | None = None,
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


def run_audit(engine: Engine, auditor: Auditor, *, limit: int = 20,
              company_id: int | None = None, force: bool = False,
              stale_days: int = 7, progress: Progress | None = None,
              should_stop: ShouldStop | None = None) -> Run:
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
            total, stopped = len(companies), False
            if progress is not None:
                progress(0, total)
            for done, company in enumerate(companies, start=1):
                if should_stop is not None and should_stop():
                    stopped = True
                    break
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
                    new, updated = sync_signals(session, cid, audit.id, outcome.findings,
                                                owned=AUDIT_CODES, unchecked=outcome.unchecked)
                    sync_emails(session, cid, audit.id, outcome.emails)
                    run.found += 1
                    run.new += new
                    run.updated += updated
                    notes.extend(f"#{cid}: {n}" for n in outcome.notes
                                 if n != "blocked by robots.txt")
                    session.add(run)
                    session.commit()
                except Exception as exc:  # noqa: BLE001  (isolate per-company failures, FR-010)
                    session.rollback()
                    run.skipped += 1
                    notes.append(f"#{cid}: {type(exc).__name__}: {exc}")
                if progress is not None:
                    progress(done, total)
            run.status = "stopped" if stopped else "success"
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
