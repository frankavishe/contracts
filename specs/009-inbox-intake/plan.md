# Implementation Plan: Inbox Intake (Bounces and Replies)

**Branch**: `009-inbox-intake` | **Date**: 2026-12-08 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/009-inbox-intake/spec.md`

## Summary

The user starts a read-only check of the outreach mailbox, and the tool handles each new message
once.

- A new package `inbox/` reads the mailbox through a small `Mailbox` protocol. `ImapMailbox` is
  read-only: it selects the folder read-only and fetches with `BODY.PEEK[]` (R2). Tests use a fake
  instead.
- `inbox/classify.py` parses the raw bytes with the standard library. The result is a bounce or soft
  bounce (from delivery-status reports or text rules, R3), an auto-reply (R4), an opt-out (only the
  reply's own text counts, R5) or a reply.
- `inbox/service.py` matches each message to a sent outreach message: threading first, then
  addresses (R1). It stores one `inbox_message` row per message key (R6), adds `bounce` / `opt_out`
  suppressions through the existing `add_suppression` (R8), and records an `inbox` run (R7).
- `OutreachMessage` gains `message_id` so that replies can be matched by threading. `init_db` adds
  the column to existing databases (R1).
- The CLI gains `friction inbox check|list`. The dashboard gains `/inbox`, a "Check inbox" button,
  an "Inbox" section on the lead page and a "Reply received" notice. Lead status never changes on
  its own.

## Technical Context

**Language/Version**: Python ≥3.12, uv

**Primary Dependencies**: Existing ones only (SQLModel, Typer, FastAPI + Jinja). Standard library
`imaplib`, `ssl`, `email` (`policy.default`), `html.parser`, `hashlib`.

**Storage**: The same SQLite file. One new table, `inbox_message`, and one new nullable column,
`outreach_message.message_id`, which `init_db` adds when it is missing.

**Testing**: pytest. Classification over `.eml` fixtures in `tests/fixtures/inbox/`. The service
runs against a seeded DB with a `FakeMailbox`, the dashboard via `TestClient` and the CLI via
`CliRunner`. No network.

**Target Platform**: Local CLI + browser (Windows/macOS/Linux)

**Project Type**: Single project (`src/` layout).

**Performance Goals**: 500 messages in under 2 minutes (SC-004). Parsing is local, and the mailbox
is read in a single session, one fetch per message.

**Constraints**: Reads only. Never sends, deletes, moves or flags mail, and never changes lead
status. The IMAP password never appears in output, errors or stored rows.

**Scale/Scope**: One user, one mailbox folder, hundreds of messages per check.

## Constitution Check (v1.1.1 after the PATCH amendment below)

| Principle | Status | How |
|---|---|---|
| I. Official sources & polite access | PASS | Lead data sources are unchanged. The only new connection is to the user's own mailbox, with their credentials, started by them. |
| II. Detector-per-signal with evidence | PASS | Not a signal. Each suppression it adds names its evidence in the note (DSN status or "opt-out reply", date). The `inbox_message` row keeps the sender, subject and excerpt. |
| III. Idempotent pipeline, SQLite | PASS | Unique message key; a re-run stores nothing new (SC-003). Each check is recorded as an `inbox` run with counts and error. |
| IV. Human in the loop | PASS | Sends nothing and runs only when the user starts it (CLI or button), never on a schedule. Lead status is unchanged (FR-016). Stored personal data is limited to the sender address, subject and a ≤500-character excerpt. |
| V. Offline fixture tests | PASS | `.eml` fixtures and `FakeMailbox`. `ImapMailbox` is tested with a fake `imaplib` object, so no socket is opened. |
| VI. Simplicity | PASS | One package, one table, one column, no new dependency. |
| Security constraints | AMEND (PATCH) | New secrets `IMAP_*`. The constitution's secrets list names only `GOOGLE_*`, `PAGESPEED_*` and `SMTP_*`. Amendment 1.1.0 → 1.1.1 adds `IMAP_*` (wording only, same rule). TLS is required (`IMAP_SECURITY` is `ssl` or `starttls`; there is no `none`). The new POST is behind `same_origin`. |

Post-design re-check: PASS once the amendment is made.

## Project Structure

### Documentation (this feature)

```text
specs/009-inbox-intake/
├── plan.md  research.md  data-model.md  quickstart.md  tasks.md (next step)
├── contracts/cli.md  contracts/http.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/friction/
├── config.py                    # + IMAP_HOST/PORT/SECURITY/USER/PASSWORD/FOLDER
├── db.py                        # init_db: add outreach_message.message_id when missing
├── models.py                    # + InboxMessage; OutreachMessage.message_id
├── outreach/service.py          # send_outreach stores the sent Message-ID
├── inbox/                       # NEW
│   ├── __init__.py
│   ├── mailbox.py               # Mailbox protocol, ImapMailbox, imap_problems, scrub_imap
│   ├── classify.py              # parse(raw) -> Parsed (pure; no DB)
│   └── service.py               # check_inbox, InboxSummary, lead_inbox, reply_received,
│                                #   recent_inbox
├── web/app.py                   # mailbox injection; GET /inbox, POST /inbox/check; lead context
├── web/templates/inbox.html     # NEW
├── web/templates/lead.html      # "Inbox" section, "Reply received" notice
├── web/templates/base.html      # nav link
└── cli.py                       # + `inbox` group (check, list); _make_mailbox
tests/
├── fakes.py                     # + FakeMailbox, imap_settings
├── fixtures/inbox/*.eml         # NEW: see quickstart / research for the list
├── test_inbox_classify.py       # classification and own-text extraction
├── test_inbox.py                # matching, suppression, idempotency, failures, run record
├── test_web_inbox.py            # routes, lead section, notice, cross-origin
├── test_db.py                   # message_id column migration (new or extended)
└── test_cli.py                  # inbox check / list
README.md                        # Phase 9 section
.specify/memory/constitution.md  # PATCH 1.1.1: IMAP_* secrets
```

**Structure Decision**: `inbox/` is its own package because it reads mail rather than sending it.
It imports `outreach/suppression.py` (for `add_suppression`) and `models`.
`outreach/service.py` does not import `inbox`, so there is no cycle. `classify.py` is pure, so
almost all edge cases are tested without a DB.

## Complexity Tracking

| Item | Why needed | Simpler alternative rejected because |
|---|---|---|
| `init_db` runs one `ALTER TABLE outreach_message ADD COLUMN message_id` when the column is missing | `create_all` never alters existing tables, and existing databases need the column to match replies by threading (US2 scenario 3) | A separate table holding only the Message-ID adds a join for a single field. Matching by address alone cannot link a colleague's reply to the lead. |
