# Research: Follow-up

## R1 — Where does a conversation start?
**Decision**: At the lead's newest successfully sent message with `kind = "initial"` (the
"anchor"). The chain is the anchor plus every sent follow-up after it. Inbox blockers and the
follow-up count are both measured from the anchor.
**Rationale**: A deliberate "send again" (phase 6) starts a new conversation; an old reply should
not block it forever, and old follow-ups should not use up the new limit.
**Alternatives**: Measure from the newest send (a reply to the first message that arrives after a
follow-up was sent would still block, but a reply that arrived before the follow-up would not);
measure from the first send ever (blocks re-contact forever).

## R2 — What blocks a follow-up?
**Decision**: `InboxMessage` rows for the lead with kind `reply`, `opt_out` or `bounce` and
`received_at` after the anchor's `sent_at`. `auto_reply` and `soft_bounce` do not block.
Suppression of the recipient blocks too (an opt-out or bounce suppresses it anyway).
**Rationale**: Matches the phase 9 kinds; an out-of-office is not an answer, and a soft bounce is
a temporary failure.

## R3 — Threading
**Decision**: `In-Reply-To` = the newest sent message's `message_id`; `References` = the chain's
known `message_id`s, oldest first, space-separated. Missing IDs (sends before phase 9) are left
out; with none, no threading headers are set. The subject is `Re: ` + the parent's subject unless
it already starts with `re:` (any case), cut to 200 characters.
**Rationale**: RFC 5322 §3.6.4. The inbox matcher (phase 9) already matches replies by any
referenced `message_id`, so replies to follow-ups are matched with no change.

## R4 — Recording
**Decision**: New columns `outreach_message.kind` (`initial` | `follow_up`, default `initial`)
and `outreach_message.parent_id`, added to existing databases by `init_db`'s late-column list.
Each attempt is one run with stage `follow_up`. The daily cap counts follow-ups because
`sent_today()` counts every sent message.

## R5 — Draft
**Decision**: `LeadReview.follow_up_draft` (nullable). The generated draft is short: greeting,
"I wrote to you on <date> about <problem summary>", a light offer, "Best regards, [Your name]".
With no signals the summary line is generic. It uses only stored facts.

## R6 — Double sends and stale confirmations
**Decision**: `send_follow_up` takes the existing outreach lock, recomputes the state, and refuses
when the lead is no longer due or the digest (recipient, subject, body and parent id) differs.
After a successful follow-up the lead is no longer due (the newest send is now 0 days old), so a
second confirm is refused.

## R7 — Settings
**Decision**: `FRICTION_FOLLOW_UP_DAYS` (int ≥ 1, default 5) and `FRICTION_MAX_FOLLOW_UPS`
(int ≥ 0, default 1; 0 = off).
