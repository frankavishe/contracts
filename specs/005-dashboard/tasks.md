---
description: "Task list for 005-dashboard"
---

# Tasks: Lead Review Dashboard

**Input**: Design documents from `/specs/005-dashboard/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/http.md, contracts/cli.md

**Tests**: Required by Constitution Principle V (offline, seeded SQLite, `TestClient`; no network).

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [X] T001 Add `fastapi`, `jinja2`, `uvicorn` and `python-multipart` to `pyproject.toml` with `uv add` (it updates `uv.lock`). Create empty `src/friction/review/__init__.py` and `src/friction/web/__init__.py`.

## Phase 2: Foundational

- [X] T002 Add the `LeadReview` table (`__tablename__ = "lead_review"`) to `src/friction/models.py` per data-model.md: `company_id` FK "unique and indexed", `status` str "not null, default `new`", `note` str nullable, `draft` str nullable, `updated_at` UTC (`utcnow`). Do not change the existing tables.
- [X] T003 In `src/friction/review/service.py`: `STATUSES = ("new", "to_contact", "contacted", "rejected")`, `MAX_TEXT = 10_000`, `get_review(session, company_id) -> LeadReview | None`, `get_reviews(session, ids) -> dict[int, LeadReview]` (one query), `set_review(session, company_id, status, note)` (a `ValueError` for an unknown status or a note over `MAX_TEXT`; empty note → `None`; upsert; `updated_at`; commit), `save_draft(session, company_id, text)` ("whitespace stripped empty → `draft = None`", `ValueError` over `MAX_TEXT`; upsert; commit), `status_of(review)` (`"new"` when `None`) and `effective_draft(company, signals, review)` (`review.draft` or `outreach_draft(company, signals)`).
- [X] T004 Extend `_ranked_query` / `ranked_leads` / `count_leads` in `src/friction/scoring/service.py` with keyword-only `code: str | None = None`, `statuses: Collection[str] | None = None`, `exclude_statuses: Collection[str] | None = None` (research R3): an outer join to `LeadReview` with `coalesce(LeadReview.status, "new")`, and the code filter as `EXISTS` over `Signal` (company_id, code). Ordering and the default behaviour do not change.
- [X] T005 [P] `tests/test_review_service.py`: no row → `status_of` is `new`, no note; `set_review` creates and then updates one row; an invalid status or an over-long note raises and stores nothing; `save_draft` stores the text and blank resets to `None`; `effective_draft` prefers the edited text; `run_scoring` leaves reviews untouched; the `ranked_leads` filters `code` (it matches an overlapped code too), `statuses=["new"]` (includes rows without a review), `exclude_statuses=["rejected"]`, and `count_leads` with the same filters.

## Phase 3: User Story 1 - Browse ranked leads and inspect the evidence (P1) 🎯 MVP

**Independent test**: With a seeded DB, `GET /` lists leads in `scores` order and filters by min score, code and status; `GET /leads/{id}` shows each signal's evidence values, the DOM-audit info, the screenshot tag and the draft; an unknown id gives 404.

- [X] T006 [US1] In `src/friction/web/app.py`: `create_app(engine, settings=None) -> FastAPI` (settings default `get_settings()`), `Jinja2Templates` from `Path(__file__).parent / "templates"`, and a per-request `Session(engine)`. Routes per contracts/http.md: `GET /` (query `min_score` ge=1 default 1, `code`, `status` restricted to `STATUSES`, `limit` ge=1 default 100; it uses `ranked_leads` + `get_reviews`), `GET /leads/{company_id}` (company, `LeadScore` or none, all signals ordered by severity desc then code, latest `DomAudit` by `audited_at`, review, `effective_draft` and the generated draft; 404 → `not_found.html` with status 404), `POST /score` (`run_scoring`, 303 → `/`), and `GET /screenshots/{company_id}` (research R6: the latest DomAudit with a `screenshot_path`; `Path(...).resolve()` must be a file and `is_relative_to(Path(settings.screenshot_dir).resolve())`, else 404; `FileResponse`).
- [X] T007 [US1] Templates in `src/friction/web/templates/`: `base.html` (title, nav: Leads, a Re-score form button, Download CSV; minimal inline CSS; no external assets), `leads.html` (the filter form with the current values kept, the table per contracts/http.md, the "No scored leads" message with the hint), `lead.html` (details, "closed" note, a signals table with every evidence `key: value`, the DOM-audit block with `<img src="/screenshots/{id}">` or "No screenshot"; the review and draft forms are added in US2/US3), `not_found.html`. All output autoescaped; no `|safe`.
- [X] T008 [US1] The Origin guard (research R5) as a dependency in `src/friction/web/app.py` on every POST route: take the netloc of `Origin`, or else of `Referer`; if present and different from the `Host` header → 403; if both are missing → allow.
- [X] T009 [US1] `tests/test_web.py` (a fixture: seeded engine + `TestClient(create_app(engine, Settings(screenshot_dir=tmp)))`): the list order equals `ranked_leads`; the `min_score`/`code`/`status` filters; the empty-DB message; the detail shows the evidence values (for example `9.4`, the URL), the booking provider and `/screenshots/<id>`; a 404 for an unknown id; HTML in a company name is escaped (`&lt;script&gt;`); the screenshot route serves a file inside the dir, and gives 404 for a path outside it (`../secret.png`), a missing file or no DOM audit; `POST /score` gives 303 and records a `score` run; a POST with `Origin: http://evil.example` gives 403, and one with the matching origin succeeds.

