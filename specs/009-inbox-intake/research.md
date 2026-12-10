# Research: Inbox Intake

## R1 — Matching a message to sent outreach

- **Decision**: Store the Message-ID of each sent message in a new nullable column
  `outreach_message.message_id`, filled in `send_outreach` from the message that `build_message`
  returns. `init_db` runs `ALTER TABLE outreach_message ADD COLUMN message_id VARCHAR` when
  `PRAGMA table_info(outreach_message)` does not list the column. Matching order, first hit wins:
  1. Any ID in `In-Reply-To` / `References` (and, for bounces, in the attached original's
     `Message-ID`) equal to a stored `message_id`.
  2. For bounces: a failed recipient equal (case-insensitive) to a past `recipient` with status
     `sent`.
  3. For other messages: the sender address equal to a past `recipient` with status `sent`.
  When several sends match, the most recent `sent_at` wins.
- **Rationale**: Threading is the only way to link a reply from a colleague's address
  (`manager@` replying to a message sent to `info@`). Address matching covers sends made before
  this feature, which have no stored ID.
- **Alternatives**: Matching by address only (misses colleague replies). Rebuilding IDs from the
  stored body (impossible: the ID is random). A side table for IDs (an extra join for one field).

## R2 — Reading the mailbox

- **Decision**: A `Mailbox` protocol with `messages(since: date, limit: int) -> Iterator[bytes]`,
  following the pattern of `Sender` in `outreach/sender.py`. `ImapMailbox` uses `imaplib.IMAP4_SSL`
  (`ssl`) or `IMAP4` plus `starttls` (`starttls`), always with `ssl.create_default_context()` and
  a 30 s timeout. It runs `login`, `select(folder, readonly=True)`, `uid SEARCH SINCE <dd-Mon-yyyy>`,
  keeps the oldest `limit` UIDs, and runs `uid FETCH <uid> (BODY.PEEK[])` for each, then `logout`.
  Settings: `IMAP_HOST`, `IMAP_PORT` (default 993), `IMAP_SECURITY` (`ssl` default, or `starttls`),
  `IMAP_USER`, `IMAP_PASSWORD` (SecretStr), `IMAP_FOLDER` (default `INBOX`). `imap_problems()`
  returns the names of missing settings (`IMAP_HOST`, `IMAP_USER`, `IMAP_PASSWORD`) and never their
  values. `scrub_imap()` replaces the password with `***` and cuts the text to 500 characters.
- **Rationale**: Read-only select plus `PEEK` leaves `\Seen` and every other flag untouched
  (FR-014). The standard library is enough, so there is no new dependency.
- **Alternatives**: POP3 (would delete or mark mail and has no folders). A third-party IMAP
  library (unneeded). Allowing `none` security (would send the password in clear).

## R3 — Bounces

- **Decision**: Parse with `email.message_from_bytes(raw, policy=email.policy.default)`.
  - A `multipart/report; report-type=delivery-status` message: for each per-recipient block of the
    `message/delivery-status` part, read `Final-Recipient` (or `Original-Recipient`), `Action` and
    `Status`. `Status` `5.x.x` or `Action: failed` → `bounce`; `4.x.x` or `Action: delayed` →
    `soft_bounce`. Each recipient is handled; the message kind is `bounce` if any recipient
    bounced hard, otherwise `soft_bounce`.
  - Without a report part: when the sender's local part is `mailer-daemon` or `postmaster`, or
    the subject starts with "Undeliverable", "Delivery Status Notification" or "Mail delivery
    failed", the body is searched for permanent-failure phrases ("user unknown", "does not exist",
    "no such user", "address rejected", "recipient address rejected", "mailbox unavailable") and
    for addresses. A phrase plus an address we sent to → `bounce`. Otherwise the message is
    counted as unmatched.
  - The attached original (`message/rfc822` or `text/rfc822-headers`) gives our `Message-ID` for
    R1 step 1.
- **Rationale**: Standard DSNs (RFC 3464) are what major providers send. The text fallback covers
  old servers without risking soft failures being treated as hard ones.
- **Alternatives**: Treating any mailer-daemon message as a bounce (would suppress on "delayed"
  notices).

## R4 — Auto-replies

- **Decision**: `auto_reply` when `Auto-Submitted` is present and not `no`, or `X-Autoreply` /
  `X-Autorespond` is present, or `Precedence` is `auto_reply`, or the subject starts (case-
  insensitive) with "Out of Office", "Automatic reply", "Auto:" or "Autoreply". Checked before
  opt-out detection, so an auto-reply never suppresses.
