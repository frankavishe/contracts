# Feature Specification: Suppression List

**Feature Branch**: `008-suppression-list`

**Created**: 2026-12-08

**Status**: Draft

**Input**: User description: "Suppression list: let the user record email addresses and whole
domains that must never be emailed (opt-outs, bounces, "do not contact"). Outreach refuses to send
to a suppressed address or domain, checked alongside the existing send rules (closed business,
lead status, daily cap), for both the dashboard and `friction send`. Each entry stores the address
or domain, a reason (opt_out | bounce | manual), an optional note, the lead it came from (if any)
and when it was added. The dashboard lead page gets a "Suppress this address" action next to found
emails / last recipient, plus a page listing and removing entries. CLI: `friction suppress
add|list|remove`. Found contact emails (from feature 007) that are suppressed are shown flagged and
are never used as the recipient prefill or the `send` default. Marking a lead rejected stays as is
and does not suppress automatically. Out of scope: reading the mailbox, automatic
bounce/unsubscribe handling, importing external lists."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Never email a suppressed address (Priority: P1) 🎯 MVP

As a freelance developer who emails businesses one at a time, when someone replies "please don't
contact me again" or a message bounces, I want to record that address (or the whole business
domain) once, so that the tool refuses to send to it again from any lead, from the dashboard or
the command line.

**Why this priority**: Today an opt-out is honoured only by marking one lead "rejected". The same
address can still be reached through another lead that shares it, or after the lead's status is
changed back. Honouring opt-outs reliably is the point of this phase.

**Independent Test**: Seed a suppression entry for `info@clinic.co.tz` and one for the domain
`spa.co.tz`. Try to send to `INFO@clinic.co.tz`, to `bookings@spa.co.tz` and to
`hello@mail.spa.co.tz` from the dashboard and from `friction send --yes` with a fake sender. Check
that every attempt is refused with the reason, nothing is sent and no outreach message is stored,
and that a send to `other@clinic.co.tz` still works.

**Acceptance Scenarios**:

1. **Given** the address `info@clinic.co.tz` is suppressed, **When** the user tries to send to
   `Info@Clinic.co.tz` from the dashboard, **Then** the send is refused before the confirmation
   page with a message naming the entry, its reason and the date it was added, and nothing is sent
   or recorded.
2. **Given** the domain `spa.co.tz` is suppressed, **When** the user tries to send to
   `bookings@spa.co.tz` or `hello@mail.spa.co.tz`, **Then** the send is refused the same way.
3. **Given** the domain `spa.co.tz` is suppressed, **When** the user sends to
   `owner@notspa.co.tz`, **Then** the suppression does not apply.
4. **Given** a confirmation page was shown for an address, **When** the address is suppressed
   before the user presses "Confirm and send", **Then** the send is refused and nothing is sent.
5. **Given** a suppressed address, **When** `friction send --company ID --to <address> --yes`
   runs, **Then** it exits with an error naming the entry and nothing is sent or recorded.
6. **Given** an address that is not suppressed, **When** the user sends, **Then** the Phase 6
   behaviour is unchanged.

---

### User Story 2 - Manage the list from the dashboard (Priority: P1)

As the user, when I read an opt-out reply, I want to open the lead in the dashboard and suppress
the address I wrote to (or a found address) in one step, and I want a page that lists every entry
so I can check it and remove a mistake.

**Why this priority**: Opt-outs arrive while I'm working in the dashboard; recording one has to
be quick, or it won't happen.

**Independent Test**: Seed a lead with two found emails and an earlier sent message. On the lead
page, suppress the last recipient with reason "opt_out" and a note. Check that the entry is
listed on the suppression page with the lead linked, that the lead page shows the address as
suppressed, and that removing the entry on the suppression page restores the earlier state.

**Acceptance Scenarios**:

1. **Given** a lead with found emails and a last recipient, **When** its page is shown, **Then**
   each address not yet suppressed has a "Suppress" action, and each suppressed one is marked
   "suppressed" with the reason.
2. **Given** the user chooses "Suppress" for an address, picks a reason (opt-out, bounce, manual;
   opt-out preselected) and optionally types a note, **When** they submit, **Then** an entry is
   stored with the address, reason, note, the lead and the time, and the lead page shows the
   address as suppressed.
3. **Given** entries exist, **When** the suppression page is opened, **Then** it lists every entry
   newest first with value, type (address or domain), reason, note, the lead it came from (linked,
   if any) and the date added.
