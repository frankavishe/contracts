# Quickstart: Lead Scoring and Export

## Prerequisites
- Phases 1–3 set up (`uv sync`). The database holds discovered companies, and at least `friction
  audit` has run so that some signals exist (`uv run friction signals`).

## Tests (offline)
```powershell
uv run pytest
```
Expected: all green. No network is used.

## Smoke run on the local database
```powershell
uv run friction score              # Run #<id>: scored=<n> leads=<n> changed=<n>
uv run friction scores -n 10       # ranking, highest score first
uv run friction export -n 20       # Exported <n> lead(s) to exports\leads-<date>.csv
uv run friction runs -n 3          # shows the score and export runs
```

## Check the output
1. Open `exports\leads-<date>.csv` in a spreadsheet program. Each business is one row, and names
   with accents, commas and line breaks in drafts stay in their cells.
2. Rows are ordered by score. Ties are ordered by review count.
3. For two rows, compare the `codes` column with `uv run friction signals --company <id>`. Every
   problem in the draft matches a listed signal, and the draft quotes its evidence (address,
   load time or status).
4. A company with both `no_contact_or_booking` and `no_online_booking` is counted once for booking
   (its score = the sum of the other severities + 6).
5. Run `uv run friction score` again. `uv run friction scores` shows the same scores, with no
   duplicates.

See [contracts/cli.md](./contracts/cli.md) for the exact options and messages, and
[data-model.md](./data-model.md) for the CSV columns.
