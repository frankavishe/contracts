# HTTP Contract: Dashboard (Phase 9 additions)

All POSTs are guarded by the existing `same_origin` check (cross-origin → 403, nothing done).

## `GET /inbox[?run=ID]`
- Renders `inbox.html`: a "Check inbox" form (`POST /inbox/check`), and a table of the newest 100
  matched inbox messages: received (UTC), lead link `/leads/{id}` with the company name, kind,
  from, subject, excerpt, and the values suppressed.
- With `run=ID` for an `inbox` run: a summary box with the run's counts (same wording as the CLI).
  For a failed run, its error. An unknown or non-`inbox` run id is ignored.
- Empty table text: `No inbox messages recorded yet.`
- When `imap_problems` is non-empty: the button is still shown, with the notice `Inbox not
  configured: missing <NAME>, …`.

## `POST /inbox/check` (guarded)
- Missing settings: renders `inbox.html` with `error="Inbox not configured: missing …"`, status
  400. Nothing stored.
- No outreach sent yet: renders `inbox.html` with `notice="No outreach sent yet; nothing to
  match."`, status 200.
- Mailbox error: 303 to `/inbox?run=<id>` (the failed run's error is shown).
- Success: 303 to `/inbox?run=<id>`.

## `GET /leads/{company_id}` (changed)
- New context: `inbox_items` (from `lead_inbox`) and `reply_received`.
- An "Inbox" section after "Message history": rows of received, kind, from, subject, excerpt,
  suppressed values. Empty text: `No inbox messages for this lead.`
- When `reply_received` is true: a notice `Reply received <YYYY-MM-DD HH:MM> UTC from <sender>.`
  directly above the existing "Mark replied" form. The status is not changed.

## `base.html` (changed)
- An `Inbox` nav link to `/inbox`.
