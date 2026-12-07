# Implementation Plan: Lead Review Dashboard

**Branch**: `005-dashboard` | **Date**: 2026-12-07 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/005-dashboard/spec.md`

## Summary

Add a local, server-rendered review UI. `friction dashboard` serves a FastAPI app with Jinja
templates on 127.0.0.1:8000 (R1). The list page reuses the phase 4 ranking (`ranked_leads`),
extended with optional signal-code and review-status filters (R3). The lead page shows the
business, each signal with all its evidence, the latest DOM audit and its screenshot, and the
draft. A new `lead_review` table (one row per company) stores the status, the note and an optional
edited draft (R2). Scoring never touches it. The CSV export, from the CLI or downloaded from the
dashboard, gains `status` and `note` columns, uses edited drafts and leaves out rejected leads (R4).
POSTs from another origin are refused (R5). Screenshots are served only from inside
`FRICTION_SCREENSHOT_DIR` (R6). Nothing is sent to anyone.

## Technical Context

**Language/Version**: Python ≥3.12, uv

**Primary Dependencies**: Existing ones, plus `fastapi`, `jinja2`, `uvicorn` and `python-multipart`
(form parsing), as the constitution names for the dashboard. The tests use FastAPI's `TestClient`
(httpx is already installed).

**Storage**: The same SQLite file. One new table, `lead_review`. Existing tables are unchanged.

**Testing**: pytest with tmp-file SQLite seeded with `Company`/`Audit`/`Signal`/`DomAudit` rows, and
`TestClient` against `create_app(engine, settings)`. No network.

**Target Platform**: Local browser + CLI (Windows/macOS/Linux)

**Project Type**: Single project (`src/` layout): a CLI plus a local web app.

**Performance Goals**: The list and a lead page each load in under 1 s with 1,000 companies
(SC-001): one ranked query plus one signals query, and the reviews are loaded in one query.

**Constraints**: Localhost by default. No outbound requests (FR-009). Autoescaped templates, an
Origin check on POSTs, and screenshots kept inside their folder (FR-010).

**Scale/Scope**: One user, hundreds to a few thousand companies.

## Constitution Check

| Principle | Status | How |
|---|---|---|
| I. Official sources & polite access | PASS | The dashboard makes no outbound requests. It reads data already collected. |
| II. Detector-per-signal with evidence | PASS | The lead page shows every evidence field of each signal. The generated draft is unchanged. An edited draft is the user's own text, and the page shows the generated draft beside it. |
| III. Idempotent pipeline | PASS | `lead_review` is unique per company and upserted. Re-scoring does not touch it. A dashboard re-score or download records a `score`/`export` run like the CLI. |
| IV. Human in the loop | PASS | The UI only stores decisions and drafts. There is no send button and no outbound call. |
| V. Offline fixture tests | PASS | The review service and every route are tested with a seeded SQLite file and `TestClient`. |
| VI. Simplicity | PASS | Server-rendered forms, no JS framework and no build step. One `review/` service and one `web/` package. No auth (single local user, see spec Assumptions). |

Post-design re-check: PASS.

## Project Structure

### Documentation (this feature)

```text
specs/005-dashboard/
├── plan.md  research.md  data-model.md  quickstart.md  tasks.md (next step)
├── contracts/http.md  contracts/cli.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/friction/
├── models.py              # + LeadReview
├── review/
│   ├── __init__.py
│   └── service.py         # STATUSES, get_review(s), set_review(), save_draft(), effective_draft()
├── scoring/
│   ├── service.py         # ranked_leads/count_leads: + code, statuses, exclude_statuses filters
│   └── export.py          # + status/note columns, edited drafts, no rejected; CSV to a stream
├── web/
│   ├── __init__.py
│   ├── app.py             # create_app(engine, settings): routes, Origin guard, screenshot route
│   └── templates/         # base.html, leads.html, lead.html, not_found.html
└── cli.py                 # + dashboard
tests/
├── test_review_service.py
├── test_web.py
├── test_export.py         # + new columns, edited draft, rejected excluded
└── test_cli.py            # + dashboard wiring (uvicorn.run patched)
```

**Structure Decision**: `review/` holds the persistence of decisions and is used by both the web
app and the export. `web/` contains only HTTP and templates. The ranking filters go into the
existing `_ranked_query` so the list, the CLI and the CSV share one ordering.

## Complexity Tracking

No violations.
