# Implementation Plan: Suppression List

**Branch**: `008-suppression-list` | **Date**: 2026-12-08 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/008-suppression-list/spec.md`

## Summary

The user can record addresses and domains that must never be emailed, and every send path refuses
them.

- A new module `outreach/suppression.py` normalises values, stores entries in a new `suppression`
  table, matches an address against address entries and against its domain and parent domains
  (R1–R3), and works out the recipient prefill and send default without suppressed addresses (R5).
- `outreach/service.py` `prepare()` refuses a suppressed recipient. `send_outreach` already calls
  `prepare` under its lock, so the same check runs again at confirm time (R4).
- The dashboard flags suppressed addresses on the lead page, offers a one-step "Suppress" form, and
  gains a suppression list page to add and remove entries (R6).
- The CLI gains `friction suppress add|list|remove`. `friction emails` flags suppressed rows and
  `friction send` without `--to` skips them (R7).

## Technical Context

**Language/Version**: Python ≥3.12, uv

**Primary Dependencies**: Existing ones only (SQLModel, Typer, FastAPI + Jinja). `re` from the
standard library.

**Storage**: The same SQLite file. One new table, `suppression`, created by `init_db`.

**Testing**: pytest. Pure tests for normalising and matching over a seeded in-memory DB. Send
refusals through `prepare` / `send_outreach` with the fake sender. Dashboard via `TestClient`, CLI
via `CliRunner`. No network.

**Target Platform**: Local CLI + browser (Windows/macOS/Linux)

**Project Type**: Single project (`src/` layout).

**Performance Goals**: One indexed query per suppression check (at most ~6 candidate values).

**Constraints**: A suppressed recipient is never sent to from any path. Suppression never changes
statuses, scores, signals, found emails or history.

**Scale/Scope**: One user, tens to hundreds of entries.

## Constitution Check (v1.1.0)

| Principle | Status | How |
|---|---|---|
| I. Official sources & polite access | PASS | No outbound requests. |
| II. Detector-per-signal with evidence | PASS | Not a signal. Signals are untouched. |
| III. Idempotent pipeline, SQLite | PASS | Not a pipeline stage, so no run record. Entries are unique by value; adding an existing value changes nothing. |
| IV. Human in the loop | PASS | Strengthens it: a refusal before the confirmation step and again at send time. Stored data is addresses the human enters, which Principle IV permits. |
| V. Offline fixture tests | PASS | Seeded DB, fake sender, `TestClient`, `CliRunner`. |
| VI. Simplicity | PASS | One module, one table, no new dependency, no new stage. |
| Security constraints | PASS | No new secrets. All state changes are form posts behind the existing `same_origin` guard. Stored text is auto-escaped by Jinja. |

Post-design re-check: PASS.

## Project Structure

### Documentation (this feature)

```text
specs/008-suppression-list/
├── plan.md  research.md  data-model.md  quickstart.md  tasks.md (next step)
├── contracts/cli.md  contracts/http.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/friction/
├── models.py                    # + Suppression
├── outreach/
│   ├── suppression.py           # NEW: normalize_value, find_suppression, suppression_map,
│   │                            #      add_suppression, remove_suppression, remove_by_id,
│   │                            #      list_suppressions, domain_warning,
│   │                            #      best_sendable_email, recipient_prefill
│   └── service.py               # prepare(): refuse suppressed recipients
├── web/app.py                   # lead route flags + prefill; suppress / list / add / delete routes
├── web/templates/lead.html      # flags and "Suppress" forms
├── web/templates/suppressions.html  # NEW
├── web/templates/base.html      # nav link
└── cli.py                       # + `suppress` group; `emails` column; `send` default
tests/
├── test_suppression.py          # normalising, matching, add/remove, prefill, best sendable
├── test_outreach.py             # refusal in prepare and at confirm, nothing stored
├── test_web_suppress.py         # lead page, routes, cross-origin, prefill
└── test_cli.py                  # suppress commands, emails flag, send default
README.md                        # Phase 8 section
```

**Structure Decision**: The list belongs to outreach, because it only affects sending.
`outreach/service.py` imports `find_suppression` from `outreach/suppression.py`, and that module
does not import `outreach/service.py` at module level, so there is no import cycle (R1).
`audit/emails.py` stays unchanged and free of outreach imports.

## Complexity Tracking

No violations.
