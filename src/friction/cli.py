"""`friction` command-line interface."""

import sys
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table
from sqlmodel import Session, col, select

from friction.config import get_settings
from friction.db import init_db, make_engine
from friction.discovery.places import MAX_RESULTS, PlacesClient, PlacesError
from friction.discovery.service import run_discovery
from friction.models import Company, Run
from friction.net import Pacer, make_client

app = typer.Typer(help="Friction-spotting lead scraper.", no_args_is_help=True)
console = Console()
err_console = Console(stderr=True)


def _engine():
    engine = make_engine(get_settings().db_path)
    init_db(engine)
    return engine


@app.command()
def discover(
    keyword: Annotated[str, typer.Argument(help="Business category, e.g. 'clinic'.")],
    location: Annotated[str, typer.Option("--location", "-l", help="e.g. 'Dar es Salaam'.")],
    limit: Annotated[int, typer.Option("--limit", "-n", min=1, max=MAX_RESULTS)] = MAX_RESULTS,
    region: Annotated[str, typer.Option(help="Region bias (CLDR code).")] = "tz",
) -> None:
    """Find businesses via Google Places and store them as leads."""
    settings = get_settings()
    if not settings.google_places_api_key or not settings.google_places_api_key.get_secret_value():
        err_console.print("[red]GOOGLE_PLACES_API_KEY is not set.[/red] Add it to .env "
                          "(see .env.example).")
        raise typer.Exit(2)
    engine = _engine()
    with make_client() as http:
        client = PlacesClient(http, settings.google_places_api_key.get_secret_value(),
                              Pacer(settings.min_interval))
        pages = client.iter_pages(keyword, location, limit=limit, region=region or None)
        try:
            run = run_discovery(engine, pages, keyword=keyword, location=location)
        except PlacesError as exc:
            err_console.print(f"[red]Discovery failed:[/red] {exc}")
            raise typer.Exit(1)
    console.print(f"Run #{run.id}: found={run.found} new={run.new} "
                  f"updated={run.updated} skipped={run.skipped}")
    if run.found == 0:
        console.print("No businesses matched. Try a broader keyword or location.")


@app.command()
def leads(
    limit: Annotated[int, typer.Option("--limit", "-n")] = 50,
    show_all: Annotated[bool, typer.Option("--all", help="Include permanently closed.")] = False,
) -> None:
    """List stored companies, most-reviewed first."""
    with Session(_engine()) as session:
        stmt = select(Company)
        if not show_all:
            stmt = stmt.where((Company.business_status != "CLOSED_PERMANENTLY")
                              | col(Company.business_status).is_(None))
        stmt = stmt.order_by(col(Company.review_count).desc()).limit(limit)
        rows = session.exec(stmt).all()
    table = Table("id", "name", "rating", "reviews", "website", "phone")
    for c in rows:
        table.add_row(str(c.id), c.name, f"{c.rating:.1f}" if c.rating else "—",
                      str(c.review_count), c.website or "—", c.phone or "—")
    console.print(table)
    console.print(f"{len(rows)} lead(s)")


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


if __name__ == "__main__":
    sys.exit(app())
