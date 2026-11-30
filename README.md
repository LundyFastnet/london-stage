# London Theatre Listings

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

## How scale is decided (West End / Off-West End / Fringe)
It is set by hand, per venue, in the `tier` column of `scraper/venues.csv`. Rough rules used:
- **WE** – the commercial "theatreland" houses in Wikipedia's West End list, plus other commercial productions in the centre (Kit Kat Club, Hippodrome, etc.).
- **OFF** (`OWE`) – larger or well-established non-West-End venues: subsidised/producing houses (Almeida, Donmar, Royal Court, Bush, Hampstead, Kiln, Young Vic, Old Vic, National, Barbican), and mid-size venues of roughly 200+ seats.
- **FR** – small venues, generally under about 200 seats: pub theatres, studios and new-writing spaces.
It is a judgement call, so change any venue by editing its row. A show gets the scale of the venue it is at, so a fringe hit that transfers to the West End becomes West End.

## What is left off the site
`scraper/scrape.py` classifies every listing as show, workshop/talk, film or other (music, exhibitions). Films and "other" are dropped;
workshops go to the Workshops & Talks tab. Each run writes `docs/rejected.json` listing what was dropped and why.
Wrong call? Add a row to `scraper/overrides.csv` (`title_contains,action,note`; action = show / workshop / film / other / hide).

## Venues that share a website
Soho Theatre / Soho Theatre Walthamstow, Southwark Playhouse Borough / Elephant and Barbican Theatre / The Pit share a site.
Each listing is assigned to exactly one venue: by the venue named in the page data, then by distinguishing words in the URL or title,
then by the calendar's venue; if still unknown it goes to the first venue listed.

## Dates, times and "on today"
Start/end dates and performance times are only as good as the source. Venue sites that publish schema.org event data give exact
performances, from which the site shows a weekly pattern ("Tue–Fri 7:30pm · Sat 2:30pm, 7:30pm") and can say "On today". Where only a
run's dates are known the badge says "Probably on today", and where no times are published the card says "Performance times: see venue".

## Venue suggestion box
The Venues tab has a suggestion form that is hidden until you set `SUGGEST_URL` near the top of the script in `docs/index.html`.
Create a free form at formspree.io (it emails you each suggestion), then paste its URL there. Suggested venues are added by editing `scraper/venues.csv`.
