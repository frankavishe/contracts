"""Discovery stage: fetch places and upsert them as companies, recording a Run."""

from collections.abc import Iterable
from dataclasses import asdict

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from friction.discovery.places import Page
from friction.models import Company, Run, utcnow
from friction.progress import Progress, ShouldStop


def upsert_company(session: Session, result, source_query: str) -> bool:
    """Insert or update a company by place_id. Returns True if newly created."""
    existing = session.exec(select(Company).where(Company.place_id == result.place_id)).first()
    fields = asdict(result)
    if existing:
        for key, value in fields.items():
            setattr(existing, key, value)
        existing.last_seen_at = utcnow()
        session.add(existing)
        return False
    session.add(Company(**fields, source_query=source_query))
    return True


def run_discovery(engine: Engine, pages: Iterable[Page], *, keyword: str, location: str,
                  expected: int = 0, progress: Progress | None = None,
                  should_stop: ShouldStop | None = None) -> Run:
    """Consume pages, upserting each one in its own commit. Failure keeps saved pages.

    `progress(found, expected)` is called after each page; `should_stop()` before each one.
    """
    with Session(engine) as session:
        run = Run(stage="discover", query=keyword, location=location)
        session.add(run)
        session.commit()
        session.refresh(run)
        source_query = f"{keyword} in {location}"
        stopped = False
        try:
            if progress is not None:
                progress(0, expected)
            for page in pages:
                if should_stop is not None and should_stop():
                    stopped = True
                    break
                for result in page.results:
                    if upsert_company(session, result, source_query):
                        run.new += 1
                    else:
                        run.updated += 1
                run.found += len(page.results)
                run.skipped += page.invalid
                session.add(run)
                session.commit()
                if progress is not None:
                    progress(run.found, expected)
            run.status = "stopped" if stopped else "success"
        except Exception as exc:  # recorded, then re-raised for the CLI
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
