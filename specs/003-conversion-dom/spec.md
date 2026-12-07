# Feature Specification: Conversion DOM Audit

**Feature Branch**: `003-conversion-dom`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "Phase 3, conversion-dom: for leads that have a reachable website (from
002-audit), render the homepage in headless Playwright (Chromium) and detect conversion paths that
need JavaScript. New detectors, each with a stable code, a severity and evidence: no_online_booking
(no known booking widget such as Calendly, SimplyBook, Setmore, Acuity or Fresha, and no booking
form or link after render), no_whatsapp (no wa.me / api.whatsapp.com link or widget), plus stack
detection (CMS or builder such as WordPress, Wix, Squarespace, Shopify, recorded as
evidence/metadata, not as a friction signal). Honour robots.txt (reuse RobotsChecker), use a page
timeout, capture a screenshot path as evidence, and skip sites blocked or unreachable in 002.
Provide a CLI command (friction dom-audit or audit --dom) with stale-skip and --force, idempotent
signal sync, and Run bookkeeping. Tests stay offline: detectors are tested on rendered-HTML
fixtures, and the Playwright layer sits behind a thin interface that tests fake."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Detect missing online booking and WhatsApp on rendered pages (Priority: P1)

As a freelance developer, after the basic audit I run one more command. It opens each reachable
lead's home page the way a real browser would, so content added by scripts is included. It then
records whether the business offers online booking and a WhatsApp contact. A missing one becomes a
signal with evidence, including a screenshot of the page as it was seen.

**Why this priority**: "You have no online booking" and "customers can't reach you on WhatsApp" are
the strongest pitches for service businesses (clinics, salons). Many booking widgets and WhatsApp
buttons are added by scripts, which the static audit in 002 cannot see, so it can produce false
claims in both directions.

**Independent Test**: With stored businesses whose basic audit found a reachable site, feed rendered
pages from fixtures (one with a booking widget and a WhatsApp button that appear only after
scripts run, one with neither). Then confirm that only the second business gets `no_online_booking`
and `no_whatsapp` signals, each with evidence and a screenshot path.

**Acceptance Scenarios**:

1. **Given** a rendered home page that contains a known booking provider (as an embedded frame, a
   script or a link: Calendly, SimplyBook.me, Setmore, Acuity Scheduling, Fresha, Square
   Appointments, Booksy), **When** the conversion audit runs, **Then** no `no_online_booking` signal
   is stored, and the provider that was found is recorded on the audit.
2. **Given** a rendered home page with a link or button whose text or address suggests booking
   ("book", "appointment", "schedule", "reserve", "miadi"), or a form with a date or time field,
   **When** the conversion audit runs, **Then** no `no_online_booking` signal is stored.
3. **Given** a rendered home page with none of the above, **When** the conversion audit runs,
   **Then** a `no_online_booking` signal (severity 6) is stored. Its evidence holds the final
   address, the screenshot path and the list of providers and patterns that were checked.
4. **Given** a rendered home page with a WhatsApp link (`wa.me`, `api.whatsapp.com`,
   `whatsapp.com/send`) anywhere in the rendered page, including inside a floating chat widget,
   **When** the conversion audit runs, **Then** no `no_whatsapp` signal is stored.
5. **Given** a rendered home page with no WhatsApp link, **When** the conversion audit runs,
   **Then** a `no_whatsapp` signal (severity 5) is stored with the final address, the screenshot
   path and the patterns that were checked.
6. **Given** a booking widget or WhatsApp button that only appears after scripts run, **When** the
   conversion audit runs, **Then** it is detected (the static HTML alone would not show it).

---

### User Story 2 - Re-run safely, politely, and without disturbing other signals (Priority: P1)

As the user, I can run the conversion audit repeatedly. It only visits sites that the basic audit
found reachable and allowed. It skips sites it checked recently unless I force it. It never creates
duplicates. It only adds or removes its own signals, never the basic audit's, and the basic audit
never removes the conversion audit's signals either.

