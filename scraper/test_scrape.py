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
shows, unmatched, rej = S.merge(a + ev + [old], V, today=dt.date(2026, 11, 30))
titles = {s["title"] for s in shows}
assert titles == {"Titanique", "Nero"}, titles                       # amateur + expired removed
nero = next(s for s in shows if s["title"] == "Nero")
assert nero["tier"] == "FR" and nero["start"] == dt.date(2026, 11, 2) and nero["end"] == dt.date(2026, 12, 5)
assert next(s for s in shows if s["title"] == "Titanique")["tier"] == "WE"

# ---- classification: films, workshops, other ----
C = lambda title, **kw: S.classify(dict(title=title, **kw))[0]
assert C("Primetime (15)") == "film" and C("Nosferatu screening") == "film"
assert C("Hamlet", url="https://x.test/film/hamlet") == "film"
assert C("Anything", etype="ScreeningEvent") == "film"
assert C("Producer's Bootcamp") == "workshop" and C("Acting Masterclass") == "workshop"
assert C("Playwriting workshop", url="https://x.test/whats-on/play-workshop") == "workshop"
assert C("Symphony Night") == "other" and C("Lunchtime concert") == "other"
# stage adaptations that merely mention a film stay as shows
assert C("My Neighbour Totoro", desc="A stage adaptation of the iconic animated film.") == "show"
assert C("Stranger Things: The First Shadow", desc="A stage prequel to the series.") == "show"
assert C("Titanique") == "show"

# overrides always win
ovr = S.load_overrides()
assert S.override_for("Primetime", ovr) == "film" and S.override_for("Producers Bootcamp", ovr) == "workshop"

def E(title, venue, **kw):
    return dict(title=title, venue=venue, start=None, end=dt.date(2027, 1, 31), url=kw.pop("url", None), img=None,
                desc="", genre="", source=kw.pop("source", "venue"), **kw)
T = dt.date(2026, 11, 30)
shows, _, rej = S.merge([E("Primetime", "Kiln Theatre"), E("Producer's Bootcamp", "Soho Theatre"), E("A Real Play", "Kiln Theatre")], V, today=T, overrides=ovr)
assert {x["title"] for x in shows} == {"Producer's Bootcamp", "A Real Play"}
assert next(x for x in shows if x["title"] == "Producer's Bootcamp")["kind"] == "workshop"
assert [r["title"] for r in rej] == ["Primetime"]

# ---- venues that share a website ----
group = [v for v in V if v["url"] == "https://sohotheatre.com"]
assert [v["name"] for v in group] == ["Soho Theatre", "Soho Theatre Walthamstow"]
assert S.assign_venue(E("X", "Soho Theatre Walthamstow"), group)[0]["name"] == "Soho Theatre Walthamstow"
assert S.assign_venue(E("X", "Soho Theatre"), group)[0]["name"] == "Soho Theatre"
assert S.assign_venue(E("X", None, url="https://sohotheatre.com/walthamstow/x"), group)[0]["name"] == "Soho Theatre Walthamstow"
assert S.assign_venue(E("X", None), group) == (group[0], False)          # unknown -> first venue, flagged uncertain

# unknown location + calendar says Walthamstow -> Walthamstow, listed once
names = [v["name"] for v in group]
ev1 = E("Exquisite Corpse", "Soho Theatre", certain=False, group=names)
cal = E("Exquisite Corpse", "Soho Theatre Walthamstow", source="ianvisits")
shows, _, _ = S.merge([ev1, cal], V, today=T)
assert [(x["title"], x["venue"]) for x in shows] == [("Exquisite Corpse", "Soho Theatre Walthamstow")], shows

# same show wrongly present at both venues with overlapping dates -> collapsed to one
d1 = E("Dup Show", "Soho Theatre", certain=True, group=names)
d2 = E("Dup Show", "Soho Theatre Walthamstow", certain=True, group=names)
shows, _, _ = S.merge([d1, d2], V, today=T)
assert len(shows) == 1 and shows[0]["venue"] == "Soho Theatre", shows

# ---- performance times, weekly schedule, typical times ----
assert S.times_in("Evenings 7.30pm, Saturday matinee 2:30 pm, doors 19:00") == ["14:30", "19:00", "19:30"]
assert S.times_in("12pm and 12am") == ["00:00", "12:00"] and S.times_in("price £12.50") == []
assert S.hhmm("2026-12-01T19:30:00+00:00") == "19:30" and S.hhmm("2026-12-01") is None and S.hhmm("2026-12-01T00:00") is None
def P(d, tm, venue="Almeida Theatre", end=None):
    return dict(title="Hamlet", venue=venue, start=dt.date.fromisoformat(d), end=dt.date.fromisoformat(end or d), time=tm,
                url=None, img=None, desc="", genre="", source="venue")
evs = [P("2026-12-01", "19:30"), P("2026-12-02", "19:30"), P("2026-12-05", "14:30"), P("2026-12-05", "19:30"), P("2026-12-08", "19:30")]
shows, _, _ = S.merge(evs, V, today=T)
h = shows[0]
assert h["perf_dates"] == ["2026-12-01", "2026-12-02", "2026-12-05", "2026-12-08"]
assert h["schedule"]["1"] == ["19:30"] and h["schedule"]["5"] == ["14:30", "19:30"]      # Tue, Sat
assert h["start"] == dt.date(2026, 12, 1) and h["end"] == dt.date(2026, 12, 8)
# a whole-run row: the time is typical, not a performance date
shows, _, _ = S.merge([P("2026-11-02", "19:30", end="2027-01-10")], V, today=T)
assert shows[0]["perf_dates"] == [] and shows[0]["typical_times"] == ["19:30"] and shows[0]["end"] == dt.date(2027, 1, 10)
# page-text fallback
og = S.og_event(BeautifulSoup("<title>Nero | Venue</title><body>Wed-Sat 7.30pm, 2 Dec 2026 - 9 Jan 2027</body>", "html.parser"), "https://v.test/n")
assert og["times"] == ["19:30"]
print("all tests passed")
