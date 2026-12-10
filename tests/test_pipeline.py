"""Shared pipeline stages: errors become StageError, results carry the summary lines."""

import pytest

from friction import pipeline
from friction.config import Settings
from friction.dom.render import BrowserMissing

from .test_scoring import seed


def test_discover_without_key_raises_exit_2(engine):
    with pytest.raises(pipeline.StageError) as err:
        pipeline.discover(engine, Settings(_env_file=None, GOOGLE_PLACES_API_KEY=""), "spa", "Arusha", limit=5)
    assert err.value.code == 2 and "GOOGLE_PLACES_API_KEY" in err.value.message


def test_dom_audit_browser_missing(engine):
    def missing(timeout):
        raise BrowserMissing("no chromium")

    with pytest.raises(pipeline.StageError) as err:
        pipeline.dom_audit(engine, Settings(_env_file=None), limit=5, make_renderer=missing)
    assert "playwright install chromium" in err.value.message


def test_score_summary(engine):
    seed(engine, "Slow", [("slow_mobile", 8)])
    result = pipeline.score(engine)
    assert result.run.stage == "score"
    assert result.lines[0].startswith(f"Run #{result.run.id}: scored=")


def test_mark_interrupted_only_running_runs(engine):
    from sqlmodel import Session, select

    from friction.models import Run

    with Session(engine) as s:
        s.add(Run(stage="audit", status="running", error="#3: timeout"))
        s.add(Run(stage="score", status="success"))
        s.commit()
    assert pipeline.mark_interrupted(engine) == 1
    assert pipeline.mark_interrupted(engine) == 0
    with Session(engine) as s:
        runs = {r.stage: r for r in s.exec(select(Run)).all()}
    assert runs["audit"].status == "interrupted" and runs["audit"].finished_at is not None
    assert runs["audit"].error.startswith("Stopped before it finished") and "#3" in runs["audit"].error
    assert runs["score"].status == "success"


def test_backlog_counts(engine):
    from sqlmodel import Session

    from friction.models import Audit, Company

    seed(engine, "Reached", [])  # audited now (no http_status): not due, not dom-eligible
    with Session(engine) as s:
        s.add(Company(place_id="new", name="Never audited"))
        ok = Company(place_id="ok", name="Site up", website="https://up.co.tz/")
        s.add(ok)
        s.flush()
        s.add(Audit(company_id=ok.id, http_status=200))
        s.commit()
    backlog = pipeline.backlog(Session(engine), Settings(_env_file=None))
    assert (backlog.not_audited, backlog.awaiting_dom) == (1, 1)


def test_dom_audit_stop_marks_summary(engine):
    from contextlib import nullcontext

    from sqlmodel import Session

    from friction.models import Audit, Company

    from .fakes import FakeRenderer

    with Session(engine) as s:
        ok = Company(place_id="ok", name="Site up", website="https://up.co.tz/")
        s.add(ok)
        s.flush()
        s.add(Audit(company_id=ok.id, http_status=200))
        s.commit()
    result = pipeline.dom_audit(engine, Settings(_env_file=None), limit=5,
                                make_renderer=lambda t: nullcontext(FakeRenderer({})),
                                should_stop=lambda: True)
    assert result.run.status == "stopped" and result.lines[0].endswith("(stopped)")