## Phase 4: User Story 2 - Record a review decision and a note per lead (P1)

**Independent test**: Posting a status and note persists them, the list shows and filters by them, and re-scoring keeps them.

- [X] T010 [US2] `POST /leads/{company_id}/review` in `src/friction/web/app.py` (form `status`, `note=""`; 404 unknown id; `set_review`; `ValueError` → 400; 303 → `/leads/{id}`), and the review form in `lead.html` (a status `<select>` with the current value selected, the note `<textarea>`, a save button, the last-changed time).
- [X] T011 [US2] Extend `tests/test_web.py`: saving sets the status and note (the detail and the list show them; `?status=to_contact` filters); an invalid status gives 400 with nothing stored; an over-long note gives 400; an unknown id gives 404; a cross-origin post gives 403 with nothing stored; `POST /score` keeps the review.

## Phase 5: User Story 3 - Edit the draft and download the reviewed CSV (P2)

**Independent test**: Edit one lead's draft and reject another; `GET /export.csv` and `friction export` both contain the edited draft and the status/note columns and leave out the rejected lead.

- [X] T012 [US3] `POST /leads/{company_id}/draft` in `src/friction/web/app.py` (form `draft=""`; `save_draft`; `ValueError` → 400; 404; 303), and the draft form in `lead.html` (a textarea with the effective draft, a "Save draft" button, the hint "Save empty to restore the generated draft", and the generated draft shown read-only when an edited draft exists, research R7).
- [X] T013 [US3] In `src/friction/scoring/export.py`: `COLUMNS += ["status", "note"]`; `lead_row(lead, review=None)` uses `effective_draft` and appends `status_of(review)` and `review.note`; split `write_rows(fh, rows) -> int` (a text stream, `csv.writer` with `\r\n`, header + `safe_cell`) from `write_csv(path, rows)`; a shared `_export(engine, query, write, *, min_score, limit)` helper (re-scores, `export` Run bookkeeping, `exclude_statuses=("rejected",)` for both the rows and `count_leads`, `get_reviews` for the rows); `run_export(engine, path, ...)` keeps its behaviour; a new `export_csv_bytes(engine, *, min_score=1, limit=50) -> tuple[Run, bytes]` writes to `io.StringIO`, records `query="download"` and returns `"﻿" + text` encoded as UTF-8.
- [X] T014 [US3] `GET /export.csv` in `src/friction/web/app.py` (query `min_score` ge=1 default 1, `limit` ge=1 default 50; `export_csv_bytes`; `Response(media_type="text/csv; charset=utf-8")` with `Content-Disposition: attachment; filename="leads-<UTC %Y%m%d>.csv"`).
- [X] T015 [US3] Tests: in `tests/test_web.py`, the draft save, show and reset; the generated draft shown beside an edited one; `/export.csv` starts with a BOM, the header equals `COLUMNS`, it holds the edited draft, the status and the note, has no rejected lead, and records an `export` run with `query="download"`. In `tests/test_export.py`, update for the new columns, and check that `run_export` uses the edited draft, leaves out rejected leads, and does not count them in `skipped`. Fix any phase 4 test that compares full rows.

## Phase 6: CLI and Polish

- [X] T016 CLI `dashboard [--host 127.0.0.1] [--port 8000]` in `src/friction/cli.py` per contracts/cli.md (prints the URL line, a no-login warning for a host outside `127.0.0.1`/`localhost`, `uvicorn.run(create_app(_engine()), host=host, port=port)`), with a test in `tests/test_cli.py` that monkeypatches `uvicorn.run` and checks the host, port and output.
- [X] T017 Update README.md: a Phase 5 usage section (`dashboard`, the statuses, editing drafts, the CSV changes, localhost only and no login, nothing sent), and mark `005-dashboard` ✅. Run `uv run pytest` (all green) and the quickstart smoke run.

## Dependencies

Setup → Foundational (T002–T005) → US1 (T006–T009) → US2 (T010–T011) and US3 (T012–T015, needs `review` and the web app) → Polish (T016–T017).
T005 can run alongside T006–T007 once T002–T004 are done. US2 and US3 touch the same files (`app.py`, `lead.html`), so they run in sequence.

## Implementation Strategy

MVP = Phases 1–3: a browsable, evidence-rich read-only dashboard. US2 adds review tracking, and US3 adds draft editing and the reviewed CSV. Stop after each phase and run `uv run pytest`.
