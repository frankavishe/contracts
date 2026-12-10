# Data Model: Follow-up

## `outreach_message` (changed)

| column | type | notes |
|---|---|---|
| `kind` | VARCHAR NOT NULL DEFAULT 'initial' | `initial` (phase 6 sends) or `follow_up` |
| `parent_id` | INTEGER NULL → `outreach_message.id` | the sent message this follow-up answers; NULL for `initial` |

Both are added to existing databases by `init_db` (`_LATE_COLUMNS`). Rows are still never
updated or deleted.

## `lead_review` (changed)

| column | type | notes |
|---|---|---|
| `follow_up_draft` | VARCHAR NULL | the user's edited follow-up text; NULL = use the generated one; ≤ 10 000 characters |

## `run` (unchanged schema)

New stage value `follow_up`: one run per confirmed follow-up attempt. `query` =
`company:<id>`; `found` = 1; `new` = 1 on success; `status` / `error` as for `send`.

## Derived: follow-up state (not stored)

For one lead, computed by `follow_up_state()`:

- `anchor`: the newest sent `initial` message
- `chain`: the anchor plus sent follow-ups after it, oldest first
- `parent`: the newest message of the chain (the one being followed up)
- `follow_ups_sent`: the number of sent follow-ups in the chain
- `due_at`: `parent.sent_at + FRICTION_FOLLOW_UP_DAYS`
- `days_waiting`: whole days since `parent.sent_at`
- `due`: true when every FR-001 condition holds. Otherwise `reason` names the first one that
  fails, in this order: follow-ups off, closed, status, nothing sent, blocking inbox message,
  limit reached, recipient suppressed, too soon.

## Settings

| env | default | rule |
|---|---|---|
| `FRICTION_FOLLOW_UP_DAYS` | 5 | ≥ 1 |
| `FRICTION_MAX_FOLLOW_UPS` | 1 | ≥ 0; 0 = off |
