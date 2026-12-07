# Implementation Plan: Conversion DOM Audit

**Branch**: `003-conversion-dom` | **Date**: 2026-12-07 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/003-conversion-dom/spec.md`

## Summary

Add a third pipeline stage. `friction dom-audit` selects companies whose latest basic audit
reached the home page and that have no conversion audit within 7 days. It checks robots.txt with
the existing `RobotsChecker`, then renders each home page through a `Renderer` interface whose
real implementation is headless Chromium via Playwright (sync API). The renderer returns the
rendered HTML, the links (including open shadow roots), the frame URLs and a mobile screenshot.
Pure detectors produce `no_online_booking` (6) and `no_whatsapp` (5), and a stack detector records
platforms as metadata. Each check is stored in a new `dom_audit` table. Signals are synced with a
generalised `sync_signals` that prunes only the codes a stage owns; this also fixes 002 so it stops
deleting DOM signals. A `run` row with `stage="dom-audit"` records the counts. `friction
dom-audits` lists the results.

## Technical Context

**Language/Version**: Python ≥3.12, uv

**Primary Dependencies**: Existing ones (httpx, SQLModel, Typer/rich, pydantic-settings) plus
**playwright** (new runtime dependency). Chromium is installed with
`uv run playwright install chromium`.

**Storage**: The same SQLite file. One new table, `dom_audit`. Existing tables are unchanged (R8).

**Testing**: pytest with a `FakeRenderer`, rendered-HTML fixtures, `httpx.MockTransport` for
robots.txt and tmp-file SQLite. No browser is launched in tests.

**Target Platform**: Local CLI (Windows/macOS/Linux, where Playwright supports Chromium)

**Project Type**: Single-project CLI (`src/` layout)

**Performance Goals**: 10 companies in under 5 minutes (SC-001). A render takes about 3–20 s, and
the browser launch about 1–2 s once per run.

**Constraints**: One site at a time, paced by `FRICTION_MIN_INTERVAL`. A 20 s page timeout. robots
is honoured, the UA is generic, and there are no form submissions or challenge evasion. Tests are
offline.

**Scale/Scope**: Tens of companies per run. The default limit is 10.

## Constitution Check

| Principle | Status | How |
|---|---|---|
| I. Official sources & polite access | PASS | It visits only the business's own public home page (with no logins or form submissions), checks robots.txt first, uses the generic UA, is paced and runs one site at a time. Challenge pages are recorded as errors, never bypassed (R5). |
| II. Detector-per-signal with evidence | PASS | `no_online_booking` and `no_whatsapp` are separate functions with fixed codes and severities, using the existing `Finding` (it rejects empty evidence). Evidence holds the URL, the screenshot path and `dom_audit_id`. Stack is metadata, not a signal. |
| III. Idempotent pipeline | PASS | Signals stay unique on `(company_id, code)`. Each stage prunes only its owned codes (R7). Every check is a `dom_audit` row, and every run is a `run` row. |
| IV. Human in the loop | PASS | There is no outreach. Screenshots are local and disposable. |
| V. Offline fixture tests | PASS | The renderer seam (R2) keeps Playwright out of tests. Detectors have positive and negative tests, and the service has error tests. |
| VI. Simplicity | PASS | One new module group and one new table. The renderer interface exists because tests need a second implementation (the fake), which is the concrete second use. |

Post-design re-check: PASS.

## Project Structure

### Documentation (this feature)

```text
specs/003-conversion-dom/
├── plan.md  research.md  data-model.md  quickstart.md  tasks.md
├── contracts/cli.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/friction/
├── config.py              # + dom_timeout, dom_stale_days, screenshot_dir
├── models.py              # + DomAudit
├── audit/
│   ├── signals.py         # NEW: sync_signals(..., owned, unchecked), moved out of service.py
│   ├── service.py         # 002: uses signals.sync_signals with owned=AUDIT_CODES
│   └── detectors.py       # unchanged; BOOKING_RE / WHATSAPP_MARKERS reused
├── dom/
│   ├── __init__.py
│   ├── render.py          # RenderedPage, Renderer protocol, RenderError, BrowserMissing
│   ├── playwright_renderer.py  # PlaywrightRenderer (the only playwright import, lazy)
│   ├── detectors.py       # booking_provider(), has_whatsapp(), detect_stack(),
│   │                      # no_online_booking, no_whatsapp, DOM_DETECTORS
│   └── service.py         # DomAuditor, select_dom_companies(), run_dom_audit()
└── cli.py                 # + dom-audit, dom-audits
tests/
├── fixtures/dom_booking_calendly.html, dom_whatsapp_widget.html, dom_bare.html,
│   dom_booking_form.html, dom_wordpress.html, dom_wix.html
├── fakes.py               # FakeRenderer
├── test_dom_detectors.py  test_dom_service.py
├── test_signal_ownership.py   # 002 ⇄ 003 do not prune each other
└── test_cli.py            # + dom-audit (fake renderer, browser-missing), dom-audits
```

**Structure Decision**: A `dom/` package beside `audit/`, with the same client/detector/service
split. `sync_signals` moves to `audit/signals.py` so both stages share it without `dom` importing
002's service.

## Complexity Tracking

No violations.