4. **Given** the suppression page, **When** the user adds an address or domain with a reason and
   an optional note, **Then** it is stored with no lead, after the same validation as the CLI.
5. **Given** an entry, **When** the user removes it on the suppression page, **Then** it is
   deleted and sends to that address are allowed again.
6. **Given** a lead whose best found email is suppressed, **When** the send form is shown,
   **Then** the recipient is prefilled with the best found email that is not suppressed, or left
   empty if there is none.
7. **Given** a lead whose last recipient is suppressed, **When** the send form is shown, **Then**
   the suppressed address is not prefilled. The best unsuppressed found email is used instead, or
   the field is left empty.

---

### User Story 3 - Manage the list from the command line (Priority: P2)

As the user, I want `friction suppress add|list|remove` and want `friction emails` and
`friction send` to take the list into account.

**Why this priority**: A convenience. The dashboard covers the main flow; the send check in Story
1 already protects the CLI.

**Independent Test**: With `CliRunner` against a seeded database: add an address and a domain,
list them, remove one, then run `friction emails` and `friction send --company ID` without `--to`
for a lead whose best found email is suppressed.

**Acceptance Scenarios**:

1. **Given** `friction suppress add info@clinic.co.tz --reason opt_out --note "asked by reply"
   --company 12`, **When** it runs, **Then** an address entry is stored for lead 12 and the
   command confirms it.
2. **Given** `friction suppress add spa.co.tz`, **When** it runs, **Then** a domain entry with
   reason "manual" is stored.
3. **Given** a value that is neither a valid address nor a valid domain, or an unknown reason or
   lead id, **When** `suppress add` runs, **Then** it exits with an error and stores nothing.
4. **Given** an entry already exists for the value, **When** `suppress add` runs again, **Then**
   it says the value is already suppressed (with the existing reason and date) and changes
   nothing.
5. **Given** entries exist, **When** `friction suppress list` runs, **Then** it prints a table of
   value, type, reason, note, lead id and date added, newest first; with none it prints a message
   saying the list is empty.
6. **Given** `friction suppress remove <value>`, **When** it runs, **Then** the matching entry is
   deleted; an unknown value exits with an error.
7. **Given** found emails some of which are suppressed, **When** `friction emails` runs, **Then**
   the suppressed ones are flagged in a column.
8. **Given** a lead whose best found email is suppressed and another found email is not, **When**
   `friction send --company ID` runs without `--to`, **Then** it uses the unsuppressed one.
9. **Given** a lead whose found emails are all suppressed, **When** `friction send --company ID`
   runs without `--to`, **Then** it exits with an error saying no unsuppressed contact email was
   found and asking for `--to`.

### Edge Cases

- Matching is case-insensitive and ignores surrounding spaces: `Info@Clinic.co.tz` matches the
  entry `info@clinic.co.tz`.
- A domain entry covers that domain and all its subdomains, but not other domains that only end
  with the same text (`spa.co.tz` covers `mail.spa.co.tz`, not `notspa.co.tz`).
- An address entry covers only that exact address; it does not suppress its domain.
- Values with a `mailto:` prefix or a query (`mailto:a@x.com?subject=Hi`) are cleaned to the bare
  address before they are stored or compared.
- A domain value with a scheme, `www.` prefix or path (`https://www.spa.co.tz/contact`) is
  rejected with a message asking for the bare domain, so the user knows exactly what is blocked.
- Suppressing a shared mail domain such as `gmail.com` is allowed, but the confirmation says it
  blocks every address at that domain.
- The same value cannot be stored twice. Adding it again leaves the existing entry unchanged.
- Removing an entry does not change outreach history. Past messages stay as recorded.
- A suppressed address that was sent to earlier still appears in the lead's send history.
- Re-auditing a lead replaces its found emails (Phase 7) but does not touch suppression entries;
  a re-found suppressed address is flagged again.
- If the lead linked to an entry no longer exists, the entry still applies and is shown without a
  lead link.
- Marking a lead "rejected" does not create an entry, and suppressing an address does not change
  any lead's status.
- The daily cap, closed-business and status rules from Phase 6 still apply and are checked as
  before; a suppressed address is refused whatever those say.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST store suppression entries. Each entry has a value, a type (address
  or domain), a reason (`opt_out`, `bounce` or `manual`), an optional note (at most 500
  characters), an optional lead and the time it was added.
