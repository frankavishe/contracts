# Feature Specification: Lead Scoring and Export

**Feature Branch**: `004-scoring-export`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "004-scoring-export: Score each company from its signals (discovery data
from 001, audit signals from 002, DOM signals from 003, using the signal severities) and export a
ranked CSV with a short outreach draft per company that cites its evidence."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Score every lead from its signals (Priority: P1)

As a freelance developer, after discovery and the audits I run one command that gives every
business a lead score. The score is built from the business's stored friction signals and their
severities, so the businesses with the most serious, most fixable problems rise to the top. I can
see each score and the signals behind it.

**Why this priority**: Ranking is the point of the whole pipeline. Without a score I have to read
hundreds of signals by hand to decide whom to contact first.

**Independent Test**: With stored businesses and signals from fixtures (one with no website, one
with a slow site and no online booking, one with no signals), run scoring and confirm that each
business gets the expected score and that the list is ordered from highest to lowest.

**Acceptance Scenarios**:

1. **Given** a business with signals, **When** scoring runs, **Then** its score equals the sum of
   the severities of its signals, after the overlap rule below, and the codes that contributed are
   stored with the score.
2. **Given** a business that has both `no_contact_or_booking` (basic audit) and
   `no_online_booking` (conversion audit), **When** scoring runs, **Then** only the higher of the two
   severities counts, because they describe the same problem.
3. **Given** a business with no signals, **When** scoring runs, **Then** its score is 0 and it is
   not a lead.
4. **Given** two businesses with the same score, **When** they are ranked, **Then** the one with
   more reviews ranks first (a busier business is worth more), then the lower business ID.
5. **Given** a permanently closed business, **When** scoring runs, **Then** it gets no score and is
   never ranked.
6. **Given** completed scoring, **When** the user lists scores, **Then** a table shows rank,
   business, score, the signal codes behind it, phone and website, highest score first, with a
   minimum-score filter and a limit.

---

### User Story 2 - Export a ranked CSV with an outreach draft per lead (Priority: P1)

As the user, I export the top leads to a CSV file that I can open in a spreadsheet. Each row has
the business's public contact details, its score, its problems in plain words, and a short
outreach draft that names each problem with the evidence behind it (for example the measured mobile
load time or the address that failed). I review and personalise each draft myself before sending
anything.

**Why this priority**: The CSV is the deliverable I work from. The draft saves time, and citing
evidence makes the pitch credible. Both are required by Constitution Principles II and IV.

**Independent Test**: Export from a fixture database and confirm the file has one row per lead in
score order, the expected columns, and a draft per row that mentions every scored problem with its
evidence value and never claims a problem that has no stored signal.

**Acceptance Scenarios**:

1. **Given** scored businesses, **When** the user exports, **Then** a CSV file is written with one
   row per business whose score is at least the minimum (default 1), highest score first, limited to
   a maximum count (default 50).
2. **Given** an exported row, **Then** it contains: rank, business ID, name, category, address,
   phone, website, map link, rating, review count, score, signal codes, a plain-language problem
   summary, and the outreach draft.
