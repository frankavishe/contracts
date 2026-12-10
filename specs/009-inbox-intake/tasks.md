---
description: "Task list for 009-inbox-intake"
---

# Tasks: Inbox Intake (Bounces and Replies)

**Input**: Design documents from `/specs/009-inbox-intake/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli.md, contracts/http.md

**Tests**: Required by Constitution Principle V and FR-015. They run offline with a seeded SQLite DB
(`engine` fixture in `tests/conftest.py`), `.eml` fixtures, `FakeMailbox` / `imap_settings` from
`tests/fakes.py`, `TestClient` and `CliRunner`. No test opens a socket.

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [X] T001 [P] Create `.eml` fixtures in `tests/fixtures/inbox/`. Our sends use the Message-IDs
  `<sent-1@example.com>` (to `info@clinic.co.tz`), `<sent-2@example.com>` (to `owner@spa.co.tz`)
  and `<sent-3@example.com>` (to `info@spa.co.tz`). Each fixture has its own `Message-ID` unless
  stated:
  - `dsn_hard.eml`: `multipart/report; report-type=delivery-status` from `MAILER-DAEMON@`, with
    `Final-Recipient: rfc822; info@clinic.co.tz`, `Action: failed`, `Status: 5.1.1`, and a
    `text/rfc822-headers` part with `Message-ID: <sent-1@example.com>`
  - `dsn_soft.eml`: the same, with `Action: delayed` and `Status: 4.2.2`
  - `bounce_text.eml`: plain text from `postmaster@`, subject "Undeliverable: …", body naming
    `info@clinic.co.tz` and "User unknown", no report part
  - `dsn_unknown_recipient.eml`: a hard DSN for `nobody@other.co.tz` with no reference to our IDs
  - `optout_reply.eml`: from `owner@spa.co.tz`, `In-Reply-To: <sent-2@example.com>`, own text "No
    thanks, please remove me from your list.", then a quoted original (`> …` lines) including our
    opt-out line
  - `quoted_only_no_thanks.eml`: from `owner@spa.co.tz`, In-Reply-To `<sent-2@…>`, own text "Sounds
    interesting, what would it cost?" with "On … wrote:" and the quoted "reply "no thanks"" line
  - `colleague_optout.eml`: from `manager@spa.co.tz`, `References: <sent-3@example.com>`, own text
    "STOP."
  - `reply_ordinary.eml`: from `owner@spa.co.tz`, In-Reply-To `<sent-2@…>`, "Call me Tuesday." plus
    a `-- ` signature
  - `auto_reply.eml`: from `owner@spa.co.tz`, `Auto-Submitted: auto-replied`, subject "Out of
    Office: …", body "I am away. Please stop by our office next week."
  - `newsletter.eml`: from `news@shop.example`, no references
  - `no_message_id.eml`: an ordinary reply from `owner@spa.co.tz` without a `Message-ID` header
- [X] T002 [P] Add the IMAP settings to `src/friction/config.py` under a `# Phase 9: inbox intake`
  comment:
  - `imap_host: str | None` (`IMAP_HOST`)
  - `imap_port: int = 993`, `ge=1, le=65535` (`IMAP_PORT`)
  - `imap_security: Literal["ssl", "starttls"] = "ssl"` (`IMAP_SECURITY`)
  - `imap_user: str | None` (`IMAP_USER`)
  - `imap_password: SecretStr | None` (`IMAP_PASSWORD`)
  - `imap_folder: str = "INBOX"` (`IMAP_FOLDER`)
  - Add the same keys, with empty values and a comment, to `.env.example`.

**Checkpoint**: settings load; fixtures exist.

## Phase 2: Foundational (blocks every story)

