#!/usr/bin/env python3
"""London professional-theatre scraper. Run daily:  python scraper/scrape.py

Writes docs/shows.json, docs/coverage.json and docs/img/*.webp (thumbnails).
Sources: (1) every venue in scraper/venues.csv that has a url (JSON-LD events,
then og: tags on event pages); (2) the ianVisits theatre calendar as a catch-all
for venues without a url. Respects robots.txt, 1 request/second/host.
"""
import asyncio, csv, difflib, hashlib, io, json, re, sys, urllib.robotparser
import datetime as dt
from pathlib import Path
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "docs"
UA = "LondonStageBot/1.0 (daily theatre listings aggregator; contact: lundy.fastnet.germanbight@proton.me)"
THUMB = (96, 128)            # stored size; shown at 48x64 css px
TODAY = dt.date.today()
MAX_DETAIL_PAGES = 25        # event pages followed per venue
AGG_DAYS = range(0, 91, 7)   # ianVisits date pages sampled: today, +7d, ...

AMATEUR_RE = re.compile(r"\b(amateur|am[- ]?dram|youth theatre|operatic society|dramatic society|drama society|community production|school production)\b", re.I)
LISTING_RE = re.compile(r"what.?s[- ]?on|shows?\b|events?\b|productions?|performances?|season|tickets|calendar|programme", re.I)
EVENT_LINK_RE = re.compile(r"/(whats-on|what-s-on|shows?|events?|productions?|plays?|performances?)/[^/?#]+", re.I)
MONTH = r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
DATE_RE = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+" + MONTH + r"\b\.?(?:,?\s+(\d{4}))?", re.I)
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
TYPE_RX = [("Panto", r"\bpanto|pantomime"), ("Opera", r"\bopera\b"), ("Dance", r"\bballet\b|\bdance\b"),
           ("Comedy", r"comedy|stand-?up|improvis"), ("Immersive", r"immersive"), ("Musical", r"\bmusical\b")]


# ---------- helpers ----------
def clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()

def norm(s):
    s = clean(s).lower()
    s = re.sub(r"['’`]", "", s)
    s = re.sub(r"[^a-z0-9@ ]", " ", s)
    s = re.sub(r"\b(the|theatre|theater|at)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def dates_in(text):
    raw = []
    for d, m, y in DATE_RE.findall(text or ""):
        raw.append([int(d), MONTHS[m[:3].lower()], int(y) if y else None])
    year = None
    for r in reversed(raw):                      # "12 Nov - 5 Dec 2026": back-fill the year
        if r[2]: year = r[2]
        elif year: r[2] = year
    out = []
    for d, mo, y in raw:
        try: out.append(dt.date(y or TODAY.year, mo, d))
        except ValueError: pass
    return out

def iso(v):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(v or ""))
    try: return dt.date(*map(int, m.groups())) if m else None
    except ValueError: return None

def guess_type(s):
    for k, rx in TYPE_RX:
        if re.search(rx, (s or "").lower()): return k
    return "Play"

def first_img(v, base):
    if isinstance(v, list): v = v[0] if v else None
    if isinstance(v, dict): v = v.get("url")
    return urljoin(base, v) if isinstance(v, str) and v else None


# ---------- parsers ----------
def _walk(o):
    if isinstance(o, list):
        for x in o: yield from _walk(x)
    elif isinstance(o, dict):
        yield o
        for v in o.values():
            if isinstance(v, (list, dict)): yield from _walk(v)

def jsonld_events(soup, base):
    out = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try: data = json.loads(tag.string or "")
        except Exception: continue
        for o in _walk(data):
            t = o.get("@type"); t = " ".join(t) if isinstance(t, list) else str(t or "")
            if "Event" not in t or not o.get("name"): continue
            loc = o.get("location"); loc = loc[0] if isinstance(loc, list) and loc else loc
            out.append(dict(title=clean(o["name"]), venue=loc.get("name") if isinstance(loc, dict) else None,
                            start=iso(o.get("startDate")), end=iso(o.get("endDate")),
                            url=urljoin(base, o["url"]) if o.get("url") else base,
                            img=first_img(o.get("image"), base), desc=clean(o.get("description")), genre=""))
    return out

def og_event(soup, base):
    """Fallback for event pages without JSON-LD: og:title/og:image + any dates in the page text."""
    g = lambda p: (soup.find("meta", property=p) or {}).get("content")
    title = clean(g("og:title") or (soup.title.string if soup.title else ""))
    ds = dates_in(soup.get_text(" ")[:4000])
    if not title or not ds: return None
    return dict(title=re.split(r"\s[|–-]\s", title)[0], venue=None, start=min(ds), end=max(ds),
                url=base, img=first_img(g("og:image"), base), desc=clean(g("og:description")), genre="")

