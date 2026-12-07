# Feature Specification: Lead Discovery

**Feature Branch**: `001-discovery`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "Phase 1 of the Friction-Spotting Lead Scraper: discover target businesses
(first target: clinics in Dar es Salaam) from an official business-listings source, capture their
public contact and reputation details, and store them as leads so later phases can audit them."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Discover businesses by niche and location (Priority: P1)

As a freelance developer doing outbound prospecting, I run one command with a business category
(e.g. "clinic") and a location (e.g. "Dar es Salaam") and get a stored list of matching businesses
with their name, address, website (if any), phone, rating, review count, and map link.

**Why this priority**: Every later phase (auditing, scoring, outreach) needs a list of companies.
Without discovery there is nothing to analyse.

**Independent Test**: Run discovery for "clinic" in "Dar es Salaam" and confirm that businesses are
stored with their details and that a summary reports how many were found and saved.

**Acceptance Scenarios**:

1. **Given** a valid listings-service key is configured, **When** the user runs discovery for
   "clinic" in "Dar es Salaam", **Then** matching businesses are stored with name, address, phone,
   website, rating, review count, category, and map link where the source provides them.
2. **Given** a business has no website on its listing, **When** it is stored, **Then** the
   website field is empty and the record is still saved (the missing website is itself a signal
   for later phases).
3. **Given** the user passes a result limit (e.g. 5), **When** discovery runs, **Then** at most
   that many businesses are fetched and stored.

---

### User Story 2 - Re-run safely without duplicates (Priority: P1)

As the user, I can run the same discovery again (daily, or after a failure) and existing
businesses are updated, not duplicated.

**Why this priority**: The tool is meant to run repeatedly. Duplicates would corrupt rankings and
waste outreach effort.

**Independent Test**: Run the same discovery twice and confirm that the total number of stored
businesses does not grow on the second run and that changed details (e.g. review count) are updated.

**Acceptance Scenarios**:

1. **Given** businesses from a previous run are stored, **When** the same discovery runs again,
   **Then** no duplicate businesses are created and the summary reports them as "updated".
2. **Given** a business's review count changed at the source, **When** discovery re-runs,
   **Then** the stored review count reflects the new value and the "last seen" time is updated.

---

### User Story 3 - See what was discovered and what happened (Priority: P2)

As the user, I can list the stored businesses (most-reviewed first) and see a record of each
discovery run (when, what query, how many found/new/updated, any errors).

**Why this priority**: This lets the user check results before building the audit phases, but
discovery is still useful without it.

**Independent Test**: After a discovery run, list leads and run history and confirm both show the
expected data.

**Acceptance Scenarios**:

1. **Given** stored businesses, **When** the user lists leads, **Then** a table shows name,
   rating, review count, website (or "—"), and phone, sorted by review count, highest first.
2. **Given** a completed run, **When** the user views run history, **Then** each run shows its
   query, location, start/end time, found/new/updated counts, and status.

---

### Edge Cases

- The key is missing or invalid: the run stops before making requests (missing key) or on the
  first rejected request (invalid key). It shows a clear message and stores no partial run as
  "success".
- The listings service rate-limits or returns server errors: requests are retried with backoff.
  If they still fail, the run is marked "failed" and keeps the businesses saved so far.
- The query returns zero results: the run succeeds with found = 0 and shows a friendly message.
- The source has more results than fit on one page: further pages are fetched up to the source's
  maximum or the user's limit, whichever comes first.
- Optional fields (phone, website, rating) are missing: the record is stored with those fields
  empty.
- Two different queries return the same business: one record is kept, keyed by the source's
  unique place identifier.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST accept a business category/keyword and a location text as inputs
  for discovery, plus an optional maximum result count.
- **FR-002**: The system MUST retrieve matching businesses from an official business-listings
  service (no scraping of listing websites).
- **FR-003**: For each business the system MUST store: source place identifier, name, formatted
  address, primary category, phone number, website, rating, review count, map link, business
  status (operational/closed), coordinates, first-seen time, and last-seen time.
- **FR-004**: The system MUST de-duplicate businesses by the source's unique place identifier and
  update existing records on re-discovery.
- **FR-005**: The system MUST record each discovery run with query, location, start/end
  timestamps, counts (found, new, updated), status (running/success/failed), and error message if
  any.
- **FR-006**: The system MUST pace requests to the listings service and retry rate-limit and
  transient server errors with backoff.
- **FR-007**: The system MUST read the listings-service key from local configuration/environment
  and MUST NOT print or store the key in logs, the database, or exports.
- **FR-008**: The system MUST print a run summary after discovery (found / new / updated / errors).
- **FR-009**: Users MUST be able to list stored businesses sorted by review count (descending),
  with an optional limit.
- **FR-010**: Users MUST be able to view the history of discovery runs.
- **FR-011**: The system MUST skip businesses marked permanently closed by the source by default
  (but still record them with their status).

### Key Entities

- **Company (Lead)**: A real business found via discovery. Key attributes: source place ID
  (unique), name, address, category, phone, website, rating, review count, map link, status,
  coordinates, first/last seen. Later phases attach audits and signals to it.
- **Run**: One execution of a pipeline stage (here: discovery). Attributes: stage, query,
  location, started/finished times, found/new/updated counts, status, error.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: One discovery run for "clinic" in "Dar es Salaam" stores at least 40 distinct
  businesses (the source allows up to about 60 per query).
- **SC-002**: Running the same discovery a second time creates 0 new duplicate records.
- **SC-003**: At least 95% of stored businesses have a rating and review count where the source
  provides them, and no record is missing name or place identifier.
- **SC-004**: A full discovery run for one query finishes in under 2 minutes on a normal
  connection.
- **SC-005**: The user can go from an empty project to a stored, listed set of leads with two
  commands (discover, then list).

## Assumptions

- The user provides a Google Places API key with billing enabled. The first target is clinics in
  Dar es Salaam, but niche and location are always inputs.
- The source caps one text search at about 60 results (3 pages). Wider coverage (several keywords
  such as "hospital", "dental clinic", "medical centre") is achieved by running discovery
  several times. Records from overlapping runs are de-duplicated.
- Contact emails and social handles are not provided by the listings source. They are deferred to
  the website-audit phase.
- Storage is local, single-user, and on the user's machine. No multi-user access is required.
- Permanently closed businesses are stored but flagged and excluded from listings by default.
