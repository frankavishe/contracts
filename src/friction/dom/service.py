"""Conversion DOM stage: render eligible home pages, record DomAudit rows and sync DOM signals."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import and_
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, func, select

from friction.audit.robots import RobotsChecker
from friction.audit.signals import sync_signals
from friction.dom.detectors import (
    DOM_CODES,
    booking_provider,
    detect_dom,
    detect_stack,
    has_whatsapp,
)
from friction.dom.render import RenderedPage, Renderer, RenderError
from friction.models import Audit, Company, DomAudit, Run, utcnow
from friction.net import Pacer
from friction.progress import Progress, ShouldStop

BLOCKED = "blocked by robots.txt"


@dataclass
class DomOutcome:
    url: str
    page: RenderedPage | None = None
    stack: list[str] = field(default_factory=list)
    provider: str | None = None
    whatsapp: bool | None = None
    error: str | None = None


class DomAuditor:
    """Robots check, then render one company's home page and read its conversion facts."""

    def __init__(self, renderer: Renderer, *, robots: RobotsChecker | None = None,
                 pacer: Pacer | None = None, screenshot_dir: str | Path = "screenshots",
                 clock: Callable[[], datetime] = utcnow):
        self.renderer = renderer
        self.robots = robots
        self.pacer = pacer
        self.screenshot_dir = Path(screenshot_dir)
        self.clock = clock

    def check(self, company: Company, basic_audit: Audit) -> DomOutcome:
        url = basic_audit.final_url or basic_audit.requested_url or company.website or ""
        if self.robots is not None and not self.robots.allowed(url):
            return DomOutcome(url, error=BLOCKED)
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        shot = self.screenshot_dir / f"{company.id}-{self.clock():%Y%m%d%H%M%S}.png"
        if self.pacer is not None:
            self.pacer.wait()
        try:
            page = self.renderer.render(url, str(shot))
        except RenderError as exc:
            return DomOutcome(url, error=str(exc) or type(exc).__name__)
        return DomOutcome(url, page, detect_stack(page), booking_provider(page), has_whatsapp(page))


def select_dom_companies(session: Session, *, limit: int | None, company_id: int | None = None,
                         force: bool = False, stale_days: int = 7) -> list[tuple[Company, Audit]]:
    """Companies whose latest basic audit reached the home page (status < 400), with that audit."""
    latest = (select(Audit.company_id, func.max(Audit.audited_at).label("ts"))
              .group_by(Audit.company_id).subquery())
    stmt = (select(Company, Audit)
            .join(Audit, col(Audit.company_id) == col(Company.id))
            .join(latest, and_(latest.c.company_id == Audit.company_id,
                               latest.c.ts == Audit.audited_at))
            .where(col(Audit.http_status).is_not(None), col(Audit.http_status) < 400,
                   col(Company.website).is_not(None),
                   (Company.business_status != "CLOSED_PERMANENTLY")
                   | col(Company.business_status).is_(None)))
    if company_id is not None:
        stmt = stmt.where(Company.id == company_id)
    if not force:
        cutoff = utcnow() - timedelta(days=stale_days)
        recent = select(DomAudit.company_id).where(DomAudit.audited_at >= cutoff)
        stmt = stmt.where(col(Company.id).not_in(recent))
    stmt = stmt.order_by(col(Company.review_count).desc(), col(Company.id)).limit(limit)
    return [(c, a) for c, a in session.exec(stmt).all()]


def run_dom_audit(engine: Engine, auditor: DomAuditor, *, limit: int = 10,
                  company_id: int | None = None, force: bool = False,
                  stale_days: int = 7, progress: Progress | None = None,
                  should_stop: ShouldStop | None = None) -> Run:
    """Check eligible companies, one commit per company. One company's error does not fail the run."""
    with Session(engine) as session:
        query = f"company #{company_id}" if company_id is not None else f"limit={limit}"
        run = Run(stage="dom-audit", query=query + (" force" if force else ""))
        session.add(run)
        session.commit()
        session.refresh(run)
        notes: list[str] = []
        try:
            due = select_dom_companies(session, limit=limit, company_id=company_id,
                                       force=force, stale_days=stale_days)
            total, stopped = len(due), False
            if progress is not None:
                progress(0, total)
            for done, (company, basic) in enumerate(due, start=1):
                if should_stop is not None and should_stop():
                    stopped = True
                    break
                cid = company.id
                try:
                    out = auditor.check(company, basic)
                    page = out.page
                    dom = DomAudit(
                        company_id=cid, run_id=run.id, basic_audit_id=basic.id,
                        requested_url=out.url,
                        final_url=page.final_url if page else None,
                        http_status=page.status if page else None,
                        stack=out.stack, booking_provider=out.provider,
                        has_whatsapp=out.whatsapp,
                        screenshot_path=page.screenshot_path if page else None,
                        error=(out.error or "")[:500] or None,
                    )
                    session.add(dom)
                    session.flush()
                    if page is None:  # not checked: keep existing DOM signals
                        run.skipped += 1
                        notes.append(f"#{cid}: {out.error}")
                    else:
                        new, updated = sync_signals(session, cid, basic.id,
                                                    detect_dom(page, dom.id), owned=DOM_CODES)
                        run.found += 1
                        run.new += new
                        run.updated += updated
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
