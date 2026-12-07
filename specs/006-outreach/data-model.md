# Data Model: Manual Outreach Sending

## New table `outreach_message` (`OutreachMessage`)

| Field | Type | Rules |
|---|---|---|
| `id` | int PK | |
| `company_id` | int FK → `company.id` | indexed |
| `run_id` | int FK → `run.id` | nullable |
| `recipient` | str | one validated address (research R6) |
| `subject` | str | 1–200 characters, no line breaks |
| `body` | str | the exact text sent, including the signature and opt-out |
| `sent_at` | datetime UTC | `utcnow`, indexed (the daily cap query) |
| `status` | str | `sent` \| `failed` |
| `error` | str | nullable, scrubbed of the password, ≤ 500 characters |

- One row per confirmed attempt that reached the mail server. Refusals are not stored.
- Rows are never updated or deleted by any stage. Rescoring does not read or write them (FR-015).
- "Already sent" for a lead means that a row with `status="sent"` exists for its `company_id`.
- "Sent today" means the rows with `status="sent"` and `sent_at >= today 00:00 UTC`.
- "Last recipient" is the `recipient` of the newest row for the lead.

## Changed: `LeadReview.status`

- The allowed values become `new | to_contact | contacted | replied | rejected` (`STATUSES`).
  No schema change: the column is a string.
- Transitions added by this feature:
  - `to_contact` → `contacted` after a successful send (automatic).
  - `contacted` → `replied` with "Mark replied".
  - Any status → any status from the review form, as before.

## Changed: `Run`

- New stage `send`: one run per confirmed attempt. `query="company:<id>"`. On success `found=1`
  and `new=1`, otherwise `found=1` and `status="failed"`, and `error` is set.

## Settings (environment / `.env`, never stored)

| Variable | Default | Notes |
|---|---|---|
| `SMTP_HOST` | — | required |
| `SMTP_PORT` | 587 | |
| `SMTP_SECURITY` | `starttls` | `starttls` \| `ssl` \| `none` |
| `SMTP_USER` | — | optional; requires `SMTP_PASSWORD` and not `none` |
| `SMTP_PASSWORD` | — | `SecretStr`, never logged or shown |
| `SMTP_FROM` | — | required, the sender address |
| `SMTP_FROM_NAME` | — | required, the sender name |
| `SMTP_POSTAL_ADDRESS` | — | optional, appended to the signature |
| `FRICTION_SEND_DAILY_CAP` | 20 | ≥ 0; 0 = no cap |

`smtp_problems(settings) -> list[str]` returns the names of missing or conflicting settings. An
empty list means sending is configured.

## CSV export

The columns are unchanged. `status` can now be `replied`. Rejected leads are still excluded.
