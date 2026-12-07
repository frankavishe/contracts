# friction — Friction-Spotting Lead Scraper

Finds businesses with measurable digital gaps (no website, slow mobile pages, no online booking, …)
and turns them into evidence-backed leads. Built with GitHub Spec Kit in small phases. See `specs/`
and `.specify/memory/constitution.md`.

## Setup
```powershell
uv sync
Copy-Item .env.example .env   # set GOOGLE_PLACES_API_KEY (Places API (New) enabled)
uv run pytest
```

## Usage (Phase 1 — discovery)
```powershell
uv run friction discover clinic --location "Dar es Salaam" --limit 5
uv run friction leads
uv run friction runs
```

## Phases
1. `001-discovery`: Google Places discovery into SQLite ✅
2. `002-site-health`: website and SSL checks
3. `003-pagespeed`: mobile performance
4. `004-conversion-dom`: booking, WhatsApp and stack detection with Playwright
5. `005-scoring-export`: ranked CSV with outreach drafts
6. `006-dashboard`: review UI
