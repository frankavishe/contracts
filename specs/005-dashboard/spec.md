# Feature Specification: Lead Review Dashboard

**Feature Branch**: `005-dashboard`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "005-dashboard: a local review dashboard (localhost only) for the
friction lead scraper. Ranked lead list with filters (min score, signal code, review status); lead
detail page showing company info, every signal with its stored evidence, the DOM-audit screenshot
and stack/booking info, and the outreach draft; review status per lead (new / to_contact /
contacted / rejected) with a free-text note; editing the outreach draft per lead (blank resets to
the generated draft); a re-score button; downloading the ranked CSV from the dashboard, where the
export uses the edited draft, adds status and note columns and leaves out rejected leads. New CLI
command `friction dashboard [--host 127.0.0.1] [--port 8000]`. Nothing is ever sent (human in the
loop). Screenshots are served only from inside the screenshot dir; cross-origin POSTs are rejected."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Browse ranked leads and inspect the evidence (Priority: P1)

As a freelance developer, I start the dashboard with one command and open it in my browser. I see
my scored leads ranked best first. I can filter them by minimum score, by signal code and by review
status. When I open a lead I see the business's public details, every stored signal with its
evidence (URL, HTTP status, measured load time and so on), the home page screenshot from the
conversion audit, the detected site platform and booking provider, and the outreach draft.

**Why this priority**: Checking the evidence before contacting a business is the reason for a
review UI. A spreadsheet cannot show screenshots or the full evidence of each signal.

**Independent Test**: Start the dashboard on a database with seeded businesses, signals, scores
and a screenshot. Confirm that the list order matches the CLI ranking, that the filters narrow it,
and that a lead's page shows each signal's evidence values, the screenshot and the draft.

**Acceptance Scenarios**:

1. **Given** scored leads, **When** the user opens the dashboard, **Then** a table shows rank,
   name, category, score, signal codes and review status, in the same order as the `scores` command
   (score, then review count, then ID).
2. **Given** the list, **When** the user sets a minimum score, a signal code or a review status,
   **Then** only matching leads are shown, and the filters are kept in the page address so they
   can be bookmarked.
3. **Given** a lead, **When** the user opens its page, **Then** it shows name, category, address,
   phone, website, map link, rating, review count, score, each signal with code, severity, detection
   time and every evidence field, and the generated or edited outreach draft.
4. **Given** a lead with a conversion audit, **When** its page is shown, **Then** the screenshot,
   site platform, booking provider and WhatsApp status are shown. A lead with no screenshot shows
   a short "no screenshot" note instead.
5. **Given** an unknown lead ID, **When** the user opens its page, **Then** a "not found" page is
   shown.
6. **Given** signals that changed since the last scoring, **When** the user presses "Re-score",
   **Then** scores are recomputed (a recorded run) and the list is refreshed.

---

### User Story 2 - Record a review decision and a note per lead (Priority: P1)

As the user, I mark each lead as "to contact", "contacted" or "rejected" (new leads start as
"new") and write a short note, such as "owner on leave until March". The decision is saved and is
shown in the list, so I can work through my leads over several days without a spreadsheet.

**Why this priority**: Tracking which leads were handled is what turns a ranking into a working
pipeline. It also keeps me from contacting the same business twice.

**Independent Test**: Set a status and note on a seeded lead, reload, and confirm they are kept,
shown in the list and usable as a filter; rescore and confirm they are unchanged.

**Acceptance Scenarios**:

1. **Given** a lead with no review, **When** its page is shown, **Then** its status is "new" and the
   note is empty.
2. **Given** a lead, **When** the user saves a status and a note, **Then** both are stored, the
   page shows them, and the time of the change is stored.
3. **Given** reviewed leads, **When** scoring runs again, **Then** their status, note and edited
   draft are kept.
4. **Given** a status value outside the four allowed ones, **When** it is submitted, **Then** it is
   rejected and nothing is stored.

---

### User Story 3 - Edit the draft and download the reviewed CSV (Priority: P2)

As the user, I personalise a lead's outreach draft in the dashboard and save it. Clearing the
draft and saving brings back the generated one. When I am done, I download the ranked CSV from the
dashboard. It contains my edited drafts, a status and a note column, and leaves out the leads I
rejected. The `export` command gives the same result.

**Why this priority**: It completes the workflow inside the dashboard, but the CSV export from
phase 4 already works without it.