- [X] T003 In `src/friction/models.py`:
  - Add `message_id: str | None = None` to `OutreachMessage`: "The `Message-ID` sent, angle
    brackets kept. None for failed sends and for sends made before this feature."
  - Add `InboxMessage` (`__tablename__ = "inbox_message"`), never updated after insert:
    - `id` int PK
    - `key` str, `unique=True`, `index=True`: "`Message-ID` header, or `sha256:<hex>` of
      From\0Date\0Subject"
    - `run_id` int FK `run.id`
    - `examined_at` UTC `utcnow`
    - `company_id` `int | None` FK `company.id`, `index=True`: "the matched lead; None = unmatched"
    - `outreach_message_id` `int | None` FK `outreach_message.id`
    - `kind` `str | None`: "`bounce`, `soft_bounce`, `opt_out`, `auto_reply`, `reply`; None when
      unmatched"
    - `sender` `str | None`: "lowercase address from `From`"
    - `subject` `str | None`: "≤200 characters"
    - `received_at` `datetime | None`: "from `Date` (UTC); falls back to `examined_at` when
      missing or invalid"
    - `excerpt` `str | None`: "own text, whitespace collapsed, ≤500 characters"
    - `status_code` `str | None`: "DSN status such as `5.1.1`, bounces only"
    - `suppressed` JSON list (`sa_column=Column(JSON, nullable=False)`, default `[]`)
- [X] T004 In `src/friction/db.py` `init_db`: after `create_all`, run `PRAGMA
  table_info(outreach_message)`. When `message_id` is not listed, run `ALTER TABLE
  outreach_message ADD COLUMN message_id VARCHAR` (research R1). It must be safe to call twice.
- [X] T005 In `src/friction/outreach/service.py` `send_outreach`: build the `EmailMessage` once
  with `build_message`, send it, and on success set `message.message_id = msg["Message-ID"]`. A
  failed send keeps `None`. Nothing else changes order.
- [X] T006 Create `src/friction/inbox/__init__.py` (empty) and `src/friction/inbox/mailbox.py`
  (research R2):
  - `TIMEOUT = 30.0`
  - `class Mailbox(Protocol)` with `messages(self, since: date, limit: int) -> Iterator[bytes]`
  - `class MailboxError(Exception)`
  - `imap_problems(settings) -> list[str]`: the names of missing settings among `IMAP_HOST`,
    `IMAP_USER` and `IMAP_PASSWORD`, never their values
  - `scrub_imap(text, settings) -> str`: the password replaced by `***`, cut to 500 characters
  - `ImapMailbox(settings, imap_factory=None)`:
    - Connects with `IMAP4_SSL(host, port, ssl_context=ssl.create_default_context(),
      timeout=TIMEOUT)`, or with `IMAP4(...)` then `starttls(ssl_context=…)`.
    - Runs `login`, `select(folder, readonly=True)`, `uid("SEARCH", None, "SINCE",
      since.strftime("%d-%b-%Y"))`, keeps the first `limit` UIDs in ascending order, and runs
      `uid("FETCH", uid, "(BODY.PEEK[])")` for each.
    - Yields the raw bytes and calls `logout()` in `finally`.
    - Wraps `imaplib.IMAP4.error`, `OSError` and `ssl.SSLError` in `MailboxError` with the scrubbed
      text.
    - `imap_factory` lets tests inject a fake imaplib object.
- [X] T007 Create `src/friction/inbox/classify.py` (pure, no DB):
  - `@dataclass(frozen=True) class Parsed` with these fields: `key`, `sender`, `subject`,
    `received_at`, `references` (tuple of IDs from `In-Reply-To` and `References`), `own_text`,
    `excerpt`, `kind` (default `"reply"`), `failed` (tuple of `(address, status)`, default empty)
  - `message_key(msg) -> str` (research R6)
  - `own_text(msg) -> str`: the first `text/plain` part, or `text/html` stripped of tags with
    `html.parser`. It is cut at the R5 markers: a `>` line, `On … wrote:` (also across two joined
    lines), `-----Original Message-----`, a `From:` header block followed by `Sent:` or `Date:`,
    and the `-- ` line.
  - `parse(raw: bytes) -> Parsed` using `email.message_from_bytes(raw, policy=policy.default)`.
    - The sender is lowercased.
    - The subject is cut to 200 characters.
    - `received_at` comes from `parsedate_to_datetime`, converted to naive UTC; it is `None` when
      invalid.
    - The excerpt is the own text with whitespace collapsed, cut to 500 characters.
