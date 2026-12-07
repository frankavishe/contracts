# Feature Specification: Manual Outreach Sending

**Feature Branch**: `006-outreach`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "006-outreach: Manual outreach sending from the review dashboard. A
human can send ONE email for ONE lead from the lead detail page, only when the lead's review status
is `to_contact`. The recipient address is entered on the lead page; the subject is editable; the
body is the effective draft followed by the sender's signature and an opt-out line. Clicking Send
first shows a confirm page with the exact message; only confirming sends. A successful send sets
the status to `contacted`. A new status `replied` with a "Mark replied" action. Sending again
requires an explicit "send again" confirmation. Every attempt is stored and recorded as a run with
stage "send". A failed send keeps the status. Mail server settings come from the environment only;
without them sending is disabled. Cross-origin POSTs are rejected. No bulk, scheduled or automatic
sending (constitution v1.1.0 Principle IV). The lead page shows the message history. Optional CLI
`friction send --company ID --to ADDR [--subject S] [--yes]`. Tests are offline with a fake sender."

## Clarifications

### Session 2026-12-07

- Q: Should the tool cap how many outreach emails can be sent per day? → A: Yes. The cap is configurable and defaults to 20 successful sends per UTC day. Once it is reached, sending is refused until the next UTC day. 0 turns the cap off.
- Q: Should the email signature include a postal/business address? → A: It is an optional setting. When it is set, the address is appended to the signature. It is not required to send.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Send one reviewed email for one lead (Priority: P1) 🎯 MVP

As a freelance developer, after I have reviewed a lead and marked it "to contact", I type the
business's email address on its page, check or change the subject, and press "Send". The dashboard
shows me exactly what will go out: recipient, subject and full body, including my signature and an
opt-out line. Only when I press "Confirm and send" is the email sent from my own mailbox. The lead
then shows as "contacted" and the message appears in its history.

**Why this priority**: Copying each draft into a mail program is the slowest step left in the
workflow, and it loses the record of what was sent to whom.

**Independent Test**: With a seeded lead in "to contact" status and a fake mail server, enter a
recipient, confirm, and check that exactly one message with the expected recipient, subject and
body was handed to the mail server, that it is recorded, and that the lead is now "contacted".

**Acceptance Scenarios**:

1. **Given** a lead in status "to contact" and configured mail settings, **When** the user enters
   a valid recipient address and presses "Send", **Then** a confirmation page shows the recipient,
   the sender name and address, the subject and the full body, and nothing has been sent yet.
2. **Given** the confirmation page, **When** the user presses "Confirm and send", **Then** exactly
   one email is sent, the attempt is recorded as "sent", a "send" run is recorded, the lead's
   status becomes "contacted", and the user returns to the lead page with a success notice.
3. **Given** the confirmation page, **When** the user goes back or cancels, **Then** nothing is sent
   and nothing is recorded.
4. **Given** the body, **When** it is shown or sent, **Then** it is the lead's edited draft (or the
   generated draft when none was edited), followed by the sender's name and address and an
   opt-out line.
5. **Given** a lead with no subject entered, **When** the form is shown, **Then** the subject is
   prefilled with a default built from the company name, and the user can change it.
6. **Given** a lead whose status is not "to contact", **When** its page is shown, **Then** the
   send form is disabled and explains that the lead must be marked "to contact" first. A send
   request for that lead is refused and nothing is sent.
7. **Given** a missing or invalid recipient address, **When** the user presses "Send", **Then**
   an error is shown and nothing is sent.

---

### User Story 2 - See failures, history and avoid double sends (Priority: P1)

As the user, I want every attempt recorded, failures explained, and protection against
accidentally emailing the same business twice.

**Why this priority**: Sending in the user's name makes mistakes costly. A record and a duplicate
guard are what make manual sending safe.

**Independent Test**: Make the fake mail server fail once, then succeed. Check that the failure is
recorded with its error, that the status did not change, that the history lists both attempts,
and that a third send requires the explicit "send again" confirmation.

**Acceptance Scenarios**:

1. **Given** the mail server rejects the message or cannot be reached, **When** the user confirms,
   **Then** the attempt is recorded as "failed" with the error text, the status is unchanged, and
   the lead page shows the error.
2. **Given** a lead with earlier attempts, **When** its page is shown, **Then** a history lists
   each attempt (time, recipient, subject, sent or failed, error) newest first, and each entry's
   full body can be viewed.
3. **Given** a lead that already has a successfully sent message, **When** the user starts another
   send, **Then** the confirmation page warns that a message was already sent (with its date) and
   sending requires ticking "send again". Without it the send is refused.
4. **Given** a lead was sent a message before, **When** its page is shown, **Then** the recipient
   field is prefilled with the last address used for that lead.
5. **Given** a request whose origin differs from the dashboard's, **When** it tries to send,
   **Then** it is refused and nothing is sent or recorded.

---

### User Story 3 - Track replies (Priority: P2)

As the user, when a business answers, I press "Mark replied" on its page so that I can filter my
leads down to the conversations that are open.

**Why this priority**: Useful for follow-up, but sending and recording come first.

**Independent Test**: Mark a contacted lead as replied and check that the list filter "replied"
shows it and that the CSV export includes it with status "replied".

**Acceptance Scenarios**:

1. **Given** a lead in status "contacted", **When** the user presses "Mark replied", **Then** the
   status becomes "replied".
2. **Given** the lead list, **When** the user filters by status "replied", **Then** only replied
   leads are shown.
3. **Given** the review form, **When** the user picks a status, **Then** "replied" is one of the
   choices, next to new, to contact, contacted and rejected.
4. **Given** an export, **When** the CSV is written, **Then** contacted and replied leads are
   included with their status, and rejected leads stay excluded.

---

### User Story 4 - Send from the command line (Priority: P3)

As the user, I can send the same single message from the terminal with
`friction send --company ID --to ADDR [--subject S]`. The command prints the full message and asks
for confirmation before sending, unless `--yes` is given.

**Why this priority**: A convenience. The dashboard covers the main flow.

**Independent Test**: Run the command against a seeded lead with a fake sender. Answering "no"
sends nothing; answering "yes" sends and records exactly as the dashboard does.

**Acceptance Scenarios**:

1. **Given** a "to contact" lead, **When** the command runs and the user answers yes, **Then** one
   message is sent and recorded, and the status becomes "contacted".
2. **Given** the prompt, **When** the user answers no, **Then** nothing is sent or recorded.
3. **Given** a lead not in "to contact", missing mail settings, an invalid address, or an earlier
   sent message without `--again`, **When** the command runs, **Then** it exits with an error and
   sends nothing.

### Edge Cases

- The draft is empty after trimming (for example a lead with no signals): sending is refused.
- The recipient field holds several addresses, commas or line breaks: refused. Exactly one address
  is allowed.
- Header injection: line breaks in the subject or recipient are refused.
- The subject is longer than 200 characters: refused.
- The mail server accepts the connection but times out: recorded as failed with a timeout error.
- Mail settings are partly set (for example a host but no sender address): treated as not
  configured, and the hint names the missing settings without showing any secret.
- The lead is closed (business no longer operating): sending is refused.
- The daily cap is reached: the send form is disabled with a notice giving the cap and the reset
  time (next UTC midnight), and a send request is refused.
- The page is double-submitted (two quick confirms): the second is refused by the duplicate
  guard, because the first already counts as sent.
- The user edits the draft after opening the confirmation page: the confirmed message is the one
  that was shown. If the draft changed in between, the send is refused and the user is asked to
  review again.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST send an email only in response to an explicit confirmation by the
  user for one lead at a time. There MUST be no bulk send, no scheduled send and no automatic send.
- **FR-002**: The system MUST refuse to send unless the lead's review status is "to contact", the
  lead is not closed, the recipient is exactly one valid email address, the subject is 1–200
  characters with no line breaks, the body is not empty, mail settings are complete, and the daily
  send cap has not been reached.
- **FR-002a**: The system MUST count successful sends per UTC day and refuse further sends once the
  configured daily cap (default 20; 0 = no cap) is reached, showing the cap and when it resets.
  Failed attempts do not count toward the cap.
