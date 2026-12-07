---
description: "Task list for 003-conversion-dom"
---

# Tasks: Conversion DOM Audit

**Input**: Design documents from `/specs/003-conversion-dom/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli.md

**Tests**: Required by Constitution Principle V (offline, fixture-based; no browser launched).

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [X] T001 Add the `playwright` runtime dependency (`uv add playwright`) in `pyproject.toml`/`uv.lock`; add `FRICTION_DOM_TIMEOUT` (float seconds, default 20), `FRICTION_DOM_STALE_DAYS` (int, default 7) and `FRICTION_SCREENSHOT_DIR` (str, default `screenshots`) as `dom_timeout`, `dom_stale_days`, `screenshot_dir` in `src/friction/config.py`, plus commented entries in `.env.example`. `screenshots/` is already in `.gitignore`.

## Phase 2: Foundational

- [X] T002 Add the `DomAudit` table (`__tablename__ = "dom_audit"`) to `src/friction/models.py` per data-model.md: `company_id` FK indexed, `run_id` FK nullable, `basic_audit_id` FK → audit.id (required), `audited_at` UTC indexed, `requested_url` str, `final_url`/`http_status` nullable, `stack` "JSON list[str]; `[]` = unknown" (`sa_column=Column(JSON, nullable=False)`, default `[]`), `booking_provider` str nullable ("`generic` for a booking link/form; null = none"), `has_whatsapp` bool nullable ("null when the page was not checked"), `screenshot_path` and `error` nullable. Do not change the existing tables.
- [X] T003 Move `sync_signals` from `src/friction/audit/service.py` to the new `src/friction/audit/signals.py` with signature `sync_signals(session, company_id, audit_id, findings, *, owned: frozenset[str], unchecked: frozenset[str] = frozenset()) -> tuple[int, int]`. An existing signal is deleted only if `code in owned and code not in unchecked and not re-detected`; signals with codes outside `owned` are never touched. In `src/friction/audit/service.py`, rename `ALL_CODES` to `AUDIT_CODES` and call it with `owned=AUDIT_CODES, unchecked=outcome.unchecked` (R7).
- [X] T004 [P] `RenderedPage` dataclass (`requested_url, final_url, status, html, links: tuple[tuple[str, str], ...]` of (href, text), `frame_urls: tuple[str, ...]`, `screenshot_path: str | None`), the `Renderer` Protocol (`render(url: str, screenshot_path: str) -> RenderedPage`), `RenderError(Exception)` (timeouts, bot challenge, browser errors) and `BrowserMissing(Exception)` in `src/friction/dom/render.py`, plus an empty `src/friction/dom/__init__.py`
- [X] T005 [P] `FakeRenderer` in `tests/fakes.py`: built from a `{url: str (fixture html) | Exception}` map. It records the calls, returns a `RenderedPage` whose `links` are extracted from the fixture HTML (anchors and `data-href`) and whose `frame_urls` are the `<iframe src>` values, and "writes" a screenshot by touching the given path. An optional `screenshot_fails=True` returns `screenshot_path=None`.

## Phase 3: User Story 1 - Detect missing online booking and WhatsApp (P1) 🎯 MVP

**Independent test**: The service renders fixtures through `FakeRenderer`, and only the bare page gets `no_online_booking` + `no_whatsapp`, each with evidence and a screenshot path.

- [X] T006 [P] [US1] Rendered-HTML fixtures in `tests/fixtures/`: `dom_booking_calendly.html` (Calendly iframe and WhatsApp link inside markup as injected after render), `dom_whatsapp_widget.html` (`wa.me` link in a floating widget `<div>`, plus a "Book an appointment" button link), `dom_booking_form.html` (form with `input type="date"`, no WhatsApp), `dom_bare.html` (tel link only: no booking, no WhatsApp), `dom_wordpress.html` (`/wp-content/` assets, generator meta WordPress), `dom_wix.html` (`static.wixstatic.com`)
- [X] T007 [US1] In `src/friction/dom/detectors.py`: `BOOKING_PROVIDERS` (name → URL substrings, per research R10), `booking_provider(page) -> str | None` (provider name from frame URLs, script srcs in html, and link hrefs; else `"generic"` for a link whose text or href matches the 002 `BOOKING_RE` or a `<form>` containing `input[type=date|time|datetime-local]`; else None), `has_whatsapp(page) -> bool` (002 `WHATSAPP_MARKERS` in link hrefs, `data-href` or frame URLs; plain text does not count), and detectors `no_online_booking(page, dom_audit_id)` → `Finding("no_online_booking", 6, {url, final_url, dom_audit_id, screenshot, checked})` and `no_whatsapp(page, dom_audit_id)` → `Finding("no_whatsapp", 5, {...})`, where `screenshot` = path or `"unavailable"`. Also `DOM_DETECTORS` and `DOM_CODES = frozenset({"no_online_booking", "no_whatsapp"})`. Reuse `Finding`, `BOOKING_RE` and `WHATSAPP_MARKERS` from `friction.audit.detectors`.
- [X] T008 [US1] Detector tests in `tests/test_dom_detectors.py`: each provider fixture resolves to the right provider name; a generic booking link or date-form gives `"generic"`; WhatsApp found in the widget fixture, not in bare; the bare page yields both findings with severities 6/5 and non-empty evidence; a missing screenshot gives `"unavailable"`; a plain-text WhatsApp number does not count.
- [X] T009 [US1] `PlaywrightRenderer` in `src/friction/dom/playwright_renderer.py` (the only module importing playwright, imported lazily inside `__enter__`): a context manager launches headless Chromium once (on "Executable doesn't exist" raise `BrowserMissing`). `render()` opens a new context (`user_agent=friction.net.USER_AGENT`, viewport 390×844, device_scale_factor 2, `accept_downloads=False`), calls `goto(url, wait_until="domcontentloaded", timeout=T)`, then a best-effort `wait_for_load_state("networkidle")` capped at `min(5 s, remaining)`. It collects `page.content()`, the links via a `page.evaluate` script that walks open shadow roots (`a[href]` and `[data-href]` → (href, text)) and `[f.url for f in page.frames]`, takes a viewport screenshot (on failure `screenshot_path=None`) and closes the context. A navigation timeout or Playwright error raises `RenderError`, and a challenge page (R5 markers) raises `RenderError("bot challenge")`. Do not unit-test this module (R2).
- [X] T010 [US1] In `src/friction/dom/service.py`: `DomOutcome` (page or None, findings, stack, provider, whatsapp, error, `unchecked`); `DomAuditor(renderer, robots, pacer, screenshot_dir, clock=utcnow)` with `check(company, basic_audit) -> DomOutcome`. Target URL = `basic_audit.final_url or basic_audit.requested_url`. Robots disallowed → error `"blocked by robots.txt"`, `unchecked=DOM_CODES`. `RenderError` → error message, `unchecked=DOM_CODES`. Otherwise render to `<screenshot_dir>/<company_id>-<UTC %Y%m%d%H%M%S>.png` (create the directory) and run the detectors. Also `select_dom_companies(session, *, limit, company_id=None, force=False, stale_days=7) -> list[tuple[Company, Audit]]` (latest `audit` row per company with `http_status` not null and `< 400`; website set; not `CLOSED_PERMANENTLY`; without `force`, exclude companies with a `dom_audit` within `stale_days`; order `review_count` desc, id) and `run_dom_audit(engine, auditor, *, limit=10, company_id=None, force=False, stale_days=7) -> Run`, mirroring `run_audit`: `Run(stage="dom-audit")`, a `DomAudit` row per company, flush to get its id for evidence, `sync_signals(..., audit_id=basic_audit.id, owned=DOM_CODES, unchecked=...)`, one commit per company. An error outcome counts as `skipped` with a note, and unexpected exceptions are isolated per company.
- [X] T011 [US1] Service tests in `tests/test_dom_service.py` (tmp SQLite, `FakeRenderer`, `httpx.MockTransport` robots allowing everything): the bare company gets both signals with `dom_audit_id` and a screenshot path in evidence, and `signal.audit_id` = the basic audit id; the Calendly company gets none and its `DomAudit.booking_provider == "Calendly"`, `has_whatsapp` True; a `Run` with stage `dom-audit` has the right counts.

## Phase 4: User Story 2 - Re-run safely, politely, without disturbing other signals (P1)

**Independent test**: Two forced DOM runs plus a basic re-audit leave no duplicates, prune the fixed DOM signal, and keep the other stage's signals.

- [X] T012 [US2] Extend `tests/test_dom_service.py`: re-run with `--force` keeps exactly one signal per code with updated evidence; swapping the fixture to one with a booking widget removes `no_online_booking`; companies with a latest basic audit that has status ≥ 400, a null status (robots-blocked or unreachable), no website, no basic audit, or `CLOSED_PERMANENTLY` are not rendered (assert `FakeRenderer` calls); a recent DOM audit is skipped without force; robots disallow (MockTransport robots `Disallow: /`) keeps existing DOM signals and writes a `DomAudit` with an error; `RenderError` for one company keeps its signals, counts it as skipped, still checks the next company, and the run status is `success`; a failed screenshot still stores signals with `"unavailable"`.
- [X] T013 [P] [US2] `tests/test_signal_ownership.py`: seed a company with 002 signals and DOM signals. Running the 002 `run_audit` (forced, MockTransport site) leaves the DOM signals intact, and running `run_dom_audit` (forced) leaves the 002 signals intact. Also unit-test `sync_signals` directly: codes outside `owned` are never deleted or updated.

## Phase 5: User Story 3 - Stack and conversion results (P2)

**Independent test**: After a DOM run over the WordPress and Wix fixtures, `dom-audits` shows the platform and booking/WhatsApp results.

- [X] T014 [US3] `detect_stack(page) -> list[str]` in `src/friction/dom/detectors.py`, using the R10 marker table (WordPress, Wix, Squarespace, Shopify, Webflow, Joomla, Drupal, GoDaddy Website Builder, Google Sites); it returns a sorted, de-duplicated list (or `[]`). Store it in `DomAudit.stack` from `DomAuditor` in `src/friction/dom/service.py`. It is never a signal.
- [X] T015 [US3] Stack tests in `tests/test_dom_detectors.py` (WordPress, Wix, unknown → `[]`), and a service assertion in `tests/test_dom_service.py` that `DomAudit.stack == ["WordPress"]` and no stack signal exists.
- [X] T016 [US3] CLI in `src/friction/cli.py` per contracts/cli.md: `dom-audit` (`-n` default 10 min 1, `--company`, `--force`, `--timeout` default `settings.dom_timeout`) builds a `_make_renderer(timeout)` factory (a module-level function so tests can monkeypatch it). On `BrowserMissing`, before any Run is created, it prints `Chromium is not installed. Run: uv run playwright install chromium` to stderr and exits 1. Then it runs `run_dom_audit` and prints `Run #<id>: checked=<n> signals=<n> new=<n> skipped=<n>`, the "Nothing to check…" message and notes. `dom-audits` (`--company`, `-n` default 20) prints a table (id, company id, name, time, final URL, stack or `-`, booking or `-`, WhatsApp `yes`/`no`/`?`, error), newest first.
- [X] T017 [US3] CLI tests in `tests/test_cli.py` (monkeypatch `friction.cli._make_renderer` with `FakeRenderer`, plus the robots MockTransport client factory as the existing audit tests do): `dom-audit` prints the summary line and exits 0; `BrowserMissing` exits 1 with the hint and creates no `run` row; `dom-audits` lists the stack and booking; `signals --code no_whatsapp` shows the new code.

## Phase 6: Polish

- [X] T018 Update README.md: a Phase 3 usage section (`uv run playwright install chromium`, `dom-audit`, `dom-audits`, the new signal codes and severities, the new env vars), and mark `003-conversion-dom` ✅. Run `uv run pytest` (all green, no browser launched) and the quickstart smoke run with `-n 3` if Chromium is installed.

## Dependencies

Setup → Foundational (T002–T005) → US1 (T006–T011) → US2 (T012–T013, verifies US1 and the T003 ownership change) → US3 (T014–T017) → Polish.
In US1, T007 must precede T008 and T010, and T010 must precede T011. T009 depends only on T004.

## Parallel Opportunities

- T004 and T005 (different files) after T002/T003.
- In US1: T006 (fixtures) alongside T007; T009 (Playwright glue) alongside T007/T008.
- In US2: T013 alongside T012.

## Implementation Strategy

MVP = Phases 1–3: `run_dom_audit` produces booking and WhatsApp signals with evidence. US2 hardens idempotency and the cross-stage ownership fix (T003 lands in Foundational because US1 already depends on it). US3 adds the stack metadata and the user-facing commands. Stop after each phase and run `uv run pytest`.
