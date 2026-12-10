"""Local review dashboard (contracts/http.md). Server-rendered.

It makes outbound requests only when you ask: a confirmed email, an inbox check, or a pipeline
button on /pipeline (Google Places, PageSpeed and the leads' own websites).
"""

from pathlib import Path
from typing import Annotated
from urllib.parse import quote, urlencode, urlsplit

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from friction import pipeline
from friction.audit.emails import found_emails
from friction.config import Settings, get_settings
from friction.inbox.mailbox import ImapMailbox, Mailbox, imap_problems
from friction.inbox.service import (
    NOTHING_SENT,
    InboxError,
    check_inbox,
    lead_inbox,
    recent_inbox,
    reply_received,
    run_summary,
    summary_lines,
)
from friction.models import Company, DomAudit, LeadScore, Run, Signal, utcnow
from friction.outreach.follow_up import (
    OFF,
    as_utc,
    due_follow_ups,
    follow_up_state,
    follow_up_subject,
    prepare_follow_up,
    send_follow_up,
)
from friction.outreach.sender import Sender, SmtpSender, smtp_problems
from friction.outreach.service import (
    SendRefused,
    block_reason,
    default_subject,
    history,
    last_recipient,
    mark_replied,
    prepare,
    send_outreach,
)
from friction.outreach.suppression import (
    REASONS,
    add_suppression,
    domain_warning,
    list_suppressions,
    recipient_prefill,
    remove_by_id,
    suppression_map,
)
from friction.review.service import (
    STATUSES,
    effective_draft,
    generated_follow_up,
    get_review,
    get_reviews,
    lead_follow_up_draft,
    save_draft,
    save_follow_up_draft,
    scored_signals,
    set_review,
    status_of,
)
from friction.scoring.drafts import outreach_draft
from friction.scoring.export import export_csv_bytes
from friction.scoring.service import CLOSED, ranked_leads, run_scoring, search_options
from friction.web.jobs import JobRunner

TEMPLATES = Path(__file__).parent / "templates"
PIPELINE_ACTIONS = ("all", "discover", "audit", "dom-audit", "score")
DISCOVER_MAX = 60
STAGE_MAX = 200
DOM_BATCH = 10  # the conversion audit runs Chromium in this process: keep batches small
RECENT_RUNS = 15


def is_web_url(value: str) -> bool:
    """Only http(s) links are rendered as links (no `javascript:` from stored data)."""
    return urlsplit(value).scheme.lower() in ("http", "https")


def same_origin(request: Request) -> None:
    """Refuse state changes posted from another site (research R5)."""
    source = request.headers.get("origin") or request.headers.get("referer")
    if source and urlsplit(source).netloc != request.headers.get("host"):
        raise HTTPException(status_code=403, detail="Cross-origin request refused")


