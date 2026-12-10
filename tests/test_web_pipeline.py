"""Dashboard pipeline page: buttons that run discover / audit / dom-audit / score."""

import threading
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from friction.config import Settings
from friction.models import Run
from friction.pipeline import Backlog, StageError, StageResult
from friction.web.jobs import DONE, FAILED, PENDING, JobRunner

SAME = {"Origin": "http://testserver"}
EVIL = {"Origin": "http://evil.example"}


class FakeStages:
    """Records calls in order; `fail` names a stage that raises StageError."""

    def __init__(self, fail: str | None = None, stop_on: str | None = None,
                 backlog=(0, 0)):
        self.calls: list[tuple] = []
        self.fail = fail
        self.stop_on = stop_on
        self._backlog = Backlog(*backlog)

    def _done(self, name, *args, progress=None, should_stop=None):
        self.calls.append((name, *args))
        if name == self.fail:
            raise StageError(f"{name} broke")
        status = "stopped" if name == self.stop_on else "success"
        if progress is not None:
            progress(1, 3)
        return StageResult(Run(stage=name, status=status), [f"{name} ok"], [f"{name} note"])

    def discover(self, engine, settings, keyword, location, *, limit, **hooks):
        return self._done("discover", keyword, location, limit, **hooks)

    def audit(self, engine, settings, *, limit, force, **hooks):
        return self._done("audit", limit, force, **hooks)

    def dom_audit(self, engine, settings, *, limit, force, **hooks):
        return self._done("dom-audit", limit, force, **hooks)

    def score(self, engine):
        return self._done("score")

    def backlog(self, session, settings):
        return self._backlog


def make_client(engine, stages, runner=None, **settings):
    from friction.web.app import create_app
    app = create_app(engine, Settings(_env_file=None, **settings), stages=stages,
                     runner=runner or JobRunner(background=False))
    return TestClient(app, follow_redirects=False)


def post(client, headers=SAME, **form):
    return client.post("/pipeline/run", data=form, headers=headers)


@pytest.fixture
def stages():
    return FakeStages()


@pytest.fixture
def client(engine, stages):
    return make_client(engine, stages)


def test_page_shows_forms_runs_and_missing_keys(engine, client):
    with Session(engine) as s:
        s.add(Run(stage="discover", query="dentist", location="Arusha", status="success",
                  found=7, new=4, updated=3))
        s.commit()
    r = client.get("/pipeline")
    assert r.status_code == 200
    assert "Find new leads" in r.text and 'value="dom-audit"' in r.text
    assert "dentist @ Arusha" in r.text and "7/4/3" in r.text
    assert "GOOGLE_PLACES_API_KEY" in r.text and "PAGESPEED_API_KEY" in r.text
    assert 'http-equiv="refresh"' not in r.text
    assert 'href="/pipeline"' in client.get("/").text  # header link


def test_keys_set_hides_notice(engine, stages):
    client = make_client(engine, stages, GOOGLE_PLACES_API_KEY="k", PAGESPEED_API_KEY="p")
    assert "Not set in" not in client.get("/pipeline").text


def test_run_all_runs_four_stages_in_order(client, stages):
    r = post(client, action="all", keyword=" dentist ", location="Arusha", limit="15",
             audit_limit="30")
    assert r.status_code == 303 and r.headers["location"] == "/pipeline"
    assert stages.calls == [("discover", "dentist", "Arusha", 15), ("audit", 30, False),
                            ("dom-audit", 30, False), ("score",)]
    page = client.get("/pipeline").text
    assert "done" in page and "discover ok" in page and "score note" in page
    assert "See the leads" in page


@pytest.mark.parametrize(("action", "expected"), [
    ("audit", [("audit", 20, True)]),
    ("dom-audit", [("dom-audit", 20, True)]),
    ("score", [("score",)]),
])
def test_single_stage(client, stages, action, expected):
    assert post(client, action=action, force="1").status_code == 303
    assert stages.calls == expected


def test_discover_alone(client, stages):
    assert post(client, action="discover", keyword="spa", location="Zanzibar",
                limit="5").status_code == 303
    assert stages.calls == [("discover", "spa", "Zanzibar", 5)]


def test_failed_step_stops_the_job(engine):
    stages = FakeStages(fail="audit")
    client = make_client(engine, stages)
    post(client, action="all", keyword="spa", location="Arusha")
    assert [c[0] for c in stages.calls] == ["discover", "audit"]
    page = client.get("/pipeline").text
    assert "audit broke" in page and "failed" in page and "See the leads" not in page


