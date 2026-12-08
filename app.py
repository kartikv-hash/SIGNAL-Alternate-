# Sunstripe Intel - single-file build. Needs only app.py + requirements.txt.

# ======================================================================
# core/sources.py
# ======================================================================
# Source registry.
#
# Every source has:
#   - feeds:    direct RSS/Atom feed URLs (tried first)
#   - fallback: a Google News query used if every direct feed fails or returns nothing
#   - home:     default country used only when an article mentions no country at all
#   - focus:    sectors the outlet mostly covers (used as a weak hint for tagging)
#
# Add or edit sources here; nothing else in the code needs to change.
from urllib.parse import quote_plus

GN_BASE = "https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={gl}:{lang}"


def google_news(query: str, region: str = "US") -> str:
    hl, gl, lang = {"IN": ("en-IN", "IN", "en"), "GB": ("en-GB", "GB", "en")}.get(
        region, ("en-US", "US", "en")
    )
    return GN_BASE.format(q=quote_plus(query), hl=hl, gl=gl, lang=lang)


SOURCES = [
    # ---------------- Trade media: global / US ----------------
    {"name": "pv magazine", "feeds": ["https://www.pv-magazine.com/feed/"],
     "fallback": google_news("site:pv-magazine.com when:7d"), "home": None,
     "focus": ["Solar", "BESS"], "kind": "media"},
    {"name": "pv magazine USA", "feeds": ["https://pv-magazine-usa.com/feed/"],
     "fallback": google_news("site:pv-magazine-usa.com when:7d"), "home": "United States",
     "focus": ["Solar", "BESS"], "kind": "media"},
    {"name": "pv magazine India", "feeds": ["https://www.pv-magazine-india.com/feed/"],
     "fallback": google_news("site:pv-magazine-india.com when:7d", "IN"), "home": "India",
     "focus": ["Solar", "BESS"], "kind": "media"},
    {"name": "Utility Dive", "feeds": ["https://www.utilitydive.com/feeds/news/"],
     "fallback": google_news("site:utilitydive.com when:7d"), "home": "United States",
     "focus": ["Grid"], "kind": "media"},
    {"name": "Energy-Storage.news", "feeds": ["https://www.energy-storage.news/feed/"],
     "fallback": google_news("site:energy-storage.news when:7d"), "home": None,
     "focus": ["BESS"], "kind": "media"},
    {"name": "ESS News", "feeds": ["https://www.ess-news.com/feed/"],
     "fallback": google_news("site:ess-news.com when:7d"), "home": None,
     "focus": ["BESS"], "kind": "media"},
    {"name": "Renewables Now", "feeds": ["https://renewablesnow.com/news/news_feed/?topic=all"],
     "fallback": google_news("site:renewablesnow.com when:7d"), "home": None,
     "focus": [], "kind": "media"},
    {"name": "Canary Media", "feeds": ["https://www.canarymedia.com/rss.rss"],
     "fallback": google_news("site:canarymedia.com when:7d"), "home": "United States",
     "focus": [], "kind": "media"},
    {"name": "Recharge", "feeds": ["https://www.rechargenews.com/rss"],
     "fallback": google_news("site:rechargenews.com when:7d"), "home": None,
     "focus": ["Wind"], "kind": "media"},
    {"name": "Windpower Monthly", "feeds": ["https://www.windpowermonthly.com/rss/news"],
     "fallback": google_news("site:windpowermonthly.com when:7d"), "home": None,
     "focus": ["Wind"], "kind": "media"},
    {"name": "Data Center Dynamics", "feeds": ["https://www.datacenterdynamics.com/en/rss/"],
     "fallback": google_news("site:datacenterdynamics.com when:7d"), "home": None,
     "focus": ["Data Center"], "kind": "media"},
    {"name": "Data Center Knowledge", "feeds": ["https://www.datacenterknowledge.com/rss.xml"],
     "fallback": google_news("site:datacenterknowledge.com when:7d"), "home": None,
     "focus": ["Data Center"], "kind": "media"},

    # ---------------- Trade media: India ----------------
    {"name": "Mercom India", "feeds": ["https://www.mercomindia.com/feed"],
     "fallback": google_news("site:mercomindia.com when:7d", "IN"), "home": "India",
     "focus": [], "kind": "media"},
    {"name": "Saur Energy", "feeds": ["https://www.saurenergy.com/feed"],
     "fallback": google_news("site:saurenergy.com when:7d", "IN"), "home": "India",
     "focus": ["Solar"], "kind": "media"},
    {"name": "EQ Mag Pro", "feeds": ["https://www.eqmagpro.com/feed/"],
     "fallback": google_news("site:eqmagpro.com when:7d", "IN"), "home": "India",
     "focus": ["Solar"], "kind": "media"},

    # ---------------- Tender / RFP intelligence ----------------
    # Official portals (SECI, NTPC) and paid aggregators (TendersOnTime, TendersInfo, IIR)
    # do not publish open feeds, so we track every public mention of their tenders.
    {"name": "SECI tenders", "feeds": [],
     "fallback": google_news('SECI (tender OR RfS OR auction OR bids) when:14d', "IN"),
     "home": "India", "focus": [], "kind": "tender"},
    {"name": "NTPC / NHPC / SJVN tenders", "feeds": [],
     "fallback": google_news('(NTPC OR NHPC OR SJVN OR NGEL) (tender OR bids OR EPC OR BESS) when:14d', "IN"),
     "home": "India", "focus": [], "kind": "tender"},
    {"name": "India state DISCOM tenders", "feeds": [],
     "fallback": google_news('(GUVNL OR MSEDCL OR RUVNL OR NHPC OR "state discom") tender solar OR storage when:14d', "IN"),
     "home": "India", "focus": [], "kind": "tender"},
    {"name": "US utility RFPs", "feeds": [],
     "fallback": google_news('utility "request for proposals" OR "all-source RFP" solar OR storage OR wind when:14d'),
     "home": "United States", "focus": [], "kind": "tender"},
    {"name": "Global storage tenders", "feeds": [],
     "fallback": google_news('battery storage tender OR auction OR RFP when:14d'),
     "home": None, "focus": ["BESS"], "kind": "tender"},
    {"name": "Global wind auctions", "feeds": [],
     "fallback": google_news('offshore OR onshore wind auction OR tender round when:14d'),
     "home": None, "focus": ["Wind"], "kind": "tender"},
    {"name": "Global solar tenders", "feeds": [],
     "fallback": google_news('solar tender OR auction OR RFP MW when:14d'),
     "home": None, "focus": ["Solar"], "kind": "tender"},
    {"name": "Data center power RFPs", "feeds": [],
     "fallback": google_news('data center (RFP OR "large load" OR "power purchase agreement") when:14d'),
     "home": None, "focus": ["Data Center"], "kind": "tender"},

    # ---------------- Market regulation ----------------
    {"name": "FERC / US regulation", "feeds": [],
     "fallback": google_news('FERC (order OR rule) (storage OR interconnection OR "large load" OR transmission) when:14d'),
     "home": "United States", "focus": ["Grid"], "kind": "regulation"},
    {"name": "India regulation (CERC/MNRE)", "feeds": [],
     "fallback": google_news('(CERC OR MNRE OR "Ministry of Power") (order OR guidelines OR notification OR ALMM) when:14d', "IN"),
     "home": "India", "focus": [], "kind": "regulation"},
    {"name": "EU / UK regulation", "feeds": [],
     "fallback": google_news('(Ofgem OR "European Commission" OR ACER) renewable OR storage OR grid rules when:14d', "GB"),
     "home": None, "focus": [], "kind": "regulation"},
]

# Sources the client asked for that are behind logins/paywalls; listed in the UI for transparency.
UNSUPPORTED_DIRECT = {
    "TendersOnTime": "Subscription aggregator - no open feed; tenders tracked via public mentions.",
    "TendersInfo": "Subscription aggregator - no open feed; tenders tracked via public mentions.",
    "Industrial Info Resources (IIR)": "Paid database - connect via their API/licence to add as a source.",
    "SECI portal / NTPC e-tender": "No RSS; tracked via news mentions. Add an official scraper in core/sources.py if licensed.",
}

# ======================================================================
# core/classify.py
# ======================================================================
# Tagging: sector, item type (RFP / regulation / deal / project / news), country, region, capacity.
import re

# ---------------------------------------------------------------- sectors
SECTOR_PATTERNS = {
    "Solar": r"\bsolar\b|photovoltaic|\bpv\b|agrivoltaic|\bmodules?\b|\bwafers?\b|perovskite|\brooftop\b|\bheterojunction\b|\btopcon\b|\bpolysilicon\b",
    "BESS": r"\bbattery\b|\bbatteries\b|\bbess\b|energy storage|\bstorage\b|\bmwh\b|\bgwh\b|\blfp\b|lithium|sodium[- ]ion|flow battery|long[- ]duration",
    "Wind": r"\bwind\b|turbines?\b|offshore wind|onshore wind|\bnacelles?\b|\bblades?\b|\bwindfarm",
    "Data Center": r"data ?cent(er|re)s?\b|datacent(er|re)|hyperscal|large[- ]loads?\b|colocation|\bai campus|\bgpu\b|compute campus|\bai factory",
    "Grid": r"transmission|interconnection|\bgrid\b|substation|\bhvdc\b|\bdiscoms?\b|\butility-scale\b|capacity market",
    "Hydrogen": r"hydrogen|electroly[sz]er",
}
SECTOR_RE = {k: re.compile(v, re.I) for k, v in SECTOR_PATTERNS.items()}
CORE_SECTORS = ["Solar", "BESS", "Wind", "Data Center"]

# ---------------------------------------------------------------- item types (priority order)
TYPE_PATTERNS = [
    ("RFP / Tender", r"\brfps?\b|\brfqs?\b|\brfs\b|request for (proposals?|selection|qualification|information)|\btenders?\b|\btendered\b|"
                     r"\bbids?\b|\bbidding\b|\bbidders?\b|\bauctions?\b|\beoi\b|expression of interest|\bnit\b|solicitation|"
                     r"\bprocurement\b|invites? (bids|proposals|offers)|all-source|\bpre-bid\b|\bL1\b|lowest tariff|winning bid|reverse auction"),
    ("Policy & Regulation", r"regulat|\bferc\b|\bcerc\b|\bserc\b|\bmnre\b|\bpuc\b|\bpsc\b|\bofgem\b|commission (approves|orders|rules)|"
                            r"\bpolic(y|ies)\b|\brules?\b|ministry|legislat|\bbill\b|\bact\b|tax credit|\bira\b|\bitc\b|\bptc\b|net metering|"
                            r"\balmm\b|guidelines|mandate|consultation|tariff order|\bdocket\b|\bsenate\b|\bcongress\b|executive order|\btariffs?\b|\bduty\b"),
    ("Deals & Finance", r"acqui|merger|\bm&a\b|financ|\bfunding\b|raises|\binvest|\bipo\b|\bppa\b|power purchase agreement|offtake|\bstake\b|\bdebt\b|\bloan\b|\bbond\b|\bsells?\b|\bbuys?\b|\bdeals?\b|\bcontracts?\b|\bsigns?\b|\bjoint venture\b|\bpartnership\b"),
    ("Projects", r"\bcommission(s|ed|ing)\b|construction|groundbreak|breaks ground|energi[sz]ed|\bcod\b|operational|approv|\bpermit|online|switched on|completes?|installs?"),
]
TYPE_RE = [(k, re.compile(v, re.I)) for k, v in TYPE_PATTERNS]

# ---------------------------------------------------------------- geography
# country -> (region, aliases)
COUNTRIES = {
    "United States": ("North America", ["united states", "u.s.", "us ", "usa", "america", "ferc", "ercot", "caiso", "pjm", "miso", "nyiso", "spp", "iso-ne", "doe "]),
    "Canada": ("North America", ["canada", "canadian", "ontario", "alberta", "quebec", "british columbia"]),
    "Mexico": ("Latin America", ["mexico", "mexican"]),
    "Brazil": ("Latin America", ["brazil", "brazilian"]),
    "Chile": ("Latin America", ["chile", "chilean"]),
    "Argentina": ("Latin America", ["argentina"]),
    "Colombia": ("Latin America", ["colombia"]),
    "Peru": ("Latin America", ["peru"]),
    "United Kingdom": ("Europe", ["united kingdom", "u.k.", " uk ", "britain", "british", "england", "scotland", "scottish", "wales", "ofgem", "neso"]),
    "Ireland": ("Europe", ["ireland", "irish"]),
    "Germany": ("Europe", ["germany", "german"]),
    "France": ("Europe", ["france", "french"]),
    "Spain": ("Europe", ["spain", "spanish"]),
    "Portugal": ("Europe", ["portugal", "portuguese"]),
    "Italy": ("Europe", ["italy", "italian"]),
    "Netherlands": ("Europe", ["netherlands", "dutch"]),
    "Belgium": ("Europe", ["belgium", "belgian"]),
    "Poland": ("Europe", ["poland", "polish"]),
    "Denmark": ("Europe", ["denmark", "danish"]),
    "Sweden": ("Europe", ["sweden", "swedish"]),
    "Norway": ("Europe", ["norway", "norwegian"]),
    "Finland": ("Europe", ["finland", "finnish"]),
    "Greece": ("Europe", ["greece", "greek"]),
    "Romania": ("Europe", ["romania"]),
    "Bulgaria": ("Europe", ["bulgaria"]),
    "Hungary": ("Europe", ["hungary"]),
    "Austria": ("Europe", ["austria"]),
    "Switzerland": ("Europe", ["switzerland", "swiss"]),
    "Ukraine": ("Europe", ["ukraine"]),
    "Turkey": ("Europe", ["turkey", "türkiye", "turkiye", "turkish"]),
    "India": ("South Asia", ["india", "indian", "seci", "ntpc", "nhpc", "sjvn", "mnre", "cerc", "discom", "rajasthan", "gujarat",
                             "maharashtra", "karnataka", "tamil nadu", "andhra pradesh", "telangana", "madhya pradesh",
                             "uttar pradesh", "punjab", "odisha", "kerala", "haryana", "bihar", "guvnl", "msedcl", "adani", "tata power", "rupee", "crore"]),
    "Pakistan": ("South Asia", ["pakistan"]),
    "Bangladesh": ("South Asia", ["bangladesh"]),
    "Sri Lanka": ("South Asia", ["sri lanka"]),
    "China": ("East Asia", ["china", "chinese", "beijing", "shanghai", "inner mongolia", "xinjiang"]),
    "Japan": ("East Asia", ["japan", "japanese"]),
    "South Korea": ("East Asia", ["south korea", "korea", "korean"]),
    "Taiwan": ("East Asia", ["taiwan"]),
    "Philippines": ("Southeast Asia", ["philippines", "philippine"]),
    "Vietnam": ("Southeast Asia", ["vietnam"]),
    "Indonesia": ("Southeast Asia", ["indonesia"]),
    "Malaysia": ("Southeast Asia", ["malaysia", "johor"]),
    "Singapore": ("Southeast Asia", ["singapore"]),
    "Thailand": ("Southeast Asia", ["thailand", "thai"]),
    "Australia": ("Oceania", ["australia", "australian", "nsw", "new south wales", "victoria", "queensland", "aemo", "capacity investment scheme"]),
    "New Zealand": ("Oceania", ["new zealand"]),
    "Saudi Arabia": ("Middle East", ["saudi"]),
    "United Arab Emirates": ("Middle East", ["uae", "emirates", "abu dhabi", "dubai", "masdar"]),
    "Oman": ("Middle East", ["oman"]),
    "Qatar": ("Middle East", ["qatar"]),
    "Israel": ("Middle East", ["israel"]),
    "Jordan": ("Middle East", ["jordan"]),
    "Egypt": ("Africa", ["egypt"]),
    "Morocco": ("Africa", ["morocco"]),
    "South Africa": ("Africa", ["south africa", "reippp", "eskom"]),
    "Nigeria": ("Africa", ["nigeria"]),
    "Kenya": ("Africa", ["kenya"]),
    "Uzbekistan": ("Central Asia", ["uzbekistan"]),
    "Kazakhstan": ("Central Asia", ["kazakhstan"]),
}
US_STATES = ["alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida",
             "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
             "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska",
             "nevada", "new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio",
             "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas",
             "utah", "vermont", "virginia", "washington state", "west virginia", "wisconsin", "wyoming"]
COUNTRIES["United States"][1].extend(US_STATES)

_ALIAS_RE = {
    c: re.compile(r"(?<![a-z])(" + "|".join(re.escape(a.strip()) for a in aliases) + r")(?![a-z])", re.I)
    for c, (_, aliases) in COUNTRIES.items()
}
# "us"/"uk" need case-sensitive handling to avoid matching the pronoun "us"
_US_UPPER = re.compile(r"\bU\.?S\.?\b(?!\$)")
_UK_UPPER = re.compile(r"\bUK\b")
REGION_OF = {c: r for c, (r, _) in COUNTRIES.items()}
ISO2 = {
    "United States": "US", "Canada": "CA", "Mexico": "MX", "Brazil": "BR", "Chile": "CL", "Argentina": "AR",
    "Colombia": "CO", "Peru": "PE", "United Kingdom": "GB", "Ireland": "IE", "Germany": "DE", "France": "FR",
    "Spain": "ES", "Portugal": "PT", "Italy": "IT", "Netherlands": "NL", "Belgium": "BE", "Poland": "PL",
    "Denmark": "DK", "Sweden": "SE", "Norway": "NO", "Finland": "FI", "Greece": "GR", "Romania": "RO",
    "Bulgaria": "BG", "Hungary": "HU", "Austria": "AT", "Switzerland": "CH", "Ukraine": "UA", "Turkey": "TR",
    "India": "IN", "Pakistan": "PK", "Bangladesh": "BD", "Sri Lanka": "LK", "China": "CN", "Japan": "JP",
    "South Korea": "KR", "Taiwan": "TW", "Philippines": "PH", "Vietnam": "VN", "Indonesia": "ID", "Malaysia": "MY",
    "Singapore": "SG", "Thailand": "TH", "Australia": "AU", "New Zealand": "NZ", "Saudi Arabia": "SA",
    "United Arab Emirates": "AE", "Oman": "OM", "Qatar": "QA", "Israel": "IL", "Jordan": "JO", "Egypt": "EG",
    "Morocco": "MA", "South Africa": "ZA", "Nigeria": "NG", "Kenya": "KE", "Uzbekistan": "UZ", "Kazakhstan": "KZ",
}


def flag(country: str) -> str:
    code = ISO2.get(country)
    return "".join(chr(0x1F1E6 + ord(ch) - 65) for ch in code) if code else "🌐"

# ---------------------------------------------------------------- capacity
CAP_RE = re.compile(r"(\d{1,3}(?:[,\.]\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s?(GWh|MWh|kWh|GW|MW|kW)\b", re.I)
_UNIT_MW = {"gw": 1000, "mw": 1, "kw": 0.001, "gwh": 1000, "mwh": 1, "kwh": 0.001}


def detect_sectors(text: str, focus=None):
    tags = [s for s, rx in SECTOR_RE.items() if rx.search(text)]
    if "Grid" in tags and any(t in tags for t in CORE_SECTORS):
        tags.remove("Grid")          # "grid connection" is context, not a technology, when a core tech is named
    if not tags and focus:
        tags = list(focus)
    return tags or ["General"]


def detect_type(text: str, source_kind: str = "media"):
    for name, rx in TYPE_RE:
        if rx.search(text):
            return name
    if source_kind == "tender":
        return "RFP / Tender"
    if source_kind == "regulation":
        return "Policy & Regulation"
    return "News"


def detect_countries(text: str, home=None):
    found = []
    for c, rx in _ALIAS_RE.items():
        if c in ("United States", "United Kingdom"):
            continue
        if rx.search(text):
            found.append(c)
    us_aliases = [a for a in COUNTRIES["United States"][1] if a.strip() not in ("us", "u.s.")]
    if _US_UPPER.search(text) or re.search(r"(?<![a-z])(" + "|".join(map(re.escape, (a.strip() for a in us_aliases))) + r")(?![a-z])", text, re.I):
        found.append("United States")
    uk_aliases = [a.strip() for a in COUNTRIES["United Kingdom"][1] if a.strip() not in ("uk", "u.k.")]
    if _UK_UPPER.search(text) or re.search(r"(?<![a-z])(" + "|".join(map(re.escape, uk_aliases)) + r")(?![a-z])", text, re.I):
        found.append("United Kingdom")
    # "Georgia" the country vs the US state: treat as US
    if not found and home:
        found = [home]
    return found or ["Global"]


def extract_capacity(text: str):
    """Return (largest power capacity in MW, largest energy capacity in MWh, label)."""
    mw, mwh, labels = 0.0, 0.0, []
    for num, unit in CAP_RE.findall(text):
        n = num.replace(",", "")
        if n.count(".") > 1:
            n = n.replace(".", "")
        try:
            val = float(n) * _UNIT_MW[unit.lower()]
        except ValueError:
            continue
        labels.append(f"{num} {unit}")
        if unit.lower().endswith("h"):
            mwh = max(mwh, val)
        else:
            mw = max(mw, val)
    return mw, mwh, " / ".join(dict.fromkeys(labels))[:60]


def enrich(item: dict, source: dict) -> dict:
    text = f"{item.get('title', '')}  {item.get('summary', '')}"
    title = item.get("title", "")
    sectors = detect_sectors(text, source.get("focus"))
    # Type is decided on the title first (more precise), then on the full text.
    itype = detect_type(title, "media")
    if itype == "News":
        itype = detect_type(text, source.get("kind", "media"))
    countries = detect_countries(text, source.get("home"))
    mw, mwh, cap = extract_capacity(text)
    item.update(
        sectors=sectors,
        type=itype,
        countries=countries,
        regions=sorted({REGION_OF.get(c, "Global") for c in countries}),
        capacity_mw=mw,
        capacity_mwh=mwh,
        capacity=cap,
    )
    return item

# ======================================================================
# core/fetch.py
# ======================================================================
# Concurrent feed fetching with a dependency-free RSS/Atom parser.
import hashlib
import html
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 EnergyIntelBot/1.0")
TIMEOUT = 15
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _clean(text: str, limit: int = 400) -> str:
    if not text:
        return ""
    text = html.unescape(_TAG_RE.sub(" ", text))
    text = _WS_RE.sub(" ", text).strip()
    return text[:limit] + ("…" if len(text) > limit else "")


def _parse_date(value: str):
    if not value:
        return None
    value = value.strip()
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(el, *names):
    for child in el:
        if _local(child.tag) in names:
            if child.text and child.text.strip():
                return child.text
            href = child.attrib.get("href")
            if href:
                return href
    return ""


def parse_feed(content: bytes):
    """Parse RSS 2.0, RSS 1.0/RDF or Atom. Returns list of dicts."""
    root = ET.fromstring(content)
    entries = [el for el in root.iter() if _local(el.tag) in ("item", "entry")]
    out = []
    for e in entries:
        title = _clean(_child_text(e, "title"), 300)
        link = ""
        for child in e:
            if _local(child.tag) == "link":
                rel = child.attrib.get("rel", "alternate")
                link = child.attrib.get("href") or (child.text or "")
                if rel == "alternate" and link:
                    break
        link = link.strip()
        summary = _child_text(e, "description", "summary", "content", "encoded")
        published = _parse_date(_child_text(e, "pubdate", "published", "updated", "date", "issued"))
        publisher = ""
        for child in e:
            if _local(child.tag) == "source" and child.text:
                publisher = child.text.strip()
        if title and link:
            out.append({"title": title, "link": link, "summary": _clean(summary),
                        "published": published, "publisher": publisher})
    return out


