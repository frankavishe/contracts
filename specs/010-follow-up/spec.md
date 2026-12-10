# Feature Specification: Follow-up

**Feature Branch**: `010-follow-up`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "010-follow-up: show which contacted leads have gone quiet and let the
user send one human-confirmed follow-up per lead, threaded as a reply to the earlier message.
A lead is due for a follow-up when it is `contacted`, its newest sent message is at least N days
old (default 5), it has had fewer than the allowed number of follow-ups (default 1), and no reply,
opt-out or bounce has arrived since that message. The follow-up has its own editable draft, goes
to the same recipient with a `Re:` subject and threading headers, and is shown in full before the
user confirms it. Dashboard page `/follow-ups`, a follow-up section on the lead page, and CLI
`friction follow-ups` / `friction follow-up --company ID [--yes]`. No automatic, bulk or scheduled
sending; the constitution is amended (v1.2.0) to allow this one confirmed follow-up path."

## Clarifications

### Session 2026-12-10

- Q: What does follow-up cover? → A: A list of leads that are due, plus a threaded, confirmed
  send of one follow-up for one lead at a time. Dashboard and CLI.
- Q: The constitution only allows sends to `to_contact` leads. How is a follow-up to a
  `contacted` lead allowed? → A: Amend the constitution to v1.2.0. It allows a confirmed
  follow-up to a `contacted` lead with no reply, opt-out or bounce since the last send, within
  the per-lead limit. Every other guard stays.
- Q: Defaults? → A: Due after 5 days (`FRICTION_FOLLOW_UP_DAYS`, at least 1). At most 1
  follow-up per lead (`FRICTION_MAX_FOLLOW_UPS`; 0 turns follow-ups off).
- Q: Can the recipient be changed? → A: No. The follow-up goes to the recipient of the newest
  sent message, so that it stays in the same thread. To write to another address, the user uses
  the normal send flow.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See which leads are due for a follow-up (Priority: P1) 🎯 MVP

As the user, I open "Follow-ups" and see every contacted lead that has not answered within the
waiting time, with the address I wrote to, when I wrote, how many days it has been and how many
follow-ups I already sent.

**Why this priority**: Without the list, quiet leads are forgotten. It is useful even before
sending.

**Independent Test**: Seed contacted leads with sent messages of different ages and inbox
messages of different kinds. Check that only the due leads are listed, oldest send first.

**Acceptance Scenarios**:

1. **Given** a contacted lead whose newest sent message is 6 days old and the waiting time is 5
   days, **When** the list is shown, **Then** the lead appears with its recipient, send date,
   days waiting and follow-up count.
2. **Given** the same lead with a message only 2 days old, **When** the list is shown, **Then**
   the lead is not listed.
3. **Given** a reply, opt-out or hard bounce recorded after the newest send, **When** the list is
   shown, **Then** the lead is not listed. An auto-reply or soft bounce does not remove it.
4. **Given** a lead that already had the allowed number of follow-ups, a closed lead, a lead not
   in status "contacted", or a recipient on the suppression list, **When** the list is shown,
   **Then** the lead is not listed.
5. **Given** the CLI, **When** `friction follow-ups` runs, **Then** it prints the same list.

---

### User Story 2 - Send one confirmed, threaded follow-up (Priority: P1)

As the user, on a due lead's page I check or edit the follow-up draft and press "Send follow-up".
I see the exact message (recipient, sender, `Re:` subject, full body). Only "Confirm and send"
sends it, as a reply in the same thread as my first email.

**Why this priority**: The point of the feature. Today a nudge means sending a new, unthreaded
copy of the first draft.

**Independent Test**: With a fake mail server, confirm a follow-up for a due lead. Check that one
message went out with the expected recipient, subject, body and threading headers, that it is
recorded as a follow-up with a run, and that the lead is no longer due.

**Acceptance Scenarios**:

1. **Given** a due lead, **When** the user presses "Send follow-up", **Then** a confirmation page
   shows the recipient, sender, subject `Re: <original subject>` and full body, and nothing is
   sent.
2. **Given** the confirmation page, **When** the user confirms, **Then** exactly one message is
   sent with `In-Reply-To` set to the earlier message's Message-ID and `References` listing the
   lead's earlier Message-IDs. It is recorded as a follow-up attempt with a run, and the lead's
   status stays "contacted".
3. **Given** the body, **When** it is shown or sent, **Then** it is the lead's follow-up draft
   (edited, or generated when none was edited), followed by the signature and the opt-out line.
4. **Given** a lead that is not due, **When** its page is shown, **Then** the follow-up section
   says why, and a follow-up request is refused with that reason. Nothing is sent.
5. **Given** the mail server fails, **When** the user confirms, **Then** the attempt is recorded
   as failed with its error, does not count toward the follow-up limit, and the lead stays due.
6. **Given** the draft changed after the confirmation page was shown, **When** the user confirms,
   **Then** the send is refused and the user is asked to review again.
7. **Given** the daily send cap is reached, **When** the user tries to send a follow-up, **Then**
   it is refused. Follow-ups count toward the cap.

---

### User Story 3 - Edit the follow-up draft (Priority: P2)

As the user, I edit the follow-up text on the lead page and save it. Clearing it restores the
generated draft.

**Acceptance Scenarios**:

