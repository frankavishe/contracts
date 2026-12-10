"""`friction` command-line interface."""

import sys
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from sqlmodel import Session, col, func, select

from friction import pipeline
from friction.audit.emails import found_emails
from friction.config import get_settings
from friction.db import init_db, make_engine
from friction.discovery.places import MAX_RESULTS
from friction.models import Company, ContactEmail, DomAudit, Run, Signal, utcnow
from friction.net import make_client
from friction.outreach.suppression import (
    REASONS,
    add_suppression,
    best_sendable_email,
    domain_warning,
    list_suppressions,
    remove_suppression,
    suppression_map,
)
from friction.scoring.export import run_export
from friction.scoring.service import ranked_leads

app = typer.Typer(help="Friction-spotting lead scraper.", no_args_is_help=True)
suppress_app = typer.Typer(help="Addresses and domains that must never be emailed.",
                           no_args_is_help=True)
app.add_typer(suppress_app, name="suppress")
inbox_app = typer.Typer(help="Read the outreach mailbox for bounces and replies (read-only).",
                        no_args_is_help=True)
app.add_typer(inbox_app, name="inbox")
console = Console()
err_console = Console(stderr=True)


def _engine():
    engine = make_engine(get_settings().db_path)
    init_db(engine)
    return engine


def _fail(exc: "pipeline.StageError") -> NoReturn:
    err_console.print(f"[red]{escape(exc.message)}[/red]")
    raise typer.Exit(exc.code)


def _show(result: "pipeline.StageResult") -> None:
    for line in result.lines:
        console.print(line, markup=False)
    for note in result.notes:
        err_console.print(note, markup=False)


@app.command()
def discover(
    keyword: Annotated[str, typer.Argument(help="Business category, e.g. 'clinic'.")],
    location: Annotated[str, typer.Option("--location", "-l", help="e.g. 'Dar es Salaam'.")],
    limit: Annotated[int, typer.Option("--limit", "-n", min=1, max=MAX_RESULTS)] = MAX_RESULTS,
    region: Annotated[str, typer.Option(help="Region bias (CLDR code).")] = "tz",
) -> None:
    """Find businesses via Google Places and store them as leads."""
    try:
        result = pipeline.discover(_engine(), get_settings(), keyword, location, limit=limit,
                                   region=region, make_client=make_client)
    except pipeline.StageError as exc:
        _fail(exc)
    _show(result)


@app.command()
def leads(
    limit: Annotated[int, typer.Option("--limit", "-n")] = 50,
    show_all: Annotated[bool, typer.Option("--all", help="Include permanently closed.")] = False,
) -> None:
    """List stored companies, most-reviewed first."""
    with Session(_engine()) as session:
        counts = (select(Signal.company_id, func.count().label("n"))
                  .group_by(Signal.company_id).subquery())
        stmt = select(Company, func.coalesce(counts.c.n, 0)).outerjoin(
            counts, counts.c.company_id == Company.id)
        if not show_all:
            stmt = stmt.where((Company.business_status != "CLOSED_PERMANENTLY")
                              | col(Company.business_status).is_(None))
        stmt = stmt.order_by(col(Company.review_count).desc()).limit(limit)
        rows = session.exec(stmt).all()
    table = Table("id", "name", "rating", "reviews", "signals", "website", "phone")
    for c, n_signals in rows:
        table.add_row(str(c.id), c.name, f"{c.rating:.1f}" if c.rating else "—",
                      str(c.review_count), str(n_signals), c.website or "—", c.phone or "—")
    console.print(table)
    console.print(f"{len(rows)} lead(s)")


