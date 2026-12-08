---
description: "Task list for 007-contact-emails"
---

# Tasks: Contact Email Extraction

**Input**: Design documents from `/specs/007-contact-emails/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli.md, contracts/http.md

**Tests**: Required by Constitution Principle V. They run offline with HTML fixtures,
`httpx.MockTransport`, seeded SQLite, `TestClient` and `CliRunner`.

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [x] T001 [P] Add HTML fixtures in `tests/fixtures/`:
  - `site_emails.html`: viewport meta; `<a href="mailto:Info@Clinic.co.tz?subject=Hi">`;
    `<a href="mailto:a@clinic.co.tz,b@gmail.com">`; visible text `Bookings@Clinic.co.tz`;
    `owner&#64;clinic.co.tz` as text; `<img src="logo@2x.png">` plus text `logo@2x.png`;
    `user@example.com`; `abc@sentry.wixpress.com`; `noreply@clinic.co.tz`; an address inside
    `<script>` and inside `<style>` and an HTML comment; a `tel:` link; an external
    `https://other.com/contact` link; then a same-site `<a href="/contact-us">Contact</a>`.
  - `site_contact_page.html`: text `hello@clinic.co.tz`, a mailto `info@clinic.co.tz` (duplicate
    of the home page) and `owner@gmail.com` as text.

## Phase 2: Foundational

- [x] T002 Add `ContactEmail` (`__tablename__ = "contact_email"`) to `src/friction/models.py` per
  data-model.md:
  - `company_id` FK `company.id` "indexed"
  - `audit_id` FK `audit.id`
  - `address` str "Normalised: lowercase, no mailto query, ≤254 chars"
  - `method` str "`mailto` or `text`"
  - `source_url` str
  - `rank` int "0 = best for this lead"
  - `found_at` UTC `utcnow`
  - `UniqueConstraint("company_id", "address")`
- [x] T003 Create `src/friction/audit/emails.py` (pure functions, no import from `outreach/`):
  - `EmailHit(address, method, source_url)` frozen dataclass; `MAX_EMAILS = 20`
  - `normalize_email(raw) -> str | None` per research R3 (strip punctuation, lowercase, regex,
    ≤254, reject asset-extension TLDs, example/test/placeholder domains incl. `sentry.io`,
    `*.sentry.io`, `wixpress.com` and subdomains, local parts noreply/no-reply/donotreply/
    do-not-reply)
  - `extract_emails(html, page_url) -> list[EmailHit]` per research R2: an `HTMLParser`
    (`convert_charrefs=True`) collecting mailto hrefs (unquote, drop `?…`, split `,`/`;`) and visible
    text outside `script/style/noscript/template/svg`; text regex over the joined text; mailto hits
    first in document order, then text hits; invalid ones dropped via `normalize_email`
  - `find_contact_link(html, page_url) -> str | None` per research R4, using
    `parse_page(html).links` from `audit/detectors.py`
  - `rank_emails(hits, site_url, home_url) -> list[EmailHit]` per research R4 (dedupe keeping best
    evidence, sort key, cap `MAX_EMAILS`)
  - `sync_emails(session, company_id, audit_id, hits)`: delete the company's rows, flush, insert
    with `rank` = index
  - `found_emails(session, company_id) -> list[ContactEmail]` ordered by rank; `best_email(session,
    company_id) -> ContactEmail | None`; `count_run_emails(session, run_id) -> int` (rows whose
    audit has that `run_id`)
- [x] T004 [P] Tests in `tests/test_emails.py` over `site_emails.html` and small inline HTML:
  - mailto with query → `info@clinic.co.tz`, method `mailto`; multi-address mailto → two hits
  - uppercase text and `&#64;` entity found as lowercase `text` hits
  - `logo@2x.png`, `user@example.com`, sentry/wixpress, `noreply@…` rejected; script/style/comment
    addresses ignored; `%40` in mailto decoded; `info [at] x [dot] com` not found
  - `find_contact_link` → `https://www.clinic.co.tz/contact-us` style absolute URL; skips mailto,
    tel, external host, the page itself; `www.` ignored when comparing hosts; `None` when absent
  - `rank_emails`: own domain before gmail; mailto before text; home before contact page; duplicate
    keeps best evidence; 25 hits → 20

**Checkpoint**: `uv run pytest tests/test_emails.py` green.

## Phase 3: User Story 1 — Collect contact emails during the audit (P1) 🎯 MVP

**Goal**: `friction audit` stores ranked addresses with evidence, replacing them on each run.

**Independent Test**: audit a seeded lead against the two fixtures and check the stored rows, then
re-run and check nothing duplicates.

- [x] T005 [US1] In `src/friction/audit/service.py`:
  - `AuditOutcome` gains `emails: list[EmailHit] = field(default_factory=list)`
  - `Auditor.audit`: when `snap.html` is set, `hits = extract_emails(snap.html, home)` with
    `home = snap.final_url or snap.requested_url`; `link = find_contact_link(...)`; if a link exists
    and robots allow it (`self.robots is None or self.robots.allowed(link)`), fetch it with
    `request_with_retry(self.client, "GET", link, pacer=self.pacer, max_attempts=2,
    sleep=self.sleep, follow_redirects=True)`; for a 2xx HTML response, decode up to `MAX_BYTES`
    (from `audit/fetch.py`, same decoding as `fetch_site`) and add `extract_emails(body,
    str(resp.url))`; otherwise or on `httpx.HTTPError` append note
    `contact page <link>: <reason>` (robots block → `blocked by robots.txt`). Then
    `outcome.emails = rank_emails(hits, company.website, home)`. Keep this in a helper
    `_collect_emails(snap, company) -> tuple[list[EmailHit], list[str]]`.
  - `run_audit`: after `sync_signals`, call `sync_emails(session, cid, audit.id, outcome.emails)`
    for every audited company (empty list clears stale rows).
