# Research: Lead Discovery

## R1. Which Google Places endpoint?
- **Decision**: Places API (New) Text Search, `POST https://places.googleapis.com/v1/places:searchText`,
  authenticated with the `X-Goog-Api-Key` header. The `X-Goog-FieldMask` header selects the fields.
- **Rationale**: Text Search takes free-text queries such as "clinic in Dar es Salaam". With a field
  mask it also returns contact fields (`websiteUri`, `nationalPhoneNumber`, `internationalPhoneNumber`),
  `rating`, `userRatingCount`, `googleMapsUri`, `businessStatus`, `location`, `primaryType` and
  `types`. That removes the N extra Place Details calls the original plan had.
- **Alternatives**: Legacy Places API (Text Search plus Details) is deprecated for new projects and
  needs one Details call per place. Nearby Search (New) needs coordinates and a radius, which fits
  less well with typed locations. SerpApi/Outscraper are paid third-party services and were rejected
  under Principle I.
- **Cost note**: Asking for contact fields bills at the higher (Enterprise) Text Search SKU, once per
  page. That is still cheaper than one Details call per place.

## R2. Pagination
- **Decision**: Send `pageSize: 20` and follow `nextPageToken` (passed as `pageToken` along with the
  same `textQuery`) until there is no token, the user's `--limit` is reached, or 3 pages have been
  fetched. The API returns at most 60 results.
- Wait about 1 s between page requests (the pacer) to stay polite and to avoid token-not-ready errors.

## R3. Field mask
`places.id,places.displayName,places.formattedAddress,places.primaryType,places.primaryTypeDisplayName,
places.nationalPhoneNumber,places.internationalPhoneNumber,places.websiteUri,places.rating,
places.userRatingCount,places.googleMapsUri,places.businessStatus,places.location,nextPageToken`

## R4. Retry and rate limiting
- **Decision**: A small in-house helper. A `Pacer` enforces a minimum interval between calls.
  `request_with_retry` retries 429, 500, 502, 503 and 504 with exponential backoff (1, 2, 4 s, plus
  `Retry-After` if present) and makes at most 4 attempts. It does not retry 400/403 (bad request or key).
- **Alternatives**: `tenacity` would add a dependency for about 20 lines of logic.

## R5. Storage and ORM
- **Decision**: SQLModel on SQLite. `SQLModel.metadata.create_all` runs on startup. There are no
  migrations in v1 (YAGNI). Alembic can be added once the schema stabilises.
- Upsert: select by `place_id`, then update the fields or insert. At this scale it is simple and portable.

## R6. Config and secrets
- **Decision**: `pydantic-settings` reads `.env` and the environment. `GOOGLE_PLACES_API_KEY` is a
  `SecretStr`, so it never shows in reprs or logs. Both `.env` and `friction.db` are gitignored.

## R7. Language for the query
- **Decision**: `textQuery = f"{keyword} in {location}"`, with `languageCode="en"`. A
  `--region` option defaults to `tz` and becomes `regionCode`, which biases results toward Tanzania.
