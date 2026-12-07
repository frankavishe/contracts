---
description: "Task list for 006-outreach"
---

# Tasks: Manual Outreach Sending

**Input**: Design documents from `/specs/006-outreach/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/http.md, contracts/cli.md

**Tests**: Required by Constitution Principle V. They run offline with seeded SQLite, `TestClient`
and a `FakeSender` in `tests/fakes.py`, and open no sockets.

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [X] T001 Add the SMTP settings to `src/friction/config.py` per data-model.md:
  - `smtp_host: str | None` (`SMTP_HOST`)
  - `smtp_port: int = 587` (`SMTP_PORT`)
  - `smtp_security: Literal["starttls","ssl","none"] = "starttls"` (`SMTP_SECURITY`)
  - `smtp_user: str | None` (`SMTP_USER`)
  - `smtp_password: SecretStr | None` (`SMTP_PASSWORD`)
  - `smtp_from: str | None` (`SMTP_FROM`)
  - `smtp_from_name: str | None` (`SMTP_FROM_NAME`)
  - `smtp_postal_address: str | None` (`SMTP_POSTAL_ADDRESS`)
  - `send_daily_cap: int = Field(20, ge=0)` (`FRICTION_SEND_DAILY_CAP`, "0 = no cap")

  Add commented examples to `.env.example`. Create an empty `src/friction/outreach/__init__.py`.

## Phase 2: Foundational

- [X] T002 Add `OutreachMessage` (`__tablename__ = "outreach_message"`) to
  `src/friction/models.py`:
  - `company_id` FK "indexed"
  - `run_id` FK nullable
  - `recipient` str
  - `subject` str "1–200 characters, no line breaks"
  - `body` str "the exact text sent"
  - `sent_at` UTC `utcnow` "indexed"
  - `status` str "`sent` | `failed`"
  - `error` str nullable "≤ 500 characters"

  Update the `LeadReview.status` comment to include `replied`.
- [X] T003 In `src/friction/review/service.py`:
  - `STATUSES = ("new", "to_contact", "contacted", "replied", "rejected")`
  - `set_status(session, company_id, status)`: changes only the status and `updated_at`, keeps the
    note and the draft; `ValueError` on an unknown status
  - `lead_draft(session, company) -> str`: the signals in `LeadScore.codes` order, then
    `effective_draft` (research R9)

  In `src/friction/web/app.py`, change the `lead()` route to use `lead_draft`, with no change in
  output.
- [X] T004 [P] In `src/friction/outreach/sender.py`:
  - a `Sender` Protocol (`send(msg: EmailMessage) -> None`)
  - `SmtpSender(settings)`: `smtplib.SMTP` + `starttls(context=ssl.create_default_context())`, or
    `SMTP_SSL` for `ssl`, or plain for `none`; timeout 30; `login` only if `smtp_user`; `quit` in
    `finally`
  - `smtp_problems(settings) -> list[str]`: the missing `SMTP_HOST`, `SMTP_FROM`, `SMTP_FROM_NAME`;
    `SMTP_PASSWORD` when `SMTP_USER` is set without it; "SMTP_SECURITY=none with SMTP_USER" as a
    conflict
  - `scrub(text, settings) -> str`: replaces the password value with `***` and truncates to 500
- [X] T005 [P] Add `FakeSender` to `tests/fakes.py`: it records `EmailMessage`s in `.sent`, and
  an optional `fail: Exception` is raised instead. Add an `smtp_settings(tmp_path, **overrides)`
  helper that returns complete settings (host `localhost`, port 1025, `none`, from
  `me@example.com`, name `Me`).
- [X] T006 Extend `tests/test_review_service.py`:
  - `replied` is accepted by `set_review`
  - `set_status` keeps the note and the draft
  - `lead_draft` equals the previous route output (edited draft preferred)
  - `ranked_leads(statuses=["replied"])` filters

## Phase 3: User Story 1 - Send one reviewed email for one lead (P1) 🎯 MVP

**Independent test**: A `to_contact` lead with a `FakeSender`: preview, then confirm. There is one
message with the expected headers and body, one `OutreachMessage` `sent`, one `send` run
`success`, and the status `contacted`.

- [X] T007 [US1] In `src/friction/outreach/service.py`:
  - `SendRefused(Exception)` with `reason` and `http_status`
  - `default_subject(company) = f"A quick note about {company.name}"`
  - `compose_body(draft, settings)`: research R7, including the signature, the optional postal
    address and the opt-out line `If you would rather not hear from me again, reply "no thanks"
    and I will not contact you again.`
  - `validate_recipient` / `validate_subject` (research R6: one address, ≤ 254 characters, no
    whitespace, no `,;<>"`, no CR/LF, `parseaddr` round-trip; the subject is stripped, 1–200
    characters, no CR/LF)
  - `build_message(settings, to, subject, body) -> EmailMessage` (`formataddr` From, To,
    Subject, Date, `make_msgid(domain=from domain)`, plain-text UTF-8)
  - `digest(to, subject, body)`: SHA-256 hex
  - a `Preview` dataclass with company, to, from, subject, body, digest, `already_sent_at`
