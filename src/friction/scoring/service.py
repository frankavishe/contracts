"""Score stage: compute and store one LeadScore per open company; rank them."""

from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from friction.models import Company, LeadScore, Run, Signal, utcnow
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


def _ranked_query(min_score: int):
    return (select(LeadScore, Company).join(Company)
            .where(LeadScore.score >= min_score, _open_company())
            .order_by(col(LeadScore.score).desc(), col(Company.review_count).desc(),
                      col(Company.id)))


def count_leads(session: Session, *, min_score: int = 1) -> int:
    return len(session.exec(_ranked_query(min_score)).all())


def ranked_leads(session: Session, *, min_score: int = 1,
                 limit: int | None = None) -> list[RankedLead]:
    """Scored open companies, best first (research R7), with their contributing signals."""
    stmt = _ranked_query(min_score)
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = session.exec(stmt).all()
    ids = [c.id for _, c in rows]
    sigs: dict[tuple[int, str], Signal] = {}
    if ids:
        for sig in session.exec(select(Signal).where(col(Signal.company_id).in_(ids))).all():
            sigs[(sig.company_id, sig.code)] = sig
    return [RankedLead(i, c, ls, [sigs[(c.id, code)] for code in ls.codes
                                   if (c.id, code) in sigs])
            for i, (ls, c) in enumerate(rows, start=1)]