- [x] T006 [US1] In `src/friction/cli.py` `audit`: add `emails=<n>` to the summary line using
  `count_run_emails` (contracts/cli.md).
- [x] T007 [US1] Tests in `tests/test_audit_emails.py` with a path-aware `MockTransport` fake
  (host → {path: fixture | status | exception}, robots per host, http→https redirect):
  - home + contact page → rows for info, a, b(gmail), bookings, owner, hello, owner@gmail with
    correct `method`, `source_url` and rank order (own domain first); `info` stored once with the
    home page as source
  - re-run with `--force` semantics (`force=True`) → same rows, no duplicates; change the home page
    fixture to one without addresses → rows removed
  - contact page 500 / connect error / disallowed by robots → home results kept, a note in
    `run.error`, `run.skipped == 0`, signals identical to a run without a contact link
  - no website, unreachable site, home blocked by robots → no rows
  - request count: at most one request beyond the existing audit requests per lead
  - existing `tests/test_audit_service.py` still passes unchanged

**Checkpoint**: US1 complete; `uv run pytest` green.

## Phase 4: User Story 2 — Dashboard section and prefill (P1)

**Goal**: the lead page shows found emails and prefills the recipient.

**Independent Test**: seed rows, open `/leads/{id}`, check the section and the `to` field value.

- [x] T008 [US2] In `src/friction/web/app.py` lead route: pass `emails=found_emails(db,
  company_id)` and set the prefill to `last_recipient(db, company_id) or (best.address if best
  else "")`. Keep the template variable name `last_recipient` or rename to `recipient_prefill`
  consistently.
- [x] T009 [US2] In `src/friction/web/templates/lead.html`: a "Contact emails" card after
  "Business" per contracts/http.md (table address/method/source; source linked only when
  `is web_url`; empty text `None found on the website. Run an audit to look again.`).
- [x] T010 [US2] Tests in `tests/test_web.py` (or `tests/test_web_send.py`): section lists rows in
  rank order with source links; a `javascript:` source is not rendered as a link; empty-state text;
  `to` prefilled with best email; with an earlier `OutreachMessage`, the last recipient wins; no
  rows → empty `to`.

**Checkpoint**: US2 complete; `uv run pytest` green.

## Phase 5: User Story 3 — CLI (P2)

**Goal**: `friction emails` and `friction send` without `--to`.

**Independent Test**: `CliRunner` against a seeded DB with a fake sender.

- [x] T011 [US3] In `src/friction/cli.py`: new `emails` command (`--company`, `--limit/-n` default
  50) printing a Rich table `company_id, name, address, method, source`, ordered by company then
  rank, with the empty message from contracts/cli.md.
- [x] T012 [US3] In `src/friction/cli.py` `send`: `to: str | None = None`; when `None`, look up
  `best_email`; none → `Not sent: No contact email found for this lead. Use --to.` exit 2; found →
  use its address and print `To address found on <source_url> (<method>).` before the message.
- [x] T013 [US3] Tests in `tests/test_cli.py`: `emails` lists rows; `--company` filters; empty
  message; `send` without `--to` and input `n` → shows the found address, nothing stored; with
  `--yes` → sent to it; no found email → exit 2; `--to` overrides the found email.

**Checkpoint**: US3 complete; `uv run pytest` green.

## Phase 6: Polish

- [x] T014 `README.md`: a "Phase 7 — contact emails" usage section (what is collected, the
  contact page and robots rules, filters, ranking, `friction emails`, `send` without `--to`,
  prefill order, `friction audit --force` for older leads); add `007-contact-emails` ✅ to the
  phases list; in the Phase 6 section, note that the recipient may be prefilled from found emails.
- [x] T015 Run `uv run pytest` (all green) and `uv run ruff check` if configured; run the
  quickstart CLI commands against an in-memory/seeded DB where possible.

## Dependencies

Setup (T001) → Foundational (T002–T004) → US1 (T005–T007) → US2 (T008–T010) → US3 (T011–T013)
→ Polish (T014–T015).

- US2 and US3 need only Foundational (`found_emails`, `best_email`) and could run before US1 with
  seeded rows. US3's T011/T012 and US1's T006 all edit `cli.py`, so they run in sequence.

## Parallel Examples

- T001 (fixtures) ‖ T002 (model).
- T004 (tests) can be written alongside T003 once the signatures are fixed.
- T009 (template) ‖ T011 (CLI `emails`).

## Implementation Strategy

The MVP is Phases 1–3: addresses are collected and stored with evidence. Then the dashboard, then
the CLI. Stop after each phase and run `uv run pytest`.

## Phase 7: Convergence

- [X] T016 In `src/friction/audit/service.py` `Auditor._fetch_page`, after the request, reject a contact page whose final URL (`resp.url`) is on another host than the home page (compare hosts without `www.`, as `audit/emails.py` `_host` does): return note `contact page <link>: redirected off-site (<host>)` and keep the home page results. For a same-site final URL, store `str(resp.url)` as the hits' `source_url` (T005 said `extract_emails(body, str(resp.url))`; the code uses the link) per FR-015, FR-002, Constitution I (partial)
- [X] T017 [P] Tests in `tests/test_audit_emails.py`: the contact link redirects to another domain → no addresses from that page are stored, the note is in `run.error`, home page rows are kept and signals don't change; the contact link redirects within the same site → rows use the final URL as `source_url` per FR-015, FR-005 (missing)