@app.command()
def audit(
    limit: Annotated[int, typer.Option("--limit", "-n", min=1)] = 20,
    company: Annotated[int | None, typer.Option("--company", help="Audit one company ID.")] = None,
    force: Annotated[bool, typer.Option("--force", help="Ignore the staleness window.")] = False,
    no_pagespeed: Annotated[bool, typer.Option("--no-pagespeed",
                                               help="Skip the slow_mobile check.")] = False,
) -> None:
    """Check company websites and record friction signals with evidence."""
    settings = get_settings()
    if not pipeline.pagespeed_key(settings) and not no_pagespeed:
        err_console.print("[yellow]PAGESPEED_API_KEY is not set:[/yellow] skipping the "
                          "slow_mobile check (use --no-pagespeed to silence this).")
    try:
        result = pipeline.audit(_engine(), settings, limit=limit, company_id=company,
                                force=force, pagespeed=not no_pagespeed,
                                make_client=make_client)
    except pipeline.StageError as exc:
        _fail(exc)
    _show(result)


def _make_renderer(timeout: float):
    """A context manager yielding a Renderer. Tests monkeypatch this (no browser in tests)."""
    return pipeline.default_make_renderer(timeout)


@app.command("dom-audit")
def dom_audit(
    limit: Annotated[int, typer.Option("--limit", "-n", min=1)] = 10,
    company: Annotated[int | None, typer.Option("--company", help="Check one company ID.")] = None,
    force: Annotated[bool, typer.Option("--force", help="Ignore the staleness window.")] = False,
    timeout: Annotated[float | None, typer.Option(
        "--timeout", min=1, help="Page load timeout in seconds.")] = None,
) -> None:
    """Render home pages in a headless browser and record booking/WhatsApp signals."""
    try:
        result = pipeline.dom_audit(_engine(), get_settings(), limit=limit, company_id=company,
                                    force=force, timeout=timeout, make_client=make_client,
                                    make_renderer=_make_renderer)
    except pipeline.StageError as exc:
        _fail(exc)
    _show(result)