3. **Given** a business with signals, **When** its draft is written, **Then** the draft greets the
   business by name, states each scored problem in one plain sentence that includes its evidence
   (such as "your home page took 9.4 s to load on mobile" or "I could not find a way to book online
   on https://example.com"), offers help, and ends with a placeholder for the sender's name. It
   contains no claim without a matching stored signal.
4. **Given** a signal code that has no sentence template, **When** the draft is written, **Then**
   a generic sentence that names the code is used, and the export does not fail.
5. **Given** an export, **When** it finishes, **Then** the file path and the number of rows are
   printed. Nothing is sent to any business.
6. **Given** an output path that already exists, **When** the user exports to it, **Then** it is
   overwritten (exports are disposable).

---

### User Story 3 - Re-run scoring and export safely (Priority: P2)

As the user, I can score and export as often as I like, for example after a new audit. Scores are
replaced, never duplicated, and each run is recorded like the other stages.

**Why this priority**: Constitution Principle III requires idempotent, recorded stages. It matters
once the pipeline runs daily, but one scoring run already delivers value.

**Independent Test**: Score twice, remove a signal between the runs, and confirm there is still one
score per business, that the score went down, and that both runs are recorded.

**Acceptance Scenarios**:

1. **Given** businesses already scored, **When** scoring runs again, **Then** each business still
   has exactly one score, recalculated from its current signals.
2. **Given** a business whose signals were all removed by a later audit, **When** scoring runs,
   **Then** its score becomes 0 and it no longer appears in the export.
3. **Given** a scoring run or an export, **When** it finishes, **Then** it is recorded as a pipeline
   run (stage "score" or "export") with start and end times, counts and status.
4. **Given** signals that changed after the last scoring run, **When** the user exports, **Then**
   the export first re-scores so the file never shows outdated scores.

---

### Edge Cases

- No business has any signal: scoring succeeds with 0 leads, and export writes a file with only the
  header row and prints a friendly message.
- A business has no phone and no website: it is still exported; its map link is the contact path.
- Text fields contain commas, quotes or line breaks (names, addresses, the multi-line draft): the
  CSV stays valid and opens correctly in common spreadsheet programs, including non-ASCII names.
- A business name or field starting with `=`, `+`, `-` or `@`: it is written so that a spreadsheet
  does not run it as a formula.
- The `slow_mobile` signal has a severity that depends on the measured time (6–8): the stored
  severity is used as is.
- A signal's evidence is missing an expected value: the draft sentence falls back to a version
  without the value rather than inventing one.
- The output folder does not exist: it is created.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST provide a scoring command that scores every business that is not
  permanently closed, or one business by ID.
- **FR-002**: The score MUST be the sum of the severities of the business's current signals, where
  `no_contact_or_booking` and `no_online_booking` count once, at the higher severity. The rule MUST
  be a fixed, documented table that is easy to extend.
- **FR-003**: The system MUST store at most one score per business, with the contributing signal
  codes and the time it was computed, replacing the previous score on every run.
- **FR-004**: Ranking MUST be by score (descending), then review count (descending), then business
  ID (ascending).
- **FR-005**: Users MUST be able to list scores as in User Story 1, scenario 6.
- **FR-006**: The system MUST provide an export command that re-scores, then writes a CSV with the
  columns of User Story 2, scenario 2, with a minimum score (default 1), a maximum row count
  (default 50) and an output path (default a dated file in an `exports` folder, gitignored).
- **FR-007**: Each outreach draft MUST be built only from the business's stored details and signal
  evidence, with one sentence per scored signal in severity order. It MUST NOT include a claim
  without a stored signal.
- **FR-008**: The system MUST NOT send any message, email or request to the businesses. Scoring and
  export MUST make no network calls at all.
- **FR-009**: The CSV MUST be valid UTF-8 that common spreadsheet programs open correctly, and MUST
  protect against formula injection.
- **FR-010**: Each scoring run and export MUST be recorded as a pipeline run (stage "score" or
  "export") with times, counts and status, and print a one-line summary.

### Key Entities

- **Lead score**: The current score of one business. Attributes: business, run, score, contributing
  signal codes, computed time. One per business.
- **Signal** (existing): Its code, severity and evidence are the input to the score and the draft.
- **Business** (existing): Its public details (name, category, address, phone, website, map link,
  rating, review count) fill the export.
- **Run** (existing): Gains the stages "score" and "export".
- **Export file**: A derived, disposable CSV. It is not stored in the database.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Scoring and exporting 1,000 businesses takes under 10 seconds on a normal laptop.
- **SC-002**: 100% of the problems named in exported drafts match a stored signal of that business,
  and 100% of the drafts cite at least one evidence value (address, measured value or status).
- **SC-003**: Running scoring or export any number of times leaves exactly one score per business.
- **SC-004**: The user can go from audited leads to a reviewed, ranked spreadsheet with one command.
- **SC-005**: The exported file opens in a common spreadsheet program with every row on one line
  per business and no broken columns.

## Assumptions

- Drafts are built from fixed sentence templates, one per signal code, in English. Generating drafts
  with a language model is out of scope for this phase (it would add an external service and could
  invent claims).
- Only signal severities count toward the score. Rating and review count are used only to break
  ties, not to raise or lower the score.
- The sender's name and offer are left as placeholders in the draft for the user to fill in.
- The default output is `exports/leads-<UTC date>.csv`. The `exports/` folder is gitignored.
- The review dashboard (phase 5) will read the stored scores. This phase only provides a command
  line listing and the CSV.
- Signals are taken as they are stored. Scoring does not re-check stale audits; the user re-runs
  the audits for fresher data.
