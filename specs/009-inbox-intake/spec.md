# Feature Specification: Inbox Intake (Bounces and Replies)

**Feature Branch**: `009-inbox-intake`

**Created**: 2026-12-08

**Status**: Draft

**Input**: User description: "Bounce and reply intake: read the outreach mailbox over IMAP and
match incoming messages to sent outreach (OutreachMessage). For a hard bounce (a DSN /
mailer-daemon reply naming a recipient we emailed), add a `bounce` suppression for that address.
For a reply that asks to stop ("unsubscribe", "remove me", "stop"), add an `opt_out` suppression
linked to the lead. Do not suppress ordinary replies; record them so the lead page shows that a
reply arrived. Run it from the CLI (`friction inbox check`) and from a dashboard button. Make it
idempotent: processed message IDs are stored, so a run never handles the same message twice.
Tests run offline with a fake IMAP client."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Bounces suppress the address on their own (Priority: P1) 🎯 MVP

As a freelance developer who sends one email at a time, when one of my messages bounces I want
the bounced address added to the suppression list without my having to read the bounce and type
the address myself, so that I never send to a dead address twice.

**Why this priority**: Repeated sends to dead addresses hurt the sending account's reputation.
Bounce notices are machine-written and easy to recognise reliably, so this is the safest
automation to ship first.

**Independent Test**: With a fake mailbox holding one hard bounce for `info@clinic.co.tz` (an
address we sent to), one soft bounce (mailbox full) and one bounce for an address we never
emailed, run the intake. Check that only `info@clinic.co.tz` is suppressed, with reason `bounce`
and its lead, and that a second run changes nothing.

**Acceptance Scenarios**:

1. **Given** a sent outreach message to `info@clinic.co.tz` and a permanent-failure delivery
   notice for that address in the mailbox, **When** the intake runs, **Then** the address is
   added to the suppression list with reason `bounce`, linked to that lead, with a note naming
   the notice's date and the failure status.
2. **Given** a temporary-failure notice (e.g. mailbox full, try again later), **When** the intake
   runs, **Then** nothing is suppressed and the notice is recorded as a soft bounce on the lead.
3. **Given** a bounce for an address we never sent outreach to, **When** the intake runs,
   **Then** nothing is suppressed and the message is counted as unmatched.
4. **Given** the address is already suppressed, **When** a bounce for it is processed, **Then**
   the existing entry is left unchanged and the run reports it as already suppressed.
5. **Given** the intake has already processed a message, **When** the intake runs again,
   **Then** that message is skipped and nothing new is stored.

---

### User Story 2 - Opt-out replies suppress the sender (Priority: P1)

As the sender, when a business replies "no thanks", "unsubscribe", "remove me" or "stop", I want
that address suppressed and the reply recorded on the lead, so that the opt-out promised in every
message is honoured even if I miss the reply.

**Why this priority**: Every message promises that a "no thanks" reply is honoured (constitution
Principle IV). Honouring it reliably is a legal and reputational duty.

**Independent Test**: With a fake mailbox holding a reply from `owner@spa.co.tz` saying "No
thanks, please remove me" to a message sent to that address, run the intake. Check that the
address is suppressed with reason `opt_out`, linked to the lead, and that the reply appears on
the lead page.

**Acceptance Scenarios**:

1. **Given** a sent message to `owner@spa.co.tz` and a reply from that address whose own text
   (not the quoted original) contains an opt-out phrase, **When** the intake runs, **Then** the
   sender address is suppressed with reason `opt_out`, linked to the lead, and the reply is
   recorded on the lead as an opt-out.
2. **Given** a reply whose only opt-out wording is inside the quoted original message (our own
   opt-out line), **When** the intake runs, **Then** it is treated as an ordinary reply and
   nothing is suppressed.
3. **Given** an opt-out reply sent from a different address at the same business (e.g.
   `manager@spa.co.tz` replying to a message sent to `info@spa.co.tz`), matched to the lead by
   the reply threading, **When** the intake runs, **Then** both the replying address and the
   address we sent to are suppressed with reason `opt_out`.