@app.command("dom-audits")
def dom_audits(
    company: Annotated[int | None, typer.Option("--company", help="Only this company ID.")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n")] = 20,
) -> None:
    """List conversion (DOM) audits, newest first."""
    with Session(_engine()) as session:
        stmt = select(DomAudit, Company).join(Company)
        if company is not None:
            stmt = stmt.where(DomAudit.company_id == company)
        stmt = stmt.order_by(col(DomAudit.audited_at).desc(), col(DomAudit.id).desc()).limit(limit)
        rows = session.exec(stmt).all()
    table = Table("id", "company", "name", "time", "final url", "stack", "booking", "whatsapp",
                  "error")
    for d, c in rows:
        wa = "?" if d.has_whatsapp is None else ("yes" if d.has_whatsapp else "no")
        table.add_row(str(d.id), str(c.id), c.name, f"{d.audited_at:%Y-%m-%d %H:%M}",
                      d.final_url or "—", ", ".join(d.stack) or "-", d.booking_provider or "-",
                      wa, d.error or "")
    console.print(table)
    console.print(f"{len(rows)} DOM audit(s)")


def _evidence_summary(evidence: dict) -> str:
    parts = [f"{k}={v}" for k, v in evidence.items()
             if v is not None and k not in ("checked", "report_url", "source", "place_id",
                                                   "dom_audit_id")]
    return ", ".join(parts)[:120]


@app.command()
def signals(
    company: Annotated[int | None, typer.Option("--company", help="Only this company ID.")] = None,
    code: Annotated[str | None, typer.Option("--code", help="Only this signal code.")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n")] = 50,
) -> None:
    """List stored friction signals, highest severity first."""
    with Session(_engine()) as session:
        stmt = select(Signal, Company).join(Company)
        if company is not None:
            stmt = stmt.where(Signal.company_id == company)
        if code:
            stmt = stmt.where(Signal.code == code)
        stmt = stmt.order_by(col(Signal.severity).desc(), col(Company.id)).limit(limit)
        rows = session.exec(stmt).all()
    table = Table("company", "name", "code", "sev", "evidence")
    for sig, c in rows:
        table.add_row(str(c.id), c.name, sig.code, str(sig.severity),
                      _evidence_summary(sig.evidence))
    console.print(table)
    console.print(f"{len(rows)} signal(s)")


@app.command()
def emails(
    company: Annotated[int | None, typer.Option("--company", help="Only this company ID.")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n", min=1)] = 50,
) -> None:
    """List contact emails found on the leads' websites, best first per lead."""
    with Session(_engine()) as session:
        stmt = select(ContactEmail, Company).join(Company)
        if company is not None:
            stmt = stmt.where(ContactEmail.company_id == company)
        stmt = stmt.order_by(col(ContactEmail.company_id), col(ContactEmail.rank)).limit(limit)
        rows = session.exec(stmt).all()
        blocked = suppression_map(session, [e.address for e, _ in rows])
    if not rows:
        console.print("No contact emails stored. Run friction audit (use --force for leads "
                      "audited before this phase).")
        return
    table = Table("company_id", "name", "address", "method", "source", "suppressed")
    for e, c in rows:
        entry = blocked.get(e.address)
        table.add_row(str(c.id), c.name, e.address, e.method, e.source_url,
                      entry.reason if entry else "")
    console.print(table)
    console.print(f"{len(rows)} email(s)")


@app.command()
def score(
    company: Annotated[int | None, typer.Option("--company", help="Score one company ID.")] = None,
) -> None:
    """Score leads from their stored signals (sum of severities)."""
    try:
        result = pipeline.score(_engine(), company_id=company)
    except pipeline.StageError as exc:
        _fail(exc)
    _show(result)


@app.command()
def scores(
    limit: Annotated[int, typer.Option("--limit", "-n", min=1)] = 20,
    min_score: Annotated[int, typer.Option("--min-score", min=1)] = 1,
) -> None:
    """List scored leads, best first (stored scores; run 'score' to refresh)."""
    with Session(_engine()) as session:
        leads = ranked_leads(session, min_score=min_score, limit=limit)
    if not leads:
        console.print("No scored leads. Run the audits, then 'friction score'.")
        return
    table = Table("rank", "id", "name", "score", "codes", "phone", "website")
    for lead in leads:
        c = lead.company
        table.add_row(str(lead.rank), str(c.id), c.name, str(lead.lead_score.score),
                      ", ".join(lead.lead_score.codes), c.phone or "—", c.website or "—")
    console.print(table)
    console.print(f"{len(leads)} lead(s)")


@app.command()
def export(
    output: Annotated[Path | None, typer.Option("--output", "-o", help="CSV path.")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n", min=1)] = 50,
    min_score: Annotated[int, typer.Option("--min-score", min=1)] = 1,
) -> None:
    """Re-score, then write the top leads with outreach drafts to a CSV. Sends nothing."""
    path = output or Path(get_settings().export_dir) / f"leads-{utcnow():%Y%m%d}.csv"
    try:
        run = run_export(_engine(), path, min_score=min_score, limit=limit)
    except OSError as exc:
        err_console.print(f"[red]Could not write {path}:[/red] {exc}")
        raise typer.Exit(1)
    console.print(f"Exported {run.found} lead(s) to {path}")
    if run.found == 0:
        console.print("No leads to export. Run the audits first, or lower --min-score.")


def _make_sender(settings):
    """The real mail sender. Tests monkeypatch this (no SMTP in tests)."""
    from friction.outreach.sender import SmtpSender

    return SmtpSender(settings)


def _make_mailbox(settings):
    """The real read-only mailbox. Tests monkeypatch this (no IMAP in tests)."""
    from friction.inbox.mailbox import ImapMailbox

    return ImapMailbox(settings)


@app.command()
def send(
    company: Annotated[int, typer.Option("--company", help="The lead's company ID.")],
    to: Annotated[str | None, typer.Option(
        "--to", help="Recipient email address. Default: the best email found on the website.")]
    = None,
    subject: Annotated[str | None, typer.Option("--subject", help="Default: from the name.")]
    = None,
    again: Annotated[bool, typer.Option("--again", help="Allow a second email to this lead.")]
    = False,
    yes: Annotated[bool, typer.Option("--yes", help="Send without asking.")] = False,
) -> None:
    """Email ONE lead (status to_contact) after showing the exact message and confirming."""
    from friction.outreach.service import SendRefused, prepare, send_outreach

    settings = get_settings()
    engine = _engine()
    if to is None:
        with Session(engine) as session:
            found = best_sendable_email(session, company)
            any_found = bool(found_emails(session, company))
        if found is None:
            reason = ("Every contact email found for this lead is suppressed." if any_found
                      else "No contact email found for this lead.")
            err_console.print(f"[red]Not sent:[/red] {reason} Use --to.")
            raise typer.Exit(2)
        to = found.address
        console.print(f"To address found on {found.source_url} ({found.method}).",
                      markup=False, highlight=False)
    try:
        with Session(engine) as session:
            preview = prepare(session, settings, company, to, subject)
    except SendRefused as exc:
        err_console.print(f"[red]Not sent:[/red] {exc.reason}")
        raise typer.Exit(2)
    console.print(f"From:    {preview.sender}", markup=False, highlight=False)
    console.print(f"To:      {preview.to}", markup=False, highlight=False)
    console.print(f"Subject: {preview.subject}", markup=False, highlight=False)
    console.print("", preview.body, sep="\n", markup=False, highlight=False)
    if preview.already_sent_at is not None:
        err_console.print(f"[yellow]Already emailed on {preview.already_sent_at:%Y-%m-%d %H:%M}"
                          " UTC.[/yellow]" + ("" if again else " Use --again to send another."))
    if not yes and not typer.confirm("Send this email?", default=False):
        console.print("Not sent.")
        return
    try:
        message = send_outreach(engine, _make_sender(settings), settings, company, preview.to,
                                preview.subject, expected_digest=preview.digest, again=again)
    except SendRefused as exc:
        err_console.print(f"[red]Not sent:[/red] {exc.reason}")
        raise typer.Exit(2)
    if message.status != "sent":
        err_console.print(f"[red]Sending failed:[/red] {message.error}", markup=False)
        raise typer.Exit(1)
    console.print(f"Sent to {message.recipient} (run #{message.run_id}). "
                  "Status is now contacted.")


@app.command("follow-ups")
def follow_ups(limit: Annotated[int, typer.Option("--limit", "-n", min=1)] = 100) -> None:
    """List contacted leads that are due for a follow-up, the longest-waiting first."""
    from friction.outreach.follow_up import OFF, due_follow_ups

    settings = get_settings()
    if settings.max_follow_ups == 0:
        console.print(OFF, markup=False)
        return
    now = utcnow()
    with Session(_engine()) as session:
        states = due_follow_ups(session, settings, limit=limit, now=now)
    if not states:
        console.print("No leads are due for a follow-up.")
        return
    table = Table("id", "name", "to", "last sent", "days", "follow-ups")
    for s in states:
        table.add_row(str(s.company.id), escape(s.company.name), escape(s.parent.recipient),
                      f"{s.parent.sent_at:%Y-%m-%d}", str(s.days_waiting(now)),
                      f"{s.follow_ups_sent}/{settings.max_follow_ups}")
    console.print(table)


@app.command("follow-up")
def follow_up(
    company: Annotated[int, typer.Option("--company", help="The lead's company ID.")],
    subject: Annotated[str | None, typer.Option(
        "--subject", help='Default: "Re: " and the earlier subject.')] = None,
    yes: Annotated[bool, typer.Option("--yes", help="Send without asking.")] = False,
) -> None:
    """Send ONE follow-up to a due lead after showing the exact message and confirming."""
    from friction.outreach.follow_up import prepare_follow_up, send_follow_up
    from friction.outreach.service import SendRefused

    settings = get_settings()
    engine = _engine()
    try:
        with Session(engine) as session:
            preview = prepare_follow_up(session, settings, company, subject)
    except SendRefused as exc:
        err_console.print(f"[red]Not sent:[/red] {escape(exc.reason)}")
        raise typer.Exit(2)
    console.print(f"From:    {preview.sender}", markup=False, highlight=False)
    console.print(f"To:      {preview.to}", markup=False, highlight=False)
    console.print(f"Subject: {preview.subject}", markup=False, highlight=False)
    if preview.in_reply_to:
        console.print(f"In-Reply-To: {preview.in_reply_to}", markup=False, highlight=False)
    console.print("", preview.body, sep="\n", markup=False, highlight=False)
    if not yes and not typer.confirm("Send this follow-up?", default=False):
        console.print("Not sent.")
        return
    try:
        message = send_follow_up(engine, _make_sender(settings), settings, company,
                                 preview.subject, expected_digest=preview.digest)
    except SendRefused as exc:
        err_console.print(f"[red]Not sent:[/red] {escape(exc.reason)}")
        raise typer.Exit(2)
    if message.status != "sent":
        err_console.print(f"[red]Sending failed:[/red] {message.error}", markup=False)
        raise typer.Exit(1)
    console.print(f"Follow-up sent to {message.recipient} (run #{message.run_id}).",
                  markup=False, highlight=False)


@suppress_app.command("add")
def suppress_add(
    value: Annotated[str, typer.Argument(help="An email address or a bare domain (spa.co.tz).")],
    reason: Annotated[str, typer.Option("--reason", help=", ".join(REASONS))] = "manual",
    note: Annotated[str | None, typer.Option("--note", help="At most 500 characters.")] = None,
    company: Annotated[int | None, typer.Option("--company", help="The lead it came from.")]
    = None,
) -> None:
    """Never email this address or domain (and its subdomains) again."""
    try:
        with Session(_engine()) as session:
            entry, created = add_suppression(session, value, reason, note, company)
    except ValueError as exc:
        err_console.print(f"Not added: {exc}", markup=False, highlight=False)
        raise typer.Exit(2)
    if not created:
        console.print(f"Already suppressed: {entry.value} ({entry.reason}, added "
                      f"{entry.added_at:%Y-%m-%d}). Nothing changed.", markup=False,
                      highlight=False)
        return
    console.print(f"Suppressed {entry.kind} {entry.value} ({entry.reason}).", markup=False,
                  highlight=False)
    warning = domain_warning(entry)
    if warning:
        console.print(warning, markup=False, highlight=False)


@suppress_app.command("list")
def suppress_list(limit: Annotated[int, typer.Option("--limit", "-n", min=1)] = 200) -> None:
    """List suppressed addresses and domains, newest first."""
    with Session(_engine()) as session:
        entries = list_suppressions(session, limit)
    if not entries:
        console.print("The suppression list is empty.")
        return
    table = Table("value", "type", "reason", "note", "company_id", "added")
    for e in entries:
        table.add_row(e.value, e.kind, e.reason, e.note or "",
                      str(e.company_id) if e.company_id is not None else "",
                      f"{e.added_at:%Y-%m-%d}")
    console.print(table)


@suppress_app.command("remove")
def suppress_remove(
    value: Annotated[str, typer.Argument(help="The address or domain to remove.")],
) -> None:
    """Remove an entry: the address or domain can be emailed again."""
    with Session(_engine()) as session:
        removed = remove_suppression(session, value)
    if not removed:
        err_console.print(f"Not on the suppression list: {value}", markup=False,
                          highlight=False)
        raise typer.Exit(2)
    console.print(f"Removed {value.strip().lower()} from the suppression list.", markup=False,
                  highlight=False)


LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


@app.command()
def dashboard(
    host: Annotated[str, typer.Option("--host", help="Address to bind.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", min=1, max=65535)] = 8000,
) -> None:
    """Serve the local review dashboard (no login; emails only on your confirmation)."""
    import uvicorn

    from friction.web.app import create_app

    console.print(f"Dashboard on http://{host}:{port} (Ctrl+C to stop). "
                  "Emails are sent only when you confirm them.")
    if host not in LOCAL_HOSTS:
        err_console.print(f"[yellow]Warning:[/yellow] {host} is not a local address. The "
                          "dashboard has no login: anyone who can reach it can see and edit "
                          "your leads.")
    engine = _engine()
    if n := pipeline.mark_interrupted(engine):
        console.print(f"Marked {n} unfinished run(s) as interrupted.")
    uvicorn.run(create_app(engine), host=host, port=port)


@app.command()
def runs(limit: Annotated[int, typer.Option("--limit", "-n")] = 20) -> None:
    """Show recent pipeline runs."""
    with Session(_engine()) as session:
        rows = session.exec(select(Run).order_by(col(Run.id).desc()).limit(limit)).all()
    table = Table("id", "stage", "query", "started", "status", "found/new/upd")
    for r in rows:
        query = f"{r.query or ''} @ {r.location or ''}".strip(" @")
        table.add_row(str(r.id), r.stage, query, r.started_at.strftime("%Y-%m-%d %H:%M"),
                      r.status, f"{r.found}/{r.new}/{r.updated}")
    console.print(table)
    for r in rows:
        if r.error:
            err_console.print(f"Run #{r.id} error: {r.error}")


def _parse_date(value: str | None):
    if value is None:
        return None
    from datetime import date

    try:
        return date.fromisoformat(value)
    except ValueError:
        raise typer.BadParameter("use YYYY-MM-DD", param_hint="--since") from None


@inbox_app.command("check")
def inbox_check(
    since: Annotated[str | None, typer.Option(
        "--since", help="Read messages received on or after YYYY-MM-DD. "
                        "Default: the date of the first sent outreach message.")] = None,
    limit: Annotated[int, typer.Option("--limit", min=1,
                                       help="At most N messages, oldest first.")] = 500,
) -> None:
    """Read the mailbox once (nothing is marked, moved, deleted or sent)."""
    from friction.inbox import service as inbox

    settings = get_settings()
    since_date = _parse_date(since)
    try:
        summary = inbox.check_inbox(_engine(), _make_mailbox(settings), settings, since=since_date,
                              limit=limit)
    except inbox.InboxError as exc:
        err_console.print(str(exc), markup=False, highlight=False)
        raise typer.Exit(2)
    if summary.nothing_sent:
        console.print(inbox.NOTHING_SENT, markup=False, highlight=False)
        return
    if summary.error:
        err_console.print(f"Inbox check failed: {summary.error}", markup=False, highlight=False)
        raise typer.Exit(2)
    for line in inbox.summary_lines(summary):
        console.print(line, markup=False, highlight=False)


@inbox_app.command("list")
def inbox_list(
    company: Annotated[int | None, typer.Option("--company", help="Only this lead.")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n", min=1)] = 50,
) -> None:
    """Show recorded inbox messages matched to leads, newest first."""
    from friction.inbox.service import recent_inbox

    with Session(_engine()) as session:
        if company is not None and session.get(Company, company) is None:
            err_console.print(f"Unknown lead: {company}", markup=False, highlight=False)
            raise typer.Exit(2)
        rows = recent_inbox(session, limit=limit, company_id=company)
        names = {c.id: c.name for c in session.exec(
            select(Company).where(col(Company.id).in_({r.company_id for r in rows}))).all()}
    if not rows:
        console.print("No inbox messages recorded.")
        return
    table = Table("received", "lead", "kind", "from", "subject", "excerpt", "suppressed")
    for r in rows:
        table.add_row(r.received_at.strftime("%Y-%m-%d %H:%M") if r.received_at else "",
                      f"#{r.company_id} {names.get(r.company_id, '')}".strip(), r.kind or "",
                      r.sender or "", r.subject or "", (r.excerpt or "")[:60],
                      ", ".join(r.suppressed))
    console.print(table, markup=False, highlight=False)


if __name__ == "__main__":
    sys.exit(app())
