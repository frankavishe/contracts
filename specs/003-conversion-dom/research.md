# Research: Conversion DOM Audit

## R1. Browser engine and API
- **Decision**: Playwright for Python, **sync API**, headless Chromium. The browser launches once
  per run, and each site gets a fresh browser context (no shared cookies or storage).
- **Rationale**: The constitution names Playwright for DOM checks. The rest of the codebase is
  synchronous (httpx.Client, Typer), and sites are visited one at a time (FR-004), so async gives
  no benefit.
- **Alternatives**: Selenium (heavier, needs a separate driver). requests-html/pyppeteer
  (unmaintained). Async Playwright (unneeded concurrency, and a split code style).

## R2. Keeping tests offline: a thin renderer interface
- **Decision**: A `Renderer` protocol with `render(url) -> RenderedPage`, implemented by
  `PlaywrightRenderer` (the only module that imports playwright, lazily). Tests use a
  `FakeRenderer` that maps URLs to fixture HTML or to errors. Detectors are pure functions on
  `RenderedPage`.
- **Rationale**: Principle V forbids live browsers and sites in tests. A single seam keeps the
  untested surface to about 60 lines of glue, which the quickstart smoke run covers by hand.
- **Alternatives**: Driving Playwright against `page.set_content()` in tests. That still needs the
  browser binaries in CI, so it was rejected.

## R3. What "rendered page" contains
- **Decision**: `RenderedPage(requested_url, final_url, status, html, links, frame_urls,
  screenshot_path, error)`. `html` = `page.content()` after load. `links` = `(href, text)` for every `a[href]`
  and `[data-href]` element, gathered by a small `page.evaluate` script that also walks
  **open shadow roots**, because floating WhatsApp and chat widgets often live there.
  `frame_urls` = `page.frames` URLs, because booking widgets are usually iframes.
- **Rationale**: `page.content()` misses shadow DOM and cross-origin frame contents. Frame URLs and
  the shadow-root link sweep cover the common widget patterns without reading other origins'
  content.

## R4. Load strategy and timeout
- **Decision**: `goto(url, wait_until="domcontentloaded", timeout=T)`, then a best-effort
  `wait_for_load_state("networkidle")` capped at `min(5 s, remaining T)`, ignoring that timeout.
  `T` comes from `FRICTION_DOM_TIMEOUT`, default 20 s. Failing to reach domcontentloaded is an
  error for that company.
- **Rationale**: Widgets inject after DOMContentLoaded. Many sites never reach network idle
  (analytics, chat polling), which is the "endless loading" edge case.

## R5. Politeness and challenges
- **Decision**: Check robots.txt with the existing `RobotsChecker` (httpx) before `goto`. Set the
  browser context user agent to `friction.net.USER_AGENT`. Use the existing `Pacer` between sites.
  Block downloads. A challenge page (title or content markers such as "Just a moment",
  `cf-challenge`, `g-recaptcha` on an otherwise empty page) becomes an error ("bot challenge"),
  with no retry.
- **Rationale**: Principle I requires a generic UA, robots, pacing and no evasion. A generic UA may
  get some sites to serve challenges. That is acceptable, and it is recorded as an error, not
  worked around.

## R6. Screenshots
- **Decision**: One viewport screenshot (mobile viewport 390×844, deviceScaleFactor 2) per visited
  page, saved as `<FRICTION_SCREENSHOT_DIR>/<company_id>-<UTC yyyymmddHHMMSS>.png`. The default
  directory is `screenshots/`, which is already in `.gitignore`. A failed screenshot leaves
  `screenshot_path=None`, and evidence records `"screenshot": "unavailable"`.
- **Rationale**: Leads in the target market browse mostly on mobile, and the pitch is about mobile
  conversion. A viewport-only (not full-page) shot keeps the files small.

