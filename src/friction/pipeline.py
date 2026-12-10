"""The lead pipeline stages (discover, audit, dom-audit, score), shared by the CLI and dashboard.

Each stage returns a `StageResult` with the lines to show, or raises `StageError`. Nothing here
prints or exits. `make_client` / `make_renderer` are parameters so callers (and tests) can swap
the HTTP client and the browser.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from friction.audit.emails import count_run_emails
from friction.audit.pagespeed import PageSpeedClient
from friction.audit.robots import RobotsChecker
from friction.audit.service import Auditor, run_audit, select_companies
from friction.config import Settings
from friction.discovery.places import PlacesClient, PlacesError
from friction.discovery.service import run_discovery
from friction.dom.render import BrowserMissing
from friction.dom.service import DomAuditor, run_dom_audit, select_dom_companies
from friction.models import Run, utcnow
from friction.net import Pacer
from friction.net import make_client as default_make_client
from friction.progress import Progress, ShouldStop
from friction.scoring.service import run_scoring

PLACES_KEY_MISSING = "GOOGLE_PLACES_API_KEY is not set. Add it to .env (see .env.example)."
PAGESPEED_KEY_MISSING = "PAGESPEED_API_KEY is not set: skipping the slow_mobile check."
CHROMIUM_MISSING = "Chromium is not installed. Run: uv run playwright install chromium"
INTERRUPTED_NOTE = "Stopped before it finished (the program was closed)."
RUNNING, STOPPED, INTERRUPTED = "running", "stopped", "interrupted"


class StageError(Exception):
    """A stage could not run or failed. `code` is the CLI exit code."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass
class StageResult:
    run: Run
    lines: list[str] = field(default_factory=list)  # the summary, for stdout / the page
    notes: list[str] = field(default_factory=list)  # warnings and run notes


def default_make_renderer(timeout: float):
    """A context manager yielding a Renderer (imports Playwright only when used)."""
    from friction.dom.playwright_renderer import PlaywrightRenderer

    return PlaywrightRenderer(timeout)


def _stopped(run: Run) -> str:
    return " (stopped)" if run.status == STOPPED else ""


def mark_interrupted(engine: Engine) -> int:
    """Close runs left `running` by a program that was closed mid-stage. Returns how many."""
    with Session(engine) as session:
        runs = session.exec(select(Run).where(Run.status == RUNNING)).all()
        for run in runs:
            run.status = INTERRUPTED
            run.finished_at = run.finished_at or utcnow()
            run.error = f"{INTERRUPTED_NOTE} {run.error or ''}".strip()[:500]
            session.add(run)
        session.commit()
        return len(runs)


@dataclass
class Backlog:
    not_audited: int  # due for a website audit (never, or not in the last stale_days)
    awaiting_dom: int  # reachable sites due for the conversion audit


def backlog(session: Session, settings: Settings) -> Backlog:
    """What the audits would pick up now, without --force."""
    return Backlog(
        len(select_companies(session, limit=None, stale_days=settings.audit_stale_days)),
        len(select_dom_companies(session, limit=None, stale_days=settings.dom_stale_days)))


def places_key(settings: Settings) -> str:
    key = settings.google_places_api_key
    return key.get_secret_value() if key else ""


def pagespeed_key(settings: Settings) -> str:
    key = settings.pagespeed_api_key
    return key.get_secret_value() if key else ""


def discover(engine: Engine, settings: Settings, keyword: str, location: str, *, limit: int,
             region: str | None = "tz", make_client: Callable = default_make_client,
             progress: Progress | None = None, should_stop: ShouldStop | None = None
             ) -> StageResult:
    """Find businesses via Google Places and store them as leads."""
    key = places_key(settings)
    if not key:
        raise StageError(PLACES_KEY_MISSING, code=2)
    with make_client() as http:
        client = PlacesClient(http, key, Pacer(settings.min_interval))
        pages = client.iter_pages(keyword, location, limit=limit, region=region or None)
        try:
            run = run_discovery(engine, pages, keyword=keyword, location=location,
                                expected=limit, progress=progress, should_stop=should_stop)
        except PlacesError as exc:
            raise StageError(f"Discovery failed: {exc}") from exc
    result = StageResult(run, [(f"Run #{run.id}: found={run.found} new={run.new} "
                               f"updated={run.updated} skipped={run.skipped}{_stopped(run)}")])
    if run.found == 0 and run.status != STOPPED:
        result.lines.append("No businesses matched. Try a broader keyword or location.")
    return result


