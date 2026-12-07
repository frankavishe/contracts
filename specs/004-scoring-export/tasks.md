---
description: "Task list for 004-scoring-export"
---

# Tasks: Lead Scoring and Export

**Input**: Design documents from `/specs/004-scoring-export/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli.md

**Tests**: Required by Constitution Principle V (offline, seeded SQLite; no network).

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [X] T001 Add `FRICTION_EXPORT_DIR` (str, default `exports`) as `export_dir` in `src/friction/config.py`, plus a commented entry in `.env.example`. `exports/` is already in `.gitignore`.

## Phase 2: Foundational

- [X] T002 Add the `LeadScore` table (`__tablename__ = "lead_score"`) to `src/friction/models.py` per data-model.md: `company_id` FK unique and indexed, `run_id` FK nullable, `score` int ≥ 0, `codes` JSON list (`sa_column=Column(JSON, nullable=False)`, default `[]`), `scored_at` UTC indexed. Do not change the existing tables.
- [X] T003 [P] Create an empty `src/friction/scoring/__init__.py`.

## Phase 3: User Story 1 - Score every lead from its signals (P1) 🎯 MVP

**Independent test**: With seeded companies and signals, `run_scoring` stores the expected scores, and `ranked_leads` orders them by score, then review count, then id.

- [X] T004 [US1] In `src/friction/scoring/score.py`: `OVERLAP_GROUPS = (frozenset({"no_contact_or_booking", "no_online_booking"}),)` and `score_signals(signals) -> Scored` (a dataclass with `score: int` and `signals: list[Signal]`, the contributing ones ordered by severity desc, then code, plus a `codes` property). Within an overlap group only the highest-severity signal counts. No signals gives `Scored(0, [])`.
- [X] T005 [US1] In `src/friction/scoring/service.py`: `run_scoring(engine, *, company_id=None) -> Run` (`stage="score"`, query `"all"` or `"company #<id>"`). It loads the companies, their signals (one query) and the existing `LeadScore` rows. It deletes the rows of `CLOSED_PERMANENTLY` companies (skipped += 1) and upserts the others (found += 1, new += score > 0, updated += row new or score changed). It uses the Run try/finally bookkeeping of `run_dom_audit`. Also `RankedLead(rank, company, lead_score, signals)` and `ranked_leads(session, *, min_score=1, limit=None) -> list[RankedLead]`, which excludes closed companies, orders by score desc, review_count desc, id, and returns the contributing signals in `codes` order.
- [X] T006 [US1] `tests/test_scoring.py`: the sum of severities; overlap keeps the higher booking code only; no signals gives 0; code order; ties broken by review count, then id; closed companies are not scored and their old row is deleted; `--company` touches only one row; `min_score` and `limit` filters; the `Run` counts.
- [X] T007 [US1] CLI `score [--company]` and `scores [-n 20] [--min-score 1]` in `src/friction/cli.py` per contracts/cli.md, with tests in `tests/test_cli.py` (summary line; ranking table; the "No scored leads" message).

## Phase 4: User Story 2 - Export a ranked CSV with outreach drafts (P1)

**Independent test**: Exporting from a seeded database writes one row per lead in rank order, with the contract columns and a draft per row that mentions every scored problem with its evidence value.

- [X] T008 [US2] In `src/friction/scoring/drafts.py`: `SENTENCES` (code → `ev -> str`, one per research R3 code, citing its evidence and with a shorter variant when a value is missing), `LABELS` (code → `ev -> str`, short labels such as `slow mobile load (9.4 s)`), `sentence(signal)` and `label(signal)` with a generic fallback for unknown codes, `problem_summary(signals) -> str` (`; `-joined labels) and `outreach_draft(company, signals) -> str` (greeting by name, one sentence per signal, offer, `[Your name]`).
- [X] T009 [US2] `tests/test_drafts.py`: each known code's sentence contains its evidence value (url, status, `9.4 s`, maps URL); a missing value gives no `None`; an unknown code uses the generic sentence; the draft has the greeting, one sentence per signal in order, and the placeholder, and no sentence for a code that is not passed.
- [X] T010 [US2] In `src/friction/scoring/export.py`: `COLUMNS` (data-model.md), `safe_cell(value)` (`'` prefix for strings starting with `= + - @ \t \r`), `lead_row(lead) -> list`, `write_csv(path, rows)` (create the parent folder, `utf-8-sig`, `newline=""`, `csv.writer`), and `run_export(engine, path, *, min_score=1, limit=50) -> Run`. It calls `run_scoring(engine)` first, then records an `export` Run with `query=str(path)`, `found` = rows written and `skipped` = eligible leads beyond the limit. An `OSError` marks the run failed and re-raises.
- [X] T011 [US2] `tests/test_export.py`: the header equals `COLUMNS`; rows are in rank order; the limit and min-score apply; commas, quotes, newlines and non-ASCII names round-trip through `csv.reader`; the file starts with a BOM; `=cmd` and `+255…` are prefixed with `'`; an empty export writes the header only; an existing file is overwritten; the run is recorded.
- [X] T012 [US2] CLI `export [-o PATH] [-n 50] [--min-score 1]` in `src/friction/cli.py` (default path `<export_dir>/leads-<UTC %Y%m%d>.csv`), with tests in `tests/test_cli.py` (the `Exported <n> lead(s) to <path>` line; the 0-lead message; an unwritable path exits 1).

## Phase 5: User Story 3 - Re-run scoring and export safely (P2)

**Independent test**: Scoring twice with a signal removed in between leaves one row per company with a lower score, and both runs are recorded.

- [X] T013 [US3] Extend `tests/test_scoring.py` and `tests/test_export.py`: two scoring runs give exactly one `lead_score` per company; deleting a company's signals and re-scoring gives 0 and removes it from the export; changing a signal after scoring is reflected by the next export without a manual `score` (the export re-scores); `score` and `export` runs are stored with status `success`.

## Phase 6: Polish

- [X] T014 Update README.md: a Phase 4 usage section (`score`, `scores`, `export`, the scoring rule, the CSV columns, `FRICTION_EXPORT_DIR`), and mark `004-scoring-export` ✅. Run `uv run pytest` (all green) and the quickstart smoke run.

## Dependencies

Setup → Foundational (T002–T003) → US1 (T004–T007) → US2 (T008–T012, needs `ranked_leads`) → US3 (T013) → Polish.
T008/T009 (pure drafts) can run alongside US1.

## Implementation Strategy

MVP = Phases 1–3: `friction score` and `friction scores` rank the leads. US2 adds the deliverable CSV, and US3 hardens the re-runs. Stop after each phase and run `uv run pytest`.
