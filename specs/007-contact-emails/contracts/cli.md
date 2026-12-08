# CLI Contract: `friction` (Phase 7 additions)

## `friction audit` (changed)
- Also collects contact emails for each audited lead (research R5, R6). Options are unchanged.
- The summary line gains `emails=<n>`: addresses stored by this run.
- Contact-page failures appear in `Notes:` as `#<id>: contact page <url>: <reason>`. They do not
  count as skipped.

## `friction emails [--company ID] [--limit N]`
- Lists stored addresses: `company_id`, `name`, `address`, `method`, `source`, ordered by company
  then rank. `--limit` (default 50) caps the number of rows.
- With `--company`, only that lead. With no rows, prints
  `No contact emails stored. Run friction audit (use --force for leads audited before this phase).`
- Exit code 0.

## `friction send --company ID [--to ADDR] [--subject S] [--again] [--yes]` (changed)
- `--to` is optional. When omitted, the best found email is used and
  `To address found on <source_url> (<method>).` is printed before the message.
- When omitted and the lead has no found email: prints
  `Not sent: No contact email found for this lead. Use --to.` and exits 2. Nothing is stored.
- Everything else (confirmation, checks, exit codes) is as in Phase 6.