def _get(url: str) -> bytes:
    r = requests.get(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml, */*"},
                     timeout=TIMEOUT)
    r.raise_for_status()
    return r.content


def fetch_source(src: dict):
    """Returns (items, status dict)."""
    t0 = time.time()
    errors, items, used = [], [], None
    for url in src.get("feeds", []):
        try:
            items = parse_feed(_get(url))
            if items:
                used = "direct feed"
                break
        except Exception as ex:  # noqa: BLE001 - we report every failure in the health panel
            errors.append(f"{type(ex).__name__}: {str(ex)[:120]}")
    if not items and src.get("fallback"):
        try:
            items = parse_feed(_get(src["fallback"]))
            used = "news index"
        except Exception as ex:  # noqa: BLE001
            errors.append(f"fallback {type(ex).__name__}: {str(ex)[:120]}")

    now = datetime.now(timezone.utc)
    rows = []
    for it in items:
        title = it["title"]
        # Google News appends " - Publisher" to titles
        if used == "news index" and " - " in title:
            head, tail = title.rsplit(" - ", 1)
            if len(tail) < 60:
                title, it["publisher"] = head, it["publisher"] or tail
        it["title"] = title
        it["source"] = src["name"]
        it["publisher"] = it["publisher"] or src["name"]
        it["published"] = it["published"] or now
        it["id"] = hashlib.sha1((title.lower().strip()[:120]).encode()).hexdigest()[:16]
        rows.append(enrich(it, src))

    status = {"source": src["name"], "kind": src.get("kind", "media"), "ok": bool(rows), "items": len(rows),
              "via": used or "-", "seconds": round(time.time() - t0, 1),
              "error": "; ".join(errors) if not rows else ""}
    return rows, status


def fetch_all(sources=None, workers: int = 12):
    sources = sources or SOURCES
    all_rows, statuses = [], []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch_source, s): s for s in sources}
        for f in as_completed(futures):
            try:
                rows, st = f.result()
            except Exception as ex:  # noqa: BLE001
                s = futures[f]
                rows, st = [], {"source": s["name"], "kind": s.get("kind"), "ok": False, "items": 0,
                                "via": "-", "seconds": 0, "error": str(ex)[:150]}
            all_rows.extend(rows)
            statuses.append(st)
    return all_rows, statuses

# ======================================================================
# core/store.py
# ======================================================================
# DataFrame building, de-duplication and the on-disk archive used for history.
import re
from pathlib import Path

import pandas as pd

ARCHIVE = Path(__file__).resolve().parent / "data" / "archive.csv.gz"
LIST_COLS = ["sectors", "countries", "regions"]
KIND_RANK = {"media": 0, "regulation": 1, "tender": 2}
RETENTION_DAYS = 365

_DEADLINE_RE = re.compile(
    r"(?:last date|deadline|due (?:date|by|on)?|bid submission|submissions? (?:due|by)|closes?(?: on)?|by)\s*(?:is|:|on)?\s*"
    r"((?:\d{1,2}(?:st|nd|rd|th)?\s+[A-Z][a-z]+,?\s+\d{4})|(?:[A-Z][a-z]+\s+\d{1,2},?\s+\d{4}))",
    re.I,
)


def extract_deadline(text: str):
    m = _DEADLINE_RE.search(text or "")
    if not m:
        return pd.NaT
    return pd.to_datetime(m.group(1).replace("st ", " ").replace("nd ", " ").replace("rd ", " ").replace("th ", " "),
                          errors="coerce", utc=True)


def to_frame(rows, kinds: dict) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=["id", "title", "link", "summary", "published", "publisher", "source", "type",
                                     "capacity", "capacity_mw", "capacity_mwh", "kind", *LIST_COLS])
    df = pd.DataFrame(rows)
    df["kind"] = df["source"].map(kinds).fillna("media")
    df["published"] = pd.to_datetime(df["published"], utc=True, errors="coerce")
    return df


def _serialise(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for c in LIST_COLS:
        out[c] = out[c].apply(lambda v: "|".join(v) if isinstance(v, (list, tuple)) else (v or ""))
    return out


def _deserialise(df: pd.DataFrame) -> pd.DataFrame:
    for c in LIST_COLS:
        df[c] = df[c].fillna("").astype(str).apply(lambda s: [x for x in s.split("|") if x])
    df["published"] = pd.to_datetime(df["published"], utc=True, errors="coerce", format="mixed")
    return df


def load_archive() -> pd.DataFrame:
    if not ARCHIVE.exists():
        return pd.DataFrame()
    try:
        return _deserialise(pd.read_csv(ARCHIVE))
    except Exception:  # noqa: BLE001 - corrupted archive should never take the app down
        return pd.DataFrame()


def merge(*frames: pd.DataFrame) -> pd.DataFrame:
    frames = [f for f in frames if f is not None and not f.empty]
    if not frames:
        return to_frame([], {})
    df = pd.concat(frames, ignore_index=True)
    df["_rank"] = df["kind"].map(KIND_RANK).fillna(3)
    df = (df.sort_values(["_rank", "published"], ascending=[True, False])
            .drop_duplicates("id", keep="first")
            .drop_duplicates("link", keep="first")
            .drop(columns="_rank"))
    cutoff = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=RETENTION_DAYS)
    df = df[df["published"] >= cutoff]
    df["deadline"] = pd.to_datetime((df["title"].fillna("") + ". " + df["summary"].fillna("")).map(extract_deadline), utc=True, errors="coerce")
    return df.sort_values("published", ascending=False).reset_index(drop=True)


def save_archive(df: pd.DataFrame) -> None:
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    _serialise(df.drop(columns=["deadline"], errors="ignore")).to_csv(ARCHIVE, index=False, compression="gzip")

# ======================================================================
# core/rfp.py
# ======================================================================
# RFP / tender intelligence: what each stakeholder does at each phase of a procurement.
#
# Six procurement archetypes, each with a process summary and, for every stakeholder, the meaning of the tender,
# actions per lifecycle phase, deliverables, and the bid risks to watch. Built from published RFP documents and
# industry practice (utility all-source RFPs with independent evaluators, SECI/NTPC tariff-based RfS, storage tenders
# with RTE/availability guarantees, UK CfD allocation rounds, hyperscaler 24/7 clean PPAs, EPC tenders).
# Orientation only: always read the specific RfS/RFP, its amendments and clarifications.
import re

PHASES = ["Issued / pre-bid", "Bid preparation", "Submission & evaluation", "Award & contracting", "NTP & delivery"]
PHASE_SHORT = ["Pre-bid", "Bid prep", "Evaluation", "Award", "Delivery"]


def P(sev, means, phases, deliver, watch):
    return {"severity": sev, "means": means, "phases": phases, "deliver": deliver, "watch": watch}


RFP_TYPES = [
    # =================================================================== India tariff-based RfS
    {
        "id": "india_rfs", "name": "India tariff-based RfS (SECI / NTPC / NHPC / SJVN / state DISCOMs)", "short": "India RfS",
        "pattern": r"\bseci\b|\bntpc\b|\bnhpc\b|\bsjvn\b|\bngel\b|guvnl|msedcl|ruvnl|\brfs\b|request for selection|e-?reverse auction|"
                   r"tariff[- ]based competitive|\bfdre\b|\brtc\b|round[- ]the[- ]clock|assured peak|\bists\b|\bdiscoms?\b",
        "what": "RfS published on the e-tender portal; pre-bid meeting and clarifications/amendments; bids with EMD (bank "
                "guarantee / POI / surety bond); techno-commercial opening; e-reverse auction among eligible bidders; Letter of "
                "Award; PPA/PSA signing and performance bank guarantee. Land and ISTS connectivity (under GNA) are usually in the "
                "developer's scope.",
        "roles": {
            "engineering": P("High", "Bidders need fast, defensible hybrid sizing and yield to price an e-RA they may have to undercut; "
                             "winners then need full design to meet tight SCOD and connectivity milestones.",
                             {"Issued / pre-bid": ["Read RfS/PPA technical schedules; list design-driving clauses (CUF, availability, peak windows, ESS share)",
                                                   "Raise technical queries for the pre-bid meeting"],
                              "Bid preparation": ["Hourly solar/wind/BESS sizing against CUF/peak/availability obligations (P50/P90)",
                                                  "Connectivity screen: substation bay availability and GNA quantum",
                                                  "Bid-stage capex/opex estimate and BESS augmentation plan"],
                              "Submission & evaluation": ["Re-run sizing at e-RA price floors; sensitivity on shortfall penalties"],
                              "Award & contracting": ["30% design and connectivity application data on LoA", "Owner's-engineer scope for EPC tender"],
                              "NTP & delivery": ["60/90/IFC packages to SCOD; CEA compliance studies; commissioning support"]},
                             ["Hybrid sizing report", "Energy yield (P50/P75/P90)", "Single-line & layout concept", "Capex/BoQ estimate"],
                             ["ALMM/DCR applicability", "Shortfall-penalty exposure from under-sizing", "Connectivity timelines vs SCOD"]),
            "developer": P("High", "A long-term PPA opportunity decided largely on lowest tariff in the e-reverse auction.",
                           {"Issued / pre-bid": ["Bid/no-bid: land, connectivity, capital, partners", "Attend pre-bid meeting; submit queries"],
                            "Bid preparation": ["Arrange EMD instrument", "Lock EPC/module/BESS indicative prices and validity", "Set walk-away tariff"],
                            "Submission & evaluation": ["Submit techno-commercial bid on time", "Run e-RA strategy within walk-away tariff"],
                            "Award & contracting": ["Accept LoA; sign PPA; furnish performance bank guarantee", "Apply for connectivity; secure land"],
                            "NTP & delivery": ["Financial closure; award EPC; track SCOD and penalty milestones"]},
                           ["EMD", "Techno-commercial bid", "e-RA bids", "PBG after award"],
                           ["Tariff too low to finance", "Land/connectivity slippage", "Module/cell price moves after bid"]),
            "epc": P("Medium", "Winning developers will tender EPC quickly; bidders want firm indicative prices now.",
                     {"Bid preparation": ["Give bidders indicative EPC pricing with validity and indexation"],
                      "Award & contracting": ["Bid on EPC tender from LoA holders; align schedule with SCOD"],
                      "NTP & delivery": ["Plan land, pooling and transmission interfaces; procurement to ALMM rules"]},
                     ["Indicative EPC price & schedule", "EPC proposal"], ["Price validity vs equipment volatility", "LDs tied to SCOD"]),
            "utility": P("High", "Procurer/intermediary obligations: bid process, PSA back-to-back with DISCOMs, payment security.",
                         {"Issued / pre-bid": ["Respond to pre-bid queries; issue amendments"], "Submission & evaluation": ["Evaluate; run e-RA"],
                          "Award & contracting": ["Issue LoA; sign PPA/PSA; tariff adoption"], "NTP & delivery": ["Plan scheduling/forecasting of new RE"]},
                         ["Amendments & clarifications", "LoA", "PPA/PSA"], ["Unsigned PSAs leaving awarded capacity stranded"]),
            "investor": P("Medium", "Pipeline of contracted assets; underwriting depends on discovered tariff and penalty regime.",
                          {"Bid preparation": ["Indicative debt terms to bidders"], "Award & contracting": ["Lender diligence on PPA, connectivity, sizing"],
                           "NTP & delivery": ["Financial close; monitor construction milestones"]},
                          ["Term sheet", "Due diligence scope"], ["Aggressive tariffs", "PSA signing risk", "Curtailment and DSM"]),
            "oem": P("High", "Demand signal for modules (ALMM), inverters, BESS and turbines with delivery to SCOD.",
                     {"Bid preparation": ["Quote bidders with validity and delivery slots"], "Award & contracting": ["Convert quotes to supply contracts"],
                      "NTP & delivery": ["Deliver to schedule; provide models/test certificates"]},
                     ["Price & delivery quote", "Datasheets & certifications"], ["ALMM listing", "Capacity allocation across many winners"]),
            "largeload": P("Low", "Indirect: adds RE supply; RTC/FDRE products suit round-the-clock loads.",
                           {"Award & contracting": ["Track winners as potential open-access/captive partners"]}, [], []),
            "owner": P("Low", "Peer pricing benchmark; possible bids from existing sites or repowering.",
                       {"Bid preparation": ["Assess bidding spare land/connectivity at operating sites"]}, [], []),
        },
        "stages": {"10% Concept": ["Bid-stage hybrid sizing, yield and capex"], "30% Preliminary": ["Post-LoA design basis & connectivity data"],
                   "60% Detailed": ["Detailed design & CEA studies"], "90% Pre-final": ["Final settings & SCADA"], "IFC": ["Construction packages to SCOD"]},
    },
    # =================================================================== BESS tenders
    {
        "id": "bess_tender", "name": "Battery storage tender (capacity / BESPA / VGF / tolling)", "short": "Storage tender",
        "pattern": r"(battery|bess|energy storage|storage)\b.{0,60}(tender|rfp|rfs|auction|bids?|procure)|(tender|rfp|rfs|auction|bids?)\b.{0,60}(battery|bess|energy storage|\bmwh\b)|\bbespa\b|viability gap|\bvgf\b|\bmacse\b|long[- ]duration",
        "what": "Storage tenders pay for available capacity/energy and set performance guarantees: minimum round-trip efficiency "
                "(often 80-86%), availability (often 95-99%), degradation and augmentation over the term; dispatch is frequently "
                "controlled by the procurer or SLDC. Some require PSS/E and PSCAD models with the bid.",
        "roles": {
            "engineering": P("High", "BESS sizing is a guarantee problem: usable energy at end of term, RTE at the metering point and "
                             "availability under someone else's dispatch.",
                             {"Issued / pre-bid": ["Extract metering point, RTE definition (aux included?), availability formula, cycles/day"],
                                 "Bid preparation": ["Size BoL capacity + augmentation schedule to meet end-of-term energy",
                                                         "RTE budget: PCS, transformer, aux/HVAC losses at the POI",
                                                         "Prepare PSS/E + PSCAD models if required; fire-safety concept (NFPA 855/UL 9540A)"],
                                 "Award & contracting": ["30% design: layout, MV/HV, HVAC, EMS/SCADA interfaces"],
                                 "NTP & delivery": ["60/90/IFC; capacity and RTE acceptance test procedures"]},
                             ["Sizing & augmentation model", "RTE/aux loss budget", "Grid models", "Fire-safety concept"],
                             ["RTE definition at POI incl. auxiliaries", "Degradation under procurer-controlled cycling", "Thermal design for hot climates"]),
            "developer": P("High", "Revenue is capacity/availability-based; penalties for low RTE or availability erode cash flow.",
                           {"Bid preparation": ["Model degradation, augmentation and penalties into the bid price", "Secure integrator warranty matching tender guarantees"],
                            "Submission & evaluation": ["Bid tariff with back-to-back guarantees from integrator"],
                            "Award & contracting": ["Negotiate availability carve-outs (scheduled outages, grid events)"],
                            "NTP & delivery": ["Plan augmentation procurement windows"]},
                           ["Bid price", "Guarantee structure", "Augmentation plan"], ["Guarantees not back-to-back with OEM", "Dispatch outside your control"]),
            "epc": P("Medium", "Integration, HVAC, fire systems and testing drive cost and schedule.",
                     {"Bid preparation": ["Price BoP and integration; define test regime"], "NTP & delivery": ["Commission to capacity/RTE tests; fire-system acceptance with AHJ"]},
                     ["BoP price", "Test procedures"], ["Acceptance test definitions", "Long-lead transformers"]),
            "utility": P("High", "Adds firm/flexible capacity; utility sets guarantee definitions and dispatch rules.",
                         {"Issued / pre-bid": ["Define RTE/availability metrics and test methods clearly"], "Award & contracting": ["Agree dispatch and data interfaces"]},
                         ["Technical specification", "BESPA"], ["Ambiguous metrics lead to disputes"]),
            "investor": P("High", "Cash flows depend on guarantees surviving automated deductions over the term.",
                          {"Bid preparation": ["Stress-test penalties and augmentation capex"], "Award & contracting": ["Diligence warranty wrap and degradation model"]},
                          ["Base case & downside model"], ["Augmentation cost forecasts", "Warranty limits"]),
            "oem": P("High", "Integrators must guarantee capacity, RTE and degradation for the contract term.",
                     {"Bid preparation": ["Provide degradation curves, RTE vs C-rate, augmentation pricing"], "NTP & delivery": ["Deliver UL 9540A data; long-term service agreement"]},
                     ["Warranty & LTSA terms", "Product data"], ["Guaranteeing RTE at the POI rather than at the DC block"]),
            "largeload": P("Medium", "Storage tenders shape firm capacity near load centres; useful for flexible data-center load strategies.",
                           {"Award & contracting": ["Explore co-located storage and demand-flex partnerships"]}, [], []),
            "owner": P("Medium", "Storage additions at existing sites can be bid using spare POI capacity.",
                       {"Bid preparation": ["Screen fleet for storage additions; check surplus interconnection rules"]}, [], []),
        },
        "stages": {"10% Concept": ["BESS sizing, augmentation & RTE budget"], "30% Preliminary": ["Layout, HVAC & fire concept; EMS interfaces"],
                   "60% Detailed": ["Protection, controls, grid models"], "90% Pre-final": ["Acceptance test plan"], "IFC": ["Construction & fire-system drawings"]},
    },
    # =================================================================== US utility RFPs
    {
        "id": "us_utility_rfp", "name": "Utility / government RFP (all-source, IRP-driven, capacity schemes)", "short": "Utility / govt RFP",
        "pattern": r"all[- ]source|request for proposals?|\brfp\b|\birp\b|solicitation|build[- ]transfer|\bbta\b|tolling agreement|"
                   r"(utility|electric|power|energy).{0,40}(seeks|issues|launches|opens).{0,40}(proposals|rfp|bids)",
        "what": "Utilities (and government schemes) procure resources identified in their resource plans. RFPs set threshold criteria (size, COD, site control, "
                "interconnection status), credit and security requirements, and price and non-price evaluation; an independent "
                "evaluator often oversees the process. Bids are screened, shortlisted, sometimes asked for a best-and-final offer, "
                "then contracts are negotiated and approved by the state commission.",
        "roles": {
            "engineering": P("High", "Shortlisting turns on deliverability: interconnection status, energy profiles and credible schedules.",
                             {"Issued / pre-bid": ["Map RFP threshold criteria to client sites (site control, queue position, COD)"],
                              "Bid preparation": ["Energy yield with 12x24 profiles; BESS dispatch and capacity accreditation",
                                                  "Interconnection status memo: study results, network upgrades, in-service dates",
                                                  "Bid-grade design, schedule and cost estimate; due-diligence package"],
                              "Submission & evaluation": ["Answer evaluator clarifications; update profiles for BAFO"],
                              "Award & contracting": ["Technical exhibits for PPA/BTA; 30% design"],
                              "NTP & delivery": ["60/90/IFC; witness testing for COD/capacity tests"]},
                             ["12x24 energy profile", "Interconnection memo", "Schedule & cost estimate", "Technical exhibits"],
                             ["Queue position / study maturity vs COD", "Network upgrade cost and timing", "Material modification risk"]),
            "developer": P("High", "Contracted offtake with a creditworthy utility; competition decided on price plus viability.",
                           {"Issued / pre-bid": ["Register; attend bidders' conference; screen against threshold criteria"],
                            "Bid preparation": ["Price PPA/tolling/BTA options; post bid fees and plan development security",
                                                "Line up EPC and major-equipment quotes and procurement dates"],
                            "Submission & evaluation": ["Respond to clarifications; sharpen BAFO if shortlisted"],
                            "Award & contracting": ["Negotiate PPA; post security; support commission approval"],
                            "NTP & delivery": ["Hit financing, NTP and COD milestones"]},
                           ["Proposal & offer forms", "Development/operational security", "Due-diligence responses"],
                           ["Bidding below deliverable cost", "Interconnection cost surprises", "Security forfeited on delay"]),
            "epc": P("Medium", "Bidders and utilities (for BTAs) need firm EPC pricing and schedule.",
                     {"Bid preparation": ["Provide budgetary/firm pricing and schedule to bidders"], "Award & contracting": ["Negotiate EPC/BTA terms"],
                      "NTP & delivery": ["Execute to guaranteed COD; capacity testing"]},
                     ["EPC proposal", "Schedule"], ["Price validity", "BTA performance tests"]),
            "utility": P("High", "Executes IRP needs under commission oversight.",
                         {"Issued / pre-bid": ["Finalize evaluation methodology with the independent evaluator"],
                          "Submission & evaluation": ["Threshold screen, price/non-price scoring, portfolio modelling, shortlist"],
                          "Award & contracting": ["Negotiate; file for commission approval"], "NTP & delivery": ["Monitor milestones and security"]},
                         ["RFP & pro forma contracts", "Evaluation report"], ["Fairness challenges", "Shortlisted projects that never build"]),
            "investor": P("Medium", "Creates contracted assets for tax equity, debt and M&A.",
                          {"Bid preparation": ["Support bidders with financing letters where requested"], "Award & contracting": ["Diligence executed PPAs"]},
                          ["Financing support letters"], ["Tax-credit eligibility vs COD"]),
            "oem": P("Medium", "Bid pricing depends on equipment quotes and delivery slots.",
                     {"Bid preparation": ["Quote bidders with delivery dates"], "Award & contracting": ["Reserve capacity for shortlisted projects"]},
                     ["Quotes", "Delivery slots"], ["Tariff/FEOC exposure"]),
            "largeload": P("Medium", "Utility procurement is increasingly sized for large-load growth; terms may flow into large-load tariffs.",
                           {"Issued / pre-bid": ["Engage in IRP/RFP stakeholder process to align supply with your load"]}, [], []),
            "owner": P("Medium", "Repowering, storage additions or contract extensions can compete in all-source RFPs.",
                       {"Bid preparation": ["Bid repower/storage additions at existing POIs"]}, [], []),
        },
        "stages": {"10% Concept": ["Bid-grade design, yield profile and cost"], "30% Preliminary": ["Post-shortlist design & exhibits"],
                   "60% Detailed": ["Detailed design"], "90% Pre-final": ["Final design & test plans"], "IFC": ["Construction packages"]},
    },
    # =================================================================== wind auctions / CfD
    {
        "id": "wind_auction", "name": "Wind auctions & CfD allocation rounds (offshore/onshore)", "short": "Wind auction / CfD",
        "pattern": r"contracts? for difference|\bcfd\b|allocation round|\bar[0-9]+\b|seabed|leasing round|offshore wind.{0,40}(auction|tender|round|lease)|"
                   r"(auction|tender|round).{0,40}(offshore|onshore) wind|strike price",
        "what": "Projects qualify (consents, grid, supply-chain plan for larger projects), then submit sealed bids against an "
                "administrative strike price; winners sign contracts tied to delivery years. Seabed leasing rounds precede CfD for offshore.",
        "roles": {
            "engineering": P("High", "Strike price depends on layout, turbine choice, foundations and export design maturity.",
                             {"Issued / pre-bid": ["Confirm qualification evidence: consents, grid offer, design maturity"],
                              "Bid preparation": ["Layout/wake yield; foundation and export-cable concept; capex for bid model"],
                              "Award & contracting": ["FEED and supply-chain engineering for FID"], "NTP & delivery": ["Detailed design, interface management"]},
                             ["Yield & wake study", "Foundation/export concept", "FEED"], ["Turbine model changes after bid", "Grid connection date vs delivery year"]),
            "developer": P("High", "Bid price sets project economics for the contract term; delivery-year risk is material.",
                           {"Issued / pre-bid": ["Submit qualification and supply-chain plan if required"], "Bid preparation": ["Set sealed bid vs administrative strike price"],
                            "Award & contracting": ["Sign contract; progress to FID"], "NTP & delivery": ["Meet milestone requirements"]},
                           ["Qualification application", "Sealed bid", "Supply-chain plan"], ["Inflation and supply-chain cost shocks"]),
            "epc": P("Medium", "Installation vessels, foundations and cables are bottlenecks.", {"Award & contracting": ["Reserve vessels/fabrication slots"]},
                     ["Installation proposal"], ["Vessel availability"]),
            "utility": P("Medium", "TSO connection offers and grid reinforcement must align with delivery years.",
                         {"Award & contracting": ["Confirm connection dates"]}, [], ["Grid delays"]),
            "investor": P("High", "Contracted revenue underpins large financings.", {"Award & contracting": ["Diligence strike price adequacy"]},
                          [], ["Cost inflation vs fixed strike price"]),
            "oem": P("High", "Turbine, cable and foundation orders follow awards.", {"Award & contracting": ["Secure orders; local content commitments"]},
                     [], ["Capacity constraints"]),
            "largeload": P("Low", "Long-term clean supply; CPPAs may complement CfD revenue.", {"Award & contracting": ["Explore corporate PPAs with winners"]}, [], []),
            "owner": P("Low", "Repowering/extension opportunities.", {"Bid preparation": ["Assess repowering bids"]}, [], []),
        },
        "stages": {"10% Concept": ["Layout, yield and capex for bid"], "30% Preliminary": ["FEED"], "60% Detailed": ["Detailed design"],
                   "90% Pre-final": [], "IFC": ["Installation packages"]},
    },
    # =================================================================== data center / corporate PPA RFPs
    {
        "id": "dc_ppa", "name": "Data center & corporate clean-power RFPs (PPAs, 24/7 CFE, co-location)", "short": "Data center / CPPA",
        "pattern": r"(data cent(er|re)|hyperscal|\bai\b|corporate|meta|google|microsoft|amazon|aws).{0,60}(rfp|ppa|power purchase|procure|seeks|request)|"
                   r"24/7|carbon[- ]free energy|\bcfe\b|clean transition tariff",
        "what": "Hyperscalers and corporates buy power via PPAs and tariffs, increasingly requiring hourly (24/7) carbon-free matching, "
                "auditable delivery data, firm/backup supply and speed to energization; co-location and on-site generation are options.",
        "roles": {
            "engineering": P("High", "Winning offers are designed around the load: hourly profiles, firming with BESS, and interconnection speed.",
                             {"Bid preparation": ["Hourly generation vs load matching; BESS firming to target CFE %", "Interconnection/co-location options and timelines"],
                              "Award & contracting": ["Design basis for co-located or grid-delivered supply"], "NTP & delivery": ["Metering & hourly verification architecture"]},
                             ["Hourly matching model", "Firming design", "Metering/verification design"], ["Deliverability to the load zone", "Data granularity for 24/7 claims"]),
            "developer": P("High", "Premium offtakers who value firmness, speed and verification over lowest price.",
                           {"Bid preparation": ["Structure hybrid portfolio offers (solar+wind+BESS)"], "Award & contracting": ["Negotiate shape, basis and verification terms"]},
                           ["Offer structure", "Hourly profile"], ["Shape and basis risk", "Co-location regulatory risk"]),
            "epc": P("Medium", "Fast-track builds and on-site power plants.", {"NTP & delivery": ["Compressed schedules; long-lead HV equipment"]}, [], ["Schedule penalties"]),
            "utility": P("High", "Large-load service and clean tariffs must be designed and approved.", {"Award & contracting": ["Clean/large-load tariff design"]}, [], ["Cost shifting to other customers"]),
            "investor": P("High", "Investment-grade offtake but complex structures.", {"Award & contracting": ["Diligence shape and verification obligations"]}, [], []),
            "oem": P("Medium", "BESS and HV equipment demand.", {"Bid preparation": ["Quote firming storage and transformers"]}, [], []),
            "largeload": P("High", "This is your procurement: define product, verification and speed-to-power requirements.",
                           {"Issued / pre-bid": ["Define hourly CFE target, firmness and backup needs"], "Submission & evaluation": ["Evaluate shape, additionality, verification"],
                            "Award & contracting": ["Negotiate PPA/tariff; align with utility service"]},
                           ["RFP & term sheet"], ["Over-reliance on annual RECs vs hourly matching"]),
            "owner": P("Medium", "Existing assets near load hubs can be recontracted at premiums.", {"Bid preparation": ["Offer recontracting/co-location"]}, [], []),
        },
        "stages": {"10% Concept": ["Hourly matching & firming concept"], "30% Preliminary": ["Interconnection/co-location design basis"],
                   "60% Detailed": ["Metering & controls"], "90% Pre-final": [], "IFC": ["Construction packages"]},
    },
    # =================================================================== EPC tenders
    {
        "id": "epc_tender", "name": "EPC / BoS / balance-of-plant tender", "short": "EPC tender",
        "pattern": r"\bepc\b|balance of (plant|system)|\bbos\b|turnkey|engineering,? procurement and construction|construction contract",
        "what": "Owners tender engineering, procurement and construction scopes with technical specifications, guarantees, "
                "liquidated damages and schedule; bids are evaluated on price, technical compliance and track record.",
        "roles": {
            "engineering": P("High", "Owner's-engineer and engineer-of-record opportunity on both sides of the tender.",
                             {"Issued / pre-bid": ["Offer owner's-engineer services: technical volume, specs, bid evaluation"],
                              "Bid preparation": ["Support EPC bidders with bid design, quantities and value engineering"],
                              "Award & contracting": ["Technical exhibits; design review plan"], "NTP & delivery": ["Engineer of record: 60/90/IFC; QA/QC"]},
                             ["Technical specification", "Bid evaluation report", "IFC drawings"], ["Spec gaps that become change orders"]),
            "developer": P("Medium", "Your EPC tender: price certainty and guarantees drive financing.", {"Submission & evaluation": ["Evaluate bids with owner's engineer"],
                           "Award & contracting": ["Negotiate guarantees and LDs"]}, ["EPC contract"], ["Thinly capitalized contractors"]),
            "epc": P("High", "Direct opportunity.", {"Bid preparation": ["Quantities, subcontract quotes, schedule, risk register"],
                     "Award & contracting": ["Negotiate LDs, caps, change process"], "NTP & delivery": ["Mobilize; procure long-leads"]},
                     ["Priced proposal", "Schedule", "Execution plan"], ["Fixed price vs equipment volatility"]),
            "utility": P("Low", "Relevant for utility-owned builds.", {"Submission & evaluation": ["Evaluate if utility-owned"]}, [], []),
            "investor": P("Medium", "Lender's engineer reviews EPC terms.", {"Award & contracting": ["Diligence EPC wrap and guarantees"]}, [], []),
            "oem": P("Medium", "Equipment packages flow from EPC award.", {"Award & contracting": ["Quote EPC winners"]}, [], []),
            "largeload": P("Low", "Relevant for on-site power plants.", {"Award & contracting": ["Use owner's engineer for on-site energy EPCs"]}, [], []),
            "owner": P("Low", "Benchmark for repowering EPCs.", {"Bid preparation": ["Benchmark prices"]}, [], []),
        },
        "stages": {"10% Concept": [], "30% Preliminary": ["Owner's technical specification"], "60% Detailed": ["EOR detailed design"],
                   "90% Pre-final": ["Final review"], "IFC": ["IFC issue & construction support"]},
    },
]
for t in RFP_TYPES:
    t["_rx"] = re.compile(t["pattern"], re.I)
    for role, g in t["roles"].items():
        g["phases"] = {ph: g["phases"].get(ph, []) for ph in PHASES}

ORDER = ["india_rfs", "bess_tender", "dc_ppa", "wind_auction", "epc_tender", "us_utility_rfp"]


def match_rfps(title: str, summary: str = "", max_n: int = 2):
    """Procurement archetypes for a tender, most specific first (e.g. an SECI hybrid with BESS -> India RfS + storage tender)."""
    text = f"{title or ''} {summary or ''}"
    by_id = {t["id"]: t for t in RFP_TYPES}
    hits = [by_id[i] for i in ORDER if by_id[i]["_rx"].search(title or "")]
    if not hits:
        hits = [by_id[i] for i in ORDER if by_id[i]["_rx"].search(text)]
    if len(hits) > 1:                      # the generic utility archetype only when nothing more specific applies
        hits = [h for h in hits if h["id"] != "us_utility_rfp"] or hits
    if not hits and re.search(r"\b(rfp|tender|bids?|auction|procure)", text, re.I):
        hits = [by_id["us_utility_rfp"]]
    return hits[:max_n]


def match_rfp(title: str, summary: str = ""):
    m = match_rfps(title, summary, 1)
    return m[0] if m else None


def rfp_guidance(rfp, role):
    """Flatten an archetype's role guidance into the (impact, actions) shape used by the rest of the app."""
    g = rfp["roles"][role]
    acts = [a for ph in PHASES for a in g["phases"][ph]]
    return {"severity": g["severity"], "impact": g["means"], "actions": acts, "rfp": rfp, "role_rfp": g}

# ======================================================================
# core/intel.py
# ======================================================================
# Stakeholder intelligence: what a news item or regulation means for each kind of firm, and what to do about it.
#
# The knowledge base is a set of curated playbooks written from standard industry practice. Each playbook:
#   * is triggered by keywords in a headline/summary,
#   * states what the rule or market signal is,
#   * gives, per stakeholder, the impact, a severity (High / Medium / Low) and concrete actions,
#   * gives the design-stage impact (10% / 30% / 60% / 90% / IFC) for engineering firms.
#
# Statements of law are summaries for orientation, not legal advice: always confirm against the current order, docket,
# standard or notification text. Last reviewed: December 2026.
import re


ROLES = {
    "engineering": ("Engineering firm", "Owner's engineer and design (10/30/60/90/IFC), studies, interconnection support"),
    "developer": ("Developer / IPP", "Origination, permitting, interconnection, offtake and financing"),
    "epc": ("EPC contractor", "Procurement, construction, commissioning, schedule and cost risk"),
    "utility": ("Utility / TSO", "Transmission planning, interconnection studies, procurement, reliability"),
    "investor": ("Investor / Lender", "Tax equity, project finance, M&A, due diligence"),
    "oem": ("OEM / Supplier", "Modules, inverters, PCS, batteries, turbines, transformers, switchgear"),
    "largeload": ("Data center / Large load", "Hyperscale and industrial loads: power supply, interconnection, co-location"),
    "owner": ("Asset owner / O&M", "Operating fleet compliance, performance, maintenance and repowering"),
}
STAGES = ["10% Concept", "30% Preliminary", "60% Detailed", "90% Pre-final", "IFC"]
SEV_ORDER = {"High": 3, "Medium": 2, "Low": 1}


def R(sev, impact, *actions):
    return {"severity": sev, "impact": impact, "actions": list(actions)}


PLAYBOOKS = [
    # ======================================================================== US / NERC / FERC
    {
        "id": "nerc_ibr", "name": "NERC inverter-based resource (IBR) standards & registration",
        "bodies": "NERC · FERC (Order 901)", "jurisdiction": "US", "sectors": ["Solar", "BESS", "Wind"],
        "pattern": r"\bnerc\b|inverter[- ]based|\bibrs?\b|ride[- ]through|prc-0(2[4-9]|30)|order (no\.? ?)?901|mod-02[6-7]|category 2 (go|gop|generator)",
        "what": "NERC is extending reliability standards to inverter-based resources. Owners/operators of non-BES IBRs "
                ">=20 MVA connected at >=60 kV must register as Category 2 GO/GOP (effective 15 May 2026), and new IBR "
                "standards (ride-through, disturbance monitoring, model validation, performance analysis) follow FERC Order 901.",
        "roles": {
            "engineering": R("High", "Every utility-scale solar, wind and BESS design now carries NERC compliance scope: ride-through "
                             "capability, validated dynamic models, disturbance monitoring and protection settings that do not trip on "
                             "grid events.",
                             "Add an IBR compliance matrix (PRC-024/029/030, MOD-026/027, PRC-028 DME) to the Basis of Design",
                             "Specify ride-through and frequency/voltage response in inverter/PCS and PPC specifications",
                             "Budget EMT (PSCAD) and RMS (PSS/E, PSLF) model development and validation hours in proposals",
                             "Coordinate inverter protection settings with the plant controller and collector-system relaying"),
            "developer": R("High", "Projects >=20 MVA at >=60 kV inherit GO/GOP registration, compliance programs and penalty exposure; "
                           "non-compliant equipment can delay COD or trigger mitigation.",
                           "Confirm registration status and owner/operator of record for every project before COD",
                           "Require OEM attestations of ride-through capability and model accuracy in supply contracts",
                           "Fund a compliance program (procedures, evidence, training) or contract it to a qualified O&M/compliance provider"),
            "epc": R("Medium", "Commissioning must now produce the evidence NERC compliance relies on: settings records, model validation "
                     "tests, DME installation and as-left documentation.",
                     "Add model-validation and ride-through verification tests to the commissioning plan",
                     "Install and time-synchronize disturbance monitoring equipment per the design",
                     "Hand over as-left settings files and test reports in a compliance-ready format"),
            "utility": R("Medium", "Transmission planners and TOs receive more IBR data and must review models and performance against new criteria.",
                         "Update interconnection requirements and model acceptance criteria for IBRs",
                         "Plan for event analysis and data requests to newly registered Category 2 entities"),
            "investor": R("Medium", "Compliance cost and penalty exposure become diligence items for IBR portfolios.",
                          "Add NERC registration and IBR standard readiness to technical due diligence scopes",
                          "Seek reps and covenants on compliance programs in acquisition and financing documents"),
            "oem": R("High", "Inverter, PCS and turbine converter performance (ride-through, model fidelity) is now a compliance obligation for buyers.",
                     "Publish validated EMT/RMS models and ride-through capability statements per product/firmware",
                     "Track firmware versions; settings changes can invalidate validated models"),
            "largeload": R("Low", "Indirect: stricter IBR performance improves grid stability around large-load sites; on-site IBRs over the threshold may need registration.",
                           "Check whether on-site solar/BESS behind your interconnection meets Category 2 thresholds"),
            "owner": R("High", "Operating fleets >=20 MVA at >=60 kV are now registered entities with ongoing compliance obligations and audit exposure.",
                       "Build the evidence library: settings, models, event reports, training records",
                       "Review firmware and settings changes through a change-management process tied to model validation",
                       "Perform gap assessments against each standard's compliance date"),
        },
        "stages": {
            "10% Concept": ["Confirm whether the plant crosses 20 MVA / 60 kV; flag NERC registration and IBR standards in the risk register"],
            "30% Preliminary": ["IBR compliance matrix in the Basis of Design", "Ride-through and reactive capability in inverter/PCS specification",
                                "Single-line shows DME and PPC architecture"],
            "60% Detailed": ["Protection & settings coordination study", "EMT/RMS model development; preliminary plant response studies",
                             "DME locations, time sync and data retention design"],
            "90% Pre-final": ["Model validation test plan", "Final relay/inverter settings packages", "Compliance evidence checklist"],
            "IFC": ["Commissioning test procedures for ride-through/model validation", "As-built models and settings issued with drawings"],
        },
    },
    {
        "id": "ieee2800", "name": "IEEE 2800 / IEEE 1547 & interconnection technical requirements",
        "bodies": "IEEE · ISOs/RTOs · TOs", "jurisdiction": "US", "sectors": ["Solar", "BESS", "Wind"],
        "pattern": r"ieee ?2800|ieee ?1547|grid[- ]forming|technical requirements|interconnection requirements|\bppc\b|power plant controller",
        "what": "IEEE 2800-2022 sets performance requirements for transmission-connected IBRs (reactive power, ride-through, "
                "frequency response, power quality); TOs and ISOs are adopting it, and grid-forming requirements are emerging for BESS.",
        "roles": {
            "engineering": R("High", "Reactive capability, voltage control and ride-through requirements drive inverter count, MV/HV "
                             "equipment sizing and controller design.",
                             "Check the TO's adoption status and any deviations from IEEE 2800 before sizing reactive support",
                             "Size inverter MVA, capacitor banks/STATCOM and main power transformer against the required P-Q curve at the POI",
                             "Specify grid-forming capability for BESS where the ISO/TO requires or rewards it"),
            "developer": R("Medium", "Capex can rise (more inverter MVA or reactive devices) and equipment choices narrow to compliant products.",
                           "Confirm the applicable technical requirements in each interconnection agreement",
                           "Carry contingency for reactive compensation until system impact studies are final"),
            "epc": R("Medium", "Plant controller tuning and conformity testing become schedule-critical items.",
                     "Plan PPC tuning and conformity tests with the TO witness schedule"),
            "utility": R("Medium", "Clear, standard requirements reduce study iterations and post-COD performance issues.",
                         "Publish adopted requirements and deviations; align study assumptions"),
            "investor": R("Low", "Mostly a capex and schedule consideration captured in the EPC price.",
                          "Verify the EPC price includes compliant reactive and control equipment"),
            "oem": R("High", "Products must demonstrate conformance; grid-forming is becoming a differentiator for BESS PCS.",
                     "Provide conformity assessment evidence and grid-forming test data"),
            "largeload": R("Low", "Indirect relevance unless on-site generation exports to the grid.",
                           "Confirm whether on-site generation must meet IEEE 2800 at your POI"),
            "owner": R("Medium", "Retrofits may be requested where plants underperform during grid events.",
                       "Review event performance; plan firmware/controller updates with the OEM"),
        },
        "stages": {
            "10% Concept": ["Identify applicable TO/ISO requirements and IEEE 2800 adoption"],
            "30% Preliminary": ["P-Q capability at POI; reactive compensation concept", "Inverter/PCS loading ratio and MPT sizing"],
            "60% Detailed": ["Load-flow and short-circuit studies; harmonic study", "PPC control philosophy and setpoints"],
            "90% Pre-final": ["Conformity test plan; final controller parameters"],
            "IFC": ["Commissioning and witness test procedures for reactive/voltage control"],
        },
    },
    {
        "id": "ferc_interconnection", "name": "Generator interconnection reform (FERC Order 2023 & ISO queues)",
        "bodies": "FERC · ISOs/RTOs", "jurisdiction": "US", "sectors": ["Solar", "BESS", "Wind", "Data Center"],
        "pattern": r"order (no\.? ?)?2023|interconnection (queue|reform|procedures|process|cluster)|cluster (study|studies|cycle)|queue (reform|backlog)|surplus interconnection|readiness deposit",
        "what": "FERC Order 2023 replaced serial 'first-come' studies with cluster studies, readiness deposits, site-control "
                "requirements and withdrawal penalties. ISO-specific queue reforms and fast-track processes continue to evolve.",
        "roles": {
            "engineering": R("High", "Interconnection applications need firmer designs earlier: site control, single-line, equipment data and "
                             "dynamic models are due at cluster entry, and changes after entry can be treated as material modifications.",
                             "Freeze POI, MW/MVA and key equipment data before cluster windows open",
                             "Prepare model packages (PSS/E, PSCAD as required) and data sheets to ISO formats",
                             "Screen design changes for material-modification risk before re-design"),
            "developer": R("High", "Deposits, readiness milestones and withdrawal penalties raise the cost of speculative positions; queue strategy is a core capability.",
                           "Rank queue positions; withdraw weak ones before penalty milestones",
                           "Use surplus interconnection or co-location to add BESS at existing POIs",
                           "Secure site control early to meet entry requirements"),
            "epc": R("Medium", "Clearer study timelines improve start-date certainty; network upgrade scope can shift late.",
                     "Track network upgrade scope and in-service dates as schedule risks"),
            "utility": R("High", "TOs/ISOs must run cluster studies on fixed timelines with penalties for delay.",
                         "Resource study teams to meet cluster deadlines; automate data intake"),
            "investor": R("Medium", "Queue position quality and deposit exposure become valuation inputs.",
                          "Diligence queue milestones, deposits at risk and network upgrade allocations"),
            "oem": R("Low", "Equipment data and models must be available earlier in the project cycle.",
                     "Provide standardized model packages and data sheets for interconnection applications"),
            "largeload": R("Medium", "Generator queue congestion affects how fast new supply reaches your region; co-located supply needs its own queue strategy.",
                           "Evaluate co-located generation and storage options with the utility early"),
            "owner": R("Medium", "Existing interconnection rights become more valuable (surplus interconnection, repowering).",
                       "Assess spare POI capacity for storage additions or repowering"),
        },
        "stages": {
            "10% Concept": ["POI selection; preliminary MW/MVA; site-control boundary", "Queue entry requirements checklist"],
            "30% Preliminary": ["Interconnection single-line and equipment data for application", "Preliminary dynamic models"],
            "60% Detailed": ["Respond to system impact study results; network upgrade interface design"],
            "90% Pre-final": ["Confirm no material modification vs. study assumptions"],
            "IFC": ["Final as-designed data to TO; interconnection facilities drawings"],
        },
    },
    {
        "id": "ferc_transmission", "name": "Transmission planning & cost allocation (FERC Order 1920 and successors)",
        "bodies": "FERC · RTOs", "jurisdiction": "US", "sectors": ["Solar", "Wind", "BESS", "Data Center"],
        "pattern": r"order (no\.? ?)?1920|transmission planning|long[- ]term (regional )?transmission|cost allocation|\bhvdc\b|transmission (line|project|expansion)",
        "what": "Long-term regional transmission planning (20-year horizons, scenario-based) and cost-allocation rules determine where "
                "new capacity can connect and who pays for network upgrades.",
        "roles": {
            "engineering": R("Medium", "Planned lines change optimal POIs and upgrade assumptions in early siting studies.",
                             "Overlay planned transmission on siting screens", "Update hosting-capacity assumptions in feasibility studies"),
            "developer": R("Medium", "New regional lines open zones for future projects; cost-allocation outcomes change upgrade exposure.",
                           "Position land in zones served by approved projects", "Comment in RTO stakeholder processes"),
            "epc": R("Low", "Pipeline signal for HV substation and line work.", "Track awarded transmission projects for bidding"),
            "utility": R("High", "Core obligation: compliance filings, scenario planning, stakeholder processes.",
                         "Run scenario-based planning and document benefits per FERC requirements"),
            "investor": R("Medium", "Transmission build-out underpins long-term merchant and PPA values in constrained zones.",
                          "Factor approved lines into congestion and basis-risk assumptions"),
            "oem": R("Medium", "Demand for transformers, HVDC converters and switchgear.", "Plan capacity for multi-year HV equipment demand"),
            "largeload": R("High", "Transmission timelines set when large new loads can be served.",
                           "Map campus sites against planned transmission in-service dates"),
            "owner": R("Low", "Congestion relief may improve realized prices.", "Monitor basis changes as lines energize"),
        },
        "stages": {
            "10% Concept": ["Siting screen includes planned transmission and upgrade cost exposure"],
            "30% Preliminary": ["POI alternatives analysis"], "60% Detailed": [], "90% Pre-final": [], "IFC": [],
        },
    },
    {
        "id": "large_load", "name": "Large-load interconnection, co-location & data center tariffs",
        "bodies": "FERC · PJM/ERCOT/other ISOs · State PUCs", "jurisdiction": "US", "sectors": ["Data Center", "BESS", "Solar"],
        "pattern": r"large[- ]loads?|co-?locat|behind[- ]the[- ]meter|\bsb ?6\b|load interconnection|data cent(er|re)s?.{0,40}(tariff|interconnect|grid|power|demand|curtail)|hyperscal.{0,40}(power|grid)",
        "what": "Regulators are setting rules for very large loads (data centers, AI campuses): interconnection studies, financial "
                "commitments, curtailment/flexibility obligations, and terms for co-locating loads with generation.",
        "roles": {
            "engineering": R("High", "Large-load projects need utility-grade studies and designs: load ride-through, power quality, "
                             "on-site generation/BESS integration and flexibility controls.",
                             "Model load behaviour (ride-through, ramp, harmonics) for utility studies",
                             "Design on-site BESS/generation for curtailment and backup obligations",
                             "Plan substation and redundancy (N-1, 2N) architecture against tariff requirements"),
            "developer": R("High", "Co-location and behind-the-meter supply deals create new offtake routes for generation and storage.",
                           "Package generation + BESS offers for data center campuses", "Assess co-location rules in each ISO before structuring"),
            "epc": R("Medium", "Fast-track substations and on-site power plants with compressed schedules.",
                     "Secure long-lead transformers and switchgear early for data center work"),
            "utility": R("High", "Load forecasts and transmission plans are being rewritten around large-load requests.",
                         "Set large-load tariff terms (deposits, minimum bills, flexibility)", "Study cumulative load impacts"),
            "investor": R("High", "Data-center-backed PPAs and co-location deals shape valuations for generation and storage.",
                          "Diligence regulatory risk on co-location and BTM structures"),
            "oem": R("Medium", "Demand for transformers, switchgear, UPS/BESS and gas/hybrid power solutions.",
                     "Prioritize allocation for large-load customers with firm commitments"),
            "largeload": R("High", "Directly sets your timeline, cost and operating obligations (curtailment, backup, financial security).",
                           "Engage the utility early; secure capacity reservations", "Evaluate on-site generation, BESS and flexible operation",
                           "Model tariff exposure (minimum demand charges, collateral)"),
            "owner": R("Medium", "Existing plants near load hubs may gain co-location value.", "Screen fleet for co-location opportunities"),
        },
        "stages": {
            "10% Concept": ["Load profile, redundancy target and utility service options", "On-site generation/BESS concept"],
            "30% Preliminary": ["Substation SLD and utility interface; load-flow for service options"],
            "60% Detailed": ["Power quality, ride-through and protection studies; BESS controls for curtailment"],
            "90% Pre-final": ["Utility-reviewed interconnection facilities design"],
            "IFC": ["Construction drawings for substation, MV distribution and on-site energy systems"],
        },
    },
    {
        "id": "cold_weather", "name": "Extreme weather & cold-weather reliability (NERC EOP-012 and others)",
        "bodies": "NERC · FERC · ISOs", "jurisdiction": "US", "sectors": ["Wind", "Solar", "BESS"],
        "pattern": r"eop-012|cold[- ]weather|winteri[sz]|extreme weather|heat wave|wildfire|hurricane|resilien",
        "what": "Cold-weather standards require generators to identify freeze-protection measures, document design temperatures and "
                "implement corrective actions; extreme heat and wildfire risk drive similar design changes.",
        "roles": {
            "engineering": R("Medium", "Design temperatures, heat tracing, enclosure HVAC and BESS thermal management must be documented.",
                             "Record minimum design temperature and freeze-protection measures in design basis",
                             "Check BESS HVAC and auxiliary power sizing for extreme temperatures"),
            "developer": R("Medium", "Capex for winterization; availability guarantees tied to weather.", "Include cold-weather packages in equipment specs"),
            "epc": R("Low", "Install freeze protection and document it.", "Verify freeze-protection installation at commissioning"),
            "utility": R("Medium", "Resource adequacy during extremes.", "Update accreditation for weather-related outages"),
            "investor": R("Low", "Availability and penalty risk.", "Check weather-related outage history in diligence"),
            "oem": R("Medium", "Cold-climate packages become standard requirements.", "Offer certified cold-weather kits"),
            "largeload": R("Medium", "Grid stress events may trigger curtailment.", "Plan on-site backup for extreme events"),
            "owner": R("High", "Operating plants must maintain cold-weather plans, training and corrective actions.",
                       "Annual cold-weather preparedness review and training", "Track corrective action plans after freeze events"),
        },
        "stages": {
            "10% Concept": ["Site climate data; design temperature basis"],
            "30% Preliminary": ["Equipment ratings vs. ambient extremes"], "60% Detailed": ["Heat tracing, HVAC and auxiliary load design"],
            "90% Pre-final": ["Freeze-protection documentation package"], "IFC": ["Installation details for freeze protection"],
        },
    },
    {
        "id": "cyber", "name": "Grid cybersecurity (NERC CIP) & supply-chain security",
        "bodies": "NERC · DOE · CISA", "jurisdiction": "US", "sectors": ["Solar", "BESS", "Wind", "Data Center"],
        "pattern": r"\bcip-?\d*\b|cyber|supply[- ]chain (security|risk)|remote access|scada security|ransomware",
        "what": "CIP standards and supply-chain security rules govern how plant control networks, remote access and "
                "equipment from foreign vendors are managed, with growing focus on inverters and BESS controllers.",
        "roles": {
            "engineering": R("Medium", "Control-system architecture must segment networks and control remote access.",
                             "Include an OT network architecture with segmentation and secure remote access", "Specify vendor security requirements"),
            "developer": R("Medium", "Vendor selection may be constrained by security policies.", "Screen vendors for security posture and origin restrictions"),
            "epc": R("Low", "Secure configuration at commissioning.", "Change default credentials; document network configuration"),
            "utility": R("High", "Direct CIP obligations.", "Assess IBR control-center connectivity under CIP"),
            "investor": R("Medium", "Cyber incidents are an operational and reputational risk.", "Add OT security to diligence"),
            "oem": R("High", "Products face security requirements and possible origin restrictions.", "Provide SBOMs and security certifications"),
            "largeload": R("Medium", "Critical-facility security expectations.", "Align site OT security with utility interface requirements"),
            "owner": R("High", "Ongoing patching, access control and monitoring.", "Run OT vulnerability management and access reviews"),
        },
        "stages": {
            "10% Concept": [], "30% Preliminary": ["SCADA/OT architecture concept"], "60% Detailed": ["Network segmentation and remote-access design"],
            "90% Pre-final": ["Security configuration requirements"], "IFC": ["Network drawings and firewall rule documentation"],
        },
    },
    # ======================================================================== Safety & codes
    {
        "id": "bess_safety", "name": "BESS fire & life safety (NFPA 855, UL 9540/9540A, local fire codes)",
        "bodies": "NFPA · UL · AHJs / fire marshals", "jurisdiction": "Global", "sectors": ["BESS", "Data Center"],
        "pattern": r"nfpa ?855|ul ?9540|9540a|fire code|battery fire|bess fire|thermal runaway|fire safety|hazard mitigation|explosion|emergency response plan",
        "what": "Battery projects must meet NFPA 855 / IFC requirements, UL 9540 listing and UL 9540A test data; AHJs increasingly "
                "require hazard mitigation analysis, explosion control, spacing and emergency response plans, especially after high-profile fires.",
        "roles": {
            "engineering": R("High", "Layout, spacing, explosion control, fire detection/suppression and access drive site footprint and permitting.",
                             "Base layout on UL 9540A data for the selected product; confirm separation distances",
                             "Prepare hazard mitigation analysis (HMA) and explosion-control design (NFPA 68/69)",
                             "Engage the AHJ / fire marshal at 30% with a fire-safety design narrative",
                             "Design emergency response access, signage and water supply as required"),
            "developer": R("High", "Permitting risk and community opposition rise after incidents; product choice affects approvals.",
                           "Choose products with complete UL 9540A data and strong field record",
                           "Prepare community and first-responder engagement plans"),
            "epc": R("High", "Installation, commissioning and first-responder training obligations.",
                     "Verify installation per listing; commission detection/suppression with the AHJ",
                     "Deliver first-responder training and site emergency documentation"),
            "utility": R("Medium", "Utility-owned BESS fleets carry the same obligations.", "Standardize BESS safety specifications"),
            "investor": R("High", "Fire events cause total-loss and reputational risk; insurance terms depend on safety design.",
                          "Diligence UL 9540A results, HMA and insurer requirements"),
            "oem": R("High", "Test data and listings are gating items for every sale.", "Keep UL 9540/9540A current for each configuration"),
            "largeload": R("High", "Indoor and on-site BESS/UPS at data centers face strict code limits.", "Coordinate BESS/UPS design with local fire codes early"),
            "owner": R("High", "Ongoing inspection, testing, maintenance and emergency planning.", "Review ERP annually; drill with local responders"),
        },
        "stages": {
            "10% Concept": ["Product short-list with UL 9540A data; spacing and setback screen; AHJ identification"],
            "30% Preliminary": ["Fire-safety design narrative; HMA scope; preliminary layout with separation distances"],
            "60% Detailed": ["Explosion control, detection/suppression and egress design; HMA draft"],
            "90% Pre-final": ["AHJ comments resolved; ERP draft"], "IFC": ["Fire-protection drawings; signage and access details"],
        },
    },
    # ======================================================================== Trade & tax
    {
        "id": "trade", "name": "Tariffs, AD/CVD, FEOC & import restrictions",
        "bodies": "USTR · Commerce · CBP · Treasury", "jurisdiction": "US", "sectors": ["Solar", "BESS", "Wind", "Data Center"],
        "pattern": r"antidumping|anti-dumping|countervailing|ad/cvd|section (201|232|301)|uflpa|\bfeoc\b|foreign entit|prohibited foreign|import (dut|tariff|ban)|tariffs? on|customs|reciprocal tariff",
        "what": "Duties (AD/CVD, Sections 201/232/301, reciprocal tariffs), forced-labour detentions (UFLPA) and foreign-entity-of-concern "
                "(FEOC) rules affect the price, availability and tax-credit eligibility of modules, cells, batteries, inverters and steel.",
        "roles": {
            "engineering": R("Medium", "Equipment substitutions late in design are common when supply changes; design must stay vendor-flexible.",
                             "Keep 30-60% designs vendor-agnostic where possible (module dimensions, string sizing ranges)",
                             "Re-run string sizing, structural and electrical checks when the module or BESS vendor changes"),
            "developer": R("High", "Capex, schedule and tax-credit eligibility all move with trade rules.",
                           "Map supply chain origin for every major component", "Lock pricing with tariff-change clauses",
                           "Confirm FEOC/material-assistance compliance with tax counsel"),
            "epc": R("High", "Procurement risk: detentions, price changes and long lead times.", "Hold supplier traceability documentation; add tariff pass-through terms"),
            "utility": R("Low", "Affects procurement costs for utility-owned projects.", "Update cost assumptions in IRPs and RFP evaluations"),
            "investor": R("High", "Tax-credit eligibility and capex risk.", "Require supply-chain and FEOC diligence; review indemnities"),
            "oem": R("High", "Market access and competitiveness change directly.", "Document origin and traceability; consider US manufacturing"),
            "largeload": R("Low", "Higher cost of on-site energy systems.", "Budget for tariff exposure in BTM systems"),
            "owner": R("Low", "Replacement parts may cost more.", "Stock critical spares before tariff changes"),
        },
        "stages": {
            "10% Concept": ["Supply-chain origin screen for major equipment"], "30% Preliminary": ["Vendor-agnostic design envelope"],
            "60% Detailed": ["Re-validation if equipment changes"], "90% Pre-final": ["Final vendor data incorporated"], "IFC": [],
        },
    },
    {
        "id": "tax_credits", "name": "US clean-energy tax credits (45Y/48E, begin-construction & FEOC rules)",
        "bodies": "Congress · Treasury/IRS", "jurisdiction": "US", "sectors": ["Solar", "Wind", "BESS"],
        "pattern": r"tax credit|\bitc\b|\bptc\b|45y|48e|45x|domestic content|safe[- ]harbou?r|begin(ning)? (of )?construction|inflation reduction act|\bira\b|one big beautiful|\bobbba?\b|placed in service",
        "what": "Under the One Big Beautiful Bill Act (July 2025), wind and solar must have begun construction by 4 July 2026 or be "
                "placed in service by 31 Dec 2027 to claim 45Y/48E; storage is not subject to that placed-in-service deadline; "
                "FEOC / material-assistance restrictions apply from 2026.",
        "roles": {
            "engineering": R("High", "Schedules are now tax-driven: designs must support placed-in-service dates and begin-construction evidence.",
                             "Prioritize IFC packages for projects relying on placed-in-service deadlines",
                             "Support begin-construction documentation (physical work, continuous program of construction)",
                             "Track domestic-content and FEOC data in equipment specifications"),
            "developer": R("High", "Project economics hinge on eligibility; missed deadlines can remove the credit entirely.",
                           "Confirm safe-harbor position and continuous-construction evidence for each project",
                           "Re-sequence the portfolio: storage and safe-harbored projects first"),
            "epc": R("High", "Schedule guarantees tied to placed-in-service dates carry large damages exposure.",
                     "Align LDs and schedule float with tax deadlines", "Document continuous construction progress"),
            "utility": R("Medium", "Procurement costs and resource-mix assumptions change.", "Update RFP pricing expectations"),
            "investor": R("High", "Tax equity and transferability values depend on eligibility.", "Diligence begin-construction and FEOC compliance"),
            "oem": R("High", "Demand timing and domestic-content premiums.", "Offer FEOC-compliant and domestic-content product lines"),
            "largeload": R("Medium", "Cost of clean supply for data centers may rise for wind/solar.", "Lock PPAs with projects that have secured eligibility"),
            "owner": R("Low", "Mostly affects new build; recapture rules matter for transfers.", "Review recapture risk before asset sales"),
        },
        "stages": {
            "10% Concept": ["Identify tax-credit pathway and deadline for the project"],
            "30% Preliminary": ["Schedule plan to placed-in-service; long-lead items"],
            "60% Detailed": ["Domestic-content / FEOC data in specifications"],
            "90% Pre-final": ["Accelerated IFC packages for critical path"], "IFC": ["Issue packages that enable physical work start"],
        },
    },
    # ======================================================================== State & procurement
    {
        "id": "state_procurement", "name": "State procurement, IRPs, RPS & storage targets",
        "bodies": "State PUCs/PSCs · Legislatures", "jurisdiction": "US", "sectors": ["Solar", "BESS", "Wind", "Data Center"],
        "pattern": r"\bpucs?\b|\bpscs?\b|public (utilities|service) commission|integrated resource plan|\birps?\b|renewable portfolio|\brps\b|clean energy standard|storage (target|mandate)|procurement order",
        "what": "State commissions approve utility resource plans and order procurements; new targets for storage and clean energy "
                "create RFP pipelines and set evaluation criteria.",
        "roles": {
            "engineering": R("Medium", "RFP responses need feasibility-level designs and energy yield/BESS sizing quickly.",
                             "Prepare 10% concept templates for likely RFPs", "Pre-screen sites against RFP technical criteria"),
            "developer": R("High", "Defines the near-term offtake pipeline.", "Map sites to upcoming RFPs; prepare bids early"),
            "epc": R("Medium", "Pipeline visibility.", "Pre-qualify with utilities issuing RFPs"),
            "utility": R("High", "Direct obligation to procure and report.", "Plan RFP calendar and evaluation methodology"),
            "investor": R("Medium", "Contracted revenue pipeline.", "Track awarded volumes and pricing"),
            "oem": R("Medium", "Demand forecast.", "Align capacity with state procurement timelines"),
            "largeload": R("Medium", "Large-load growth is reshaping IRPs.", "Participate in IRP proceedings to secure supply"),
            "owner": R("Low", "Repowering and storage-addition opportunities.", "Bid existing sites into storage RFPs"),
        },
        "stages": {"10% Concept": ["RFP-ready concept design and yield/sizing"], "30% Preliminary": [], "60% Detailed": [],
                   "90% Pre-final": [], "IFC": []},
    },
    {
        "id": "permitting", "name": "Permitting, siting & environmental review",
        "bodies": "Federal / state / local agencies", "jurisdiction": "Global", "sectors": ["Solar", "BESS", "Wind", "Data Center"],
        "pattern": r"\bnepa\b|permit(ting|s)?\b|siting|zoning|setback|environmental (review|impact|clearance)|eagle|wetland|\bblm\b|moratorium|land use",
        "what": "Siting rules, setbacks, moratoria and environmental reviews determine what can be built where and how long approvals take.",
        "roles": {
            "engineering": R("Medium", "Setbacks and environmental constraints change layouts and capacity.",
                             "Update constraint maps and re-run layouts", "Prepare permit-level drawings and studies (drainage, glare, noise)"),
            "developer": R("High", "Directly affects pipeline viability and timeline.", "Re-screen sites against new rules; engage communities early"),
            "epc": R("Low", "Construction conditions and environmental compliance.", "Include permit conditions in construction plans"),
            "utility": R("Low", "Affects timing of contracted projects.", "Monitor contracted project permitting risk"),
            "investor": R("Medium", "Permitting risk drives development-stage valuations.", "Diligence permit status and appeal risk"),
            "oem": R("Low", "Indirect.", "-"),
            "largeload": R("High", "Data center zoning, water and noise rules are tightening in many regions.", "Screen sites for zoning and water constraints"),
            "owner": R("Low", "Permit compliance during operations.", "Track permit conditions and renewals"),
        },
        "stages": {"10% Concept": ["Constraint mapping; buildable-area analysis"], "30% Preliminary": ["Permit-level layout and studies"],
                   "60% Detailed": ["Permit conditions incorporated"], "90% Pre-final": [], "IFC": ["Environmental controls on drawings"]},
    },
    {
        "id": "market_rules", "name": "Wholesale market rules, capacity accreditation & ancillary services",
        "bodies": "FERC · ISOs/RTOs", "jurisdiction": "Global", "sectors": ["BESS", "Solar", "Wind"],
        "pattern": r"capacity (market|auction|accreditation)|ancillary|\belcc\b|accreditation|market (rule|design|reform)|frequency (response|regulation)|energy-only|scarcity pricing|resource adequacy",
        "what": "Changes in capacity accreditation (ELCC), ancillary-service products and market design directly change revenue for storage and renewables.",
        "roles": {
            "engineering": R("Medium", "BESS duration and controls should match the products that are actually paid for.",
                             "Re-run BESS sizing/duration trade-offs against new accreditation", "Ensure controls support required ancillary services"),
            "developer": R("High", "Revenue stack and project sizing change.", "Re-model revenues; adjust duration and augmentation plans"),
            "epc": R("Low", "Indirect.", "-"),
            "utility": R("High", "Resource adequacy planning depends on accreditation.", "Update planning reserve and accreditation methods"),
            "investor": R("High", "Merchant revenue assumptions shift.", "Stress-test revenue models"),
            "oem": R("Medium", "Demand shifts toward longer-duration or faster-response products.", "Align product roadmap"),
            "largeload": R("Medium", "Flexible loads may earn demand-response value.", "Assess demand-response participation"),
            "owner": R("High", "Operating strategy and bidding change.", "Update dispatch and bidding strategy"),
        },
        "stages": {"10% Concept": ["BESS duration vs. market products"], "30% Preliminary": ["Augmentation strategy"],
                   "60% Detailed": ["Controls for ancillary services"], "90% Pre-final": [], "IFC": []},
    },
    {
        "id": "supply_prices", "name": "Equipment prices & supply chain (modules, cells, batteries, transformers)",
        "bodies": "Market", "jurisdiction": "Global", "sectors": ["Solar", "BESS", "Wind", "Data Center"],
        "pattern": r"prices? (fall|drop|decline|rise|surge|hit|record)|polysilicon|cell prices|module prices|lithium (price|carbonate)|oversupply|supply glut|lead times?|transformer shortage",
        "what": "Price and lead-time moves for modules, cells, batteries and HV equipment change project economics and schedules.",
        "roles": {
            "engineering": R("Low", "Equipment choices and DC/AC ratios may be re-optimized.", "Re-optimize DC/AC ratio or BESS configuration on major price moves"),
            "developer": R("Medium", "Capex and bid pricing.", "Update bid pricing; time procurement"),
            "epc": R("Medium", "Pricing risk on fixed-price contracts.", "Index or hedge major equipment pricing"),
            "utility": R("Low", "Procurement cost expectations.", "Update cost assumptions"),
            "investor": R("Medium", "Returns sensitivity.", "Refresh capex assumptions"),
            "oem": R("High", "Margins and competitiveness.", "Adjust pricing and capacity"),
            "largeload": R("Low", "On-site system costs.", "-"),
            "owner": R("Low", "Repowering and spares economics.", "Reassess repowering cases"),
        },
        "stages": {"10% Concept": ["Update cost basis for feasibility"], "30% Preliminary": ["DC/AC and configuration optimization"],
                   "60% Detailed": [], "90% Pre-final": [], "IFC": []},
    },
    # ======================================================================== India
    {
        "id": "india_almm", "name": "India ALMM (List-I modules, List-II cells), DCR & customs duty",
        "bodies": "MNRE · Ministry of Finance", "jurisdiction": "India", "sectors": ["Solar"],
        "pattern": r"\balmm\b|list-?(i|ii|iii|1|2|3)\b.{0,20}(cell|module|wafer)|\bdcr\b|domestic content requirement|basic customs duty|\bbcd\b",
        "what": "ALMM List-II for solar cells applies from 1 June 2026 (List-I modules must use List-II cells for covered projects; "
                "List-III for wafers proposed from 1 June 2028). Exemptions depend on bid dates and project category.",
        "roles": {
            "engineering": R("High", "Module/cell selection narrows to listed manufacturers; module datasheets change string design and layouts.",
                             "Restrict module options in specs to ALMM List-I models with List-II cells (unless exempt)",
                             "Re-run string sizing, energy yield and structural design on module change",
                             "Document ALMM compliance in the design basis and procurement specs"),
            "developer": R("High", "Supply availability and price of compliant modules drive bid tariffs and timelines.",
                           "Confirm each project's exemption status (bid date, category)", "Secure compliant supply before bidding"),
            "epc": R("High", "Procurement must deliver compliant modules with traceable cells.", "Verify cell traceability documents on delivery"),
            "utility": R("Medium", "DISCOM tender tariffs and timelines reflect domestic supply.", "Align tender timelines with supply capacity"),
            "investor": R("Medium", "Compliance affects eligibility and tariffs.", "Diligence ALMM compliance and exemption claims"),
            "oem": R("High", "Domestic cell capacity becomes the bottleneck and the opportunity.", "Expand List-II-eligible cell capacity"),
            "largeload": R("Low", "Captive/open-access solar costs for data centers.", "Factor ALMM costs into captive power plans"),
            "owner": R("Low", "Affects replacements and expansions.", "Check ALMM requirements for capacity additions"),
        },
        "stages": {"10% Concept": ["ALMM/DCR applicability screen"], "30% Preliminary": ["Module envelope limited to compliant models"],
                   "60% Detailed": ["String sizing/yield on selected module"], "90% Pre-final": ["Final module datasheet incorporated"],
                   "IFC": ["Procurement specs with ALMM compliance clauses"]},
    },
    {
        "id": "india_grid", "name": "India grid connectivity, GNA & CEA technical standards",
        "bodies": "CERC · CEA · Grid-India · CTUIL", "jurisdiction": "India", "sectors": ["Solar", "Wind", "BESS"],
        "pattern": r"\bcerc\b|\bcea\b|connectivity|general network access|\bgna\b|\bists\b|deviation settlement|\bdsm\b|grid code|forecasting and scheduling|ctuil|grid-?india",
        "what": "CERC connectivity/GNA regulations, CEA technical standards for connectivity and the grid code govern how RE and BESS "
                "connect to the ISTS, with requirements for reactive support, ride-through, forecasting and deviation settlement.",
        "roles": {
            "engineering": R("High", "Connectivity applications and CEA technical standards drive substation, reactive and protection design.",
                             "Design to CEA technical standards for connectivity (reactive capability, LVRT/HVRT, power quality)",
                             "Prepare connectivity application data and compliance studies", "Include forecasting & scheduling interfaces in SCADA design"),
            "developer": R("High", "Connectivity timelines and charges set COD feasibility.", "Secure connectivity early; track ISTS charge treatment"),
            "epc": R("Medium", "Pooling substation and transmission interfaces.", "Coordinate CTUIL milestones with construction"),
            "utility": R("High", "Transmission planning and scheduling obligations.", "Plan ISTS expansion around RE zones"),
            "investor": R("Medium", "DSM penalties and curtailment affect revenue.", "Diligence forecasting accuracy and connectivity status"),
            "oem": R("Medium", "Inverters/PCS must meet CEA standards.", "Certify products to CEA requirements"),
            "largeload": R("Medium", "Green open access and connectivity for data center supply.", "Plan open-access and connectivity routes"),
            "owner": R("High", "Forecasting, scheduling and DSM exposure in operations.", "Improve forecasting; monitor DSM charges"),
        },
        "stages": {"10% Concept": ["Connectivity route and substation availability"], "30% Preliminary": ["Reactive and protection concept per CEA"],
                   "60% Detailed": ["Compliance studies for connectivity"], "90% Pre-final": ["Final settings and SCADA interfaces"],
                   "IFC": ["Substation and bay drawings"]},
    },
    {
        "id": "india_tenders", "name": "India tender design: FDRE, RTC, BESS VGF & MNRE schemes",
        "bodies": "MNRE · SECI · NTPC · NHPC · SJVN · State DISCOMs", "jurisdiction": "India", "sectors": ["Solar", "Wind", "BESS"],
        "pattern": r"\bfdre\b|firm and dispatchable|round[- ]the[- ]clock|\brtc\b|viability gap|\bvgf\b|peak power|assured peak|mnre (guidelines|scheme)|pm[- ]kusum|pm surya|\brfs\b|request for selection",
        "what": "Indian auctions increasingly require firm, dispatchable or peak supply (FDRE, RTC, assured peak), pairing solar/wind with BESS; "
                "VGF schemes support standalone storage.",
        "roles": {
            "engineering": R("High", "Hybrid sizing (solar + wind + BESS) to meet availability and peak obligations is the core technical risk in bids.",
                             "Run hourly hybrid sizing against the tender's availability/peak requirements",
                             "Size BESS power/energy and augmentation for the contract term", "Design controls for dispatch commitments"),
            "developer": R("High", "Bid competitiveness depends on optimized hybrid configuration.", "Optimize configuration per tender; price shortfall penalties"),
            "epc": R("Medium", "Integrated hybrid EPC scope.", "Build hybrid EPC capability and BESS integration"),
            "utility": R("High", "Procurement design to meet peak demand.", "Set availability and penalty structures"),
            "investor": R("Medium", "Penalty exposure for shortfall.", "Stress-test availability assumptions"),
            "oem": R("Medium", "Large BESS demand.", "Prepare for domestic BESS volume"),
            "largeload": R("Medium", "RTC supply suits data center load profiles.", "Evaluate RTC/FDRE supply for campuses"),
            "owner": R("Medium", "Dispatch performance obligations.", "Monitor availability vs. contract"),
        },
        "stages": {"10% Concept": ["Hybrid sizing vs. tender requirements"], "30% Preliminary": ["BESS sizing and augmentation plan"],
                   "60% Detailed": ["Hybrid controls and EMS design"], "90% Pre-final": [], "IFC": []},
    },
    # ======================================================================== UK / EU
    {
        "id": "uk_eu_grid", "name": "UK/EU grid connection reform & network codes",
        "bodies": "Ofgem · NESO · ENTSO-E · European Commission", "jurisdiction": "UK/EU", "sectors": ["Solar", "Wind", "BESS", "Data Center"],
        "pattern": r"\bofgem\b|\bneso\b|gate ?2|connection reform|network code|requirements for generators|\brfg\b|net[- ]zero industry act|\bnzia\b|grid connection queue",
        "what": "Great Britain's connection reform (Gate 2 readiness criteria) and EU network codes / NZIA reshape queue positions, "
                "technical requirements and non-price criteria in auctions.",
        "roles": {
            "engineering": R("Medium", "Readiness evidence and code compliance studies must be produced earlier.",
                             "Prepare readiness evidence (site, design maturity)", "Check RfG/Grid Code compliance requirements"),
            "developer": R("High", "Queue positions may be re-ordered; non-ready projects lose places.", "Evidence readiness; rationalize pipeline"),
            "epc": R("Low", "Timing of starts.", "Track reprioritized connection dates"),
            "utility": R("High", "TSOs/DNOs implement new processes.", "Process re-ordering and offers"),
            "investor": R("High", "Valuation of development pipelines.", "Re-value queue positions"),
            "oem": R("Medium", "Non-price criteria (NZIA) affect supplier selection.", "Prepare sustainability/resilience documentation"),
            "largeload": R("Medium", "Demand connections also reformed.", "Review demand connection offers"),
            "owner": R("Low", "Indirect.", "-"),
        },
        "stages": {"10% Concept": ["Readiness evidence package"], "30% Preliminary": ["Grid code compliance plan"],
                   "60% Detailed": ["Compliance studies"], "90% Pre-final": [], "IFC": []},
    },
]
SHORT = {"nerc_ibr": "NERC IBR rules", "ieee2800": "IEEE 2800 / 1547", "ferc_interconnection": "Interconnection reform",
         "ferc_transmission": "Transmission planning", "large_load": "Large loads / co-location", "cold_weather": "Extreme weather",
         "cyber": "Cyber / CIP", "bess_safety": "BESS fire safety", "trade": "Tariffs & FEOC", "tax_credits": "Tax credits",
         "state_procurement": "State procurement", "permitting": "Permitting & siting", "market_rules": "Market rules",
         "supply_prices": "Equipment prices", "india_almm": "India ALMM / DCR", "india_grid": "India connectivity",
         "india_tenders": "India FDRE / RTC", "uk_eu_grid": "UK/EU grid reform"}
for pb in PLAYBOOKS:
    pb["_rx"] = re.compile(pb["pattern"], re.I)
    pb["short"] = SHORT.get(pb["id"], pb["name"][:24])

# ----------------------------------------------------------------------------- generic perspectives
GENERIC = {
    "RFP / Tender": {
        "name": "New procurement / tender",
        "roles": {
            "engineering": R("Medium", "Opportunity for owner's-engineer, bid-support and design scopes.",
                             "Contact likely bidders to offer 10%-30% bid designs, yield/BESS sizing and interconnection studies",
                             "Check technical requirements (availability, duration, grid code) for design implications"),
            "developer": R("High", "New offtake opportunity.", "Bid/no-bid review: site fit, interconnection, price", "Line up EPC and engineering partners"),
            "epc": R("Medium", "Future EPC pipeline.", "Pre-qualify and support bidders with pricing"),
            "utility": R("Low", "Peer procurement signal.", "Benchmark terms and pricing"),
            "investor": R("Low", "Pipeline indicator.", "Track awards and tariffs"),
            "oem": R("Medium", "Demand signal for equipment.", "Engage bidders with indicative pricing"),
            "largeload": R("Low", "Supply additions in the region.", "Monitor for potential PPA counterparties"),
            "owner": R("Low", "Repowering/expansion opportunity.", "Consider bidding existing sites"),
        },
        "stages": {"10% Concept": ["Bid-stage concept, yield/sizing and cost estimate"], "30% Preliminary": ["Bid technical submission support"],
                   "60% Detailed": [], "90% Pre-final": [], "IFC": []},
    },
    "Deals & Finance": {
        "name": "Deal, PPA or financing",
        "roles": {
            "engineering": R("Low", "Signals projects moving toward construction: owner's-engineer, lender's-engineer and design scopes.",
                             "Offer independent engineer / design services to the counterparties", "Track financial close dates for IFC demand"),
            "developer": R("Medium", "Pricing and partner benchmarks.", "Benchmark PPA terms and valuation"),
            "epc": R("Medium", "Projects approaching NTP.", "Contact sponsors for EPC tenders"),
            "utility": R("Low", "Market activity.", "-"),
            "investor": R("High", "Comparable transactions and valuation signals.", "Update comps and pipeline"),
            "oem": R("Medium", "Upcoming orders.", "Engage new owners for supply"),
            "largeload": R("Medium", "Clean supply contracting trends.", "Benchmark PPA structures"),
            "owner": R("Low", "Portfolio market values.", "Track valuation multiples"),
        },
        "stages": {"10% Concept": [], "30% Preliminary": [], "60% Detailed": ["Lender technical diligence support"],
                   "90% Pre-final": [], "IFC": ["IFC packages ahead of NTP"]},
    },
    "Projects": {
        "name": "Project milestone",
        "roles": {
            "engineering": R("Low", "Reference point for design benchmarks and competitor activity.", "Capture lessons learned and benchmarks"),
            "developer": R("Low", "Competitor activity.", "Benchmark timelines and configuration"),
            "epc": R("Low", "Competitor activity.", "Benchmark schedule and costs"),
            "utility": R("Low", "New resources on the system.", "Update models"),
            "investor": R("Low", "Operating asset additions.", "-"),
            "oem": R("Low", "Reference installations.", "-"),
            "largeload": R("Low", "Regional supply additions.", "-"),
            "owner": R("Low", "Fleet benchmarks.", "-"),
        },
        "stages": {s: [] for s in STAGES},
    },
}
GENERIC["News"] = GENERIC["Projects"]
GENERIC["Policy & Regulation"] = {
    "name": "Policy or regulatory change",
    "roles": {r: R("Medium", "Regulatory change that may alter requirements, costs or timelines.",
                   "Read the source order/notice and confirm applicability", "Log in the regulatory register with an owner and due date")
              for r in ROLES},
    "stages": {"10% Concept": ["Applicability screen"], "30% Preliminary": ["Update Basis of Design if applicable"],
               "60% Detailed": [], "90% Pre-final": [], "IFC": []},
}


def match_playbooks(title: str, summary: str = "", sectors=None, max_n: int = 2):
    """Return playbooks triggered by the text (headline hits rank above summary-only hits)."""
    title = title or ""
    text = f"{title} {summary or ''}"
    hits = []
    for pb in PLAYBOOKS:
        if pb["_rx"].search(title):
            hits.append((2, pb))
        elif pb["_rx"].search(text):
            hits.append((1, pb))
    hits.sort(key=lambda x: -x[0])
    return [pb for _, pb in hits[:max_n]]


def perspective(item: dict, role: str):
    """Combined view for one item and one role: list of (source_name, guidance, stages, playbook_or_None)."""
    is_tender = item.get("type") == "RFP / Tender"
    pbs = match_playbooks(item.get("title", ""), item.get("summary", ""), item.get("sectors"), max_n=1 if is_tender else 2)
    if not pbs and "Data Center" in (item.get("sectors") or []):   # campus/load stories -> large-load playbook
        pbs = [pb for pb in PLAYBOOKS if pb["id"] == "large_load"]
    out = []
    if is_tender:                      # a tender is first an opportunity (by procurement archetype), then rules to design to
        rfps = match_rfps(item.get("title", ""), item.get("summary", ""))
        for rf in rfps:
            out.append((rf["name"], rfp_guidance(rf, role), rf["stages"], None))
        if not rfps:
            gen = GENERIC["RFP / Tender"]
            out.append((gen["name"], gen["roles"][role], gen["stages"], None))
    for pb in pbs:
        g = pb["roles"].get(role)
        if g:
            out.append((pb["name"], g, pb["stages"], pb))
    if not out:
        gen = GENERIC.get(item.get("type"), GENERIC["News"])
        out.append((gen["name"], gen["roles"][role], gen["stages"], None))
    return out


def severity_of(views) -> str:
    best = max((SEV_ORDER[g["severity"]] for _, g, _, _ in views), default=1)
    return {3: "High", 2: "Medium", 1: "Low"}[best]


def all_perspectives(item: dict):
    """{role: (views, severity)} for every stakeholder."""
    out = {}
    for r in ROLES:
        v = perspective(item, r)
        out[r] = (v, severity_of(v))
    return out

# ======================================================================
# core/newspaper.py
# ======================================================================
# Broadsheet-style PDF newspaper of the latest energy news.
#
# Layout rules
#   * Front page: masthead, numbers strip, lead story and a Tender Watch table sized to its content,
#     then five news columns.
#   * Every story opens with a dateline: the date and hour it was published, in the edition's time zone.
#   * Pages are always full: once the edition's own stories are placed, the remaining space on the last
#     page is filled with the next most recent stories ("More from the wire") from a top-up pool.
import io
import re
from datetime import datetime, timezone
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A3
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, FrameBreak, KeepInFrame, KeepTogether, NextPageTemplate,
                                PageTemplate, Paragraph, Spacer, Table, TableStyle)
from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.platypus import PageBreak
from reportlab.platypus.flowables import HRFlowable


PAPER = colors.HexColor("#FCE9DC")
INKC = colors.HexColor("#111111")
RULE = colors.HexColor("#B8957F")
REDC = colors.HexColor("#A50E0E")
GREY = colors.HexColor("#555555")

W, H = A3
M = 14 * mm
NCOLS = 5
GUTTER = 6 * mm
COL_W = (W - 2 * M - (NCOLS - 1) * GUTTER) / NCOLS
MAST_H = 78 * mm
FOOT = 8 * mm

SECTIONS = [
    ("RFP / Tender", "TENDERS & RFPs"),
    ("Solar", "SOLAR"),
    ("BESS", "ENERGY STORAGE"),
    ("Wind", "WIND"),
    ("Data Center", "DATA CENTRES & LARGE LOADS"),
    ("Policy & Regulation", "POLICY & REGULATION"),
    ("Deals & Finance", "DEALS, PPAs & FINANCE"),
    ("Grid", "GRID & MARKETS"),
]
TZ_LABEL = {"UTC": "UTC", "Asia/Kolkata": "IST", "America/New_York": "ET", "Europe/London": "UK",
            "Australia/Sydney": "AEST", "Asia/Dubai": "GST"}

# ---------------------------------------------------------------- text helpers
_REPL = {"₹": "Rs ", "→": "->", "←": "<-", " ": " ", " ": " ", " ": " ", "‑": "-"}


def clean(text) -> str:
    if not isinstance(text, str):
        return ""
    for a, b in _REPL.items():
        text = text.replace(a, b)
    text = text.encode("cp1252", errors="ignore").decode("cp1252")   # standard PDF fonts = cp1252
    return escape(re.sub(r"\s+", " ", text).strip())


def cap_text(r) -> str:
    parts = []
    if r.get("capacity_mw", 0) and r["capacity_mw"] > 0:
        v = r["capacity_mw"]
        parts.append(f"{v / 1000:,.1f} GW".replace(".0 ", " ") if v >= 1000 else f"{v:,.0f} MW")
    if r.get("capacity_mwh", 0) and r["capacity_mwh"] > 0:
        v = r["capacity_mwh"]
        parts.append(f"{v / 1000:,.1f} GWh".replace(".0 ", " ") if v >= 1000 else f"{v:,.0f} MWh")
    return " / ".join(parts)


# ---------------------------------------------------------------- styles
S = {
    "lead": ParagraphStyle("lead", fontName="Times-Bold", fontSize=38, leading=40, textColor=INKC, spaceAfter=6),
    "deck": ParagraphStyle("deck", fontName="Times-Italic", fontSize=14, leading=18, textColor=colors.HexColor("#333333"), spaceAfter=5),
    "by": ParagraphStyle("by", fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=REDC, spaceAfter=4),
    "date": ParagraphStyle("date", fontName="Helvetica-Bold", fontSize=7, leading=8.6, textColor=REDC, spaceAfter=1.5),
    "body": ParagraphStyle("body", fontName="Times-Roman", fontSize=9.2, leading=11.6, alignment=TA_JUSTIFY, textColor=INKC, spaceAfter=3),
    "h1": ParagraphStyle("h1", fontName="Times-Bold", fontSize=17, leading=19, textColor=INKC, spaceAfter=3),
    "h2": ParagraphStyle("h2", fontName="Times-Bold", fontSize=12.5, leading=14.5, textColor=INKC, spaceAfter=2),
    "h3": ParagraphStyle("h3", fontName="Times-Bold", fontSize=10.5, leading=12.4, textColor=INKC, spaceAfter=1.5),
    "meta": ParagraphStyle("meta", fontName="Helvetica", fontSize=6.6, leading=8.2, textColor=GREY, spaceAfter=2),
    "sect": ParagraphStyle("sect", fontName="Helvetica-Bold", fontSize=9, leading=11, textColor=colors.white),
    "cell": ParagraphStyle("cell", fontName="Times-Roman", fontSize=9, leading=11, textColor=INKC),
    "cellr": ParagraphStyle("cellr", fontName="Helvetica-Bold", fontSize=7, leading=8.6, textColor=REDC),
    "cellb": ParagraphStyle("cellb", fontName="Helvetica-Bold", fontSize=7.2, leading=8.5, textColor=INKC),
    "takeh": ParagraphStyle("takeh", fontName="Helvetica-Bold", fontSize=6.6, leading=8.2, textColor=REDC, spaceAfter=1.5),
    "takei": ParagraphStyle("takei", fontName="Times-Italic", fontSize=8.4, leading=10.2, textColor=INKC, spaceAfter=1.5),
    "takea": ParagraphStyle("takea", fontName="Times-Roman", fontSize=8.2, leading=9.8, textColor=INKC, leftIndent=7,
                            bulletIndent=0, spaceAfter=0.6),
    "takes": ParagraphStyle("takes", fontName="Helvetica-Bold", fontSize=6.2, leading=8, textColor=GREY),
    "ah1": ParagraphStyle("ah1", fontName="Times-Bold", fontSize=34, leading=36, textColor=INKC, spaceAfter=2),
    "ahs": ParagraphStyle("ahs", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=REDC, spaceAfter=8),
    "tcell": ParagraphStyle("tcell", fontName="Times-Roman", fontSize=8.6, leading=10.4, textColor=INKC),
    "tcellb": ParagraphStyle("tcellb", fontName="Times-Bold", fontSize=8.8, leading=10.6, textColor=INKC),
    "tcells": ParagraphStyle("tcells", fontName="Helvetica", fontSize=6.6, leading=8, textColor=GREY),
    "exh": ParagraphStyle("exh", fontName="Helvetica-Bold", fontSize=8.2, leading=10, textColor=REDC, spaceAfter=4),
    "exi": ParagraphStyle("exi", fontName="Times-Roman", fontSize=9.6, leading=11.8, textColor=INKC, spaceAfter=3.5),
    "small": ParagraphStyle("small", fontName="Times-Roman", fontSize=8.4, leading=10.4, textColor=INKC, spaceAfter=3),
    "more": ParagraphStyle("more", fontName="Helvetica-Bold", fontSize=6.6, leading=9, textColor=REDC, spaceAfter=6),
}


def section_bar(title: str, width: float = COL_W):
    t = Table([[Paragraph(title, S["sect"])]], colWidths=[width])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), REDC), ("LEFTPADDING", (0, 0), (-1, -1), 5),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                           ("LINEBELOW", (0, 0), (-1, -1), 1.2, INKC)]))
    return t


def rule(width=0.6, color=INKC, space=4):
    return HRFlowable(width="100%", thickness=width, color=color, spaceBefore=space, spaceAfter=space)


class Edition:
    """Per-build settings shared by the helpers (time zone)."""

    def __init__(self, tz: str):
        self.tz = ZoneInfo(tz)
        self.tzl = TZ_LABEL.get(tz, tz)

    def stamp(self, ts, fmt="%a %d %b %Y · %H:%M"):
        if pd.isna(ts):
            return ""
        return f"{pd.Timestamp(ts).tz_convert(self.tz):{fmt}} {self.tzl}".upper().replace("·", "&middot;")


def take_box(views, sev, role, width=COL_W):
    """Boxed 'Engineering take' (or other perspective) placed under a story."""
    lab = ROLES[role][0].upper()
    parts = [Paragraph(f"&#9650; ACTIONS FOR THIS STORY &middot; {clean(lab)} &middot; {sev.upper()} IMPACT", S["takeh"]),
             Paragraph(clean(views[0][1]["impact"]), S["takei"])]
    acts = []
    for _, g, _, _ in views:
        acts += [a for a in g["actions"] if a and a != "-"]
    for a in acts[:3]:
        parts.append(Paragraph(clean(a), S["takea"], bulletText="\u2022"))
    if role == "engineering":
        stg = [st.split()[0] for st in STAGES if any(v[2].get(st) for v in views)]
        if stg:
            parts.append(Paragraph("DESIGN STAGES: " + " &middot; ".join(stg), S["takes"]))
    t = Table([[parts]], colWidths=[width])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF6EE")),
                           ("LINEBEFORE", (0, 0), (0, -1), 2.2, REDC), ("BOX", (0, 0), (-1, -1), .3, RULE),
                           ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


ROLE_SHORT = {"engineering": "Engineering", "developer": "Developer", "epc": "EPC", "utility": "Utility",
              "investor": "Investor", "oem": "OEM", "largeload": "Large load", "owner": "Owner/O&M"}


def take_box_all(ap, width=COL_W):
    rows = [[Paragraph("&#9650; ACTIONS FOR THIS STORY &middot; ALL PERSPECTIVES", S["takeh"]), "", ""]]
    for role_, (vs, sev) in ap.items():
        act = next((a for v in vs for a in v[1]["actions"] if a and a != "-"), "Monitor")
        if len(act) > 78:
            act = act[:78].rsplit(" ", 1)[0] + "..."
        rows.append([Paragraph(f"<b>{ROLE_SHORT[role_]}</b>", S["takes"]),
                     Paragraph(f"<b>{sev[0]}</b>", ParagraphStyle("sv", parent=S["takes"],
                               textColor=REDC if sev == "High" else (colors.HexColor("#B45309") if sev == "Medium" else GREY))),
                     Paragraph(clean(act), ParagraphStyle("ta", parent=S["takea"], fontSize=7, leading=8.2, leftIndent=0))])
    t = Table(rows, colWidths=[width * .27, width * .07, width * .66])
    t.setStyle(TableStyle([("SPAN", (0, 0), (-1, 0)), ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF6EE")),
                           ("LINEBEFORE", (0, 0), (0, -1), 2.2, REDC), ("BOX", (0, 0), (-1, -1), .3, RULE),
                           ("LINEBELOW", (0, 1), (-1, -2), .2, colors.HexColor("#EBD3C3")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                           ("TOPPADDING", (0, 0), (-1, -1), 1.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6)]))
    return t


def story_block(r, ed: Edition, size="h2", with_summary=True, take=None):
    place = ", ".join(c for c in r["countries"][:2] if c != "Global")
    meta = clean(str(r["publisher"])).upper() + (f" &middot; {clean(place).upper()}" if place else "")
    out = [Paragraph(ed.stamp(r["published"]), S["date"]),
           Paragraph(f'<a href="{escape(r["link"])}">{clean(r["title"])}</a>', S[size]),
           Paragraph(meta, S["meta"])]
    summ = clean(r.get("summary", ""))
    if with_summary and summ and summ.lower()[:40] != clean(r["title"]).lower()[:40]:
        out.append(Paragraph(summ, S["body"]))
    cap = cap_text(r)
    extra = []
    if cap:
        extra.append(f"<b>Capacity:</b> {cap}")
    if pd.notna(r.get("deadline")):
        extra.append(f"<b>Bid due:</b> {pd.Timestamp(r['deadline']):%d %b %Y}")
    if extra:
        out.append(Paragraph(" &nbsp;|&nbsp; ".join(extra), S["body"]))
    out.append(Paragraph(f'<a href="{escape(r["link"])}">READ MORE &raquo;</a>', S["more"]))
    if take is not None:
        out += [take, Spacer(1, 4)]
    return out


# ---------------------------------------------------------------- charts & annex tables
def bar_chart(title, labels, values, w, h, horizontal=True, color=REDC):
    d = Drawing(w, h)
    d.add(String(0, h - 10, title.upper(), fontName="Helvetica-Bold", fontSize=7.5, fillColor=INKC))
    if not values or max(values) <= 0:
        d.add(String(0, h - 26, "No data in this edition.", fontName="Times-Italic", fontSize=8, fillColor=GREY))
        return d
    bc = HorizontalBarChart() if horizontal else VerticalBarChart()
    if horizontal:
        labels, values = labels[::-1], values[::-1]
        bc.x, bc.y, bc.width, bc.height = 78, 4, w - 100, h - 22
    else:
        bc.x, bc.y, bc.width, bc.height = 22, 16, w - 30, h - 34
    bc.data = [values]
    bc.categoryAxis.categoryNames = [str(x)[:16] for x in labels]
    bc.categoryAxis.labels.fontName = "Helvetica"
    bc.categoryAxis.labels.fontSize = 6.8
    bc.categoryAxis.strokeColor = RULE
    bc.valueAxis.valueMin = 0
    bc.valueAxis.labels.fontSize = 6
    bc.valueAxis.strokeColor = RULE
    bc.valueAxis.gridStrokeColor = colors.HexColor("#E8D3C4")
    bc.valueAxis.visibleGrid = 1
    bc.bars[0].fillColor = color
    bc.bars[0].strokeColor = None
    bc.barLabelFormat = "%d" if all(float(v).is_integer() for v in values) else "%.1f"
    bc.barLabels.fontSize = 6.5
    bc.barLabels.nudge = 7
    if horizontal:
        bc.barLabels.boxAnchor = "w"
    d.add(bc)
    return d


def grid_table(rows, widths, header=True):
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 1), (-1, -1), .3, RULE),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style += [("LINEABOVE", (0, 0), (-1, 0), 1.5, INKC), ("LINEBELOW", (0, 0), (-1, 0), .8, INKC),
                  ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F6DCCB"))]
    t.setStyle(TableStyle(style))
    return t


def hp(text):
    return Paragraph(f"<b>{text}</b>", S["cellb"])


def tender_table(rfp: pd.DataFrame, width: float, ed: Edition):
    hdr = ["PUBLISHED", "TENDER / RFP", "MARKET", "SIZE", "BID DUE"]
    rows = [[Paragraph(f"<b>{h}</b>", S["cellb"]) for h in hdr]]
    for _, r in rfp.iterrows():
        due = pd.Timestamp(r["deadline"]).strftime("%d %b %Y") if pd.notna(r.get("deadline")) else "TBD"
        rows.append([Paragraph(ed.stamp(r["published"], "%d %b · %H:%M"), S["cellr"]),
                     Paragraph(f'<a href="{escape(r["link"])}">{clean(r["title"])[:160]}</a>', S["cell"]),
                     Paragraph(clean(", ".join(r["countries"][:2])), S["cell"]),
                     Paragraph(cap_text(r) or "-", S["cell"]), Paragraph(due, S["cell"])])
    t = Table(rows, colWidths=[width * .13, width * .53, width * .13, width * .12, width * .09], repeatRows=1)
    t.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (-1, 0), 1.5, INKC), ("LINEBELOW", (0, 0), (-1, 0), .8, INKC),
        ("LINEBELOW", (0, 1), (-1, -1), .3, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def height_of(flowables, width):
    return sum(f.wrap(width, 10_000)[1] + f.getSpaceBefore() + f.getSpaceAfter() for f in flowables)


# ---------------------------------------------------------------- story selection
def bucket_of(r) -> str:
    if r["type"] in ("RFP / Tender", "Policy & Regulation", "Deals & Finance"):
        return r["type"]
    return next((s for s in ["Solar", "BESS", "Wind", "Data Center", "Grid"] if s in r["sectors"]), "Grid")


def pick_lead(df: pd.DataFrame):
    if df.empty:
        return None
    age = (pd.Timestamp.now(tz="UTC") - df["published"]).dt.total_seconds() / 3600
    size = (df["capacity_mw"].fillna(0) + df["capacity_mwh"].fillna(0)).clip(upper=5000) / 500
    score = size + df["type"].isin(["RFP / Tender", "Policy & Regulation"]) * 3 - age / 12
    score += df["summary"].fillna("").str.len().clip(upper=300) / 150
    return df.loc[score.idxmax()]


class NeedSpace(Flowable):
    """Zero-size marker: if less than `h` points remain in the frame, move on to the next frame."""

    def __init__(self, h):
        super().__init__()
        self.h = h

    def wrap(self, aw, ah):
        return (0, 0) if ah >= self.h else (0, ah + 1)

    def split(self, aw, ah):
        return []

    def draw(self):
        pass


class _EndMarker(Flowable):
    """Zero-size flowable placed last; the doc template records where it landed."""

    def wrap(self, *_):
        return 0, 0

    def draw(self):
        pass


class _Doc(BaseDocTemplate):
    end_state = None

    def afterFlowable(self, flowable):
        if isinstance(flowable, _EndMarker):
            f = self.frame
            self.end_state = (self.page, f.id, f._y - f._y1)


# ---------------------------------------------------------------- build
def build_newspaper(df: pd.DataFrame, edition: str = "Global Edition", brand: str = "Sunstripe",
                    kicker: str = "THE ENERGY DAILY", max_per_section: int = 1000, pool: pd.DataFrame = None,
                    tz: str = "UTC", tender_rows: int = 10, role: str = None) -> bytes:
    """df: the edition's stories. pool: extra recent stories used only to fill leftover space on the last page."""
    df = df.sort_values("published", ascending=False).drop_duplicates("id")
    ed = Edition(tz)
    if pool is None or pool.empty:
        pool = pd.DataFrame()
    else:
        pool = pool[~pool["id"].isin(df["id"])].drop_duplicates("id")
        if "_global" not in pool:
            pool = pool.assign(_global=False)
        # same-market stories first (newest first), then the global wire
        pool = pool.sort_values(["_global", "published"], ascending=[True, False])

    # overflow beyond the per-section cap tops up the page first, then the external pool
    kept, spill = [], []
    counts = {}
    for _, r in df.iterrows():
        b = bucket_of(r)
        counts[b] = counts.get(b, 0) + 1
        (kept if counts[b] <= max_per_section else spill).append(r)
    main = pd.DataFrame(kept)
    filler = pd.concat([pd.DataFrame(spill), pool], ignore_index=True) if spill or not pool.empty else pd.DataFrame()

    def render(n_fill: int):
        buf = io.BytesIO()
        pdf = _render(main, filler.head(n_fill) if n_fill else pd.DataFrame(), buf, ed, edition, brand, kicker,
                      tender_rows if not role else min(tender_rows, 4), role)
        return pdf, buf.getvalue()

    doc, data = render(0)
    if filler.empty or doc.end_state is None:
        return data
    pages0 = doc.end_state[0]
    # largest number of filler stories that still fits on the same number of pages (binary search)
    lo, hi, best = 1, min(len(filler), 120), data
    while lo <= hi:
        mid = (lo + hi) // 2
        d, b = render(mid)
        if d.end_state and d.end_state[0] == pages0:
            best, lo = b, mid + 1
        else:
            hi = mid - 1
    return best


def _render(df, filler, buf, ed, edition, brand, kicker, tender_rows, role=None):
    today = datetime.now(timezone.utc).astimezone(ed.tz)
    full_w = W - 2 * M
    # ---- per-story perspective (impact, actions, stages) for the chosen stakeholder
    VIEWS, ALLV = {}, {}
    if role:
        for frame_ in (df, filler):
            for _, r in (frame_.iterrows() if not frame_.empty else []):
                item = {"title": r["title"], "summary": r.get("summary", ""), "type": r["type"], "sectors": r["sectors"]}
                if role == "all":
                    ap = all_perspectives(item)
                    ALLV[r["id"]] = ap
                    best = max(ap.values(), key=lambda x: SEV_ORDER[x[1]])
                    VIEWS[r["id"]] = (ap["developer"][0], best[1])
                else:
                    v = perspective(item, role)
                    VIEWS[r["id"]] = (v, severity_of(v))

    def take_for(r, width=COL_W):
        if not role or r["id"] not in VIEWS:
            return None
        v, sev = VIEWS[r["id"]]
        if not any(x[3] for x in v) and sev == "Low" and r["type"] != "RFP / Tender":
            return None
        if role == "all":
            return take_box_all(ALLV[r["id"]], width)
        return take_box(v, sev, role, width)
    rfp = df[df["type"] == "RFP / Tender"] if not df.empty else df
    stats = [
        ("STORIES", f"{len(df) + len(filler):,}"),
        ("RFPs & TENDERS", f"{len(rfp):,}"),
        ("TENDERED", f"{rfp['capacity_mw'].sum() / 1000:,.1f} GW" if not rfp.empty else "0 GW"),
        ("STORAGE", f"{rfp['capacity_mwh'].sum() / 1000:,.1f} GWh" if not rfp.empty else "0 GWh"),
        ("POLICY MOVES", f"{int((df['type'] == 'Policy & Regulation').sum()) if not df.empty else 0}"),
        ("MARKETS", f"{len({c for v in df['countries'] for c in v if c != 'Global'}) if not df.empty else 0}"),
    ]
    if stats[-1][1] in ("0", "1") and not df.empty:      # single-country edition: show source breadth instead
        stats[-1] = ("SOURCES", f"{df['publisher'].nunique()}")
    sector_counts = {lab: (sum(1 for v in df["sectors"] if key in v) if not df.empty else 0) for key, lab in
                     [("Solar", "Solar"), ("BESS", "Storage"), ("Wind", "Wind"), ("Data Center", "Data centres")]}
    latest = df["published"].max() if not df.empty else None

    # ---- front-page top block: executive brief + lead story + tender table, sized to content
    lead = pick_lead(df)
    top = []
    active = {}
    if role and not df.empty:
        for _, r in df.iterrows():
            for name, g, stg, pb in VIEWS[r["id"]][0]:
                if pb:
                    a = active.setdefault(pb["id"], {"pb": pb, "n": 0, "g": g, "items": []})
                    a["n"] += 1
                    a["items"].append(r)
        sev_n = {k: sum(1 for i in df["id"] if VIEWS[i][1] == k) for k in ("High", "Medium", "Low")}
        ranked = df.assign(_s=df["id"].map(lambda i: SEV_ORDER[VIEWS[i][1]]),
                           _r=df["id"].map(lambda i: any(x[3] for x in VIEWS[i][0])))
        ranked = ranked.sort_values(["_r", "_s", "published"], ascending=[False, False, False]).head(5)
        col1 = [Paragraph("TOP DEVELOPMENTS", S["exh"])]
        for i, (_, r) in enumerate(ranked.iterrows(), 1):
            col1.append(Paragraph(f'<b>{i}.</b> <a href="{escape(r["link"])}"><b>{clean(r["title"])}</b></a> '
                                  f'<font size="6.8" color="#555555">{ed.stamp(r["published"], "%d %b · %H:%M")} &middot; '
                                  f'{clean(str(r["publisher"])).upper()} &middot; {VIEWS[r["id"]][1].upper()}</font>', S["exi"]))
        rl = "All perspectives" if role == "all" else ROLES[role][0]
        col2 = [Paragraph(f"WHAT IT MEANS FOR {clean(rl).upper()}", S["exh"]),
                Paragraph(f"<b>{sev_n['High']}</b> high-impact &middot; <b>{sev_n['Medium']}</b> medium &middot; "
                          f"<b>{sev_n['Low']}</b> low-impact items in this edition.", S["exi"])]
        if role == "all":
            col2 = [Paragraph("WHAT IT MEANS FOR EACH STAKEHOLDER", S["exh"])]
            for role_ in ROLES:
                hi = sum(1 for i in df["id"] if ALLV[i][role_][1] == "High")
                me = sum(1 for i in df["id"] if ALLV[i][role_][1] == "Medium")
                top_i = next((i for i in ranked["id"] if ALLV[i][role_][1] != "Low"), None)
                act = (next((a for v in ALLV[top_i][role_][0] for a in v[1]["actions"] if a and a != "-"), "")
                       if top_i else "No material items")
                col2.append(Paragraph(f"<b>{ROLE_SHORT[role_]}</b> <font size='7' color='#A50E0E'>{hi}H &middot; {me}M</font> "
                                      f"&mdash; {clean(act)}", ParagraphStyle("ex2", parent=S["exi"], fontSize=8.6, leading=10.4, spaceAfter=2)))
        else:
            for k, a in sorted(active.items(), key=lambda kv: -kv[1]["n"])[:4]:
                col2.append(Paragraph(f"&bull; <b>{clean(a['pb']['short'])}</b> ({a['n']}): {clean(a['g']['impact'])}", S["exi"]))
        if not active and role != "all":
            col2.append(Paragraph("No rule-driven items in this edition; see the stories and tenders below for opportunities.", S["exi"]))
        techs = ["Solar", "BESS", "Wind", "Data Center", "Grid"]
        chart = bar_chart("Stories by technology", techs, [int(df["sectors"].apply(lambda v, t=t: t in v).sum()) for t in techs],
                          full_w * .24, 46 * mm)
        brief = Table([[col1, col2, chart]], colWidths=[full_w * .42, full_w * .34, full_w * .24])
        brief.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), .8, INKC),
                                   ("LINEBEFORE", (1, 0), (-1, -1), .4, RULE), ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF6EE")),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                                   ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        top += [section_bar(f"EXECUTIVE BRIEF  |  {clean(rl).upper()}" + ("" if role == "all" else " PERSPECTIVE"), full_w),
                Spacer(1, 3), brief, Spacer(1, 8)]
    rest = df
    if lead is not None:
        rest = df[df["id"] != lead["id"]]
        top.append(Paragraph(f"LEAD STORY &middot; {ed.stamp(lead['published'])}", S["by"]))
        top.append(Paragraph(f'<a href="{escape(lead["link"])}">{clean(lead["title"])}</a>',
                             S["lead"] if not role else ParagraphStyle("lead2", parent=S["lead"], fontSize=30, leading=32)))
        if clean(lead.get("summary", "")):
            top.append(Paragraph(clean(lead["summary"]), S["deck"]))
        cap = cap_text(lead)
        top.append(Paragraph(f"{clean(str(lead['publisher'])).upper()} &middot; "
                             f"{clean(', '.join(lead['countries'][:3])).upper()}{' &middot; ' + cap if cap else ''}", S["by"]))
    tenders = rest[rest["type"] == "RFP / Tender"].head(tender_rows) if not rest.empty else rest
    if not tenders.empty:
        rest = rest[~rest["id"].isin(tenders["id"])]
        top += [Spacer(1, 4), section_bar(f"TENDER WATCH  |  {len(tenders)} LATEST RFPs, AUCTIONS & BIDS", full_w), Spacer(1, 3),
                tender_table(tenders, full_w, ed)]
    body_top_limit = H - M - MAST_H
    top_h = min(height_of(top, full_w) + 12, body_top_limit - 125 * mm)
    body_top = body_top_limit - top_h
    top = [KeepInFrame(full_w, top_h - 6, top, mode="shrink")] if top else top

    def paper_bg(c):
        c.setFillColor(PAPER)
        c.rect(0, 0, W, H, stroke=0, fill=1)

    def col_rules(c, ytop):
        c.setStrokeColor(RULE)
        c.setLineWidth(.4)
        for i in range(1, NCOLS):
            x = M + i * COL_W + (i - .5) * GUTTER
            c.line(x, M + FOOT, x, ytop - 2 * mm)

    def footer(c, doc):
        c.setStrokeColor(INKC)
        c.setLineWidth(.6)
        c.line(M, M + 5 * mm, W - M, M + 5 * mm)
        c.setFont("Helvetica", 7)
        c.setFillColor(GREY)
        c.drawString(M, M + 1.5 * mm, f"{brand} {kicker.title()}  |  Compiled automatically from public sources; "
                                      f"times shown in {ed.tzl}; headlines link to the original publishers.")
        c.drawRightString(W - M, M + 1.5 * mm, f"PAGE {doc.page}")

    def front(c, doc):
        c.saveState()
        paper_bg(c)
        topy = H - M
        c.setStrokeColor(INKC)
        c.setLineWidth(.8)
        c.rect(M, topy - 34 * mm, 58 * mm, 30 * mm, stroke=1, fill=0)
        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(REDC)
        c.drawString(M + 4 * mm, topy - 9 * mm, "IN THIS EDITION")
        c.setFillColor(INKC)
        c.setFont("Times-Roman", 9)
        for i, (k, v) in enumerate(sector_counts.items()):
            c.drawString(M + 4 * mm, topy - (14 + i * 4.6) * mm, k)
            c.drawRightString(M + 54 * mm, topy - (14 + i * 4.6) * mm, f"{v} stories")
        c.rect(W - M - 58 * mm, topy - 34 * mm, 58 * mm, 30 * mm, stroke=1, fill=0)
        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(REDC)
        c.drawString(W - M - 54 * mm, topy - 9 * mm, "NEWS UP TO")
        c.setFillColor(INKC)
        c.setFont("Times-Bold", 15)
        if latest is not None:
            lt = pd.Timestamp(latest).tz_convert(ed.tz)
            c.drawString(W - M - 54 * mm, topy - 17 * mm, f"{lt:%H:%M} {ed.tzl}")
            c.setFont("Times-Roman", 10)
            c.drawString(W - M - 54 * mm, topy - 23 * mm, f"{lt:%A, %d %B %Y}")
        c.setFont("Times-Roman", 8)
        c.drawString(W - M - 54 * mm, topy - 29.5 * mm, f"Printed {today:%d %b %Y, %H:%M} {ed.tzl}")
        c.setFont("Times-Bold", 74)
        c.drawCentredString(W / 2, topy - 24 * mm, brand)
        c.setFont("Helvetica-Bold", 11)
        c.drawCentredString(W / 2, topy - 32 * mm, "   ".join(" ".join(w) for w in kicker.upper().split()))
        y = topy - 41 * mm
        c.setLineWidth(2.2)
        c.line(M, y, W - M, y)
        c.setLineWidth(.6)
        c.line(M, y - 1.6 * mm, W - M, y - 1.6 * mm)
        c.setFont("Helvetica-Bold", 8)
        c.drawString(M, y - 6 * mm, f"VOL. 1  |  {today:%A, %d %B %Y}".upper())
        c.drawCentredString(W / 2, y - 6 * mm, clean(edition).replace("&amp;", "&").upper()[:90])
        c.drawRightString(W - M, y - 6 * mm, "SOLAR  |  STORAGE  |  WIND  |  DATA CENTRES")
        c.line(M, y - 8.5 * mm, W - M, y - 8.5 * mm)
        sy = y - 24 * mm
        cw = (W - 2 * M) / len(stats)
        for i, (k, v) in enumerate(stats):
            x = M + i * cw
            if i:
                c.setStrokeColor(RULE)
                c.line(x, sy + 1 * mm, x, sy + 13 * mm)
            c.setFillColor(GREY)
            c.setFont("Helvetica-Bold", 7)
            c.drawCentredString(x + cw / 2, sy + 10 * mm, k)
            c.setFillColor(REDC if i == 1 else INKC)
            c.setFont("Times-Bold", 20)
            c.drawCentredString(x + cw / 2, sy + 2.5 * mm, v)
        c.setStrokeColor(INKC)
        c.setLineWidth(1.2)
        c.line(M, sy - 2 * mm, W - M, sy - 2 * mm)
        c.line(M, body_top - 1 * mm, W - M, body_top - 1 * mm)
        col_rules(c, body_top - 2 * mm)
        footer(c, doc)
        c.restoreState()

    def inner(c, doc):
        c.saveState()
        paper_bg(c)
        c.setFillColor(INKC)
        c.setFont("Times-Bold", 16)
        c.drawString(M, H - M - 5 * mm, brand)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawCentredString(W / 2, H - M - 4.5 * mm, f"{kicker.upper()}  |  {clean(edition).replace('&amp;', '&').upper()[:70]}")
        c.drawRightString(W - M, H - M - 4.5 * mm, f"{today:%A, %d %B %Y}".upper())
        c.setLineWidth(2)
        c.line(M, H - M - 8 * mm, W - M, H - M - 8 * mm)
        col_rules(c, H - M - 12 * mm)
        footer(c, doc)
        c.restoreState()

    top_frame = Frame(M, body_top, full_w, top_h, id="top", leftPadding=0, rightPadding=0, topPadding=2, bottomPadding=2)
    col_h_min = body_top - M - FOOT - 3 * mm - 6          # shortest column (front page), minus frame padding
    front_cols = [Frame(M + i * (COL_W + GUTTER), M + FOOT, COL_W, body_top - M - FOOT - 3 * mm, id=f"f{i}",
                        leftPadding=0, rightPadding=0, topPadding=4, bottomPadding=0) for i in range(NCOLS)]
    inner_cols = [Frame(M + i * (COL_W + GUTTER), M + FOOT, COL_W, H - 2 * M - FOOT - 12 * mm, id=f"i{i}",
                        leftPadding=0, rightPadding=0, topPadding=6, bottomPadding=0) for i in range(NCOLS)]
    doc = _Doc(buf, pagesize=A3, leftMargin=M, rightMargin=M, topMargin=M, bottomMargin=M,
               title=f"{brand} {kicker.title()} - {today:%d %b %Y}", author=brand)
    def annex_page(c, doc):
        c.saveState()
        paper_bg(c)
        c.setFillColor(INKC)
        c.setFont("Times-Bold", 16)
        c.drawString(M, H - M - 5 * mm, brand)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawCentredString(W / 2, H - M - 4.5 * mm, "INTELLIGENCE ANNEX  |  " + clean(edition).replace("&amp;", "&").upper()[:70])
        c.drawRightString(W - M, H - M - 4.5 * mm, f"{today:%A, %d %B %Y}".upper())
        c.setLineWidth(2)
        c.line(M, H - M - 8 * mm, W - M, H - M - 8 * mm)
        footer(c, doc)
        c.restoreState()

    full_frame = Frame(M, M + FOOT, full_w, H - 2 * M - FOOT - 12 * mm, id="full", leftPadding=0, rightPadding=0,
                       topPadding=6, bottomPadding=0)
    doc.addPageTemplates([PageTemplate("front", [top_frame] + front_cols, onPage=front),
                          PageTemplate("inner", inner_cols, onPage=inner),
                          PageTemplate("annex", [full_frame], onPage=annex_page)])

    def story_unit(head, r, size):
        """A story and its actions as one block: never split, never separated; starts a new column if it doesn't fit."""
        take = take_for(r)
        block = head + story_block(r, ed, size, take=take) + [rule(.3, RULE, 2)]
        bh = height_of(block, COL_W)
        if bh > col_h_min:                       # too tall for a column: drop the summary first
            block = head + story_block(r, ed, size, with_summary=False, take=take_for(r)) + [rule(.3, RULE, 2)]
            bh = height_of(block, COL_W)
        return [NeedSpace(min(bh, col_h_min)), KeepInFrame(COL_W, col_h_min, block, mode="shrink")]

    flow = list(top) + [FrameBreak(), NextPageTemplate("inner")]
    buckets = {k: [] for k, _ in SECTIONS}
    for _, r in rest.iterrows():
        buckets[bucket_of(r)].append(r)
    for key, title in SECTIONS:
        for i, r in enumerate(buckets[key]):
            head = ([section_bar(title), Spacer(1, 5)] if i == 0 else [])
            flow += story_unit(head, r, "h1" if i == 0 else "h2")
        if buckets[key]:
            flow.append(Spacer(1, 6))
    if not filler.empty:
        if "_global" not in filler:
            filler = filler.assign(_global=False)
        filler = filler.assign(_global=filler["_global"].fillna(False).astype(bool))
        for title, part in [("MORE FROM THE WIRE", filler[~filler["_global"]]), ("GLOBAL WIRE", filler[filler["_global"]])]:
            for i, (_, r) in enumerate(part.iterrows()):
                head = ([section_bar(title), Spacer(1, 5)] if i == 0 else [])
                flow += story_unit(head, r, "h3")
    if df.empty and filler.empty:
        flow.append(Paragraph("No stories in this edition's window. Widen the period and print again.", S["h2"]))
    if role:
        flow += _annex(df, filler, ed, edition, role, VIEWS, full_w, ALLV)
    flow.append(_EndMarker())
    doc.build(flow)
    return doc


def _annex(df, filler, ed, edition, role, VIEWS, full_w, ALLV=None):
    """Full-width intelligence pages: snapshot charts, regulatory radar, design-stage matrix, action register,
    tender pipeline, sources & method."""
    rl = "All perspectives" if role == "all" else ROLES[role][0]
    allx = pd.concat([df, filler], ignore_index=True) if not filler.empty else df
    out = [NextPageTemplate("annex"), PageBreak(),
           Paragraph("Intelligence annex", S["ah1"]),
           Paragraph(f"PERSPECTIVE: {clean(rl).upper()} &middot; {clean(edition).upper()} &middot; "
                     f"{len(allx)} STORIES ANALYSED", S["ahs"])]
    # 1. snapshot charts
    techs = ["Solar", "BESS", "Wind", "Data Center", "Grid", "Hydrogen"]
    tv = [int(allx["sectors"].apply(lambda v, t=t: t in v).sum()) for t in techs] if not allx.empty else []
    mk = (pd.Series([c for v in allx["countries"] for c in v if c != "Global"]).value_counts().head(8)
          if not allx.empty else pd.Series(dtype=int))
    days = []
    if not allx.empty:
        end = pd.Timestamp.now(tz="UTC").normalize()
        for d in range(6, -1, -1):
            d0 = end - pd.Timedelta(days=d)
            days.append((d0.strftime("%a %d"), int(((allx["published"] >= d0) & (allx["published"] < d0 + pd.Timedelta(days=1))).sum())))
    cw = full_w / 3
    charts = Table([[bar_chart("Stories by technology", techs, tv, cw - 8, 62 * mm),
                     bar_chart("Top markets", list(mk.index), [int(x) for x in mk.values], cw - 8, 62 * mm, color=INKC),
                     bar_chart("Stories per day (last 7 days)", [d[0] for d in days], [d[1] for d in days], cw - 8, 62 * mm,
                               horizontal=False, color=colors.HexColor("#C2410C"))]], colWidths=[cw] * 3)
    charts.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBEFORE", (1, 0), (-1, -1), .4, RULE)]))
    out += [section_bar("MARKET SNAPSHOT", full_w), Spacer(1, 6), charts, Spacer(1, 10)]

    # 1b. procurement archetypes present in this edition's tenders
    tend_all = allx[allx["type"] == "RFP / Tender"] if not allx.empty else allx
    arche = {}
    for _, r in tend_all.iterrows():
        for t in match_rfps(r["title"], r.get("summary", "") or ""):
            arche.setdefault(t["id"], {"t": t, "n": 0})["n"] += 1
    arche_sorted = sorted(arche.values(), key=lambda a: -a["n"])
    small = ParagraphStyle("hm", parent=S["tcell"], fontSize=7.2, leading=8.6)

    if role == "all":
        # stakeholder heat map: procurement types + rules x stakeholders
        rules = {}
        for _, r in allx.iterrows():
            for name, g, stg, pb in VIEWS.get(r["id"], ([], "Low"))[0]:
                if pb:
                    rules.setdefault(pb["id"], {"pb": pb, "n": 0})["n"] += 1
        hdr = [hp("PROCUREMENT / RULE")] + [hp(ROLE_SHORT[k].upper()) for k in ROLES]
        rows, styles = [hdr], []
        entries = [("RFP", a["t"]["short"], f"{a['n']} tenders", a["t"]["roles"], True) for a in arche_sorted] + \
                  [("RULE", a["pb"]["short"], f"{a['n']} items", a["pb"]["roles"], False)
                   for a in sorted(rules.values(), key=lambda a: -a["n"])]
        for ri, (kind, name, cnt, roles, is_rfp) in enumerate(entries, 1):
            row = [Paragraph(f"<font color='#A50E0E'><b>{kind}</b></font> <b>{clean(name)}</b><br/>"
                             f"<font size='6.5' color='#555555'>{cnt}</font>", S["tcell"])]
            for ci, role_ in enumerate(ROLES, 1):
                g = roles[role_]
                first = (next((x for ph in PHASES for x in g["phases"][ph]), "Monitor") if is_rfp
                         else next((x for x in g["actions"] if x and x != "-"), "Monitor"))
                row.append(Paragraph(f"<b>{g['severity'].upper()}</b><br/>{clean(first)}", small))
                col = {"High": "#F7C9C0", "Medium": "#FBE3B8", "Low": "#F3E6DC"}[g["severity"]]
                styles.append(("BACKGROUND", (ci, ri), (ci, ri), colors.HexColor(col)))
            rows.append(row)
        if len(rows) > 1:
            t = grid_table(rows, [full_w * .14] + [full_w * .1075] * 8)
            t.setStyle(TableStyle(styles))
            out += [section_bar("STAKEHOLDER HEAT MAP  |  WHAT EVERY PROCUREMENT AND RULE MEANS FOR EACH STAKEHOLDER", full_w),
                    Spacer(1, 4), t, Spacer(1, 10)]

    # RFP lifecycle: who does what at each phase
    for a in arche_sorted:
        t = a["t"]
        hdr = [hp("STAKEHOLDER")] + [hp(ph.upper()) for ph in PHASES]
        rows = [hdr]
        for role_ in (ROLES if role == "all" else [role]):
            g = t["roles"][role_]
            first_cell = [Paragraph(f"<b>{clean(ROLES[role_][0])}</b> <font color='#A50E0E' size='7'>{g['severity'].upper()}</font>", S["tcell"]),
                          Paragraph(clean(g["means"]), S["tcells"])]
            if g["deliver"]:
                first_cell.append(Paragraph("<b>Deliver:</b> " + clean(" · ".join(g["deliver"])), S["tcells"]))
            if g["watch"]:
                first_cell.append(Paragraph("<font color='#A50E0E'><b>Watch:</b> " + clean(" · ".join(g["watch"])) + "</font>", S["tcells"]))
            rows.append([first_cell] + [[Paragraph(clean(x), small, bulletText="\u2022") for x in g["phases"][ph]] or Paragraph("&mdash;", S["tcells"])
                                        for ph in PHASES])
        out += [section_bar(f"RFP LIFECYCLE  |  {clean(t['name']).upper()}  |  {a['n']} TENDER{'S' if a['n'] != 1 else ''}", full_w),
                Spacer(1, 3), Paragraph(clean(t["what"]), S["small"]), Spacer(1, 3),
                grid_table(rows, [full_w * .22] + [full_w * .156] * 5), Spacer(1, 10)]

    # 2. regulatory radar
    active = {}
    for _, r in allx.iterrows():
        for name, g, stg, pb in VIEWS.get(r["id"], ([], "Low"))[0]:
            if pb:
                a = active.setdefault(pb["id"], {"pb": pb, "n": 0, "g": g, "latest": r["published"]})
                a["n"] += 1
                a["latest"] = max(a["latest"], r["published"])
    rows = [[hp("RULE / SIGNAL"), hp("ITEMS"), hp("IMPACT"), hp(f"WHAT IT MEANS FOR {clean(rl).upper()}"), hp("RECOMMENDED ACTIONS")]]
    if role == "all":
        active = {}            # the heat map above already covers rules for every stakeholder
    for k, a in sorted(active.items(), key=lambda kv: (-SEV_ORDER[kv[1]["g"]["severity"]], -kv[1]["n"])):
        pb, g = a["pb"], a["g"]
        rows.append([[Paragraph(clean(pb["name"]), S["tcellb"]), Paragraph(clean(pb["bodies"]) + " &middot; " + clean(pb["jurisdiction"]), S["tcells"]),
                      Paragraph(clean(pb["what"]), S["tcells"])],
                     Paragraph(f"{a['n']}<br/><font size='6.5' color='#555555'>latest {ed.stamp(a['latest'], '%d %b')}</font>", S["tcell"]),
                     Paragraph(f"<b>{g['severity'].upper()}</b>", ParagraphStyle("sv", parent=S["tcell"],
                               textColor=REDC if g["severity"] == "High" else (colors.HexColor("#B45309") if g["severity"] == "Medium" else GREY))),
                     Paragraph(clean(g["impact"]), S["tcell"]),
                     [Paragraph(clean(x), S["tcell"], bulletText="\u2022") for x in g["actions"] if x != "-"]])
    if role != "all":
        out.append(section_bar(f"REGULATORY RADAR  |  {len(active)} RULES & SIGNALS IN THIS EDITION", full_w))
        out.append(Spacer(1, 4))
        if len(rows) > 1:
            out.append(grid_table(rows, [full_w * .26, full_w * .07, full_w * .07, full_w * .27, full_w * .33]))
        else:
            out.append(Paragraph("No rule-driven items in this edition.", S["small"]))
        out.append(Spacer(1, 10))

    # 3. design-stage matrix (engineering)
    if role == "engineering" and active:
        rows = [[hp("RULE / SIGNAL")] + [hp(st_.upper()) for st_ in STAGES]]
        for k, a in sorted(active.items(), key=lambda kv: -kv[1]["n"]):
            pb = a["pb"]
            rows.append([Paragraph(f"<b>{clean(pb['short'])}</b><br/><font size='6.5' color='#555555'>{a['n']} items</font>", S["tcell"])]
                        + [[Paragraph(clean(x), S["tcell"], bulletText="\u2022") for x in pb["stages"].get(st_, [])] or Paragraph("&mdash;", S["tcells"])
                           for st_ in STAGES])
        out += [section_bar("DESIGN-STAGE ACTION MATRIX  |  10% CONCEPT TO ISSUED FOR CONSTRUCTION", full_w), Spacer(1, 4),
                grid_table(rows, [full_w * .16] + [full_w * .168] * 5), Spacer(1, 10)]

    # 4. action register: one row per unique action, with the items that triggered it
    reg = {}
    for _, r in allx.iterrows():
        per_role = ALLV[r["id"]].items() if role == "all" else [(role, VIEWS.get(r["id"], ([], "Low")))]
        for role_, (v, sev) in per_role:
          if not any(x[3] for x in v) and sev == "Low" and r["type"] != "RFP / Tender":
            continue
          for name, g, stg, pb in v:
            for act in g["actions"][:4]:
                if not act or act == "-":
                    continue
                key = (ROLE_SHORT[role_], g["rfp"]["short"] if "rfp" in g else (pb["short"] if pb else name), act)
                e = reg.setdefault(key, {"sev": g["severity"], "n": 0, "latest": r, "stages": []})
                e["n"] += 1
                if r["published"] > e["latest"]["published"]:
                    e["latest"] = r
                if role_ == "engineering" and pb:
                    e["stages"] = [st_.split()[0] for st_ in STAGES if pb["stages"].get(st_)]
    items = sorted(reg.items(), key=lambda kv: (-SEV_ORDER[kv[1]["sev"]], -kv[1]["n"]))
    hdr = [hp("#"), hp("STAKEHOLDER"), hp("ACTION"), hp("RULE / RFP TYPE"), hp("IMPACT"), hp("TRIGGERED BY")]
    widths = [.03, .08, .32, .12, .06, .27]
    if role == "engineering":
        hdr.append(hp("STAGES"))
        widths.append(.06)
    hdr += [hp("OWNER"), hp("DUE")]
    widths += [.06, .06] if role == "engineering" else [.06, .06]
    rows = [hdr]
    for i, ((who, rule_, act), e) in enumerate(items[:80 if role == "all" else 60], 1):
        lr = e["latest"]
        trig = (f'{e["n"]} item{"s" if e["n"] != 1 else ""} &middot; latest: <a href="{escape(lr["link"])}">'
                f'{clean(lr["title"])[:90]}</a> <font size="6.5" color="#555555">({ed.stamp(lr["published"], "%d %b %H:%M")})</font>')
        row = [Paragraph(str(i), S["tcell"]), Paragraph(clean(who), S["tcell"]), Paragraph(f"<b>{clean(act)}</b>", S["tcell"]),
               Paragraph(clean(rule_), S["tcell"]),
               Paragraph(e["sev"], S["tcell"]), Paragraph(trig, S["tcell"])]
        if role == "engineering":
            row.append(Paragraph(" ".join(e["stages"]) or "&mdash;", S["tcells"]))
        row += [Paragraph("", S["tcell"]), Paragraph("", S["tcell"])]
        rows.append(row)
    tw = sum(widths)
    out += [section_bar(f"ACTION REGISTER  |  {min(len(items), 80 if role == 'all' else 60)} ACTIONS FOR {clean(rl).upper()}, HIGHEST IMPACT FIRST", full_w),
            Spacer(1, 4)]
    out.append(grid_table(rows, [full_w * w / tw for w in widths]) if len(rows) > 1
               else Paragraph("No actions in this edition.", S["small"]))
    out.append(Spacer(1, 10))

    # 5. tender pipeline (complete)
    tend = allx[allx["type"] == "RFP / Tender"] if not allx.empty else allx
    if not tend.empty:
        out += [section_bar(f"TENDER PIPELINE  |  ALL {len(tend)} RFPs, AUCTIONS & BIDS IN THIS EDITION", full_w), Spacer(1, 4),
                tender_table(tend.sort_values("published", ascending=False), full_w, ed), Spacer(1, 10)]

    # 6. sources & method
    pubs = allx["publisher"].value_counts() if not allx.empty else pd.Series(dtype=int)
    src = ", ".join(f"{clean(str(k))} ({v})" for k, v in pubs.items())
    out += [section_bar("SOURCES & METHOD", full_w), Spacer(1, 4),
            Paragraph(f"<b>Sources in this edition:</b> {src or 'none'}.", S["small"]),
            Paragraph("Stories are collected automatically from trade media, regulator and tender feeds, de-duplicated, and tagged "
                      "by technology, market, project size and bid deadline. Perspective guidance comes from Sunstripe Intel playbooks "
                      "written from standard industry practice; statements of rules are summaries for orientation, not legal advice. "
                      "Confirm requirements against the source order, standard or notification before acting.", S["small"])]
    return out

# ======================================================================
# ui/style.py
# ======================================================================
# Sunstripe Intel design system: warm off-white canvas, white cards, ink text, one Sunstripe-red accent.

BRAND = "Sunstripe"
BRAND_SUFFIX = "Intel"

INK = "#141414"
TEXT = "#1F2328"
MUTED = "#6B6F76"
LINE = "#E8E6E1"
RED = "#E5372B"
DARK_RED = "#B8241B"
ORANGE = "#FF7A2F"
CANVAS = "#F7F6F3"
INDIGO = RED  # legacy alias

SECTOR_COLORS = {
    "Solar": "#F59E0B",
    "BESS": "#E5372B",
    "Wind": "#2563EB",
    "Data Center": "#7C3AED",
    "Grid": "#64748B",
    "Hydrogen": "#14B8A6",
    "General": "#A8A29E",
}
TYPE_COLORS = {
    "RFP / Tender": "#E5372B",
    "Policy & Regulation": "#141414",
    "Deals & Finance": "#15803D",
    "Projects": "#2563EB",
    "News": "#78716C",
}

FONT_STACK = "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif"
DISPLAY_STACK = "'Inter Tight', 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"

SECTOR_ICONS = {
    "Solar": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"/></svg>',
    "BESS": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2.5" y="7" width="17" height="10" rx="2"/><path d="M21.5 10.5v3M11.5 9l-2.5 3.5h3.5L10 16"/></svg>',
    "Wind": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="9" r="1.4"/><path d="M12 7.6V2.5M13.2 9.7l4.4 2.6M10.8 9.7l-4.4 2.6M12 10.5 11 22h2l-1-11.5"/></svg>',
    "Data Center": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="3.5" y="3" width="17" height="5" rx="1.5"/><rect x="3.5" y="9.5" width="17" height="5" rx="1.5"/><rect x="3.5" y="16" width="17" height="5" rx="1.5"/></svg>',
    "Grid": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2 4.5 13.5H12L11 22l8.5-11.5H12L13 2z"/></svg>',
    "Hydrogen": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11z"/></svg>',
    "General": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 6h16M4 12h16M4 18h10"/></svg>',
}

# Logo: a setting sun cut by horizontal stripes
LOGO = ('<svg viewBox="0 0 32 32" width="34" height="34"><defs><linearGradient id="lg" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#FF7A2F"/><stop offset="1" stop-color="#E5372B"/></linearGradient></defs>'
        '<rect width="32" height="32" rx="9" fill="#141414"/><circle cx="16" cy="17" r="8.5" fill="url(#lg)"/>'
        '<rect x="5" y="17.2" width="22" height="1.8" fill="#141414"/><rect x="5" y="20.6" width="22" height="1.8" fill="#141414"/>'
        '<rect x="5" y="24" width="22" height="1.8" fill="#141414"/></svg>')

# Decorative sun-stripe artwork for page heroes
SUN_ART = ('<svg viewBox="0 0 240 150" width="240" height="150" aria-hidden="true"><defs>'
           '<linearGradient id="sg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFB547"/>'
           '<stop offset=".55" stop-color="#FF7A2F"/><stop offset="1" stop-color="#E5372B"/></linearGradient>'
           '<clipPath id="sc"><circle cx="120" cy="120" r="96"/></clipPath></defs>'
           '<g clip-path="url(#sc)"><rect x="0" y="0" width="240" height="150" fill="url(#sg)"/>'
           + "".join(f'<rect x="0" y="{y}" width="240" height="{h}" fill="#FFFFFF"/>'
                     for y, h in [(78, 3), (92, 4), (106, 6), (121, 8), (137, 12)])
           + '</g></svg>')

_CSS = f"""
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Inter+Tight:wght@600;700;800&display=swap');
html, body, .stApp, .stApp p, .stApp span, .stApp div, .stApp label, .stApp li, .stApp a, .stApp td, .stApp th,
.stApp input, .stApp textarea, .stApp button, [data-baseweb] *, [data-testid="stSidebar"] * {{ font-family: {FONT_STACK} !important; }}
.stApp h1, .stApp h2, .stApp h3, .disp, .disp * {{ font-family: {DISPLAY_STACK} !important; }}
[data-testid="stIconMaterial"], span[class*="material-symbols"], .material-icons {{ font-family: 'Material Symbols Rounded' !important; }}
.stApp {{ background:{CANVAS}; color:{TEXT}; -webkit-font-smoothing:antialiased; font-feature-settings: "cv11", "ss01"; }}
[data-testid="stHeader"] {{ background: transparent; height: 0; }}
[data-testid="stToolbar"], #MainMenu, footer {{ visibility: hidden; }}
.block-container {{ padding: 0 2.4rem 4rem 2.4rem !important; max-width: 1480px !important; }}
[data-testid="stVerticalBlock"] {{ gap: .75rem; }}
.stApp p {{ color:{TEXT}; }}
/* ===== header ===== */
.mast {{ margin: 0 -2.4rem; padding: 16px 2.4rem; background:#fff; display:grid; grid-template-columns: 1fr auto 1fr;
  align-items:center; border-bottom:1px solid {LINE}; }}
.mast .brand {{ display:flex; align-items:center; gap:12px; }}
.mast .name {{ font-family:{DISPLAY_STACK} !important; font-weight:800; font-size:24px; letter-spacing:-.02em; color:{RED}; line-height:1; }}
.mast .name span {{ color:{INK}; font-family:{DISPLAY_STACK} !important; }}
.mast .tagl {{ font-size:12px; color:{MUTED}; margin-top:4px; letter-spacing:.01em; }}
.mast .live {{ display:inline-flex; align-items:center; gap:8px; font-size:13px; font-weight:500; color:#3F3F46;
  background:{CANVAS}; border:1px solid {LINE}; padding:6px 14px; border-radius:999px; }}
.mast .r {{ display:flex; justify-content:flex-end; align-items:center; gap:18px; }}
.mast .who {{ font-size:14px; font-weight:600; color:{INK}; }}
.mast .sub {{ background: linear-gradient(135deg, {ORANGE}, {RED} 60%); color:#fff !important; font-weight:600; font-size:14px;
  padding: 10px 22px; border-radius:999px; text-decoration:none; box-shadow: 0 6px 16px -6px rgba(229,55,43,.6); }}
.sunline {{ margin: 0 -2.4rem; height:3px; background: linear-gradient(90deg, #FFB547, {ORANGE} 35%, {RED} 70%, {DARK_RED}); }}
.dot {{ width:8px; height:8px; border-radius:50%; background:#16A34A; display:inline-block; box-shadow:0 0 0 0 rgba(22,163,74,.6); animation:pulse 1.8s infinite; }}
@keyframes pulse {{ 0%{{box-shadow:0 0 0 0 rgba(22,163,74,.6)}} 70%{{box-shadow:0 0 0 8px rgba(22,163,74,0)}} 100%{{box-shadow:0 0 0 0 rgba(22,163,74,0)}} }}
/* ===== nav: pill track ===== */
.st-key-navbar {{ padding: 18px 0 2px 0; }}
.st-key-navbar [role="radiogroup"] {{ display:inline-flex; flex-wrap:wrap; gap:4px; background:#EEEDE9; padding:5px; border-radius:999px; }}
.st-key-navbar label {{ margin:0 !important; padding: 9px 18px !important; border-radius:999px; cursor:pointer; transition: background .15s; }}
.st-key-navbar label > div:first-child {{ display:none !important; }}
.st-key-navbar label p {{ font-size:14.5px !important; font-weight:600 !important; color:#44403C !important; white-space:nowrap; }}
.st-key-navbar label:hover {{ background:#fff; }}
.st-key-navbar label:has(input:checked) {{ background:{INK}; box-shadow: 0 4px 10px -4px rgba(0,0,0,.4); }}
.st-key-navbar label:has(input:checked) p {{ color:#fff !important; }}
/* ===== search / status / export bar ===== */
.st-key-appbar {{ padding: 6px 0 4px 0; }}
.st-key-appbar [data-testid="stTextInput"] input {{ height:48px; font-size:15px; background:#fff; padding-left:18px; }}
.st-key-appbar [data-testid="stTextInput"] > div > div {{ border-radius:12px; border:1px solid {LINE}; background:#fff; }}
.st-key-appbar [data-testid="stTextInput"] > div > div:focus-within {{ border-color:{RED}; box-shadow:0 0 0 3px rgba(229,55,43,.12); }}
.st-key-appbar [role="radiogroup"] {{ display:inline-flex; flex-wrap:nowrap; gap:2px; background:#fff; border:1px solid {LINE}; border-radius:12px; padding:4px; }}
.st-key-appbar [role="radiogroup"] label {{ margin:0 !important; padding: 8px 14px !important; border-radius:9px; }}
.st-key-appbar [role="radiogroup"] label > div:first-child {{ display:none !important; }}
.st-key-appbar [role="radiogroup"] label p {{ font-size:14px !important; font-weight:500; color:#44403C !important; white-space:nowrap; }}
.st-key-appbar [role="radiogroup"] label:has(input:checked) {{ background:{RED}; }}
.st-key-appbar [role="radiogroup"] label:has(input:checked) p {{ color:#fff !important; font-weight:600; }}
.stDownloadButton button {{ height:48px; border-radius:12px !important; font-weight:600 !important; background:{INK} !important;
  color:#fff !important; border:none !important; }}
.stDownloadButton button:hover {{ background:{RED} !important; }}
.stDownloadButton button p {{ color:#fff !important; }}
/* ===== ticker ===== */
.strip {{ display:flex; align-items:center; height:44px; background:{INK}; border-radius:12px; overflow:hidden; }}
.strip .lbl {{ flex:0 0 auto; height:100%; display:flex; align-items:center; gap:8px; padding:0 16px; color:#fff; font-size:12px;
  font-weight:700; letter-spacing:.1em; background: linear-gradient(135deg, {ORANGE}, {RED}); }}
.strip .vp {{ overflow:hidden; flex:1; }}
.strip .track {{ display:inline-flex; white-space:nowrap; animation: tick 240s linear infinite; }}
.strip:hover .track {{ animation-play-state: paused; }}
.strip a {{ display:inline-flex; align-items:center; gap:10px; padding:0 24px; color:#E7E5E4 !important; text-decoration:none;
  font-size:13.5px; font-weight:500; border-right:1px solid #2E2E2E; }}
.strip a:hover {{ color:#fff !important; }}
.strip a i {{ width:7px; height:7px; border-radius:50%; display:inline-block; }}
.strip a em {{ color:#8A8580; font-style:normal; font-size:12px; }}
@keyframes tick {{ from {{ transform: translateX(0); }} to {{ transform: translateX(-50%); }} }}
/* ===== page hero ===== */
.hero {{ display:flex; justify-content:space-between; align-items:flex-end; gap:24px; background:#fff; border:1px solid {LINE};
  border-radius:20px; padding: 28px 32px 0 32px; overflow:hidden; margin-top:6px; }}
.hero .eyebrow {{ display:inline-flex; align-items:center; gap:8px; font-size:12px; font-weight:700; letter-spacing:.12em; text-transform:uppercase; color:{RED}; }}
.hero h1 {{ font-size:40px !important; font-weight:800 !important; letter-spacing:-.03em; color:{INK} !important; margin: 8px 0 6px 0 !important;
  padding:0 !important; line-height:1.05 !important; }}
.hero p {{ font-size:16px; color:{MUTED} !important; max-width:720px; margin:0 0 26px 0; line-height:1.5; }}
.hero .art {{ flex:0 0 auto; align-self:flex-end; line-height:0; }}
/* ===== KPI cards ===== */
.kpis {{ display:grid; grid-template-columns: repeat(5, minmax(0,1fr)); gap:14px; }}
.kpis > div {{ background:#fff; border:1px solid {LINE}; border-radius:16px; padding:18px 20px; position:relative; overflow:hidden; }}
.kpis > div.hot {{ border-color:#F6C7C2; background: linear-gradient(180deg, #FFF6F4, #fff 70%); }}
.kpis > div.hot:before {{ content:""; position:absolute; left:0; top:0; right:0; height:3px; background: linear-gradient(90deg, {ORANGE}, {RED}); }}
.kpis .k {{ font-size:12px; font-weight:600; letter-spacing:.08em; text-transform:uppercase; color:#44403C; }}
.kpis .v {{ font-family:{DISPLAY_STACK} !important; font-size:34px; font-weight:700; letter-spacing:-.03em; color:{INK}; margin-top:8px;
  line-height:1.05; font-variant-numeric: tabular-nums; }}
.kpis .hot .v {{ color:{RED}; }}
/* ===== overview cards ===== */
.ov {{ display:grid; grid-template-columns: 1.15fr 1fr .95fr; gap:14px; }}
.ov > div {{ background:#fff; border:1px solid {LINE}; border-radius:16px; padding:20px 22px; }}
.ov h6 {{ font-size:12px !important; font-weight:700 !important; letter-spacing:.1em; text-transform:uppercase; color:{INK} !important;
  margin:0 0 16px 0 !important; padding:0 !important; }}
.hb {{ display:grid; grid-template-columns: 120px 1fr 56px; align-items:center; gap:12px; margin-bottom:12px; font-size:14px; color:{INK}; }}
.hb .lab {{ white-space:nowrap; overflow:hidden; text-overflow:ellipsis; font-weight:500; }}
.hb .trk {{ height:8px; background:#F1EFEB; border-radius:99px; overflow:hidden; }}
.hb .trk i {{ display:block; height:100%; border-radius:99px; }}
.hb .val {{ text-align:right; color:{INK}; font-weight:600; font-size:13px; font-variant-numeric: tabular-nums; }}
.stack {{ display:flex; height:34px; border-radius:10px; overflow:hidden; gap:2px; }}
.stack div {{ display:flex; align-items:center; justify-content:center; color:#fff; font-weight:600; font-size:12.5px; min-width:20px; }}
.legend {{ display:flex; flex-wrap:wrap; gap:8px 16px; margin-top:14px; font-size:13.5px; font-weight:500; color:{INK}; }}
.legend span {{ color:{INK} !important; }}
.legend i {{ width:9px; height:9px; border-radius:3px; display:inline-block; margin-right:6px; vertical-align:-1px; }}
.cols {{ display:flex; align-items:flex-end; gap:14px; height:150px; }}
.cols div {{ flex:1; display:flex; flex-direction:column; align-items:center; justify-content:flex-end; height:100%; font-size:13px; color:{INK}; }}
.cols b {{ font-weight:600; margin-bottom:6px; font-variant-numeric: tabular-nums; }}
.cols i {{ display:block; width:100%; max-width:30px; background:#D6D3CE; border-radius:6px 6px 2px 2px; }}
.cols span {{ color:{TEXT} !important; font-weight:500; margin-top:8px; font-size:12.5px; }}
/* ===== section heading ===== */
.h2 {{ font-family:{DISPLAY_STACK} !important; font-size:26px; font-weight:800; letter-spacing:-.02em; color:{INK}; margin: 22px 0 0 0; }}
.h2sub {{ color:{MUTED}; font-size:15px; margin: 2px 0 4px 0; }}
/* ===== tables ===== */
.tcard {{ background:#fff; border:1px solid {LINE}; border-radius:16px; overflow:hidden; }}
.ptable {{ width:100%; border-collapse:collapse; font-size:14.5px; }}
.ptable th {{ text-align:left; font-size:11.5px; letter-spacing:.1em; font-weight:700; color:#57534E; text-transform:uppercase;
  padding: 14px 18px; border-bottom:1px solid {LINE}; background:#FBFAF8; }}
.ptable td {{ padding: 16px 18px; border-bottom:1px solid #F1EFEB; vertical-align:top; color:{TEXT}; }}
.ptable tr:last-child td {{ border-bottom:none; }}
.ptable tr:hover td {{ background:#FFFAF8; }}
.ptable a.tt {{ color:{INK} !important; font-weight:600; text-decoration:none; font-size:15.5px; line-height:1.4; }}
.ptable a.tt:hover {{ color:{RED} !important; }}
.ptable .sm {{ color:{MUTED}; font-size:12.5px; margin-top:4px; }}
.ptable .sum {{ color:#57534E; font-size:13.5px; margin-top:6px; line-height:1.5; }}
.ptable .dl {{ font-weight:700; white-space:nowrap; color:{INK}; font-variant-numeric: tabular-nums; }}
.ptable .dl.hot {{ color:{RED}; }}
.ptable .cap {{ font-weight:700; white-space:nowrap; color:{INK}; }}
.tag {{ display:inline-flex; align-items:center; gap:6px; font-size:12px; font-weight:600; padding:3px 9px; border-radius:999px;
  margin: 0 6px 6px 0; white-space:nowrap; }}
.kick {{ display:inline-block; font-size:11px; font-weight:700; letter-spacing:.08em; text-transform:uppercase; padding:3px 9px; border-radius:6px; }}
.new {{ background:{RED}; color:#fff; font-size:10px; font-weight:700; padding:2px 7px; border-radius:5px; margin-left:8px; vertical-align:2px; letter-spacing:.04em; }}
.watch {{ background:#FEF3C7; color:#92400E; font-size:11.5px; font-weight:600; padding:2px 8px; border-radius:5px; margin-right:6px; }}
/* ===== top stories ===== */
.stories {{ display:grid; grid-template-columns: 1.35fr 1fr 1fr; gap:14px; }}
.stories > div {{ background:#fff; border:1px solid {LINE}; border-radius:18px; padding:22px 24px; display:flex; flex-direction:column; }}
.stories > div.lead {{ background:{INK}; border-color:{INK}; position:relative; overflow:hidden; }}
.stories > div.lead:after {{ content:""; position:absolute; right:-70px; bottom:-70px; width:200px; height:200px; border-radius:50%;
  background: radial-gradient(circle at 35% 35%, #FFB547, {ORANGE} 45%, {RED} 75%); opacity:.9; }}
.stories a {{ font-family:{DISPLAY_STACK} !important; color:{INK} !important; text-decoration:none; font-weight:700; letter-spacing:-.015em;
  line-height:1.2; display:block; margin-top:12px; font-size:20px; position:relative; z-index:1; }}
.stories .lead a {{ color:#fff !important; font-size:28px; max-width:88%; }}
.stories a:hover {{ color:{RED} !important; }}
.stories .lead a:hover {{ color:#FFB547 !important; }}
.stories p {{ color:#A8A29E !important; font-size:14.5px; line-height:1.55; margin: 12px 0 0 0; position:relative; z-index:1; max-width:68%; }}
.stories .kick {{ align-self:flex-start; position:relative; z-index:1; }}
.stories .m {{ color:{MUTED}; font-size:12.5px; margin-top:auto; padding-top:14px; position:relative; z-index:1; }}
.stories .lead .m {{ color:#A8A29E; }}
.stories .big {{ font-family:{DISPLAY_STACK} !important; font-size:34px; font-weight:800; letter-spacing:-.03em; color:{RED}; margin-top:14px; line-height:1; position:relative; z-index:1; }}
.stories .lead .big {{ color:#fff; }}
/* ===== sidebar ===== */
section[data-testid="stSidebar"] {{ background:#fff; border-right:1px solid {LINE}; }}
.refine {{ font-family:{DISPLAY_STACK} !important; font-size:20px; font-weight:800; color:{INK}; letter-spacing:-.01em; margin: 6px 0 2px 0; }}
.refine-sub {{ font-size:13px; color:{MUTED}; margin-bottom:6px; }}
.sec {{ font-size:11.5px; font-weight:700; letter-spacing:.12em; color:#57534E; text-transform:uppercase; margin: 18px 0 6px 0; }}
section[data-testid="stSidebar"] [role="radiogroup"] {{ gap:2px; }}
section[data-testid="stSidebar"] [role="radiogroup"] label {{ width:100%; padding: 8px 12px !important; border-radius:10px; margin:0 !important; }}
section[data-testid="stSidebar"] [role="radiogroup"] label:hover {{ background:{CANVAS}; }}
section[data-testid="stSidebar"] [role="radiogroup"] label > div:first-child {{ display:none !important; }}
section[data-testid="stSidebar"] [role="radiogroup"] label p {{ font-size:14.5px !important; color:#44403C !important; }}
section[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {{ background:#FDECEA; }}
section[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p {{ color:{DARK_RED} !important; font-weight:600; }}
section[data-testid="stSidebar"] label[data-testid="stWidgetLabel"] p {{ font-size:12.5px !important; font-weight:600; color:{MUTED} !important; }}
section[data-testid="stSidebar"] .stButton button {{ border-radius:10px; border:1px solid {LINE}; font-weight:600; }}
/* ===== stakeholder intel ===== */
.st-key-rolebar {{ padding: 2px 0 6px 0; }}
.st-key-rolebar [role="radiogroup"] {{ display:flex; flex-wrap:wrap; gap:8px; }}
.st-key-rolebar label {{ margin:0 !important; padding: 9px 16px !important; border-radius:12px; border:1px solid {LINE}; background:#fff; cursor:pointer; }}
.st-key-rolebar label > div:first-child {{ display:none !important; }}
.st-key-rolebar label p {{ font-size:14px !important; font-weight:600 !important; color:{TEXT} !important; white-space:nowrap; }}
.st-key-rolebar label:hover {{ border-color:#F6C7C2; }}
.st-key-rolebar label:has(input:checked) {{ background: linear-gradient(135deg, {ORANGE}, {RED}); border-color:{RED}; box-shadow:0 6px 14px -8px rgba(229,55,43,.7); }}
.st-key-rolebar label:has(input:checked) p {{ color:#fff !important; }}
.rolecard {{ background:{INK}; border-radius:18px; padding:22px 26px; margin-top:4px; }}
.rolecard h3 {{ color:#fff !important; font-size:22px !important; font-weight:800 !important; margin:10px 0 6px 0 !important; padding:0 !important; letter-spacing:-.02em; }}
.rolecard p {{ color:#D6D3D1 !important; font-size:14.5px; margin:0; line-height:1.55; max-width:980px; }}
.rolecard .kick {{ background:rgba(255,122,47,.18) !important; color:#FFB547 !important; }}
.icard {{ background:#fff; border:1px solid {LINE}; border-left:5px solid {RED}; border-radius:16px; padding:18px 22px; margin-bottom:14px; }}
.ihead {{ display:flex; justify-content:space-between; gap:18px; align-items:flex-start; }}
.icard .dline {{ font-size:11.5px; font-weight:700; letter-spacing:.06em; text-transform:uppercase; color:{RED}; }}
.icard a.tt {{ display:block; font-family:{DISPLAY_STACK} !important; font-size:19px; font-weight:700; color:{INK} !important; text-decoration:none;
  line-height:1.3; margin:5px 0 6px 0; letter-spacing:-.01em; }}
.icard a.tt:hover {{ color:{RED} !important; }}
.icard .sm {{ font-size:12.5px; }}
.sevbig {{ flex:0 0 auto; font-size:12px; font-weight:700; letter-spacing:.06em; text-transform:uppercase; border:1.5px solid; border-radius:999px; padding:5px 12px; white-space:nowrap; }}
.blk {{ background:#FBFAF8; border:1px solid #F1EFEB; border-radius:12px; padding:14px 16px; margin-top:12px; }}
.blk.lib {{ background:#fff; }}
.pbb {{ display:inline-block; font-size:13px; font-weight:700; color:{INK}; background:#fff; border:1px solid {LINE}; padding:4px 10px; border-radius:8px; margin-right:8px; }}
.pbb.gen {{ color:#57534E; }}
.bod {{ font-size:12px; color:{MUTED}; margin-right:8px; }}
.sev {{ display:inline-block; font-size:11px; font-weight:700; color:#fff; padding:3px 9px; border-radius:6px; letter-spacing:.04em; text-transform:uppercase; vertical-align:1px; }}
.what {{ font-size:13.5px; color:#57534E; margin-top:10px; line-height:1.5; }}
.imp {{ font-size:14.5px; color:{INK}; margin-top:8px; line-height:1.5; }}
.acts {{ margin:8px 0 0 0; padding-left:0; list-style:none; }}
.acts li {{ position:relative; padding-left:26px; margin:6px 0; font-size:14px; color:{TEXT}; line-height:1.45; }}
.acts li:before {{ content:""; position:absolute; left:0; top:2px; width:15px; height:15px; border:2px solid {RED}; border-radius:4px; }}
.stg {{ display:grid; grid-template-columns: repeat(5, minmax(0,1fr)); gap:8px; margin-top:12px; }}
.stg > div {{ background:#fff; border:1px dashed #E2DFD9; border-radius:10px; padding:8px 10px; min-height:44px; }}
.stg > div.on {{ border:1px solid #F6C7C2; background:#FFF6F4; }}
.stg b {{ display:block; font-size:12px; color:{MUTED}; margin-bottom:4px; letter-spacing:.04em; }}
.stg > div.on b {{ color:{RED}; }}
.stg span {{ display:block; font-size:12.5px; color:{INK}; line-height:1.4; margin-top:3px; }}
.smx td {{ font-size:13px; }}
.smx .st {{ background:#FFF6F4; border:1px solid #F6C7C2; border-radius:8px; padding:6px 8px; margin-bottom:6px; color:{INK}; line-height:1.4; }}
.smx .na {{ color:#C9C6C0; }}
.smx .pbn b {{ color:{INK}; font-size:13.5px; }}
/* ===== technology filter bar + view-as ===== */
.st-key-techbar {{ background:#fff; border:1px solid {LINE}; border-radius:14px; padding:8px 12px; }}
.st-key-techbar [role="radiogroup"] {{ display:flex; flex-wrap:wrap; gap:6px; }}
.st-key-techbar label {{ margin:0 !important; padding:8px 14px !important; border-radius:10px; background:{CANVAS}; border:1px solid transparent; cursor:pointer; }}
.st-key-techbar label > div:first-child {{ display:none !important; }}
.st-key-techbar label p {{ font-size:14px !important; font-weight:600 !important; color:{TEXT} !important; white-space:nowrap; }}
.st-key-techbar label:hover {{ border-color:#F6C7C2; }}
.st-key-techbar label:has(input:checked) {{ background: linear-gradient(135deg, {ORANGE}, {RED}); box-shadow:0 6px 14px -8px rgba(229,55,43,.7); }}
.st-key-techbar label:has(input:checked) p {{ color:#fff !important; }}
.st-key-techbar [data-baseweb="select"] > div {{ border-radius:10px; background:{INK}; border:none; min-height:42px; }}
.st-key-techbar [data-baseweb="select"] div, .st-key-techbar [data-baseweb="select"] span {{ color:#fff !important; font-weight:600; }}
.st-key-techbar [data-baseweb="select"] svg {{ fill:#fff; }}
/* ===== inline action box (every table row) ===== */
.abox {{ margin-top:10px; background:#FFF8F6; border:1px solid #F8D5CF; border-left:4px solid {RED}; border-radius:10px; padding:10px 12px; }}
.ab-h {{ font-size:11.5px; font-weight:800; letter-spacing:.07em; text-transform:uppercase; color:{DARK_RED}; display:flex; align-items:center; gap:8px; }}
.ab-imp {{ font-size:13.5px; color:{INK}; margin-top:6px; line-height:1.45; }}
.ab-row {{ margin-top:8px; }}
.ab-row b {{ font-size:12.5px; color:{INK}; margin-right:6px; }}
.ab-row ul {{ margin:4px 0 0 0; padding-left:18px; }}
.ab-row li {{ font-size:13px; color:{TEXT}; margin:2px 0; line-height:1.4; }}
.schip {{ display:inline-block; font-size:11px; font-weight:700; color:{RED}; background:#fff; border:1px solid #F6C7C2; border-radius:6px;
  padding:1px 7px; margin-right:4px; cursor:help; }}
/* ===== all perspectives + RFP lifecycle ===== */
.abox.all {{ background:#FAFAF9; border-color:{LINE}; border-left-color:{INK}; }}
.abox.all .ab-h {{ color:{INK}; }}
.pgrid {{ display:grid; grid-template-columns: repeat(4, minmax(0,1fr)); gap:6px; margin-top:8px; }}
.pg-c {{ background:#fff; border:1px solid {LINE}; border-top:3px solid {RED}; border-radius:8px; padding:7px 9px; }}
.pg-h {{ font-size:11.5px; font-weight:700; color:{INK}; display:flex; justify-content:space-between; align-items:center; gap:4px; }}
.pg-h .sev {{ font-size:10px; padding:1px 6px; }}
.pg-a {{ font-size:12px; color:#44403C; margin-top:4px; line-height:1.35; }}
.rfpb {{ display:inline-block; font-size:10.5px; font-weight:800; letter-spacing:.05em; color:#fff; background:{RED}; padding:2px 8px;
  border-radius:5px; margin-left:4px; text-transform:none; }}
.rfpb.rule {{ background:{INK}; }}
.lcs {{ display:grid; grid-template-columns: repeat(5, minmax(0,1fr)); gap:6px; margin-top:6px; }}
.lcs > div {{ background:#fff; border:1px dashed #E2DFD9; border-radius:8px; padding:6px 8px; min-height:40px; }}
.lcs > div.on {{ border:1px solid #F6C7C2; background:#FFF6F4; }}
.lcs b {{ display:block; font-size:11px; color:{MUTED}; letter-spacing:.03em; margin-bottom:3px; }}
.lcs > div.on b {{ color:{RED}; }}
.lcs span {{ display:block; font-size:12px; color:{INK}; line-height:1.35; margin-top:3px; }}
.ab-dw {{ font-size:12.5px; color:#44403C; margin-top:6px; line-height:1.4; }}
.ab-dw.warn {{ color:{DARK_RED}; }}
.hmx td.hm {{ min-width:150px; }}
.hmx td.hm b {{ display:block; font-size:11px; letter-spacing:.05em; text-transform:uppercase; }}
.hmx td.hm span {{ display:block; font-size:12px; color:{INK}; margin-top:3px; line-height:1.35; }}
.rolecard .kick {{ display:inline-block; font-size:11px; font-weight:700; letter-spacing:.08em; text-transform:uppercase; padding:3px 9px; border-radius:6px; }}
.ptable tr.hasab td {{ border-bottom:none; padding-bottom:4px; }}
.ptable tr.abrow td {{ padding-top:0; padding-bottom:18px; border-bottom:2px solid #E2DFD9; }}
.ptable tr.abrow:hover td {{ background:transparent; }}
.ptable tr.abrow .abox {{ margin-top:6px; position:relative; }}
.ptable tr.abrow .abox:before {{ content:""; position:absolute; top:-7px; left:22px; width:12px; height:12px; background:inherit;
  border-left:1px solid #F8D5CF; border-top:1px solid #F8D5CF; transform:rotate(45deg); }}
.ptable tr.abrow .abox.all:before {{ border-color:{LINE}; }}
.ab-for {{ font-size:11px; font-weight:600; color:{MUTED}; text-transform:none; letter-spacing:0; margin-left:auto; }}
/* ===== plotly cards ===== */
div[data-testid="stPlotlyChart"] {{ background:#fff; border:1px solid {LINE}; border-radius:16px; padding:8px; }}
/* ===== newspaper preview ===== */
.paper {{ background:#FCE9DC; padding: 26px 34px; border-radius:6px; box-shadow: 0 30px 60px -30px rgba(0,0,0,.45); color:#111; max-width: 1100px; margin: 8px auto; }}
.stApp .paper, .stApp .paper div, .stApp .paper p, .stApp .paper span, .stApp .paper a, .stApp .paper h5 {{ font-family: Georgia, 'Times New Roman', serif !important; }}
.stApp .paper .sh {{ font-family: Arial, Helvetica, sans-serif !important; }}
.paper .mt {{ text-align:center; font-size:64px; font-weight:700; letter-spacing:-.02em; line-height:1; }}
.paper .ms {{ text-align:center; font-size:14px; letter-spacing:.5em; margin-top:6px; }}
.paper .dl {{ display:flex; justify-content:space-between; border-top:3px double #111; border-bottom:1px solid #111; padding:5px 0; margin:14px 0; font-size:12px; letter-spacing:.08em; text-transform:uppercase; }}
.paper .lead {{ font-size:40px; font-weight:700; line-height:1.08; margin: 6px 0 8px 0; }}
.paper .deck {{ font-style:italic; font-size:17px; color:#333; }}
.paper .cols3 {{ display:grid; grid-template-columns: repeat(3,1fr); gap: 0 22px; margin-top: 14px; border-top:1px solid #111; padding-top:10px; }}
.paper .cols3 > div {{ border-left:1px solid #C9A994; padding-left:16px; }}
.paper .cols3 > div:first-child {{ border-left:none; padding-left:0; }}
.paper .sh {{ background:{DARK_RED}; color:#fff; font-weight:700; font-size:12px; letter-spacing:.12em; padding:3px 8px; display:inline-block; margin-bottom:6px; }}
.paper h5 {{ font-size:18px !important; line-height:1.2; margin:6px 0 4px 0 !important; font-weight:700; color:#111 !important; padding:0; }}
.paper p {{ font-size:14px; line-height:1.45; color:#222 !important; margin:0 0 10px 0; text-align:justify; }}
/* ===== login ===== */
.login {{ max-width:440px; margin: 10vh auto 0 auto; padding:30px; background:#fff; border:1px solid {LINE}; border-radius:18px; text-align:center; }}
.login .name {{ font-family:{DISPLAY_STACK} !important; font-weight:800; font-size:26px; color:{RED}; margin-top:4px; }}
.login .name span {{ color:{INK}; }}
"""

# Streamlit's markdown ends an HTML block at the first blank line, so the style block must not contain any.
CSS = "<style>\n" + "\n".join(line for line in _CSS.splitlines() if line.strip()) + "\n</style>"

# ======================================================================
# streamlit_app.py
# ======================================================================
# Sunstripe Intel - live Solar / BESS / Wind / Data Center news, RFPs, regulation and a daily energy newspaper.
import html
import io
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402
import requests  # noqa: E402
import plotly.express as px  # noqa: E402
import streamlit as st  # noqa: E402


REFRESH_SEC = 600
PAGE_SIZE = 25
CONTACT = "mailto:sales@example.com"     # change to your sales address
PAGES = ["Live News", "Stakeholder Intel", "RFPs & Tenders", "Regulation", "Deals & PPAs", "Analytics", "Newspaper", "Sources"]
TECHS = ["Solar", "BESS", "Wind", "Data Center", "Grid", "Hydrogen"]
PAGE_INTRO = {
    "Live News": ("Live market intelligence", "Every Solar, Storage, Wind and Data Center headline from {n} sources, "
                  "tagged by technology, market and project size, and refreshed every 10 minutes."),
    "RFPs & Tenders": ("RFP & tender pipeline", "Utility RFPs, SECI and NTPC tenders, auctions and EOIs, with disclosed "
                       "capacity and bid deadlines where published."),
    "Regulation": ("Market regulation", "FERC, CERC, MNRE, state PUCs, Ofgem and the EU: the rules that move "
                   "interconnection, tariffs and procurement."),
    "Deals & PPAs": ("Deals & PPAs", "M&A, project finance, offtake agreements and construction milestones."),
    "Stakeholder Intel": ("Stakeholder intelligence", "What today's regulations and market moves mean for each kind of firm, "
                          "with the actions to take and, for engineering firms, the impact at each design stage from 10% to IFC."),
    "Analytics": ("Market analytics", "Where activity is concentrating, by technology, market and time."),
    "Newspaper": ("The Energy Daily", "Today's energy news, typeset as a print-ready broadsheet you can download and share."),
    "Sources": ("Source health", "Every feed Sunstripe Intel watches and how it is performing right now."),
}
WINDOWS = {"Last 24 hours": 1, "Last 3 days": 3, "Last 7 days": 7, "Last 30 days": 30, "Last 90 days": 90, "All history": 3650}

st.set_page_config(page_title=f"{BRAND} {BRAND_SUFFIX}", page_icon="⚡", layout="wide", initial_sidebar_state="expanded")
st.markdown(CSS, unsafe_allow_html=True)


# ================================================================== access
def _secret(key, default=None):
    try:
        return st.secrets.get(key, default)
    except Exception:  # noqa: BLE001
        return default


def gate() -> bool:
    users, single = _secret("users"), _secret("APP_PASSWORD")
    if not users and not single:
        return True
    if st.session_state.get("authed"):
        return True
    st.markdown(f'<div class="login"><div class="name">{BRAND} <span>{BRAND_SUFFIX}</span></div>'
                f'<p style="margin:6px 0 0 0;color:#6B6F76">Sign in with your Sunstripe account.</p></div>',
                unsafe_allow_html=True)
    _, mid, _ = st.columns([1, 1.1, 1])
    with mid.form("login"):
        user = st.text_input("Email") if users else None
        pw = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in", use_container_width=True, type="primary"):
            if (users and user in users and str(users[user]) == pw) or (single and pw == single):
                st.session_state.update(authed=True, user=user or "subscriber")
                st.rerun()
            st.error("Invalid credentials")
    return False


if not gate():
    st.stop()


# ================================================================== data
@st.cache_data(ttl=REFRESH_SEC, show_spinner=False)
def load_data():
    rows, statuses = fetch_all()
    kinds = {s["name"]: s.get("kind", "media") for s in SOURCES}
    return merge(to_frame(rows, kinds), load_archive()), statuses, time.time()


with st.spinner("Pulling the latest market signals…"):
    df_all, statuses, loaded_at = load_data()
now = pd.Timestamp.now(tz="UTC")
esc = html.escape


def has_any(values, selected):
    return bool(set(values) & set(selected))


def ago(ts):
    if pd.isna(ts):
        return ""
    s = (now - ts).total_seconds()
    if s < 3600:
        return f"{max(int(s // 60), 1)}m ago"
    if s < 86400:
        return f"{int(s // 3600)}h ago"
    return ts.strftime("%d %b")


def gw(v):
    return f"{v / 1000:,.1f}".removesuffix(".0") + " GW" if v >= 1000 else f"{v:,.0f} MW"


def trim(text, n):
    text = text if isinstance(text, str) else ""
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


def gwt(mw):
    return f"{mw / 1000:,.1f}".removesuffix(".0") + " GW"


def cap_label(r):
    parts = []
    if r["capacity_mw"] > 0:
        parts.append(gw(r["capacity_mw"]))
    if r["capacity_mwh"] > 0:
        parts.append(gw(r["capacity_mwh"]).replace("GW", "GWh").replace("MW", "MWh"))
    return " / ".join(parts) or "—"


# ================================================================== header
@st.fragment(run_every=60)
def masthead():
    age = time.time() - loaded_at
    if age > REFRESH_SEC + 5:
        st.rerun(scope="app")
    ok = sum(s["ok"] for s in statuses)
    who = esc(st.session_state.get("user", ""))
    st.markdown(f'<div class="mast"><div class="brand"><div><div class="name">{BRAND} <span>{BRAND_SUFFIX}</span></div>'
                f'<div class="tagl">Energy market intelligence</div></div></div>'
                f'<div class="live"><span class="dot"></span>Live · updated {int(age // 60)} min ago · {ok}/{len(statuses)} sources</div>'
                f'<div class="r">{f"<span class=who>{who}</span>" if who else ""}<a class="sub" href="{CONTACT}">Subscribe</a></div>'
                f'</div><div class="sunline"></div>', unsafe_allow_html=True)


masthead()
with st.container(key="navbar"):
    page = st.radio("Section", PAGES, horizontal=True, label_visibility="collapsed", key="page")


def strip(frame):
    if frame.empty:
        return
    items = "".join(
        f'<a href="{esc(r.link)}" target="_blank"><i style="background:{SECTOR_COLORS.get(r.sectors[0], RED)}"></i>'
        f'{esc(r.title[:100])}<em>{ago(r.published)}</em></a>' for r in frame.head(30).itertuples())
    st.markdown(f'<div class="strip"><div class="lbl"><span class="dot" style="background:#fff"></span>LATEST</div>'
                f'<div class="vp"><div class="track">{items}{items}</div></div></div>', unsafe_allow_html=True)


# ================================================================== sidebar: Refine results
def win_count(days):
    return int((df_all["published"] >= now - pd.Timedelta(days=days)).sum()) if not df_all.empty else 0


with st.sidebar:
    st.markdown('<div class="refine">Refine results</div><div class="refine-sub">Filters apply to every tab.</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="sec">Timing</div>', unsafe_allow_html=True)
    window = st.radio("Timing", list(WINDOWS), index=2, label_visibility="collapsed",
                      format_func=lambda k: f"{k}  {win_count(WINDOWS[k])}")
    base_w = df_all[df_all["published"] >= now - pd.Timedelta(days=WINDOWS[window])] if not df_all.empty else df_all

    st.markdown('<div class="sec">Markets</div>', unsafe_allow_html=True)
    all_regions = sorted({r for v in df_all.get("regions", []) for r in v}) if not df_all.empty else []
    regions = st.multiselect("Region", all_regions, placeholder="All regions")
    st.caption("Pick a single country from the selector next to the search bar.")

    st.markdown('<div class="sec">More filters</div>', unsafe_allow_html=True)
    min_mw = st.number_input("Minimum size (MW or MWh)", min_value=0, value=0, step=50)
    watch_raw = st.text_input("Watchlist", placeholder="NextEra, Adani, Fluence, AWS")
    watch = [w.strip().lower() for w in watch_raw.split(",") if w.strip()]
    src_opts = sorted(df_all["source"].unique()) if not df_all.empty else []
    sources = st.multiselect("Sources", src_opts, placeholder="All sources")
    st.write("")
    if st.button("↻  Refresh data now", use_container_width=True):
        load_data.clear()
        st.rerun()


# ================================================================== search / country / status bar
ALL_C = "All countries"
cpool = base_w if not regions else base_w[base_w["regions"].apply(lambda v: has_any(v, regions))]
ccount = (pd.Series([c for v in cpool.get("countries", []) for c in v if c != "Global"]).value_counts()
          if not cpool.empty else pd.Series(dtype=int))
copts = [ALL_C] + list(ccount.index)
if st.session_state.get("country") not in copts:      # keep a chosen country even if it has 0 items in this window
    if st.session_state.get("country"):
        copts.append(st.session_state["country"])
with st.container(key="appbar"):
    a2, a5, a3, a4, a6 = st.columns([2.15, 1.45, 1.85, 0.95, 0.95], vertical_alignment="center")
    q = a2.text_input("Search", placeholder="🔍  Search companies, utilities, tenders or markets…", label_visibility="collapsed")
    country = a5.selectbox("Country", copts, key="country", label_visibility="collapsed",
                           format_func=lambda c: f"🌍  All countries · {int(ccount.sum())}" if c == ALL_C
                           else f"{flag(c)}  {c} · {int(ccount.get(c, 0))}")
    status = None
    if page == "RFPs & Tenders":
        status = a3.radio("Status", ["Open", "Closing ≤14d", "Closed", "All"], horizontal=True,
                          label_visibility="collapsed", key="status")
    export_slot = a4.empty()
    report_slot = a6.empty()
country = None if country == ALL_C else country

ALL_T = "All technologies"
TECH_ICON = {ALL_T: "◎", "Solar": "☀️", "BESS": "🔋", "Wind": "🌬️", "Data Center": "🖥️", "Grid": "⚡", "Hydrogen": "💧"}
tpool = cpool if not country or cpool.empty else cpool[cpool["countries"].apply(lambda v: country in v)]


def tech_n(t):
    if tpool.empty:
        return 0
    return len(tpool) if t == ALL_T else int(tpool["sectors"].apply(lambda v: t in v).sum())


with st.container(key="techbar"):
    t1, t2 = st.columns([4.3, 1.35], vertical_alignment="center")
    tech = t1.radio("Technology", [ALL_T] + TECHS, horizontal=True, label_visibility="collapsed", key="tech",
                    format_func=lambda t: f"{TECH_ICON[t]}  {'All' if t == ALL_T else t} · {tech_n(t)}")
    viewas = t2.selectbox("View as", ["all"] + list(ROLES), key="viewas", label_visibility="collapsed",
                          format_func=lambda r: "👁  View as: All perspectives" if r == "all" else f"👁  View as: {ROLES[r][0]}")


def role_label(r):
    return "All perspectives" if r == "all" else ROLES[r][0]


# ================================================================== filtering
df = base_w.copy()
if not df.empty:
    if tech != ALL_T:
        df = df[df["sectors"].apply(lambda v: tech in v)]
    if regions:
        df = df[df["regions"].apply(lambda v: has_any(v, regions))]
    if country:
        df = df[df["countries"].apply(lambda v: country in v)]
    if sources:
        df = df[df["source"].isin(sources)]
    if q:
        blob = (df["title"].fillna("") + " " + df["summary"].fillna("") + " " + df["publisher"].fillna("")).str.lower()
        for term in q.lower().split():
            df = df[blob.loc[df.index].str.contains(term, regex=False)]
    if min_mw:
        df = df[(df["capacity_mw"] >= min_mw) | (df["capacity_mwh"] >= min_mw)]
    df = df.assign(watch=(df["title"].fillna("") + " " + df["summary"].fillna("")).str.lower()
                   .apply(lambda t: [w for w in watch if w in t]))
    df["size_mw"] = df[["capacity_mw", "capacity_mwh"]].max(axis=1)


def of_type(*types):
    return df[df["type"].isin(types)] if not df.empty else df


# ================================================================== ticker + page hero
ticker_src = df_all if not country or df_all.empty else df_all[df_all["countries"].apply(lambda v: country in v)]
strip(ticker_src if not ticker_src.empty else df_all)
_title, _sub = PAGE_INTRO[page]
if country:
    _eyebrow = f"● {esc(page)} · country view"
    _h1 = f"{flag(country)} {esc(country)}"
    _p = f"{esc(_title)} for {esc(country)} · {len(df):,} stories in view. {esc(_sub.format(n=len(SOURCES)))}"
else:
    _eyebrow, _h1, _p = f"● {esc(page)}", esc(_title), esc(_sub.format(n=len(SOURCES)))
st.markdown(f'<div class="hero"><div><div class="eyebrow">{_eyebrow}</div><h1>{_h1}</h1>'
            f'<p>{_p}</p></div><div class="art">{SUN_ART}</div></div>', unsafe_allow_html=True)


# ================================================================== components
def kpis(items):
    if country:   # "Markets" is always 1 inside a country view; show how many sources cover it instead
        n_src = df["publisher"].nunique() if not df.empty else 0
        items = [(f"{n_src}", "Sources covering", red) if k == "Markets" else (v, k, red) for v, k, red in items]
    cells = "".join(f'<div class="{"hot" if red else ""}"><div class="k">{k}</div><div class="v">{v}</div></div>' for v, k, red in items)
    st.markdown(f'<div class="kpis">{cells}</div>', unsafe_allow_html=True)


def hbars(title, items):
    if not items:
        return f"<div><h6>{title}</h6><p>No data in view.</p></div>"
    top = max(v for _, v, _ in items) or 1
    rows = "".join(
        f'<div class="hb"><span class="lab" title="{esc(lab)}">{esc(lab)}</span><div class="trk"><i style="width:{v / top * 100:.0f}%;'
        f'background:{"linear-gradient(90deg,#FF7A2F,#E5372B)" if i == 0 else "#3F3F46"}"></i></div><span class="val">{disp}</span></div>'
        for i, (lab, v, disp) in enumerate(items))
    return f"<div><h6>{title}</h6>{rows}</div>"


def stack(title, frame):
    counts = {t: int(frame["sectors"].apply(lambda v, t=t: t in v).sum()) for t in TECHS + ["General"]} if not frame.empty else {}
    counts = {k: v for k, v in counts.items() if v}
    total = sum(counts.values()) or 1
    segs = "".join(f'<div style="flex:{v};background:{SECTOR_COLORS[k]};color:{"#111" if k in ("Hydrogen", "General", "Grid") else "#fff"}"'
                   f' title="{k}: {v}">{v if v / total > .04 else ""}</div>' for k, v in counts.items())
    leg = "".join(f'<span><i style="background:{SECTOR_COLORS[k]}"></i>{k}</span>' for k in counts)
    return f'<div><h6>{title}</h6><div class="stack">{segs or "<div style=flex:1;background:#ECEDEF></div>"}</div><div class="legend">{leg}</div></div>'


def columns_chart(title, items, hi=0):
    top = max([v for _, v in items] + [1])
    cols = "".join(f'<div><b>{v}</b><i style="height:{max(v / top * 100, 4):.0f}px;background:{RED if i == hi else "#6B7280"}"></i>'
                   f'<span>{esc(lab)}</span></div>' for i, (lab, v) in enumerate(items))
    return f'<div><h6>{title}</h6><div class="cols">{cols}</div></div>'


def market_counts(frame, n=5):
    if frame.empty:
        return []
    s = pd.Series([c for v in frame["countries"] for c in v if c != "Global"]).value_counts().head(n)
    return [(k, int(v), f"{v}") for k, v in s.items()]


def market_gw(frame, n=5):
    if frame.empty:
        return []
    x = frame[["countries", "size_mw"]].explode("countries").groupby("countries")["size_mw"].sum().div(1000)
    x = x[(x > 0) & (x.index != "Global")].sort_values(ascending=False).head(n)
    return [(k, float(v), f"{v:,.1f}".removesuffix(".0") + " GW") for k, v in x.items()]


def by_day(frame, days=7):
    out = []
    for d in range(days - 1, -1, -1):
        day = (now - pd.Timedelta(days=d)).normalize()
        n = int(((frame["published"] >= day) & (frame["published"] < day + pd.Timedelta(days=1))).sum()) if not frame.empty else 0
        out.append(("Today" if d == 0 else day.strftime("%a"), n))
    return out, days - 1


def overview(left, mid, right):
    st.markdown(f'<div class="ov">{left}{mid}{right}</div>', unsafe_allow_html=True)


def tags(r):
    t = "".join(f'<span class="tag" style="background:{SECTOR_COLORS.get(s, "#999")}14;color:{SECTOR_COLORS.get(s, "#999")}">'
                f'{esc(s)}</span>' for s in r["sectors"])
    return t


SEV_C = {"High": RED, "Medium": "#F59E0B", "Low": "#A8A29E"}


ROLE_ICON = {"engineering": "📐", "developer": "🏗️", "epc": "👷", "utility": "🏛️", "investor": "💼", "oem": "🏭",
             "largeload": "🖥️", "owner": "🔧"}


def _item(r):
    return {"title": r["title"], "summary": r["summary"], "type": r["type"], "sectors": r["sectors"]}


def rfp_strip(g):
    """Lifecycle strip for one stakeholder on one procurement archetype."""
    rg = g["role_rfp"]
    cells = "".join(f'<div class="{"on" if rg["phases"][ph] else ""}"><b>{PHASE_SHORT[i]}</b>'
                    + "".join(f"<span>{esc(x)}</span>" for x in rg["phases"][ph]) + "</div>" for i, ph in enumerate(PHASES))
    extra = ""
    if rg["deliver"]:
        extra += f'<div class="ab-dw"><b>Deliverables:</b> {esc(" · ".join(rg["deliver"]))}</div>'
    if rg["watch"]:
        extra += f'<div class="ab-dw warn"><b>Watch:</b> {esc(" · ".join(rg["watch"]))}</div>'
    return f'<div class="lcs">{cells}</div>{extra}'


def action_box(r):
    """What this headline means for the selected perspective (or for every stakeholder)."""
    item = _item(r)
    if viewas == "all":
        ap = all_perspectives(item)
        is_rfp = r["type"] == "RFP / Tender"
        if not is_rfp and all(s_ == "Low" and not any(v[3] for v in vs) for vs, s_ in ap.values()):
            return ""
        badge = ""
        if is_rfp:
            badge = "".join(f'<span class="rfpb">{esc(t["short"])}</span>' for t in match_rfps(r["title"], r["summary"] or ""))
        else:
            pbs = {v[3]["short"] for vs, _ in ap.values() for v in vs if v[3]}
            badge = "".join(f'<span class="rfpb rule">{esc(x)}</span>' for x in pbs)
        cells = ""
        for role_, (vs, sev) in ap.items():
            act = next((a for v in vs for a in v[1]["actions"] if a and a != "-"), "Monitor")
            cells += (f'<div class="pg-c" style="border-top-color:{SEV_C[sev]}"><div class="pg-h">{ROLE_ICON[role_]} {esc(ROLES[role_][0])}'
                      f'<span class="sev" style="background:{SEV_C[sev]}">{sev[0]}</span></div><div class="pg-a">{esc(act)}</div></div>')
        return (f'<div class="abox all"><div class="ab-h">👁 Actions for this story · all perspectives {badge}</div>'
                f'<div class="pgrid">{cells}</div></div>')
    views = perspective(item, viewas)
    sev = severity_of(views)
    if not any(v[3] for v in views) and sev == "Low":
        return ""
    rows_html = ""
    for name, g, stages, pb in views:
        if "rfp" in g:
            rows_html += (f'<div class="ab-row"><b>{esc(g["rfp"]["short"])} · what to do at each phase</b>{rfp_strip(g)}</div>')
            continue
        acts = [a for a in g["actions"] if a and a != "-"][:3]
        chips = ""
        if viewas == "engineering":
            chips = "".join(f'<span class="schip" title="{esc(" · ".join(stages[s_]))}">{s_.split()[0]}</span>'
                            for s_ in STAGES if stages.get(s_))
        rows_html += (f'<div class="ab-row"><b>{esc(pb["short"] if pb else name)}</b>{chips}'
                      f'<ul>{"".join(f"<li>{esc(a)}</li>" for a in acts)}</ul></div>')
    return (f'<div class="abox"><div class="ab-h">{ROLE_ICON[viewas]} Actions for this story · {esc(ROLES[viewas][0])}'
            f'<span class="sev" style="background:{SEV_C[sev]}">{sev}</span></div>'
            f'<div class="ab-imp">{esc(views[0][1]["impact"])}</div>{rows_html}</div>')


def news_table(frame, key, mode="news"):
    if frame.empty:
        st.info("Nothing matches these filters. Widen the timing or clear a filter in **Refine results**.")
        return
    pages = max(1, -(-len(frame) // PAGE_SIZE))
    pg = st.session_state.get(f"pg_{key}", 1)
    pg = min(pg, pages)
    chunk = frame.iloc[(pg - 1) * PAGE_SIZE: pg * PAGE_SIZE]
    if mode == "rfp":
        head = "<tr><th style='width:120px'>Deadline ▲</th><th>Solicitation</th><th style='width:170px'>Tech</th>" \
               "<th style='width:170px'>Market</th><th style='width:130px'>Capacity</th></tr>"
    else:
        head = "<tr><th style='width:110px'>Published</th><th>Headline</th><th style='width:170px'>Tech</th>" \
               "<th style='width:170px'>Market</th><th style='width:160px'>Type</th></tr>"
    body = []
    for _, r in chunk.iterrows():
        new = '<span class="new">NEW</span>' if (now - r["published"]) < pd.Timedelta(hours=6) else ""
        w = "".join(f'<span class="watch">★ {esc(x)}</span>' for x in (r.get("watch") or []))
        summ = f'<div class="sum">{esc(trim(r["summary"], 230))}</div>' if isinstance(r["summary"], str) and r["summary"] \
            and r["summary"][:40].lower() != r["title"][:40].lower() else ""
        title = (f'<a class="tt" href="{esc(r["link"])}" target="_blank">{esc(r["title"])}</a>{new}'
                 f'<div class="sm">{w}{esc(str(r["publisher"]))} · {ago(r["published"])}</div>{summ}')
        market = esc(", ".join(r["countries"][:3]))
        if mode == "rfp":
            if pd.notna(r["deadline"]):
                hot = " hot" if r["deadline"] - now < pd.Timedelta(days=14) else ""
                first = f'<div class="dl{hot}">{r["deadline"]:%b %d}</div><div class="sm">{r["deadline"]:%Y}</div>'
            else:
                first = f'<div class="dl">TBD</div><div class="sm">posted {r["published"]:%b %d}</div>'
            last = f'<div class="cap">{cap_label(r)}</div>'
        else:
            first = f'<div class="dl">{r["published"]:%b %d}</div><div class="sm">{r["published"]:%H:%M} UTC</div>'
            tc = TYPE_COLORS.get(r["type"], INK)
            last = f'<span class="kick" style="background:{tc}12;color:{tc}">{esc(r["type"])}</span>'
        ab = action_box(r)
        cls = ' class="hasab"' if ab else ""
        body.append(f"<tr{cls}><td>{first}</td><td>{title}</td><td>{tags(r)}</td><td>{market}</td><td>{last}</td></tr>")
        if ab:
            body.append(f'<tr class="abrow"><td></td><td colspan="4">{ab}</td></tr>')
    st.markdown(f'<div class="tcard"><table class="ptable"><thead>{head}</thead><tbody>{"".join(body)}</tbody></table></div>',
                unsafe_allow_html=True)
    if pages > 1:
        c1, c2 = st.columns([5, 1], vertical_alignment="center")
        c1.caption(f"Showing {(pg - 1) * PAGE_SIZE + 1}–{min(pg * PAGE_SIZE, len(frame))} of {len(frame):,}")
        c2.number_input("Page", 1, pages, pg, key=f"pg_{key}", label_visibility="collapsed")


def csv_export(frame, name, label="Export CSV"):
    if frame is None or frame.empty:
        return
    out = frame.copy()
    for c in ("sectors", "countries", "regions", "watch"):
        if c in out:
            out[c] = out[c].apply(lambda v: ", ".join(v) if isinstance(v, list) else v)
    cols = [c for c in ["published", "title", "type", "sectors", "countries", "capacity_mw", "capacity_mwh", "deadline",
                        "publisher", "link", "summary"] if c in out]
    export_slot.download_button(f"⤓  {label}", out[cols].to_csv(index=False).encode(),
                                file_name=f"{BRAND.lower()}_{name}_{datetime.now():%Y%m%d}.csv", mime="text/csv",
                                use_container_width=True)


def excel_export(frame, name):
    if frame is None or frame.empty:
        return
    out = frame.copy()
    for c in ("sectors", "countries", "regions"):
        out[c] = out[c].apply(", ".join)
    for c in ("published", "deadline"):
        out[c] = pd.to_datetime(out[c], utc=True).dt.tz_localize(None)
    out = out.rename(columns={"deadline": "Bid due", "title": "Solicitation", "sectors": "Technology",
                              "countries": "Market", "capacity_mw": "MW", "capacity_mwh": "MWh", "publisher": "Source",
                              "published": "Published", "link": "Link"})
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        out[["Bid due", "Solicitation", "Technology", "Market", "MW", "MWh", "Published", "Source", "Link"]] \
            .to_excel(xw, index=False, sheet_name="Pipeline")
        ws = xw.sheets["Pipeline"]
        for col, width in zip("ABCDEFGHI", [14, 80, 22, 22, 10, 10, 18, 24, 60]):
            ws.column_dimensions[col].width = width
    export_slot.download_button("⤓  Pipeline Excel", buf.getvalue(), use_container_width=True,
                                file_name=f"{BRAND.lower()}_{name}_{datetime.now():%Y%m%d}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@st.cache_data(ttl=REFRESH_SEC, show_spinner=False, max_entries=24)
def _report_pdf(ids: tuple, pool_key: tuple, edition: str, kicker: str, tz: str, role: str, _frame, _pool):
    return build_newspaper(_frame, edition=edition, brand=BRAND, kicker=kicker, pool=_pool, tz=tz, role=role)


COUNTRY_TZ = {"India": "Asia/Kolkata", "United States": "America/New_York", "United Kingdom": "Europe/London",
              "Australia": "Australia/Sydney", "United Arab Emirates": "Asia/Dubai"}


def tz_for(country_name=None, edition_name=""):
    if country_name in COUNTRY_TZ:
        return COUNTRY_TZ[country_name]
    for key, tz in [("India", "Asia/Kolkata"), ("Americas", "America/New_York"), ("Europe", "Europe/London")]:
        if edition_name.startswith(key):
            return tz
    return "UTC"


def topup_pool(days=30):
    """Recent stories (same country/regions as the view) used to fill any space left on the last page."""
    if df_all.empty:
        return df_all
    recent = df_all[df_all["published"] >= now - pd.Timedelta(days=days)]
    if tech != ALL_T:
        recent = recent[recent["sectors"].apply(lambda v: tech in v)]
    if not country and not regions:
        return recent.head(300).assign(_global=False)
    local = recent[recent["countries"].apply(lambda v: country in v)] if country else \
        recent[recent["regions"].apply(lambda v: has_any(v, regions))]
    rest = recent[~recent["id"].isin(local["id"])]
    return pd.concat([local.head(200).assign(_global=False), rest.head(150).assign(_global=True)], ignore_index=True)


def report(frame, section):
    """Newspaper-format PDF of exactly what is on screen (page + country + filters)."""
    if frame is None or frame.empty:
        return
    where = f"{country} edition" if country else (" / ".join(regions) + " edition" if regions else "Global edition")
    extra = f" · {tech}" if tech != ALL_T else ""
    edition = f"{where} · {section}{extra} · {window}"
    pool = topup_pool()
    pdf = _report_pdf(tuple(frame["id"]), tuple(pool["id"].head(150)), edition, f"{section} intelligence report",
                      tz_for(country), viewas, frame.head(400), pool)
    slug = (country or "global").replace(" ", "_")
    report_slot.download_button("📰  Report PDF", pdf, mime="application/pdf", use_container_width=True,
                                file_name=f"Sunstripe_Intel_{section.replace(' & ', '_').replace(' ', '_')}_{slug}_"
                                          f"{datetime.now():%Y-%m-%d}.pdf", help=f"Intelligence report for this view: executive brief, {role_label(viewas)} take on every story, "
                                     "regulatory radar, design-stage matrix, action register, tender pipeline")


def left_panel(frame, title):
    """'By market' bars; inside a country view, show the top sources for that country instead."""
    if country:
        s = frame["publisher"].value_counts().head(5) if not frame.empty else pd.Series(dtype=int)
        return hbars(f"Top sources · {esc(country)}", [(k, int(v), str(v)) for k, v in s.items()])
    return hbars(title, market_counts(frame))


def gw_panel(frame):
    if country and not frame.empty:
        x = frame[["sectors", "size_mw"]].explode("sectors").groupby("sectors")["size_mw"].sum().div(1000)
        x = x[x > 0].sort_values(ascending=False).head(5)
        return hbars(f"Disclosed targets by technology (GW)",
                     [(k, float(v), f"{v:,.1f}".removesuffix(".0") + " GW") for k, v in x.items()])
    return hbars("Disclosed targets by market (GW)", market_gw(frame) if not frame.empty else [])


def heading(title, sub):
    st.markdown(f'<div class="h2">{title}</div><div class="h2sub">{sub}</div>', unsafe_allow_html=True)


def pick_top(frame, n=3):
    if frame.empty:
        return frame
    age = (now - frame["published"]).dt.total_seconds() / 3600
    score = frame["size_mw"].clip(upper=5000) / 1000 + frame["type"].isin(["RFP / Tender", "Policy & Regulation"]) * 2 - age / 12
    picked, seen = [], set()
    for idx in score.sort_values(ascending=False).index:
        s = frame.at[idx, "sectors"][0]
        if s not in seen:
            picked.append(idx)
            seen.add(s)
        if len(picked) == n:
            break
    return frame.loc[picked]


def top_stories(frame):
    top = pick_top(frame)
    if top.empty:
        return
    cells = []
    for i, (_, r) in enumerate(top.iterrows()):
        big = f'<div class="big">{cap_label(r)}</div>' if r["size_mw"] > 0 else ""
        summ = f"<p>{esc(trim(r['summary'], 260))}</p>" if i == 0 and isinstance(r["summary"], str) else ""
        kc = "#FFB547" if i == 0 else RED
        cells.append(f'<div class="{"lead" if i == 0 else "side"}"><span class="kick" style="background:{kc}22;color:{kc}">'
                     f'{esc(r["type"])} · {esc(r["sectors"][0])}</span><a href="{esc(r["link"])}" target="_blank">'
                     f'{esc(r["title"])}</a>{summ}{big}<div class="m">{esc(str(r["publisher"]))} · '
                     f'{esc(", ".join(r["countries"][:2]))} · {ago(r["published"])}</div></div>')
    st.markdown(f'<div class="stories">{"".join(cells)}</div>', unsafe_allow_html=True)


# ================================================================== pages
if df_all.empty:
    st.warning("No data yet — sources are unreachable from this server. See **Sources** for details.")

if page == "Live News":
    n24 = int((df["published"] >= now - pd.Timedelta(hours=24)).sum()) if not df.empty else 0
    rfp = of_type("RFP / Tender")
    kpis([(f"{len(df):,}", "Signals in view", False), (f"{n24:,}", "New in last 24h", True),
          (gwt(rfp['size_mw'].sum()) if not rfp.empty else "0 GW", "Tendered capacity", False),
          (f"{len({c for v in df.get('countries', []) for c in v if c != 'Global'})}", "Markets", False),
          (f"{int(df['watch'].apply(bool).sum()) if not df.empty else 0}", "Watchlist hits", False)])
    days, hi = by_day(df)
    overview(left_panel(df, "Signals by market"), stack("Technology coverage", df),
             columns_chart("Activity · last 7 days", days, hi))
    top_stories(df)
    heading("Live news", f"{len(df):,} signals · newest first · select a headline to open the source")
    csv_export(df, "news")
    report(df, "Live News")
    news_table(df, "news")

elif page == "RFPs & Tenders":
    rfp = of_type("RFP / Tender")
    if not rfp.empty:
        dl = rfp["deadline"]
        is_open = (dl >= now) | (dl.isna() & (rfp["published"] >= now - pd.Timedelta(days=45)))
        closing = dl.notna() & (dl >= now) & (dl <= now + pd.Timedelta(days=14))
        n_open, n_close = int(is_open.sum()), int(closing.sum())
        rfp = {"Open": rfp[is_open], "Closing ≤14d": rfp[closing], "Closed": rfp[~is_open], "All": rfp}[status]
        rfp = rfp.assign(_d=rfp["deadline"].fillna(pd.Timestamp.max.tz_localize("UTC"))).sort_values(["_d", "published"],
                                                                                                    ascending=[True, False])
    else:
        n_open = n_close = 0
    kpis([(f"{n_open}", "Open RFPs", False), (f"{n_close}", "Closing ≤14d", True),
          (gwt(rfp['size_mw'].sum()) if not rfp.empty else "0 GW", "Disclosed target capacity", False),
          (f"{len({c for v in rfp.get('countries', []) for c in v})}" if not rfp.empty else "0", "Markets", False),
          (f"{int(rfp['sectors'].apply(lambda v: 'BESS' in v).sum()) if not rfp.empty else 0}", "Storage eligible", False)])
    months = []
    if not rfp.empty:
        start = now.normalize().replace(day=1)
        for k in range(5):
            m0 = start + pd.DateOffset(months=k)
            m1 = m0 + pd.DateOffset(months=1)
            months.append((m0.strftime("%b"), int(((rfp["deadline"] >= m0) & (rfp["deadline"] < m1)).sum())))
        months.append(("TBD", int(rfp["deadline"].isna().sum())))
    overview(gw_panel(rfp),
             stack("Technology coverage", rfp), columns_chart("Deadlines by month", months or [("—", 0)], 0))
    heading("RFP pipeline", f"{len(rfp):,} {status.lower() if status != 'All' else ''} opportunities · tenders, RfS, RFPs, "
                            "EOIs and auctions · select a bid to open the notice")
    excel_export(rfp, "rfp_pipeline")
    report(rfp, "RFPs & Tenders")
    news_table(rfp, "rfp", mode="rfp")

elif page in ("Regulation", "Deals & PPAs"):
    frame = of_type("Policy & Regulation") if page == "Regulation" else of_type("Deals & Finance", "Projects")
    n72 = int((frame["published"] >= now - pd.Timedelta(hours=72)).sum()) if not frame.empty else 0
    label = "Regulatory moves" if page == "Regulation" else "Deals & milestones"
    kpis([(f"{len(frame):,}", label, False), (f"{n72}", "New in last 72h", True),
          (gwt(frame['size_mw'].sum()) if not frame.empty else "0 GW", "Disclosed capacity", False),
          (f"{len({c for v in frame.get('countries', []) for c in v if c != 'Global'})}" if not frame.empty else "0", "Markets", False),
          (f"{frame['source'].nunique() if not frame.empty else 0}", "Sources", False)])
    days, hi = by_day(frame)
    overview(left_panel(frame, f"{label} by market"), stack("Technology coverage", frame),
             columns_chart("Activity · last 7 days", days, hi))
    if page == "Regulation":
        heading("Market regulation & policy", "FERC, CERC, MNRE, state PUCs, Ofgem, EU — interconnection, large-load tariffs, "
                                              "ALMM, tax credits, duties, auction design and market rules")
    else:
        heading("Deals, PPAs & project milestones", "M&A, financing, offtake and PPAs, commissioning and construction")
    csv_export(frame, page.split()[0].lower())
    report(frame, page)
    news_table(frame, page)

elif page == "Stakeholder Intel":
    SEV_COL = {"High": RED, "Medium": "#F59E0B", "Low": "#A8A29E"}
    if viewas == "all":
        frame = df

        @st.cache_data(ttl=REFRESH_SEC, show_spinner=False, max_entries=32)
        def analyse_all(ids: tuple, _frame):
            res = {}
            for _, r in _frame.iterrows():
                res[r["id"]] = all_perspectives(_item(r))
            return res

        AP = analyse_all(tuple(frame["id"]), frame) if not frame.empty else {}
        rfp_frame = frame[frame["type"] == "RFP / Tender"] if not frame.empty else frame
        rules, arche = {}, {}
        for _, r in frame.iterrows():
            for role_, (vs, sev) in AP[r["id"]].items():
                for name, g, stg, pb in vs:
                    if pb:
                        rules.setdefault(pb["id"], {"pb": pb, "items": set()})["items"].add(r["id"])
        for _, r in rfp_frame.iterrows():
            for t in match_rfps(r["title"], r["summary"] or ""):
                arche.setdefault(t["id"], {"t": t, "items": []})["items"].append(r)
        n_high_any = sum(any(sev == "High" for _, sev in AP[i].values()) for i in AP)
        kpis([(f"{len(frame):,}", "Items analysed", False), (f"{n_high_any}", "High impact for someone", True),
              (f"{len(rfp_frame)}", "RFPs & tenders", False), (f"{len(rules)}", "Rules triggered", False),
              (f"{len(arche)}", "Procurement types", False)])

        st.markdown('<div class="rolecard"><div><div class="kick">All perspectives</div><h3>One headline, eight stakeholders: '
                    'who is affected, how much, and what each should do</h3><p>Pick a single stakeholder in <b>View as</b> for full '
                    'detail. Severity: <b style="color:#FF8A7A">H</b> high, <b style="color:#FCD34D">M</b> medium, L low.</p></div></div>',
                    unsafe_allow_html=True)

        # ---- stakeholder heat map: rules & procurement types x roles
        if rules or arche:
            hdr = "".join(f"<th>{ROLE_ICON[k]} {esc(v[0])}</th>" for k, v in ROLES.items())
            rows_h = ""
            for k, a in sorted(arche.items(), key=lambda kv: -len(kv[1]["items"])):
                t = a["t"]
                cells = ""
                for role_ in ROLES:
                    g = t["roles"][role_]
                    first = next((x for ph in PHASES for x in g["phases"][ph]), "Monitor")
                    cells += (f'<td class="hm" style="background:{SEV_C[g["severity"]]}1F;border-left:3px solid {SEV_C[g["severity"]]}">'
                              f'<b>{g["severity"]}</b><span>{esc(first)}</span></td>')
                rows_h += (f"<tr><td class='pbn'><span class='rfpb'>RFP</span> <b>{esc(t['short'])}</b>"
                           f"<div class='sm'>{len(a['items'])} tender{'s' if len(a['items']) != 1 else ''}</div></td>{cells}</tr>")
            for k, a in sorted(rules.items(), key=lambda kv: -len(kv[1]["items"])):
                pb = a["pb"]
                cells = ""
                for role_ in ROLES:
                    g = pb["roles"][role_]
                    first = next((x for x in g["actions"] if x and x != "-"), "Monitor")
                    cells += (f'<td class="hm" style="background:{SEV_C[g["severity"]]}1F;border-left:3px solid {SEV_C[g["severity"]]}">'
                              f'<b>{g["severity"]}</b><span>{esc(first)}</span></td>')
                rows_h += (f"<tr><td class='pbn'><span class='rfpb rule'>RULE</span> <b>{esc(pb['short'])}</b>"
                           f"<div class='sm'>{esc(pb['bodies'])} · {len(a['items'])} item{'s' if len(a['items']) != 1 else ''}</div></td>{cells}</tr>")
            st.markdown(f'<div class="h2">Stakeholder heat map</div><div class="h2sub">Every procurement type and rule in today\'s '
                        f'news, and what it means for each stakeholder: impact rating and the first thing to do</div>'
                        f'<div class="tcard" style="overflow-x:auto"><table class="ptable smx hmx"><thead><tr><th style="width:190px">'
                        f'Procurement / rule</th>{hdr}</tr></thead><tbody>{rows_h}</tbody></table></div>', unsafe_allow_html=True)

        # ---- RFP lifecycle board
        if arche:
            st.markdown('<div class="h2">RFP lifecycle board</div><div class="h2sub">Who does what at each phase, from RFP issue '
                        'to delivery, for each type of procurement in today\'s tenders</div>', unsafe_allow_html=True)
            for i, (k, a) in enumerate(sorted(arche.items(), key=lambda kv: -len(kv[1]["items"]))):
                t = a["t"]
                with st.expander(f"{t['name']}  ·  {len(a['items'])} tender{'s' if len(a['items']) != 1 else ''} in view", expanded=(i == 0)):
                    latest = sorted(a["items"], key=lambda x: x["published"], reverse=True)[:3]
                    st.markdown(f'<div class="what" style="margin-bottom:10px">{esc(t["what"])}</div><div class="sm">Latest: '
                                + " · ".join(f'<a href="{esc(x["link"])}" target="_blank">{esc(x["title"][:80])}</a>' for x in latest)
                                + "</div>", unsafe_allow_html=True)
                    hdr = "".join(f"<th>{ph}</th>" for ph in PHASES)
                    rows_l = ""
                    for role_ in ROLES:
                        g = t["roles"][role_]
                        cells = "".join("<td>" + ("".join(f"<div class='st'>{esc(x)}</div>" for x in g["phases"][ph]) or "<span class='na'>—</span>")
                                        + "</td>" for ph in PHASES)
                        dw = ""
                        if g["deliver"]:
                            dw += f"<div class='sm'><b>Deliver:</b> {esc(' · '.join(g['deliver']))}</div>"
                        if g["watch"]:
                            dw += f"<div class='sm' style='color:#B8241B'><b>Watch:</b> {esc(' · '.join(g['watch']))}</div>"
                        rows_l += (f"<tr><td class='pbn'><b>{ROLE_ICON[role_]} {esc(ROLES[role_][0])}</b> "
                                   f"<span class='sev' style='background:{SEV_C[g['severity']]}'>{g['severity']}</span>"
                                   f"<div class='sm' style='margin-top:6px'>{esc(g['means'])}</div>{dw}</td>{cells}</tr>")
                    st.markdown(f'<div class="tcard" style="overflow-x:auto"><table class="ptable smx"><thead><tr><th style="width:260px">'
                                f'Stakeholder</th>{hdr}</tr></thead><tbody>{rows_l}</tbody></table></div>', unsafe_allow_html=True)

        # ---- impact cards with all-perspective grid
        heading("Impact briefs · all perspectives", f"{len(frame):,} items · tenders and rule-driven items first")
        if frame.empty:
            st.info("Nothing in view. Widen the timing or clear a filter.")
        else:
            frame = frame.assign(_k=frame["id"].map(lambda i: (max(SEV_ORDER[s_] for _, s_ in AP[i].values()))),
                                 _t=frame["type"].eq("RFP / Tender"))
            frame = frame.sort_values(["_t", "_k", "published"], ascending=[False, False, False])
            IP = 12
            pages_n = max(1, -(-len(frame) // IP))
            pg = min(st.session_state.get("pg_intel_all", 1), pages_n)
            cards = []
            for _, r in frame.iloc[(pg - 1) * IP: pg * IP].iterrows():
                cards.append(f'<div class="icard" style="border-left-color:{RED if r["type"] == "RFP / Tender" else "#141414"}">'
                             f'<div class="dline">{r["published"]:%a %d %b %Y · %H:%M} UTC · {esc(str(r["publisher"]))}</div>'
                             f'<a class="tt" href="{esc(r["link"])}" target="_blank">{esc(r["title"])}</a>'
                             f'<div class="sm">{tags(r)} <span style="color:#6B6F76">📍 {esc(", ".join(r["countries"][:3]))}</span></div>'
                             f'{action_box(r)}</div>')
            st.markdown("".join(cards), unsafe_allow_html=True)
            if pages_n > 1:
                c1, c2 = st.columns([5, 1], vertical_alignment="center")
                c1.caption(f"Showing {(pg - 1) * IP + 1}–{min(pg * IP, len(frame))} of {len(frame):,}")
                c2.number_input("Page", 1, pages_n, pg, key="pg_intel_all", label_visibility="collapsed")
            reg_rows = []
            for _, r in frame.iterrows():
                for role_, (vs, sev) in AP[r["id"]].items():
                    for name, g, stg, pb in vs:
                        if "rfp" in g:
                            for ph in PHASES:
                                for a_ in g["role_rfp"]["phases"][ph]:
                                    reg_rows.append({"published_utc": r["published"].tz_convert(None), "headline": r["title"], "link": r["link"],
                                                     "stakeholder": ROLES[role_][0], "source": g["rfp"]["short"], "phase": ph,
                                                     "severity": g["severity"], "action": a_, "owner": "", "due": "", "status": "Open"})
                        else:
                            for a_ in g["actions"]:
                                if a_ and a_ != "-" and (pb or sev != "Low"):
                                    reg_rows.append({"published_utc": r["published"].tz_convert(None), "headline": r["title"], "link": r["link"],
                                                     "stakeholder": ROLES[role_][0], "source": pb["short"] if pb else name, "phase": "",
                                                     "severity": g["severity"], "action": a_, "owner": "", "due": "", "status": "Open"})
            if reg_rows:
                export_slot.download_button("⤓  Action register", pd.DataFrame(reg_rows).to_csv(index=False).encode(),
                                            file_name=f"Sunstripe_Intel_action_register_all_{datetime.now():%Y%m%d}.csv",
                                            mime="text/csv", use_container_width=True)
    else:
        role = viewas                       # perspective comes from the "View as" selector in the filter bar
        rname, rdesc = ROLES[role]
        frame = df

        @st.cache_data(ttl=REFRESH_SEC, show_spinner=False, max_entries=64)
        def analyse(ids: tuple, role: str, _frame):
            rows = []
            for _, r in _frame.iterrows():
                views = perspective({"title": r["title"], "summary": r["summary"], "type": r["type"], "sectors": r["sectors"]}, role)
                rows.append({"id": r["id"], "views": views, "sev": severity_of(views),
                             "pbs": [v[3]["id"] for v in views if v[3]], "reg": any(v[3] for v in views)})
            return rows

        rows = analyse(tuple(frame["id"]), role, frame) if not frame.empty else []
        by_id = {r["id"]: r for r in rows}
        if rows:
            frame = frame.assign(_sev=frame["id"].map(lambda i: SEV_ORDER[by_id[i]["sev"]]),
                                 _reg=frame["id"].map(lambda i: by_id[i]["reg"]))
            frame = frame.sort_values(["_reg", "_sev", "published"], ascending=[False, False, False])
        n_high = sum(r["sev"] == "High" for r in rows)
        n_reg = sum(r["reg"] for r in rows)
        active = {}
        for r in rows:
            for pid in r["pbs"]:
                active[pid] = active.get(pid, 0) + 1
        n_actions = sum(len(v[1]["actions"]) for r in rows for v in r["views"] if r["reg"])
        kpis([(f"{len(rows):,}", "Items analysed", False), (f"{n_high}", f"High impact · {rname}", True),
              (f"{n_reg}", "Regulatory / rule triggers", False), (f"{len(active)}", "Playbooks active", False),
              (f"{n_actions}", "Recommended actions", False)])

        pb_by_id = {pb["id"]: pb for pb in PLAYBOOKS}
        radar = sorted(active.items(), key=lambda kv: -kv[1])[:5]
        left = hbars("Regulatory radar", [(pb_by_id[k]["short"], v, str(v)) for k, v in radar])
        sev_counts = {s: sum(r["sev"] == s for r in rows) for s in ["High", "Medium", "Low"]}
        tot = sum(sev_counts.values()) or 1
        segs = "".join(f'<div style="flex:{v};background:{SEV_COL[k]}">{v if v / tot > .05 else ""}</div>'
                       for k, v in sev_counts.items() if v)
        leg = "".join(f'<span><i style="background:{SEV_COL[k]}"></i>{k}</span>' for k in sev_counts)
        mid = f'<div><h6>Impact on {esc(rname)}</h6><div class="stack">{segs}</div><div class="legend">{leg}</div></div>'
        if role == "engineering":
            stage_n = [(s.split()[0], sum(1 for k in active if pb_by_id[k]["stages"].get(s))) for s in STAGES]
            right = columns_chart("Design stages affected", stage_n, hi=1)
        else:
            tech_n = [(t if t != "Data Center" else "DC", int(frame["sectors"].apply(lambda v, t=t: t in v).sum()) if not frame.empty else 0)
                      for t in ["Solar", "BESS", "Wind", "Data Center"]]
            right = columns_chart("Items by technology", tech_n, hi=0)
        overview(left, mid, right)

        st.markdown(f'<div class="rolecard"><div><div class="kick" style="background:{RED}14;color:{RED}">{esc(rname)} view</div>'
                    f'<h3>How today\'s news changes the work of {"an" if rname[0] in "AEIOU" else "a"} {esc(rname.lower())}</h3><p>{esc(rdesc)}. Guidance comes from '
                    f'curated playbooks written from standard industry practice; always confirm against the source order, '
                    f'standard or notification.</p></div></div>', unsafe_allow_html=True)

        if role == "engineering" and active:
            head = "".join(f"<th>{s}</th>" for s in STAGES)
            body = ""
            for k, n in sorted(active.items(), key=lambda kv: -kv[1]):
                pb = pb_by_id[k]
                cells = "".join("<td>" + ("".join(f"<div class='st'>{esc(x)}</div>" for x in pb["stages"].get(s, [])) or "<span class='na'>—</span>")
                                + "</td>" for s in STAGES)
                body += (f"<tr><td class='pbn'><b>{esc(pb['name'])}</b><div class='sm'>{esc(pb['bodies'])} · {n} item"
                         f"{'s' if n != 1 else ''}</div></td>{cells}</tr>")
            st.markdown(f'<div class="h2">Design-stage action matrix · {esc(BRAND)}</div><div class="h2sub">What changes in each '
                        f'deliverable, from 10% concept to Issued for Construction, for the rules active in today\'s news</div>'
                        f'<div class="tcard"><table class="ptable smx"><thead><tr><th style="width:230px">Rule / playbook</th>{head}'
                        f'</tr></thead><tbody>{body}</tbody></table></div>', unsafe_allow_html=True)

        heading("Impact briefs", f"{len(rows):,} items · rule-driven items first, then by impact and recency")
        if frame.empty:
            st.info("Nothing in view. Widen the timing, change the technology focus or clear a filter.")
        else:
            IP = 12
            pages_n = max(1, -(-len(frame) // IP))
            pg = min(st.session_state.get("pg_intel", 1), pages_n)
            cards = []
            for _, r in frame.iloc[(pg - 1) * IP: pg * IP].iterrows():
                info = by_id[r["id"]]
                blocks = ""
                for name, g, stages, pb in info["views"]:
                    if "rfp" in g:
                        blocks += (f'<div class="blk"><span class="pbb">{esc(g["rfp"]["name"])}</span>'
                                   f'<span class="sev" style="background:{SEV_COL[g["severity"]]}">{g["severity"]}</span>'
                                   f'<div class="what">{esc(g["rfp"]["what"])}</div><div class="imp"><b>What it means:</b> '
                                   f'{esc(g["impact"])}</div>{rfp_strip(g)}</div>')
                        continue
                    badge = (f'<span class="pbb">{esc(name)}</span><span class="bod">{esc(pb["bodies"])}</span>' if pb
                             else f'<span class="pbb gen">{esc(name)}</span>')
                    acts = "".join(f"<li>{esc(a)}</li>" for a in g["actions"] if a and a != "-")
                    stage_html = ""
                    if role == "engineering" and any(stages.get(s) for s in STAGES):
                        stage_html = '<div class="stg">' + "".join(
                            f'<div class="{"on" if stages.get(s) else ""}"><b>{s.split()[0]}</b>'
                            + "".join(f"<span>{esc(x)}</span>" for x in stages.get(s, [])) + "</div>" for s in STAGES) + "</div>"
                    what = f'<div class="what">{esc(pb["what"])}</div>' if pb else ""
                    blocks += (f'<div class="blk">{badge}<span class="sev" style="background:{SEV_COL[g["severity"]]}">{g["severity"]}</span>'
                               f'{what}<div class="imp"><b>Impact:</b> {esc(g["impact"])}</div>'
                               f'{f"<ul class=acts>{acts}</ul>" if acts else ""}{stage_html}</div>')
                sevc = SEV_COL[info["sev"]]
                cards.append(f'<div class="icard" style="border-left-color:{sevc}"><div class="ihead"><div>'
                             f'<div class="dline">{r["published"]:%a %d %b %Y · %H:%M} UTC · {esc(str(r["publisher"]))}</div>'
                             f'<a class="tt" href="{esc(r["link"])}" target="_blank">{esc(r["title"])}</a>'
                             f'<div class="sm">{tags(r)} <span style="color:#6B6F76">📍 {esc(", ".join(r["countries"][:3]))}</span></div>'
                             f'</div><span class="sevbig" style="color:{sevc};border-color:{sevc}">{info["sev"]} impact</span></div>'
                             f'{blocks}</div>')
            st.markdown("".join(cards), unsafe_allow_html=True)
            if pages_n > 1:
                c1, c2 = st.columns([5, 1], vertical_alignment="center")
                c1.caption(f"Showing {(pg - 1) * IP + 1}–{min(pg * IP, len(frame))} of {len(frame):,}")
                c2.number_input("Page", 1, pages_n, pg, key="pg_intel", label_visibility="collapsed")

            # action register export
            reg_rows = []
            for _, r in frame.iterrows():
                for name, g, stages, pb in by_id[r["id"]]["views"]:
                    for a in g["actions"]:
                        if a and a != "-":
                            reg_rows.append({"published_utc": r["published"].tz_localize(None) if r["published"].tzinfo is None
                                             else r["published"].tz_convert(None), "headline": r["title"], "link": r["link"],
                                             "perspective": rname, "playbook": name, "severity": g["severity"], "action": a,
                                             "owner": "", "due": "", "status": "Open"})
            if reg_rows:
                export_slot.download_button("⤓  Action register", pd.DataFrame(reg_rows).to_csv(index=False).encode(),
                                            file_name=f"Sunstripe_Intel_action_register_{role}_{datetime.now():%Y%m%d}.csv",
                                            mime="text/csv", use_container_width=True)

        # ---- optional AI deep-dive
        api_key = _secret("ANTHROPIC_API_KEY")
        st.markdown('<div class="h2">AI deep-dive</div><div class="h2sub">A tailored brief for one item, written for the '
                    f'selected perspective{" and " + esc(BRAND) + "&#39;s design stages" if role == "engineering" else ""}</div>',
                    unsafe_allow_html=True)
        if not api_key:
            st.info("Add `ANTHROPIC_API_KEY` in **Manage app → Settings → Secrets** to enable AI deep-dives. "
                    "The playbook guidance above works without it.")
        elif not frame.empty:
            @st.cache_data(ttl=86400, show_spinner=False)
            def ai_brief(item_id: str, role: str, title: str, summary: str, source: str, when: str, context: str):
                model = _secret("ANTHROPIC_MODEL", "claude-sonnet-5-5")
                firm = (f"The reader works at {BRAND}, an engineering firm delivering design and engineering services at "
                        "10%, 30%, 60%, 90% and IFC (Issued for Construction) stages for utility-scale solar, BESS, wind and "
                        "large-load projects.") if role == "engineering" else f"The reader is a {ROLES[role][0]}."
                prompt = (f"{firm}\n\nNews item ({when}, {source}):\nTitle: {title}\nSummary: {summary}\n\nRelevant playbook context:\n"
                          f"{context}\n\nWrite a concise brief with these headings: What changed; Who is affected; Impact on "
                          f"{ROLES[role][0]}; Actions (now / next 30 days / next 90 days)"
                          + ("; Impact by design stage (10%, 30%, 60%, 90%, IFC)" if role == "engineering" else "")
                          + "; Open questions to verify. Use standard industry engineering practice. Be specific and practical. "
                            "Do not invent docket numbers, dates or thresholds; say what must be confirmed in the source.")
                resp = requests.post("https://api.anthropic.com/v1/messages", timeout=90, headers={
                    "x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                    json={"model": model, "max_tokens": 1400, "messages": [{"role": "user", "content": prompt}]})
                resp.raise_for_status()
                return "".join(b.get("text", "") for b in resp.json().get("content", []))

            opts = list(frame["id"].head(60))
            titles = dict(zip(frame["id"], frame["title"]))
            pick = st.selectbox("Item", opts, format_func=lambda i: titles[i][:120], key="ai_item")
            if st.button("✨  Generate brief", type="primary"):
                r = frame[frame["id"] == pick].iloc[0]
                ctx = "\n".join(f"- {n}: {g['impact']} Actions: {'; '.join(g['actions'])}" for n, g, _, _ in by_id[pick]["views"])
                try:
                    with st.spinner("Writing the brief…"):
                        st.markdown(ai_brief(pick, role, r["title"], r["summary"] or "", str(r["publisher"]),
                                             f"{r['published']:%d %b %Y %H:%M} UTC", ctx))
                except Exception as ex:  # noqa: BLE001
                    st.error(f"AI brief unavailable: {ex}")

        # ---- playbook library
        with st.expander(f"Playbook library: all {len(PLAYBOOKS)} rules and market signals tracked, from the {rname.lower()} view"):
            for pb in PLAYBOOKS:
                if tech != ALL_T and tech not in pb["sectors"]:
                    continue
                g = pb["roles"][role]
                acts = "".join(f"<li>{esc(a)}</li>" for a in g["actions"] if a != "-")
                st.markdown(f'<div class="blk lib"><span class="pbb">{esc(pb["name"])}</span><span class="bod">{esc(pb["bodies"])} · '
                            f'{esc(pb["jurisdiction"])}</span><span class="sev" style="background:{SEV_COL[g["severity"]]}">'
                            f'{g["severity"]}</span><div class="what">{esc(pb["what"])}</div><div class="imp"><b>Impact:</b> '
                            f'{esc(g["impact"])}</div><ul class="acts">{acts}</ul></div>', unsafe_allow_html=True)

elif page == "Analytics":
    _PF = FONT_STACK.replace("'", "")
    MONO = {**SECTOR_COLORS}

    def styled(fig, height=360, **kw):
        fig.update_layout(font=dict(family=_PF, color=INK, size=13), plot_bgcolor="#fff", paper_bgcolor="#fff",
                          margin=dict(l=14, r=14, t=56, b=14),
                          legend=dict(orientation="h", y=-0.15, x=0, title=None, font=dict(color=INK, size=13, family=_PF)),
                          title=dict(font=dict(size=13, color=INK, family=_PF), x=0.01, xanchor="left"),
                          hoverlabel=dict(font=dict(family=_PF, color=INK), bgcolor="#fff"))
        fig.update_xaxes(showgrid=False, linecolor="#C9C6C0", title=None, tickfont=dict(color=INK, size=12.5))
        fig.update_yaxes(gridcolor="#EFEDE9", zeroline=False, title=None, tickfont=dict(color=INK, size=12.5))
        fig.update_layout(height=height, **kw)
        return fig

    def up(t):
        return t.upper()

    if df.empty:
        st.info("No data in the current filter window.")
    else:
        report(df, "Market Analytics")
        kpis([(f"{len(df):,}", "Signals", False), (f"{len(of_type('RFP / Tender')):,}", "RFPs & tenders", True),
              (f"{len(of_type('Policy & Regulation')):,}", "Regulatory moves", False),
              (f"{len(of_type('Deals & Finance')):,}", "Deals", False),
              (f"{df['publisher'].nunique()}", "Publishers", False)])
        st.write("")
        sx = df[["id", "published", "sectors"]].explode("sectors").rename(columns={"sectors": "sector"})
        span = (df["published"].max() - df["published"].min()).total_seconds() / 86400
        sx["t"] = sx["published"].dt.tz_convert(None).dt.floor("D" if span >= 4 else "6h")
        vol = sx.groupby(["t", "sector"]).size().reset_index(name="items")
        fig = px.bar(vol, x="t", y="items", color="sector", color_discrete_map=MONO, title=up("Signal volume by technology"))
        st.plotly_chart(styled(fig, bargap=.25), use_container_width=True)

        c1, c2 = st.columns(2)
        cx = df[["id", "countries"]].explode("countries").rename(columns={"countries": "country"})
        cx = cx[cx["country"] != "Global"].groupby("country").size().reset_index(name="items")
        if not cx.empty:
            fig = px.choropleth(cx, locations="country", locationmode="country names", color="items",
                                color_continuous_scale=["#FDECEA", "#F5A39B", RED, "#7F1010"], title=up("Where the activity is"))
            c1.plotly_chart(styled(fig, 420, coloraxis_showscale=False,
                                   geo=dict(showframe=False, showcoastlines=False, projection_type="natural earth",
                                            landcolor="#F3F4F6", showland=True)), use_container_width=True)
            top = cx.nlargest(12, "items").sort_values("items")
            fig = px.bar(top, x="items", y="country", orientation="h", text="items", title=up("Top markets"),
                         color_discrete_sequence=[INK])
            fig.update_traces(textposition="outside", cliponaxis=False)
            c2.plotly_chart(styled(fig, 420), use_container_width=True)

        c3, c4 = st.columns(2)
        rf = of_type("RFP / Tender")
        if not rf.empty:
            pipe = rf[rf["size_mw"] > 0].assign(sector=lambda d: d["sectors"].str[0])
            if not pipe.empty:
                fig = px.scatter(pipe, x="published", y="size_mw", size="size_mw", color="sector", size_max=40, log_y=True,
                                 color_discrete_map=MONO, hover_name="title", title=up("Tender pipeline · size (MW/MWh) vs date"))
                fig.update_traces(marker=dict(opacity=.85, line=dict(width=1, color="#fff")))
                c3.plotly_chart(styled(fig, 400), use_container_width=True)
        mix = df.groupby("type").size().reset_index(name="items")
        fig = px.pie(mix, names="type", values="items", hole=.65, color="type", color_discrete_map=TYPE_COLORS,
                     title=up("Content mix"))
        fig.update_traces(marker=dict(line=dict(color="#fff", width=2)))
        c4.plotly_chart(styled(fig, 400), use_container_width=True)

        tm = df[["id", "countries", "sectors"]].explode("countries").explode("sectors")
        tm["region"] = tm["countries"].map(lambda c: REGION_OF.get(c, "Global"))
        c5, c6 = st.columns(2)
        tmc = tm.groupby(["region", "countries", "sectors"]).size().reset_index(name="items")
        fig = px.treemap(tmc, path=[px.Constant("World"), "region", "countries", "sectors"], values="items", color="sectors",
                         color_discrete_map={**MONO, "(?)": "#E5E7EB"}, title=up("Activity map · region → market → technology"))
        fig.update_traces(root_color="#F9FAFB")
        c5.plotly_chart(styled(fig, 460, margin=dict(l=6, r=6, t=56, b=6)), use_container_width=True)
        hm = tm.pivot_table(index="sectors", columns="region", values="id", aggfunc="count", fill_value=0)
        fig = px.imshow(hm, text_auto=True, aspect="auto", title=up("Heat map · technology × region"),
                        color_continuous_scale=["#FFFFFF", "#F8C9C4", RED, "#7F1010"])
        c6.plotly_chart(styled(fig, 460, coloraxis_showscale=False), use_container_width=True)

elif page == "Newspaper":
    EDITIONS = {"Global Edition": None, "India Edition": ["South Asia"], "Americas Edition": ["North America", "Latin America"],
                "Europe Edition": ["Europe"], "Asia-Pacific Edition": ["East Asia", "Southeast Asia", "Oceania"],
                "Middle East & Africa Edition": ["Middle East", "Africa", "Central Asia"]}
    PERIODS = {"Last 24 hours": 1, "Last 48 hours": 2, "Last 7 days": 7}
    heading("Build today's edition", "Pick an edition and period. The PDF updates automatically as new stories arrive.")
    e1, e2, e3, e4 = st.columns([1.3, 1, 1, 1.2], vertical_alignment="bottom")
    if country:                                   # the selected country gets its own edition, listed first
        EDITIONS = {f"{country} Edition": ("country", country), **EDITIONS}
    edition = e1.selectbox("Edition", list(EDITIONS),
                           format_func=lambda e: f"{flag(country)}  {e}" if country and e.startswith(country) else e)
    period = e2.selectbox("Covering", list(PERIODS))
    per_section = e3.slider("Max stories per section", 4, 30, 15)
    with_intel = st.toggle(f"Add {role_label(viewas)} intelligence: executive brief, take on every story, regulatory radar, "
                           "design-stage matrix, action register and tender pipeline", value=True, key="with_intel")
    paper_df = df_all[df_all["published"] >= now - pd.Timedelta(days=PERIODS[period])] if not df_all.empty else df_all
    sel = EDITIONS[edition]
    if tech != ALL_T and not paper_df.empty:
        paper_df = paper_df[paper_df["sectors"].apply(lambda v: tech in v)]
    if sel and not paper_df.empty:
        if isinstance(sel, tuple):
            paper_df = paper_df[paper_df["countries"].apply(lambda v: sel[1] in v)]
        else:
            paper_df = paper_df[paper_df["regions"].apply(lambda v: has_any(v, sel) or v == ["Global"])]

    @st.cache_data(ttl=REFRESH_SEC, show_spinner=False)
    def make_pdf(ids: tuple, pool_key: tuple, edition: str, per: int, tz: str, role, _frame, _pool):
        return build_newspaper(_frame, edition=edition, brand=BRAND, max_per_section=per, pool=_pool, tz=tz, role=role)

    if paper_df.empty:
        st.info("No stories for this edition and period yet.")
    else:
        with st.spinner("Typesetting today's edition…"):
            recent = df_all[df_all["published"] >= now - pd.Timedelta(days=30)]
            if tech != ALL_T:
                recent = recent[recent["sectors"].apply(lambda v: tech in v)]
            if sel and isinstance(sel, tuple):
                local = recent[recent["countries"].apply(lambda v: sel[1] in v)]
            elif sel:
                local = recent[recent["regions"].apply(lambda v: has_any(v, sel))]
            else:
                local = recent
            rest = recent[~recent["id"].isin(local["id"])]
            pool = pd.concat([local.head(200).assign(_global=False), rest.head(150).assign(_global=True)],
                             ignore_index=True)
            pdf = make_pdf(tuple(paper_df["id"]), tuple(pool["id"].head(150)),
                           edition + (f" · {tech}" if tech != ALL_T else ""), per_section,
                           tz_for(sel[1] if isinstance(sel, tuple) else None, edition),
                           viewas if with_intel else None, paper_df, pool)
        e4.download_button("⤓  Download today's edition (PDF)", pdf, type="primary", use_container_width=True,
                           file_name=f"{BRAND}_Energy_Daily_{edition.split()[0]}_{datetime.now():%Y-%m-%d}.pdf",
                           mime="application/pdf")
        # on-screen front page preview
        lead = pick_top(paper_df.assign(size_mw=paper_df[["capacity_mw", "capacity_mwh"]].max(axis=1)), 1)
        lr = lead.iloc[0]
        rest = paper_df[paper_df["id"] != lr["id"]]
        cols_html = ""
        for key, label in [("RFP / Tender", "TENDER WATCH"), ("Solar", "SOLAR"), ("BESS", "STORAGE")]:
            sub = rest[rest["type"] == key] if key == "RFP / Tender" else rest[rest["sectors"].apply(lambda v, k=key: k in v)]
            items = "".join(f'<h5><a href="{esc(r.link)}" target="_blank" style="color:#111;text-decoration:none">{esc(r.title)}</a></h5>'
                            f'<p>{esc(trim(r.summary, 170))}</p>' for r in sub.head(3).itertuples())
            cols_html += f'<div><span class="sh">{label}</span>{items or "<p>No stories.</p>"}</div>'
        st.markdown(
            f'<div class="paper"><div class="mt">{BRAND}</div><div class="ms">THE ENERGY DAILY</div>'
            f'<div class="dl"><span>Vol. 1 · {datetime.now():%A, %d %B %Y}</span><span>{edition}</span>'
            f'<span>{len(paper_df)} stories</span></div>'
            f'<div class="lead">{esc(lr["title"])}</div><div class="deck">{esc(trim(lr["summary"], 260))}</div>'
            f'<div class="cols3">{cols_html}</div></div>', unsafe_allow_html=True)
        st.caption("Preview of the front page. The PDF is an A3 broadsheet: every story carries the date and hour it was "
                   "published (IST for India, ET for the Americas, UK time for Europe, otherwise UTC), and every page is "
                   "filled edge to edge; any space left after the edition's stories is topped up with the latest wire stories.")

elif page == "Sources":
    heading("Feed status", f"{sum(s['ok'] for s in statuses)}/{len(statuses)} sources online · last fetch "
                             f"{datetime.fromtimestamp(loaded_at, tz=timezone.utc):%d %b %Y %H:%M} UTC · "
                             f"archive holds {len(df_all):,} de-duplicated items")
    health = pd.DataFrame(statuses).sort_values(["ok", "source"])
    health["status"] = health["ok"].map({True: "● Online", False: "● Unreachable"})
    st.dataframe(health[["status", "source", "kind", "items", "via", "seconds", "error"]], hide_index=True,
                 use_container_width=True, height=560,
                 column_config={"via": "Fetched via", "seconds": st.column_config.NumberColumn("Latency (s)")})
    st.markdown("**Portals without an open feed** (covered through public announcements):")
    for k_, v_ in UNSUPPORTED_DIRECT.items():
        st.markdown(f"- **{k_}** — {v_}")
