# CLI Contract: `friction` (Phase 9 additions)

User text is printed with `markup=False`. No command here sends, deletes or flags mail.

## `friction inbox check [--since YYYY-MM-DD] [--limit N]`
- `--since`: read messages received on or after this date. Default: the date of the earliest sent
  outreach message. `--limit`: at most N messages, oldest first, default 500, min 1.
- Missing settings: prints `Inbox not configured: missing <NAME>, <NAME>.` (names only) and exits
  2. Nothing is stored, no run.
- No outreach sent yet (and no `--since`): prints `No outreach sent yet; nothing to match.` and
  exits 0. No run.
- Success: prints
  ```
  Inbox checked (run #<id>): <read> read, <already_processed> already processed.
    bounces <n>, soft bounces <n>, opt-outs <n>, auto-replies <n>, replies <n>, unmatched <n>
    suppressed <n> new, <n> already suppressed
  ```
  and then one line per newly suppressed value: `  Suppressed <value> (<reason>, lead #<id>).`
  Exit 0.
- Mailbox error (connection, login, TLS): prints `Inbox check failed: <scrubbed error>` and exits
  2. The run is recorded as failed. Messages handled before the error stay handled.

## `friction inbox list [--company ID] [--limit/-n N]`
- Table `received, lead, kind, from, subject, excerpt, suppressed` (received in UTC `YYYY-MM-DD
  HH:MM`, excerpt cut to 60 characters), newest first, matched rows only. `--company` filters to
  one lead. `--limit` default 50.
- Empty: prints `No inbox messages recorded.` Exit 0.
- Unknown `--company`: prints `Unknown lead: <ID>` and exits 2.

## `friction runs` (unchanged)
- `inbox` runs appear with stage `inbox`.