- [X] T008 [US1] In `src/friction/outreach/service.py`:
  - `prepare(session, settings, company_id, to, subject) -> Preview` applies FR-002 in this order
    and raises `SendRefused`:
    - unknown company: 404
    - `smtp_problems`: 400
    - closed or status ≠ `to_contact`: 409
    - invalid `to`/subject or empty draft: 400
    - daily cap (`sent_today(session) >= cap > 0`): 429

    A blank subject defaults to `default_subject`.
  - `send_outreach(engine, sender, settings, company_id, to, subject, *, digest=None,
    again=False) -> OutreachMessage`: under a module `threading.Lock`, re-run `prepare`; if
    `digest` is given and differs, 409 "The message changed. Review it again."; if already sent
    and not `again`, 409. Then create `Run(stage="send", query=f"company:{id}")`, call
    `sender.send`, and:
    - on success: message `sent`, run `found=1, new=1, status="success"`, and
      `set_status(contacted)`
    - on `smtplib.SMTPException`/`OSError`: message and run `failed` with the `scrub`bed error,
      status unchanged

    Set `finished_at` and return the stored message.
  - helpers `sent_today(session)`, `already_sent(session, company_id) -> datetime | None`,
    `history(session, company_id)` (newest first) and `last_recipient(session, company_id)`
- [X] T009 [US1] Web, in `src/friction/web/app.py`:
  - `create_app(engine, settings=None, sender=None)`, where `sender` defaults to
    `SmtpSender(settings)`
  - `GET /leads/{id}/send` renders `send_confirm.html`, or `send_error.html` with
    `exc.http_status` on `SendRefused`
  - `POST /leads/{id}/send` (guarded; form `to`, `subject`, `digest`, `again=""`) calls
    `send_outreach(..., again=again == "1")`: `SendRefused` → `send_error.html` with its status;
    303 → `/leads/{id}?sent=1` if `status == "sent"`, else `?failed=1`
  - the `lead()` context gains `smtp_problems`, `send_block_reason` (the status, closed or cap
    message), `default_subject`, `last_recipient`, `history`, and `sent`/`failed` query flags

  Per contracts/http.md.
- [X] T010 [US1] Templates in `src/friction/web/templates/`:
  - `lead.html`: a Send section with a GET form (`to` type=email prefilled, `subject`) or a
    disabled state with the hint and reason; the success notice; text replacing "Nothing is sent
    from here"
  - `send_confirm.html`: From, To and Subject, the body in `<pre>`, a POST form with hidden `to`,
    `subject`, `digest`, the `again` checkbox only when `already_sent_at`, "Confirm and send" and
    a Cancel link
  - `send_error.html`: the message and a link back

  All autoescaped, no `|safe`.
- [X] T011 [US1] `tests/test_outreach.py` for US1:
  - the composed body contains the draft, the name, the address and the opt-out line, plus the
    postal address only when set
  - the message headers
  - the default subject
  - each refusal (status `new`, closed, bad recipient `a@b.com, c@d.com` / `a@b.com\r\nBcc: x`,
    subject with CR/LF or 201 characters, empty draft, SMTP missing) raises with the right code,
    nothing is sent or stored, and there is no run
  - a successful send stores `sent`, a `send` run `success` and the status `contacted`, and keeps
    the note
- [X] T012 [US1] `tests/test_web_send.py` (a fixture: seeded engine, `FakeSender`,
  `smtp_settings`):
  - the preview shows the To, Subject and full body and sends and stores nothing
  - confirm → 303 `?sent=1`, one fake message whose body equals the preview body, status
    `contacted`
  - a status other than `to_contact` → 409
  - SMTP not configured → the lead page shows the hint with names only (and never a password
    value), and the POST → 400
  - a cross-origin POST → 403, nothing sent
  - a tampered `digest` → 409, nothing sent
  - a draft edited between preview and confirm → 409
  - an unknown id → 404

**Checkpoint**: run `uv run pytest`. The MVP sends one confirmed email.

## Phase 4: User Story 2 - Failures, history and double-send guard (P1)

