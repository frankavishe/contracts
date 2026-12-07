# Quickstart: Lead Discovery

## Prerequisites
- uv installed
- A Google Cloud project with **Places API (New)** enabled, billing on, and an API key
  (restrict the key to the Places API)

## Setup
```powershell
uv sync
Copy-Item .env.example .env   # then set GOOGLE_PLACES_API_KEY=...
```

## Validate offline (no key needed)
```powershell
uv run pytest
```
Expected: all tests pass. The client, the upsert/idempotency logic and the CLI exit codes are
covered by fixtures.

## Live smoke test
```powershell
uv run friction discover clinic --location "Dar es Salaam" --limit 5
uv run friction leads
uv run friction discover clinic --location "Dar es Salaam" --limit 5   # re-run
uv run friction runs
```
Expected results:
- The first run reports `new=5`.
- The second run reports `new=0 updated=5` (SC-002).
- `leads` shows 5 rows sorted by review count.

## Full run (SC-001)
```powershell
uv run friction discover clinic --location "Dar es Salaam"
uv run friction discover "dental clinic" --location "Dar es Salaam"
uv run friction discover hospital --location "Dar es Salaam"
```
Expected: 40 or more distinct companies after the first command, and overlapping results are
de-duplicated. See [contracts/cli.md](contracts/cli.md) and [data-model.md](data-model.md).
