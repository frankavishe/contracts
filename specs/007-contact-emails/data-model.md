# Data Model: Contact Email Extraction

## ContactEmail (new table `contact_email`)

| Field | Type | Notes |
|---|---|---|
| id | int PK | |
| company_id | int FK → company.id, indexed | |
| audit_id | int FK → audit.id | The audit that found it |
| address | str | Normalised: lowercase, no mailto query, ≤254 chars |
| method | str | `mailto` or `text` |
| source_url | str | The page it was found on (home page or contact page) |
| rank | int | 0 = best for this lead (research R4) |
| found_at | datetime | UTC |

- Unique (company_id, address).
- At most 20 rows per company.
- Replaced as a whole on each audit of the company (delete, then insert). Never edited otherwise.
- Not read by scoring, signals or export.

## Unchanged

- **Audit**, **Signal**, **LeadScore**: no change. `AUDIT_CODES` stays the same.
- **Run**: no new columns. Contact-page failures go into the existing `error` notes.
- **OutreachMessage**: no change. The recipient the user confirms is what is recorded.

## Derived values

- **Best found email**: the row with the lowest `rank` for a company, or none.
- **Recipient prefill**: last `OutreachMessage.recipient` for the company, else the best found
  email, else empty.
