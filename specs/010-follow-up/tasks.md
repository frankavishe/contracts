---
description: "Task list for 010-follow-up"
---

# Tasks: Follow-up

**Input**: Design documents from `/specs/010-follow-up/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli.md, contracts/http.md

**Tests**: Required by Constitution Principle V. They run offline with the seeded SQLite DB
(`engine` fixture), `FakeSender` / `smtp_settings` from `tests/fakes.py`, `TestClient` and
`CliRunner`. No test opens a socket.

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [X] T001 Amend `.specify/memory/constitution.md` to v1.2.0 (Principle IV: confirmed follow-up
  to a `contacted` lead) with a Sync Impact Report.
- [X] T002 [P] Add `follow_up_days` (`FRICTION_FOLLOW_UP_DAYS`, ≥1, default 5) and
  `max_follow_ups` (`FRICTION_MAX_FOLLOW_UPS`, ≥0, default 1) to `src/friction/config.py`, and
  both to `.env.example`.

## Phase 2: Foundational

- [X] T003 Add `OutreachMessage.kind` (default `initial`), `OutreachMessage.parent_id` and
  `LeadReview.follow_up_draft` in `src/friction/models.py`; add them to `_LATE_COLUMNS` in
  `src/friction/db.py`.
- [X] T004 [P] Test in `tests/test_db.py`: an old database without the three columns gains them,
  existing rows read as `kind = "initial"`.
- [X] T005 `build_message(..., in_reply_to=None, references=None)` in
  `src/friction/outreach/service.py`; test the headers in `tests/test_follow_up.py`.

## Phase 3: User Story 1 — Due list (P1) 🎯 MVP

- [X] T006 [US1] `FollowUpState`, `follow_up_state()` and `due_follow_ups()` in
  `src/friction/outreach/follow_up.py` (data-model "Derived" order of reasons; R1, R2).
- [X] T007 [US1] Tests in `tests/test_follow_up.py`: due after N days, not before; reply /
  opt-out / bounce after the anchor block; auto-reply and soft bounce do not; a reply before a
  "send again" anchor does not block; limit reached; limit 0; suppressed recipient; closed lead;
  status not contacted; nothing sent; due list ordered oldest first.
- [X] T008 [US1] `GET /follow-ups` + `follow_ups.html` + nav link; test in
  `tests/test_web_follow_up.py`.
- [X] T009 [US1] `friction follow-ups`; test in `tests/test_cli.py`.

## Phase 4: User Story 2 — Confirmed threaded send (P1)

- [X] T010 [US2] `follow_up_subject()`, `prepare_follow_up()` (FollowUpPreview with digest over
  recipient, subject, body and parent id) and `send_follow_up()` (lock, re-check, `follow_up`
  run, `kind="follow_up"`, `parent_id`, Message-ID stored, status unchanged).
- [X] T011 [US2] Tests: headers and `Re:` subject (no double `Re:`; 200-char cut; no IDs → no
  threading headers); body = draft + signature + opt-out; digest mismatch refused; second confirm
  refused; failed send recorded and lead still due; cap counts follow-ups; status stays
  contacted; not-due refused with nothing stored.
- [X] T012 [US2] Lead page "Follow-up" section, `GET /leads/{id}/follow-up`
  (`follow_up_confirm.html`), `POST /leads/{id}/follow-up`; history marks follow-ups. Tests:
  confirm page, send, cross-origin refused, not-due refused.
- [X] T013 [US2] `tests/test_inbox.py`: a reply threaded to a follow-up's Message-ID matches the
  lead and makes it not due.

## Phase 5: User Story 3 — Follow-up draft (P2)

- [X] T014 [US3] `follow_up_draft()` in `src/friction/scoring/drafts.py`;
  `save_follow_up_draft()` / `lead_follow_up_draft()` in `src/friction/review/service.py`; tests
  in `tests/test_drafts.py` and `tests/test_follow_up.py`.
- [X] T015 [US3] `POST /leads/{id}/follow-up-draft`; test save, restore and that the first-message
  draft is unchanged.

## Phase 6: User Story 4 — CLI send (P3)

- [X] T016 [US4] `friction follow-up --company ID [--subject S] [--yes]`; tests: declined,
  yes, not due exit 2, failure exit 1.

## Phase 7: Polish

- [X] T017 README: follow-up flow and settings.
- [X] T018 `uv run pytest` and `uv run ruff check` pass.