---

### User Story 3 - See replies on the lead (Priority: P2)

As the sender, I want ordinary replies to show on the lead page and in the CLI, so that I know a
business answered without searching my inbox, and can move the lead forward myself.

**Why this priority**: Useful, but nothing harmful happens without it; the user still has the
mailbox.

**Independent Test**: With a fake mailbox holding an ordinary reply ("Sounds interesting, call me
Tuesday") to a sent message, run the intake and open the lead page.

**Acceptance Scenarios**:

1. **Given** an ordinary reply to a sent message, **When** the intake runs, **Then** the reply
   is recorded on the lead (sender, subject, received time, the first 500 characters of its own
   text) and nothing is suppressed.
2. **Given** recorded replies, **When** the user opens the lead page, **Then** an "Inbox"
   section lists bounces, opt-outs and replies newest first with their kind.
3. **Given** a lead in status `contacted` and a recorded ordinary reply, **When** the user views
   the lead, **Then** the page shows a "Reply received" notice next to the existing "Mark
   replied" action, and the lead status stays `contacted` until the user changes it.

---

### User Story 4 - Run the intake from the dashboard or the CLI (Priority: P2)

As the user, I want to start the intake with `friction inbox check` or a "Check inbox" button on
the dashboard, and see a summary of what it did.

**Independent Test**: `CliRunner` and the dashboard client against a fake mailbox; both print or
show the same counts.

**Acceptance Scenarios**:

1. **Given** mailbox settings are configured, **When** `friction inbox check` runs, **Then** it
   prints counts (messages read, already processed, bounces, soft bounces, opt-outs, replies,
   unmatched, newly suppressed) and exits 0.
2. **Given** mailbox settings are missing, **When** the intake is started from either place,
   **Then** it stops with a message naming the missing settings, exit code 2 on the CLI, and
   nothing is stored.
3. **Given** the mailbox cannot be reached or login fails, **When** the intake runs, **Then** it
   stops with an error that does not contain the password, the run is recorded as failed, and
   messages processed before the failure stay processed.
4. **Given** the dashboard button, **When** the user presses it, **Then** the request is guarded
   like other dashboard actions (same-origin only) and the page shows the summary.

---

### Edge Cases

- Our own opt-out line is quoted in most replies; only the reply's own text counts for opt-out
  detection.
- A bounce notice that names several recipients: each named recipient we emailed is handled.
- A delivery notice with no machine-readable status: treated as a hard bounce only when its text
  names a permanent failure (e.g. "user unknown", "does not exist", "address rejected");
  otherwise counted as unmatched.
- Auto-replies (out of office, vacation) are recorded as replies of kind `auto_reply` and never
  suppress.
- A message that matches no sent outreach (newsletters, unrelated mail) is skipped and counted
  as unmatched; nothing about it is stored except its message ID.
- A message with no message ID: identified by a fingerprint of sender, date and subject so it is
  still processed once.
- The intake never sends, deletes, moves or flags messages in the mailbox; it only reads.
- A reply that is both an opt-out and contains other text is treated as an opt-out.
- A lead deleted or a sent message missing since the reply arrived: counted as unmatched.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST read messages from one configured mailbox folder (default: the
  inbox) received on or after the date of the earliest sent outreach message, read-only.
- **FR-002**: The system MUST match each message to a sent outreach message by its reply
  threading references first, then by the sender address equal to a recipient we sent to, then
  (for delivery notices) by the failed recipient address.
- **FR-003**: The system MUST classify each matched message as exactly one of: `bounce` (permanent
  delivery failure), `soft_bounce` (temporary failure), `opt_out`, `auto_reply` or `reply`.
- **FR-004**: For a `bounce`, the system MUST add the failed address to the suppression list with
  reason `bounce`, linked to the lead, using the existing suppression rules (an existing entry is
  left unchanged).
- **FR-005**: For an `opt_out`, the system MUST add the replying address, and the address we sent
  to if different, to the suppression list with reason `opt_out`, linked to the lead.
- **FR-006**: Opt-out detection MUST look only at the reply's own text (quoted original and
  signature separators excluded) and MUST recognise, case-insensitive and as whole words: "no
  thanks", "no thank you", "unsubscribe", "remove me", "not interested", "do not contact" and
  "don't contact"; "stop" counts only when it is the whole first line of the reply's own text
  (so "stop by our office" is not an opt-out).