- **FR-003**: Before sending, the system MUST show the exact message (recipient, sender name and
  address, subject and full body). The sent message MUST be identical to the one shown.
- **FR-004**: The body MUST be the lead's effective draft followed by a signature with the
  sender's name and email address (plus the sender's postal address when one is configured) and
  an opt-out line telling the recipient how to ask not to be
  contacted again.
- **FR-005**: The subject MUST default to a text built from the company name and be editable.
- **FR-006**: Every send attempt MUST be stored with lead, recipient, subject, body, time, outcome
  (sent or failed) and error text, and MUST be recorded as a pipeline run with stage "send" and
  its counts.
- **FR-007**: After a successful send, the lead's status MUST become "contacted". After a failed
  send, the status MUST NOT change.
- **FR-008**: If the lead already has a successfully sent message, the system MUST require an
  explicit "send again" confirmation and MUST refuse without it.
- **FR-009**: The review statuses MUST be new, to contact, contacted, replied and rejected. A
  "Mark replied" action MUST be available on contacted leads. Status filters MUST support
  "replied".
- **FR-010**: The lead page MUST show the history of send attempts, newest first, and prefill the
  recipient with the last address used for that lead.
- **FR-011**: Mail server settings (host, port, connection security, user, password, sender
  address, sender name, optional sender postal address, daily cap) MUST come from the environment or the local settings file only. The
  password MUST never be shown, logged or stored in the database. When the settings are
  incomplete, the send controls MUST be disabled and a hint MUST name the missing settings.
- **FR-012**: Send and "mark replied" requests from another origin MUST be refused, as for the
  existing dashboard actions.
- **FR-013**: The CSV export MUST keep excluding rejected leads and MUST include contacted and
  replied leads with their status.
- **FR-014**: The command `friction send --company ID --to ADDR [--subject S] [--again] [--yes]`
  MUST apply the same rules as the dashboard, print the full message, and ask for confirmation
  unless `--yes` is given.
- **FR-015**: Rescoring MUST NOT change send records or review statuses.
- **FR-016**: The dashboard and README text that says "nothing is sent" MUST be updated to describe
  the manual send flow.

### Key Entities

- **Outreach message**: one send attempt for one lead: the lead, recipient address, subject, full
  body, time, outcome (sent or failed), error text and the run it belongs to.
- **Lead review** (existing): gains the status "replied".
- **Run** (existing): a new stage "send", one run per confirmed send attempt.
- **Mail settings**: sender name and address, optional sender postal address, server host, port,
  connection security, user name, password and daily cap. Read from the environment, never stored.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user can go from a reviewed lead to a sent email in under 1 minute and at most 3
  actions (enter recipient, Send, Confirm).
- **SC-002**: 100% of send attempts, successful or failed, appear in the lead's history and in the
  run log.
- **SC-003**: 0 messages are sent without a confirmation step, to a lead not marked "to contact",
  a second time without "send again", or beyond the daily cap, which the test suite verifies.
- **SC-004**: Every sent message contains the sender's name and address and an opt-out line.
- **SC-005**: The mail password never appears in any page, log line, database row or error
  message.

## Assumptions

- The user sends from their own mailbox through a standard mail server that accepts authenticated
  submission. Connection security defaults to STARTTLS on port 587. Implicit TLS (port 465) and an
  unencrypted mode for a local test server are also offered.
- Recipient addresses are entered by the user. The earlier audits do not store the email addresses
  they find on websites. Extracting and storing them is out of scope for this phase.
- Plain-text emails only. No HTML, no attachments, no tracking pixels and no link tracking.
- The opt-out is handled by hand: when someone asks not to be contacted, the user marks the lead
  "rejected". Automated unsubscribe handling is out of scope.
- Replies are noticed in the user's own mailbox. The tool does not read mail.
- The dashboard stays local and single-user, as in phase 5.
- The user is responsible for following the anti-spam and privacy rules that apply to them. The
  tool supports this with one-at-a-time sends, sender identification, an opt-out line and records.
