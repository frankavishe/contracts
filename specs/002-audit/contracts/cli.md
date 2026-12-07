# CLI Contract: `friction` (Phase 2 additions)

## `friction audit [--limit N] [--company ID] [--force] [--no-pagespeed]`
- `--limit/-n` (default 20, min 1): the maximum number of companies to audit.
- `--company`: audit only this company ID.
- `--force`: ignore the staleness window (`FRICTION_AUDIT_STALE_DAYS`, default 7).
- `--no-pagespeed`: skip the `slow_mobile` check without a warning.
- When `PAGESPEED_API_KEY` is missing (and `--no-pagespeed` is not given), a warning goes to stderr
  and `slow_mobile` is skipped.
- Exit 0 prints `Run #<id>: audited=<n> signals=<n> new=<n> skipped=<n>`, plus
  `Nothing to audit.` when no company is due. Per-company notes (PSI errors, skipped companies)
  go to stderr.
- Exit 1 on an unexpected crash. The run is stored as `failed` and the error goes to stderr.

## `friction signals [--company ID] [--code CODE] [--limit N]`
- Table: company id, company name, code, severity, evidence summary. Sorted by severity
  (descending), then company.
- `--limit/-n` defaults to 50.

## `friction leads` (changed)
- Adds a `signals` column with the number of stored signals per company.

## Configuration (new)
- `PAGESPEED_API_KEY` (optional; without it the `slow_mobile` check is skipped)
- `FRICTION_AUDIT_STALE_DAYS` (default 7)
