"""Export stage: re-score, then write the ranked leads to a disposable CSV (research R4–R6)."""

import csv
from collections.abc import Iterable
from pathlib import Path

from sqlalchemy.engine import Engine
from sqlmodel import Session

from friction.models import Run, utcnow
from friction.scoring.drafts import outreach_draft, problem_summary
from friction.scoring.service import RankedLead, count_leads, ranked_leads, run_scoring

COLUMNS = ["rank", "company_id", "name", "category", "address", "phone", "website", "maps_url",
           "rating", "review_count", "score", "codes", "problems", "draft"]

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value):
    """Keep spreadsheets from running third-party text as a formula (OWASP CSV injection)."""
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def lead_row(lead: RankedLead) -> list:
    c = lead.company
    return [lead.rank, c.id, c.name, c.category, c.address, c.phone, c.website, c.maps_url,
            c.rating, c.review_count, lead.lead_score.score, "; ".join(lead.lead_score.codes),
            problem_summary(lead.signals), outreach_draft(c, lead.signals)]


def write_csv(path: str | Path, rows: Iterable[list]) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, lineterminator="\r\n")
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow([safe_cell(v) for v in row])
            n += 1
    return n


def run_export(engine: Engine, path: str | Path, *, min_score: int = 1, limit: int = 50) -> Run:
    """Re-score (its own `score` run), then write the top leads. Nothing is sent anywhere."""
    run_scoring(engine)
    with Session(engine) as session:
        run = Run(stage="export", query=str(path))
        session.add(run)
        session.commit()
        session.refresh(run)
        try:
            leads = ranked_leads(session, min_score=min_score, limit=limit)
            run.found = write_csv(path, (lead_row(lead) for lead in leads))
            run.skipped = max(count_leads(session, min_score=min_score) - run.found, 0)
            run.status = "success"
        except Exception as exc:
            session.rollback()
            run.status = "failed"
            run.error = f"{type(exc).__name__}: {exc}"[:500]
            raise
        finally:
            run.finished_at = utcnow()
            session.add(run)
            session.commit()
            session.refresh(run)
            session.expunge(run)
        return run
