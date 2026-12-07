"""SIGNAL N - Neighborhood & community sentiment for the active site.

Three evidence streams, all tied to the site chosen in S:

  1. U.S. Solar Sentiment (solarsentiment.org; Kim, Soderman & Sang, Journal of Computational Social
     Science, 2025): share of positive / negative / neutral solar posts by city and state, 2013-2022.
     The app loads the data from a file in the repo (name containing "solar_sentiment") or, failing
     that, discovers the JSON / CSV files the solarsentiment.org app itself loads.
  2. Trade press about the site's county, nearby towns and state, from Utility Dive,
     Energy-Storage.news, PV Tech and pv magazine USA (Google News RSS per outlet, plus each
     WordPress site's own search feed where available).
  3. A transparent community-risk score from those two, with every article classified as
     support / opposition / neutral (Groq LLM when GROQ_API_KEY is set, keyword rules otherwise).

Keep this file beside app.py.
"""

import html
import json
import math
import os
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote_plus, urljoin
from xml.etree import ElementTree as ET

import pandas as pd
import requests

import signal_geo as sg

try:
    import streamlit as st
    _cache = st.cache_data
except Exception:
    st = None

    def _cache(*a, **k):
        if a and callable(a[0]):
            return a[0]
        return lambda f: f

RED = "#E8392D"
NAVY = "#050714"
GREEN = "#1A7F4B"
GREY = "#8A8F98"

SOLAR_SENTIMENT_URL = "https://solarsentiment.org/"
SOLAR_SENTIMENT_CITIES = "https://solarsentiment.org/2022/cities2022#/2022/cities2022"
STUDY_URL = "https://link.springer.com/article/10.1007/s42001-025-00365-z"
# Published national figures (NC State news release, Feb 2025).
NATIONAL = {
    2016: {"positive": 65.0, "negative": 7.0},
    2022: {"positive": 58.0, "negative": 28.4, "neutral": 13.3},
}
STATE_RANK_NOTE = ("Study-wide, the most positive states were Vermont, Massachusetts, New York, New Mexico and Colorado; "
                   "the most negative were Alabama, Louisiana, Oklahoma, Idaho and North Dakota.")

OUTLETS = {
    "Utility Dive": {"domain": "utilitydive.com", "wp": None},
    "Energy-Storage.news": {"domain": "energy-storage.news", "wp": "https://www.energy-storage.news/"},
    "PV Tech": {"domain": "pv-tech.org", "wp": "https://www.pv-tech.org/"},
    "pv magazine USA": {"domain": "pv-magazine-usa.com", "wp": "https://pv-magazine-usa.com/"},
}
GNEWS = "https://news.google.com/rss/search"

TOPIC = re.compile(r"\b(solar|photovoltaic|pv|battery|batteries|storage|bess|renewable|wind|transmission|substation)\b", re.I)
NEG = [
    r"moratori", r"\bban(s|ned|ning)?\b", r"oppos", r"opponent", r"\bdeni(ed|es|al)\b", r"\breject", r"lawsuit", r"\bsue[sd]?\b",
    r"appeal", r"petition", r"protest", r"backlash", r"pushback", r"push back", r"concern", r"\bfire\b", r"blaze", r"thermal runaway",
    r"setback", r"restrict", r"\bhalt", r"\bblock", r"\bvoted? (down|against)", r"\bcancel", r"\bwithdr[ae]w", r"\bscrap",
    r"not in my backyard", r"nimby", r"farmland loss", r"prime farmland", r"decommission", r"\bfight", r"\bdelay",
]
POS = [
    r"\bapprov", r"greenlight", r"green light", r"green-light", r"\bsupport", r"\bwelcom", r"tax revenue", r"\bpilot payment",
    r"payment in lieu", r"community benefit", r"host agreement", r"\bjobs\b", r"investment", r"\bbreaks ground", r"groundbreaking",
    r"\bpermit(ted| granted| issued)", r"\bclears\b", r"\bunanimous", r"partnership", r"\benergi[sz]ed", r"comes online",
    r"commercial operation", r"\bcompleted?\b", r"\bfinanc(e|ing|ed)\b",
]
RESTRICTION = re.compile(r"moratori|\bban(s|ned)?\b|setback|ordinance|zoning|restrict", re.I)

STANCES = ["Support / approval", "Opposition / restriction", "Neutral / informational"]


# ============================================================
# HELPERS
# ============================================================

def _norm(text):
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _county_label(county, state_code=""):
    county = str(county or "").strip()
    if not county:
        return ""
    if re.search(r"\b(county|parish|borough|census area|municipality)\b", county, re.I):
        return county
    return f"{county} Parish" if state_code == "LA" else f"{county} County"


def _secret(name, default=""):
    try:
        v = str(st.secrets.get(name, "")).strip().strip("\"'") if st else ""
    except Exception:
        v = ""
    return v or os.environ.get(name, "") or default


def _strip_html(text):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(text or "")))).strip()


# ============================================================
# NEARBY PLACES (Census TIGERweb)
# ============================================================

TIGER_PLACES = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/Places_CouSub_ConCity_SubMCD/MapServer"


def nearby_places(site, radius_mi=25):
    """Incorporated places and CDPs within radius_mi of the site (name, state, lat, lon, distance)."""
    lat0, lon0 = site["centroid"]
    out = {}
    for layer in (4, 5):
        try:
            feats, _ = sg.query_layer(f"{TIGER_PLACES}/{layer}", site["bbox"], radius_mi,
                                      out_fields="BASENAME,NAME,STATE,INTPTLAT,INTPTLON,CENTLAT,CENTLON,FUNCSTAT",
                                      max_records=500, extra={"maxAllowableOffset": 0.01})
        except Exception:
            feats = []
        for f in feats:
            a = f["attributes"]
            try:
                lat = float(str(a.get("INTPTLAT") or a.get("CENTLAT")).replace("+", ""))
                lon = float(str(a.get("INTPTLON") or a.get("CENTLON")).replace("+", ""))
            except (TypeError, ValueError):
                continue
            name = a.get("BASENAME") or a.get("NAME")
            st_code = _state_from_fips(a.get("STATE"))
            d = _hav_mi(lat0, lon0, lat, lon)
            if name and d <= radius_mi:
                key = (_norm(name), st_code)
                if key not in out or d < out[key]["distance_mi"]:
                    out[key] = {"name": name, "state": st_code, "lat": lat, "lon": lon, "distance_mi": round(d, 1),
                                "kind": "City / town" if layer == 4 else "Census place"}
    return sorted(out.values(), key=lambda p: p["distance_mi"])


