# CLI Contract: `friction` (Phase 8 additions)

## `friction suppress add VALUE [--reason R] [--note TEXT] [--company ID]`
- `VALUE`: an email address (a `mailto:` prefix and `?…` query are removed) or a bare domain
  (research R2). `--reason`: `opt_out`, `bounce` or `manual` (default `manual`). `--note`: at most
  500 characters. `--company`: the lead it came from.
- Added: prints `Suppressed <kind> <value> (<reason>).` For a domain it then prints the
  `domain_warning` text (research R8). Exit 0.
- Already on the list: prints `Already suppressed: <value> (<reason>, added <YYYY-MM-DD>). Nothing
  changed.` Exit 0.
- Invalid value, unknown reason, note too long or unknown lead id: prints `Not added: <message>` and
  exits 2. Nothing is stored.

## `friction suppress list [--limit N]`
- Table `value, type, reason, note, company_id, added` (UTC date), newest first. `--limit` default
  200.
- Empty: prints `The suppression list is empty.` Exit 0.

## `friction suppress remove VALUE`
- `VALUE` is normalised as for `add`. Removed: prints `Removed <value> from the suppression list.`
  Exit 0.
- Not on the list (or invalid): prints `Not on the suppression list: <value>` and exits 2.

## `friction emails [--company ID] [--limit N]` (changed)
- Gains a `suppressed` column: the matching entry's reason, or empty.

## `friction send --company ID [--to ADDR] …` (changed)
- Without `--to`: uses the best found email that is not suppressed, and prints
  `To address found on <source_url> (<method>).` as before.
- Without `--to`, when found emails exist but all are suppressed: prints `Not sent: Every contact
  email found for this lead is suppressed. Use --to.` and exits 2.
- Without `--to` and no found emails: unchanged (`… No contact email found for this lead. Use --to.`,
  exit 2).
- A suppressed recipient (given or found): prints `Not sent: <ADDR> is on the suppression list
  (<kind> <value>, <reason>, added <YYYY-MM-DD>).` and exits 2. Nothing is sent or stored. The same
  refusal applies at the moment of sending, after confirmation.