**Independent Test**: Edit the draft of one lead and reject another, download the CSV, and confirm
that the edited text is in the file, the rejected lead is not, and the status and note columns are
filled.

**Acceptance Scenarios**:

1. **Given** a lead, **When** the user saves an edited draft, **Then** the edited text is shown on
   its page and used in every export from then on.
2. **Given** an edited draft, **When** the user saves an empty draft, **Then** the generated draft
   is used again.
3. **Given** reviewed leads, **When** the user downloads the CSV, **Then** it is re-scored first,
   has the phase 4 columns plus `status` and `note`, uses edited drafts, leaves out rejected leads,
   and the download is recorded as an `export` run.
4. **Given** the `export` command, **When** it runs, **Then** its file follows the same rules as the
   download.

---

### Edge Cases

- No scored leads: the list shows a friendly "no scored leads" message with a hint to run the
  audits and press "Re-score".
- A stored screenshot path points outside the screenshot folder or the file is missing: no image is
  served ("not found").
- Business names, notes or drafts contain HTML or script text: it is shown as text, never run.
- A form is submitted from another website (cross-site request): it is refused and nothing changes.
- A lead with an edited draft whose signals later change: the edited draft is kept as written. The
  page shows the current generated draft next to it so the user can see what changed.
- A permanently closed business: it is not listed and has no detail page in the list, but its page
  still opens by ID with a "closed" note.
- A very long note or draft: it is stored as entered (up to 10,000 characters); longer input is
  refused.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST provide a `dashboard` command that serves the review UI on the local
  machine (host 127.0.0.1 and port 8000 by default, both configurable) until stopped.
- **FR-002**: The lead list MUST use the same ranking and minimum-score rule as the `scores`
  command, with optional filters for minimum score, signal code and review status.
- **FR-003**: The lead page MUST show the business details, every stored signal with all its
  evidence fields, the conversion-audit results and screenshot when present, the review status and
  note, and the outreach draft.
- **FR-004**: Users MUST be able to set one of the statuses `new`, `to_contact`, `contacted`,
  `rejected` and a free-text note per lead. The system MUST store at most one review per business.
- **FR-005**: Users MUST be able to save an edited draft per lead; saving an empty draft MUST
  restore the generated draft.
- **FR-006**: Rescoring MUST NOT change any review status, note or edited draft.
- **FR-007**: Users MUST be able to re-score from the dashboard; it MUST be recorded as a `score`
  run.
- **FR-008**: The CSV, whether downloaded or written by the `export` command, MUST add `status` and
  `note` columns after the phase 4 columns, MUST use the edited draft when there is one, and MUST
  leave out rejected leads. A download MUST be recorded as an `export` run.
- **FR-009**: The dashboard MUST NOT send any message, email or request to businesses and MUST make
  no network calls besides serving its own pages.
- **FR-010**: All stored text MUST be shown escaped. Screenshots MUST be served only from inside
  the configured screenshot folder. State-changing requests from another origin MUST be refused.

### Key Entities

- **Lead review**: The user's decision about one business. Attributes: business, status, note,
  edited draft (optional), last changed time. One per business, created on first save.
- **Lead score**, **Signal**, **Business**, **Conversion audit**, **Run** (existing): read by the
  dashboard. Run gains no new stages.
- **Export file** (existing): gains the `status` and `note` columns.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The lead list and a lead page each load in under 1 second for a database of 1,000
  businesses.
- **SC-002**: A user can review a lead (open it, check the evidence, set a status and note) in under
  1 minute without using the command line.
- **SC-003**: 100% of review decisions and edited drafts survive re-scoring, re-auditing and
  restarting the dashboard.
- **SC-004**: 0 rejected leads appear in a downloaded or exported CSV.
- **SC-005**: The dashboard performs 0 outbound requests during a review session.

## Assumptions

- The dashboard is for one user on their own machine. There are no accounts or logins; binding to
  the local address is the access control. Opening it to a network is the user's own choice.
- Pages are rendered on the server with plain forms; no client-side app or build step is needed.
- The dashboard does not run discovery or audits. Those stay command-line stages; only re-scoring,
  which is fast and offline, is offered in the UI.
- The download uses the same default limit (50) and minimum score (1) as the `export` command,
  adjustable on the list page.
- Leads with status `contacted` stay in the export (they may need a follow-up); only `rejected` is
  left out.
