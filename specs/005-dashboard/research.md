# Research: Lead Review Dashboard

All decisions were made from the spec, the constitution and the existing code. No NEEDS
CLARIFICATION items remain.

## R1. Server-rendered FastAPI + Jinja, run by uvicorn
- **Decision**: `create_app(engine, settings) -> FastAPI` builds the app with `Jinja2Templates`
  (autoescape on for `.html`). It uses plain HTML forms with post/redirect/get (303). `friction
  dashboard` calls `uvicorn.run(app, host, port)`. Each request opens its own `Session(engine)`.
- **Rationale**: The constitution names FastAPI + Jinja. Server rendering needs no JS build and is
  easy to test with `TestClient`. A factory that takes the engine lets tests use a tmp database.
- **Alternatives considered**: An SPA with a JSON API (a build step and twice the code). Streamlit
  (not in the constitution, and harder to test offline).

## R2. Review storage: one `lead_review` row per company, created on first save
- **Decision**: A new table with `status`, `note`, `draft` (nullable) and `updated_at`. A company
  without a row is treated as `new` with no note and no edited draft. `save_draft("")` (after
  stripping whitespace) sets `draft = None`. The `note` and the `draft` are limited to 10,000
  characters.
- **Rationale**: The scores are rewritten on every run, so decisions must live apart from
  `lead_score` (FR-006). A missing row means "new", so a brand-new lead needs no backfill.
- **Alternatives considered**: Columns on `lead_score` (lost or complicated on re-score). Columns
  on `company` (mixes discovery data with user decisions).

## R3. Filters in the shared ranked query
- **Decision**: `_ranked_query(min_score, code=None, statuses=None, exclude_statuses=None)`
  outer-joins `lead_review`. A status filter treats a missing row as `new`
  (`coalesce(status, 'new')`). The code filter keeps companies that have a stored `Signal` with that
  code (an `EXISTS` subquery), so a code removed by the overlap rule still matches. `rank` is the
  position in the filtered result.
- **Rationale**: One ordering for the CLI, the dashboard and the CSV. Filtering in SQL keeps the
  `limit` and `count_leads` correct.
- **Alternatives considered**: Filtering in Python after `ranked_leads` (breaks `limit` and
  counts). Matching `lead_score.codes` JSON (SQLite JSON queries are clumsy, and it misses
  overlapped codes).

## R4. Export changes
- **Decision**: `COLUMNS` gains `status`, `note` at the end. `lead_row(lead, review)` uses
  `effective_draft`. `run_export` excludes `rejected`. The writer is split into
  `write_rows(fh, rows)` (a text stream) and `write_csv(path, rows)`. A new
  `export_csv_bytes(engine, *, min_score, limit) -> tuple[Run, bytes]` re-scores, writes to
  `io.StringIO`, records an `export` run with `query="download"` and returns UTF-8-with-BOM bytes.
  Both share one `_export` helper for the Run bookkeeping.
- **Rationale**: The download and the CLI must give the same file (spec US3 scenario 4). The CSV
  safety rules (BOM, `safe_cell`) are reused unchanged.
- **Alternatives considered**: Writing a temporary file and serving it (leaves files behind). A
  separate dashboard-only format (two formats to keep in sync).

## R5. Cross-site POST guard
- **Decision**: A dependency on every POST route compares the host of the `Origin` header (or of
  `Referer` when `Origin` is absent) with the request's `Host` header. A mismatch gives 403. When
  both headers are missing (curl, tests), the request is allowed.
- **Rationale**: The app has no login, so a malicious page could otherwise post forms to
  `127.0.0.1:8000`. Browsers send `Origin` on cross-site form posts. This is lighter than CSRF
  tokens and enough for a single-user localhost tool.
- **Alternatives considered**: Per-session CSRF tokens (needs sessions and secrets). No guard
  (fails FR-010).

## R6. Serving screenshots
- **Decision**: `GET /screenshots/{company_id}` takes the latest `DomAudit` of the company with a
  `screenshot_path`, resolves it, and serves it with `FileResponse` only if it is a file inside
  `Path(settings.screenshot_dir).resolve()` (`Path.is_relative_to`). Anything else gives 404.
- **Rationale**: The path comes from the database, not the URL, and the containment check stops a
  bad stored path from exposing other files.
- **Alternatives considered**: Mounting the whole folder with `StaticFiles` (exposes every file,
  and relative paths depend on the working directory in the same way anyway).

## R7. Lead page with an edited draft
- **Decision**: The page shows the effective draft in the textarea and, when an edited draft
  exists, the current generated draft below it, read-only.
- **Rationale**: Signals may change after editing (spec edge case). The user sees what changed
  without the system rewriting their text.
