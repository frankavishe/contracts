# HTTP Contract: Dashboard (Phase 10 additions)

All POSTs are guarded by the existing `same_origin` check (cross-origin → 403, nothing done).

## `GET /follow-ups`
- Renders `follow_ups.html`: a table of due leads, oldest send first: lead link `/leads/{id}`
  with the company name, recipient, last sent (UTC date), days waiting, follow-ups sent
  (`n / max`).
- The page states the waiting time and limit, and reminds the user to check the inbox first
  (link `/inbox`).
- Empty table text: `No leads are due for a follow-up.`
- With `FRICTION_MAX_FOLLOW_UPS=0`: the notice `Follow-ups are turned off
  (FRICTION_MAX_FOLLOW_UPS=0).` and no table.
- A "Follow-ups" link is added to the header nav.

## `GET /leads/{company_id}` (changed)
- New context: `follow_up` (state), `follow_up_draft`, `follow_up_generated`,
  `follow_up_edited`, `follow_up_subject`, `just_followed`.
- A "Follow-up" section (`id="follow-up"`), shown when the lead has a sent message:
  - when due: `Due since <date>.` and a form `GET /leads/{id}/follow-up` with the subject field
    and the button `Send follow-up…`
  - when not due: the reason in a notice; the form fieldset is disabled
  - when SMTP is not configured: the same notice as the send section; the fieldset is disabled
  - the follow-up draft editor (`POST /leads/{id}/follow-up-draft`)
  - `?followed=1`: `Follow-up sent.`
- The message history marks follow-up rows with `follow-up`.

## `GET /leads/{company_id}/follow-up[?subject=S]`
- Refused (`send_error.html`, status from `SendRefused`): unknown lead 404, SMTP missing 400, not
  due 409, invalid subject or empty body 400, cap 429.
- Otherwise renders `follow_up_confirm.html`: From, To, Subject, In-Reply-To (when known), the
  full body, hidden `subject` and `digest`, `Confirm and send` and `Cancel`.

## `POST /leads/{company_id}/follow-up` (guarded)
- Form: `subject`, `digest`.
- Refused → `send_error.html` with the reason; nothing sent or stored.
- Sent → 303 `/leads/{id}?followed=1#follow-up`; failed → 303 `/leads/{id}?failed=1`.

## `POST /leads/{company_id}/follow-up-draft` (guarded)
- Form: `draft`. Saves it (empty restores the generated one). Unknown lead → 404 page; longer than
  10 000 characters → 400. Success → 303 `/leads/{id}#follow-up`.
