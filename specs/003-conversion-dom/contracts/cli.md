# CLI Contract: `friction` (Phase 3 additions)

## `friction dom-audit [--limit N] [--company ID] [--force] [--timeout SECONDS]`
- `--limit/-n` (default 10, min 1): the maximum number of companies to check.
- `--company`: check only this company ID (it must still be eligible, see data-model).
- `--force`: ignore the staleness window (`FRICTION_DOM_STALE_DAYS`, default 7).
- `--timeout` (default `FRICTION_DOM_TIMEOUT`, 20): the page load timeout in seconds.
- Before any Run is created: if the Chromium browser is not installed, prints
  `Chromium is not installed. Run: uv run playwright install chromium` to stderr and exits 1.
- Exit 0 prints `Run #<id>: checked=<n> signals=<n> new=<n> skipped=<n>`, plus
  `Nothing to check. Run 'friction audit' first, or use --force.` when no company is eligible.
  Per-company notes go to stderr.
- Exit 1 on an unexpected crash. The run is stored as `failed`.

## `friction dom-audits [--company ID] [--limit N]`
- Table, newest first: dom audit id, company id, name, time, final URL, stack (comma-joined or
  `-`), booking (provider, `generic` or `-`), WhatsApp (`yes`, `no` or `?`), error.
- `--limit/-n` defaults to 20.

## `friction signals` (unchanged)
- Shows `no_online_booking` and `no_whatsapp` like the other codes. The evidence summary hides
  `checked`.

## `friction audit` (behaviour change)
- It no longer deletes `no_online_booking` or `no_whatsapp` signals (it only prunes its own codes).

## Configuration (new)
- `FRICTION_DOM_TIMEOUT` (seconds, default 20)
- `FRICTION_DOM_STALE_DAYS` (default 7)
- `FRICTION_SCREENSHOT_DIR` (default `screenshots`, gitignored)
