# Feature Specification: Website Audit

**Feature Branch**: `002-audit`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "Phase 2 of the Friction-Spotting Lead Scraper: audit. For each stored
company, check its public website and record measurable friction signals, each with a stable code,
a severity of 1-10 and stored evidence. Detectors: no_website, site_unreachable, ssl_invalid,
no_https_redirect, slow_mobile (PageSpeed, skipped with a warning without a key),
no_mobile_viewport, no_contact_or_booking. Honour robots.txt. Rate-limited, no headless browser.
Idempotent re-audits. Companies audited within 7 days are skipped unless forced; permanently closed
companies are skipped. Each audit run is recorded; one company's error does not fail the run.
CLI: audit, signals, and a signals count in leads. Tests offline with fixtures."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Audit leads and record friction signals (Priority: P1)

As a freelance developer, I run one command after discovery. For each stored business, it checks
the public website (or the lack of one) and records every measurable problem it finds as a signal.
Each signal has a stable code, a severity from 1 to 10 and the evidence behind it.

**Why this priority**: Signals are the whole point of the tool. Outreach is only credible when it
names a specific, verifiable problem.

**Independent Test**: With a few stored businesses (one without a website, one with a slow site with
no viewport tag, one healthy site), run the audit and confirm that the expected signals, and only
those, are stored with evidence.

**Acceptance Scenarios**:

1. **Given** a business with no website on its listing, **When** the audit runs, **Then** a
   `no_website` signal (severity 9) is stored with its map link as evidence, and no website is
   contacted.
2. **Given** a website that does not respond or answers with an error status (400 or above),
   **When** the audit runs, **Then** a `site_unreachable` signal (severity 8) is stored with the URL
   and the status or error, and no other website checks are recorded for it.
3. **Given** a website whose secure connection fails because of a certificate problem, **When** the
   audit runs, **Then** an `ssl_invalid` signal (severity 7) is stored with the URL and the error.
4. **Given** a website whose plain-http address does not end on a secure address, **When** the
   audit runs, **Then** a `no_https_redirect` signal (severity 4) is stored with both addresses.
5. **Given** a speed-test key is configured and the mobile speed test reports a performance score
   below 50 or a largest-content load time above 4 seconds, **When** the audit runs, **Then** a
   `slow_mobile` signal (severity 6–8, worse results scoring higher) is stored with the score, the
   load time and a report link.
6. **Given** a home page with no mobile viewport declaration, **When** the audit runs, **Then** a
   `no_mobile_viewport` signal (severity 5) is stored with the URL.
7. **Given** a home page with no phone link, email link, WhatsApp link, form, or booking or
   appointment link, **When** the audit runs, **Then** a `no_contact_or_booking` signal
   (severity 5) is stored with the URL and the patterns that were checked.
8. **Given** a healthy, fast, mobile-ready site with contact options, **When** the audit runs,
   **Then** no signals are stored for it.

---

### User Story 2 - Re-audit safely and politely (Priority: P1)

As the user, I can run the audit repeatedly (daily, or after a failure). It does not create
duplicate signals, it removes signals whose problem has been fixed, it does not re-check businesses
it checked recently, and it respects each site's crawling rules.

**Why this priority**: The tool runs on a schedule. Stale or duplicated signals would make outreach
claims wrong. Impolite crawling would break Constitution Principle I.

**Independent Test**: Audit the same businesses twice with `--force`, changing one site in between,
and confirm that the signal count does not grow and that the fixed problem's signal is gone.

**Acceptance Scenarios**:

1. **Given** a business already audited, **When** it is re-audited and the same problem is still
   found, **Then** exactly one signal per problem code exists for that business, with updated
   evidence.
2. **Given** a problem that was found before is now fixed, **When** the business is re-audited,
   **Then** that signal is removed.
3. **Given** a business audited less than 7 days ago, **When** the audit runs without `--force`,
   **Then** that business is skipped. With `--force`, it is audited again.
4. **Given** a business marked permanently closed, **When** the audit runs, **Then** it is not
   audited.
5. **Given** a site whose crawling rules disallow fetching its home page, **When** the audit runs,
   **Then** the home page is not fetched and no page-content signals are recorded for it.
6. **Given** checking one business fails unexpectedly, **When** the audit runs, **Then** the other
   businesses are still audited, the failure is counted as skipped with its message recorded, and
   the run finishes as successful.

---

### User Story 3 - Review signals (Priority: P2)

As the user, I can list stored signals (optionally for one business or one code) and see how many
signals each lead has in the lead list.

