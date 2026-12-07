# Implementation Plan: Manual Outreach Sending

**Branch**: `006-outreach` | **Date**: 2026-12-07 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/006-outreach/spec.md`

## Summary

Let the user send one reviewed email for one lead, from the dashboard or the CLI.

- The lead page gets a Send section: a recipient and an editable subject. A side-effect-free
  preview (`GET /leads/{id}/send`) shows the exact message with a digest. `POST /leads/{id}/send`
  rebuilds the message, checks the digest and every rule, and then sends it (R3).
- Sending uses stdlib `smtplib` behind a small `Sender` protocol, so tests use a fake (R1).
- Each confirmed attempt is stored as an `OutreachMessage` plus a `send` run (R8). Success moves
  the lead to `contacted`.
- A new `replied` status with "Mark replied" (R10).
- A per-day cap (default 20) and a "send again" guard, both under a process lock (R4, R5).
- SMTP settings come from `.env`, and the password is never shown, logged or stored (R2).
- `friction send` offers the same flow in the terminal.

## Technical Context

**Language/Version**: Python ≥3.12, uv

**Primary Dependencies**: Existing ones only. `smtplib`, `ssl` and `email` are in the standard
library.

**Storage**: The same SQLite file. One new table, `outreach_message`. `LeadReview` gains a status
value but no schema change.

**Testing**: pytest with tmp-file SQLite, `TestClient(create_app(engine, settings, sender=Fake))`,
and the Typer `CliRunner` with `_make_sender` monkeypatched. No sockets.

**Target Platform**: Local browser + CLI (Windows/macOS/Linux)

**Project Type**: Single project (`src/` layout).

**Performance Goals**: A send takes as long as one SMTP round-trip, with a 30 s timeout. Pages
still load in under 1 s.

**Constraints**: One message per confirmation. No bulk sends and no scheduler. The Origin guard on
every POST. No line breaks in headers. Certificates are verified for TLS.

**Scale/Scope**: One user, at most a few dozen sends per day.

## Constitution Check (v1.1.0)

| Principle | Status | How |
|---|---|---|
| I. Official sources & polite access | PASS | The only new outbound connection is to the user's own mail server, and only on an explicit confirm. No new scraping. |
| II. Detector-per-signal with evidence | PASS | The body is the evidence-based draft (generated or edited by the user). The drafts are unchanged. |
| III. Idempotent pipeline, SQLite | PASS | Each attempt is one `OutreachMessage` and one `send` run. The duplicate guard stops repeats. Rescoring ignores the table. |
| IV. Human in the loop (amended) | PASS | One lead, one human confirm of the exact message (digest-checked), and only from status `to_contact`. No bulk, schedule or automation. Every attempt is recorded. The sender identity and the opt-out line are always appended. |
| V. Offline fixture tests | PASS | `Sender` is injected, and the tests use a fake. No live SMTP. |
| VI. Simplicity | PASS | Stdlib only. One `outreach/` package. One new protocol, needed for test injection. |
| Security constraints | PASS | `SMTP_*` come from env/.env. The password is a `SecretStr` and is scrubbed from errors. |

Post-design re-check: PASS.

## Project Structure

### Documentation (this feature)

```text
specs/006-outreach/
├── plan.md  research.md  data-model.md  quickstart.md  tasks.md (next step)
├── contracts/http.md  contracts/cli.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/friction/
├── config.py              # + SMTP_* settings, FRICTION_SEND_DAILY_CAP
├── models.py              # + OutreachMessage
├── review/service.py      # + "replied" in STATUSES, set_status(), lead_draft()
├── outreach/
│   ├── __init__.py
│   ├── sender.py          # Sender protocol, SmtpSender, smtp_problems(), scrub()
│   └── service.py         # SendRefused, default_subject, compose_body, build_message, digest,
│                          # prepare() (all checks → Preview), send_outreach() (lock, send, record),
│                          # history(), last_recipient(), sent_today(), mark_replied()
├── web/app.py             # + sender injection; GET/POST /leads/{id}/send; POST /leads/{id}/replied
├── web/templates/         # lead.html (send section, history, mark replied), send_confirm.html,
│                          # send_error.html
└── cli.py                 # + send; dashboard text
tests/
├── test_outreach.py       # service rules, composition, digest, cap, again, failure, scrub
├── test_web_send.py       # routes, Origin guard, preview has no side effects, redirects
├── test_review_service.py # + replied, set_status, lead_draft
└── test_cli.py            # + send (confirm yes/no, --yes, refusals, failure exit code)
```

**Structure Decision**: `outreach/` holds all sending rules, so the web routes and the CLI stay thin
and share one checked path (`prepare` → `send_outreach`). `lead_draft()` moves into
`review/service.py` so that the page, the preview and the send use one draft function (R9).

## Complexity Tracking

No violations.
