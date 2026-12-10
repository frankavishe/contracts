# Data Model: Inbox Intake

## New: `InboxMessage` (`__tablename__ = "inbox_message"`)

One row per examined mailbox message, matched or not. Never updated after insert. The spec's
"Inbox message" and "Lead inbox record" are this one table: unmatched rows leave the lead fields
empty.

| Field | Type | Rules |
|---|---|---|
| `id` | int PK | |
| `key` | str, unique, indexed | `Message-ID` header, or `sha256:<hex>` of From\0Date\0Subject (research R6) |
| `run_id` | int FK `run.id` | the `inbox` run that examined it |
| `examined_at` | datetime UTC | `utcnow` |
| `company_id` | int \| None, FK `company.id`, indexed | the matched lead; None = unmatched |
| `outreach_message_id` | int \| None, FK `outreach_message.id` | the send it answers |
| `kind` | str \| None | `bounce`, `soft_bounce`, `opt_out`, `auto_reply`, `reply`; None when unmatched |
| `sender` | str \| None | lowercase address from `From` |
| `subject` | str \| None | ≤200 characters |
| `received_at` | datetime \| None | from `Date` (UTC); falls back to `examined_at` when missing or invalid |
| `excerpt` | str \| None | own text, whitespace collapsed, ≤500 characters (research R5); for bounces, the failure line |
| `status_code` | str \| None | DSN status such as `5.1.1`, bounces only |
| `suppressed` | JSON list[str] | values this message added to the suppression list; `[]` if none |

Constraints:
- `kind` is set if and only if `company_id` is set.
- Unmatched rows store only `key`, `run_id`, `examined_at` (minimal personal data).

## Changed: `OutreachMessage`

| Field | Type | Rules |
|---|---|---|
| `message_id` | str \| None | The `Message-ID` sent, angle brackets kept. None for failed sends and for sends made before this feature. Added to existing DBs by `init_db` (research R1). |

## Unchanged, reused

- `Suppression` (008): rows with reason `bounce` / `opt_out` and `company_id` set are created
  through `add_suppression`.
- `Run`: `stage="inbox"`. `found` = messages read, `new` = matched, `skipped` = already
  processed, `updated` = suppressions added, `status`, `error` (scrubbed).
- `LeadReview`: never written by this feature (FR-016).

## Derived values

- `lead_inbox(session, company_id)` → the lead's `InboxMessage` rows, `received_at` desc, then `id`
  desc.
- `reply_received(session, company_id)` → True when the lead's status is `contacted` and a
  `reply` row has `received_at` after the lead's latest `sent` `OutreachMessage.sent_at`.
- `recent_inbox(session, limit=100)` → matched rows across leads, newest first, for `/inbox`.
