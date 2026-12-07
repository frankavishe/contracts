# HTTP Contract: outreach additions to the dashboard

These extend `specs/005-dashboard/contracts/http.md`. Every POST still goes through the Origin
guard: a cross-origin `Origin`/`Referer` gets 403, and nothing is sent or stored. All pages are
autoescaped.

## `GET /leads/{company_id}` (changed)
- The status select now includes `replied`.
- A new **Send email** section:
  - When `smtp_problems(settings)` is not empty, the section is disabled and the hint reads "Sending
    is not configured: missing SMTP_HOST, SMTP_FROM …". It shows variable names only, never values.
  - When the status is not `to_contact` or the lead is closed, the section is disabled with the
    reason.
  - When the daily cap is reached, the section is disabled with "Daily limit of N sent; resets at
    00:00 UTC".
  - Otherwise a GET form to `/leads/{id}/send` with `to` (prefilled with the last recipient) and
    `subject` (prefilled with the default subject), and a "Send…" button.
- A **Mark replied** POST button when the status is `contacted`.
- A **Message history** list, newest first: the time (UTC), recipient, subject, `sent`/`failed`
  and the error. The full body is in a `<details>` element.
- The text "Nothing is sent from here" is replaced with "Emails are sent only when you confirm
  them, one lead at a time."
- After a send, `?sent=1` shows a success notice and `?failed=1` shows "Sending failed: <error>"
  (the error from the newest history row).

## `GET /leads/{company_id}/send` (preview, no side effects)
- Query: `to`, `subject` (optional, default subject when empty).
- 200: the confirmation page shows the From (name and address), To, Subject and the full body in
  `<pre>`, and a POST form with hidden `to`, `subject`, `digest`, a "Confirm and send" button and a
  "Cancel" link back to the lead. When the lead already has a sent message, a warning with its date
  and a required checkbox `again` ("Send again").
- Refusals are rendered as an error page with a link back:
  - unknown id: 404
  - SMTP not configured: 400
  - status not `to_contact` or lead closed: 409
  - invalid recipient, subject or empty body: 400
  - daily cap reached: 429

## `POST /leads/{company_id}/send`
- Form: `to`, `subject`, `digest`, `again` (optional, `"1"`).
- Same checks and codes as the preview, plus:
  - `digest` differs from the rebuilt message: 409 "The message changed. Review it again."
  - already sent and no `again`: 409
- After a confirmed attempt: 303 → `/leads/{id}?sent=1` on success, or `/leads/{id}?failed=1` on a
  mail server error. Both store an `OutreachMessage` and a `send` run.

## `POST /leads/{company_id}/replied`
- Status must be `contacted`: it sets `replied`, then 303 → `/leads/{id}`. Any other status: 409.
  Unknown id: 404.

## `GET /` (changed)
- The `status` filter accepts `replied`.
