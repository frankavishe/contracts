# Research: Manual Outreach Sending

## R1. How to send mail
- **Decision**: Use the standard library's `smtplib` and `email.message.EmailMessage`. Hide them
  behind a small `Sender` protocol with one method, `send(msg: EmailMessage) -> None`. The real
  implementation is `SmtpSender(settings)`. Tests pass a `FakeSender` that records messages or
  raises. `create_app(engine, settings=None, sender=None)` and the CLI's `_make_sender(settings)`
  are the injection points.
- **Rationale**: No new dependency (Principle VI), and tests never touch a network (Principle V).
- **Alternatives**: `aiosmtplib` is not needed because the app is sync. A transactional email API
  (SendGrid and similar) would add a third-party service and a second sending identity.

## R2. Connection security and credentials
- **Decision**: `SMTP_SECURITY` is one of `starttls` (default, port 587), `ssl` (implicit TLS,
  port 465) or `none` (a local test server only). The timeout is 30 s. TLS uses
  `ssl.create_default_context()`, which verifies certificates. Login happens only when `SMTP_USER`
  is set. `none` together with `SMTP_USER` is a configuration error, so a password is never sent
  in clear text. The password is a `SecretStr` and is read only inside `SmtpSender.send`. Every
  stored or shown error text is passed through `scrub()`, which replaces the password value with
  `***`.
- **Rationale**: These are the usual defaults for authenticated mail submission, and SC-005 holds
  by construction.

## R3. "The sent message is the one that was shown" (FR-003)
- **Decision**: The preview is `GET /leads/{id}/send?to=…&subject=…` and has no side effects. It
  builds the message on the server and renders it, together with a hidden `digest`: SHA-256 over
  recipient, subject and body. `POST /leads/{id}/send` takes only `to`, `subject`, `digest` and
  `again`. It rebuilds the message from the current database state and refuses with 409 ("the
  message changed, review it again") if the digest differs. The body never travels in the form.
- **Rationale**: This catches a draft edited in another tab or a changed setting between preview
  and send, and the client cannot inject a different body.

## R4. Duplicate and race guard (FR-008, edge case "double submit")
- **Decision**: A module-level `threading.Lock` in `outreach/service.py` wraps
  check → send → record. Inside the lock the service re-reads the "already sent" count and the
  daily count. A second confirm without `again` therefore sees the first message and is refused
  with 409.
- **Rationale**: FastAPI runs sync routes in a thread pool, and there is a single process with a
  single user. A lock is enough. YAGNI on DB-level locking.

## R5. Daily cap (FR-002a)
- **Decision**: `FRICTION_SEND_DAILY_CAP` (int ≥ 0, default 20, 0 = off). The service counts
  `OutreachMessage` rows with `status="sent"` and `sent_at >= today 00:00 UTC`. When the cap is
  reached, the lead page disables the form and the POST gets 429 with the reset time.
- **Rationale**: This matches the clarification. Failed attempts do not count.

## R6. Validation and header injection
- **Decision**:
  - The recipient must match one `local@domain.tld` address: no whitespace, no `,;<>"` and no
    CR/LF, at most 254 characters. `email.utils.parseaddr` must return it unchanged.
  - The subject is stripped, 1–200 characters, with no CR/LF.
  - The body is not empty after stripping.
  - The lead is not `CLOSED_PERMANENTLY`.
  - The status is `to_contact`.
  - Every refusal raises `SendRefused(reason, http_status)` and nothing is sent or stored. Only a
    confirmed attempt that reaches the mail server is stored, whether sent or failed.
- **Rationale**: A strict single-address rule prevents sending to several recipients. Rejecting
  line breaks blocks header injection.

## R7. Message content (FR-004, FR-005)
- **Decision**:
  - Plain text, UTF-8.
  - `From: formataddr((SMTP_FROM_NAME, SMTP_FROM))`, `To`, `Subject`, `Date`, and `Message-ID`
    via `make_msgid(domain=<from domain>)`.
  - Body: `effective draft.rstrip()`, a blank line, `--`, the name, the address, the postal address
    when `SMTP_POSTAL_ADDRESS` is set, a blank line, and then the opt-out line `If you would rather
    not hear from me again, reply "no thanks" and I will not contact you again.`
  - The generated draft's `[Your name]` placeholder is replaced with `SMTP_FROM_NAME`. The
    smoke run showed that it would otherwise be sent as-is.
  - Default subject: `A quick note about {company.name}`.
- **Rationale**: Every message identifies the sender and offers an opt-out (Principle IV,
  v1.1.0). There is no tracking.

## R8. Records and status changes (FR-006, FR-007)
- **Decision**:
  - Each confirmed attempt creates one `Run(stage="send", query="company:<id>")` and one
    `OutreachMessage` row with the run id.
  - On success: run `found=1, new=1, status="success"`, the message `status="sent"`, and the review
    status becomes `contacted` (the note and the draft are kept).
  - On a `smtplib.SMTPException`, `OSError` or timeout: run `status="failed"` with the scrubbed
    error, the message `status="failed"` with the error, and the status is unchanged.
  - A new helper `set_status(session, company_id, status)` changes only the status.
- **Rationale**: This reuses the `Run` bookkeeping pattern (`scoring/export.py::_export`).

## R9. The draft used for a lead
- **Decision**: Move the logic in the `lead()` route that picks the "scored signals" into
  `review/service.py::lead_draft(session, company) -> str`. It loads the signals in `LeadScore.codes`
  order and calls `effective_draft`. The dashboard, the preview, the send and the CLI all use it, so
  the shown text and the sent text come from one function.

## R10. Replies (FR-009)
- **Decision**: `STATUSES` gains `replied` (after `contacted`). `POST /leads/{id}/replied` is
  allowed only when the status is `contacted`, and gives 409 otherwise. The review select also
  offers `replied`. The export filter is unchanged: only `rejected` is excluded.
