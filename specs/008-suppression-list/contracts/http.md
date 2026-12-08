# HTTP Contract: dashboard (Phase 8 changes)

All POST routes use the existing `same_origin` guard (403 on a cross-origin post) and answer with a
303 redirect on success.

## Navigation
- `base.html` gains a "Suppression list" link to `/suppressions` next to "Leads".

## `GET /leads/{id}` (changed)
- "Contact emails" table gains a last column:
  - suppressed address: `suppressed (<reason>)`;
  - otherwise a form `POST /leads/{id}/suppress` with hidden `address`, a `reason` select
    (`opt_out` selected, `bounce`, `manual`), a `note` input (maxlength 500) and a "Suppress" button.
- "Message history" shows `Last recipient: <address>` with the same badge or form.
- Send form `to` value: last recipient if not suppressed, else the best found email that is not
  suppressed, else empty.

## `POST /leads/{id}/suppress` (new)
- Form: `address` (required), `reason` (default `opt_out`), `note` (optional).
- Unknown lead: 404 page. Invalid input: 400 with the message. Already suppressed: no change.
- Success or already suppressed: 303 to `/leads/{id}`.

## `GET /suppressions` (new)
- Table, newest first: value, type, reason, note, lead (a link to `/leads/{id}` with the company
  name when the lead exists, otherwise `—`), added (UTC), and a "Remove" form per row
  (`POST /suppressions/{entry_id}/delete`).
- Empty: `The suppression list is empty.`
- An add form: `value`, `reason` (`opt_out` selected), `note`.
- Query flags (messages only): `added=<value>` → `Suppressed <value>.` plus the domain warning for
  domains; `exists=<value>` → `<value> was already on the list. Nothing changed.`;
  `removed=<value>` → `Removed <value>. It can be emailed again.` Flag values are shown as text.

## `POST /suppressions` (new)
- Form: `value`, `reason` (default `opt_out`), `note`. Stored with no lead.
- Invalid: the list page with the error, status 400. Otherwise 303 to `/suppressions?added=…` or
  `?exists=…`.

## `POST /suppressions/{entry_id}/delete` (new)
- Deletes the entry; 303 to `/suppressions?removed=<value>`. Unknown id: 404 page.

## Send routes (behaviour change only)
- `GET /leads/{id}/send` and `POST /leads/{id}/send` show the existing error page with status 409
  and `<to> is on the suppression list (<kind> <value>, <reason>, added <YYYY-MM-DD>).` when the
  recipient is suppressed. Nothing is sent or stored.