**Why this priority**: It lets the user check the evidence before the scoring and outreach phases,
but the audit is useful without it.

**Independent Test**: After an audit, list signals and leads, and confirm the expected rows and
counts appear.

**Acceptance Scenarios**:

1. **Given** stored signals, **When** the user lists signals, **Then** a table shows the business,
   code, severity and an evidence summary, highest severity first.
2. **Given** a business ID or a signal code filter, **When** the user lists signals, **Then** only
   matching signals are shown.
3. **Given** stored signals, **When** the user lists leads, **Then** each lead shows its number of
   signals.

---

### Edge Cases

- No speed-test key is configured: the audit warns once, skips the `slow_mobile` check and still
  succeeds. `--no-pagespeed` skips it on purpose, without a warning.
- The speed test fails for one site (error or quota): that site gets no `slow_mobile` signal, the
  failure is noted in the run's error message, and the rest of the audit continues.
- A site's crawling-rules file is missing (not found): fetching is allowed. If the rules file
  itself is forbidden (401/403), fetching is treated as disallowed.
- The stored website has no scheme (e.g. `example.co.tz`): it is treated as `https://`.
- The site redirects to another domain: the final address is recorded as evidence, and content
  checks run on the final page.
- A very large home page: only the first part (e.g. 1 MB) is read for content checks.
- No businesses need auditing (all recent or closed): the run succeeds with 0 audited and shows a
  friendly message.
- The site serves a non-HTML response (e.g. a PDF): content checks are skipped for it.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST audit stored businesses, optionally limited to a maximum count
  (default 20) or to one business ID.
- **FR-002**: Every signal MUST have a stable code, a severity from 1 to 10 and non-empty
  evidence. A signal without evidence MUST NOT be stored.
- **FR-003**: The system MUST implement the seven detectors listed in User Story 1, each one
  separately, with the codes, conditions and severities given there.
- **FR-004**: The system MUST store at most one signal per business per code. On a re-audit it MUST
  update signals that are still detected and remove signals that are no longer detected.
- **FR-005**: The system MUST record each audit of a business: time, requested address, final
  address, response status and any error.
- **FR-006**: The system MUST record each audit run as a pipeline run (stage "audit") with start and
  end times, counts (audited, signals found, skipped), status and error notes.
- **FR-007**: The system MUST skip businesses audited within the last 7 days (configurable) unless
  the user forces a re-audit, and MUST skip permanently closed businesses.
- **FR-008**: The system MUST honour each site's crawling rules (robots.txt) before fetching pages,
  MUST pace requests and retry transient errors with backoff, and MUST use a generic,
  non-personal client identifier.
- **FR-009**: The mobile speed check MUST use an official speed-test service. Its key MUST come from
  local configuration or the environment and MUST NOT be printed or stored.
- **FR-010**: An error while auditing one business MUST NOT stop the run or mark it as failed.
- **FR-011**: The system MUST print a summary after the audit (audited / signals / skipped).
- **FR-012**: Users MUST be able to list signals, filtered by business and/or code, with a limit.
- **FR-013**: The lead list MUST show each business's number of signals.

### Key Entities

- **Audit**: One check of one business's website. Attributes: business, run, time, requested
  address, final address, response status, error.
- **Signal**: One detected friction problem for a business. Attributes: business, the audit that
  last detected it, code, severity, evidence, detection time. At most one per business and code.
- **Run** (existing): One execution of a pipeline stage, here with stage "audit".

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Auditing 20 stored businesses completes in under 5 minutes with the speed test
  enabled, on a normal connection.
- **SC-002**: Re-auditing the same businesses creates 0 duplicate signals.
- **SC-003**: 100% of stored signals have non-empty evidence that names the address or measured
  value behind the claim.
- **SC-004**: For a set of reference sites with known problems, each detector reports its problem
  with no false positives on a healthy reference site.
- **SC-005**: The user can go from discovered leads to a reviewed list of signals with two commands
  (audit, then signals).

## Assumptions

- Only the home page (the listing's website address) is checked in this phase. Multi-page crawling
  and checks that need a headless browser (JavaScript-rendered booking widgets, screenshots) are
  deferred to a later phase.
- The official speed-test service is Google PageSpeed Insights (mobile strategy). It may be used
  without a key at low volume, but this tool requires a key for reliability and skips the check
  without one.
- Severities are fixed per detector in this phase (except the scaled `slow_mobile`). Combining
  signals into a lead score belongs to the next phase.
- Contact detection only looks at links and forms on the home page. A phone number printed as plain
  text does not count as a contact option.
- Storage stays local and single-user. The existing business records are not changed by the audit.