- [X] T008 Create `src/friction/inbox/service.py` (research R6, R7, R1):
  - `class InboxError(Exception)` (settings missing; message `Inbox not configured: missing A, B.`)
  - `@dataclass InboxSummary` with: `run_id`, `read`, `already_processed`, `bounce`,
    `soft_bounce`, `opt_out`, `auto_reply`, `reply`, `unmatched`, `suppressed: list[tuple[str,
    str, int]]` (value, reason, company_id), `already_suppressed`, `error`, `nothing_sent`
  - `_LOCK = threading.Lock()`
  - `check_inbox(engine, mailbox, settings, since=None, limit=500) -> InboxSummary`:
    - When `imap_problems` is non-empty → `InboxError`, with no run.
    - When `since` is None, it becomes the date of the earliest `OutreachMessage.sent_at`. With
      none → `InboxSummary(nothing_sent=True)` and no run.
    - Otherwise, create `Run(stage="inbox", query=f"since:{since}")` and, for each raw message:
      - Parse it.
      - A key already in `inbox_message` counts as `already_processed`.
      - Match it with `_match(session, parsed)` (R1: references → `OutreachMessage.message_id`,
        then the failed recipients for bounces, then the sender equal to a past `sent` recipient;
        the most recent `sent_at` wins).
      - Insert the row. When unmatched, set only `key`, `run_id` and `examined_at`. Commit per
        message. An `IntegrityError` → rollback, counted as already processed.
    - `MailboxError` → the run's `status="failed"` and `error`, and `summary.error`. Rows already
      committed stay.
    - Run counts: `found=read`, `new=matched`, `skipped=already_processed`, `updated=len(suppressed)`.
  - A matched message whose kind is not handled yet is stored with its kind (`reply` by default)
    and suppresses nothing.
- [X] T009 [P] In `tests/fakes.py`, add:
  - `FakeMailbox(messages: list[bytes], fail: Exception | None = None, fail_after: int | None =
    None)`. Its `messages(since, limit)` records `self.calls.append((since, limit))`, yields up to
    `limit` items, and raises `fail` after `fail_after` items (or at once when `fail_after` is
    None and `fail` is set).
  - `imap_settings(**overrides)`: `smtp_settings` plus `IMAP_HOST=localhost`,
    `IMAP_USER=me@example.com` and `IMAP_PASSWORD=s3cret-imap`.
  - `load_eml(name) -> bytes` reading `tests/fixtures/inbox/<name>`.
- [X] T010 [P] Foundational tests:
  - New `tests/test_db.py`:
    - Create an `outreach_message` table without `message_id` using raw SQL, then `init_db` adds
      the column.
    - A second `init_db` is harmless.
    - Existing rows keep their data.
  - `tests/test_outreach.py`: a successful send stores the `Message-ID` that `FakeSender` received.
    A failed send stores `None`.
  - New `tests/test_inbox_mailbox.py`, with a fake imaplib object that records its calls:
    - `select` is called with `readonly=True`.
    - The FETCH uses `BODY.PEEK[]`.
    - Only the oldest `limit` UIDs are fetched.
    - `logout` is always called.
    - A login error becomes `MailboxError` without `s3cret-imap`.
    - `imap_problems` lists the missing names.
  - New `tests/test_inbox.py` (core):
    - Missing settings → `InboxError`, with no run.
    - No outreach → `nothing_sent`, with no run.
    - `since` defaults to the first send date.
    - An unmatched newsletter is stored with only `key`, `run_id` and `examined_at`.
    - A second run stores nothing (SC-003).
    - `no_message_id.eml` gets a `sha256:` key and is processed once.
    - `fail_after=1` keeps the first row, marks the run failed and scrubs the error.
    - The `Run` counts.

**Checkpoint**: `uv run pytest tests/test_db.py tests/test_inbox_mailbox.py tests/test_inbox.py`
green.

## Phase 3: User Story 1 — Bounces suppress the address (P1) 🎯 MVP

**Goal**: A hard bounce for an address we emailed adds a `bounce` suppression linked to the lead.
Nothing else is suppressed.

**Independent Test**: Seed sends 1–3 with their Message-IDs. Use a `FakeMailbox` holding
`dsn_hard`, `dsn_soft` and `dsn_unknown_recipient`. Only `info@clinic.co.tz` is suppressed, and a
second run changes nothing.

