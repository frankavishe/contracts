# Research: Suppression List

## R1. Where the code lives
- **Decision**: A new module `src/friction/outreach/suppression.py`. `outreach/service.py` imports
  `find_suppression` from it. The module imports only `models` and `audit/emails.found_emails`, and
  queries the last recipient itself (one `select` on `OutreachMessage`), so it never imports
  `outreach/service.py`.
- **Rationale**: Suppression only matters when sending. Keeping it beside the send rules lets one
  `prepare()` enforce it for both the dashboard and the CLI. Avoiding the reverse import avoids a
  cycle.
- **Alternatives**: Put it in `outreach/service.py` (the file already holds composition, queries
  and the checked path; it would grow past one concern). Put it in `review/` (that package is about
  lead decisions, and the spec keeps "rejected" separate from suppression).

## R2. Normalising values
- **Decision**: `normalize_value(raw) -> (value, kind)`:
  - Trim and lowercase.
  - A value containing `@` is an address. Drop a leading `mailto:` and anything from `?`. It must
    match `^[^@\s,;<>"]+@[^@\s,;<>"]+\.[^@\s,;<>"]+$` (the shape of `_ADDRESS` in
    `outreach/service.py`), be ≤254 characters and have a domain that passes the domain check below.
  - Any other value is a domain. It must be ≤253 characters and match
    `^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$`, so it has at least two labels and no
    scheme, path, port or spaces. A value starting with `www.` is refused with
    `Enter the bare domain without "www.", e.g. spa.co.tz.`; a value with `://` or `/` is refused
    with `Enter the bare domain, e.g. spa.co.tz, not a web address.`
  - Anything else raises `ValueError("Enter an email address or a domain such as spa.co.tz.")`.
- **Rationale**: FR-002 and the edge cases. Refusing `www.` and URLs means the user sees exactly
  what is blocked; silently stripping them could block a different domain than they think.

## R3. Matching
- **Decision**: `find_suppression(session, address)` normalises the address, then builds the
  candidate values: the address itself, its domain, and each parent domain with at least two labels
  (`a@mail.spa.co.tz` → `a@mail.spa.co.tz`, `mail.spa.co.tz`, `spa.co.tz`, `co.tz`). One query
  `WHERE value IN (…)`; when several match, the address entry wins, then the most specific domain.
  `suppression_map(session, addresses)` runs the same logic for a list in one query, for the lead
  page and `friction emails`.
- **Rationale**: Label-wise candidates give subdomain matching (FR-004) and can never match
  `notspa.co.tz` for `spa.co.tz`, unlike a `LIKE '%spa.co.tz'` query. The value column is indexed
  and unique, so each check is one small indexed lookup.
- **Alternatives**: Load all entries and match in Python (fine at this size, but the `IN` query is
  just as simple and does not grow with the list). `LIKE` suffix matching (false hits, see above).

## R4. Enforcement point
- **Decision**: In `prepare()`, right after `validate_recipient`, call `find_suppression`. A match
  raises `SendRefused("<to> is on the suppression list (<kind> <value>, <reason>, added
  <YYYY-MM-DD>).", 409)`. The other Phase 6 checks are unchanged and keep their order.
- **Rationale**: `prepare()` is the single checked path: the confirmation page (`GET
  /leads/{id}/send`), `friction send` before printing the message, and `send_outreach` under
  `_LOCK` at confirm time all call it. So an address suppressed between preview and confirm is
  refused (spec US1 #4) with no extra code, and nothing is stored, as with other refusals.
- **Alternatives**: A check in `block_reason()` (it is per lead, not per recipient, and the form
  recipient can change).

## R5. Prefill and send default
- **Decision**: `best_sendable_email(session, company_id)` returns the first `found_emails` row
  (rank order) not in `suppression_map`. `recipient_prefill(session, company_id)` returns the last
  recipient if not suppressed, else the best sendable email's address, else `""`. The lead route
  uses `recipient_prefill`; `friction send` without `--to` uses `best_sendable_email`.
- **Rationale**: FR-008, FR-011. The Phase 7 order (last recipient, then best found) is kept;
  suppressed ones are only skipped.

## R6. Dashboard
- **Decision**: The lead page gets a `suppressed` map (address → entry) for the found emails and the
  last recipient. A suppressed address shows `suppressed (<reason>)`; another shows a small inline
  form: reason select (`opt_out` preselected), note input (maxlength 500), "Suppress" button,
  posting to `POST /leads/{id}/suppress` with a hidden `address`. New routes `GET /suppressions`,
  `POST /suppressions`, `POST /suppressions/{entry_id}/delete`. All posts use `dependencies=guarded`
  (`same_origin`, Phase 5 R5) and redirect with 303. Add results are shown on the next page through
  `?added=<value>` (with `domain_warning`) or `?exists=<value>`; removal through `?removed=<value>`.
  Invalid input re-renders the suppression page with the error and status 400.
- **Rationale**: Same server-rendered, post-redirect-get pattern as the review, draft and send
  forms. No JavaScript.
- **Alternatives**: A confirmation page before suppressing (spec SC-002 asks for at most two
  actions; suppressing is easy to undo on the list page).

## R7. CLI
- **Decision**: A Typer sub-app `suppress` registered with `app.add_typer(suppress_app,
  name="suppress")`, with `add`, `list` and `remove`. Default reason `manual`. Invalid values,
  reasons or lead ids exit 2; an already suppressed value exits 0 with a message. `friction emails`
  gains a `suppressed` column (`<reason>` or empty).
- **Rationale**: Matches FR-009 and the existing exit-code style (`2` for refused input, as in
  `send`).

## R8. Shared mail domains
- **Decision**: `SHARED_DOMAINS = {gmail.com, googlemail.com, yahoo.com, outlook.com, hotmail.com,
  live.com, icloud.com}`. `domain_warning(entry)` returns `Every address at <d> and its subdomains
  is now blocked.`, and for a shared domain adds `<d> is a shared mail service: this blocks every
  business that uses it.` Addresses get no warning.
- **Rationale**: FR-012. Allowed, but the user is told clearly.