def parse_ianvisits(html, base):
    """ianVisits calendar: each show is an <h3><a>Title</a></h3> followed by image, blurb,
    'Booking to: <date>', 'Venue, Area' and a genre link."""
    soup, out = BeautifulSoup(html, "html.parser"), []
    for h in soup.find_all("h3"):
        a = h.find("a", href=True)
        if not a or "/calendar/" not in a["href"]: continue
        cont = h
        while cont.parent is not None and cont.parent.name not in ("body", "main", "[document]") \
                and len(cont.parent.find_all("h3")) == 1:
            cont = cont.parent
        if cont is not h: frag = cont
        else:
            parts = []
            for s in h.next_siblings:
                if getattr(s, "name", None) in ("h2", "h3", "hr"): break
                parts.append(str(s))
            frag = BeautifulSoup("".join(parts), "html.parser")
        lines = [l.strip() for l in frag.get_text("\n").split("\n") if l.strip()]
        end = venue = None
        for i, l in enumerate(lines):
            if l.lower().startswith("booking to"):
                ds = dates_in(l); end = ds[-1] if ds else None
                venue = lines[i + 1] if i + 1 < len(lines) else None
                break
        if not end or not venue: continue
        g = frag.find("a", href=re.compile(r"/genre/"))
        im = frag.find("img")
        desc = max((l for l in lines if not l.lower().startswith(("booking", "read more"))), key=len, default="")
        title = clean(a.get_text())
        out.append(dict(title=title, venue=venue.split(",")[0].strip(), start=None, end=end,
                        url=urljoin(base, a["href"]), desc=desc if desc != title else "",
                        img=urljoin(base, im.get("src") or im.get("data-src")) if im else None,
                        genre=clean(g.get_text()) if g else ""))
    return out


# ---------- polite fetcher ----------
class Fetcher:
    def __init__(self, client):
        self.c, self.robots, self.locks, self.sem = client, {}, {}, asyncio.Semaphore(8)

    async def allowed(self, url):
        p = urlparse(url); root = f"{p.scheme}://{p.netloc}"
        if root not in self.robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = await self.c.get(root + "/robots.txt", timeout=10, follow_redirects=True)
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except Exception: rp.parse([])
            self.robots[root] = rp
        return self.robots[root].can_fetch(UA, url)

    async def get(self, url, binary=False):
        if not await self.allowed(url): return None
        lock = self.locks.setdefault(urlparse(url).netloc, asyncio.Lock())
        async with lock, self.sem:
            await asyncio.sleep(1.0)
            for _ in range(2):
                try:
                    r = await self.c.get(url, timeout=20, follow_redirects=True)
                    if r.status_code == 200: return r.content if binary else r.text
                except Exception: pass
        return None


# ---------- crawling ----------
async def crawl_venue(f, v, venues):
    base, events = v["url"], []
    html = await f.get(base)
    if not html: return events, "unreachable or blocked by robots.txt"
    soup = BeautifulSoup(html, "html.parser")
    events += jsonld_events(soup, base)
    host, listing, detail = urlparse(base).netloc, [], []
    def harvest(s, page_url):
        for a in s.find_all("a", href=True):
            u = urljoin(page_url, a["href"]).split("#")[0].split("?")[0]
            if urlparse(u).netloc != host or u == base: continue
            if EVENT_LINK_RE.search(u) and u not in detail: detail.append(u)
            elif LISTING_RE.search(a.get_text(" ") + " " + u) and u not in listing: listing.append(u)
    harvest(soup, base)
    for u in listing[:5]:
        h = await f.get(u)
        if h:
            s = BeautifulSoup(h, "html.parser"); events += jsonld_events(s, u); harvest(s, u)
    got = {e["title"].lower() for e in events}
    async def one(u):
        h = await f.get(u)
        if not h: return []
        s = BeautifulSoup(h, "html.parser")
        ev = jsonld_events(s, u) or ([og_event(s, u)] if og_event(s, u) else [])
        return ev
    for evs in await asyncio.gather(*[one(u) for u in detail[:MAX_DETAIL_PAGES]]):
        events += [e for e in evs if e["title"].lower() not in got]
    same_site = [x for x in venues if x["url"] == v["url"]]      # e.g. Southwark Playhouse Borough vs Elephant
    for e in events:
        m = match_venue(e.get("venue"), same_site)
        e["venue"], e["source"] = (m or v)["name"], "venue"
    return events, None if events else "reachable but no events parsed (needs a custom adapter)"

async def crawl_ianvisits(f):
    events = []
    for n in AGG_DAYS:
        d = TODAY + dt.timedelta(days=n)
        url = f"https://www.ianvisits.co.uk/calendar/date/{d:%Y/%m/%d}/theatre/"
        html = await f.get(url)
        if html: events += parse_ianvisits(html, url)
    for e in events: e["source"] = "ianvisits"
    return events