**Independent test**: A failing fake, then a working one. Two rows in the history (failed, sent),
the status changes only after success, and a third send needs `again`.

- [X] T013 [US2] `lead.html`:
  - a Message history list (time UTC, recipient, subject, status, error; the body in `<details>`)
  - `?failed=1` shows "Sending failed: <newest error>"
  - the recipient is prefilled from `last_recipient`

  `send_confirm.html`: an "Already sent on <date>" warning with a required `again` checkbox.
- [X] T014 [US2] Extend `tests/test_outreach.py` and `tests/test_web_send.py`:
  - `FakeSender(fail=smtplib.SMTPRecipientsRefused(...))` → a `failed` row with the error, a
    `failed` run, the status still `to_contact`, and a redirect to `?failed=1` that shows the error
  - a `FakeSender(fail=OSError("timed out"))` failure
  - an error containing the password is scrubbed to `***`
  - a second send without `again` → 409, with `again=1` → sent
  - the double-submit (two POSTs, same digest) sends exactly once
  - the history order is newest first
  - `last_recipient` prefills the form
  - the daily cap: with `send_daily_cap=1`, the second lead → 429 and the page shows the cap
    notice; a failed attempt does not count; cap `0` means no limit

## Phase 5: User Story 3 - Track replies (P2)

**Independent test**: Mark a contacted lead replied. The `?status=replied` list shows it, and the
CSV includes it with status `replied`.

- [X] T015 [US3] `POST /leads/{id}/replied` (guarded) in `src/friction/web/app.py`: when the
  status is `contacted`, `set_status(replied)` and 303 → `/leads/{id}`; any other status → 409;
  an unknown id → 404. Add a "Mark replied" button in `lead.html` when the status is `contacted`.
- [X] T016 [US3] Tests in `tests/test_web_send.py`:
  - mark replied works only from `contacted`
  - a cross-origin POST → 403
  - `GET /?status=replied` filters
  - `/export.csv` includes `contacted` and `replied` leads with their status and still excludes
    `rejected`

## Phase 6: User Story 4 - Send from the CLI (P3)

**Independent test**: With `_make_sender` monkeypatched to a `FakeSender`, answering `n` stores
nothing, and `--yes` sends and records.

- [X] T017 [US4] Add `_make_sender(settings)` and `send` to `src/friction/cli.py`
  (`--company` required, `--to` required, `--subject`, `--again`, `--yes`), per contracts/cli.md:
  - `prepare` → print From, To, Subject and the body
  - `typer.confirm("Send this email?", default=False)` unless `--yes`
  - a decline prints `Not sent.` (exit 0)
  - `send_outreach(..., expected_digest=preview.digest, again=again)`
  - `SendRefused` → exit 2 with the reason; a `failed` message → exit 1 with the error; success
    prints `Sent to <addr> (run #N). Status is now contacted.`

  Change the `dashboard` startup line to "Emails are sent only when you confirm them."
- [X] T018 [US4] Tests in `tests/test_cli.py`:
  - `send` with input `n` → `Not sent.` and no rows
  - `--yes` → one fake message, status `contacted`, run listed
  - a wrong status → exit 2
  - a failing sender → exit 1 and a `failed` row
  - the password never appears in the output

  Update the existing dashboard output test for the new text.

## Phase 7: Polish

- [X] T019 Update the user-facing "nothing is sent" text:
  - `src/friction/scoring/export.py` docstrings stay true: the export still sends nothing
  - `README.md` gets a Phase 6 usage section (SMTP settings, the preview and confirm flow, the
    daily cap, `replied`, `friction send`, the opt-out and the user's responsibility for anti-spam
    law), a "Human in the loop" note updated for constitution v1.1.0, and `006-outreach` marked ✅

  Then run `uv run pytest` (all green) and `uv run ruff check` if it is configured.

## Dependencies

Setup (T001) → Foundational (T002–T006) → US1 (T007–T012) → US2 (T013–T014) → US3 (T015–T016)
→ US4 (T017–T018) → Polish (T019).

- T004 and T005 can run in parallel after T001.
- US3 depends only on Foundational (T003) and the web app, so it could run before US2. US2–US4
  touch `app.py`/`lead.html`, so they run in sequence.

## Parallel Examples

- Foundational: T004 (`outreach/sender.py`) ‖ T005 (`tests/fakes.py`).
- US1: T010 (templates) can be written alongside T008 once the T007 signatures are fixed.

## Implementation Strategy

The MVP is Phases 1–3: one confirmed send with records and the status change. Then add the US2
safety rails (failures, history, again, cap), then replies and then the CLI. Stop after each phase
and run `uv run pytest`.
