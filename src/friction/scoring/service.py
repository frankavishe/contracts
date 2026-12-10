"""Score stage: compute and store one LeadScore per open company; rank them."""

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import exists, func
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from friction.models import Company, LeadReview, LeadScore, Run, Signal, utcnow
from friction.scoring.score import score_signals

CLOSED = "CLOSED_PERMANENTLY"


def _open_company():
    return (Company.business_status != CLOSED) | col(Company.business_status).is_(None)


def run_scoring(engine: Engine, *, company_id: int | None = None) -> Run:
    """Recompute scores from current signals. Re-runnable: one row per company (Constitution III)."""
    with Session(engine) as session:
        run = Run(stage="score",
                  query=f"company #{company_id}" if company_id is not None else "all")
        session.add(run)
        session.commit()
        session.refresh(run)
        try:
            companies = select(Company)
            sigs = select(Signal)
            rows = select(LeadScore)
            if company_id is not None:
                companies = companies.where(Company.id == company_id)
                sigs = sigs.where(Signal.company_id == company_id)
                rows = rows.where(LeadScore.company_id == company_id)
            by_company: dict[int, list[Signal]] = defaultdict(list)
            for sig in session.exec(sigs).all():
                by_company[sig.company_id].append(sig)
            existing = {r.company_id: r for r in session.exec(rows).all()}
            now = utcnow()
            for company in session.exec(companies).all():
                row = existing.get(company.id)
                if company.business_status == CLOSED:
                    if row is not None:
                        session.delete(row)
                    run.skipped += 1
                    continue
                scored = score_signals(by_company.get(company.id, []))
                if row is None:
                    row = LeadScore(company_id=company.id)
                    run.updated += 1
                elif row.score != scored.score:
                    run.updated += 1
                row.score, row.codes, row.run_id, row.scored_at = (
                    scored.score, scored.codes, run.id, now)
                session.add(row)
                run.found += 1
                run.new += scored.score > 0
            run.status = "success"
        except Exception as exc:
            session.rollback()
            run.status = "failed"
            run.error = str(exc)[:500]
            raise
        finally:
            run.finished_at = utcnow()
            session.add(run)
            session.commit()
            session.refresh(run)
            session.expunge(run)
        return run


@dataclass
class RankedLead:
    rank: int
    company: Company
    lead_score: LeadScore
    signals: list[Signal]  # contributing signals, in `lead_score.codes` order


def _ranked_query(min_score: int, *, code: str | None = None,
                  statuses: Collection[str] | None = None,
                  exclude_statuses: Collection[str] | None = None,
                  search: str | None = None):
    """Ranking (research R7 of 004) with the optional filters of 005 research R3."""
    stmt = (select(LeadScore, Company).join(Company)
            .where(LeadScore.score >= min_score, _open_company()))
    if statuses is not None or exclude_statuses is not None:
        status = func.coalesce(LeadReview.status, "new")
        stmt = stmt.outerjoin(LeadReview, col(LeadReview.company_id) == col(Company.id))
        if statuses is not None:
            stmt = stmt.where(status.in_(list(statuses)))
        if exclude_statuses is not None:
            stmt = stmt.where(status.not_in(list(exclude_statuses)))
    if search is not None:
        stmt = stmt.where(func.lower(Company.source_query) == search.lower())
    if code is not None:
        stmt = stmt.where(exists().where(col(Signal.company_id) == col(Company.id),
                                         col(Signal.code) == code))
    return stmt.order_by(col(LeadScore.score).desc(), col(Company.review_count).desc(),
                         col(Company.id))


def search_options(session: Session) -> list[tuple[str, int]]:
    """Discovery searches that found scored open leads, case-insensitive: (search, leads)."""
    key = func.lower(Company.source_query)
    stmt = (select(key, func.count()).select_from(LeadScore).join(Company)
            .where(LeadScore.score >= 1, _open_company(), col(Company.source_query).is_not(None))
            .group_by(key).order_by(func.count().desc(), key))
    return [(k, n) for k, n in session.exec(stmt).all()]


def count_leads(session: Session, *, min_score: int = 1, **filters) -> int:
    return len(session.exec(_ranked_query(min_score, **filters)).all())


def ranked_leads(session: Session, *, min_score: int = 1, limit: int | None = None,
                 code: str | None = None, statuses: Collection[str] | None = None,
                 exclude_statuses: Collection[str] | None = None,
                 search: str | None = None) -> list[RankedLead]:
    """Scored open companies, best first (research R7), with their contributing signals.

    `code` keeps companies with a stored signal of that code; `statuses`/`exclude_statuses`
    filter on the review status, where a company without a review counts as "new".
    """
    stmt = _ranked_query(min_score, code=code, statuses=statuses,
                         exclude_statuses=exclude_statuses, search=search)
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = session.exec(stmt).all()
    ids = [c.id for _, c in rows]
    sigs: dict[tuple[int, str], Signal] = {}
    if ids:
        for sig in session.exec(select(Signal).where(col(Signal.company_id).in_(ids))).all():
            sigs[(sig.company_id, sig.code)] = sig
    return [RankedLead(i, c, ls, [sigs[(c.id, k)] for k in ls.codes
                                   if (c.id, k) in sigs])
            for i, (ls, c) in enumerate(rows, start=1)]