def audit(engine: Engine, settings: Settings, *, limit: int, company_id: int | None = None,
          force: bool = False, pagespeed: bool = True,
          make_client: Callable = default_make_client, progress: Progress | None = None,
          should_stop: ShouldStop | None = None) -> StageResult:
    """Check company websites and record friction signals with evidence."""
    key = pagespeed_key(settings) if pagespeed else ""
    with make_client(follow_redirects=True, timeout=20.0) as http:
        pacer = Pacer(settings.min_interval)
        psi = PageSpeedClient(http, key, Pacer(settings.min_interval)) if key else None
        auditor = Auditor(http, robots=RobotsChecker(http, pacer), pagespeed=psi, pacer=pacer)
        try:
            run = run_audit(engine, auditor, limit=limit, company_id=company_id, force=force,
                            stale_days=settings.audit_stale_days, progress=progress,
                            should_stop=should_stop)
        except Exception as exc:  # report any failure
            raise StageError(f"Audit failed: {exc}") from exc
    with Session(engine) as session:
        n_emails = count_run_emails(session, run.id)
    result = StageResult(run, [(f"Run #{run.id}: audited={run.found} "
                               f"signals={run.new + run.updated} new={run.new} "
                               f"emails={n_emails} skipped={run.skipped}{_stopped(run)}")])
    if run.found == 0 and run.skipped == 0:
        result.lines.append("Nothing to audit. All leads were audited recently (use --force).")
    if run.error:
        result.notes.append(f"Notes: {run.error}")
    return result


def dom_audit(engine: Engine, settings: Settings, *, limit: int, company_id: int | None = None,
              force: bool = False, timeout: float | None = None,
              make_client: Callable = default_make_client,
              make_renderer: Callable = default_make_renderer,
              progress: Progress | None = None,
              should_stop: ShouldStop | None = None) -> StageResult:
    """Render home pages in a headless browser and record booking/WhatsApp signals."""
    with make_client(follow_redirects=True, timeout=20.0) as http:
        pacer = Pacer(settings.min_interval)
        try:
            with make_renderer(timeout or settings.dom_timeout) as renderer:
                auditor = DomAuditor(renderer, robots=RobotsChecker(http, pacer), pacer=pacer,
                                     screenshot_dir=settings.screenshot_dir)
                try:
                    run = run_dom_audit(engine, auditor, limit=limit, company_id=company_id,
                                        force=force, stale_days=settings.dom_stale_days,
                                        progress=progress, should_stop=should_stop)
                except Exception as exc:  # report any failure
                    raise StageError(f"DOM audit failed: {exc}") from exc
        except BrowserMissing as exc:
            raise StageError(CHROMIUM_MISSING) from exc
    result = StageResult(run, [(f"Run #{run.id}: checked={run.found} "
                               f"signals={run.new + run.updated} new={run.new} "
                               f"skipped={run.skipped}{_stopped(run)}")])
    if run.found == 0 and run.skipped == 0:
        result.lines.append("Nothing to check. Run 'friction audit' first, or use --force.")
    if run.error:
        result.notes.append(f"Notes: {run.error}")
    return result


def score(engine: Engine, *, company_id: int | None = None) -> StageResult:
    """Score leads from their stored signals (sum of severities)."""
    try:
        run = run_scoring(engine, company_id=company_id)
    except Exception as exc:  # report any failure
        raise StageError(f"Scoring failed: {exc}") from exc
    return StageResult(run, [(f"Run #{run.id}: scored={run.found} leads={run.new} "
                             f"changed={run.updated}")])
