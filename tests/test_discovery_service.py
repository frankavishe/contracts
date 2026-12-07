import pytest
from sqlmodel import Session, select

from friction.discovery.places import Page, PlaceResult, PlacesError
from friction.discovery.service import run_discovery
from friction.models import Company, Run


def pages(*specs):
    return [Page(results=[PlaceResult(place_id=pid, name=f"Co {pid}", review_count=rc)
                          for pid, rc in spec], invalid=0) for spec in specs]


def test_first_run_inserts(engine):
    run = run_discovery(engine, pages([("A", 10), ("B", 5)], [("C", 1)]),
                        keyword="clinic", location="Dar")
    assert (run.status, run.found, run.new, run.updated) == ("success", 3, 3, 0)
    with Session(engine) as s:
        assert len(s.exec(select(Company)).all()) == 3
        assert s.exec(select(Company)).first().source_query == "clinic in Dar"


def test_rerun_is_idempotent_and_updates(engine):
    run_discovery(engine, pages([("A", 10), ("B", 5)]), keyword="clinic", location="Dar")
    with Session(engine) as s:
        before = s.exec(select(Company).where(Company.place_id == "A")).one().last_seen_at
    run = run_discovery(engine, pages([("A", 42), ("B", 5)]), keyword="clinic", location="Dar")
    assert (run.new, run.updated) == (0, 2)
    with Session(engine) as s:
        companies = s.exec(select(Company)).all()
        assert len(companies) == 2
        a = s.exec(select(Company).where(Company.place_id == "A")).one()
        assert a.review_count == 42
        assert a.last_seen_at >= before


def test_failure_keeps_saved_pages_and_marks_failed(engine):
    def failing():
        yield from pages([("A", 1)])
        raise PlacesError("Places API error 503")

    with pytest.raises(PlacesError):
        run_discovery(engine, failing(), keyword="clinic", location="Dar")
    with Session(engine) as s:
        assert len(s.exec(select(Company)).all()) == 1
        run = s.exec(select(Run)).one()
        assert run.status == "failed" and "503" in run.error and run.finished_at