# ---------- merge ----------
def load_venues():
    with open(ROOT / "scraper" / "venues.csv", newline="", encoding="utf-8") as fh:
        return [{**r, "key": norm(r["name"])} for r in csv.DictReader(fh)]

def match_venue(name, venues):
    k = norm(name)
    if not k: return None
    for v in venues:
        if v["key"] == k: return v
    inside = [v for v in venues if len(v["key"]) >= 4 and k.startswith(v["key"] + " ")]
    if inside: return max(inside, key=lambda v: len(v["key"]))
    best = difflib.get_close_matches(k, [v["key"] for v in venues], n=1, cutoff=0.85)
    return next((v for v in venues if v["key"] == best[0]), None) if best else None

def merge(events, venues, today=TODAY):
    shows, unmatched = {}, set()
    for e in sorted(events, key=lambda e: e["source"] != "venue"):    # venue-site data wins
        v = match_venue(e.get("venue"), venues)
        if v is None: unmatched.add(clean(e.get("venue")))
        if v and v["status"] == "amateur": continue
        if AMATEUR_RE.search(e["title"] + " " + e.get("desc", "")): continue
        vname = v["name"] if v else clean(e.get("venue"))
        k = (norm(e["title"]), norm(vname))
        s = shows.get(k)
        if not s:
            s = shows[k] = dict(title=e["title"], venue=vname, area=v["area"] if v else "", tier=v["tier"] if v else "UN",
                                type=(e.get("genre") or guess_type(e["title"] + " " + e.get("desc", ""))).replace(" Theatre", ""),
                                start=e.get("start"), end=e.get("end"), url=e.get("url"), img=e.get("img"), source=e["source"])
        else:                                   # collapse per-performance rows into one run
            for f_, fn in (("start", min), ("end", max)):
                vals = [x for x in (s[f_], e.get(f_)) if x]
                s[f_] = fn(vals) if vals else None
            s["img"] = s["img"] or e.get("img"); s["url"] = s["url"] or e.get("url")
    keep = []
    for s in shows.values():
        last = s["end"] or s["start"]
        if last is None or last < today: continue
        if s["start"] and s["start"] > today + dt.timedelta(days=400): continue
        keep.append(s)
    return sorted(keep, key=lambda s: s["title"].lower()), sorted(x for x in unmatched if x)


# ---------- thumbnails ----------
async def thumb(f, url):
    from PIL import Image, ImageOps
    name = hashlib.sha1(url.encode()).hexdigest()[:12] + ".webp"
    p = SITE / "img" / name
    if p.exists(): return "img/" + name
    data = await f.get(url, binary=True)
    if not data: return None
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
        ImageOps.fit(im, THUMB, Image.LANCZOS, centering=(0.5, 0.35)).save(p, "WEBP", quality=70)
        return "img/" + name
    except Exception: return None


async def main():
    import httpx
    (SITE / "img").mkdir(parents=True, exist_ok=True)
    venues = load_venues()
    errors, counts, events = {}, {}, []
    async with httpx.AsyncClient(headers={"User-Agent": UA}) as client:
        f = Fetcher(client)
        targets = [v for v in venues if v["url"] and v["status"] != "amateur"]
        seen = {}                                   # venues sharing a site (e.g. Southwark Playhouse) crawl once
        async def run(v):
            if v["url"] in seen: return v, seen[v["url"]]
            seen[v["url"]] = await crawl_venue(f, v, venues); return v, seen[v["url"]]
        results = await asyncio.gather(crawl_ianvisits(f), *[run(v) for v in targets])
        events += results[0]
        for v, (evs, err) in results[1:]:
            counts[v["name"]] = len(evs)
            if err: errors[v["name"]] = err
            events += evs
        shows, unmatched = merge(events, venues)
        imgs = await asyncio.gather(*[thumb(f, s["img"]) if s["img"] else asyncio.sleep(0) for s in shows])
    for s, im in zip(shows, imgs):
        s["img"] = im or None
        for k in ("start", "end"): s[k] = s[k].isoformat() if s[k] else None
    used = {s["img"].split("/")[-1] for s in shows if s["img"]}
    for p in (SITE / "img").glob("*.webp"):
        if p.name not in used: p.unlink()
    (SITE / "shows.json").write_text(json.dumps({"generated": TODAY.isoformat(), "count": len(shows), "shows": shows},
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    (SITE / "coverage.json").write_text(json.dumps({
        "generated": TODAY.isoformat(),
        "venues_total": len(venues), "venues_with_url": len(targets),
        "venues_without_url": sorted(v["name"] for v in venues if not v["url"] and v["status"] != "amateur"),
        "venue_errors": errors, "events_per_venue": counts,
        "unmatched_venue_names_from_aggregator": unmatched}, indent=1), encoding="utf-8")
    print(f"{len(shows)} shows, {len(errors)} venues with problems, {len(unmatched)} unmatched venue names")

if __name__ == "__main__":
    asyncio.run(main())
