"""Offline tests (no network): python scraper/test_scrape.py"""
import datetime as dt, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import scrape as S
from bs4 import BeautifulSoup

# dates
assert S.dates_in("12 Nov – 5 Dec 2026") == [dt.date(2026, 11, 12), dt.date(2026, 12, 5)]
assert S.dates_in("Booking to: 3rd January 2027") == [dt.date(2027, 1, 3)]
assert S.dates_in("5 Marketing Street") == []                      # month words must be exact

# JSON-LD (venue sites)
ld = '''<script type="application/ld+json">{"@context":"https://schema.org","@graph":[
 {"@type":"TheaterEvent","name":"Nero","startDate":"2026-11-02T19:30","endDate":"2026-12-05",
  "location":{"@type":"Place","name":"Southwark Playhouse Elephant"},"image":["/p/nero.jpg"],"url":"/whats-on/nero"},
 {"@type":"Event","name":"Nero","startDate":"2026-11-03T14:30","location":{"name":"Southwark Playhouse Elephant"}}]}</script>'''
ev = S.jsonld_events(BeautifulSoup(ld, "html.parser"), "https://venue.test/")
assert len(ev) == 2 and ev[0]["img"] == "https://venue.test/p/nero.jpg" and ev[0]["end"] == dt.date(2026, 12, 5)

# ianVisits-style calendar page (flat h3 / hr structure)
html = '''<main><h3><a href="https://www.ianvisits.co.uk/calendar/titanique-1/">Titanique</a></h3>
<p>Titanique <img src="https://cdn.test/t-150x150.jpg">A hilarious reimagining of Titanic set to Celine Dion hits.</p>
<p><a href="/x">Read more ›</a></p>
<p>Booking to: 3rd January 2027<br>Criterion Theatre<br><a href="/calendar/theatre/genre/Musical/">Musical</a></p><hr>
<h3><a href="https://www.ianvisits.co.uk/calendar/amdram-2/">Pirates (Anytown Operatic Society)</a></h3>
<p>An amateur production.</p><p>Booking to: 9th January 2027<br>Questors Theatre, Ealing<br></p><hr></main>'''
a = S.parse_ianvisits(html, "https://www.ianvisits.co.uk/")
assert a[0]["title"] == "Titanique" and a[0]["venue"] == "Criterion Theatre" and a[0]["genre"] == "Musical"
assert a[0]["end"] == dt.date(2027, 1, 3) and a[0]["img"] == "https://cdn.test/t-150x150.jpg"

# merge: venue match, amateur removal, expiry, run-collapsing, venue-site priority
V = S.load_venues()
assert S.match_venue("Lyric Theatre Shaftesbury Avenue", V)["name"] == "Lyric Theatre"
assert S.match_venue("St Martins Theatre", V)["name"] == "St Martin's Theatre"
assert S.match_venue("Other Palace", V)["name"] == "Other Palace"
for e in a: e["source"] = "ianvisits"
for e in ev: e["source"], e["venue"] = "venue", "Southwark Playhouse Elephant"
old = dict(title="Old Show", venue="Almeida Theatre", start=None, end=dt.date(2020, 1, 1), url=None, img=None, desc="", genre="", source="ianvisits")
shows, unmatched = S.merge(a + ev + [old], V, today=dt.date(2026, 11, 30))
titles = {s["title"] for s in shows}
assert titles == {"Titanique", "Nero"}, titles                       # amateur + expired removed
nero = next(s for s in shows if s["title"] == "Nero")
assert nero["tier"] == "FR" and nero["start"] == dt.date(2026, 11, 2) and nero["end"] == dt.date(2026, 12, 5)
assert next(s for s in shows if s["title"] == "Titanique")["tier"] == "WE"
print("all tests passed")
