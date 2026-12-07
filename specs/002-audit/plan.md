# Implementation Plan: Website Audit

**Branch**: `002-audit` | **Date**: 2026-12-07 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/002-audit/spec.md`

## Summary

Add the second pipeline stage. `friction audit` selects companies that are due for an audit (not
audited within 7 days and not permanently closed). For each one it reads robots.txt, fetches the
home page with httpx (once over the stored address and once over the `http://` variant), runs
Google PageSpeed Insights (mobile) if a key is configured, and passes the results through seven
pure detector functions. Every audit is stored as an `audit` row. Findings are synced into a
`signal` table keyed by `(company_id, code)`: upsert what is detected, delete what is not. A `run`
row with `stage="audit"` records the counts. `friction signals` lists the findings, and `leads`
gets a signals column.

## Technical Context

**Language/Version**: Python ≥3.12, uv

**Primary Dependencies**: Existing ones only: httpx, SQLModel, Typer/rich, pydantic-settings.
HTML is parsed with stdlib `html.parser`, and robots.txt with stdlib `urllib.robotparser`.

**Storage**: The same SQLite file. Two new tables (`audit`, `signal`), created by `create_all`.

**Testing**: pytest, `httpx.MockTransport`, HTML/JSON fixtures, tmp-file SQLite

**Target Platform**: Local CLI

**Project Type**: Single-project CLI (`src/` layout)

**Performance Goals**: 20 companies with PageSpeed in under 5 minutes (SC-001). PSI takes about
10–30 s per URL, while the site fetches take about 1–3 s per company.

**Constraints**: Site fetches are paced with `FRICTION_MIN_INTERVAL` and make at most 2 attempts.
PSI calls have their own pacer and a 120 s timeout. robots.txt is honoured. Keys are never logged
or stored in evidence.

**Scale/Scope**: Hundreds of companies per run at most. The default limit is 20.

## Constitution Check

| Principle | Status | How |
|---|---|---|
| I. Official sources & polite access | PASS | PageSpeed Insights API for speed. Direct fetches touch only the business's own home page and robots.txt, use the generic User-Agent, are paced, and honour robots.txt. |
| II. Detector-per-signal with evidence | PASS | There are seven separate detector functions, each with a fixed `code` and severity. `Finding` rejects empty evidence. |
| III. Idempotent pipeline | PASS | Signals are unique on `(company_id, code)`, upserted and pruned. Each audit and each run is recorded. |
| IV. Human in the loop | PASS | No outreach. Only public website facts are stored. |
| V. Offline fixture tests | PASS | Every detector and client has unit tests (positive, negative and error) using MockTransport. |
| VI. Simplicity | PASS | Detectors are plain functions in one module. There is no plugin system and no new dependencies. |

Post-design re-check: PASS.

## Project Structure

### Documentation (this feature)

```text
specs/002-audit/
├── plan.md  research.md  data-model.md  quickstart.md  tasks.md
├── contracts/cli.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/friction/
├── config.py            # + pagespeed_api_key, audit_stale_days
├── models.py            # + Audit, Signal
├── audit/
│   ├── __init__.py
│   ├── robots.py        # RobotsChecker: per-host cached robots.txt
│   ├── fetch.py         # SiteSnapshot, fetch_site(): main and http:// probe
│   ├── pagespeed.py     # PageSpeedClient, PageSpeedResult, PageSpeedError
│   ├── detectors.py     # Finding, page parser, 7 detectors, DETECTORS
│   └── service.py       # Auditor, select_companies(), run_audit()
└── cli.py               # + audit, signals; leads gets a signals column
tests/
├── fixtures/site_good.html, site_no_viewport.html, site_no_contact.html,
│   psi_mobile_slow.json, psi_mobile_fast.json
├── test_robots.py  test_fetch.py  test_pagespeed.py
├── test_detectors.py  test_audit_service.py
└── test_cli.py          # + audit and signals tests
```

**Structure Decision**: An `audit/` package beside `discovery/` that follows the same client plus
service split.

## Complexity Tracking

No violations.
