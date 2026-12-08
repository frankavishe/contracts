---
description: "Task list for 008-suppression-list"
---

# Tasks: Suppression List

**Input**: Design documents from `/specs/008-suppression-list/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli.md, contracts/http.md

**Tests**: Required by Constitution Principle V. They run offline with a seeded SQLite DB
(`engine` fixture in `tests/conftest.py`), `FakeSender` / `smtp_settings` from `tests/fakes.py`,
`TestClient` and `CliRunner`.

## Format: `[ID] [P?] [Story] Description`

No setup phase: no new dependency and no fixtures are needed.

## Phase 2: Foundational

- [ ] T001 Add `Suppression` (`__tablename__ = "suppression"`) to `src/friction/models.py` per
  data-model.md:
  - `id` int PK
  - `value` str, `unique=True`, `index=True` "Normalised address or bare domain, lowercase"
  - `kind` str "`address` or `domain`"
  - `reason` str "`opt_out`, `bounce` or `manual`"
  - `note` `str | None` "≤500 characters, trimmed; empty → None"
  - `company_id` `int | None` FK `company.id` "The lead it was recorded from, if any"
  - `added_at` UTC `utcnow`
- [ ] T002 Create `src/friction/outreach/suppression.py` (imports `models` and
  `audit.emails.found_emails` only; never `outreach/service.py`, research R1):
  - `REASONS = ("opt_out", "bounce", "manual")`, `MAX_NOTE = 500`, `SHARED_DOMAINS` (gmail.com,
    googlemail.com, yahoo.com, outlook.com, hotmail.com, live.com, icloud.com)
  - `normalize_value(raw) -> tuple[str, str]` per research R2, with its exact `ValueError` messages
    (`www.` prefix; `://` or `/`; anything else invalid)
  - `_candidates(address) -> list[str]`: the address, its domain and each parent domain with ≥2
    labels (`a@mail.spa.co.tz` → address, `mail.spa.co.tz`, `spa.co.tz`, `co.tz`)
  - `find_suppression(session, address) -> Suppression | None`: one `value IN (…)` query; address
    entry wins, then the most specific domain; an address that fails `normalize_value` → `None`
  - `suppression_map(session, addresses) -> dict[str, Suppression]` keyed by the given address
    lowercased, one query for all candidates (research R3)
  - `add_suppression(session, raw, reason, note=None, company_id=None) -> tuple[Suppression, bool]`:
    `ValueError` for an unknown reason, a note over `MAX_NOTE` after trimming, or an unknown
    `company_id`; an existing value is returned unchanged with `False`; commits
  - `remove_suppression(session, raw) -> bool` (invalid value → `False`),
    `remove_by_id(session, entry_id) -> Suppression | None` (returns the deleted row's data),
    `list_suppressions(session, limit=200)` newest first (`added_at` desc, `id` desc)
  - `domain_warning(entry) -> str | None` per research R8 (`None` for addresses)
  - `best_sendable_email(session, company_id) -> ContactEmail | None` and
    `recipient_prefill(session, company_id) -> str` per research R5; the last recipient is read with
    its own `select(OutreachMessage.recipient)` ordered like `outreach.service.history`
- [ ] T003 [P] Tests in `tests/test_suppression.py`:
  - normalising: `" Info@Clinic.CO.tz "` → address lowercase; `mailto:a@x.com?subject=Hi` → `a@x.com`;
    `Spa.Co.Tz` → domain; `www.spa.co.tz`, `https://spa.co.tz`, `spa.co.tz/contact`, `spa`,
    `a b.com`, `""` refused with the R2 messages
  - matching: exact address in any case; domain covers `bookings@spa.co.tz` and
    `hello@mail.spa.co.tz`; `owner@notspa.co.tz` not matched; address entry is not a domain entry
    (`other@clinic.co.tz` not matched); when both match, the address entry is returned;
    `suppression_map` over several addresses
  - add: created then `(same, False)` on a second add with another reason (row unchanged); unknown
    reason, 501-char note, unknown company → `ValueError`, nothing stored; blank note → `None`
  - remove by value and by id; unknown → `False` / `None`; list newest first
  - `domain_warning`: `None` for address, plain text for `spa.co.tz`, shared-service text for
    `gmail.com`
  - `best_sendable_email` skips suppressed ranks; `recipient_prefill`: last recipient → best
    sendable → `""`, a suppressed last recipient is skipped

**Checkpoint**: `uv run pytest tests/test_suppression.py` green.

## Phase 3: User Story 1 — Never email a suppressed address (P1) 🎯 MVP

**Goal**: every send path refuses a suppressed recipient; nothing is sent or stored.

**Independent Test**: seed entries for `info@clinic.co.tz` and `spa.co.tz`; sends to them (and to a
subdomain) are refused from `prepare`, `send_outreach`, the dashboard and the CLI; `other@clinic.co.tz`
still sends.

- [ ] T004 [US1] In `src/friction/outreach/service.py` `prepare()`: right after
  `to = validate_recipient(to)`, `entry = find_suppression(session, to)`; when found raise
  `SendRefused(f"{to} is on the suppression list ({entry.kind} {entry.value}, {entry.reason}, "
  f"added {entry.added_at:%Y-%m-%d}).", 409)`. No other check changes order (research R4).
- [ ] T005 [P] [US1] Tests in `tests/test_outreach.py`: `prepare` refuses an address entry (any
  case), a domain entry and a subdomain, with 409 and the message; a `prepare` preview, then the
  address is suppressed, then `send_outreach(..., expected_digest=preview.digest)` raises,
  `FakeSender.sent` is empty, no `OutreachMessage` and no `send` `Run` exist, the lead stays
  `to_contact`; an unrelated address still sends.
- [ ] T006 [P] [US1] Tests in `tests/test_web_send.py`: `GET /leads/{id}/send?to=<suppressed>` and
  the `POST` with a digest from an earlier preview both return 409 with the suppression message and
  send nothing.
- [ ] T007 [P] [US1] Tests in `tests/test_cli.py`: `friction send --company ID --to <suppressed>
  --yes` exits 2 with `Not sent: … is on the suppression list …`; nothing sent or stored.

**Checkpoint**: US1 complete; `uv run pytest` green.

## Phase 4: User Story 2 — Manage the list from the dashboard (P1)

**Goal**: flags and one-step suppress on the lead page; a list page to add and remove entries;
the prefill skips suppressed addresses.

**Independent Test**: seed a lead with two found emails and an earlier sent message; suppress the
last recipient from the lead page; check the list page, the flag, the prefill; remove the entry.

- [ ] T008 [US2] In `src/friction/web/app.py`, per contracts/http.md:
  - lead route: `recipient_prefill=recipient_prefill(db, company_id)`,
    `last_recipient=last_recipient(db, company_id)`,
    `suppressed=suppression_map(db, [e.address for e in emails] + ([last] if last else []))`
  - `POST /leads/{company_id}/suppress` (guarded; form `address`, `reason="opt_out"`, `note=""`):
    unknown lead → `not_found`; `ValueError` → `HTTPException(400, str(exc))`; else 303 to
    `/leads/{company_id}`
  - `GET /suppressions` (optional `added`, `exists`, `removed` query values; for `added`, look up the
    entry and pass `domain_warning`), rendering `suppressions.html` with `entries`, a
    `{company_id: Company}` map for lead links, and `error=None`
  - `POST /suppressions` (guarded; `value`, `reason="opt_out"`, `note=""`, no lead): `ValueError` →
    the list page with `error`, status 400; else 303 to `/suppressions?added=<value>` or
    `?exists=<value>` (url-encoded)
  - `POST /suppressions/{entry_id}/delete` (guarded): unknown → `not_found`; else 303 to
    `/suppressions?removed=<value>`
- [ ] T009 [P] [US2] In `src/friction/web/templates/lead.html`: a last column in the "Contact
  emails" table — `suppressed (<reason>)` when `e.address in suppressed`, otherwise an inline form
  `POST /leads/{{ company.id }}/suppress` (hidden `address`, `reason` select with `opt_out` selected,
  `note` input `maxlength="500"`, "Suppress" button); in "Message history" a `Last recipient:` line
  with the same badge or form when `last_recipient` is set.
- [ ] T010 [P] [US2] Create `src/friction/web/templates/suppressions.html` (extends `base.html`):
  flash messages per contracts/http.md, error notice, add form, table (value, type, reason, note,
  lead link `/leads/{id}` with the company name or `—`, added UTC, "Remove" form), empty text
  `The suppression list is empty.`; add a `Suppression list` nav link to `/suppressions` in
  `src/friction/web/templates/base.html`.
- [ ] T011 [US2] Tests in `tests/test_web_suppress.py` (reuse `make_client`, `lead`, `SAME`/`EVIL`
  helpers from `tests/test_web_send.py` / `tests/test_web.py`):
  - lead page shows a Suppress form for unsuppressed found emails and the last recipient, and
    `suppressed (opt_out)` for suppressed ones
  - posting the lead-page form stores the entry with `company_id`, reason and note, 303 to the lead
  - prefill: suppressed last recipient → best unsuppressed found email; all suppressed → empty;
    removing the entry restores the earlier prefill
  - list page: rows newest first with the lead link, empty text; add address → `added` flash; add
    domain → warning; add `gmail.com` → shared-service warning; add again → `exists` flash and row
    unchanged; invalid value → 400 with the message, nothing stored; remove → `removed` flash and row
    gone; unknown entry id / unknown lead → 404
  - every new POST with a cross-origin `Origin` → 403, nothing stored
  - lead status and score are unchanged by adding and removing entries

**Checkpoint**: US2 complete; `uv run pytest` green.

## Phase 5: User Story 3 — Manage the list from the command line (P2)

**Goal**: `friction suppress add|list|remove`; `emails` flags; `send` default skips suppressed.

**Independent Test**: `CliRunner` against a seeded DB with the fake sender.

- [ ] T012 [US3] In `src/friction/cli.py`: `suppress_app = typer.Typer(help=…)` registered with
  `app.add_typer(suppress_app, name="suppress")`; commands `add VALUE [--reason manual] [--note]
  [--company]`, `list [--limit/-n 200]`, `remove VALUE` with the exact output and exit codes in
  contracts/cli.md (print user text with `markup=False`).
- [ ] T013 [US3] In `src/friction/cli.py`: `emails` gains a `suppressed` column (the entry's reason
  or empty, via `suppression_map`); `send` without `--to` uses `best_sendable_email`, and when found
  emails exist but all are suppressed prints `Not sent: Every contact email found for this lead is
  suppressed. Use --to.` and exits 2.
- [ ] T014 [US3] Tests in `tests/test_cli.py`: add address with reason/note/company; add domain
  prints the warning; add twice → "Already suppressed", exit 0, unchanged; invalid value / reason /
  unknown company → exit 2, nothing stored; list table and empty message; remove and unknown remove
  (exit 2); `emails` shows the reason in `suppressed`; `send` without `--to` picks the unsuppressed
  found email, and exits 2 with the all-suppressed message when every found email is suppressed.

**Checkpoint**: US3 complete; `uv run pytest` green.

## Phase 6: Polish

- [ ] T015 `README.md`: a "Phase 8 — suppression list" section (what it blocks, domain and
  subdomain matching, no `www.`/URLs, the lead-page Suppress form and `/suppressions` page,
  `friction suppress add|list|remove`, the `emails` column and `send` default, "rejected" does not
  suppress, removal deletes); add `008-suppression-list` ✅ to the phases list; in the Phase 6 and 7
  sections note that suppressed recipients are refused and skipped in the prefill.
- [ ] T016 Run `uv run pytest` (all green) and `uv run ruff check`; run the quickstart CLI commands
  against a temporary DB (`FRICTION_DB` pointed at a temp file).

## Dependencies

Foundational (T001–T003) → US1 (T004–T007) → US2 (T008–T011) → US3 (T012–T014) → Polish
(T015–T016).

- US2 and US3 need only Foundational and could run before US1 with seeded rows.
- T007, T012, T013 and T014 touch `cli.py` / `test_cli.py`, so they run in sequence.

## Parallel Examples

- T003 (tests) alongside T002 once the signatures are fixed.
- T005 ‖ T006 ‖ T007 after T004.
- T009 (lead template) ‖ T010 (list template) while T008 is written.

## Implementation Strategy

The MVP is Phases 2–3: entries can be stored and every send refuses them. Then the dashboard, then
the CLI. Stop after each phase and run `uv run pytest`.
