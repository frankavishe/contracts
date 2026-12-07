---
description: "Task list for 001-discovery"
---

# Tasks: Lead Discovery

**Input**: Design documents from `/specs/001-discovery/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli.md

**Tests**: Required by Constitution Principle V (offline, fixture-based).

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [x] T001 Create `pyproject.toml` (uv, src layout, console script `friction`), `.gitignore`, `.env.example`
- [x] T002 Add deps: httpx, sqlmodel, typer, pydantic-settings; dev: pytest; run `uv sync`

## Phase 2: Foundational

- [x] T003 [P] Settings (api key as SecretStr, db path, min interval) in `src/friction/config.py`
- [x] T004 [P] `Company` and `Run` models in `src/friction/models.py` per data-model.md
- [x] T005 Engine/session factory + `init_db()` in `src/friction/db.py`
- [x] T006 [P] `Pacer` + `request_with_retry()` + `make_client()` in `src/friction/net.py`
- [x] T007 [P] Test retry/backoff behaviour (429→200, 403 no retry) in `tests/test_net.py`
- [x] T008 In-memory engine fixture in `tests/conftest.py`

## Phase 3: User Story 1 - Discover businesses (P1) 🎯 MVP

**Independent test**: `friction discover clinic -l "Dar es Salaam" -n 5` stores 5 companies.

- [x] T009 [P] [US1] Record fixtures `tests/fixtures/places_page1.json`, `places_page2.json`
- [x] T010 [P] [US1] Client tests (field mask header, pagination, limit, parsing missing fields) in `tests/test_places_client.py`
- [x] T011 [US1] `PlacesClient.search_text()` + `PlaceResult` in `src/friction/discovery/places.py`
- [x] T012 [US1] `run_discovery()` (upsert, Run bookkeeping, per-page commit, failure → `failed`) in `src/friction/discovery/service.py`
- [x] T013 [US1] `discover` command with exit codes per contract in `src/friction/cli.py`

## Phase 4: User Story 2 - Idempotent re-runs (P1)

**Independent test**: Running discovery twice → second run `new=0`, fields updated.

- [x] T014 [US2] Service tests: re-run creates no duplicates, updates review_count/last_seen_at, partial failure keeps saved rows, in `tests/test_discovery_service.py`

## Phase 5: User Story 3 - List leads and runs (P2)

- [x] T015 [US3] `leads` (sorted by reviews, hide permanently closed unless `--all`) and `runs` commands in `src/friction/cli.py`
- [x] T016 [US3] CLI tests (missing key → exit 2, discover summary, leads ordering) in `tests/test_cli.py`

## Phase 6: Polish

- [x] T017 README.md with setup + quickstart; run `uv run pytest`; live smoke test if key present

## Dependencies

Setup → Foundational → US1 → US2 (tests US1's upsert) → US3 → Polish.
Parallel: T003/T004/T006 together; T009/T010 together.

## Implementation Strategy

MVP = Phases 1–3. US2 is verification of upsert built in T012. US3 adds visibility.
