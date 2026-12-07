---
description: "Task list for 002-audit"
---

# Tasks: Website Audit

**Input**: Design documents from `/specs/002-audit/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli.md

**Tests**: Required by Constitution Principle V (offline, fixture-based).

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [x] T001 Add `PAGESPEED_API_KEY` (SecretStr, optional) and `FRICTION_AUDIT_STALE_DAYS` (int, default 7) to `src/friction/config.py` and `.env.example`

## Phase 2: Foundational

- [x] T002 Add `Audit` and `Signal` tables to `src/friction/models.py` per data-model.md. Signal has `UNIQUE(company_id, code)`, `severity` 1–10, and `evidence` as a JSON dict that "must not be empty"
- [x] T003 [P] `RobotsChecker` (per-host cache; 4xx allows, 401/403 and 5xx disallow, a transport error allows) in `src/friction/audit/robots.py`
- [x] T004 [P] Robots tests (allow, disallow, 404, 403, cached once per host) in `tests/test_robots.py`

## Phase 3: User Story 1 - Audit leads and record signals (P1) 🎯 MVP

**Independent test**: The service audits fixture sites and stores exactly the expected signals with evidence.

- [x] T005 [P] [US1] Fixtures `tests/fixtures/site_good.html`, `site_no_viewport.html`, `site_no_contact.html`, `psi_mobile_slow.json`, `psi_mobile_fast.json`
- [x] T006 [P] [US1] `SiteSnapshot` and `fetch_site()` (normalise the scheme, main GET plus `http://` probe, SSL detection, 1 MB cap, HTML content-type, `max_attempts=2`) in `src/friction/audit/fetch.py`
- [x] T007 [P] [US1] Fetch tests (redirect to https, no redirect, SSL error, DNS error, 500, blocked by robots) in `tests/test_fetch.py`
- [x] T008 [P] [US1] `PageSpeedClient.run()`, `PageSpeedResult`, `PageSpeedError` in `src/friction/audit/pagespeed.py`
- [x] T009 [P] [US1] PSI tests (parsing, key and strategy params, error raises, the report URL has no key) in `tests/test_pagespeed.py`
- [x] T010 [US1] `Finding` (empty evidence raises an error), the HTML page parser and the 7 detectors plus `DETECTORS` in `src/friction/audit/detectors.py`
- [x] T011 [US1] Detector tests (positive and negative for each detector, slow_mobile severity scaling, evidence rule) in `tests/test_detectors.py`
- [x] T012 [US1] `Auditor`, `select_companies()`, `run_audit()` (Audit row, signal sync, Run bookkeeping, per-company commit) in `src/friction/audit/service.py`
- [x] T013 [US1] `audit` command (PSI key warning, `--no-pagespeed`, summary, exit 1 on crash) in `src/friction/cli.py`

## Phase 4: User Story 2 - Re-audit safely and politely (P1)

**Independent test**: Two forced audits leave no duplicates and prune a fixed problem.

- [x] T014 [US2] Service tests (no duplicates, pruning, stale skip and `--force`, closed companies skipped, one company erroring does not fail the run, robots-blocked keeps old signals) in `tests/test_audit_service.py`

## Phase 5: User Story 3 - Review signals (P2)

- [x] T015 [US3] `signals` command (`--company`, `--code`, `-n`; sorted by severity) and a `signals` count column in `leads`, in `src/friction/cli.py`
- [x] T016 [US3] CLI tests (audit without a PSI key warns and exits 0, signals output and filters, leads count) in `tests/test_cli.py`

## Phase 6: Polish

- [x] T017 Update README.md (audit section, `PAGESPEED_API_KEY`) and run `uv run pytest`

## Dependencies

Setup → Foundational → US1 → US2 (tests US1's sync) → US3 → Polish.
Can run in parallel: T003/T004; T005–T009.

## Implementation Strategy

MVP = Phases 1–3. US2 verifies the idempotency built in T012. US3 adds visibility.
