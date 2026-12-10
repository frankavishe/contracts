"""Run pipeline stages in the background for the dashboard, one job at a time.

State is kept in memory: the `Run` table already keeps the lasting history of every stage.
Each step's action gets a `StepContext` to report progress and to check whether Stop was pressed.
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from friction.models import utcnow
from friction.pipeline import STOPPED, StageError, StageResult

PENDING, RUNNING, DONE, FAILED = "pending", "running", "done", "failed"


@dataclass
class Step:
    label: str
    action: "Callable[[StepContext], StageResult]"
    status: str = PENDING
    done: int | None = None
    total: int | None = None
    lines: list[str] = field(default_factory=list)
    error: str | None = None


class StepContext:
    """Passed to a step's action: `progress(done, total)` and `should_stop()`."""

    def __init__(self, step: Step, stop: threading.Event):
        self._step = step
        self._stop = stop

    def progress(self, done: int, total: int) -> None:
        self._step.done, self._step.total = done, total

    def should_stop(self) -> bool:
        return self._stop.is_set()


@dataclass
class Job:
    name: str
    steps: list[Step]
    started_at: datetime = field(default_factory=utcnow)
    finished_at: datetime | None = None
    stop_requested: bool = False

    @property
    def running(self) -> bool:
        return self.finished_at is None

    @property
    def failed(self) -> bool:
        return any(s.status == FAILED for s in self.steps)

    @property
    def stopped(self) -> bool:
        return any(s.status == STOPPED for s in self.steps) or (
            self.stop_requested and any(s.status == PENDING for s in self.steps))

    @property
    def outcome(self) -> str:
        if self.running:
            return RUNNING
        return FAILED if self.failed else STOPPED if self.stopped else DONE


class JobRunner:
    """Starts a job in a daemon thread; refuses a new one while one is running.

    `background=False` runs the job in the calling thread (tests).
    """

    def __init__(self, background: bool = True):
        self.background = background
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._job: Job | None = None

    @property
    def job(self) -> Job | None:
        return self._job

    @property
    def busy(self) -> bool:
        return self._job is not None and self._job.running

    def start(self, name: str,
              steps: list[tuple[str, Callable[[StepContext], StageResult]]]) -> bool:
        with self._lock:
            if self.busy:
                return False
            self._stop.clear()
            job = Job(name, [Step(label, action) for label, action in steps])
            self._job = job
        if self.background:
            threading.Thread(target=self._run, args=(job,), name="friction-job",
                             daemon=True).start()
        else:
            self._run(job)
        return True

    def stop(self) -> bool:
        """Ask the running job to stop after the current lead. False if nothing is running."""
        with self._lock:
            if not self.busy:
                return False
            self._job.stop_requested = True
            self._stop.set()
            return True

    def _run(self, job: Job) -> None:
        try:
            for step in job.steps:
                if self._stop.is_set():
                    break  # stopped between steps: the rest stay pending
                step.status = RUNNING
                try:
                    result = step.action(StepContext(step, self._stop))
                except StageError as exc:
                    step.status, step.error = FAILED, exc.message
                    break
                except Exception as exc:  # noqa: BLE001  (a bug must not leave the job running)
                    step.status, step.error = FAILED, f"{type(exc).__name__}: {exc}"
                    break
                step.lines = result.lines + result.notes
                if result.run.status == STOPPED:
                    step.status = STOPPED
                    break
                step.status = DONE
        finally:
            job.finished_at = utcnow()
