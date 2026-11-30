# London Stage

Daily-updated listings of professional London theatre (West End, off-West End, fringe).

- `scraper/scrape.py` – daily scraper. Writes `docs/shows.json`, `docs/coverage.json`, `docs/img/*.webp`.
- `scraper/venues.csv` – venue list (seeded from Wikipedia's list of London theatres). Columns: `name,tier,area,url,status`.
  `tier` = WE / OWE / FR. `status` = pro / amateur (amateur venues are never listed). `url` = venue homepage; blank = covered only via the aggregator.
- `docs/index.html` – the static site (GitHub Pages: Settings → Pages → branch `main`, folder `/docs`).
- `.github/workflows/daily.yml` – runs the scraper every morning and commits the results.

## Run locally
    pip install -r scraper/requirements.txt
    python scraper/test_scrape.py      # offline tests
    python scraper/scrape.py           # live scrape (needs network)
    python -m http.server -d docs      # preview at localhost:8000

## Growing coverage (the important bit)
After each run read `docs/coverage.json`:
- `venues_without_url` – find their site, add the url to `venues.csv`.
- `venue_errors` – "reachable but no events parsed" means the site has no schema.org markup; write an adapter
  (a function returning the same event dicts as `jsonld_events`) and call it from `crawl_venue`.
- `unmatched_venue_names_from_aggregator` – venues the aggregator knows that aren't in `venues.csv`; add them with the right tier.

## Before you publish
- Set a real contact in `UA` in `scrape.py`.
- Check each source's terms. The ianVisits calendar is one person's site: ask permission, and keep the attribution in the footer.
- Posters are the producers' copyright. Thumbnails are small and link back to the show, but get comfortable with that or use venue-supplied press images.
- Amateur filtering: whole venues via `status=amateur`, plus a keyword filter (`AMATEUR_RE`). Mixed venues need spot checks.
