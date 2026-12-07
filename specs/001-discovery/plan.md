# Implementation Plan: Lead Discovery

**Branch**: `001-discovery` | **Date**: 2026-12-07 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-discovery/spec.md`

## Summary

Build the project skeleton and the first pipeline stage. A `friction discover "<keyword>"
--location "<place>"` command calls the Google Places API (New) Text Search endpoint. One field mask
returns the listing and its contact fields, so no separate Place Details call is needed (see
research.md). The command pages through up to 60 results and upserts each place into a local
SQLite `company` table keyed by `place_id`. Each run is recorded in a `run` table. `friction leads`
and `friction runs` list what was stored.

## Technical Context

**Language/Version**: Python ≥3.12 (local interpreter 3.14), managed with uv

**Primary Dependencies**: httpx (HTTP client), SQLModel (ORM over SQLite), Typer (CLI),
pydantic-settings (config/.env), rich (tables, through Typer)

**Storage**: SQLite file `friction.db` in the project root (path configurable with `FRICTION_DB`)

**Testing**: pytest with `httpx.MockTransport` and recorded JSON fixtures; in-memory SQLite

**Target Platform**: Local CLI on Windows/macOS/Linux

**Project Type**: Single-project CLI (`src/` layout)

**Performance Goals**: A full 3-page discovery finishes in under 2 minutes (SC-004). Expected time
is under 10 s.

**Constraints**: Respect Places quota. Requests are paced at ≥1 s apart, and 429/5xx are retried
with exponential backoff (max 4 attempts). The API key is never logged.

**Scale/Scope**: Hundreds to a few thousand companies, single user

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Status | How |
|---|---|---|
| I. Official sources & polite access | PASS | Google Places API (New) only. The pacer and backoff come from a shared `net` helper. The User-Agent is generic `friction-lead-scraper/0.1`. |
| II. Detector-per-signal with evidence | N/A | No signals in this phase. The `company` table is designed so signals can attach later. |
| III. Idempotent pipeline, SQLite truth | PASS | Upsert on `place_id`. A `run` row is written for every invocation, with counts and status. |
| IV. Human in the loop | PASS | No outreach. Only public listing data is stored. |
| V. Offline fixture tests | PASS | The Places client is tested with MockTransport and fixtures. The CLI is tested with CliRunner and the client stubbed. |
| VI. Small phases, simplicity | PASS | No repository/service layers. Modules are `places.py`, `db.py` and `cli.py`. |

Post-design re-check: PASS. There are no violations, so Complexity Tracking is empty.

## Project Structure

### Documentation (this feature)

```text
specs/001-discovery/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/cli.md
└── tasks.md
```

### Source Code (repository root)

```text
pyproject.toml            # uv project, console script `friction = friction.cli:app`
.env.example              # GOOGLE_PLACES_API_KEY=
src/friction/
├── __init__.py
├── config.py             # Settings (pydantic-settings): api key, db path, pacing
├── db.py                 # engine/session factory, init_db()
├── models.py             # Company, Run (SQLModel tables)
├── net.py                # make_client(), Pacer, request_with_retry()
├── discovery/
│   ├── __init__.py
│   ├── places.py         # PlacesClient.search_text() -> list[PlaceResult]
│   └── service.py        # run_discovery(): orchestrates the client, upsert and Run bookkeeping
└── cli.py                # Typer app: discover, leads, runs
tests/
├── conftest.py           # in-memory engine fixture
├── fixtures/places_page1.json, places_page2.json
├── test_places_client.py
├── test_discovery_service.py
└── test_cli.py
```

**Structure Decision**: A single `src/friction` package. Later phases add `audit/`, `detectors/`,
`scoring.py` and `web/` beside `discovery/`.

## Complexity Tracking

No violations.
