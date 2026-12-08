# Feature Specification: Contact Email Extraction

**Feature Branch**: `007-contact-emails`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "Phase 7: contact email extraction (short name: contact-emails). During
the `audit` stage, collect the public business contact email addresses the website shows: mailto:
links and plain-text addresses on the home page, plus at most one linked contact page found from
the home page (same site only), fetched with the same polite rules. Store each address with its
evidence: the page where it was found and how it was found (mailto or text). Normalise and
de-duplicate per lead. Ignore obvious non-contacts: asset filenames such as x@2x.png, example
domains, sentry/wixpress placeholders, noreply addresses. Rank: on the site's own domain first,
then mailto before text, then home page before contact page. Re-running the audit replaces the
lead's found emails without duplicates. Show the found emails with their evidence on the
dashboard lead page and prefill the send form's recipient with the best one. `friction send` uses
the best found email when --to is omitted, still shows the message and asks y/N, and errors asking
for --to when none is found. Add `friction emails` (optionally --company). Scoring and signals are
unchanged. Out of scope: guessing addresses, third-party email finders, verifying deliverability,
extracting from the rendered DOM."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Collect contact emails during the audit (Priority: P1) 🎯 MVP

As a freelance developer, when I run `friction audit`, I want the tool to note the business email
addresses each website shows publicly, with the exact page each one came from, so that I no longer
have to open every site and hunt for an address before writing to the business.

**Why this priority**: Every send in Phase 6 starts with this manual hunt. Without stored addresses
nothing else in this phase has data to show.

**Independent Test**: Audit a seeded lead against recorded pages: a home page with a mailto link,
an obfuscated asset name and a link to a contact page that shows a plain-text address. Check that
exactly the two real addresses are stored, each with its page and method, and that re-running the
audit leaves the same two records.

**Acceptance Scenarios**:

1. **Given** a lead whose home page has a `mailto:info@clinic.co.tz?subject=Hi` link, **When** the
   audit runs, **Then** `info@clinic.co.tz` is stored for the lead with the home page as its source
   and "mailto" as its method.
2. **Given** a home page that shows `Bookings@Clinic.co.tz` as text, **When** the audit runs,
   **Then** `bookings@clinic.co.tz` is stored with method "text".
3. **Given** a home page that links to a page on the same site whose link text or address
   mentions "contact", **When** the audit runs, **Then** that one page is fetched (if robots.txt
   allows it) and the addresses on it are stored with that page as their source.
4. **Given** the same address on the home page and the contact page, as a link and as text,
   **When** the audit runs, **Then** it is stored once, with the best evidence (mailto before
   text, home page before contact page).
5. **Given** strings that look like addresses but are not contacts (`logo@2x.png`,
   `user@example.com`, an address at a sentry or wixpress domain, `noreply@…`, `no-reply@…`),
   **When** the audit runs, **Then** none of them is stored.
6. **Given** a lead audited before, **When** the audit runs again, **Then** the lead's found
   emails are replaced by the new result: no duplicates, and addresses no longer on the site are
   removed.
7. **Given** a lead with no website, an unreachable site, or pages disallowed by robots.txt,
   **When** the audit runs, **Then** no emails are stored for it and the audit's signals are the
   same as before this phase.

---

### User Story 2 - See found emails and send to the best one from the dashboard (Priority: P1)

As the user, on a lead's dashboard page I want to see the addresses found on its website, each
with the page it came from, and have the send form's recipient already filled with the best one.

**Why this priority**: This is where the time is saved: the address is ready when I decide to
write, and I can check its source before sending.

**Independent Test**: Seed a lead with two found emails and open its page. Check that both are
listed with source page and method in ranked order, that the recipient field holds the
top-ranked one, and that sending still goes through the unchanged confirmation step.

**Acceptance Scenarios**:

1. **Given** a lead with found emails, **When** its page is shown, **Then** a "Contact emails"
   section lists each address in ranked order with the page it was found on (as a link) and the
   method.
2. **Given** a lead with found emails and no earlier send, **When** the send form is shown,
   **Then** the recipient is prefilled with the top-ranked address and the user can change it.