def create_app(engine: Engine, settings: Settings | None = None,
               sender: Sender | None = None, mailbox: Mailbox | None = None,
               stages=pipeline, runner: JobRunner | None = None) -> FastAPI:
    settings = settings or get_settings()
    runner = runner or JobRunner()
    sender = sender or SmtpSender(settings)
    screenshot_root = Path(settings.screenshot_dir).resolve()
    templates = Jinja2Templates(directory=TEMPLATES)
    templates.env.globals["STATUSES"] = STATUSES
    templates.env.globals["REASONS"] = REASONS
    templates.env.tests["web_url"] = is_web_url
    app = FastAPI(title="friction dashboard", docs_url=None, redoc_url=None, openapi_url=None)

    def session():
        with Session(engine) as s:
            yield s

    Db = Annotated[Session, Depends(session)]
    guarded = [Depends(same_origin)]

    def render(request: Request, name: str, status_code: int = 200, **context):
        return templates.TemplateResponse(request, name, context, status_code=status_code)

    def not_found(request: Request):
        return render(request, "not_found.html", status_code=404)

    def redirect(url: str) -> RedirectResponse:
        return RedirectResponse(url, status_code=303)

    @app.get("/")
    def leads(request: Request, db: Db,
              min_score: Annotated[int, Query(ge=1)] = 1,
              code: str = "", status: str = "", search: str = "",
              limit: Annotated[int, Query(ge=1)] = 100):
        if status and status not in STATUSES:
            raise HTTPException(status_code=422, detail=f"unknown status {status!r}")
        rows = ranked_leads(db, min_score=min_score, limit=limit, code=code or None,
                            statuses=[status] if status else None, search=search or None)
        reviews = get_reviews(db, (r.company.id for r in rows))
        codes = sorted(db.exec(select(Signal.code).distinct()).all())
        export_url = "/export.csv?" + urlencode({"min_score": min_score})
        return render(request, "leads.html", leads=rows,
                      statuses={cid: r.status for cid, r in reviews.items()},
                      codes=codes, export_url=export_url, searches=search_options(db),
                      filters={"min_score": min_score, "code": code, "status": status,
                               "search": search.lower(), "limit": limit})

    def refused(request: Request, company_id: int, exc: SendRefused):
        return render(request, "send_error.html", status_code=exc.http_status,
                      company_id=company_id, reason=exc.reason)

    @app.get("/leads/{company_id}")
    def lead(request: Request, company_id: int, db: Db, sent: int = 0, failed: int = 0,
             followed: int = 0):
        company = db.get(Company, company_id)
        if company is None:
            return not_found(request)
        lead_score = db.exec(select(LeadScore)
                             .where(LeadScore.company_id == company_id)).first()
        signals = db.exec(select(Signal).where(Signal.company_id == company_id)
                          .order_by(col(Signal.severity).desc(), col(Signal.code))).all()
        dom = db.exec(select(DomAudit).where(DomAudit.company_id == company_id)
                      .order_by(col(DomAudit.audited_at).desc())).first()
        review = get_review(db, company_id)
        scored = scored_signals(db, company_id)
        emails = found_emails(db, company_id)  # rank order; [0] is the best
        last = last_recipient(db, company_id)
        suppressed = suppression_map(db, [e.address for e in emails] + ([last] if last else []))
        follow_up = follow_up_state(db, settings, company)
        sent_on = as_utc(follow_up.anchor.sent_at).date() if follow_up.anchor else utcnow().date()
        return render(request, "lead.html", company=company, lead_score=lead_score,
                      signals=signals, dom=dom, review=review, status=status_of(review),
                      closed=company.business_status == CLOSED,
                      draft=effective_draft(company, scored, review),
                      generated=outreach_draft(company, scored),
                      edited=review is not None and review.draft is not None,
                      smtp_problems=smtp_problems(settings),
                      send_block=block_reason(db, settings, company),
                      default_subject=default_subject(company),
                      recipient_prefill=recipient_prefill(db, company_id), emails=emails,
                      last_recipient=last, suppressed=suppressed,
                      messages=history(db, company_id), just_sent=bool(sent),
                      just_failed=bool(failed), inbox_items=lead_inbox(db, company_id),
                      reply_received=reply_received(db, company_id),
                      follow_up=follow_up,
                      follow_up_due_at=follow_up.due_at(settings),
                      follow_up_draft=lead_follow_up_draft(db, company, sent_on),
                      follow_up_generated=generated_follow_up(db, company, sent_on),
                      follow_up_edited=review is not None and review.follow_up_draft is not None,
                      follow_up_subject=(follow_up_subject(follow_up.parent.subject)
                                         if follow_up.parent else ""),
                      just_followed=bool(followed))

    @app.get("/follow-ups")
    def follow_ups(request: Request, db: Db):
        now = utcnow()
        rows = [(s, s.days_waiting(now)) for s in due_follow_ups(db, settings, now=now)]
        return render(request, "follow_ups.html", rows=rows, off=OFF
                      if settings.max_follow_ups == 0 else None,
                      days=settings.follow_up_days, max_follow_ups=settings.max_follow_ups)

    @app.get("/leads/{company_id}/follow-up")
    def follow_up_preview(request: Request, company_id: int, db: Db, subject: str = ""):
        try:
            preview = prepare_follow_up(db, settings, company_id, subject)
        except SendRefused as exc:
            return refused(request, company_id, exc)
        return render(request, "follow_up_confirm.html", p=preview)

    @app.post("/leads/{company_id}/follow-up", dependencies=guarded)
    def follow_up_send(request: Request, company_id: int,
                       subject: Annotated[str, Form()] = "",
                       digest: Annotated[str, Form()] = ""):
        try:
            message = send_follow_up(engine, sender, settings, company_id, subject,
                                     expected_digest=digest)
        except SendRefused as exc:
            return refused(request, company_id, exc)
        if message.status == "sent":
            return redirect(f"/leads/{company_id}?followed=1#follow-up")
        return redirect(f"/leads/{company_id}?failed=1#follow-up")

    @app.post("/leads/{company_id}/follow-up-draft", dependencies=guarded)
    def follow_up_draft_save(request: Request, company_id: int, db: Db,
                             draft: Annotated[str, Form()] = ""):
        if db.get(Company, company_id) is None:
            return not_found(request)
        try:
            save_follow_up_draft(db, company_id, draft)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return redirect(f"/leads/{company_id}#follow-up")

    @app.get("/leads/{company_id}/send")
    def send_preview(request: Request, company_id: int, db: Db, to: str = "",
                     subject: str = ""):
        try:
            preview = prepare(db, settings, company_id, to, subject)
        except SendRefused as exc:
            return refused(request, company_id, exc)
        return render(request, "send_confirm.html", p=preview)

    @app.post("/leads/{company_id}/send", dependencies=guarded)
    def send(request: Request, company_id: int,
             to: Annotated[str, Form()] = "", subject: Annotated[str, Form()] = "",
             digest: Annotated[str, Form()] = "", again: Annotated[str, Form()] = ""):
        try:
            message = send_outreach(engine, sender, settings, company_id, to, subject,
                                    expected_digest=digest, again=again == "1")
        except SendRefused as exc:
            return refused(request, company_id, exc)
        flag = "sent" if message.status == "sent" else "failed"
        return redirect(f"/leads/{company_id}?{flag}=1")

    @app.post("/leads/{company_id}/replied", dependencies=guarded)
    def replied(request: Request, company_id: int, db: Db):
        try:
            mark_replied(db, company_id)
        except SendRefused as exc:
            return refused(request, company_id, exc)
        return redirect(f"/leads/{company_id}")

    @app.post("/leads/{company_id}/suppress", dependencies=guarded)
    def suppress_lead_address(request: Request, company_id: int, db: Db,
                              address: Annotated[str, Form()] = "",
                              reason: Annotated[str, Form()] = "opt_out",
                              note: Annotated[str, Form()] = ""):
        if db.get(Company, company_id) is None:
            return not_found(request)
        try:
            add_suppression(db, address, reason, note, company_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return redirect(f"/leads/{company_id}")

    def suppressions_page(request: Request, db: Session, status_code: int = 200,
                          error: str | None = None, added: str = "", exists: str = "",
                          removed: str = ""):
        entries = list_suppressions(db)
        ids = {e.company_id for e in entries if e.company_id is not None}
        companies = ({c.id: c for c in db.exec(select(Company)
                                                .where(col(Company.id).in_(ids))).all()}
                     if ids else {})
        warning = None
        if added:
            entry = next((e for e in entries if e.value == added), None)
            warning = domain_warning(entry) if entry is not None else None
        return render(request, "suppressions.html", status_code=status_code, entries=entries,
                      companies=companies, error=error, added=added, exists=exists,
                      removed=removed, warning=warning)

    @app.get("/suppressions")
    def suppressions(request: Request, db: Db, added: str = "", exists: str = "",
                     removed: str = ""):
        return suppressions_page(request, db, added=added, exists=exists, removed=removed)

    @app.post("/suppressions", dependencies=guarded)
    def suppressions_add(request: Request, db: Db, value: Annotated[str, Form()] = "",
                         reason: Annotated[str, Form()] = "opt_out",
                         note: Annotated[str, Form()] = ""):
        try:
            entry, created = add_suppression(db, value, reason, note)
        except ValueError as exc:
            return suppressions_page(request, db, status_code=400, error=str(exc))
        flag = "added" if created else "exists"
        return redirect(f"/suppressions?{flag}={quote(entry.value)}")

    @app.post("/suppressions/{entry_id}/delete", dependencies=guarded)
    def suppressions_delete(request: Request, entry_id: int, db: Db):
        entry = remove_by_id(db, entry_id)
        if entry is None:
            return not_found(request)
        return redirect(f"/suppressions?removed={quote(entry.value)}")

    def inbox_page(request: Request, db: Session, status_code: int = 200,
                   summary=None, error: str | None = None, notice: str | None = None):
        items = recent_inbox(db)
        ids = {m.company_id for m in items}
        companies = ({c.id: c for c in db.exec(select(Company)
                                                .where(col(Company.id).in_(ids))).all()}
                     if ids else {})
        return render(request, "inbox.html", status_code=status_code, items=items,
                      companies=companies, summary=summary,
                      summary_lines=summary_lines(summary) if summary else [],
                      error=error, notice=notice, imap_problems=imap_problems(settings))

    @app.get("/inbox")
    def inbox(request: Request, db: Db, run: int | None = None):
        summary = run_summary(db, run) if run is not None else None
        return inbox_page(request, db, summary=summary)

    @app.post("/inbox/check", dependencies=guarded)
    def inbox_check(request: Request, db: Db):
        try:
            summary = check_inbox(engine, mailbox or ImapMailbox(settings), settings)
        except InboxError as exc:
            return inbox_page(request, db, status_code=400, error=str(exc))
        if summary.nothing_sent:
            return inbox_page(request, db, notice=NOTHING_SENT)
        return redirect(f"/inbox?run={summary.run_id}")

    @app.post("/leads/{company_id}/review", dependencies=guarded)
    def review(request: Request, company_id: int, db: Db,
               status: Annotated[str, Form()], note: Annotated[str, Form()] = ""):
        if db.get(Company, company_id) is None:
            return not_found(request)
        try:
            set_review(db, company_id, status, note)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return redirect(f"/leads/{company_id}")

    @app.post("/leads/{company_id}/draft", dependencies=guarded)
    def draft(request: Request, company_id: int, db: Db,
              draft: Annotated[str, Form()] = ""):
        if db.get(Company, company_id) is None:
            return not_found(request)
        try:
            save_draft(db, company_id, draft)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return redirect(f"/leads/{company_id}")

    def pipeline_page(request: Request, db: Session, status_code: int = 200,
                      error: str | None = None, form: dict | None = None):
        runs = db.exec(select(Run).order_by(col(Run.id).desc()).limit(RECENT_RUNS)).all()
        missing = []
        if not pipeline.places_key(settings):
            missing.append("GOOGLE_PLACES_API_KEY (needed to find new businesses)")
        if not pipeline.pagespeed_key(settings):
            missing.append("PAGESPEED_API_KEY (optional: the slow_mobile check is skipped)")
        return render(request, "pipeline.html", status_code=status_code, job=runner.job,
                      busy=runner.busy, runs=runs, error=error, missing=missing,
                      backlog=stages.backlog(db, settings), stage_max=STAGE_MAX,
                      dom_batch=DOM_BATCH,
                      form=form or {"keyword": "", "location": "Dar es Salaam", "limit": 20,
                                    "audit_limit": 20, "force": False})

    @app.get("/pipeline")
    def pipeline_view(request: Request, db: Db):
        return pipeline_page(request, db)

    @app.post("/pipeline/run", dependencies=guarded)
    def pipeline_run(request: Request, db: Db, action: Annotated[str, Form()] = "",
                     keyword: Annotated[str, Form()] = "",
                     location: Annotated[str, Form()] = "",
                     limit: Annotated[str, Form()] = "20",
                     audit_limit: Annotated[str, Form()] = "20",
                     force: Annotated[str, Form()] = ""):
        keyword, location = keyword.strip(), location.strip()
        form = {"keyword": keyword, "location": location, "limit": limit,
                "audit_limit": audit_limit, "force": force == "1"}

        def bad(message: str):
            return pipeline_page(request, db, status_code=400, error=message, form=form)

        if action not in PIPELINE_ACTIONS:
            return bad(f"Unknown action {action!r}.")
        try:
            n_discover, n_stage = int(limit), int(audit_limit)
        except ValueError:
            return bad("Limits must be whole numbers.")
        if not 1 <= n_discover <= DISCOVER_MAX:
            return bad(f"Businesses to find must be between 1 and {DISCOVER_MAX}.")
        if not 1 <= n_stage <= STAGE_MAX:
            return bad(f"Leads per stage must be between 1 and {STAGE_MAX}.")
        if action in ("all", "discover") and not (keyword and location):
            return bad("Enter a business category and a location.")
        do_force = form["force"]

        all_steps = {
            "discover": (f"Discover '{keyword}' in {location} (up to {n_discover})",
                         lambda ctx: stages.discover(
                             engine, settings, keyword, location, limit=n_discover,
                             progress=ctx.progress, should_stop=ctx.should_stop)),
            "audit": (f"Audit websites (up to {n_stage} leads)",
                      lambda ctx: stages.audit(
                          engine, settings, limit=n_stage, force=do_force,
                          progress=ctx.progress, should_stop=ctx.should_stop)),
            "dom-audit": (f"Conversion audit in a browser (up to {n_stage} leads)",
                          lambda ctx: stages.dom_audit(
                              engine, settings, limit=n_stage, force=do_force,
                              progress=ctx.progress, should_stop=ctx.should_stop)),
            "score": ("Score leads", lambda ctx: stages.score(engine)),
        }
        order = ["discover", "audit", "dom-audit", "score"] if action == "all" else [action]
        name = "Find new leads" if action == "all" else all_steps[action][0]
        if not runner.start(name, [all_steps[a] for a in order]):
            return pipeline_page(request, db, status_code=409, form=form,
                                 error="A job is already running. Wait for it to finish.")
        return redirect("/pipeline")

    @app.post("/pipeline/stop", dependencies=guarded)
    def pipeline_stop():
        runner.stop()
        return redirect("/pipeline")

    @app.post("/score", dependencies=guarded)
    def score():
        run_scoring(engine)
        return redirect("/")

    @app.get("/export.csv")
    def export_csv(min_score: Annotated[int, Query(ge=1)] = 1,
                   limit: Annotated[int, Query(ge=1)] = 50):
        _, body = export_csv_bytes(engine, min_score=min_score, limit=limit)
        name = f"leads-{utcnow():%Y%m%d}.csv"
        return Response(body, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/screenshots/{company_id}")
    def screenshot(company_id: int, db: Db):
        dom = db.exec(select(DomAudit)
                      .where(DomAudit.company_id == company_id,
                             col(DomAudit.screenshot_path).is_not(None))
                      .order_by(col(DomAudit.audited_at).desc())).first()
        if dom is not None:
            path = Path(dom.screenshot_path).resolve()
            if path.is_relative_to(screenshot_root) and path.is_file():
                return FileResponse(path)
        return Response(status_code=404)

    return app
