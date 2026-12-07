# Quickstart: Conversion DOM Audit

## Prerequisites
- Phases 1–2 are working, with a database containing discovered and audited leads.
- One-time setup: `uv sync`, then `uv run playwright install chromium`.

## Offline validation (required)
```powershell
uv run pytest
```
Expected: all tests pass, with no network or browser used. The tests cover the detectors on
rendered-HTML fixtures, a fake renderer, eligibility and staleness, signal ownership in both
directions, and the CLI using a fake renderer.

## Manual smoke run (live, small limit)
```powershell
uv run friction audit -n 5                 # make sure basic audits exist
uv run friction dom-audit -n 3
uv run friction dom-audits
uv run friction signals --code no_online_booking
uv run friction audit --force -n 5         # then confirm the DOM signals are still listed
uv run friction signals --code no_whatsapp
```
Expected:
- The `Run #… checked=… signals=…` line appears, and `screenshots/<id>-<ts>.png` files exist for
  the checked companies.
- `dom-audits` shows a stack (for example `WordPress`) and booking and WhatsApp results.
- Running `audit --force` again does not remove `no_online_booking` or `no_whatsapp` signals.
- `uv run friction runs` lists a `dom-audit` run with status `success`.

## Browser missing
After removing Chromium (or on a fresh machine), `uv run friction dom-audit` prints the install
hint and exits 1 without creating a run.

See [contracts/cli.md](contracts/cli.md) and [data-model.md](data-model.md).