3. **Given** a lead that was already sent a message, **When** the send form is shown, **Then**
   the recipient stays prefilled with the last address used for that lead (Phase 6 behaviour),
   not the found one.
4. **Given** a lead with no found emails, **When** its page is shown, **Then** the section says
   none were found on the website and the recipient field is empty, as before.
5. **Given** a prefilled recipient, **When** the user presses "Send", **Then** the existing
   confirmation page is shown and nothing is sent until "Confirm and send".

---

### User Story 3 - Use found emails from the command line (Priority: P2)

As the user, I want `friction emails` to list found addresses, and `friction send` to use the best
found address when I leave out `--to`.

**Why this priority**: A convenience. The dashboard covers the main flow.

**Independent Test**: With seeded found emails, run `friction emails` and
`friction emails --company ID`, then run `friction send --company ID` without `--to` against a fake
sender, answering "no" and then "yes".

**Acceptance Scenarios**:

1. **Given** found emails for several leads, **When** `friction emails` runs, **Then** it lists
   company id, company name, address, method and source page, grouped by lead in rank order.
2. **Given** `--company ID`, **When** `friction emails` runs, **Then** only that lead's addresses
   are listed. A lead with none prints a message saying so.
3. **Given** a "to contact" lead with found emails, **When** `friction send --company ID` runs
   without `--to`, **Then** the message printed for confirmation is addressed to the top-ranked
   found email, it says the address came from the website, and nothing is sent unless the user
   answers yes (or passes `--yes`).
4. **Given** a lead with no found emails, **When** `friction send --company ID` runs without
   `--to`, **Then** it exits with an error asking for `--to` and sends nothing.
5. **Given** `--to` is given, **When** `friction send` runs, **Then** the given address is used,
   whatever was found.

### Edge Cases

- A mailto link holds several addresses (`mailto:a@x.com,b@x.com`): each valid address is stored
  separately.
- Address-like text inside scripts, styles or HTML comments is ignored. Only visible text and
  mailto links count.
- Encoded addresses (`%40`, `&#64;`, HTML entities) in mailto links and text are decoded before
  they are checked.
- Obfuscated forms such as `info [at] clinic [dot] co.tz` are not decoded. They count as not
  found.
- Several candidate contact links: only the first matching same-site link is fetched. Links to
  other sites, `mailto:`, `tel:` and links to the home page itself are not candidates.
- The contact page fails to load, times out or is disallowed by robots.txt: the home page
  results are kept, and the audit of the lead does not fail.
- A page lists more than 20 addresses: only the first 20 valid ones per lead are kept.
- The site redirects to another domain: "own domain" means the domain of the final home page
  address after redirects.
- Address domains such as `gmail.com` are allowed. They rank below addresses on the site's own
  domain.
- A lead that is closed or rejected keeps its found emails. Sending rules from Phase 6 still
  apply.
- Leads audited before this phase have no found emails until they are re-audited
  (`friction audit --force`).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: During the audit stage, for each lead with a reachable website, the system MUST
  collect email addresses from mailto links and from visible text on the home page.
- **FR-002**: The system MUST fetch at most one additional page per lead: the first link on the
  home page that points to the same site and whose link text or address contains "contact" (also
  matching "contact-us", "contacts", "kontakt", "wasiliana"). Every fetch MUST follow the existing
  polite-access rules: robots.txt, rate limits, retries and the generic User-Agent.
- **FR-003**: Each address MUST be decoded, trimmed and lowercased, with any mailto query string
  removed, and MUST be a syntactically valid single address before it is stored.
- **FR-004**: The system MUST discard non-contact addresses: local or domain parts that end in an
  image, script, style or font file extension, example and test domains (`example.com`,
  `example.org`, `example.net`, `domain.com`, `email.com`, `test.com`), known placeholder or error-
  reporting domains (`sentry.io`, `sentry.wixpress.com`, `wixpress.com`, `sentry-next.wixpress.com`),
  and local parts `noreply`, `no-reply`, `donotreply` and `do-not-reply`.
