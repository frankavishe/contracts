# Data Model: Lead Scoring and Export

## New table: `LeadScore` (`lead_score`)

| Field | Type | Notes |
|---|---|---|
| `id` | int PK | |
| `company_id` | int FK → `company.id` | unique and indexed: one score per company |
| `run_id` | int FK → `run.id`, nullable | the `score` run that last wrote it |
| `score` | int, ≥ 0 | sum of severities after the overlap rule (research R1) |
| `codes` | JSON `list[str]`, not null, default `[]` | contributing codes in draft order (severity desc, code) |
| `scored_at` | datetime UTC, indexed | the time of the last computation |

**Rules**
- Upserted by `run_scoring`: an existing row is updated in place, never duplicated (SC-003).
- A company with no signals gets `score = 0, codes = []`. It is stored but never exported
  (`min_score` ≥ 1).
- A company with `business_status == "CLOSED_PERMANENTLY"` gets no row. An existing row is deleted.
- With `--company ID`, only that company's row is touched.

## Existing tables

- **Signal** (read only): `code`, `severity` and `evidence` feed `score_signals` and the drafts.
- **Company** (read only): `name`, `category`, `address`, `phone`, `website`, `maps_url`, `rating`,
  `review_count`, `business_status`.
- **Run**: new `stage` values.
  - `score`: `query` = `"all"` or `"company #<id>"`. `found` = companies scored, `new` = companies
    with a score > 0, `updated` = companies whose score value changed (including newly scored
    ones), `skipped` = permanently closed companies (not scored; any old row is deleted).
  - `export`: `query` = the output path. `found` = rows written, `skipped` = scored leads beyond
    the limit. Status is `failed` with the error if the file cannot be written.

## Derived: export row (CSV)

The columns, in order:

`rank, company_id, name, category, address, phone, website, maps_url, rating, review_count, score,
codes, problems, draft`

- `codes`: the contributing codes joined with `; `.
- `problems`: one short label per contributing code, joined with `; ` (for example
  `slow mobile load (9.4 s)`).
- `draft`: multi-line text (see research R3).
- Empty values are empty cells. Every string cell goes through `safe_cell` (R5).