- **Rationale**: RFC 3834 headers are what most servers set; the subject rule catches the rest.

## R5 — The reply's own text and opt-out phrases

- **Decision**: Own text = the first `text/plain` part (or the first `text/html` part with tags
  removed by `html.parser`), with line endings normalised, cut at the first line that:
  - starts with `>`
  - matches `^On .+ wrote:$` (also over two joined lines)
  - is `-----Original Message-----`
  - starts a `From:` header block followed by `Sent:` or `Date:`
  - is the signature separator `-- `
  Opt-out when the own text, case-insensitive with whole-word boundaries, contains one of: "no
  thanks", "no thank you", "unsubscribe", "remove me", "not interested", "do not contact",
  "don't contact". "stop" counts only when it is the whole first non-empty line, ignoring
  punctuation ("STOP", "Stop.").
  Excerpt = the own text with whitespace collapsed, cut to 500 characters.
- **Rationale**: Every sent message ends with our line 'reply "no thanks"', and most replies quote
  it. Only the reply's own words may count (spec US2 scenario 2). A bare "stop" anywhere would
  match "stop by our office", so it is only accepted on its own.
- **Spec change**: FR-006 is updated to list these phrases and the "stop" rule.

## R6 — Handling each message once

- **Decision**: `inbox_message.key` is unique: the `Message-ID` header (angle brackets kept,
  stripped of whitespace), or, when it is missing, `sha256:` + the hex sha256 of
  `From\0Date\0Subject`. Before parsing, the service checks the key; a known key is counted as
  `already_processed`. Each message is stored and committed on its own, together with its
  suppressions, so a failure later in the run keeps earlier work. An `IntegrityError` on insert
  (another run got there first) is rolled back and counted as already processed. Unmatched
  messages are stored too, with only the key, `examined_at` and `run_id`.
- **Rationale**: FR-009 and SC-003. The fingerprint keeps messages without an ID idempotent.

## R7 — The run and its summary

- **Decision**: `check_inbox(engine, mailbox, settings, since=None, limit=500) -> InboxSummary`.
  - It refuses with `InboxError` (no run) when `imap_problems` is non-empty.
  - `since` defaults to the date of the earliest `OutreachMessage.sent_at`. With no outreach at
    all it returns an empty summary with `nothing_sent=True`, and no run is recorded.
  - Otherwise it records `Run(stage="inbox")`: `found` = messages read, `new` = matched, `skipped`
    = already processed, `updated` = suppressions newly added. Status is `success`, or `failed`
    with the scrubbed error when the mailbox raised (`imaplib.IMAP4.error`, `OSError`,
    `ssl.SSLError`).
  - `InboxSummary` has: run_id, read, already_processed, bounce, soft_bounce, opt_out,
    auto_reply, reply, unmatched, suppressed (new entries), already_suppressed, error.
  - Two checks at once inside one process are serialised with a module lock; across processes
    the unique key is enough.
- **Rationale**: Matches the existing `Run` usage (Principle III) and gives the CLI and the
  dashboard one summary to show.

## R8 — Suppressing

- **Decision**: Reuse `add_suppression(session, raw, reason, note, company_id)`.
  - Bounce: each hard-failed recipient that matched a send → reason `bounce`, note
    `"bounce <status>, inbox message <YYYY-MM-DD>"`.
  - Opt-out: the sender address and, when different, the recipient of the matched send → reason
    `opt_out`, note `"opt-out reply, inbox message <YYYY-MM-DD>"`.
  - A `(entry, False)` result counts as already suppressed and the entry is left unchanged. The
    values created are stored in `inbox_message.suppressed`.
  - Addresses only, never domains.
- **Rationale**: One code path for all suppressions; the 008 rules (normalising, uniqueness)
  apply unchanged.

## R9 — Dashboard and CLI wiring

- **Decision**: `create_app(engine, settings=None, sender=None, mailbox=None)`. When `mailbox` is
  None the app builds an `ImapMailbox(settings)` lazily, per check. The CLI uses
  `_make_mailbox(settings)` beside `_make_sender`, so tests can monkeypatch it. The lead route
  adds `inbox_items=lead_inbox(db, id)` and `reply_received=reply_received(db, id)`. The latter is
  true when the lead's status is `contacted` and a `reply` row was received after the lead's last
  sent message.
- **Rationale**: Same injection pattern as the sender, so tests stay offline.