@pytest.mark.parametrize("form", [
    {"action": "explode"},
    {"action": "all", "keyword": "", "location": "Arusha"},
    {"action": "discover", "keyword": "spa", "location": " "},
    {"action": "all", "keyword": "spa", "location": "Arusha", "limit": "61"},
    {"action": "audit", "audit_limit": "0"},
    {"action": "audit", "audit_limit": "many"},
])
def test_bad_input_is_400_and_runs_nothing(client, stages, form):
    r = post(client, **form)
    assert r.status_code == 400
    assert 'class="error"' in r.text
    assert stages.calls == []


def test_cross_origin_refused(client, stages):
    assert post(client, headers=EVIL, action="score").status_code == 403
    assert stages.calls == []


def test_busy_runner_refuses_and_page_refreshes(engine, stages):
    release = threading.Event()
    blocking = SimpleNamespace(
        score=lambda engine: release.wait(5) and StageResult(Run(stage="score"), ["score ok"]),
        backlog=lambda session, settings: Backlog(0, 0))
    runner = JobRunner(background=True)
    client = make_client(engine, blocking, runner=runner)
    try:
        assert post(client, action="score").status_code == 303
        assert runner.busy
        page = client.get("/pipeline").text
        assert 'http-equiv="refresh"' in page and "<fieldset disabled>" in page
        r = post(client, action="score")
        assert r.status_code == 409 and "already running" in r.text
    finally:
        release.set()
    for _ in range(100):
        if not runner.busy:
            break
        threading.Event().wait(0.02)
    assert not runner.busy and runner.job.steps[0].status == DONE


def test_runner_unexpected_error_marks_step_failed():
    runner = JobRunner(background=False)

    def boom():
        raise RuntimeError("bug")

    assert runner.start("job", [("one", lambda ctx: boom()), ("two", lambda ctx: boom())])
    steps = runner.job.steps
    assert steps[0].status == FAILED and "RuntimeError: bug" in steps[0].error
    assert steps[1].status == PENDING
    assert not runner.busy and runner.start("again", [])


def test_stopped_stage_stops_the_job(engine):
    stages = FakeStages(stop_on="audit")
    client = make_client(engine, stages)
    post(client, action="all", keyword="spa", location="Arusha")
    assert [c[0] for c in stages.calls] == ["discover", "audit"]
    page = client.get("/pipeline").text
    assert "stopped" in page and "See the leads" in page


def test_stop_button_between_and_during_steps():
    runner = JobRunner(background=False)
    seen = []

    def first(ctx):
        ctx.progress(2, 5)
        runner.stop()  # pressed while the first step runs
        seen.append(ctx.should_stop())
        return StageResult(Run(stage="audit"), ["first ok"])

    runner.start("job", [("one", first), ("two", lambda ctx: seen.append("ran"))])
    job = runner.job
    assert seen == [True]  # the second step never ran
    assert job.steps[0].status == DONE and (job.steps[0].done, job.steps[0].total) == (2, 5)
    assert job.steps[1].status == PENDING
    assert job.outcome == "stopped" and not runner.stop()
    assert runner.start("again", [("x", lambda ctx: StageResult(Run(stage="score")))])
    assert runner.job.outcome == DONE  # the stop flag was cleared


def test_stop_route(engine, stages):
    client = make_client(engine, stages)
    assert client.post("/pipeline/stop", headers=EVIL).status_code == 403
    r = client.post("/pipeline/stop", headers=SAME)
    assert r.status_code == 303  # nothing running: harmless


def test_running_job_shows_progress_and_stop(engine):
    release = threading.Event()

    def slow_audit(engine, settings, *, limit, force, progress, should_stop):
        progress(4, 20)
        release.wait(5)
        return StageResult(Run(stage="audit"), ["audit ok"])

    stages = SimpleNamespace(audit=slow_audit, backlog=lambda s, st: Backlog(0, 0))
    runner = JobRunner(background=True)
    client = make_client(engine, stages, runner=runner)
    try:
        post(client, action="audit")
        for _ in range(100):
            if runner.job.steps[0].done is not None:
                break
            threading.Event().wait(0.02)
        page = client.get("/pipeline").text
        assert "4 of 20" in page and 'action="/pipeline/stop"' in page
        assert client.post("/pipeline/stop", headers=SAME).status_code == 303
        assert "stopping" in client.get("/pipeline").text
    finally:
        release.set()


def test_backlog_card(engine):
    client = make_client(engine, FakeStages(backlog=(36, 52)))
    page = client.get("/pipeline").text
    assert "<strong>36</strong> lead(s) need a website audit" in page
    assert 'name="audit_limit" value="36"' in page and "Audit 36" in page
    assert "<strong>52</strong> site(s) need a conversion audit" in page
    assert 'name="audit_limit" value="10"' in page and "Check 10" in page
    done = make_client(engine, FakeStages()).get("/pipeline").text
    assert "Website audits: all done" in done and "Conversion audits: all done" in done
