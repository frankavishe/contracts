# Data Model: Lead Review Dashboard

## New table: `LeadReview` (`lead_review`)

| Field | Type | Notes |
|---|---|---|
| `id` | int PK | |
| `company_id` | int FK → `company.id` | unique and indexed: one review per company |
| `status` | str, not null, default `new` | one of `new`, `to_contact`, `contacted`, `rejected` |
| `note` | str, nullable | ≤ 10,000 chars |
| `draft` | str, nullable | the user-edited draft, ≤ 10,000 chars; `None` = use the generated draft |
| `updated_at` | datetime UTC | set on every save |

**Rules**
- Created on the first save (`set_review` or `save_draft`) and updated in place afterwards.
- A company without a row behaves as `status="new", note=None, draft=None`.
- `save_draft(text)`: the text with whitespace stripped empty → `draft = None` (reset).
- `run_scoring` and the audits never read or write this table (FR-006).
- An invalid status raises `ValueError`; the route maps it to 400 and stores nothing.

## Existing tables (read only here)
- **Company**, **Signal**, **LeadScore**: shown in the list and on the lead page.
- **DomAudit**: the latest row per company gives `stack`, `booking_provider`, `has_whatsapp`,
  `screenshot_path`.
- **Run**: no new stages. A dashboard re-score records a `score` run. A download records an
  `export` run with `query="download"`.

## Derived: export row (CSV)

The columns, in order (phase 4 + 2):

`rank, company_id, name, category, address, phone, website, maps_url, rating, review_count, score,
codes, problems, draft, status, note`

- `draft`: the edited draft when set, otherwise the generated one.
- `status`: `new` when the company has no review row.
- Leads with status `rejected` are not exported and do not count as `skipped`.
