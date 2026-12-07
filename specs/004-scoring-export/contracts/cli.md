# CLI Contract: `friction` (Phase 4 additions)

## `friction score [--company ID]`
- Scores every company that is not permanently closed, or only `--company ID`, from its current
  signals (research R1). It upserts `lead_score` and records a `run` with stage `score`.
- Exit 0 prints `Run #<id>: scored=<n> leads=<n> changed=<n>`, where leads = score > 0 and
  changed = `run.updated`.
- Exit 1 on an unexpected error. The run is stored as `failed`.

## `friction scores [--limit N] [--min-score S]`
- Shows the ranking from stored scores without re-scoring. Columns: rank, company id, name, score,
  codes (comma-joined), phone or `—`, website or `—`. Highest score first (research R7).
- `--limit/-n` defaults to 20. `--min-score` defaults to 1.
- With no scored leads it prints `No scored leads. Run the audits, then 'friction score'.`.

## `friction export [--output PATH] [--limit N] [--min-score S]`
- Re-scores first (a `score` run), then writes the CSV (columns in data-model.md) and records a
  `run` with stage `export`.
- `--output/-o` defaults to `<FRICTION_EXPORT_DIR>/leads-<UTC %Y%m%d>.csv`. The folder is
  created, and an existing file is overwritten.
- `--limit/-n` defaults to 50 (min 1). `--min-score` defaults to 1 (min 1).
- Exit 0 prints `Exported <n> lead(s) to <path>`. With 0 rows it writes the header only and also
  prints `No leads to export. Run the audits first, or lower --min-score.`.
- Exit 1 if the file cannot be written (for example, it is open in Excel). The error goes to
  stderr.
- It never sends anything and makes no network calls.

## `friction runs` (unchanged)
- Shows the `score` and `export` stages like the others.

## Configuration (new)
- `FRICTION_EXPORT_DIR` (default `exports`, gitignored)
