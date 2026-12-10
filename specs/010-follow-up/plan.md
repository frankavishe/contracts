# Implementation Plan: Follow-up

**Branch**: `010-follow-up` | **Date**: 2026-12-10 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/010-follow-up/spec.md`

## Summary

The user sees which contacted leads went quiet and sends one confirmed, threaded follow-up per
lead.

- A new module `outreach/follow_up.py` holds every rule: `follow_up_state()` (due or why not, R1,
  R2), `due_follow_ups()`, `prepare_follow_up()` (checks, then builds the exact message) and
  `send_follow_up()` (re-checks under the outreach lock, sends, records, R6).
- It reuses the phase 6 pieces in `outreach/service.py`: `_LOCK`, `compose_body`,
  `validate_subject`, `cap_reached`, `sender_line`, `SendRefused`. `build_message()` gains
  optional `in_reply_to` / `references` (R3).
- `OutreachMessage` gains `kind` and `parent_id`; `LeadReview` gains `follow_up_draft`. `init_db`
  adds them to existing databases (R4).
- `scoring/drafts.py` gains `follow_up_draft()`; `review/service.py` gains
  `save_follow_up_draft()` and `lead_follow_up_draft()` (R5).
- Settings `FRICTION_FOLLOW_UP_DAYS` and `FRICTION_MAX_FOLLOW_UPS` (R7).
- Dashboard: `/follow-ups`, a "Follow-up" section on the lead page, a confirm page and two guarded
  POSTs. CLI: `friction follow-ups` and `friction follow-up`.
- The constitution is amended to v1.2.0 (MINOR) to allow this path.

## Technical Context

**Language/Version**: Python ≥3.12, uv

**Primary Dependencies**: Existing ones only (SQLModel, Typer, FastAPI + Jinja). Standard library
`email`.

**Storage**: The same SQLite file. Three new columns, added when missing.

**Testing**: pytest with the seeded `engine` fixture, `FakeSender`, `TestClient`, `CliRunner`.
Times are controlled by writing `sent_at` / `received_at` directly. No network.

**Target Platform**: Local CLI + browser

**Project Type**: Single project (`src/` layout)

**Constraints**: One lead, one confirmed message at a time. Nothing runs on a schedule. Lead
status is not changed by a follow-up.

**Scale/Scope**: One user, tens of contacted leads.

## Constitution Check (v1.2.0 after the MINOR amendment below)

| Principle | Status | How |
|---|---|---|
| I. Official sources & polite access | PASS | No new data sources. |
| II. Detector-per-signal with evidence | PASS | Not a signal. The generated draft only uses stored signals and the stored send date. |
| III. Idempotent pipeline, SQLite | PASS | Each attempt is one `follow_up` run with counts and error. A repeated confirm is refused (the lead is no longer due). |
| IV. Human in the loop | AMEND (MINOR) | v1.1.1 allows sends only to `to_contact` leads. v1.2.0 adds one more allowed case: a confirmed follow-up to a `contacted` lead with no reply, opt-out or bounce since its first message, within the per-lead limit, not suppressed, within the daily cap. Still one lead, one message, shown in full, confirmed, recorded, with sender identity and opt-out line. No bulk, scheduled or automatic sends. |
| V. Offline fixture tests | PASS | `FakeSender` only. |
| VI. Simplicity | PASS | One module, three columns, no dependency, reuse of the phase 6 path. |

Post-design re-check: PASS once the amendment is made.

## Project Structure

### Documentation (this feature)

```text
specs/010-follow-up/
├── spec.md  plan.md  research.md  data-model.md  quickstart.md  tasks.md
├── contracts/cli.md  contracts/http.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/friction/
├── config.py                    # + FRICTION_FOLLOW_UP_DAYS, FRICTION_MAX_FOLLOW_UPS
├── db.py                        # late columns: outreach_message.kind/parent_id, lead_review.follow_up_draft
├── models.py                    # the three columns
├── outreach/service.py          # build_message(in_reply_to=, references=)
├── outreach/follow_up.py        # NEW: state, due list, prepare, send
├── review/service.py            # save_follow_up_draft, lead_follow_up_draft
├── scoring/drafts.py            # follow_up_draft
├── cli.py                       # follow-ups, follow-up
└── web/
    ├── app.py                   # /follow-ups, lead context, /leads/{id}/follow-up[-draft]
    └── templates/               # follow_ups.html, follow_up_confirm.html; base.html nav; lead.html section
tests/
├── test_follow_up.py            # NEW: due rule and send path
├── test_web_follow_up.py        # NEW
├── test_drafts.py  test_db.py  test_cli.py  test_inbox.py   # additions
```

**Structure Decision**: Same single project. Follow-up logic lives next to the phase 6 send path
so that both share one lock and one set of checks.

## Complexity Tracking

None.