- **FR-005**: Each stored address MUST carry evidence: the URL of the page it was found on, the
  method (`mailto` or `text`) and the time it was found. An address without this evidence MUST NOT
  be stored.
- **FR-006**: Addresses MUST be unique per lead. When the same address is found more than once,
  the record MUST keep the best evidence by the ranking in FR-007.
- **FR-007**: Found addresses MUST be ranked: (1) the address's domain matches or is a subdomain
  of the website's domain, (2) method mailto before text, (3) home page before contact page,
  (4) order of first appearance. The top-ranked address is the lead's "best found email".
- **FR-008**: Re-auditing a lead MUST replace its found emails with the new result in one step. A
  lead whose site is unreachable in the new audit MUST keep no stale addresses.
- **FR-009**: Email collection MUST NOT create, change or remove friction signals, and MUST NOT
  change scores or rankings.
- **FR-010**: Failure to fetch or parse the contact page MUST NOT fail the lead's audit or change
  its signals. It MUST be counted in the run's error details.
- **FR-011**: The dashboard lead page MUST list the lead's found emails in rank order, each with
  its source page (as a link) and method, or a note that none were found.
- **FR-012**: The send form's recipient MUST be prefilled with the last address used for the lead
  when one exists. Otherwise it MUST be prefilled with the best found email. Otherwise it MUST be
  empty. All Phase 6 send rules and the confirmation step MUST stay unchanged.
- **FR-013**: `friction emails [--company ID]` MUST list found emails (company id, name, address,
  method, source page), grouped by lead in rank order.
- **FR-014**: `friction send --company ID` without `--to` MUST use the best found email, MUST
  state in the printed message that the address came from the website, and MUST still ask for
  confirmation unless `--yes` is given. Without any found email it MUST exit with an error asking
  for `--to`.
- **FR-015**: Only addresses published on the business's own website MUST be stored. The system
  MUST NOT guess addresses, query third-party email-finder services or check deliverability.
- **FR-016**: At most 20 addresses per lead MUST be stored.
- **FR-017**: The README MUST document the found emails, `friction emails`, the `send` fallback
  and that existing leads need `friction audit --force` to gain addresses.

### Key Entities

- **Found email**: one public contact address found on a lead's website: the lead, address,
  method (mailto or text), source page URL, rank and time found. Unique per lead and address.
- **Audit run** (existing): its counts gain the number of addresses found and contact page
  errors.
- **Outreach message** (existing): unchanged. The recipient the user confirms is still what is
  recorded.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For a lead whose website shows a contact address, the user can go from opening the
  lead page to the confirmation screen in at most 2 actions (Send, then review), without leaving
  the dashboard to find the address.
- **SC-002**: Across the recorded test pages, 100% of mailto and plain-text business addresses
  are found, and 0 of the listed non-contact patterns are stored.
- **SC-003**: Re-running the audit any number of times leaves exactly one record per address per
  lead.
- **SC-004**: Each lead's audit makes at most one extra page request because of this feature.
- **SC-005**: 100% of stored addresses show the page they came from, and 0 emails are sent
  without the existing confirmation step, which the test suite verifies.
- **SC-006**: Scores and signals for the test leads are identical before and after this feature.

## Assumptions

- Extraction happens in the `audit` stage, which already fetches the home page politely. The
  rendered-page audit (`dom-audit`) is not changed. Addresses that only appear after scripts run
  are out of scope.
- Found addresses are public business contact details from the business's own website, which
  the constitution (Principle IV) already permits storing. No amendment is needed.
- The contact-page keywords include English, German ("kontakt") and Swahili ("wasiliana") because
  leads are mostly in Tanzania. More keywords can be added later.
- The tool does not tell business addresses from personal ones. The user reviews the address on
  the confirmation page, as in Phase 6.
- Opt-outs are still handled by marking the lead "rejected". Suppression lists are out of scope.
- Existing audits are not backfilled automatically. The user re-runs `friction audit --force` to
  collect addresses for leads audited earlier.
- Tests use recorded pages and a fake network, as in earlier phases. No live sites are contacted.
