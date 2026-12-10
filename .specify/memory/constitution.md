<!--
Sync Impact Report
- Version change: 1.1.1 → 1.2.0 (MINOR: Principle IV allows one more confirmed send case)
- Modified principles: IV. Human in the Loop — a human-confirmed follow-up to a `contacted` lead
  (feature 010-follow-up), with no reply/opt-out/bounce since its first message, within a
  per-lead limit, not suppressed and within the daily cap
- Added sections: none
- Removed sections: none
- Templates: none require changes
- Deferred TODOs: none
-->
# Friction-Spotting Lead Scraper Constitution

## Core Principles

### I. Official Sources & Polite Access
- Lead data MUST come from official APIs (Google Places API, Google PageSpeed Insights API)
  wherever one exists. Direct fetching is limited to public pages of a business's own website.
- The tool MUST NOT access content behind logins, paywalls, or CAPTCHAs, and MUST NOT
  circumvent bot protections.
- All outbound requests MUST be rate-limited (configurable, conservative defaults), retried with
  backoff on 429/5xx, and sent with a generic, non-personal User-Agent.
- Direct website fetches MUST honour robots.txt.

Rationale: keeps the tool lawful, within API terms, and sustainable to run daily.

### II. Detector-per-Signal with Evidence
- Every friction signal (e.g. no website, invalid SSL, slow mobile load, missing booking flow)
  MUST be implemented as its own detector with a stable `code`, a numeric `severity/score`, and
  stored `evidence` (URL, measured value, HTTP status, screenshot path, etc.).
- A signal without evidence MUST NOT be stored. Outreach claims MUST be traceable to evidence.

Rationale: outreach is only credible when every claim is specific and verifiable.

### III. Idempotent Pipeline, SQLite as Source of Truth
- The pipeline is staged: discover → audit → score → export. Each stage MUST be runnable on its
  own and re-runnable without creating duplicates (upsert on natural keys such as `place_id`).
- All state lives in a single SQLite database; exports (CSV/Markdown) are derived and disposable.
- Every stage run MUST be recorded (start, end, counts, errors) for auditability.

### IV. Human in the Loop
- The tool MUST NOT send emails, WhatsApp messages, or any outreach automatically, in bulk, or
  on a schedule. It produces ranked leads and draft messages for a human to review and
  personalise.
- The tool MAY send a single email for a single lead only when all of these hold: a human
  clicks Send on that lead, the lead's review status is `to_contact`, and the human has been
  shown the exact message (recipient, subject, body) and confirmed it.
- The tool MAY also send a single follow-up for a single lead whose review status is
  `contacted`, only when all of these hold: a human clicks the follow-up action on that lead and
  confirms after seeing the exact message; no reply, opt-out or bounce has been recorded since
  the lead's first message of that conversation; the per-lead follow-up limit is not reached;
  the recipient is not suppressed; and the daily send cap is not reached.
- Every send attempt, successful or failed, MUST be recorded (recipient, subject, body, time,
  outcome, error) and recorded as a pipeline run.
- Every message MUST identify the sender (name and address) and include an opt-out line.
- Personal data stored is limited to public business contact details from the listing/website
  and the recipient address the human enters.

Rationale: a human stays accountable for every message; records make each send auditable.

### V. Offline, Fixture-Based Testing
- Tests MUST use pytest and MUST NOT call live external APIs or websites. API clients are tested
  against recorded JSON/HTML fixtures and mocked transports (e.g. `httpx.MockTransport`).
- Every detector and API client MUST have unit tests covering positive, negative, and error cases.
- Live calls are reserved for manual smoke runs with an explicit small `--limit`.

### VI. Small Phases, Simplicity
- Work is delivered as small Spec Kit features (one per phase), each ending with a working CLI
  command. YAGNI: no abstraction is added before a second concrete use needs it.

## Technology & Security Constraints

- Python 3.12+ managed with `uv`; packaging via `pyproject.toml` with a `src/friction/` layout.
- Core libraries: httpx (HTTP), SQLModel/SQLite (storage), Typer (CLI), Playwright (headless
  DOM checks, later phases), FastAPI + Jinja (dashboard, later phase).
- Secrets (`GOOGLE_PLACES_API_KEY`, `PAGESPEED_API_KEY`, SMTP credentials `SMTP_*`, IMAP credentials
  `IMAP_*`) MUST be read from environment / `.env`
  only. `.env`, the SQLite database, and exports MUST be gitignored. Secrets MUST NOT be logged.

## Development Workflow

- Each phase follows `/speckit-specify` → (`/speckit-clarify`) → `/speckit-plan` →
  `/speckit-tasks` → `/speckit-implement` on its own feature branch.
- A phase is done only when `uv run pytest` passes and its CLI command runs end-to-end.
- The user reviews each phase before the next one starts; commits happen with user approval.

## Governance

This constitution supersedes other practices for this project. Amendments are made via
`/speckit-constitution`, with a semantic version bump (MAJOR: principle removal/redefinition,
MINOR: new principle/section, PATCH: wording). Every plan's Constitution Check MUST verify
compliance with Principles I–VI; any deviation MUST be justified in the plan's Complexity Tracking.

**Version**: 1.2.0 | **Ratified**: 2026-12-07 | **Last Amended**: 2026-12-10