## R7. Signal ownership between stages (the cross-stage pruning bug)
- **Decision**: Generalise `sync_signals(session, company_id, audit_id, findings, *, owned,
  unchecked)`. It deletes an existing signal only if its code is in `owned` and not in
  `unchecked`. The 002 audit passes `owned=AUDIT_CODES` (its 7 codes). The DOM stage passes
  `owned=DOM_CODES` (`no_online_booking`, `no_whatsapp`).
- **Rationale**: Today the 002 sync deletes every code it did not detect, which would wipe
  conversion signals on each basic re-audit (FR-008, SC-002). Ownership by code set needs no schema
  change.
- **Alternatives**: A `stage` column on `signal`. That needs an `ALTER TABLE` on existing databases
  and duplicates information the code already holds.

## R8. Where conversion audits live, and how signals link to them
- **Decision**: A new table `dom_audit` (created by `create_all`, so there is no migration). DOM
  signals set `signal.audit_id` to the company's **qualifying basic audit** (the latest `audit` row,
  which proves the site was reachable) and carry `dom_audit_id` in their evidence.
- **Rationale**: `signal.audit_id` is a NOT NULL FK to `audit`. Making it polymorphic or nullable
  needs a table rebuild in SQLite. Evidence already has to name its source (Principle II), so
  `dom_audit_id` there keeps full traceability with zero changes to existing tables.
- **Alternatives**: Storing DOM audits in `audit` with a `stage` column. That needs an ALTER, and
  it would break the 002 staleness query, which counts any `audit` row as a recent audit.

## R9. Eligibility query
- **Decision**: A company is eligible when it is not `CLOSED_PERMANENTLY`, it has a website, and
  its **latest** `audit` row has `http_status` not null and `< 400`. Robots-blocked and
  unreachable audits store `http_status` = null or ≥ 400, so they are excluded. Staleness uses
  `dom_audit.audited_at` within `FRICTION_DOM_STALE_DAYS` (default 7), unless `--force`. Order is
  `review_count` descending, then id, the same as 002.

## R10. Detection rules
- **Booking providers** (host or URL substring in frame URLs, script `src` and link hrefs):
  Calendly `calendly.com`; SimplyBook.me `simplybook.`; Setmore `setmore.com`; Acuity
  `acuityscheduling.com`, `as.me/`; Fresha `fresha.com`; Square Appointments
  `squareup.com/appointments`, `square.site/book`; Booksy `booksy.com`. The provider name is
  recorded.
- **Generic booking path**: a link or button whose visible text or href matches the existing 002
  `BOOKING_RE` (`book|booking|appointment|schedule|reserv|miadi`), or a `<form>` containing
  `input[type=date|time|datetime-local]`.
- **WhatsApp**: any rendered link, frame URL or `data-href` containing the 002
  `WHATSAPP_MARKERS` (`wa.me/`, `api.whatsapp.com`, `whatsapp.com/send`). Plain-text numbers do not
  count.
- **Stack** (metadata only; several may match): WordPress (`/wp-content/`, `/wp-includes/`,
  generator "WordPress"); Wix (`static.wixstatic.com`, `wix.com` generator); Squarespace
  (`static1.squarespace.com`, `squarespace`); Shopify (`cdn.shopify.com`, `Shopify.theme`);
  Webflow (`data-wf-site`); Joomla (generator "Joomla"); Drupal (`/sites/default/files`,
  generator "Drupal"); GoDaddy Website Builder (`img1.wsimg.com`); Google Sites
  (`sites.google.com`).
- **Rationale**: Fixed, readable lists (Principle VI) that reuse 002's regex and markers, so both
  stages agree on what counts as booking and WhatsApp.

## R11. Dependency and setup
- **Decision**: Add `playwright` as a runtime dependency. Installing the browser binary is a manual
  step: `uv run playwright install chromium`. If it is missing, launch raises "Executable doesn't
  exist". The command catches this before creating a Run, prints the install command and exits 1.