- [X] T011 [US1] In `src/friction/inbox/classify.py`, add bounce detection (research R3):
  - For a `multipart/report` with `report-type=delivery-status`, read every per-recipient block of
    `message/delivery-status` (`Final-Recipient` or `Original-Recipient`, `Action`, `Status`).
    `5.x.x` or `failed` → hard; `4.x.x` or `delayed` → soft. `kind` is `bounce` when any recipient
    failed hard, else `soft_bounce`. `failed` lists `(address, status)`.
  - Otherwise, when the sender's local part is `mailer-daemon` or `postmaster`, or the subject
    starts with "Undeliverable", "Delivery Status Notification" or "Mail delivery failed": a
    permanent-failure phrase ("user unknown", "does not exist", "no such user", "address
    rejected", "recipient address rejected", "mailbox unavailable") plus addresses in the body →
    `bounce` with status `"5.0.0"`.
  - Add the `Message-ID`s of an attached `message/rfc822` or `text/rfc822-headers` part to
    `references`. The excerpt is the failure line.
- [X] T012 [US1] In `src/friction/inbox/service.py`, for a matched `bounce`: for each hard-failed
  address equal to a past `sent` recipient, call `add_suppression(session, address, "bounce",
  note=f"bounce {status}, inbox message {received:%Y-%m-%d}", company_id=lead)`. A new entry is
  added to `summary.suppressed` and to the row's `suppressed` list; `(entry, False)` increments
  `already_suppressed`. The row's `status_code` is the first hard status. `soft_bounce` suppresses
  nothing. A bounce for an address we never emailed is unmatched.
- [X] T013 [P] [US1] Tests in `tests/test_inbox_classify.py`:
  - `dsn_hard` → `bounce` with `("info@clinic.co.tz", "5.1.1")`, and its references include
    `<sent-1@example.com>`.
  - `dsn_soft` → `soft_bounce`.
  - `bounce_text` → `bounce` with status `5.0.0`.
  - `newsletter` → `reply`, with no failures.
- [X] T014 [US1] Tests in `tests/test_inbox.py` for US1 scenarios 1–5:
  - The entry has reason `bounce`, the lead, and a note with `5.1.1` and the date.
  - Soft → recorded as `soft_bounce` with no entry.
  - Unknown recipient → unmatched.
  - Already suppressed → entry unchanged, counted in `already_suppressed`.
  - A re-run → nothing new.
  - `bounce_text` without threading is matched by the failed address.

**Checkpoint**: US1 complete; `uv run pytest` green.

## Phase 4: User Story 2 — Opt-out replies suppress the sender (P1)

**Goal**: An opt-out in the reply's own words suppresses the sender, and also our recipient when
it differs. Our quoted line never triggers it.

**Independent Test**: A `FakeMailbox` holding `optout_reply`, `quoted_only_no_thanks` and
`colleague_optout`.

- [X] T015 [US2] In `src/friction/inbox/classify.py`, add opt-out detection on `own_text` only
  (research R5):
  - Whole-word, case-insensitive phrases: "no thanks", "no thank you", "unsubscribe", "remove
    me", "not interested", "do not contact", "don't contact".
  - "stop" only when the first non-empty line, with punctuation stripped, is exactly `stop`.
  - It runs after the bounce check and sets `kind="opt_out"`.
- [X] T016 [US2] In `src/friction/inbox/service.py`, for a matched `opt_out`, call
  `add_suppression(..., "opt_out", note=f"opt-out reply, inbox message {received:%Y-%m-%d}",
  company_id=lead)`. Do this for the sender, and also for the matched send's `recipient` when it
  differs. Counting is the same as in T012. Addresses only, never domains.
- [X] T017 [P] [US2] Tests in `tests/test_inbox_classify.py`:
  - `optout_reply` → `opt_out`.
  - `quoted_only_no_thanks` → `reply`.
  - `colleague_optout` ("STOP.") → `opt_out`.
  - An inline text "please stop by our office" → `reply`.
  - An HTML-only "Unsubscribe" reply → `opt_out`.
  - "On … wrote:" split over two lines is cut.
- [X] T018 [US2] Tests in `tests/test_inbox.py` for US2 scenarios 1–3:
  - The sender is suppressed with `opt_out` and the lead, and the row kind is `opt_out`.
  - A quote-only reply suppresses nothing.
  - The colleague's reply is matched by `References` to send 3 and suppresses both
    `manager@spa.co.tz` and `info@spa.co.tz`.

**Checkpoint**: US2 complete; `uv run pytest` green.

## Phase 5: User Story 3 — See replies on the lead (P2)

**Goal**: Replies and auto-replies are recorded and shown on the lead, with a "Reply received"
notice. The status never changes on its own (FR-016).

**Independent Test**: Run the intake on `reply_ordinary` and `auto_reply`, then open the lead page.

- [X] T019 [US3] In `src/friction/inbox/classify.py`, add auto-reply detection (research R4):
  - A message is an auto-reply when `Auto-Submitted` is present and not `no`, when
    `X-Autoreply` / `X-Autorespond` is present, when `Precedence: auto_reply`, or when the
    subject starts, case-insensitive, with "Out of Office", "Automatic reply", "Auto:" or
    "Autoreply".
  - This check runs after the bounce check and before the opt-out check, and sets
    `kind="auto_reply"`.
- [X] T020 [US3] In `src/friction/inbox/service.py`, add:
  - `lead_inbox(session, company_id)`: the lead's rows, `received_at` desc then `id` desc.
  - `recent_inbox(session, limit=100)`: matched rows across leads, newest first.
  - `reply_received(session, company_id) -> InboxMessage | None`: the newest `reply` row with
    `received_at` after the lead's latest `sent` `OutreachMessage.sent_at`, but only when the
    lead's status is `contacted` (`status_of(get_review(...))`).
- [X] T021 [US3] In `src/friction/web/app.py`, add `inbox_items=lead_inbox(db, company_id)` and
  `reply_received=reply_received(db, company_id)` to the lead route context.
  In `src/friction/web/templates/lead.html`:
  - Add an "Inbox" section after "Message history" with these columns: received (UTC `%Y-%m-%d
    %H:%M`), kind, from, subject, excerpt, suppressed values. Empty text: `No inbox messages for
    this lead.`
  - Directly above the "Mark replied" form, when `reply_received` is set, show `Reply received
    <date> UTC from <sender>.`
- [X] T022 [P] [US3] Tests:
  - In `tests/test_inbox_classify.py`: `auto_reply` → `auto_reply`, even though its body says
    "stop by".
  - In `tests/test_inbox.py`:
    - An ordinary reply and an auto-reply suppress nothing.
    - `LeadReview.status` is unchanged after a run.
    - `lead_inbox` returns its rows in order.
  - In the new `tests/test_web_inbox.py` (reuse `make_client` from `tests/test_web_send.py`):
    - The lead page shows the Inbox rows and the notice for a `contacted` lead.
    - There is no notice when the lead is `replied`, or when the reply is older than the last
      send.
    - The empty text is shown.

**Checkpoint**: US3 complete; `uv run pytest` green.

## Phase 6: User Story 4 — Run it from the CLI or the dashboard (P2)

**Goal**: `friction inbox check|list` and the `/inbox` page with a guarded "Check inbox" button.

**Independent Test**: Run `CliRunner` and `TestClient` against the same `FakeMailbox`, and check
that both show the same counts.

- [X] T023 [US4] In `src/friction/cli.py`:
  - `_make_mailbox(settings)` returns `ImapMailbox(settings)`, next to `_make_sender`.
  - Add `inbox_app = typer.Typer(help="Read the outreach mailbox for bounces and replies (read-only).",
    no_args_is_help=True)`, registered with `app.add_typer(inbox_app, name="inbox")`.
  - `check [--since YYYY-MM-DD] [--limit 500, min 1]` and `list [--company ID] [--limit/-n 50]`.
  - Output and exit codes are exactly as in contracts/cli.md, printed with `markup=False`.
- [X] T024 [US4] In `src/friction/web/app.py`:
  - `create_app(engine, settings=None, sender=None, mailbox=None)`. When `mailbox` is None, each
    check builds `ImapMailbox(settings)`.
  - `GET /inbox` with an optional `run` query renders `inbox.html` with `items=recent_inbox(db)`,
    a summary from the `inbox` run when `run` names one, the run's error, and the
    `imap_problems` notice.
  - `POST /inbox/check` (guarded):
    - `InboxError` → `inbox.html` with `error`, status 400.
    - `nothing_sent` → `inbox.html` with the notice, status 200.
    - Otherwise 303 to `/inbox?run=<id>`. A failed run also redirects, and the page shows its
      error.
  - Create `src/friction/web/templates/inbox.html` (extends `base.html`) per contracts/http.md:
    the summary box, error and notice, the "Check inbox" form, and the table with lead links.
    Empty text: `No inbox messages recorded yet.`
  - Add an `Inbox` nav link to `/inbox` in `src/friction/web/templates/base.html`.
- [X] T025 [US4] Tests in `tests/test_cli.py` (monkeypatch `cli._make_mailbox` and use
  `imap_settings` through the env):
  - `inbox check` prints the summary and the `Suppressed …` lines, and exits 0.
  - Missing settings → `Inbox not configured: missing …`, exit 2, no run.
  - No outreach → the "No outreach sent yet" line, exit 0.
  - A mailbox failure → `Inbox check failed:` without the password, exit 2.
  - `inbox list`, with and without `--company`, plus its empty text.
  - An unknown company → exit 2.
- [X] T026 [US4] Tests in `tests/test_web_inbox.py`:
  - `POST /inbox/check` → 303 to `/inbox?run=<id>`, and the page shows the counts.
  - A second check shows `already processed`.
  - Missing settings → 400 with the message, nothing stored.
  - A failure → the run's error is shown without the password.
  - A cross-origin `Origin` → 403, no run and no rows.
  - `GET /inbox` with no rows shows the empty text.
  - The nav link is present.

**Checkpoint**: US4 complete; `uv run pytest` green.

## Phase 7: Polish

- [X] T027 `README.md`:
  - Add a "Phase 9 — inbox intake" section covering: the `IMAP_*` settings; read-only behaviour
    (nothing marked, moved or deleted); the kinds; the opt-out rules (own text only, the "stop"
    rule); that each message is handled once; that lead status never changes on its own;
    `friction inbox check|list`; and the `/inbox` page.
  - Add `009-inbox-intake` ✅ to the phases list.
  - In the Phase 8 section, note that bounces and opt-outs can now be added by the intake.
- [X] T028 Run `uv run pytest` (all green) and `uv run ruff check`. Run the quickstart CLI commands
  against a temporary DB (`FRICTION_DB` pointed at a temp file) with a fake mailbox via a short
  script. A live IMAP check runs only if the user asks for it.

## Dependencies

Setup (T001–T002) → Foundational (T003–T010) → US1 (T011–T014) → US2 (T015–T018) → US3
(T019–T022) → US4 (T023–T026) → Polish (T027–T028).

- T011, T015 and T019 all edit `classify.py`; T012, T016 and T020 all edit `service.py`. They run
  in story order.
- T021 and T024 both edit `web/app.py`, and T023 and T025 share `cli.py` / `test_cli.py`, so each
  pair runs in sequence.
- US3's views only need Foundational, so they could come before US1/US2, but classification order
  (bounce → auto-reply → opt-out) is easiest to build in story order.

## Parallel Examples

- T001 (fixtures) ‖ T002 (settings).
- T009 (fakes) ‖ T010 (tests) once T003–T008 signatures are fixed.
- T013 ‖ T014 after T011–T012; T017 ‖ T018 after T015–T016.
- In T024, `inbox.html` can be written while the routes are written.

## Implementation Strategy

The MVP is Phases 1–3: hard bounces suppress their address automatically, and every message is
handled exactly once. Then opt-outs (US2), the lead view (US3), and the CLI and dashboard entry
points (US4). Stop after each phase and run `uv run pytest`.

## Phase 8: Convergence

- [X] T029 Make `run_summary` in `src/friction/inbox/service.py` rebuild `already_suppressed` the same way `check_inbox` counts it live: store the not-created candidates (or the count) on the row, or recompute from `parse`-equivalent data, so a bounce naming several emailed recipients, or one matched by reference whose failed address differs from the send's recipient, shows the same counts on `/inbox?run=` as on the CLI; add a test per FR-011 (partial)
- [X] T030 In `check_inbox`, record any unexpected exception raised while handling messages (not only `MailboxError`) as a failed run with a scrubbed error and `finished_at`, then re-raise, so no `inbox` run stays unfinished; add a test per FR-010 (partial)