- **FR-007**: The system MUST NOT suppress anything for `reply`, `auto_reply` or `soft_bounce`.
- **FR-008**: Every matched message MUST be recorded against its lead (kind, sender, subject,
  received time, first 500 characters of its own text, the suppression entries it created).
- **FR-009**: The system MUST store the ID of every message it has examined, matched or not, and
  MUST skip already-stored IDs on later runs, so re-running never duplicates records or entries.
- **FR-010**: Each intake run MUST be recorded as a pipeline run with its counts and any error.
- **FR-011**: The intake MUST be startable from `friction inbox check` (optional `--since DATE`
  and `--limit N`) and from a guarded "Check inbox" dashboard action, both showing the same
  summary.
- **FR-012**: Mailbox settings (host, port, security, user, password, folder) MUST come from the
  environment / `.env` only; the password MUST never appear in output, errors or stored records.
- **FR-013**: The lead page MUST show an "Inbox" section listing the lead's recorded messages
  newest first; `friction inbox list [--company ID]` MUST list them too.
- **FR-014**: The intake MUST NOT send, delete, move or change the read state of any mailbox
  message.
- **FR-015**: Tests MUST run offline against a fake mailbox; no test contacts a real server.
- **FR-016**: The intake MUST NOT change a lead's review status; a recorded `reply` shows a
  "Reply received" notice on a `contacted` lead next to the existing "Mark replied" action.

### Key Entities

- **Inbox message**: one examined mailbox message — its message ID (unique), when it was
  examined, and whether it matched. Exists so each message is handled once.
- **Lead inbox record**: a matched message on a lead — kind (`bounce`, `soft_bounce`, `opt_out`,
  `auto_reply`, `reply`), the sent outreach message it answers, sender, subject, received time,
  a short excerpt, and any suppression entries it created.
- **Suppression entry** (existing, feature 008): gains entries with reasons `bounce` and
  `opt_out` created by the intake, linked to the lead.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of permanent-failure notices for addresses we emailed result in a `bounce`
  suppression after one run; 0 temporary failures do.
- **SC-002**: 100% of replies whose own text contains a listed opt-out phrase result in an
  `opt_out` suppression; 0 replies whose only opt-out wording is our quoted line do.
- **SC-003**: Running the intake twice in a row on an unchanged mailbox creates 0 new records or
  entries on the second run.
- **SC-004**: A check of a mailbox with 500 messages finishes in under 2 minutes.
- **SC-005**: The user learns of a reply from the lead page without opening the mail client.

## Assumptions

- The mailbox is the one the outreach is sent from (the `SMTP_FROM` address), reachable over
  IMAP with the same kind of credentials; new `IMAP_*` settings are added. The constitution's
  secrets list names `SMTP_*` only, so the plan will need a PATCH amendment to add `IMAP_*`.
- Reading the user's own mailbox is not covered by Principle I (it concerns lead data sources),
  and the intake sends nothing, so Principle IV is respected; it runs only when the user starts
  it, never on a schedule.
- Opt-outs suppress addresses only, never whole domains; the user can add a domain entry by hand.
- Stored excerpts are limited to 500 characters to keep personal data minimal; full message
  bodies are not stored.
- Message classification uses standard delivery-status reports where present and simple text
  rules otherwise; no external service is used.
- Out of scope: sending replies, scheduled or background checks, multiple mailboxes or folders
  per run, POP3, and changing lead status automatically
  (a reply only shows a notice; the user marks the lead replied).
