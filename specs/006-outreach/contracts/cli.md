# CLI Contract: `friction` (Phase 6 additions)

## `friction send --company ID --to ADDR [--subject S] [--again] [--yes]`
- Builds the same message as the dashboard (research R7) and applies the same checks: status
  `to_contact`, not closed, a valid recipient and subject, a non-empty body, SMTP configured, the
  daily cap not reached, and `--again` when a message was already sent.
- Prints the From, To and Subject lines and the full body, then asks `Send this email? [y/N]`.
  `--yes` skips the question.
- Exit codes:
  - 0: sent. Prints `Sent to <addr> (run #N). Status is now contacted.`
  - 0: declined at the prompt. Prints `Not sent.`, and nothing is stored.
  - 1: the mail server failed. Prints the error. The attempt and the run are stored and the status
    is unchanged.
  - 2: refused before sending (unknown company, wrong status, invalid input, not configured, cap
    reached, already sent without `--again`). Prints the reason, and nothing is stored.
- It never prints the password.

## `friction dashboard` (changed)
- The startup line becomes `Dashboard on http://<host>:<port> (Ctrl+C to stop). Emails are sent
  only when you confirm them.`

## `friction runs` (unchanged)
- `send` runs appear with `query` `company:<id>`.