**Why this priority**: Both audits write signals for the same business. If one stage deleted the
other's signals, the lead data would be wrong after every run. Constitution Principles I and III
also require polite, idempotent stages.

**Independent Test**: Run the conversion audit twice with `--force`, changing one fixture in between
so that it gains a booking widget. Then run the basic audit. Confirm there are no duplicates, that
the fixed signal is gone, and that the basic audit's signals and the remaining conversion signals
all survive both stages.

**Acceptance Scenarios**:

1. **Given** a business re-checked with the same result, **When** the conversion audit runs again
   with `--force`, **Then** exactly one signal per conversion code exists, with updated evidence.
2. **Given** a business that has since added a booking widget, **When** it is re-checked, **Then**
   its `no_online_booking` signal is removed.
3. **Given** a business with signals from both audits, **When** either audit re-runs, **Then** only
   that audit's own signal codes are added, updated or removed.
4. **Given** a business whose most recent basic audit found it unreachable, found no website, or
   was blocked by its crawling rules, or a business never checked by the basic audit, **When** the
   conversion audit runs, **Then** that business is not visited.
5. **Given** a business checked by the conversion audit less than 7 days ago (configurable),
   **When** it runs without `--force`, **Then** that business is skipped. With `--force`, it is
   checked again.
6. **Given** a site whose crawling rules now disallow its home page, **When** the conversion audit
   runs, **Then** the page is not opened, and existing conversion signals for it are kept.
7. **Given** a page that does not finish loading within the page timeout (default 20 seconds), or a
   browser error for one business, **When** the conversion audit runs, **Then** no conversion
   signals are changed for that business, the problem is recorded on its audit, it counts as
   skipped, and the rest of the run continues and finishes as successful.

---

### User Story 3 - See each lead's site stack and conversion results (Priority: P2)

As the user, I can see which platform each lead's site is built on (for example WordPress, Wix,
Squarespace or Shopify) and which booking provider, if any, it uses. That way I can tailor the pitch
("your Wix site could take bookings with…").

**Why this priority**: It makes outreach more specific, but the signals in User Story 1 deliver
value without it.

**Independent Test**: After a conversion audit over fixtures built on known platforms, list the
results and confirm the detected platform and booking provider for each business.

**Acceptance Scenarios**:

1. **Given** a rendered page with clear platform markers (generator tag, asset hosts or
   platform-specific markup), **When** the conversion audit runs, **Then** the detected platform
   names are stored on that business's conversion audit and are not stored as signals.
2. **Given** a page with no recognisable platform, **When** the conversion audit runs, **Then** the
   stack is stored as empty (unknown), and no error is raised.
3. **Given** completed conversion audits, **When** the user lists them, **Then** a table shows the
   business, time, final address, detected platforms, booking provider found, WhatsApp found (yes
   or no) and any error, newest first, with a business filter and a limit.

---

### Edge Cases

- The browser engine is not installed: the command stops before visiting any site, prints how to
  install it, and exits with an error. No run is left marked as running.
- The page redirects to another domain: the final address is recorded, and checks run on the final
  page.
- A booking or WhatsApp link points to a different domain (e.g. a Calendly page): it counts as
  found, because it is a working conversion path.
- A cookie banner or pop-up covers the page: detection uses the page content, not what is visible,
  so the banner does not cause false signals. The screenshot may show the banner.
- A page that keeps loading (endless network activity): the page is checked once its main content
  has loaded or the timeout is reached, whichever comes first. A timeout before the main content
  loads is an error for that business (User Story 2, scenario 7).
- A screenshot cannot be saved: the signals are still stored, and their evidence notes that the
  screenshot is missing (evidence is never empty).
- A text-only WhatsApp phone number (no link): it does not count as a WhatsApp contact path, the same
  as plain-text phones in 002.