def _state_from_fips(fips):
    try:
        from signal_interconnection import STATE_FIPS
        return STATE_FIPS.get(str(fips).zfill(2), "")
    except Exception:
        return ""


def _hav_mi(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 3958.8 * math.asin(math.sqrt(a))


# ============================================================
# U.S. SOLAR SENTIMENT (solarsentiment.org)
# ============================================================

_COLS = {
    "city": ["city", "municipality", "place", "placename", "cityname", "name", "town", "geoname", "namelsad"],
    "state": ["state", "stateabbr", "stusps", "stateabbreviation", "st", "statecode", "statename"],
    "year": ["year", "yr"],
    "positive": ["positive", "pos", "positivepct", "pctpositive", "positiveshare", "positiveratio", "positive_pct", "percentpositive"],
    "negative": ["negative", "neg", "negativepct", "pctnegative", "negativeshare", "negativeratio", "negative_pct", "percentnegative"],
    "neutral": ["neutral", "neu", "neutralpct", "pctneutral", "neutralshare", "neutralratio"],
    "score": ["sentiment", "score", "sentimentscore", "netsentiment", "avgsentiment", "meansentiment", "sentimentindex"],
    "count": ["count", "n", "tweets", "ntweets", "numtweets", "posts", "total", "tweetcount"],
    "lat": ["lat", "latitude", "y", "intptlat"],
    "lon": ["lon", "lng", "long", "longitude", "x", "intptlon"],
}


def _pick(cols, names):
    lookup = {_norm(c): c for c in cols}
    for n in names:
        if _norm(n) in lookup:
            return lookup[_norm(n)]
    for n in names:
        for k, c in lookup.items():
            if len(_norm(n)) >= 5 and _norm(n) in k:
                return c
    return None


def normalise_sentiment(df, source):
    """Map any city / state sentiment table to: city, state, year, positive, negative, neutral, score, count, lat, lon."""
    cols = list(df.columns)
    m = {k: _pick(cols, v) for k, v in _COLS.items()}
    if not (m["positive"] or m["negative"] or m["score"]):
        raise ValueError("no sentiment columns")
    out = pd.DataFrame(index=df.index)
    for k, c in m.items():
        out[k] = df[c] if c else None
    for k in ["positive", "negative", "neutral", "score", "count", "lat", "lon", "year"]:
        out[k] = pd.to_numeric(out[k], errors="coerce")
    for k in ["positive", "negative", "neutral"]:
        if out[k].notna().any() and out[k].max() <= 1.0:
            out[k] = out[k] * 100
    if out["city"].isna().all() and m["state"] is None:
        raise ValueError("no geography columns")
    out["city"] = out["city"].fillna("").astype(str).str.replace(r",\s*[A-Z]{2}$", "", regex=True).str.strip()
    st_raw = out["state"].fillna("").astype(str).str.strip()
    out["state"] = [s if len(s) == 2 else sg.STATE_CODES.get(s.lower(), s) for s in st_raw]
    if out["state"].isin(["None", "nan", ""]).all():
        # "City, ST" in one column
        both = df[m["city"]].fillna("").astype(str).str.extract(r",\s*([A-Z]{2})$")[0] if m["city"] else None
        if both is not None:
            out["state"] = both
    out = out.dropna(how="all", subset=["positive", "negative", "score"])
    out.attrs["source"] = source
    return out.reset_index(drop=True)


def _json_tables(obj, path=""):
    """Yield (path, DataFrame) for every list-of-records or GeoJSON found in a JSON document."""
    if isinstance(obj, dict) and obj.get("type") == "FeatureCollection":
        rows = []
        for f in obj.get("features", []):
            props = dict(f.get("properties") or {})
            geom = f.get("geometry") or {}
            if geom.get("type") == "Point":
                props.setdefault("lon", geom["coordinates"][0])
                props.setdefault("lat", geom["coordinates"][1])
            rows.append(props)
        if rows:
            yield path, pd.DataFrame(rows)
        return
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        yield path, pd.json_normalize(obj)
        return
    if isinstance(obj, dict):
        # dict keyed by city / state -> record
        vals = list(obj.values())
        if vals and all(isinstance(v, dict) for v in vals[:20]) and len(vals) > 5:
            df = pd.DataFrame(vals)
            df.insert(0, "name", list(obj.keys()))
            yield path, df
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                yield from _json_tables(v, f"{path}/{k}")


def discover_solarsentiment(max_files=25):
    """Find the data files the solarsentiment.org app loads and return the city/state table(s)."""
    hdrs = {**sg.HEADERS, "Accept": "*/*"}
    r = requests.get(SOLAR_SENTIMENT_URL, headers=hdrs, timeout=20)
    r.raise_for_status()
    page = r.text
    scripts = [urljoin(SOLAR_SENTIMENT_URL, s) for s in re.findall(r'<script[^>]+src="([^"]+)"', page)]
    candidates = set()
    for path in ["asset-manifest.json", "manifest.json"]:
        candidates.add(urljoin(SOLAR_SENTIMENT_URL, path))
    pat = re.compile(r'["\'`]((?:https?://[^"\'`\s]+|/?[A-Za-z0-9_\-./]+)\.(?:json|csv|geojson|topojson)(?:\?[^"\'`\s]*)?)["\'`]')
    for s in scripts[:8]:
        try:
            js = requests.get(s, headers=hdrs, timeout=30).text
        except Exception:
            continue
        for hit in pat.findall(js):
            if "node_modules" in hit or hit.endswith("package.json"):
                continue
            candidates.add(hit if hit.startswith("http") else urljoin(SOLAR_SENTIMENT_URL, hit.lstrip("./")))
        # chunk files referenced by the bundle
        for chunk in re.findall(r'static/js/[A-Za-z0-9_.\-]+\.chunk\.js', js)[:10]:
            try:
                cjs = requests.get(urljoin(SOLAR_SENTIMENT_URL, chunk), headers=hdrs, timeout=30).text
                for hit in pat.findall(cjs):
                    candidates.add(hit if hit.startswith("http") else urljoin(SOLAR_SENTIMENT_URL, hit.lstrip("./")))
            except Exception:
                pass
    tables, tried = [], []
    ordered = sorted(candidates, key=lambda u: (0 if re.search(r"cit|state|sentiment|2022|data", u, re.I) else 1, u))
    for url in ordered[:max_files]:
        tried.append(url)
        try:
            resp = requests.get(url, headers=hdrs, timeout=30)
            if resp.status_code != 200:
                continue
            if url.split("?")[0].endswith(".csv"):
                import io
                tables.append(normalise_sentiment(pd.read_csv(io.StringIO(resp.text)), f"solarsentiment.org ({url.rsplit('/', 1)[-1]})"))
                continue
            for p, df in _json_tables(resp.json()):
                try:
                    t = normalise_sentiment(df, f"solarsentiment.org ({url.rsplit('/', 1)[-1]}{p})")
                    if len(t) >= 5:
                        tables.append(t)
                except Exception:
                    pass
        except Exception:
            continue
    if not tables:
        raise RuntimeError(f"No sentiment table found in {len(tried)} data file(s) referenced by solarsentiment.org.")
    return tables


def repository_sentiment_files(root=None):
    root = Path(root or Path(__file__).resolve().parent)
    return sorted([p for p in root.iterdir() if p.suffix.lower() in (".csv", ".xlsx", ".json")
                   and ("solar_sentiment" in p.name.lower() or "solarsentiment" in p.name.lower())])


def read_sentiment_file(name, content):
    import io
    low = name.lower()
    if low.endswith(".json"):
        tables = [normalise_sentiment(df, name) for _, df in _json_tables(json.loads(content))]
        return pd.concat(tables, ignore_index=True)
    raw = pd.read_excel(io.BytesIO(content)) if low.endswith((".xlsx", ".xls")) else pd.read_csv(io.BytesIO(content))
    return normalise_sentiment(raw, name)


def split_levels(table):
    """Separate city rows from state rows."""
    t = table.copy()
    city_like = t["city"].notna() & ~t["city"].isin(["None", "nan", ""])
    is_state_name = t["city"].str.lower().isin([n.lower() for n in sg.STATE_NAMES.values()]) | (t["city"].str.len() == 2)
    cities = t[city_like & ~is_state_name]
    states = t[~city_like | is_state_name].copy()
    if not states.empty:
        states["state"] = [s if isinstance(s, str) and len(s) == 2 else
                           sg.STATE_CODES.get(str(c).lower(), c if len(str(c)) == 2 else s)
                           for s, c in zip(states["state"], states["city"])]
    return cities, states


def site_sentiment(table, places, state_code, centroid=None):
    """Sentiment for nearby places and the state. Matches on coordinates when present, else on name + state."""
    cities, states = split_levels(table)
    latest = None
    if cities["year"].notna().any():
        latest = int(cities["year"].max())
    cur = cities[cities["year"] == latest] if latest else cities
    rows = []
    has_xy = cur["lat"].notna().any() and cur["lon"].notna().any()
    keyed = {(_norm(c), s): r for c, s, r in zip(cur["city"], cur["state"], cur.to_dict("records"))}
    for p in places:
        rec = keyed.get((_norm(p["name"]), p["state"])) or keyed.get((_norm(p["name"]), None))
        if rec:
            rows.append(dict(rec, distance_mi=p["distance_mi"], lat=p["lat"], lon=p["lon"], match="Name"))
    if has_xy and len(rows) < 3 and (places or centroid):
        lat0, lon0 = centroid if centroid else (places[0]["lat"], places[0]["lon"])
        cur2 = cur.dropna(subset=["lat", "lon"]).copy()
        cur2["distance_mi"] = [_hav_mi(lat0, lon0, a, b) for a, b in zip(cur2["lat"], cur2["lon"])]
        for rec in cur2[cur2["distance_mi"] <= 60].sort_values("distance_mi").head(10).to_dict("records"):
            if not any(_norm(r["city"]) == _norm(rec["city"]) for r in rows):
                rows.append(dict(rec, match="Nearest"))
    rows.sort(key=lambda r: r["distance_mi"])
    st_rows = states[states["state"] == state_code] if not states.empty else states
    if st_rows.empty and not cities.empty:
        st_rows = cities[cities["state"] == state_code]
        state_avg = None if st_rows.empty else {
            k: (round(float(st_rows[k].mean()), 1) if st_rows[k].notna().any() else None)
            for k in ["positive", "negative", "neutral", "score"]}
        if state_avg:
            state_avg["basis"] = f"Average of {st_rows['city'].nunique()} cities in the dataset"
    else:
        last = st_rows.sort_values("year").iloc[-1] if not st_rows.empty else None
        state_avg = None if last is None else {k: (None if pd.isna(last[k]) else round(float(last[k]), 1))
                                               for k in ["positive", "negative", "neutral", "score"]}
        if state_avg:
            state_avg["basis"] = "State row in the dataset"
    trend = None
    if rows and cities["year"].nunique() > 1:
        key = _norm(rows[0]["city"])
        trend = cities[(cities["city"].map(_norm) == key) & (cities["state"] == rows[0]["state"])].sort_values("year")
    return {"places": rows[:12], "state": state_avg, "year": latest, "trend": trend}


# ============================================================
# NEWS (Utility Dive, Energy-Storage.news, PV Tech, pv magazine USA)
# ============================================================

def _parse_rss(text, outlet, via):
    items = []
    try:
        root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except ET.ParseError:
        return items
    for it in root.iter("item"):
        title = _strip_html(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        desc = _strip_html(it.findtext("description"))
        src = it.find("source")
        source_name = src.text.strip() if src is not None and src.text else outlet
        title = re.sub(rf"\s+-\s+{re.escape(source_name)}$", "", title)
        try:
            when = parsedate_to_datetime(it.findtext("pubDate") or "")
            when = when.astimezone(timezone.utc).replace(tzinfo=None)
        except Exception:
            when = None
        items.append({"outlet": outlet, "title": title, "summary": desc[:600], "url": link, "date": when, "via": via})
    return items


def google_news(outlet, domain, query):
    q = f"site:{domain} {query}"
    r = requests.get(GNEWS, params={"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"}, headers=sg.HEADERS, timeout=20)
    r.raise_for_status()
    return _parse_rss(r.text, outlet, "Google News")


def wordpress_search(outlet, base, query):
    r = requests.get(base, params={"s": query, "feed": "rss2"}, headers=sg.HEADERS, timeout=20)
    if r.status_code != 200 or "<rss" not in r.text[:500]:
        return []
    return _parse_rss(r.text, outlet, f"{outlet} search")


def build_queries(county, state_name, places):
    local_names = [county] + [p["name"] for p in places[:4]]
    local = " OR ".join(f'"{n}"' for n in local_names if n)
    return {
        "local": f'({local}) (solar OR battery OR storage OR renewable)',
        "state": f'"{state_name}" (solar OR battery OR "energy storage") (county OR moratorium OR zoning OR ordinance OR opposition OR approved OR residents)',
    }


def fetch_news(county, state_name, places, outlets, extra_web=False):
    """Articles for the site's county / towns (local) and state, de-duplicated."""
    qs = build_queries(county, state_name, places)
    items, errors = [], []
    for outlet in outlets:
        meta = OUTLETS[outlet]
        for scope, q in qs.items():
            try:
                for a in google_news(outlet, meta["domain"], q):
                    a["query_scope"] = scope
                    items.append(a)
            except Exception as exc:
                errors.append(f"{outlet} (Google News, {scope}): {str(exc)[:80]}")
        if meta["wp"]:
            for scope, q in [("local", f"{county} {state_name}"), ("state", f"{state_name} solar")]:
                try:
                    for a in wordpress_search(outlet, meta["wp"], q):
                        a["query_scope"] = scope
                        items.append(a)
                except Exception as exc:
                    errors.append(f"{outlet} (site search): {str(exc)[:80]}")
    if extra_web:
        try:
            r = requests.get(GNEWS, params={"q": qs["local"], "hl": "en-US", "gl": "US", "ceid": "US:en"},
                             headers=sg.HEADERS, timeout=20)
            for a in _parse_rss(r.text, "Local & regional news", "Google News"):
                a["query_scope"] = "local"
                items.append(a)
        except Exception as exc:
            errors.append(f"Local news: {str(exc)[:80]}")
    seen, uniq = set(), []
    for a in sorted(items, key=lambda x: x["date"] or datetime(1900, 1, 1), reverse=True):
        key = re.sub(r"[^a-z0-9]", "", a["title"].lower())[:80]
        if key and key not in seen:
            seen.add(key)
            uniq.append(a)
    return uniq, errors


def locality(article, county, places, state_name, state_code):
    text = f"{article['title']} {article['summary']}"
    base = re.sub(r"\s+(County|Parish|Borough)$", "", county, flags=re.I)
    if base and re.search(rf"\b{re.escape(base)}\s+(County|Parish|Borough)\b", text, re.I):
        return "County"
    for p in places[:8]:
        if len(p["name"]) >= 4 and re.search(rf"\b{re.escape(p['name'])}\b", text):
            return "Nearby town"
    if (state_name and re.search(rf"\b{re.escape(state_name)}\b", text, re.I)) or \
            (state_code and re.search(rf"\b{state_code}\b", text)):
        return "State"
    return "National / other"


def classify_keywords(article):
    text = f"{article['title']}. {article['summary']}".lower()
    neg = sum(1 for p in NEG if re.search(p, text))
    pos = sum(1 for p in POS if re.search(p, text))
    if neg > pos:
        stance = "Opposition / restriction"
    elif pos > neg:
        stance = "Support / approval"
    else:
        stance = "Neutral / informational"
    cues = []
    for p in (NEG if neg > pos else POS):
        hit = re.search(p + r"\w*", text)
        if hit and hit.group(0).strip() not in cues:
            cues.append(hit.group(0).strip())
    cues = cues[:3]
    return stance, ("Keywords: " + ", ".join(cues)) if cues else "No stance keywords"


def classify_llm(articles, county, state_name):
    """Classify community stance with Groq. Returns list of (stance, reason) or raises."""
    key = _secret("GROQ_API_KEY")
    if not key:
        raise RuntimeError("no GROQ_API_KEY")
    model = _secret("GROQ_MODEL", "openai/gpt-oss-20b")
    lines = [f"{i}. {a['title']} | {a['summary'][:280]}" for i, a in enumerate(articles)]
    prompt = (
        f"You assess local community and government sentiment toward solar, battery storage and other energy projects "
        f"near {county}, {state_name}. For each numbered article, return its stance toward such projects: "
        f"'support' (approvals, permits granted, community benefits, local welcome), 'opposition' (moratoria, bans, "
        f"denials, lawsuits, resident opposition, restrictive ordinances, safety fears) or 'neutral' (market, corporate or "
        f"technical news). Reply with JSON only: {{\"items\":[{{\"i\":0,\"stance\":\"support|opposition|neutral\",\"reason\":\"<12 words\"}}]}}\n\n"
        + "\n".join(lines))
    r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                      json={"model": model, "temperature": 0, "max_completion_tokens": 3000,
                            "response_format": {"type": "json_object"},
                            "messages": [{"role": "user", "content": prompt}]}, timeout=(5, 40))
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    data = json.loads(re.search(r"\{.*\}", content, re.S).group(0))
    mapping = {"support": STANCES[0], "opposition": STANCES[1], "neutral": STANCES[2]}
    out = [None] * len(articles)
    for it in data.get("items", []):
        i = int(it.get("i", -1))
        if 0 <= i < len(articles):
            out[i] = (mapping.get(str(it.get("stance", "")).lower(), STANCES[2]), "AI: " + str(it.get("reason", ""))[:120])
    return out


def classify_articles(articles, county, state_name, use_ai=True):
    method = "Keyword rules"
    ai = None
    if use_ai and articles:
        try:
            ai = []
            for i in range(0, len(articles), 30):
                ai += classify_llm(articles[i:i + 30], county, state_name)
            method = "Groq AI (keyword rules where AI gave no answer)"
        except Exception:
            ai = None
    for i, a in enumerate(articles):
        if ai and ai[i]:
            a["stance"], a["reason"] = ai[i]
        else:
            a["stance"], a["reason"] = classify_keywords(a)
        a["restriction"] = bool(RESTRICTION.search(f"{a['title']} {a['summary']}")) and a["stance"] == STANCES[1]
    return method


# ============================================================
# SCORE
# ============================================================

def community_score(articles, sentiment):
    """0-100, higher = more community / permitting risk. Every adjustment is listed."""
    score = 50.0
    parts = []
    local = [a for a in articles if a["locality"] in ("County", "Nearby town")]
    state = [a for a in articles if a["locality"] == "State"]
    lo = sum(1 for a in local if a["stance"] == STANCES[1])
    ls = sum(1 for a in local if a["stance"] == STANCES[0])
    so = sum(1 for a in state if a["stance"] == STANCES[1])
    ss = sum(1 for a in state if a["stance"] == STANCES[0])
    if lo:
        v = min(36, 12 * lo); score += v; parts.append((f"{lo} local opposition / restriction article(s)", +v))
    if ls:
        v = min(24, 8 * ls); score -= v; parts.append((f"{ls} local support / approval article(s)", -v))
    if so:
        v = min(15, 5 * so); score += v; parts.append((f"{so} state-level opposition / restriction article(s)", +v))
    if ss:
        v = min(9, 3 * ss); score -= v; parts.append((f"{ss} state-level support / approval article(s)", -v))
    ref = None
    if sentiment and sentiment.get("places"):
        p = sentiment["places"][0]
        ref = p.get("negative")
        label = f"Solar Sentiment negative share, {p['city']} ({p.get('year') and int(p['year']) or 'latest'})"
    elif sentiment and sentiment.get("state") and sentiment["state"].get("negative") is not None:
        ref = sentiment["state"]["negative"]
        label = "Solar Sentiment negative share, state"
    if ref is not None and not pd.isna(ref):
        v = max(-15, min(15, (float(ref) - NATIONAL[2022]["negative"]) * 0.8))
        score += v
        parts.append((f"{label}: {float(ref):.1f}% vs national {NATIONAL[2022]['negative']}%", round(v, 1)))
    score = max(0, min(100, score))
    label = "Elevated" if score > 60 else "Moderate" if score >= 40 else "Low"
    return {"score": round(score), "label": label, "parts": parts, "local_articles": len(local)}


# ============================================================
# REPORT SECTION
# ============================================================

def report_section(res):
    sc = res["score"]
    sent = res.get("sentiment") or {}
    paras = [
        f"Community risk score: {sc['score']}/100 ({sc['label']}; higher means more expected local opposition or permitting friction). "
        f"Based on {len(res['articles'])} trade-press articles ({sc['local_articles']} about {res['county']} or nearby towns) from "
        f"{', '.join(res['outlets'])}, classified by {res['method'].lower()}"
        + (", and U.S. Solar Sentiment city / state data." if sent else "."),
        "Score adjustments: " + ("; ".join(f"{t} ({v:+g})" for t, v in sc["parts"]) if sc["parts"] else "none - no local evidence found, neutral 50."),
        f"National context (Kim, Soderman & Sang 2025): positive solar posts fell from {NATIONAL[2016]['positive']}% in 2016 to "
        f"{NATIONAL[2022]['positive']}% in 2022 while negative posts rose from {NATIONAL[2016]['negative']}% to {NATIONAL[2022]['negative']}%. "
        + STATE_RANK_NOTE,
        "Screening only. Confirm with county commission and planning board agendas, local press and conversations with "
        "landowners and officials before relying on this view.",
    ]
    tables = []
    if sent and sent.get("places"):
        tables.append({"title": "Solar sentiment in nearby towns", "sheet": "N - Solar Sentiment",
                       "columns": ["Town", "State", "Distance (mi)", "Year", "Positive %", "Negative %", "Neutral %", "Posts"],
                       "rows": [[p["city"], p["state"], round(p["distance_mi"], 1), p.get("year"), _r(p.get("positive")),
                                 _r(p.get("negative")), _r(p.get("neutral")), _r(p.get("count"), 0)] for p in sent["places"]]})
    if sent and sent.get("state"):
        s = sent["state"]
        tables.append({"title": "State solar sentiment", "sheet": "N - State Sentiment", "columns": ["Metric", "Value"],
                       "rows": [["Positive %", s.get("positive")], ["Negative %", s.get("negative")],
                                ["Neutral %", s.get("neutral")], ["Basis", s.get("basis")]]})
    tables.append({"title": "News coverage", "sheet": "N - News (summary)",
                   "columns": ["Date", "Outlet", "Scope", "Stance", "Headline"],
                   "rows": [[a["date"].strftime("%Y-%m-%d") if a["date"] else "", a["outlet"], a["locality"], a["stance"],
                             a["title"]] for a in res["articles"]
                            if a["locality"] != "National / other"] or [["", "", "", "", "No local or state coverage found"]]})
    tables.append({"title": "News coverage (all, with links)", "sheet": "N - News", "pdf": False,
                   "columns": ["Date", "Outlet", "Scope", "Stance", "Headline", "Reason", "Link"],
                   "rows": [[a["date"].strftime("%Y-%m-%d") if a["date"] else "", a["outlet"], a["locality"], a["stance"],
                             a["title"], a["reason"], a["url"]] for a in res["articles"]]})
    tables.append({"title": "Community score breakdown", "sheet": "N - Score", "columns": ["Factor", "Points"],
                   "rows": [["Starting point", 50]] + [[t, v] for t, v in sc["parts"]] + [["Score", sc["score"]]]})
    return {"title": "N - Neighborhood & Community Sentiment", "paragraphs": paras, "tables": tables}


def _r(v, n=1):
    try:
        return None if v is None or pd.isna(v) else round(float(v), n)
    except (TypeError, ValueError):
        return v


# ============================================================
# STREAMLIT UI
# ============================================================

@_cache(ttl=24 * 3600, show_spinner=False)
def _cached_places(geom_json, bbox, centroid, radius):
    return nearby_places({"geometry": json.loads(geom_json), "bbox": tuple(bbox), "centroid": tuple(centroid)}, radius)


@_cache(ttl=7 * 24 * 3600, show_spinner=False)
def _cached_discover():
    return discover_solarsentiment()


@_cache(ttl=24 * 3600, show_spinner=False)
def _cached_repo_sentiment(path, mtime):
    p = Path(path)
    return read_sentiment_file(p.name, p.read_bytes())


@_cache(ttl=6 * 3600, show_spinner=False)
def _cached_news(county, state_name, places_key, outlets, extra_web):
    places = [{"name": n} for n in places_key]
    return fetch_news(county, state_name, places, list(outlets), extra_web)


def _sentiment_table(upload):
    """Repository file > uploaded file > live discovery from solarsentiment.org."""
    if upload is not None:
        return read_sentiment_file(upload.name, upload.getvalue()), f"Uploaded file {upload.name}"
    files = repository_sentiment_files()
    if files:
        p = files[-1]
        return _cached_repo_sentiment(str(p), p.stat().st_mtime), f"Repository file {p.name}"
    tables = _cached_discover()
    return pd.concat(tables, ignore_index=True), tables[0].attrs.get("source", "solarsentiment.org")


def _map(site, places, sent_places, articles_by_place):
    import folium
    lat, lon = site["centroid"]
    m = folium.Map(location=[lat, lon], zoom_start=10, tiles=sg.LIGHT_TILES, attr=sg.LIGHT_ATTR, control_scale=True)
    folium.GeoJson({"type": "Feature", "geometry": site["geometry"], "properties": {}},
                   style_function=lambda _: {"color": RED, "weight": 3, "fillColor": RED, "fillOpacity": 0.25},
                   tooltip=site["name"]).add_to(m)
    by_name = {_norm(p["city"]): p for p in sent_places}
    for p in places[:25]:
        sp = by_name.get(_norm(p["name"]))
        news = articles_by_place.get(_norm(p["name"]), [])
        if sp and sp.get("positive") is not None and not pd.isna(sp.get("positive")):
            neg = sp.get("negative") or 0
            color = GREEN if neg < 20 else "#E0A100" if neg < NATIONAL[2022]["negative"] + 5 else RED
            radius = 9
            tip = f"{p['name']}: {sp['positive']:.0f}% positive / {neg:.0f}% negative solar posts"
        else:
            color, radius, tip = GREY, 5, f"{p['name']}: no solar sentiment data"
        if news:
            tip += f" · {len(news)} news article(s)"
            radius += 2
        folium.CircleMarker([p["lat"], p["lon"]], radius=radius, color="#FFFFFF", weight=1, fill=True, fill_color=color,
                            fill_opacity=0.9, tooltip=f"{tip} · {p['distance_mi']} mi").add_to(m)
    legend = ('<div style="position:absolute;bottom:20px;right:10px;z-index:9999;background:#fff;border:1px solid #E7E0DB;'
              'border-radius:8px;padding:8px 10px;font:12px Arial;color:#171923;line-height:1.6"><b>Solar sentiment</b><br>'
              f'<span style="color:{GREEN}">&#9679;</span> negative under 20%<br>'
              f'<span style="color:#E0A100">&#9679;</span> near national ({NATIONAL[2022]["negative"]}%)<br>'
              f'<span style="color:{RED}">&#9679;</span> above national<br><span style="color:{GREY}">&#9679;</span> no data</div>')
    m.get_root().html.add_child(folium.Element(legend))
    return m


def _article_card(a):
    color = {STANCES[0]: GREEN, STANCES[1]: RED}.get(a["stance"], GREY)
    date = a["date"].strftime("%b %d, %Y") if a["date"] else ""
    return (f'<div style="border:1px solid #E7E0DB;border-left:4px solid {color};border-radius:8px;padding:9px 12px;'
            f'margin:0 0 8px;background:#FFFFFF;color:#171923">'
            f'<div style="font-size:11px;color:#6B6F76;margin-bottom:3px">{html.escape(a["outlet"])} · {date} · '
            f'<b>{html.escape(a["locality"])}</b> · <span style="color:{color};font-weight:700">{html.escape(a["stance"])}</span></div>'
            f'<a href="{html.escape(a["url"])}" target="_blank" style="color:#050714;font-weight:700;text-decoration:none">'
            f'{html.escape(a["title"])}</a>'
            f'<div style="font-size:12px;color:#4A4F57;margin-top:3px">{html.escape(a["reason"])}</div></div>')


def render_signal_n(site, dd):
    import plotly.graph_objects as go
    from streamlit_folium import st_folium

    import signal_site_ui as ui

    st.markdown('<div class="section-title">Community sentiment around this site</div>', unsafe_allow_html=True)
    if not site:
        return
    loc = (dd or {}).get("location") or {}
    state_code = loc.get("state_code") or ""
    state_name = loc.get("state") or sg.STATE_NAMES.get(state_code, "")
    county = _county_label(loc.get("county"), state_code)
    if not (county and state_name):
        st.info("Run **site due diligence** in S first; this tab needs the site's county and state.")
        return

    c1, c2, c3 = st.columns([1.6, 1, 1])
    with c1:
        outlets = st.multiselect("News sources", list(OUTLETS), default=list(OUTLETS), key="signal_n_outlets")
    with c2:
        years = st.selectbox("Articles from", [1, 2, 3, 5], index=2, format_func=lambda y: f"Last {y} years", key="signal_n_years")
    with c3:
        extra = st.toggle("Also search local newspapers", value=False, key="signal_n_extra",
                          help="Adds a Google News search across all outlets for the county and nearby towns.")
        use_ai = st.toggle("AI stance classification", value=bool(_secret("GROQ_API_KEY")), key="signal_n_ai",
                           help="Uses Groq (GROQ_API_KEY) to read each headline; keyword rules otherwise.")
    with st.expander("Solar Sentiment data source (solarsentiment.org)"):
        st.markdown(f"[Open the U.S. Solar Sentiment city map]({SOLAR_SENTIMENT_CITIES}) · [Study]({STUDY_URL})")
        st.caption("The tab loads city / state sentiment automatically from a repo file named like `solar_sentiment_2022.csv`, "
                   "or from the data files the solarsentiment.org app loads. You can also upload an export here.")
        upload = st.file_uploader("Solar Sentiment export (CSV, Excel or JSON)", type=["csv", "xlsx", "json"], key="signal_n_upload")

    run = st.button("Analyse community sentiment", type="primary", key="signal_n_run")
    res = st.session_state.get("signal_n_result")
    stale = not res or res.get("geom") != site["geometry"]
    if run or stale:
        with st.spinner(f"Finding towns near the site and news about {county}, {state_name}…"):
            places = _cached_places(json.dumps(site["geometry"]), list(site["bbox"]), list(site["centroid"]), 25)
            articles, news_errors = _cached_news(county, state_name, tuple(p["name"] for p in places[:4]),
                                                 tuple(outlets), extra)
        cutoff = datetime.utcnow() - timedelta(days=365 * years)
        articles = [dict(a) for a in articles if (a["date"] is None or a["date"] >= cutoff)]
        articles = [a for a in articles if TOPIC.search(f"{a['title']} {a['summary']}")]
        for a in articles:
            a["locality"] = locality(a, county, places, state_name, state_code)
        articles = [a for a in articles if a["locality"] != "National / other" or a["query_scope"] == "local"]
        articles.sort(key=lambda a: (["County", "Nearby town", "State", "National / other"].index(a["locality"]),
                                     -(a["date"].timestamp() if a["date"] else 0)))
        articles = articles[:60]
        with st.spinner("Classifying articles…"):
            method = classify_articles(articles, county, state_name, use_ai)
        sentiment, sent_source, sent_err = None, "", ""
        try:
            with st.spinner("Loading U.S. Solar Sentiment data…"):
                table, sent_source = _sentiment_table(upload)
                sentiment = site_sentiment(table, places, state_code, site["centroid"])
        except Exception as exc:
            sent_err = str(exc)[:200]
        score = community_score(articles, sentiment)
        res = {"geom": site["geometry"], "places": places, "articles": articles, "news_errors": news_errors,
               "method": method, "sentiment": sentiment, "sent_source": sent_source, "sent_err": sent_err,
               "score": score, "county": county, "state": state_name, "outlets": outlets}
        st.session_state["signal_n_result"] = res
        try:
            ui.set_extra_section("N", report_section(res))
        except Exception:
            pass

    sc, sent, articles = res["score"], res["sentiment"], res["articles"]

    # ---------- headline ----------
    color = RED if sc["label"] == "Elevated" else "#E0A100" if sc["label"] == "Moderate" else GREEN
    local_opp = sum(1 for a in articles if a["locality"] in ("County", "Nearby town") and a["stance"] == STANCES[1])
    local_sup = sum(1 for a in articles if a["locality"] in ("County", "Nearby town") and a["stance"] == STANCES[0])
    restr = sum(1 for a in articles if a["restriction"])
    st.markdown(
        f'<div style="display:flex;gap:16px;align-items:center;border:1px solid #E7E0DB;border-radius:12px;padding:14px 18px;'
        f'background:#FFFDFA;margin:6px 0 12px;color:#171923"><div style="font-size:40px;font-weight:800;color:{color}">'
        f'{sc["score"]}</div><div><div style="font-size:11px;font-weight:800;letter-spacing:1.2px;color:{color}">'
        f'COMMUNITY RISK · {sc["label"].upper()}</div><div style="font-size:13px">{res["county"]}, {res["state"]} · '
        f'0 = welcoming, 100 = strong opposition · starts at 50 and moves only on evidence below</div></div></div>',
        unsafe_allow_html=True)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Local articles", sc["local_articles"])
    k2.metric("Local opposition", local_opp)
    k3.metric("Local support", local_sup)
    nearest = (sent or {}).get("places", [None])[0] if sent and sent.get("places") else None
    k4.metric("Nearest town negative share", f"{nearest['negative']:.0f}%" if nearest and nearest.get("negative") is not None
              and not pd.isna(nearest.get("negative")) else "No data",
              f"{nearest['city']}, {(nearest.get('negative') or 0) - NATIONAL[2022]['negative']:+.0f} pts vs US" if nearest and
              nearest.get("negative") is not None and not pd.isna(nearest.get("negative")) else None, delta_color="inverse")
    if restr:
        st.warning(f"{restr} article(s) mention a moratorium, ban, setback or restrictive ordinance. Check whether it applies "
                   f"to {res['county']} before committing to the site.")

    # ---------- map ----------
    by_place = {}
    for a in articles:
        for p in res["places"][:15]:
            if p["name"] in f"{a['title']} {a['summary']}":
                by_place.setdefault(_norm(p["name"]), []).append(a)
    st_folium(_map(site, res["places"], (sent or {}).get("places", []), by_place), height=440, use_container_width=True,
              key="signal_n_map", returned_objects=[])

    t1, t2, t3 = st.tabs(["News coverage", "Solar Sentiment (solarsentiment.org)", "How the score works"])
    with t1:
        if not articles:
            st.info(f"No articles about {res['county']} or {res['state']} were found in the selected sources and period. "
                    "No coverage is usually a good sign, but check county commission agendas directly.")
        else:
            counts = pd.DataFrame(articles).groupby(["locality", "stance"]).size().unstack(fill_value=0)
            fig = go.Figure()
            for stance, colr in [(STANCES[0], GREEN), (STANCES[2], "#C9C2BC"), (STANCES[1], RED)]:
                if stance in counts.columns:
                    fig.add_trace(go.Bar(y=counts.index, x=counts[stance], name=stance, orientation="h", marker_color=colr))
            fig.update_layout(barmode="stack", height=90 + 45 * len(counts), margin=dict(l=10, r=10, t=30, b=10),
                              paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF", font=dict(color="#171923"),
                              legend=dict(orientation="h", y=1.15, x=0))
            st.plotly_chart(fig, use_container_width=True)
            f1, f2 = st.columns([1, 1])
            with f1:
                scope = st.multiselect("Scope", ["County", "Nearby town", "State", "National / other"],
                                       default=["County", "Nearby town", "State"], key="signal_n_scope")
            with f2:
                stances = st.multiselect("Stance", STANCES, default=STANCES, key="signal_n_stance")
            shown = [a for a in articles if a["locality"] in scope and a["stance"] in stances]
            st.markdown("".join(_article_card(a) for a in shown[:40]) or "No articles match the filters.", unsafe_allow_html=True)
            st.caption(f"Stance by {res['method'].lower()}. Sources: {', '.join(res['outlets'])} via Google News and the outlets' own search.")
        for e in res["news_errors"][:4]:
            st.caption(f"Note: {e}")
    with t2:
        if sent:
            st.caption(f"Source: {res['sent_source']} · U.S. Solar Sentiment, Kim, Soderman & Sang (2025)")
            if sent["places"]:
                fig = go.Figure()
                names = [f"{p['city']} ({p['distance_mi']:.0f} mi)" for p in sent["places"]]
                for k, colr, lab in [("positive", GREEN, "Positive"), ("neutral", "#C9C2BC", "Neutral"), ("negative", RED, "Negative")]:
                    fig.add_trace(go.Bar(y=names, x=[p.get(k) for p in sent["places"]], name=lab, orientation="h", marker_color=colr))
                fig.add_vline(x=NATIONAL[2022]["positive"], line_dash="dot", line_color=NAVY,
                              annotation_text=f"US positive {NATIONAL[2022]['positive']}%")
                fig.update_layout(barmode="stack", height=110 + 34 * len(names), margin=dict(l=10, r=10, t=40, b=10),
                                  paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF", font=dict(color="#171923"),
                                  xaxis=dict(title="% of solar posts"), legend=dict(orientation="h", y=1.12, x=0),
                                  yaxis=dict(autorange="reversed"))
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("No town within 25 miles of the site is in the Solar Sentiment city data (it covers places with "
                        "enough geotagged posts, mostly larger towns).")
            if sent.get("state"):
                s = sent["state"]
                st.markdown(f"**{res['state']}:** {s.get('positive')}% positive, {s.get('negative')}% negative "
                            f"({s.get('basis')}). US 2022: {NATIONAL[2022]['positive']}% positive, {NATIONAL[2022]['negative']}% negative.")
            if sent.get("trend") is not None and len(sent["trend"]) > 1:
                tr = sent["trend"]
                fig = go.Figure()
                fig.add_trace(go.Scatter(x=tr["year"], y=tr["positive"], name="Positive", line=dict(color=GREEN, width=3)))
                fig.add_trace(go.Scatter(x=tr["year"], y=tr["negative"], name="Negative", line=dict(color=RED, width=3)))
                fig.update_layout(title=f"{sent['places'][0]['city']} over time", height=300, paper_bgcolor="#FFFFFF",
                                  plot_bgcolor="#FBF9F7", font=dict(color="#171923"), yaxis=dict(title="% of posts"))
                st.plotly_chart(fig, use_container_width=True)
        else:
            st.warning("City-level Solar Sentiment data could not be loaded"
                       + (f" ({res['sent_err']})." if res.get("sent_err") else ".")
                       + " The solarsentiment.org app does not offer a download, so add an export to the repo as "
                         "`solar_sentiment_2022.csv` (columns: city, state, year, positive, negative, neutral) or upload it above.")
            st.link_button("Open the solarsentiment.org city map", SOLAR_SENTIMENT_CITIES)
        st.caption(f"National context: positive solar posts fell from {NATIONAL[2016]['positive']}% (2016) to "
                   f"{NATIONAL[2022]['positive']}% (2022); negative rose from {NATIONAL[2016]['negative']}% to "
                   f"{NATIONAL[2022]['negative']}%. {STATE_RANK_NOTE} Posts are geotagged social-media posts, so small rural "
                   "communities are thinly covered.")
    with t3:
        rows = [{"Factor": "Starting point (no evidence)", "Points": 50}] + \
               [{"Factor": t, "Points": v} for t, v in sc["parts"]] + [{"Factor": "Community risk score", "Points": sc["score"]}]
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        st.caption("Local opposition +12 each (max +36), local support −8 each (max −24), state opposition +5 each (max +15), "
                   "state support −3 each (max −9), Solar Sentiment negative share vs the 2022 US average × 0.8 (±15). "
                   "Under 40 = Low, 40–60 = Moderate, above 60 = Elevated.")
    st.caption("Added to the site report and Excel workbook (rebuild the exports in **S** to include it).")
