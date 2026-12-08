"""Local review dashboard (contracts/http.md). Server-rendered; makes no outbound requests."""

from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode, urlsplit

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from friction.audit.emails import found_emails
from friction.config import Settings, get_settings
from friction.models import Company, DomAudit, LeadScore, Signal, utcnow
from friction.outreach.sender import Sender, SmtpSender, smtp_problems
from friction.outreach.service import (SendRefused, block_reason, default_subject, history,
                                       last_recipient, mark_replied, prepare, send_outreach)
from friction.review.service import (STATUSES, effective_draft, get_review, get_reviews,
                                     save_draft, scored_signals, set_review, status_of)
from friction.scoring.drafts import outreach_draft
from friction.scoring.export import export_csv_bytes
from friction.scoring.service import CLOSED, ranked_leads, run_scoring

TEMPLATES = Path(__file__).parent / "templates"


def is_web_url(value: str) -> bool:
    """Only http(s) links are rendered as links (no `javascript:` from stored data)."""
    return urlsplit(value).scheme.lower() in ("http", "https")


def same_origin(request: Request) -> None:
    """Refuse state changes posted from another site (research R5)."""
    source = request.headers.get("origin") or request.headers.get("referer")
    if source and urlsplit(source).netloc != request.headers.get("host"):
        raise HTTPException(status_code=403, detail="Cross-origin request refused")


def create_app(engine: Engine, settings: Settings | None = None,
               sender: Sender | None = None) -> FastAPI:
    settings = settings or get_settings()
    sender = sender or SmtpSender(settings)
    screenshot_root = Path(settings.screenshot_dir).resolve()
    templates = Jinja2Templates(directory=TEMPLATES)
    templates.env.globals["STATUSES"] = STATUSES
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
              code: str = "", status: str = "",
              limit: Annotated[int, Query(ge=1)] = 100):
        if status and status not in STATUSES:
            raise HTTPException(status_code=422, detail=f"unknown status {status!r}")
        rows = ranked_leads(db, min_score=min_score, limit=limit, code=code or None,
                            statuses=[status] if status else None)
        reviews = get_reviews(db, (r.company.id for r in rows))
        codes = sorted(db.exec(select(Signal.code).distinct()).all())
        export_url = "/export.csv?" + urlencode({"min_score": min_score})
        return render(request, "leads.html", leads=rows,
                      statuses={cid: r.status for cid, r in reviews.items()},
                      codes=codes, export_url=export_url,
                      filters={"min_score": min_score, "code": code, "status": status,
                               "limit": limit})

    def refused(request: Request, company_id: int, exc: SendRefused):
        return render(request, "send_error.html", status_code=exc.http_status,
                      company_id=company_id, reason=exc.reason)

    @app.get("/leads/{company_id}")
    def lead(request: Request, company_id: int, db: Db, sent: int = 0, failed: int = 0):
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
        prefill = last_recipient(db, company_id) or (emails[0].address if emails else "")
        return render(request, "lead.html", company=company, lead_score=lead_score,
                      signals=signals, dom=dom, review=review, status=status_of(review),
                      closed=company.business_status == CLOSED,
                      draft=effective_draft(company, scored, review),
                      generated=outreach_draft(company, scored),
                      edited=review is not None and review.draft is not None,
                      smtp_problems=smtp_problems(settings),
                      send_block=block_reason(db, settings, company),
                      default_subject=default_subject(company),
                      recipient_prefill=prefill, emails=emails,
                      messages=history(db, company_id), just_sent=bool(sent),
                      just_failed=bool(failed))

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