- No businesses are due: the run succeeds with 0 checked and shows a friendly message.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST provide a separate conversion-audit command, so that the basic audit
  stays fast and browser-free. It is limited to a maximum count (default 10) or one business ID,
  and supports `--force`.
- **FR-002**: The system MUST only visit businesses whose most recent basic audit reached the home
  page (response status below 400, not blocked by crawling rules) and that are not permanently
  closed.
- **FR-003**: The system MUST load each home page in a real browser engine with scripts enabled and
  a page timeout (default 20 seconds, configurable). It MUST NOT log in, fill in or submit forms,
  dismiss CAPTCHAs, or work around bot protection. If a page shows a challenge, the visit counts
  as an error for that business.
- **FR-004**: The system MUST check the site's crawling rules before each visit, with the same
  rules as the basic audit. It MUST pace visits (one site at a time) and identify itself with the
  same generic client identifier.
- **FR-005**: The system MUST implement `no_online_booking` (severity 6) and `no_whatsapp`
  (severity 5) as separate detectors, with the conditions in User Story 1. Each MUST store
  non-empty evidence.
- **FR-006**: The system MUST save one screenshot of each visited page to a local folder
  (gitignored) and include its path in the evidence of that visit's signals.
- **FR-007**: The system MUST detect the site's platform from the rendered page and store it with
  the conversion audit, not as a signal.
- **FR-008**: The system MUST store at most one signal per business per code. Each audit stage MUST
  add, update and remove only its own signal codes. The basic audit MUST be changed so that it no
  longer removes conversion-audit signals.
- **FR-009**: The system MUST record each conversion audit of a business: time, requested address,
  final address, detected platforms, booking provider found, WhatsApp found, screenshot path and
  any error.
- **FR-010**: The system MUST record each run as a pipeline run (stage "dom-audit") with start and
  end times, counts (checked, signals found, skipped), status and error notes. One business's error
  MUST NOT fail the run.
- **FR-011**: The system MUST print a summary after the run (checked / signals / skipped).
- **FR-012**: Users MUST be able to list conversion audits as in User Story 3. The existing signals
  list MUST also show the new codes.

### Key Entities

- **Conversion audit**: One rendered check of one business's home page. Attributes: business, run,
  time, requested address, final address, detected platforms (list), booking provider found (or
  none), WhatsApp found (yes or no), screenshot path, error.
- **Signal** (existing): Adds the codes `no_online_booking` and `no_whatsapp`. Each signal belongs to
  exactly one audit stage, which owns it.
- **Run** (existing): Gains the stage "dom-audit".

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Checking 10 reachable businesses completes in under 5 minutes on a normal connection.
- **SC-002**: Re-running the conversion audit, the basic audit, or both in any order creates 0
  duplicate signals and removes 0 signals that belong to the other stage.
- **SC-003**: 100% of conversion signals have non-empty evidence with the final address and the
  patterns checked. At least 95% also have a saved screenshot.
- **SC-004**: On reference pages where the booking widget or WhatsApp button is added only by
  scripts, the conversion audit reports no false "missing" signals, unlike a static check of the
  same pages.
- **SC-005**: The user can go from audited leads to reviewed conversion results with two commands
  (conversion audit, then a listing).

## Assumptions

- Only the home page is rendered. Following internal links (for example a separate "Contact" or
  "Book" page) is out of scope for this phase. A link to such a page counts as a booking path when
  its text or address suggests booking.
- The browser engine is a headless Chromium. Installing it is a one-time manual setup step and is
  documented.
- The booking-provider and platform lists are fixed lists, kept in code and easy to extend. They
  are not a complete market list.
- Severities are fixed in this phase. Combining signals into a lead score is phase 4.
- The 002 `no_contact_or_booking` signal stays as it is. The two stages may both report related
  problems, and phase 4 scoring decides how to weigh them.
- Screenshots are stored locally next to the database and are disposable, like exports.
- Tests never open a real browser or website. The browser step is replaced by a fake that returns
  fixture HTML.