1. **Given** a lead, **When** the user saves a follow-up draft, **Then** it is used for the next
   follow-up. The first-message draft is not changed.
2. **Given** a saved follow-up draft, **When** the user saves an empty one, **Then** the generated
   follow-up draft is used again.

---

### User Story 4 - Follow up from the command line (Priority: P3)

`friction follow-up --company ID [--subject S] [--yes]` prints the full message and asks for
confirmation unless `--yes` is given. The rules are the same as on the dashboard.

**Acceptance Scenarios**:

1. **Given** a due lead, **When** the user answers yes, **Then** one follow-up is sent and
   recorded.
2. **Given** the prompt, **When** the user answers no, **Then** nothing is sent or recorded.
3. **Given** a lead that is not due or missing mail settings, **When** the command runs, **Then**
   it exits with an error and sends nothing.

### Edge Cases

- The newest sent message has no Message-ID (it was sent before phase 9): the follow-up is sent
  with the `Re:` subject but without threading headers.
- The original subject already starts with `Re:` (any case): no second `Re:` is added.
- `Re: ` plus the subject is longer than 200 characters: it is cut to 200.
- `FRICTION_MAX_FOLLOW_UPS=0`: no lead is ever due, and the section says follow-ups are off.
- After a follow-up, the waiting time counts from the follow-up (the newest send). With a limit
  above 1, the next follow-up becomes due N days after the previous one.
- A reply that answers the follow-up (threaded to its Message-ID) is matched to the lead by the
  existing inbox check, which stops further follow-ups.
- Two quick confirms: the second is refused, because after the first the lead is no longer due.
- The lead's status is changed to "replied" or "rejected" by hand: it is no longer due.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A lead MUST count as due for a follow-up only when all of these hold: its review
  status is "contacted", it is not closed, it has a successfully sent message, the newest one is
  at least the waiting time old, it has fewer successful follow-ups than the per-lead limit, no
  reply, opt-out or hard bounce is recorded for it after its newest first (non-follow-up)
  message, and the newest recipient is not suppressed. The follow-up count also starts at the
  newest first message, so a fresh "send again" starts a new conversation.
- **FR-002**: The waiting time (default 5 days, at least 1) and the per-lead limit (default 1;
  0 = off) MUST come from settings.
- **FR-003**: The dashboard MUST have a "Follow-ups" page listing due leads (lead, recipient, last
  send date, days waiting, follow-ups sent), oldest send first. The CLI MUST print the same list
  with `friction follow-ups`.
- **FR-004**: The system MUST send a follow-up only for one lead, in response to the user's
  explicit confirmation after the exact message was shown. There MUST be no bulk, scheduled or
  automatic follow-up.
- **FR-005**: The follow-up recipient MUST be the recipient of the lead's newest sent message. The
  subject MUST default to `Re: ` plus the subject of the message it follows up (no second `Re:`)
  and be editable within the existing subject rules.
- **FR-006**: The follow-up MUST carry `In-Reply-To` (the newest sent message's Message-ID) and
  `References` (the lead's sent Message-IDs, oldest first) when those IDs are known.
- **FR-007**: The body MUST be the lead's follow-up draft (edited, or a generated one that refers
  to the earlier message and its date and never invents values), followed by the signature and
  the opt-out line, as for first messages.
- **FR-008**: Every follow-up attempt MUST be stored like other send attempts, marked as a
  follow-up and linked to the message it follows up, and MUST be recorded as a run with stage
  "follow_up". Failed attempts MUST NOT count toward the per-lead limit.
- **FR-009**: Sending MUST be refused, with nothing sent or stored, when the lead is not due, the
  mail settings are incomplete, the subject is invalid, the body is empty, the daily cap is
  reached or the confirmed message differs from the one about to be sent. Follow-ups MUST count
  toward the daily cap.
- **FR-010**: A follow-up MUST NOT change the lead's review status.
- **FR-011**: The lead page MUST show the follow-up state (due, or why not), the follow-up draft
  editor and the send action, and the message history MUST mark follow-ups.
- **FR-012**: Follow-up POSTs from another origin MUST be refused.
- **FR-013**: The constitution MUST be amended (v1.2.0) to allow exactly this confirmed follow-up
  path.

### Key Entities

- **Outreach message** (existing): gains a kind (initial or follow-up) and a link to the message
  it follows up.
- **Lead review** (existing): gains an optional edited follow-up draft.
- **Run** (existing): a new stage "follow_up".

## Success Criteria *(mandatory)*

- **SC-001**: A user can go from the Follow-ups list to a sent follow-up in at most 3 actions
  (open lead, Send follow-up, Confirm).
- **SC-002**: 0 follow-ups are sent without confirmation, to a lead that is not due, beyond the
  per-lead limit or beyond the daily cap, which the test suite verifies.
- **SC-003**: 100% of follow-up attempts appear in the lead's history and in the run log.
- **SC-004**: Every follow-up a lead answers is matched back to that lead by the inbox check.

## Assumptions

- Replies are only known through the phase 9 inbox check or by the user marking the lead
  "replied". If the inbox has not been checked, a lead that replied may still be listed; the
  page reminds the user to check the inbox first.
- Plain text only, no quoting of the earlier message (the thread already holds it).
- The user stays responsible for anti-spam rules. The limit of one follow-up by default keeps
  contact light.
