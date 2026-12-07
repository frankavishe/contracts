# Implementation Plan: Lead Scoring and Export

**Branch**: `004-scoring-export` | **Date**: 2026-12-07 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/004-scoring-export/spec.md`

## Summary

Add the score and export stages of the pipeline. `friction score` reads every stored signal once,
groups them by company, and computes a score for each company that is not permanently closed. The
score is the sum of severities, and an overlap table makes `no_contact_or_booking` and
`no_online_booking` count once (R1). The score and its contributing codes are upserted into a new
`lead_score` table, one row per company (R2). `friction scores` lists the ranking (score desc,
review count desc, id). `friction export` re-scores first (R6). It then writes a UTF-8 CSV of the
top leads with public contact details, a plain-language problem list, and a template outreach draft
(R3). Every sentence in the draft comes from one stored signal and cites its evidence. Values are
guarded against spreadsheet formula injection (R5). Both stages write a `run` row. Neither makes a
network call, and nothing is sent to anyone.

## Technical Context

**Language/Version**: Python ≥3.12, uv

**Primary Dependencies**: Existing ones only (SQLModel, Typer/rich, pydantic-settings). The CSV is
written with the standard-library `csv` module.

**Storage**: The same SQLite file. One new table, `lead_score`. Existing tables are unchanged.

**Testing**: pytest with tmp-file SQLite and seeded `Company`/`Audit`/`Signal` rows. Pure unit tests
for scoring and drafts. The CSV is read back with `csv.reader`. No network.

**Target Platform**: Local CLI (Windows/macOS/Linux)

**Project Type**: Single-project CLI (`src/` layout)

**Performance Goals**: 1,000 companies scored and exported in under 10 s (SC-001). One signals
query plus one scores query; no per-company round trips.

**Constraints**: No network calls (FR-008). The export file is derived and disposable, and it goes
under `exports/` (gitignored).

**Scale/Scope**: Hundreds to a few thousand companies. The default export limit is 50.

## Constitution Check

| Principle | Status | How |
|---|---|---|
| I. Official sources & polite access | PASS | The stages make no network calls. They only read data already collected by stages 1–3. |
| II. Detector-per-signal with evidence | PASS | The score is built only from stored signals. Each draft sentence is produced from exactly one stored signal and quotes its evidence. There is no sentence without a signal (FR-007). |
| III. Idempotent pipeline | PASS | `lead_score` is unique per company and upserted on every run. The export is derived and overwritten. Both stages record a `run` row (stages `score` and `export`). |
| IV. Human in the loop | PASS | Drafts are written to a file for review, with a `[Your name]` placeholder. Nothing is sent. Only public business details are exported. |
| V. Offline fixture tests | PASS | All tests seed SQLite; scoring and drafts are pure functions with positive, negative and edge cases. |
| VI. Simplicity | PASS | One package (`scoring/`) and one table. The templates are a dict, and the overlap rule is a one-entry table. No language model or templating engine. |

Post-design re-check: PASS.

## Project Structure

### Documentation (this feature)

```text
specs/004-scoring-export/
├── plan.md  research.md  data-model.md  quickstart.md  tasks.md (next step)
├── contracts/cli.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/friction/
├── config.py              # + export_dir (FRICTION_EXPORT_DIR, default "exports")
├── models.py              # + LeadScore
├── scoring/
│   ├── __init__.py
│   ├── score.py           # OVERLAP_GROUPS, score_signals()  (pure)
│   ├── drafts.py          # SENTENCES, sentence(), problem_summary(), outreach_draft()  (pure)
│   ├── service.py         # run_scoring(), ranked_leads()
│   └── export.py          # COLUMNS, safe_cell(), write_csv(), run_export()
└── cli.py                 # + score, scores, export
tests/
├── test_scoring.py        # score_signals, overlap, ties, ranked_leads, run_scoring idempotency
├── test_drafts.py         # one sentence per code with evidence, fallbacks, unknown code
├── test_export.py         # columns, order, quoting, formula guard, utf-8, empty export
└── test_cli.py            # + score, scores, export
```

**Structure Decision**: A `scoring/` package beside `audit/` and `dom/`, with the same split of pure
logic and a service that owns the `Run`. The export lives in the same package because it depends on
the ranking and drafts, and it has no second consumer yet (VI).

## Complexity Tracking

No violations.
