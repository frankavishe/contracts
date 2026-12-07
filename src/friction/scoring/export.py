"""Export stage: re-score, then write the ranked leads to a disposable CSV (research R4–R6).

Phase 5: adds the review status and note, uses edited drafts and leaves out rejected leads.
"""

import csv
import io
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TextIO

from sqlalchemy.engine import Engine
from sqlmodel import Session

from friction.models import LeadReview, Run, utcnow
from friction.review.service import effective_draft, get_reviews, status_of
from friction.scoring.drafts import problem_summary
from friction.scoring.service import RankedLead, count_leads, ranked_leads, run_scoring

COLUMNS = ["rank", "company_id", "name", "category", "address", "phone", "website", "maps_url",
           "rating", "review_count", "score", "codes", "problems", "draft", "status", "note"]

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
EXCLUDED_STATUSES = ("rejected",)


def safe_cell(value):
    """Keep spreadsheets from running third-party text as a formula (OWASP CSV injection)."""
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def lead_row(lead: RankedLead, review: LeadReview | None = None) -> list:
    c = lead.company
    return [lead.rank, c.id, c.name, c.category, c.address, c.phone, c.website, c.maps_url,
            c.rating, c.review_count, lead.lead_score.score, "; ".join(lead.lead_score.codes),
            problem_summary(lead.signals), effective_draft(c, lead.signals, review),
            status_of(review), review.note if review is not None else None]


def write_rows(fh: TextIO, rows: Iterable[list]) -> int:
    """Write the header and rows to an open text stream; return the number of rows."""
    writer = csv.writer(fh, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    n = 0
    for row in rows:
        writer.writerow([safe_cell(v) for v in row])
        n += 1
    return n


def write_csv(path: str | Path, rows: Iterable[list]) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        return write_rows(fh, rows)


def _export(engine: Engine, query: str, write: Callable[[Iterable[list]], int], *,
            min_score: int, limit: int) -> Run:
    """Re-score (its own `score` run), then write the top non-rejected leads as one run."""
    run_scoring(engine)
    with Session(engine) as session:
        run = Run(stage="export", query=query)
        session.add(run)
        session.commit()
        session.refresh(run)
        try:
            leads = ranked_leads(session, min_score=min_score, limit=limit,
                                 exclude_statuses=EXCLUDED_STATUSES)
            reviews = get_reviews(session, (lead.company.id for lead in leads))
            run.found = write(lead_row(lead, reviews.get(lead.company.id)) for lead in leads)
            total = count_leads(session, min_score=min_score, exclude_statuses=EXCLUDED_STATUSES)
            run.skipped = max(total - run.found, 0)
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


def run_export(engine: Engine, path: str | Path, *, min_score: int = 1, limit: int = 50) -> Run:
    """Write the CSV file. Nothing is sent anywhere."""
    return _export(engine, str(path), lambda rows: write_csv(path, rows),
                   min_score=min_score, limit=limit)


def export_csv_bytes(engine: Engine, *, min_score: int = 1,
                     limit: int = 50) -> tuple[Run, bytes]:
    """The same CSV in memory, for the dashboard download (UTF-8 with BOM)."""
    buf = io.StringIO(newline="")
    run = _export(engine, "download", lambda rows: write_rows(buf, rows),
                  min_score=min_score, limit=limit)
    return run, ("﻿" + buf.getvalue()).encode("utf-8")
