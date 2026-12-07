# Quickstart: Website Audit

## Prerequisites
- Phase 1 done, with companies stored (`friction discover ...`).
- Optional: a Google Cloud API key with the **PageSpeed Insights API** enabled, set as
  `PAGESPEED_API_KEY` in `.env`.

## Validate offline
```powershell
uv run pytest
```
Expected: all tests pass. They cover the detectors (positive, negative and error cases), robots
handling, PSI parsing, signal idempotency and the CLI.

## Live smoke test
```powershell
uv run friction audit -n 3
uv run friction signals
uv run friction leads
uv run friction audit -n 3            # everything is recent, so: "Nothing to audit."
uv run friction audit -n 3 --force    # re-audit: new=0, no duplicates (SC-002)
uv run friction runs
```
Expected results:
- Each signal row shows evidence (a URL or a measured value).
- `leads` shows signal counts.
- `runs` shows the `audit` runs as `success`.

See [contracts/cli.md](contracts/cli.md) and [data-model.md](data-model.md).
