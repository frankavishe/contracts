# CLI Contract: `friction`

## `friction discover KEYWORD --location TEXT [--limit N] [--region CC]`
- KEYWORD (required): for example `clinic`.
- `--location/-l` (required): for example `"Dar es Salaam"`.
- `--limit/-n` (default 60, max 60): the maximum number of places to fetch.
- `--region` (default `tz`): a CLDR region code that biases results.
- Exit 0 on success, with this summary line printed to stdout:
  `Run #<id>: found=<n> new=<n> updated=<n> skipped=<n>`
- Exit 2 if `GOOGLE_PLACES_API_KEY` is missing. The message names the variable; no request is made.
- Exit 1 on an API failure. The run is stored as `failed` and the error goes to stderr.

## `friction leads [--limit N] [--all]`
- Prints a table: id, name, rating, reviews, website (or `—`), phone. Rows are sorted by
  review_count descending.
- `CLOSED_PERMANENTLY` companies are hidden unless `--all` is given.

## `friction runs [--limit N]`
- Prints the most recent runs: id, stage, query, location, started, status, found/new/updated.

## Configuration (env or `.env`)
- `GOOGLE_PLACES_API_KEY` (required for `discover`)
- `FRICTION_DB` (default `friction.db`)
- `FRICTION_MIN_INTERVAL` (seconds between API calls, default 1.0)
