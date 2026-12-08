# Implementation Plan: Contact Email Extraction

**Branch**: `007-contact-emails` | **Date**: 2026-12-07 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/007-contact-emails/spec.md`

## Summary

`friction audit` also collects the public contact emails a lead's website shows, with evidence.

- A pure module `audit/emails.py` extracts addresses from `mailto:` links and visible text, normalises
  and filters them, picks one same-site contact page link, and ranks the results (R1–R4).
- `Auditor.audit` fetches that one contact page with the existing polite helpers (robots.txt, pacer,
  retries, generic User-Agent). A failure there only adds a note (R5).
- `run_audit` replaces the lead's `contact_email` rows after every audit, so re-runs never duplicate
  and stale addresses go away (R6). Signals and scores are untouched.
- The dashboard lead page lists the addresses and prefills the recipient (last used address first,
  then the best found one). `friction send` falls back to the best found address when `--to` is
  omitted, and `friction emails` lists them (R7).

## Technical Context

**Language/Version**: Python ≥3.12, uv

**Primary Dependencies**: Existing ones only (httpx, SQLModel, Typer, FastAPI + Jinja). `html.parser`,
`re` and `urllib.parse` are in the standard library.

**Storage**: The same SQLite file. One new table, `contact_email`, created by `init_db`.

**Testing**: pytest. Pure extraction tests over HTML fixtures. Audit tests through
`httpx.MockTransport` with a path-aware fake web. Dashboard via `TestClient`, CLI via `CliRunner`.
No live sites.

**Target Platform**: Local CLI + browser (Windows/macOS/Linux)

**Project Type**: Single project (`src/` layout).

**Performance Goals**: At most one extra page request per audited lead (SC-004), with the same pacer
interval as the rest of the audit.

**Constraints**: robots.txt for the contact page. Only same-site pages. At most 20 addresses per lead.
Extraction never changes signals or scores.

**Scale/Scope**: One user, tens to hundreds of leads per run.

## Constitution Check (v1.1.0)

| Principle | Status | How |
|---|---|---|
| I. Official sources & polite access | PASS | Only public pages of the business's own site. The one extra page goes through `RobotsChecker`, the shared `Pacer` and `request_with_retry` with the generic User-Agent. |
| II. Detector-per-signal with evidence | PASS | Emails are not signals. Each stored address still carries evidence (page URL and method). No signal changes. |
| III. Idempotent pipeline, SQLite | PASS | Unique (company, address). Each audit replaces the lead's rows in its own transaction. Counted in the existing `audit` run. |
| IV. Human in the loop | PASS | Found addresses only prefill. Every send still needs the Phase 6 confirmation. Stored data is public business contact details from the website, which Principle IV permits. |
| V. Offline fixture tests | PASS | HTML fixtures and `MockTransport`. No live calls. |
| VI. Simplicity | PASS | One pure module, one table, no new dependency, no new stage. |
| Security constraints | PASS | No new secrets. Source URLs are rendered as links only when they are http(s) (`is_web_url`). |

Post-design re-check: PASS.

## Project Structure

### Documentation (this feature)

```text
specs/007-contact-emails/
├── plan.md  research.md  data-model.md  quickstart.md  tasks.md (next step)
├── contracts/cli.md  contracts/http.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/friction/
├── models.py              # + ContactEmail
├── audit/
│   ├── emails.py          # NEW: EmailHit, extract_emails, normalize_email, find_contact_link,
│   │                      #      rank_emails, sync_emails, found_emails, best_email,
│   │                      #      count_run_emails
│   └── service.py         # AuditOutcome.emails; Auditor fetches the contact page; run_audit syncs
├── web/app.py             # lead route: emails list, recipient prefill fallback
├── web/templates/lead.html# + "Contact emails" section
└── cli.py                 # + `emails`; `send --to` optional with best-email fallback
tests/
├── fixtures/site_emails.html, site_contact_page.html
├── test_emails.py         # extraction, filters, contact link, ranking, cap
├── test_audit_emails.py   # audit wiring with a path-aware fake web
├── test_web.py / test_web_send.py   # section + prefill
└── test_cli.py            # emails listing, send fallback
```

**Structure Decision**: Extraction lives in the `audit` package because the audit already holds the
fetched home page HTML (spec Assumptions). Read helpers sit in the same module, so the web app and
CLI import from one place. The module does not import from `outreach/`, to keep the audit free of
mail code; it has its own address regex.

## Complexity Tracking

No violations.
