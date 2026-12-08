# Data Model: Suppression List

## Suppression (new table `suppression`)

| Field | Type | Notes |
|---|---|---|
| id | int PK | |
| value | str, unique, indexed | Normalised address or bare domain, lowercase (research R2) |
| kind | str | `address` or `domain` |
| reason | str | `opt_out`, `bounce` or `manual` |
| note | str \| None | ≤500 characters, trimmed; empty → None |
| company_id | int \| None, FK → company.id | The lead it was recorded from, if any |
| added_at | datetime | UTC |

- Created by the user (dashboard or CLI) and deleted by the user. Never updated: adding an existing
  value leaves the row as it is.
- Removing a row deletes it; no removal history is kept (spec Assumptions).
- Not read by scoring, signals, audits or export.

## Unchanged

- **ContactEmail** (Phase 7): no change. Suppressed rows are flagged when shown, never removed.
- **OutreachMessage** (Phase 6): no change. A refused send stores no message and no run.
- **LeadReview**: no change. "rejected" does not create an entry, and an entry does not change any
  status.

## Derived values

- **Suppressed address**: an entry whose value equals the address, its domain, or a parent domain
  of it (label-wise, research R3).
- **Best sendable email**: the lowest-rank `ContactEmail` for a company that is not suppressed.
- **Recipient prefill**: last `OutreachMessage.recipient` if not suppressed, else the best sendable
  email, else empty.