- **FR-002**: Values MUST be trimmed and lowercased before they are stored or compared. A value
  containing `@` is an address and MUST be a valid single address after a `mailto:` prefix and
  query are removed. Any other value is a domain and MUST be a bare domain name with at least one
  dot and no scheme, path or `www.` prefix.
- **FR-003**: Values MUST be unique. Adding an existing value MUST leave the stored entry unchanged
  and tell the user it is already suppressed.
- **FR-004**: An address is suppressed when an address entry equals it, or a domain entry equals
  its domain or is a parent domain of it (label-wise suffix).
- **FR-005**: Every send MUST be refused when the recipient is suppressed: when the confirmation
  page is requested, again when the send is confirmed, and in `friction send`. The refusal MUST
  name the matching entry, its reason and its date, and nothing MUST be sent or recorded. The
  existing Phase 6 rules and the confirmation step MUST stay unchanged.
- **FR-006**: The lead page MUST show, for each found email and for the last recipient, whether
  it is suppressed (with reason) and offer a "Suppress" action for addresses that are not. The
  action MUST ask for a reason (opt-out preselected) and an optional note, and MUST store the
  lead with the entry.
- **FR-007**: The dashboard MUST have a suppression page that lists all entries newest first
  (value, type, reason, note, linked lead if any, date added), lets the user add an address or
  domain, and lets the user remove an entry. State-changing actions MUST use form posts, as in
  Phase 5 and 6.
- **FR-008**: The send form recipient prefill MUST skip suppressed addresses: the last recipient
  if not suppressed, otherwise the best found email that is not suppressed, otherwise empty.
- **FR-009**: `friction suppress add VALUE [--reason R] [--note TEXT] [--company ID]` MUST add an
  entry (default reason `manual`), `friction suppress list` MUST list entries, and
  `friction suppress remove VALUE` MUST delete one. Invalid values, unknown reasons and unknown
  lead ids MUST exit with an error and store nothing.
- **FR-010**: `friction emails` MUST flag suppressed found emails.
- **FR-011**: `friction send` without `--to` MUST use the best found email that is not
  suppressed. When every found email is suppressed it MUST exit with an error asking for `--to`.
- **FR-012**: Adding a domain entry MUST tell the user that every address at that domain and its
  subdomains is blocked; for a shared mail domain such as `gmail.com`, `yahoo.com`, `outlook.com`
  or `hotmail.com` this message MUST say so explicitly.
- **FR-013**: Suppression MUST NOT change lead statuses, scores, signals, found emails or outreach
  history, and marking a lead "rejected" MUST NOT create an entry.
- **FR-014**: The README MUST document the suppression list: what it blocks, how domains match,
  the dashboard actions, the `suppress` commands and that "rejected" does not suppress.

### Key Entities

- **Suppression entry**: an address or domain that must never be emailed: value, type, reason,
  optional note, optional lead it was recorded from, time added. Unique by value.
- **Found email** (existing, Phase 7): unchanged in storage; shown with a suppressed flag.
- **Outreach message** (existing, Phase 6): unchanged. Sends to suppressed recipients are refused
  before a message is recorded.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 0 messages are sent to a suppressed address or to any address in a suppressed domain
  or its subdomains, from either the dashboard or the CLI, across all test cases.
- **SC-002**: From a lead's page, the user can suppress the last recipient in at most 2 actions
  (Suppress, then submit).
- **SC-003**: After an address is suppressed, it is never offered as the prefilled or default
  recipient for any lead.
- **SC-004**: Removing an entry makes the address sendable again immediately, with no other data
  changed.
- **SC-005**: Lead statuses, scores, signals and outreach history are identical before and after
  adding or removing entries in the test suite.

## Assumptions

- Entries are added by hand from opt-out replies, bounce notices or the user's own judgement. The
  tool still does not read the mailbox, handle bounces or unsubscribe links automatically, or
  import external lists.
- Storing an opt-out address is storing a recipient address the human enters, which the
  constitution (Principle IV) already permits. No amendment is needed.
- Removing an entry deletes it; no removal history is kept. The dashboard is local and
  single-user, so the person who removes an entry is the person who added it.
- Domain entries match subdomains because businesses often mail from `mail.` or regional
  subdomains of the same organisation.
- A refused send is not recorded as an outreach message or a send run, the same as other Phase 6
  refusals (missing status, cap reached).
- Leads remain individually controlled by their review status; "rejected" keeps its Phase 5
  meaning (excluded from exports and sends) and is independent of the suppression list.
- Tests use a seeded database, `TestClient`, `CliRunner` and a fake sender, as in earlier phases.
