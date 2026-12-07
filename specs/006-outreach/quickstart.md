# Quickstart: Manual Outreach Sending

## Prerequisites
- Phases 1–5 are set up (`uv sync`), and the database holds scored leads.
- Settings go in `.env`. For a local smoke run, use a debug mail server that only prints messages:
  ```
  SMTP_HOST=localhost
  SMTP_PORT=1025
  SMTP_SECURITY=none
  SMTP_FROM=you@example.com
  SMTP_FROM_NAME=Your Name
  # SMTP_POSTAL_ADDRESS=PO Box 1, Dar es Salaam
  # FRICTION_SEND_DAILY_CAP=20
  ```
  For real sending, use your provider's submission server with `SMTP_SECURITY=starttls`, port 587,
  `SMTP_USER` and an app password in `SMTP_PASSWORD`.

## Tests (offline)
```powershell
uv run pytest
```
Expected: all green. A fake sender is used, and no SMTP connection is opened.

## Smoke run
```powershell
uv run --with aiosmtpd python -m aiosmtpd -n -l localhost:1025   # terminal 1: prints mail
uv run friction dashboard                                         # terminal 2
```
1. Open a lead with status `new`. The Send section is disabled and says "mark it to contact".
2. Set the status to `to_contact`. Enter your own address and press "Send…". The confirmation page
   shows the From, To, Subject, the draft, the signature and the opt-out line. Nothing has arrived
   in terminal 1 yet.
3. Cancel. Nothing is sent. Repeat and press "Confirm and send". Terminal 1 prints the message.
   The lead is now `contacted`, and the history shows one `sent` row.
4. Try to send again. The page requires "Send again".
5. Press "Mark replied". The list filter `replied` shows the lead.
6. Stop the debug server and send to another `to_contact` lead. The page shows "Sending failed",
   the history shows a `failed` row, and the status is still `to_contact`.
7. `uv run friction runs -n 3` shows the `send` runs.
8. CLI: `uv run friction send --company <id> --to you@example.com`, then answer `n`. It prints
   `Not sent.`
