"""SIGNAL G - Grid & nodal intelligence for the active site.

Built from Sunstripe's ERCOT Nodal Intelligence app and linked to the site chosen in S:

  1. Substations and transmission lines within 10-25 miles of the site (HIFLD + OpenStreetMap),
     ranked as possible points of interconnection (POI).
  2. Nearby pricing nodes resolved for the site's market:
       ERCOT  - substation -> resource node / load zone / hub, using the ERCOT Settlement Points
                file in the repo (Settlement_Points_*.csv) when present, else name matching.
       Others - PJM, MISO, SPP, CAISO, NYISO, ISO-NE through gridstatus (PJM needs PJM_API_KEY).
  3. "Run LMP analysis": day-ahead hourly prices for the node and its hub, price statistics,
     basis to hub, negative-price exposure, a 2 / 4 / 6-hour BESS charge / discharge strategy and
     a comparison of energy arbitrage against ancillary services (regulation, reserves).
  4. A G section for the Sunstripe report and Excel workbook.

ERCOT prices come straight from ERCOT's public MIS reports (no API key):
  NP4-190-CD DAM Settlement Point Prices      (report type 12331)
  NP4-188-CD DAM Clearing Prices for Capacity (report type 12329)

Keep this file beside app.py.
"""

import io
import html
import json
import math
import os
import re
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests

import signal_geo as sg

try:
    import streamlit as st
    _cache = st.cache_data
except Exception:  # lets the module import for offline tests
    st = None

    def _cache(*a, **k):
        if a and callable(a[0]):
            return a[0]
        return lambda f: f

RED = "#E8392D"
NAVY = "#050714"
GREEN = "#1A7F4B"
BLUE = "#2F5DA8"
GOLD = "#B8860B"

MAX_MATCH_SUBS = 800
RANK_RADII = [5, 10, 20, 25, 50, 75, 100, 150, 200]
MARKETS = ["ERCOT", "PJM", "MISO", "SPP", "CAISO", "NYISO", "ISO-NE"]
GRIDSTATUS_CLASS = {"ERCOT": "Ercot", "CAISO": "CAISO", "MISO": "MISO", "PJM": "PJM",
                    "SPP": "SPP", "NYISO": "NYISO", "ISO-NE": "ISONE"}

# Market that prices a state's nodes. States missing here have no organised market.
MARKET_FOR_STATE = {
    "TX": "ERCOT", "CA": "CAISO", "NY": "NYISO",
    "ME": "ISO-NE", "NH": "ISO-NE", "VT": "ISO-NE", "MA": "ISO-NE", "RI": "ISO-NE", "CT": "ISO-NE",
    "PA": "PJM", "NJ": "PJM", "MD": "PJM", "DE": "PJM", "DC": "PJM", "VA": "PJM", "WV": "PJM", "OH": "PJM",
    "IL": "PJM", "IN": "MISO", "MI": "MISO", "KY": "PJM", "MN": "MISO", "WI": "MISO", "IA": "MISO",
    "MO": "MISO", "AR": "MISO", "LA": "MISO", "MS": "MISO", "ND": "MISO", "SD": "SPP", "MT": "MISO",
    "KS": "SPP", "OK": "SPP", "NE": "SPP", "NM": "SPP",
}
# Southeast / non-RTO states: no public nodal LMP; a nearby market is offered as a proxy.
NON_RTO = {
    "GA": ("MISO", "MS.HUB", "Georgia is Southern Company territory (no RTO), so there is no public nodal LMP. "
                             "Storage value is set by Georgia Power IRP / all-source RFP contracts. MISO's Mississippi hub is shown as a market proxy."),
    "AL": ("MISO", "MS.HUB", "Alabama is Southern Company / TVA territory (no RTO), so there is no public nodal LMP. "
                             "Storage value comes from utility contracts and RFPs. MISO's Mississippi hub is shown as a market proxy."),
    "NC": ("PJM", "DOMINION HUB", "Most of North Carolina is Duke Energy territory (no RTO); only the northeast corner is PJM. "
                                  "Duke storage value comes from Carolinas Resource Plan procurements. PJM's Dominion hub is shown as a proxy."),
    "SC": ("PJM", "DOMINION HUB", "South Carolina utilities (Duke, Dominion SC, Santee Cooper) are not in an RTO, so there is no public nodal LMP. "
                                  "PJM's Dominion hub is shown as a proxy."),
    "FL": ("MISO", "LOUISIANA.HUB", "Florida utilities are not in an RTO. A MISO South hub is shown as a proxy."),
    "TN": ("MISO", "MS.HUB", "Tennessee is TVA territory (no RTO). A MISO South hub is shown as a proxy."),
}
NON_RTO_WEST = ("CAISO", "TH_SP15_GEN-APND", "This state is served by a vertically integrated Western utility (no RTO day-ahead "
                "market). Many Western utilities trade in CAISO's real-time market (WEIM); CAISO SP15 is shown as a proxy.")

HUBS = {
    "ERCOT": ["HB_NORTH", "HB_SOUTH", "HB_WEST", "HB_HOUSTON", "HB_PAN", "HB_HUBAVG", "HB_BUSAVG"],
    "PJM": ["WESTERN HUB", "DOMINION HUB", "AEP-DAYTON HUB", "N ILLINOIS HUB", "EASTERN HUB", "NEW JERSEY HUB",
            "OHIO HUB", "CHICAGO HUB", "WEST INT HUB", "AEP GEN HUB", "ATSI GEN HUB", "CHICAGO GEN HUB"],
    "MISO": ["ARKANSAS.HUB", "ILLINOIS.HUB", "INDIANA.HUB", "LOUISIANA.HUB", "MICHIGAN.HUB", "MINN.HUB",
             "MS.HUB", "TEXAS.HUB"],
    "SPP": ["SPPNORTH_HUB", "SPPSOUTH_HUB"],
    "CAISO": ["TH_NP15_GEN-APND", "TH_SP15_GEN-APND", "TH_ZP26_GEN-APND"],
    "NYISO": ["CAPITL", "CENTRL", "DUNWOD", "GENESE", "HUD VL", "LONGIL", "MHK VL", "MILLWD", "N.Y.C.", "NORTH", "WEST"],
    "ISO-NE": [".H.INTERNAL_HUB", ".Z.MAINE", ".Z.NEWHAMPSHIRE", ".Z.VERMONT", ".Z.CONNECTICUT",
               ".Z.RHODEISLAND", ".Z.SEMASS", ".Z.WCMASS", ".Z.NEMASSBOST"],
}
ERCOT_ZONE_HUB = {"LZ_NORTH": "HB_NORTH", "LZ_RAYBN": "HB_NORTH", "LZ_SOUTH": "HB_SOUTH", "LZ_CPS": "HB_SOUTH",
                  "LZ_AEN": "HB_SOUTH", "LZ_LCRA": "HB_SOUTH", "LZ_HOUSTON": "HB_HOUSTON", "LZ_WEST": "HB_WEST"}

# Ancillary products, market depth and duration notes (qualitative, from market rules).
AS_PRODUCTS = {
    "ERCOT": {
        "REGUP": ("Regulation Up", "Shallow - a few hundred MW procured each hour; prices fall fast as storage enters", 1),
        "REGDN": ("Regulation Down", "Shallow - a few hundred MW procured each hour; prices fall fast as storage enters", 1),
        "RRS": ("Responsive Reserve (RRS)", "Medium - largest reserve product; heavily contested by batteries", 1),
        "ECRS": ("ERCOT Contingency Reserve (ECRS)", "Medium - newer product; storage must sustain the award (check current duration rule)", 1),
        "NSPIN": ("Non-Spinning Reserve", "Medium - storage must sustain the award for several hours (check current duration rule)", 4),
    },
}
AS_QUALITATIVE = {
    "PJM": "PJM: Regulation (RegA / RegD), Synchronized and Non-Synchronized Reserve, plus capacity (RPM / BRA) "
           "for accredited storage. Capacity is usually the largest single revenue for 4-hour storage in PJM.",
    "MISO": "MISO: Regulation, Spinning, Supplemental and Short-Term Reserve, plus the Planning Resource Auction (capacity).",
    "SPP": "SPP: Regulation Up / Down, Spinning and Supplemental Reserve; capacity is bilateral (resource adequacy requirement).",
    "CAISO": "CAISO: Regulation Up / Down, Spinning and Non-Spinning Reserve; resource adequacy contracts usually dominate storage revenue.",
    "NYISO": "NYISO: Regulation, 10-min and 30-min reserves, plus ICAP capacity auctions.",
    "ISO-NE": "ISO-NE: Regulation, reserves (TMSR / TMNSR / TMOR) and the Forward Capacity Market.",
}

ERCOT_DOC_LIST = "https://www.ercot.com/misapp/servlets/IceDocListJsonWS"
ERCOT_DOWNLOAD = "https://www.ercot.com/misdownload/servlets/mirDownload"
ERCOT_DAM_SPP_RTID = 12331
ERCOT_DAM_AS_RTID = 12329
ERCOT_PUBLIC_API = "https://data.ercot.com/api/public-reports/np4-190-cd/dam_stlmnt_pnt_prices"

OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
NAME_NOISE = r"\b(SUBSTATION|SWITCHING|SWITCHYARD|STATION|ELECTRIC|POWER|TRANS|SUB|SS|SW|TAP|KV|THE|OF|AND|CO|INC|LLC|ENERGY|PLANT|SOLAR|WIND|POINT)\b"


# ============================================================
# SMALL HELPERS
# ============================================================

def _hav_mi(lat1, lon1, lat2, lon2):
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _tokens(name):
    clean = re.sub(r"[^A-Z0-9 ]", " ", str(name or "").upper())
    clean = re.sub(NAME_NOISE, " ", clean)
    clean = re.sub(r"\b\d+\b", " ", clean)
    return [t for t in clean.split() if len(t) >= 3]


def _loc_tokens(loc):
    """Tokens from a pricing-node name such as 'AMIL.BALDWIN1', 'BRAUNIG_AVR1' or 'DOMINION HUB'."""
    parts = re.split(r"[^A-Z0-9]+", str(loc).upper())
    out = set()
    for p in parts:
        alpha = re.sub(r"\d+$", "", p)
        if len(alpha) >= 3:
            out.add(alpha)
    return out


def _match_score(sub_tokens, node_tokens, sub_kv=None, node_kvs=()):
    score = 0
    for ot in sub_tokens:
        for et in node_tokens:
            if ot == et:
                score += 20
            elif len(ot) >= 5 and ot in et:
                score += 12
            elif len(et) >= 5 and et in ot:
                score += 10
            elif len(ot) >= 5 and ot[:5] == et[:5]:
                score += 8
    if score and sub_kv:
        for kv in node_kvs:
            try:
                if abs(float(kv) - float(sub_kv)) < 10:
                    score += 15
                    break
            except (TypeError, ValueError):
                pass
    return score


def _confidence(score):
    return "High" if score >= 30 else "Medium" if score >= 15 else "Low"


def _secret(name):
    try:
        v = str(st.secrets.get(name, "")).strip().strip("\"'") if st else ""
    except Exception:
        v = ""
    return v or os.environ.get(name, "")


# ============================================================
# GRID ASSETS AROUND THE SITE (HIFLD + OSM)
# ============================================================

def grid_assets(site, radius_mi):
    """Substations and transmission lines within radius_mi of the site boundary (HIFLD)."""
    subs, lines, errors = [], [], []
    try:
        feats, _ = sg.query_layer(sg.LAYERS["substations"]["url"], site["bbox"], radius_mi,
                                  where="TYPE = 'SUBSTATION'",
                                  out_fields="NAME,CITY,STATE,COUNTY,STATUS,LINES,MAX_VOLT,MIN_VOLT", max_records=2000)
        for f in feats:
            a = f["attributes"]
            lon, lat = f["geometry"]["parts"][0][0]
            d = sg.distance_to_site_mi(site, [[(lon, lat)]]) or 0
            if d <= radius_mi:
                subs.append({"name": sg._attr(a, "NAME", default="Unnamed substation"), "lat": lat, "lon": lon,
                             "max_kv": sg._num(sg._attr(a, "MAX_VOLT")), "min_kv": sg._num(sg._attr(a, "MIN_VOLT")),
                             "lines": sg._attr(a, "LINES", default=""), "status": sg._attr(a, "STATUS", default=""),
                             "county": sg._attr(a, "COUNTY", default=""), "operator": "",
                             "distance_mi": round(d, 2), "source": "HIFLD"})
    except Exception as exc:
        errors.append(f"HIFLD substations: {str(exc)[:120]}")
    try:
        extra = {"maxAllowableOffset": 0.0005} if radius_mi > 10 else None
        feats, _ = sg.query_layer(sg.LAYERS["transmission"]["url"], site["bbox"], radius_mi,
                                  out_fields="ID,VOLTAGE,VOLT_CLASS,OWNER,STATUS,SUB_1,SUB_2", max_records=3000, extra=extra)
        for f in feats:
            a = f["attributes"]
            d = sg.distance_to_site_mi(site, f["geometry"]["parts"]) or 0
            kv = sg._num(sg._attr(a, "VOLTAGE"))
            if d <= radius_mi:
                lines.append({"id": sg._attr(a, "ID", default=""), "voltage_kv": kv if kv and kv > 0 else None,
                              "volt_class": sg._attr(a, "VOLT_CLASS", default=""), "owner": sg._attr(a, "OWNER", default="Not recorded"),
                              "status": sg._attr(a, "STATUS", default=""), "sub_1": sg._attr(a, "SUB_1", default=""),
                              "sub_2": sg._attr(a, "SUB_2", default=""), "distance_mi": round(d, 2),
                              "paths": f["geometry"]["parts"]})
    except Exception as exc:
        errors.append(f"HIFLD transmission: {str(exc)[:120]}")
    subs.sort(key=lambda s: s["distance_mi"])
    lines.sort(key=lambda l: l["distance_mi"])
    return subs, lines, errors


def osm_substations(lat, lon, radius_mi):
    """OpenStreetMap power=substation within radius (adds names and operators HIFLD often lacks)."""
    radius_m = int(radius_mi * 1609.34)
    query = f"""[out:json][timeout:25];
(node["power"="substation"](around:{radius_m},{lat},{lon});
 way["power"="substation"](around:{radius_m},{lat},{lon});
 relation["power"="substation"](around:{radius_m},{lat},{lon}););
out center tags;"""
    last = ""
    for mirror in OVERPASS_MIRRORS:
        try:
            r = requests.post(mirror, data={"data": query}, timeout=(10, 40), headers=sg.HEADERS)
            if r.status_code >= 500:
                last = f"{r.status_code} on {mirror.split('/')[2]}"
                continue
            r.raise_for_status()
            out = []
            for el in r.json().get("elements", []):
                elat = el.get("lat") or (el.get("center") or {}).get("lat")
                elon = el.get("lon") or (el.get("center") or {}).get("lon")
                if not elat or not elon:
                    continue
                tags = el.get("tags", {})
                kv = None
                vals = []
                for part in re.split(r"[;,]", str(tags.get("voltage", ""))):
                    try:
                        v = float(part.strip())
                        vals.append(v / 1000 if v > 1000 else v)
                    except ValueError:
                        pass
                kv = max(vals) if vals else None  # "12470;138000" is a 138 kV substation
                if tags.get("substation") in ("minor_distribution",) and not tags.get("name"):
                    continue
                out.append({"name": tags.get("name", ""), "lat": elat, "lon": elon, "max_kv": kv, "min_kv": None,
                            "operator": tags.get("operator", ""), "lines": "", "status": "", "county": "",
                            "distance_mi": round(_hav_mi(lat, lon, elat, elon), 2), "source": "OpenStreetMap"})
            return out, ""
        except Exception as exc:
            last = f"{mirror.split('/')[2]}: {str(exc)[:60]}"
    return [], f"OpenStreetMap substations unavailable ({last})"


def merge_substations(hifld, osm):
    """One list: HIFLD records, enriched with OSM names/operators within 0.4 mi; unmatched named OSM records added."""
    merged = [dict(s) for s in hifld]
    cell = lambda la, lo: (int(la * 40), int(lo * 40))  # ~1.7-mile cells
    grid = {}
    for s in merged:
        grid.setdefault(cell(s["lat"], s["lon"]), []).append(s)
    for o in osm:
        cx, cy = cell(o["lat"], o["lon"])
        near = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for s in grid.get((cx + dx, cy + dy), []):
                    if _hav_mi(s["lat"], s["lon"], o["lat"], o["lon"]) <= 0.4:
                        near = s
                        break
                if near:
                    break
            if near:
                break
        if near:
            if o["name"] and (not near["name"] or str(near["name"]).upper().startswith(("UNKNOWN", "UNNAMED", "TAP"))):
                near["name"] = o["name"]
            if o["name"] and o["name"].upper() != str(near["name"]).upper():
                near["alt_name"] = o["name"]
            near["operator"] = near.get("operator") or o["operator"]
            near["max_kv"] = near["max_kv"] or o["max_kv"]
            near["source"] = "HIFLD + OSM"
        elif o["name"]:
            merged.append(dict(o))
    merged.sort(key=lambda s: s["distance_mi"])
    return merged


def hifld_substations_radius(lat, lon, radius_mi, include_unknown=False, max_total=6000):
    """HIFLD substations within radius_mi of a point (paged; 60 kV+ unless include_unknown)."""
    url = sg.LAYERS["substations"]["url"].rstrip("/") + "/query"
    dlat = radius_mi / 69.0
    dlon = radius_mi / (69.0 * max(math.cos(math.radians(lat)), 0.1))
    where = "TYPE = 'SUBSTATION' AND (MAX_VOLT >= 60" + (" OR MAX_VOLT < 0 OR MAX_VOLT IS NULL)" if include_unknown else ")")
    base = {"where": where, "geometryType": "esriGeometryEnvelope", "inSR": 4326, "outSR": 4326,
            "geometry": json.dumps({"xmin": lon - dlon, "ymin": lat - dlat, "xmax": lon + dlon, "ymax": lat + dlat,
                                    "spatialReference": {"wkid": 4326}}),
            "spatialRel": "esriSpatialRelIntersects", "returnGeometry": "true",
            "outFields": "NAME,CITY,COUNTY,STATUS,LINES,MAX_VOLT,MIN_VOLT", "f": "json"}
    out, offset = [], 0
    while offset < max_total:
        r = requests.post(url, data={**base, "resultOffset": offset, "resultRecordCount": 2000}, headers=sg.HEADERS, timeout=60)
        r.raise_for_status()
        body = r.json()
        if "error" in body:
            if offset == 0:  # paging not supported: one plain request
                r = requests.post(url, data=base, headers=sg.HEADERS, timeout=60)
                body = r.json()
                if "error" in body:
                    raise RuntimeError(str(body["error"].get("message"))[:160])
            else:
                break
        feats = body.get("features") or []
        for f in feats:
            a, g = f.get("attributes") or {}, f.get("geometry") or {}
            if g.get("x") is None:
                continue
            d = _hav_mi(lat, lon, g["y"], g["x"])
            if d <= radius_mi:
                out.append({"name": sg._attr(a, "NAME", default="Unnamed substation"), "lat": g["y"], "lon": g["x"],
                            "max_kv": sg._num(sg._attr(a, "MAX_VOLT")), "min_kv": sg._num(sg._attr(a, "MIN_VOLT")),
                            "lines": sg._attr(a, "LINES", default=""), "status": sg._attr(a, "STATUS", default=""),
                            "county": sg._attr(a, "COUNTY", default=""), "operator": "", "distance_mi": round(d, 2),
                            "source": "HIFLD"})
        if not body.get("exceededTransferLimit") and len(feats) < 2000:
            break
        offset += len(feats) or 2000
    out.sort(key=lambda x: x["distance_mi"])
    return out


def poi_candidates(subs, lines, limit=10):
    """Rank substations and lines as possible POIs: higher voltage and shorter gen-tie score higher."""
    rows = []
    for s in subs:
        kv = s.get("max_kv") or 0
        if kv and kv < 60:
            continue
        score = (kv or 69) / max(s["distance_mi"], 0.25)
        rows.append({"Type": "Substation", "Name": s["name"] or "Unnamed", "kV": kv or None,
                     "Distance (mi)": s["distance_mi"], "Owner / operator": s.get("operator") or "",
                     "How to connect": "Bay / breaker addition at existing substation",
                     "_score": score * 1.25, "lat": s["lat"], "lon": s["lon"]})
    seen = set()
    for l in lines:
        kv = l.get("voltage_kv") or 0
        if kv and kv < 60:
            continue
        key = (round(kv or 0), l["sub_1"], l["sub_2"])
        if key in seen:
            continue
        seen.add(key)
        score = (kv or 69) / max(l["distance_mi"], 0.25)
        ends = " - ".join(x for x in [l["sub_1"], l["sub_2"]] if x and x != "NOT AVAILABLE")
        rows.append({"Type": "Line", "Name": f"{int(kv) if kv else '?'} kV line" + (f" ({ends})" if ends else ""),
                     "kV": kv or None, "Distance (mi)": l["distance_mi"], "Owner / operator": l["owner"],
                     "How to connect": "Line tap with new switching station (ring bus)",
                     "_score": score, "lat": None, "lon": None})
    rows.sort(key=lambda r: -r["_score"])
    return rows[:limit]


# ============================================================
# ERCOT SETTLEMENT POINT REGISTRY + MIS PRICES
# ============================================================

def settlement_points_file(root=None):
    root = Path(root or Path(__file__).resolve().parent)
    for pat in ["Settlement_Points*.csv", "settlement_points*.csv", "*Settlement*Point*.csv"]:
        hits = sorted(root.glob(pat))
        if hits:
            return hits[-1]
    return None


def load_settlement_points(path):
    df = pd.read_csv(path, dtype=str).fillna("")
    df.columns = [c.strip() for c in df.columns]
    df = df.rename(columns={"ELECTRICAL_BUS": "Bus", "NODE_NAME": "Node", "PSSE_BUS_NAME": "PSSE Name",
                            "VOLTAGE_LEVEL": "kV", "SUBSTATION": "Substation", "SETTLEMENT_LOAD_ZONE": "Zone",
                            "RESOURCE_NODE": "Resource Node", "HUB_BUS_NAME": "Hub Bus", "HUB": "Hub",
                            "PSSE_BUS_NUMBER": "PSSE #"})
    for c in ["Bus", "PSSE Name", "kV", "Substation", "Zone", "Resource Node", "Hub"]:
        if c not in df.columns:
            df[c] = ""
    return df


def _token_index(recs, key="tokens"):
    """token -> records, plus 5-letter prefix -> records, so matching scales to thousands of substations."""
    idx = {}
    for r in recs:
        for t in r[key]:
            idx.setdefault(t, []).append(r)
            if len(t) >= 5:
                idx.setdefault("~" + t[:5], []).append(r)
    return idx


def _candidates(idx, toks):
    seen, out = set(), []
    for t in toks:
        for k in (t, "~" + t[:5] if len(t) >= 5 else None):
            for r in idx.get(k, []) if k else []:
                if id(r) not in seen:
                    seen.add(id(r))
                    out.append(r)
    return out


def ercot_index(sp):
    recs = []
    for sub, grp in sp.groupby("Substation"):
        toks = set()
        for pn in grp["PSSE Name"].unique():
            clean = re.sub(r"[^A-Z]", "", pn.upper().split("_")[0])[:12]
            if len(clean) >= 3:
                toks.add(clean)
        sc = re.sub(r"[^A-Z]", "", sub.upper())
        if len(sc) >= 3:
            toks.add(sc)
        recs.append({"substation": sub, "tokens": toks, "kvs": [k for k in grp["kV"].unique() if k],
                     "zone": next((z for z in grp["Zone"] if z), ""),
                     "hub": next((h for h in grp["Hub"] if h), ""),
                     "rns": sorted({r for r in grp["Resource Node"] if r})})
    return recs


def ercot_zone_guess(lat, lon):
    """Approximate ERCOT load zone from location (used only when no Settlement Points file is present)."""
    if lon < -100.0:
        return "LZ_WEST"
    if 29.2 <= lat <= 30.6 and -96.3 <= lon <= -94.6:
        return "LZ_HOUSTON"
    if lat < 30.4:
        return "LZ_SOUTH"
    return "LZ_NORTH"


def ercot_hub_for(zone, lat=None, lon=None):
    if lat is not None and lat > 34.3 and lon is not None and lon < -100.0:
        return "HB_PAN"
    return ERCOT_ZONE_HUB.get(zone, "HB_NORTH")


def _mis_docs(rtid, want_csv=True):
    r = requests.get(ERCOT_DOC_LIST, params={"reportTypeId": rtid, "_": int(time.time() * 1000)},
                     headers=sg.HEADERS, timeout=30)
    r.raise_for_status()
    docs = ((r.json().get("ListDocsByRptTypeRes") or {}).get("DocumentList")) or []
    alldocs, out = [], []
    for d in docs:
        doc = d.get("Document", d)
        name = f"{doc.get('ConstructedName', '')} {doc.get('FriendlyName', '')}".lower()
        rec = {"id": str(doc.get("DocID")), "name": str(doc.get("ConstructedName", "")),
               "published": str(doc.get("PublishDate", ""))}
        alldocs.append(rec)
        if not want_csv or "csv" in name:
            out.append(rec)
    out = out or [d for d in alldocs if "xml" not in d["name"].lower()]
    out.sort(key=lambda d: d["published"], reverse=True)
    return out


def _read_mis_csv(content):
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            inner = next(n for n in z.namelist() if n.lower().endswith(".csv"))
            return pd.read_csv(z.open(inner))
    except zipfile.BadZipFile:
        return pd.read_csv(io.BytesIO(content))


def _ercot_hour_index(df):
    he = df["HourEnding"].astype(str).str.extract(r"(\d+)")[0].astype(int)
    day = pd.to_datetime(df["DeliveryDate"], errors="coerce")
    return day + pd.to_timedelta(he - 1, unit="h"), he


@_cache(ttl=24 * 3600, show_spinner=False, max_entries=120)
def _ercot_day(rtid, doc_id):
    r = requests.get(ERCOT_DOWNLOAD, params={"doclookupId": doc_id}, headers=sg.HEADERS, timeout=60)
    r.raise_for_status()
    raw = _read_mis_csv(r.content)
    raw.columns = [c.strip() for c in raw.columns]
    if "DSTFlag" in raw.columns:
        raw = raw[raw["DSTFlag"].astype(str).str.upper() != "Y"]
    ts, he = _ercot_hour_index(raw)
    if rtid == ERCOT_DAM_SPP_RTID:
        return pd.DataFrame({"time": ts, "location": raw["SettlementPoint"].astype(str).str.strip(),
                             "price": pd.to_numeric(raw["SettlementPointPrice"], errors="coerce")})
    return pd.DataFrame({"time": ts, "product": raw["AncillaryType"].astype(str).str.strip().str.upper(),
                         "price": pd.to_numeric(raw["MCPC"], errors="coerce")})


def ercot_dam_prices(days, locations=None):
    """Hourly DAM settlement point prices for the latest `days` operating days, from ERCOT MIS."""
    docs = _mis_docs(ERCOT_DAM_SPP_RTID)[: days + 2]
    if not docs:
        raise RuntimeError("ERCOT MIS listed no DAM Settlement Point Price files.")
    frames = []
    for d in docs:
        day = _ercot_day(ERCOT_DAM_SPP_RTID, d["id"])
        if locations:
            day = day[day["location"].isin(locations)]
        frames.append(day)
    out = pd.concat(frames, ignore_index=True).drop_duplicates(["time", "location"])
    last_days = sorted(out["time"].dt.normalize().unique())[-days:]
    out = out[out["time"].dt.normalize().isin(last_days)]
    out.attrs["source"] = "ERCOT MIS - NP4-190-CD DAM Settlement Point Prices"
    return out


def ercot_settlement_point_names():
    docs = _mis_docs(ERCOT_DAM_SPP_RTID)
    return sorted(_ercot_day(ERCOT_DAM_SPP_RTID, docs[0]["id"])["location"].unique().tolist())


def ercot_as_prices(days):
    docs = _mis_docs(ERCOT_DAM_AS_RTID)[: days + 2]
    if not docs:
        raise RuntimeError("ERCOT MIS listed no DAM Clearing Prices for Capacity files.")
    out = pd.concat([_ercot_day(ERCOT_DAM_AS_RTID, d["id"]) for d in docs], ignore_index=True)
    out = out.drop_duplicates(["time", "product"])
    last_days = sorted(out["time"].dt.normalize().unique())[-days:]
    out = out[out["time"].dt.normalize().isin(last_days)]
    out.attrs["source"] = "ERCOT MIS - NP4-188-CD DAM Clearing Prices for Capacity (MCPC)"
    return out


def ercot_public_api(point, date_from, date_to):
    """The ERCOT public-reports API used by the original nodal app (may require an ERCOT API subscription)."""
    headers = {"Accept": "application/json", **sg.HEADERS}
    key = _secret("ERCOT_API_KEY")
    if key:
        headers["Ocp-Apim-Subscription-Key"] = key
    r = requests.get(ERCOT_PUBLIC_API, params={"deliveryDateFrom": date_from, "deliveryDateTo": date_to,
                                                "settlementPoint": point, "size": 5000, "page": 1},
                     headers=headers, timeout=25)
    r.raise_for_status()
    data = r.json()
    rows = data.get("data") or data.get("reports") or []
    if not rows:
        raise RuntimeError("no rows")
    df = pd.DataFrame(rows)
    if df.shape[1] and all(isinstance(c, int) for c in df.columns):
        names = [f.get("name") for f in data.get("fields", [])]
        if len(names) == df.shape[1]:
            df.columns = names
    df.columns = [str(c) for c in df.columns]
    dcol = next(c for c in df.columns if "date" in c.lower())
    hcol = next(c for c in df.columns if "hour" in c.lower())
    pcol = next(c for c in df.columns if "price" in c.lower())
    he = df[hcol].astype(str).str.extract(r"(\d+)")[0].astype(int)
    return pd.DataFrame({"time": pd.to_datetime(df[dcol]) + pd.to_timedelta(he - 1, unit="h"),
                         "location": point, "price": pd.to_numeric(df[pcol], errors="coerce")})


# ============================================================
# OTHER MARKETS THROUGH GRIDSTATUS
# ============================================================

def _gs_iso(market):
    import signal_interconnection as si
    problem = si.gridstatus_problem()
    if problem:
        raise RuntimeError(problem)
    import gridstatus
    cls = getattr(gridstatus, GRIDSTATUS_CLASS[market], None)
    if cls is None:
        raise RuntimeError(f"gridstatus has no {market} class in this version.")
    if market == "PJM":
        key = _secret("PJM_API_KEY")
        if not key:
            raise RuntimeError("PJM prices need a free PJM Data Miner API key. Add PJM_API_KEY to Streamlit Secrets.")
        os.environ["PJM_API_KEY"] = key
        try:
            return cls(api_key=key)
        except TypeError:
            return cls()
    return cls()


def _normalise_gs(df):
    cols = {c.lower(): c for c in df.columns}
    tcol = cols.get("interval start") or cols.get("time")
    lcol = cols.get("location")
    pcol = cols.get("lmp") or cols.get("spp") or next((c for c in df.columns if "lmp" in c.lower()), None)
    if not (tcol and lcol and pcol):
        raise RuntimeError(f"Unexpected gridstatus columns: {list(df.columns)[:10]}")
    t = pd.to_datetime(df[tcol])
    try:
        t = t.dt.tz_localize(None)
    except (TypeError, AttributeError):
        pass
    out = pd.DataFrame({"time": t, "location": df[lcol].astype(str), "price": pd.to_numeric(df[pcol], errors="coerce")})
    if "Location Type" in df.columns:
        out["location_type"] = df["Location Type"].astype(str).values
    return out


def gridstatus_lmp(market, start, end, locations=None):
    """Day-ahead hourly LMP between start and end (dates) for the given locations (None = all)."""
    iso = _gs_iso(market)
    attempts = []
    if market == "ERCOT":
        attempts.append(lambda: iso.get_spp(date=start, end=end, market="DAY_AHEAD_HOURLY", locations=locations or "ALL"))
    if locations:
        attempts.append(lambda: iso.get_lmp(date=start, end=end, market="DAY_AHEAD_HOURLY", locations=locations))
    attempts.append(lambda: iso.get_lmp(date=start, end=end, market="DAY_AHEAD_HOURLY"))
    attempts.append(lambda: iso.get_lmp(date=start, end=end, market="DAY_AHEAD_HOURLY", locations="ALL"))
    last = None
    for call in attempts:
        try:
            df = _normalise_gs(call())
            if locations:
                df = df[df["location"].str.upper().isin([l.upper() for l in locations])]
            if not df.empty:
                df.attrs["source"] = f"{market} day-ahead hourly LMP (via gridstatus)"
                return df
        except Exception as exc:
            last = exc
    raise RuntimeError(f"Could not load {market} prices through gridstatus: {str(last)[:200]}")


def gridstatus_as(market, start, end):
    iso = _gs_iso(market)
    fn = getattr(iso, "get_as_prices", None)
    if fn is None:
        raise RuntimeError("no get_as_prices")
    df = fn(date=start, end=end)
    cols = {c.lower(): c for c in df.columns}
    tcol = cols.get("interval start") or cols.get("time")
    skip = {tcol, cols.get("interval end"), cols.get("time"), cols.get("market"), cols.get("interval start")}
    long = []
    for c in df.columns:
        if c in skip or not pd.api.types.is_numeric_dtype(df[c]):
            continue
        long.append(pd.DataFrame({"time": pd.to_datetime(df[tcol]), "product": str(c), "price": df[c]}))
    if not long:
        raise RuntimeError("no numeric ancillary columns")
    out = pd.concat(long, ignore_index=True)
    out.attrs["source"] = f"{market} ancillary service prices (via gridstatus)"
    return out


# ============================================================
# NODE RESOLUTION
# ============================================================

def default_hub(market, state_code, lat, lon, zone=None):
    if market == "ERCOT":
        return ercot_hub_for(zone or ercot_zone_guess(lat, lon), lat, lon)
    if market == "PJM":
        return {"VA": "DOMINION HUB", "NC": "DOMINION HUB", "SC": "DOMINION HUB", "OH": "AEP-DAYTON HUB",
                "IN": "AEP-DAYTON HUB", "MI": "AEP-DAYTON HUB", "KY": "AEP-DAYTON HUB", "WV": "AEP-DAYTON HUB",
                "IL": "N ILLINOIS HUB", "NJ": "NEW JERSEY HUB"}.get(state_code, "WESTERN HUB")
    if market == "MISO":
        return {"AR": "ARKANSAS.HUB", "LA": "LOUISIANA.HUB", "MS": "MS.HUB", "AL": "MS.HUB", "GA": "MS.HUB",
                "TN": "MS.HUB", "FL": "LOUISIANA.HUB", "TX": "TEXAS.HUB", "IL": "ILLINOIS.HUB", "MO": "ILLINOIS.HUB",
                "IN": "INDIANA.HUB", "KY": "INDIANA.HUB", "MI": "MICHIGAN.HUB"}.get(state_code, "MINN.HUB")
    if market == "SPP":
        return "SPPNORTH_HUB" if state_code in ("KS", "NE", "ND", "SD", "MO", "MN", "IA", "MT") else "SPPSOUTH_HUB"
    if market == "CAISO":
        return "TH_NP15_GEN-APND" if lat > 36.3 else "TH_SP15_GEN-APND"
    if market == "NYISO":
        if lon < -77.3:
            return "WEST"
        if lat > 43.6:
            return "NORTH"
        if lat < 41.0:
            return "LONGIL" if lon > -73.75 else "N.Y.C."
        return "CAPITL"
    if market == "ISO-NE":
        return ".H.INTERNAL_HUB"
    return None


def resolve_ercot_nodes(subs, sp_df=None, sp_names=None, lat=None, lon=None):
    """Nearby ERCOT pricing points: resource nodes at matched substations, plus load zone and hub."""
    nodes = []
    zone = None
    if sp_df is not None and not sp_df.empty:
        idx = ercot_index(sp_df)
        tix = _token_index(idx)
        for s in subs[:MAX_MATCH_SUBS]:
            for name in [s["name"], s.get("alt_name")]:
                toks = _tokens(name)
                if not toks:
                    continue
                best = max(((_match_score(toks, r["tokens"], s.get("max_kv"), r["kvs"]), r) for r in _candidates(tix, toks)),
                           key=lambda x: x[0], default=(0, None))
                if best[0] >= 15:
                    rec = best[1]
                    zone = zone or rec["zone"]
                    targets = rec["rns"] or []
                    for rn in targets:
                        nodes.append({"node": rn, "type": "Resource node", "substation": rec["substation"],
                                      "site_substation": s["name"], "distance_mi": s["distance_mi"],
                                      "kv": "/".join(rec["kvs"][:3]), "zone": rec["zone"], "hub": rec["hub"],
                                      "confidence": _confidence(best[0])})
                    if not targets:
                        nodes.append({"node": rec["zone"] or "", "type": "Load zone (no resource node at substation)",
                                      "substation": rec["substation"], "site_substation": s["name"],
                                      "distance_mi": s["distance_mi"], "kv": "/".join(rec["kvs"][:3]),
                                      "zone": rec["zone"], "hub": rec["hub"], "confidence": _confidence(best[0])})
                    break
    elif sp_names:
        recs = [{"name": n, "tokens": _loc_tokens(n)} for n in sp_names if not n.startswith(("HB_", "LZ_", "DC_"))]
        tix = _token_index(recs)
        for s in subs[:MAX_MATCH_SUBS]:
            toks = _tokens(s["name"]) + _tokens(s.get("alt_name"))
            if not toks:
                continue
            scored = sorted(((_match_score(toks, r["tokens"]), r["name"]) for r in _candidates(tix, toks)), reverse=True)[:3]
            for sc, n in scored:
                if sc >= 20:
                    nodes.append({"node": n, "type": "Resource node (name match)", "substation": "",
                                  "site_substation": s["name"], "distance_mi": s["distance_mi"], "kv": "",
                                  "zone": "", "hub": "", "confidence": _confidence(sc)})
    seen, uniq = set(), []
    for n in nodes:
        if n["node"] and n["node"] not in seen:
            seen.add(n["node"])
            uniq.append(n)
    zone = zone or ercot_zone_guess(lat, lon)
    hub = ercot_hub_for(zone, lat, lon)
    uniq.append({"node": zone, "type": "Load zone", "substation": "", "site_substation": "", "distance_mi": None,
                 "kv": "", "zone": zone, "hub": hub, "confidence": "Reference"})
    uniq.append({"node": hub, "type": "Trading hub", "substation": "", "site_substation": "", "distance_mi": None,
                 "kv": "", "zone": zone, "hub": hub, "confidence": "Reference"})
    return uniq, zone, hub


def resolve_gs_nodes(subs, locations, market, hub):
    """Match nearby substation names to a market's pricing-node names."""
    recs = [{"name": loc, "tokens": _loc_tokens(loc)} for loc in locations]
    tix = _token_index(recs)
    nodes = []
    for s in subs[:MAX_MATCH_SUBS]:
        toks = _tokens(s["name"]) + _tokens(s.get("alt_name"))
        if not toks:
            continue
        scored = sorted(((_match_score(toks, r["tokens"]), r["name"]) for r in _candidates(tix, toks)), reverse=True)[:3]
        for sc, n in scored:
            if sc >= 20:
                nodes.append({"node": n, "type": "Pricing node (name match)", "substation": "",
                              "site_substation": s["name"], "distance_mi": s["distance_mi"], "kv": "",
                              "zone": "", "hub": hub, "confidence": _confidence(sc)})
    seen, uniq = set(), []
    for n in nodes:
        if n["node"] not in seen:
            seen.add(n["node"])
            uniq.append(n)
    for h in [hub] + [x for x in HUBS.get(market, []) if x != hub]:
        if h and h not in seen and (not locations or h in locations):
            seen.add(h)
            uniq.append({"node": h, "type": "Hub / zone", "substation": "", "site_substation": "", "distance_mi": None,
                         "kv": "", "zone": "", "hub": hub, "confidence": "Reference"})
    return uniq


# ============================================================
# ANALYTICS
# ============================================================

def hourly_matrix(series):
    """DataFrame indexed by date with columns HE1..HE24 from a time-indexed price series."""
    s = series.dropna()
    df = pd.DataFrame({"date": s.index.normalize(), "he": s.index.hour + 1, "price": s.values})
    return df.pivot_table(index="date", columns="he", values="price", aggfunc="mean").reindex(columns=range(1, 25))


def best_windows(p, hours):
    """Best contiguous charge window followed by a later discharge window in one day (24 values)."""
    best = None
    p = np.asarray(p, dtype=float)
    for c in range(0, 25 - 2 * hours):
        ch = np.nanmean(p[c:c + hours])
        for d in range(c + hours, 25 - hours):
            dis = np.nanmean(p[d:d + hours])
            if np.isnan(ch) or np.isnan(dis):
                continue
            if best is None or dis - ch > best[0]:
                best = (dis - ch, c + 1, d + 1, ch, dis)
    return best


def _daily_best(values, hours):
    """Vectorised best charge-then-discharge windows for every row of a (days x 24) array."""
    v = np.array(values, dtype=float)
    if v.ndim == 1:
        v = v[None, :]
    rowmean = np.nanmean(v, axis=1, keepdims=True)
    v = np.where(np.isnan(v), rowmean, v)
    cs = np.concatenate([np.zeros((len(v), 1)), np.cumsum(v, axis=1)], axis=1)
    r = (cs[:, hours:] - cs[:, :-hours]) / hours          # r[:, k] = mean of hours k..k+h-1
    n = r.shape[1]
    best = np.full(len(v), -np.inf)
    bc = np.zeros(len(v), dtype=int)
    bd = np.zeros(len(v), dtype=int)
    run_min = np.full(len(v), np.inf)
    run_arg = np.zeros(len(v), dtype=int)
    for d in range(hours, n):
        c = d - hours
        upd = r[:, c] < run_min
        run_min = np.where(upd, r[:, c], run_min)
        run_arg = np.where(upd, c, run_arg)
        spread = r[:, d] - run_min
        better = spread > best
        best = np.where(better, spread, best)
        bc = np.where(better, run_arg, bc)
        bd = np.where(better, d, bd)
    ch = r[np.arange(len(v)), bc]
    dis = r[np.arange(len(v)), bd]
    return best, bc + 1, bd + 1, ch, dis


def bess_strategy(series, hours, rte=0.85, capture=0.75):
    """Daily arbitrage for a 1 MW battery of `hours` duration (one cycle per day)."""
    mat = hourly_matrix(series)
    mat = mat[mat.notna().sum(axis=1) >= 20]
    if mat.empty or 2 * hours > 24:
        return None
    spread, cs_, ds_, ch, dis = _daily_best(mat.values, hours)
    dly = pd.DataFrame({"date": mat.index, "charge_start": cs_, "discharge_start": ds_, "charge": ch, "discharge": dis,
                        "spread": spread, "revenue": hours * dis - hours * ch / rte})
    pb = _daily_best(mat.mean(axis=0).values, hours)
    avg_rev = float(dly["revenue"].clip(lower=0).mean())
    return {
        "hours": hours,
        "typical_charge": (int(pb[1][0]), int(pb[1][0] + hours - 1)),
        "typical_discharge": (int(pb[2][0]), int(pb[2][0] + hours - 1)),
        "avg_charge_price": round(float(dly["charge"].mean()), 2),
        "avg_discharge_price": round(float(dly["discharge"].mean()), 2),
        "avg_spread": round(float(dly["spread"].mean()), 2),
        "rev_per_mw_day": round(avg_rev, 2),
        "kw_yr_perfect": round(avg_rev * 365 / 1000, 2),
        "kw_yr_realistic": round(avg_rev * 365 / 1000 * capture, 2),
        "days": len(dly),
        "daily": dly,
    }


def price_stats(series, hub_series=None):
    s = series.dropna()
    mat = hourly_matrix(s)
    daily_spread = (mat.max(axis=1) - mat.min(axis=1)).dropna()
    out = {
        "hours": int(len(s)),
        "start": s.index.min(), "end": s.index.max(),
        "avg": round(s.mean(), 2), "median": round(s.median(), 2), "min": round(s.min(), 2), "max": round(s.max(), 2),
        "std": round(s.std(), 2), "p10": round(s.quantile(0.10), 2), "p90": round(s.quantile(0.90), 2),
        "neg_pct": round((s < 0).mean() * 100, 1), "zero_or_neg_pct": round((s <= 0).mean() * 100, 1),
        "avg_daily_spread": round(daily_spread.mean(), 2) if len(daily_spread) else None,
        "max_daily_spread": round(daily_spread.max(), 2) if len(daily_spread) else None,
    }
    out = {k: (float(v) if isinstance(v, (np.floating, np.integer)) and k != "hours" else v) for k, v in out.items()}
    cpi = out["zero_or_neg_pct"]
    out["curtailment_risk"] = "High" if cpi > 20 else "Medium" if cpi > 5 else "Low"
    if hub_series is not None and len(hub_series.dropna()):
        j = pd.concat([s.rename("node"), hub_series.rename("hub")], axis=1).dropna()
        if len(j):
            basis = j["node"] - j["hub"]
            out["basis_avg"] = round(float(basis.mean()), 2)
            out["basis_abs"] = round(float(basis.abs().mean()), 2)
            out["congested_pct"] = round(float((basis.abs() > 10).mean() * 100), 1)
            out["congestion_risk"] = "High" if out["basis_abs"] > 10 else "Medium" if out["basis_abs"] > 3 else "Low"
    return out


def as_summary(as_df, market, availability=0.9):
    """Average clearing price per product and annual value per kW of power capacity."""
    if as_df is None or as_df.empty:
        return []
    rows = []
    meta = AS_PRODUCTS.get(market, {})
    for prod, grp in as_df.groupby("product"):
        avg = grp["price"].mean()
        if pd.isna(avg):
            continue
        label, depth, dur = meta.get(prod, (prod, "See market rules", None))
        rows.append({"product": prod, "label": label, "avg": round(float(avg), 2), "max": round(float(grp["price"].max()), 2),
                     "kw_yr": round(float(avg) * 8760 * availability / 1000, 2), "depth": depth, "min_hours": dur})
    return sorted(rows, key=lambda r: -r["kw_yr"])


def revenue_comparison(strategies, as_rows, hours):
    """Rank revenue streams for a battery of `hours` duration, $/kW-yr."""
    out = []
    strat = strategies.get(hours)
    if strat:
        out.append({"Stream": f"Energy arbitrage ({hours}h, one cycle/day)", "$/kW-yr": strat["kw_yr_realistic"],
                    "Market depth": "Deep - scales with fleet size, but spreads compress as storage grows",
                    "Fits duration": "Yes", "_deep": True})
    by = {r["product"]: r for r in as_rows}
    if "REGUP" in by and "REGDN" in by:
        v = by["REGUP"]["kw_yr"] + by["REGDN"]["kw_yr"]
        out.append({"Stream": "Frequency regulation (Reg Up + Reg Down)", "$/kW-yr": round(v, 2),
                    "Market depth": by["REGUP"]["depth"], "Fits duration": "Yes", "_deep": False})
    for r in as_rows:
        if r["product"] in ("REGUP", "REGDN"):
            continue
        fits = "Yes" if (r["min_hours"] is None or hours >= r["min_hours"]) else f"Needs {r['min_hours']}h+"
        out.append({"Stream": r["label"], "$/kW-yr": r["kw_yr"], "Market depth": r["depth"], "Fits duration": fits,
                    "_deep": False})
    out.sort(key=lambda r: -(r["$/kW-yr"] or 0))
    return out


def recommendation(comp, stats, hours):
    if not comp:
        return "Not enough price data to compare revenue streams."
    usable = [c for c in comp if c["Fits duration"] == "Yes"]
    top = usable[0] if usable else comp[0]
    arb = next((c for c in comp if c["_deep"]), None)
    text = f"Highest indicative value for a {hours}-hour battery: **{top['Stream']}** at about ${top['$/kW-yr']:,.0f}/kW-yr."
    if not top["_deep"] and arb:
        text += (f" Ancillary markets are shallow, so prices fall as more storage clears; plan on **energy arbitrage** "
                 f"(about ${arb['$/kW-yr']:,.0f}/kW-yr) as the bankable base case and treat {top['Stream'].lower()} as upside "
                 "through co-optimised bidding.")
    elif top["_deep"]:
        text += " Arbitrage leads here and scales with project size; ancillary awards can be stacked when they clear above the energy spread."
    if stats.get("avg_daily_spread") is not None:
        s = stats["avg_daily_spread"]
        label = ("strong (> $80/MWh) - merchant arbitrage case" if s > 80 else
                 "moderate ($40-80/MWh) - solar + storage or hybrid case" if s > 40 else
                 "thin (< $40/MWh) - rely on ancillary services, capacity or contracted revenue")
        text += f" Average daily max-min spread is ${s:,.2f}/MWh: {label}."
    return text


# ============================================================
# REPORT SECTION
# ============================================================

def profile_png(series, strat, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    mat = hourly_matrix(series)
    prof = mat.mean(axis=0)
    fig, ax = plt.subplots(figsize=(8, 3.4), dpi=150)
    ax.fill_between(prof.index, mat.quantile(0.1), mat.quantile(0.9), color="#E8392D", alpha=0.12, label="P10-P90")
    ax.plot(prof.index, prof.values, color="#E8392D", lw=2.2, marker="o", ms=3, label="Average")
    if strat and strat.get("typical_charge"):
        c0, c1 = strat["typical_charge"]
        d0, d1 = strat["typical_discharge"]
        ax.axvspan(c0 - 0.5, c1 + 0.5, color=GREEN, alpha=0.12, label=f"Charge HE{c0}-{c1}")
        ax.axvspan(d0 - 0.5, d1 + 0.5, color=NAVY, alpha=0.10, label=f"Discharge HE{d0}-{d1}")
    ax.set_xlim(0.5, 24.5)
    ax.set_xticks(range(1, 25))
    ax.set_xlabel("Hour ending")
    ax.set_ylabel("$/MWh")
    ax.set_title(title, fontsize=10, loc="left")
    ax.grid(alpha=0.25)
    ax.legend(fontsize=7, ncol=4, loc="upper left", frameon=False)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


def report_section(res):
    st_ = res["stats"]
    paras = [
        f"Market: {res['market']}{' (proxy - ' + res['proxy_note'] + ')' if res.get('proxy_note') else ''}. "
        f"Pricing node: {res['node']} ({res['node_type']}); reference hub: {res['hub']}. "
        f"Day-ahead hourly prices {st_['start']:%Y-%m-%d} to {st_['end']:%Y-%m-%d} ({st_['hours']:,} hours). "
        f"Source: {res['price_source']}.",
        f"Average ${st_['avg']}/MWh (P10 ${st_['p10']}, P90 ${st_['p90']}, max ${st_['max']}). "
        f"Hours at or below $0: {st_['zero_or_neg_pct']}% (curtailment risk {st_['curtailment_risk']}). "
        + (f"Average basis to {res['hub']}: ${st_['basis_avg']}/MWh; hours with |basis| > $10: {st_['congested_pct']}% "
           f"(congestion risk {st_['congestion_risk']})." if "basis_avg" in st_ else ""),
        re.sub(r"\*\*", "", res["recommendation"]),
        f"BESS figures are for a 1 MW battery, one cycle per day, {int(res['rte'] * 100)}% round-trip efficiency, with "
        f"perfect-foresight windows scaled by an assumed {int(res['capture'] * 100)}% capture rate. Ancillary values assume "
        f"{int(res['availability'] * 100)}% availability at historical clearing prices. Screening estimates only, not a dispatch model.",
    ]
    tables = [
        {"title": "Point-of-interconnection candidates", "sheet": "G - POI Candidates",
         "columns": ["Type", "Name", "kV", "Distance (mi)", "Owner / operator", "How to connect"],
         "rows": [[r["Type"], r["Name"], r["kV"], r["Distance (mi)"], r["Owner / operator"], r["How to connect"]]
                  for r in res.get("poi", [])]},
        {"title": "Pricing nodes near the site", "sheet": "G - Nearby Nodes",
         "columns": ["Node", "Type", "Matched substation", "Distance (mi)", "Zone", "Hub", "Match"],
         "rows": [[n["node"], n["type"], n["site_substation"] or n["substation"], n["distance_mi"], n["zone"], n["hub"],
                   n["confidence"]] for n in res.get("nodes", [])][:40]},
        {"title": "Price statistics ($/MWh)", "sheet": "G - Price Stats",
         "columns": ["Metric", "Value"],
         "rows": [["Average", st_["avg"]], ["Median", st_["median"]], ["Minimum", st_["min"]], ["Maximum", st_["max"]],
                  ["Std deviation", st_["std"]], ["P10", st_["p10"]], ["P90", st_["p90"]],
                  ["Hours < $0 (%)", st_["neg_pct"]], ["Hours <= $0 (%)", st_["zero_or_neg_pct"]],
                  ["Average daily spread", st_["avg_daily_spread"]], ["Largest daily spread", st_["max_daily_spread"]]]
                 + ([["Average basis to hub", st_["basis_avg"]], ["Average |basis|", st_["basis_abs"]],
                     ["Hours |basis| > $10 (%)", st_["congested_pct"]]] if "basis_avg" in st_ else [])},
        {"title": "BESS arbitrage strategy (per MW)", "sheet": "G - BESS Strategy",
         "columns": ["Duration", "Typical charge (HE)", "Typical discharge (HE)", "Avg charge $/MWh", "Avg discharge $/MWh",
                     "Avg spread $/MWh", "$/MW-day", "$/kW-yr perfect", "$/kW-yr at capture rate"],
         "rows": [[f"{h}h", "{}-{}".format(*s["typical_charge"]) if s["typical_charge"] else "",
                   "{}-{}".format(*s["typical_discharge"]) if s["typical_discharge"] else "",
                   s["avg_charge_price"], s["avg_discharge_price"], s["avg_spread"], s["rev_per_mw_day"],
                   s["kw_yr_perfect"], s["kw_yr_realistic"]] for h, s in sorted(res["strategies"].items()) if s]},
        {"title": f"Revenue stream comparison ({res['duration']}h battery)", "sheet": "G - Revenue Streams",
         "columns": ["Stream", "$/kW-yr", "Market depth", "Fits duration"],
         "rows": [[c["Stream"], c["$/kW-yr"], c["Market depth"], c["Fits duration"]] for c in res["comparison"]]},
    ]
    hourly = res["hourly"]
    tables.append({"title": "Hourly day-ahead prices", "sheet": "G - Hourly Prices", "pdf": False,
                   "columns": ["Hour starting", "Node $/MWh", "Hub $/MWh"],
                   "rows": [[t.strftime("%Y-%m-%d %H:%M"), None if pd.isna(a) else round(a, 2),
                             None if pd.isna(b) else round(b, 2)] for t, a, b in
                            zip(hourly.index, hourly["node"], hourly.get("hub", pd.Series(index=hourly.index, dtype=float)))]})
    images = []
    try:
        images.append({"png": profile_png(hourly["node"], res["strategies"].get(res["duration"]),
                                          f"Average day-ahead profile - {res['node']}"), "height_in": 2.8})
    except Exception:
        pass
    return {"title": "G - Grid & Nodal Pricing", "paragraphs": paras, "tables": tables, "images": images}


# ============================================================
# NODE PROFITABILITY RANKING
# ============================================================

MARKET_MERIDIAN = {"ERCOT": -90, "SPP": -90, "MISO": -90, "PJM": -75, "NYISO": -75, "ISO-NE": -75, "CAISO": -120}


def solar_shape(index, lat, lon, market):
    """Relative clear-sky solar output for each hour (hour-starting, market local time)."""
    idx = pd.DatetimeIndex(index)
    doy = idx.dayofyear.values
    hour = idx.hour.values + 0.5
    dst = ((idx.month >= 4) & (idx.month <= 10)).astype(float)
    merid = MARKET_MERIDIAN.get(market, round(lon / 15) * 15)
    b = 2 * np.pi * (doy - 81) / 364
    eot = 9.87 * np.sin(2 * b) - 7.53 * np.cos(b) - 1.5 * np.sin(b)
    solar_time = hour - dst + (4 * (lon - merid) + eot) / 60
    h = np.radians(15 * (solar_time - 12))
    decl = np.radians(23.45 * np.sin(2 * np.pi * (284 + doy) / 365))
    la = math.radians(lat)
    sin_el = np.sin(la) * np.sin(decl) + np.cos(la) * np.cos(decl) * np.cos(h)
    return pd.Series(np.clip(sin_el, 0, None) ** 1.15, index=idx)


def node_metrics(series, shape, hours, rte, capture, hub_series=None):
    s = series.dropna()
    if len(s) < 48:
        return None
    sh = shape.reindex(s.index).fillna(0)
    cap = float((s * sh).sum() / sh.sum()) if sh.sum() > 0 else float("nan")
    strat = bess_strategy(s, hours, rte, capture)
    mat = hourly_matrix(s)
    spread = (mat.max(axis=1) - mat.min(axis=1)).mean()
    out = {"avg": float(s.mean()), "solar_capture": cap, "bess_kw_yr": strat["kw_yr_realistic"] if strat else float("nan"),
           "neg_pct": float((s < 0).mean() * 100), "spread": float(spread) if pd.notna(spread) else float("nan"),
           "charge": strat["typical_charge"] if strat else None, "discharge": strat["typical_discharge"] if strat else None}
    if hub_series is not None and len(hub_series.dropna()):
        j = pd.concat([s.rename("n"), hub_series.rename("h")], axis=1).dropna()
        out["basis"] = float((j["n"] - j["h"]).mean()) if len(j) else float("nan")
    return out


def node_candidates(subs, nodes, market, zone, hub, max_mi, i_result=None, gen_near=None, limit=400):
    """One row per (substation within max_mi, pricing node). Substations without a matched node are priced at the zone / hub."""
    import signal_project as sp
    by_sub = {}
    for n in nodes:
        if n.get("site_substation"):
            by_sub.setdefault(n["site_substation"], []).append(n)
    proxy = zone if (market == "ERCOT" and zone) else hub
    rows = []
    for s in subs:
        kv = s.get("max_kv")
        if s["distance_mi"] > max_mi or (kv and kv < 60) or not s.get("name"):
            continue
        matched = by_sub.get(s["name"], [])
        if not kv and not matched and str(s["name"]).upper().startswith(("UNKNOWN", "UNNAMED")):
            continue  # no voltage, no name and no node: nothing to rank on
        q, qs, qn = sp.queued_at(s["name"], i_result)
        gen = gen_near(s) if gen_near else 0.0
        if kv:
            h = sp.estimate_headroom(kv, s.get("lines"), "Substation", gen, q, qs)
        else:
            h = {"gross_injection": None, "injection": None, "gross_withdrawal": None, "withdrawal": None}
        targets = [(n["node"], n["type"], n["type"].startswith("Load zone"), n["confidence"]) for n in matched if n["node"]]
        if not targets and proxy:
            targets = [(proxy, "Zone / hub price (no node matched)", True, "Proxy")]
        for node, typ, is_proxy, conf in targets:
            rows.append({"substation": s["name"], "node": node, "node_type": typ, "proxy": is_proxy, "match": conf,
                         "distance_mi": s["distance_mi"], "kv": kv, "lines": s.get("lines"), "lat": s["lat"], "lon": s["lon"],
                         "existing_gen_mw": round(gen), "queued_mw": round(q), "queued_n": qn, **h})
    rows.sort(key=lambda r: (r["proxy"], r["distance_mi"]))  # real nodes first, then nearest
    return sorted(rows[:limit], key=lambda r: r["distance_mi"])


def rank_nodes(rows, metrics, project, prm):
    """Add profitability, capacity fit and a 0-100 node score for the project to each candidate row."""
    import signal_project as sp
    tech = project["tech"]
    need = project["mw"]
    need_w = sp.bess_mw(project)
    out = []
    for r in rows:
        m = metrics.get(r["node"])
        if not m:
            continue
        r = dict(r, **{k: m.get(k) for k in ("avg", "solar_capture", "bess_kw_yr", "neg_pct", "spread", "basis",
                                                "charge", "discharge")})
        r["solar_kw_yr"] = r["solar_capture"] * prm["solar_cf"] * 8.76 if pd.notna(r["solar_capture"]) else float("nan")
        bess_total = (r["bess_kw_yr"] or 0) + prm["bess_other"] if pd.notna(r["bess_kw_yr"]) else float("nan")
        r["bess_total_kw_yr"] = bess_total
        r["solar_ok"] = bool(pd.notna(r["solar_capture"]) and r["solar_capture"] >= prm["solar_be"])
        r["bess_ok"] = bool(pd.notna(bess_total) and bess_total >= prm["bess_be"])
        if r["injection"] is None:
            ratio, r["fits"] = None, None
            cap = 10  # voltage not recorded: neutral
        else:
            inj_ratio = r["injection"] / need if need else 0
            wdr_ratio = (r["withdrawal"] / need_w) if need_w else 9
            ratio = min(inj_ratio, wdr_ratio)
            r["fits"] = ratio >= 1.0
            cap = 25 if ratio >= 1.5 else 18 if ratio >= 1 else 8 if ratio >= 0.5 else 0
        margins = []
        if tech in ("Solar", "Solar + BESS", "Wind") and pd.notna(r["solar_capture"]):
            margins.append((r["solar_capture"] - prm["solar_be"]) / prm["solar_be"])
        if tech in ("BESS", "Solar + BESS") and pd.notna(bess_total):
            margins.append((bess_total - prm["bess_be"]) / prm["bess_be"])
        margin = sum(margins) / len(margins) if margins else -1
        r["profitable"] = {"Solar": r["solar_ok"], "Wind": r["solar_ok"], "BESS": r["bess_ok"],
                           "Solar + BESS": r["solar_ok"] and r["bess_ok"]}[tech]
        prof = 40 * min(max((margin + 0.5) / 1.0, 0), 1)
        dist = 20 * max(0.0, 1 - r["distance_mi"] / max(prm["max_mi"], 1))
        risk = max(0.0, 15 - (r["neg_pct"] or 0) * 0.6 - abs(r.get("basis") or 0) * 0.5)
        r["reachable"] = r["distance_mi"] <= prm["gentie_mi"]
        r["score"] = round(prof + cap + dist + risk)
        r["score_parts"] = {"Profitability": round(prof), "Capacity fit": cap, "Distance": round(dist), "Price risk": round(risk)}
        if r["fits"] is None:
            r["verdict"] = "Profitable - capacity unknown" if r["profitable"] else "Not profitable"
        else:
            r["verdict"] = ("Profitable & fits your size" if r["profitable"] and r["fits"] else
                            "Profitable - capacity limited" if r["profitable"] else
                            "Fits, not profitable" if r["fits"] else "Not profitable, capacity limited")
        out.append(r)
    out.sort(key=lambda r: -r["score"])
    for i, r in enumerate(out, 1):
        r["rank"] = i
    return out


def ranking_summary(ranked):
    real = [r for r in ranked if not r["proxy"]]
    uniq = lambda rows: len({r["node"] for r in rows})
    good = [r for r in ranked if r["profitable"] and r["fits"]]
    return {"screened": len(ranked), "nodes": uniq(real), "proxy_subs": len([r for r in ranked if r["proxy"]]),
            "solar_ok": uniq([r for r in real if r["solar_ok"]]), "bess_ok": uniq([r for r in real if r["bess_ok"]]),
            "solar_ok_all": len([r for r in ranked if r["solar_ok"]]), "bess_ok_all": len([r for r in ranked if r["bess_ok"]]),
            "fit_profitable": len(good), "fit_profitable_reach": len([r for r in good if r["reachable"]])}


def ranking_table(rank):
    return {"title": "Node ranking for the project", "sheet": "G - Node Ranking",
            "columns": ["Rank", "Node", "Substation", "Dist (mi)", "kV", "Est. injection MW", "Est. withdrawal MW",
                        "Queued MW", "Solar capture $/MWh", "BESS $/kW-yr", "Neg. hours %", "Verdict", "Score"],
            "rows": [[r["rank"], r["node"] + (" (proxy)" if r["proxy"] else ""), r["substation"], r["distance_mi"], r["kv"],
                      r["injection"] if r["injection"] is not None else "?",
                      r["withdrawal"] if r["withdrawal"] is not None else "?", r["queued_mw"],
                      None if pd.isna(r["solar_capture"]) else round(r["solar_capture"], 2),
                      None if pd.isna(r["bess_total_kw_yr"]) else round(r["bess_total_kw_yr"], 1),
                      round(r["neg_pct"], 1), r["verdict"], r["score"]] for r in rank["rows"]][:40]}


def ranking_paragraphs(rank):
    import signal_project as sp
    s, prm = rank["summary"], rank["params"]
    top = rank["rows"][0] if rank["rows"] else None
    out = [f"Node screening for {sp.describe(rank['project'])}: {s['screened']} substation / node pairs within "
           f"{prm['max_mi']} mi of the site ({s['fit_profitable_reach']} profitable and within a {prm['gentie_mi']}-mile gen-tie). {s['nodes']} distinct pricing nodes matched; {s['bess_ok']} profitable for BESS "
           f"(arbitrage + ${prm['bess_other']:,.0f}/kW-yr other revenue >= ${prm['bess_be']:,.0f}/kW-yr) and "
           f"{s['solar_ok']} for solar (capture price >= ${prm['solar_be']:,.0f}/MWh). {s['fit_profitable']} are both profitable "
           f"and estimated to take the full {rank['project']['mw']:,.0f} MW."]
    if top:
        out.append(f"Top-ranked: {top['node']} at {top['substation']} ({top['distance_mi']} mi, {top['kv'] or '?'} kV), "
                   f"score {top['score']}/100 - {top['verdict'].lower()}.")
    out.append("Prices: day-ahead hourly, last " + str(prm["days"]) + " days. Injection / withdrawal headroom are screening "
               "estimates from voltage class, line count, existing generation and the queue - not ISO hosting-capacity results.")
    return out


# ============================================================
# STREAMLIT UI
# ============================================================

@_cache(ttl=6 * 3600, show_spinner=False)
def _cached_assets(site_key, geometry_json, bbox, radius):
    import json
    site = sg.make_site(json.loads(geometry_json))  # needs the centroid for distances
    return grid_assets(site, radius)


@_cache(ttl=24 * 3600, show_spinner=False)
def _cached_osm(lat, lon, radius):
    return osm_substations(lat, lon, radius)


@_cache(ttl=24 * 3600, show_spinner=False)
def _cached_sp(path, mtime):
    return load_settlement_points(path)


@_cache(ttl=6 * 3600, show_spinner=False)
def _cached_ercot_names():
    return ercot_settlement_point_names()


@_cache(ttl=6 * 3600, show_spinner=False)
def _cached_gs_locations(market):
    day = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")
    df = gridstatus_lmp(market, day, None, None)
    return sorted(df["location"].unique().tolist())


@_cache(ttl=3 * 3600, show_spinner=False)
def _cached_prices(market, locations, days):
    locations = list(locations)
    if market == "ERCOT":
        errs = []
        try:
            return ercot_dam_prices(days, locations)
        except Exception as exc:
            errs.append(f"ERCOT MIS: {str(exc)[:120]}")
        end = datetime.now().date() + timedelta(days=1)
        start = end - timedelta(days=days)
        try:
            return gridstatus_lmp("ERCOT", start.isoformat(), end.isoformat(), locations)
        except Exception as exc:
            errs.append(str(exc)[:120])
        try:
            frames = [ercot_public_api(l, start.isoformat(), end.isoformat()) for l in locations]
            out = pd.concat(frames, ignore_index=True)
            out.attrs["source"] = "ERCOT public API (NP4-190-CD)"
            return out
        except Exception as exc:
            errs.append(f"ERCOT public API: {str(exc)[:80]}")
        raise RuntimeError(" | ".join(errs))
    end = datetime.now().date() + timedelta(days=1)
    start = end - timedelta(days=days)
    return gridstatus_lmp(market, start.isoformat(), end.isoformat(), locations)


@_cache(ttl=3 * 3600, show_spinner=False)
def _cached_as(market, days):
    if market == "ERCOT":
        return ercot_as_prices(days)
    end = datetime.now().date() + timedelta(days=1)
    return gridstatus_as(market, (end - timedelta(days=days)).isoformat(), end.isoformat())


def _poi_map(site, subs, lines, radius, highlight=None):
    import folium
    from folium.plugins import Fullscreen
    lat, lon = site["centroid"]
    zoom = 12 if radius <= 10 else 11 if radius <= 15 else 10
    m = folium.Map(location=[lat, lon], zoom_start=zoom, tiles=None, control_scale=True, prefer_canvas=True)
    folium.TileLayer("OpenStreetMap", name="Street map").add_to(m)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                     attr="Esri World Imagery", name="Satellite").add_to(m)
    folium.TileLayer("https://tiles.openinframap.org/power/{z}/{x}/{y}.png", attr="OpenInfraMap",
                     name="OpenInfraMap power grid", overlay=True, opacity=0.8, show=False).add_to(m)
    Fullscreen(position="topright").add_to(m)
    folium.GeoJson({"type": "Feature", "geometry": site["geometry"], "properties": {}}, name="Site",
                   style_function=lambda _: {"color": RED, "weight": 3, "fillColor": RED, "fillOpacity": 0.2},
                   tooltip=site["name"]).add_to(m)
    folium.Circle([lat, lon], radius=radius * 1609.34, color=NAVY, weight=1.5, fill=False, dash_array="6 6",
                  tooltip=f"{radius}-mile search radius").add_to(m)

    def kv_color(kv):
        kv = kv or 0
        return "#C1121F" if kv >= 345 else "#F28C28" if kv >= 200 else "#2F80ED" if kv >= 100 else "#8E44AD" if kv > 0 else "#888888"

    fg_l = folium.FeatureGroup(name="Transmission lines (HIFLD)")
    for l in lines:
        for path in l["paths"]:
            folium.PolyLine([(y, x) for x, y in path], color=kv_color(l["voltage_kv"]),
                            weight=4 if (l["voltage_kv"] or 0) >= 200 else 3, opacity=0.85,
                            tooltip=f"{l['voltage_kv'] or '?'} kV · {l['owner']} · {l['sub_1']} - {l['sub_2']} · "
                                    f"{l['distance_mi']} mi from site").add_to(fg_l)
    fg_l.add_to(m)
    fg_s = folium.FeatureGroup(name="Substations")
    for s in subs:
        is_hi = highlight and highlight in (s["name"], s.get("alt_name"))
        folium.CircleMarker([s["lat"], s["lon"]], radius=10 if is_hi else 6, color="#FFFFFF" if not is_hi else NAVY,
                            weight=3 if is_hi else 1, fill=True, fill_color=kv_color(s["max_kv"]), fill_opacity=0.95,
                            tooltip=f"{s['name'] or 'Unnamed'} · {s['max_kv'] or '?'} kV · {s['distance_mi']} mi"
                                    + (f" · {s['operator']}" if s.get("operator") else "")).add_to(fg_s)
    fg_s.add_to(m)
    folium.LayerControl(collapsed=True).add_to(m)
    legend = ('<div style="position:absolute;bottom:22px;right:10px;z-index:9999;background:#fff;border:1px solid #E7E0DB;'
              'border-radius:8px;padding:8px 10px;font:12px Arial;color:#171923;line-height:1.6">'
              '<b>Voltage</b><br><span style="color:#C1121F">&#9644;</span> 345 kV+<br>'
              '<span style="color:#F28C28">&#9644;</span> 200-344 kV<br><span style="color:#2F80ED">&#9644;</span> 100-199 kV<br>'
              '<span style="color:#8E44AD">&#9644;</span> under 100 kV<br><span style="color:#888">&#9644;</span> not recorded</div>')
    m.get_root().html.add_child(folium.Element(legend))
    return m


def _plot_layout(fig, title, height=380, ytitle="$/MWh"):
    fig.update_layout(title=dict(text=title, x=0.01, font=dict(size=14, color="#171923")), height=height,
                      paper_bgcolor="#FFFFFF", plot_bgcolor="#FBF9F7", font=dict(color="#171923", size=12),
                      margin=dict(l=50, r=20, t=55, b=40), hovermode="x unified",
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, bgcolor="rgba(0,0,0,0)"),
                      yaxis=dict(title=ytitle, gridcolor="#E7E0DB"), xaxis=dict(gridcolor="#E7E0DB"))
    return fig


VERDICT_COLOR = {"Profitable & fits your size": "#1A7F4B", "Profitable - capacity limited": "#E0A100",
                 "Profitable - capacity unknown": "#7DBE8F", "Fits, not profitable": "#C9C2BC",
                 "Not profitable, capacity limited": "#E8392D", "Not profitable": "#E8392D"}
VERDICT_ICON = {"Profitable & fits your size": "🟢", "Profitable - capacity limited": "🟡",
                "Profitable - capacity unknown": "🟢", "Fits, not profitable": "⚪",
                "Not profitable, capacity limited": "🔴", "Not profitable": "🔴"}
LIGHT_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}"
LIGHT_ATTR = "Esri, HERE, Garmin, OpenStreetMap contributors"


def _fmt_mw(v):
    return "?" if v is None else f"{v:,.0f}"


def _gen_near_fn(eia_loader, site, radius):
    """Existing (operating / under construction) generation within 2 miles of each substation, from EIA-860M."""
    if eia_loader is None:
        return None
    try:
        import signal_alternatives as sa
        eia = eia_loader()
        lat, lon = site["centroid"]
        proj = sa.eia_projects(eia, lat, lon, radius + 3)
        if proj.empty:
            return lambda s: 0.0
        proj = proj[proj["status"].isin(["Operating", "Under construction"])]
        plat, plon, pmw = (np.radians(proj["lat"].values), np.radians(proj["lon"].values), proj["mw"].values)

        def near(s):
            if not len(pmw):
                return 0.0
            la, lo = math.radians(s["lat"]), math.radians(s["lon"])
            a = np.sin((plat - la) / 2) ** 2 + np.cos(la) * np.cos(plat) * np.sin((plon - lo) / 2) ** 2
            d = 3958.8 * 2 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))
            return float(pmw[d <= 2.0].sum())
        return near
    except Exception:
        return None


def _rank_map(site, ranked, max_mi, gentie_mi):
    import folium
    lat, lon = site["centroid"]
    zoom = 12 if max_mi <= 5 else 11 if max_mi <= 10 else 10 if max_mi <= 25 else 8 if max_mi <= 75 else 7 if max_mi <= 150 else 6
    m = folium.Map(location=[lat, lon], zoom_start=zoom, tiles=LIGHT_TILES, attr=LIGHT_ATTR, control_scale=True,
                   prefer_canvas=True)
    folium.GeoJson({"type": "Feature", "geometry": site["geometry"], "properties": {}},
                   style_function=lambda _: {"color": RED, "weight": 3, "fillColor": RED, "fillOpacity": 0.3},
                   tooltip=site["name"]).add_to(m)
    folium.Circle([lat, lon], radius=max_mi * 1609.34, color=NAVY, weight=1, fill=False, dash_array="6 6",
                  tooltip=f"{max_mi}-mile search radius").add_to(m)
    if gentie_mi < max_mi:
        folium.Circle([lat, lon], radius=gentie_mi * 1609.34, color="#1A7F4B", weight=1.5, fill=False, dash_array="2 5",
                      tooltip=f"{gentie_mi}-mile gen-tie reach from this site").add_to(m)
    best = {}
    for r in ranked:  # best row per substation
        if r["substation"] not in best or r["score"] > best[r["substation"]]["score"]:
            best[r["substation"]] = r
    for r in sorted(best.values(), key=lambda r: r["score"]):
        color = VERDICT_COLOR[r["verdict"]]
        tip = (f"#{r['rank']} {r['node']}{' (zone price)' if r['proxy'] else ''} · {r['substation']} · "
               f"{r['kv'] or '?'} kV · {r['distance_mi']} mi · score {r['score']} · {r['verdict']}")
        pop = (f"<b>#{r['rank']} {html.escape(r['node'])}</b><br>{html.escape(r['substation'])} · {r['kv'] or '?'} kV · "
               f"{r['distance_mi']} mi<br>Est. injection {_fmt_mw(r['injection'])} MW · withdrawal {_fmt_mw(r['withdrawal'])} MW<br>"
               f"Solar capture ${r['solar_capture']:.2f}/MWh · BESS ${r['bess_total_kw_yr']:.0f}/kW-yr<br>"
               f"Queued at POI {r['queued_mw']:,} MW · score <b>{r['score']}</b>")
        folium.CircleMarker([r["lat"], r["lon"]], radius=4 + r["score"] / 10, color="#FFFFFF", weight=1.2, fill=True,
                            fill_color=color, fill_opacity=0.92, tooltip=tip, popup=folium.Popup(pop, max_width=320)).add_to(m)
        if r["rank"] <= 20:
            folium.Marker([r["lat"], r["lon"]], icon=folium.DivIcon(
                html=f'<div style="font:800 10px Arial;color:#fff;margin:-6px 0 0 -4px">{r["rank"]}</div>')).add_to(m)
    legend = "".join(f'<span style="color:{c}">&#9679;</span> {k}<br>' for k, c in VERDICT_COLOR.items()
                     if k != "Not profitable")
    m.get_root().html.add_child(folium.Element(
        '<div style="position:absolute;bottom:20px;left:10px;z-index:9999;background:#fff;border:1px solid #E7E0DB;'
        f'border-radius:8px;padding:8px 10px;font:12px Arial;color:#171923;line-height:1.55">{legend}'
        'Number = rank (top 20) · size = score</div>'))
    return m


@_cache(ttl=24 * 3600, show_spinner=False)
def _cached_rank_subs(lat, lon, radius):
    """Substations for ranking: HIFLD (60 kV+, plus unknown voltage within 25 mi) and named OSM within 75 mi."""
    notes = []
    subs = hifld_substations_radius(lat, lon, radius, include_unknown=radius <= 25)
    osm = []
    if radius <= 75:
        osm, err = osm_substations(lat, lon, radius)
        if err:
            notes.append(err)
        osm = [o for o in osm if o.get("name")]
    else:
        notes.append("OpenStreetMap names are only added up to 75 miles; beyond that HIFLD names are used.")
    return merge_substations(subs, osm), notes


def _write_g_section():
    """G report section = node ranking (if run) + one-node LMP analysis (if run)."""
    import signal_site_ui as ui
    rank = st.session_state.get("signal_g_rank")
    detail = st.session_state.get("signal_g_detail_section")
    paras, tables, images = [], [], []
    if rank and rank.get("rows"):
        paras += ranking_paragraphs(rank)
        tables.append(ranking_table(rank))
    if detail:
        paras += detail["paragraphs"]
        tables += detail["tables"]
        images += detail.get("images", [])
    if paras:
        ui.set_extra_section("G", {"title": "G - Grid & Nodal Pricing", "paragraphs": paras, "tables": tables, "images": images})


def render_node_ranking(site, dd, subs, resolve_fn, market, radius, eia_loader=None):
    import json

    from streamlit_folium import st_folium

    import signal_project as sp

    st.markdown('<div class="section-title">Profitable nodes for your project</div>', unsafe_allow_html=True)
    p = sp.render_project_inputs(dd, compact=True)
    st.caption(f"Project: **{sp.describe(p)}** (shared with the I tab). Each substation in the search radius is checked for "
               "distance, estimated injection / withdrawal headroom and its node's day-ahead prices.")
    c = st.columns(7)
    with c[0]:
        max_mi = st.selectbox("Search radius", RANK_RADII, index=RANK_RADII.index(25), key="signal_g_rank_radius",
                              format_func=lambda v: f"{v} miles")
    with c[1]:
        gentie_mi = st.number_input("Gen-tie reach (mi)", 1, 50, 10, 1, key="signal_g_gentie",
                                    help="Nodes within this distance can be reached from THIS site; farther nodes are "
                                         "alternative locations for the same project.")
    with c[2]:
        days = st.selectbox("Price history", [14, 30, 60], index=1, key="signal_g_rank_days", format_func=lambda d: f"{d} days")
    with c[3]:
        solar_be = st.number_input("Solar breakeven ($/MWh)", 10.0, 200.0, 40.0, 1.0, key="signal_g_solar_be",
                                   help="Price the solar project needs (its levelised cost). Your assumption.")
    with c[4]:
        solar_cf = st.number_input("Solar capacity factor", 0.12, 0.40, 0.25, 0.01, key="signal_g_solar_cf")
    with c[5]:
        bess_be = st.number_input("BESS breakeven ($/kW-yr)", 10.0, 400.0, 90.0, 5.0, key="signal_g_bess_be",
                                  help="Annual revenue the battery needs per kW. Your assumption.")
    with c[6]:
        bess_other = st.number_input("Other BESS revenue ($/kW-yr)", 0.0, 300.0, 0.0, 5.0, key="signal_g_bess_other",
                                     help="Capacity, ancillary or tolling revenue added on top of arbitrage.")
    use_eia = st.toggle("Count existing generation near each substation (EIA-860M, slower the first time)",
                        value=eia_loader is not None, disabled=eia_loader is None, key="signal_g_rank_eia")
    if max_mi >= 100:
        st.caption(f"A {max_mi}-mile search can cover thousands of substations; the 400 best candidates (priced nodes first, "
                   "then nearest) are ranked, and loading prices can take a minute.")
    prm = {"max_mi": max_mi, "gentie_mi": gentie_mi, "days": days, "solar_be": solar_be, "solar_cf": solar_cf,
           "bess_be": bess_be, "bess_other": bess_other, "rte": st.session_state.get("signal_g_rte", 0.85),
           "capture": st.session_state.get("signal_g_capture", 0.75)}

    i_res = st.session_state.get("signal_i_result")
    i_res = i_res if i_res and i_res.get("site_geom") == site["geometry"] else None
    sig = (json.dumps(site["geometry"])[:500], market, max_mi)
    if st.button("Rank nodes", type="primary", key="signal_g_rank_run"):
        lat, lon = site["centroid"]
        notes = []
        if max_mi <= radius:
            rsubs = [x for x in subs if x["distance_mi"] <= max_mi]
        else:
            try:
                with st.spinner(f"Finding substations within {max_mi} miles…"):
                    rsubs, notes = _cached_rank_subs(round(lat, 4), round(lon, 4), max_mi)
            except Exception as exc:
                st.error(f"Substations within {max_mi} miles could not be loaded: {str(exc)[:200]}")
                return
        with st.spinner(f"Matching {len(rsubs):,} substations to {market} pricing nodes…"):
            rnodes, zone, hub = resolve_fn(rsubs)
        gen_fn = None
        if use_eia:
            with st.spinner("Loading existing generation (EIA-860M)…"):
                gen_fn = _gen_near_fn(eia_loader, site, max_mi)
        rows = node_candidates(rsubs, rnodes, market, zone, hub, max_mi, i_res, gen_fn)
        if not rows:
            near = min((x["distance_mi"] for x in rsubs), default=None)
            st.warning(f"No substations of 60 kV+ (or named, unknown voltage) within {max_mi} miles."
                       + (f" The nearest found is {near:.1f} miles away: choose a larger radius." if near else
                          " Choose a larger radius."))
            return
        locs = tuple(dict.fromkeys([r["node"] for r in rows] + ([hub] if hub else [])))
        try:
            with st.spinner(f"Loading {days} days of day-ahead prices for {len(locs)} nodes…"):
                prices = _cached_prices(market, locs, days)
        except Exception as exc:
            st.error(f"Prices could not be loaded: {exc}")
            return
        up = prices["location"].str.upper()
        groups = {k: g.groupby("time")["price"].mean().sort_index() for k, g in prices.groupby(up)}
        series = {l: groups.get(l.upper(), pd.Series(dtype=float)) for l in locs}
        hub_s = series.get(hub)
        any_s = next((v for v in series.values() if len(v)), None)
        if any_s is None:
            st.error("No prices came back for these nodes.")
            return
        shape = solar_shape(any_s.index, lat, lon, market)
        with st.spinner(f"Scoring {len(locs)} nodes…"):
            metrics = {l: node_metrics(v, shape.reindex(v.index), p.get("hours", 4), prm["rte"], prm["capture"], hub_s)
                       for l, v in series.items() if len(v)}
        st.session_state["signal_g_rank_raw"] = {"sig": sig, "rows": rows, "metrics": metrics, "notes": notes,
                                                 "n_subs": len(rsubs), "source": prices.attrs.get("source", market),
                                                 "queue": bool(i_res), "eia": gen_fn is not None}
    raw = st.session_state.get("signal_g_rank_raw")
    if not raw or raw["sig"] != sig:
        st.caption("Press **Rank nodes** to price every node in the search radius and count how many are profitable for "
                   "your project.")
        return
    for n in raw.get("notes", []):
        st.caption(f"Note: {n}")
    ranked = rank_nodes(raw["rows"], raw["metrics"], p, prm)  # re-ranks instantly when inputs change
    summ = ranking_summary(ranked)
    rank = {"rows": ranked, "summary": summ, "params": prm, "project": dict(p)}
    st.session_state["signal_g_rank"] = dict(rank, sig=sig)
    _write_g_section()
    if not ranked:
        st.warning("Prices were not returned for any candidate node.")
        return

    cells = [("Nodes screened", f"{summ['nodes']}", f"{raw['n_subs']:,} substations in {max_mi} mi · "
                                                     f"+{summ['proxy_subs']} priced at zone / hub"),
             ("Profitable for BESS", f"{summ['bess_ok']}", f"of {summ['nodes']} nodes (≥ ${bess_be:,.0f}/kW-yr)"),
             ("Profitable for Solar", f"{summ['solar_ok']}", f"of {summ['nodes']} nodes (≥ ${solar_be:,.0f}/MWh)"),
             (f"Profitable & take {p['mw']:,.0f} MW", f"{summ['fit_profitable']}",
              f"{summ['fit_profitable_reach']} within your {gentie_mi}-mile gen-tie")]
    st.markdown('<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:8px 0 12px">'
                + "".join(f'<div style="background:#fff;border:1px solid #E7E0DB;border-radius:12px;padding:10px 14px;'
                          f'{"border-top:3px solid #1A7F4B;" if i == 3 else ""}">'
                          f'<div style="font-size:11px;font-weight:700;color:#6B6F76;text-transform:uppercase">{a}</div>'
                          f'<div style="font-size:26px;font-weight:800;color:#171923">{b}</div>'
                          f'<div style="font-size:11.5px;color:#6B6F76">{c_}</div></div>' for i, (a, b, c_) in enumerate(cells))
                + '</div>', unsafe_allow_html=True)

    f1, f2 = st.columns([1.4, 1])
    with f1:
        show = st.radio("Show", ["All nodes", "Profitable only", "Profitable & fits my size", "Within my gen-tie reach"],
                        horizontal=True, key="signal_g_rank_show")
    view = ranked
    if show == "Profitable only":
        view = [r for r in ranked if r["profitable"]]
    elif show == "Profitable & fits my size":
        view = [r for r in ranked if r["profitable"] and r["fits"]]
    elif show == "Within my gen-tie reach":
        view = [r for r in ranked if r["reachable"]]
    with f2:
        st.caption(f"{len(view)} of {len(ranked)} rows shown")
    if not view:
        st.info("No nodes match this filter. Try another filter, a larger radius, or check your breakeven assumptions.")
        return

    left, right = st.columns([1.05, 1])
    with left:
        st_folium(_rank_map(site, view, max_mi, gentie_mi), height=480, use_container_width=True,
                  key=f"signal_g_rank_map_{max_mi}_{show}", returned_objects=[])
    with right:
        for r in view[:5]:
            col = VERDICT_COLOR[r["verdict"]]
            st.markdown(
                f'<div style="border:1px solid #E7E0DB;border-left:4px solid {col};border-radius:10px;padding:8px 12px;'
                f'margin-bottom:7px;background:#fff;color:#171923"><div style="display:flex;justify-content:space-between">'
                f'<b>#{r["rank"]} {html.escape(r["node"])}</b><span style="font-weight:800;color:{col}">{r["score"]}</span></div>'
                f'<div style="font-size:12px;color:#4A4F57">{html.escape(r["substation"])} · {r["kv"] or "?"} kV · '
                f'{r["distance_mi"]} mi{" · within gen-tie reach" if r["reachable"] else ""}'
                f'{" · zone price" if r["proxy"] else ""}</div>'
                f'<div style="font-size:12px;color:#4A4F57">Inj ~{_fmt_mw(r["injection"])} MW · Wdr ~{_fmt_mw(r["withdrawal"])} MW · '
                f'Solar ${r["solar_capture"]:.1f}/MWh · BESS ${r["bess_total_kw_yr"]:.0f}/kW-yr</div>'
                f'<div style="font-size:12px;color:{col};font-weight:700">{VERDICT_ICON[r["verdict"]]} {r["verdict"]}</div></div>',
                unsafe_allow_html=True)

    df = pd.DataFrame([{
        "Rank": r["rank"], "Verdict": f"{VERDICT_ICON[r['verdict']]} {r['verdict']}", "Score": r["score"],
        "Node": r["node"] + (" (zone price)" if r["proxy"] else ""), "Substation": r["substation"],
        "Distance (mi)": r["distance_mi"], "In gen-tie reach": r["reachable"], "kV": r["kv"],
        "Est. injection (MW)": r["injection"], "Est. withdrawal (MW)": r["withdrawal"],
        "Existing gen ≤2 mi (MW)": r["existing_gen_mw"] if raw["eia"] else None,
        "Queued at POI (MW)": r["queued_mw"] if raw["queue"] else None,
        "Solar capture ($/MWh)": r["solar_capture"], "Solar ($/kW-yr)": r["solar_kw_yr"],
        f"BESS {p.get('hours', 4)}h ($/kW-yr)": r["bess_total_kw_yr"], "Avg LMP ($/MWh)": r["avg"],
        "Basis to hub ($/MWh)": r.get("basis"), "Negative hours (%)": r["neg_pct"],
        "Solar profitable": r["solar_ok"], "BESS profitable": r["bess_ok"], "Fits your size": r["fits"],
    } for r in view]).dropna(axis=1, how="all")
    cc = st.column_config
    money = lambda f="$%.2f": cc.NumberColumn(format=f)
    st.dataframe(df, hide_index=True, use_container_width=True, height=min(600, 42 + 35 * len(df)), column_config={
        "Score": cc.ProgressColumn("Score", min_value=0, max_value=100, format="%d"),
        "kV": cc.NumberColumn(format="%.0f"), "Distance (mi)": cc.NumberColumn(format="%.1f"),
        "Est. injection (MW)": cc.NumberColumn(format="%.0f"), "Est. withdrawal (MW)": cc.NumberColumn(format="%.0f"),
        "Solar capture ($/MWh)": money(), "Solar ($/kW-yr)": money("$%.0f"),
        f"BESS {p.get('hours', 4)}h ($/kW-yr)": money("$%.0f"), "Avg LMP ($/MWh)": money(),
        "Basis to hub ($/MWh)": money(), "Negative hours (%)": cc.NumberColumn(format="%.1f%%")})
    st.download_button("Download node ranking (CSV)", df.to_csv(index=False).encode(), file_name="node_ranking.csv",
                       mime="text/csv", key="signal_g_rank_csv")
    st.caption(
        f"Score = profitability for your project (40) + capacity fit vs {p['mw']:,.0f} MW (25; neutral 10 when voltage is not "
        f"recorded) + distance within the {max_mi}-mile radius (20) + price risk from negative hours and basis (15). Solar "
        "capture = price weighted by a clear-sky solar profile. BESS = one cycle a day at the best windows × capture rate, "
        "plus your other revenue. Injection / withdrawal are screening estimates (voltage class × outlets, less existing "
        "generation and queued MW), not ISO hosting-capacity results."
        + ("" if raw["queue"] else " Load the queue in the I tab to subtract queued MW at each POI."))

    def _pick():
        st.session_state[f"signal_g_node_{market}"] = st.session_state["signal_g_rank_pick"]
        st.session_state["signal_g_autorun"] = True
    opts = list(dict.fromkeys(r["node"] for r in view))
    first = {}
    for r in view:
        first.setdefault(r["node"], r)
    st.selectbox("Open full LMP analysis for", opts, key="signal_g_rank_pick", on_change=_pick,
                 format_func=lambda n: f"#{first[n]['rank']} {n} · {first[n]['substation']} · score {first[n]['score']}")


def render_signal_g(site, dd, eia_loader=None):
    import json

    import plotly.graph_objects as go
    from streamlit_folium import st_folium

    import signal_site_ui as ui

    st.markdown('<div class="section-title">Grid & nodal pricing for this site</div>', unsafe_allow_html=True)
    if not site:
        return
    lat, lon = site["centroid"]
    loc = (dd or {}).get("location") or {}
    state_code = loc.get("state_code") or ""
    if not state_code:
        st.caption("Run site due diligence in **S** so the state and market are detected automatically; "
                   "you can still pick the market below.")

    # ---------- 1. Grid around the site ----------
    c1, c2 = st.columns([1.3, 2])
    with c1:
        radius = st.select_slider("Search radius", [10, 15, 20, 25], value=25, key="signal_g_radius",
                                  format_func=lambda v: f"{v} miles")
    with c2:
        st.caption("Substations and transmission lines from HIFLD, with substation names and operators filled in from "
                   "OpenStreetMap. Lines and substations at 60 kV and above are ranked as possible points of interconnection.")

    with st.spinner("Finding substations and transmission lines around the site…"):
        subs, lines, errs = _cached_assets(site.get("created_utc", ""), json.dumps(site["geometry"]),
                                           list(site["bbox"]), radius)
        osm, osm_err = _cached_osm(round(lat, 5), round(lon, 5), radius)
    subs = merge_substations(subs, osm)
    for e in errs + ([osm_err] if osm_err else []):
        st.caption(f"Note: {e}")
    poi = poi_candidates(subs, lines)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Substations", len(subs))
    k2.metric("Substations 100 kV+", sum(1 for s in subs if (s["max_kv"] or 0) >= 100))
    k3.metric("Line segments", len(lines))
    nearest_hv = next((l for l in lines if (l["voltage_kv"] or 0) >= 100), None)
    k4.metric("Nearest 100 kV+ line", f"{nearest_hv['distance_mi']} mi" if nearest_hv else "None in radius")

    highlight = st.session_state.get("signal_g_highlight")
    st_folium(_poi_map(site, subs, lines, radius, highlight), height=560, use_container_width=True,
              key=f"signal_g_map_{radius}", returned_objects=[])

    if poi:
        st.markdown("**Point-of-interconnection candidates** (higher voltage and shorter gen-tie rank first)")
        st.dataframe(pd.DataFrame(poi).drop(columns=["_score", "lat", "lon"]), use_container_width=True, hide_index=True,
                     column_config={"kV": st.column_config.NumberColumn(format="%.0f"),
                                    "Distance (mi)": st.column_config.NumberColumn(format="%.2f")})
        st.caption("Straight-line distances from the site boundary. Available capacity, breaker positions and upgrade "
                   "costs need a utility / ISO feasibility study; check the I tab for queued projects at the same POI.")
    else:
        st.info("No substations or lines at 60 kV or above were found in this radius. Try 25 miles.")

    # ---------- 2. Market and nodes ----------
    st.markdown('<div class="section-title">Nodal (LMP) pricing</div>', unsafe_allow_html=True)
    proxy_note = ""
    if state_code in MARKET_FOR_STATE:
        default_market = MARKET_FOR_STATE[state_code]
        if state_code == "TX" and lon > -94.4:
            st.caption("East Texas near the Louisiana border may be in MISO or SPP rather than ERCOT; switch the market if so.")
    elif state_code in NON_RTO:
        default_market, _, proxy_note = NON_RTO[state_code]
    elif state_code:
        default_market, _, proxy_note = NON_RTO_WEST
    else:
        default_market = "ERCOT"
    if proxy_note:
        st.info(proxy_note)

    site_sig = (state_code, json.dumps(site["geometry"])[:2000])
    if st.session_state.get("signal_g_market_for") != site_sig:
        st.session_state["signal_g_market"] = default_market
        st.session_state["signal_g_market_for"] = site_sig
        for _k in ("signal_g_result", "signal_g_detail_section", "signal_g_rank", "signal_g_rank_raw"):
            st.session_state.pop(_k, None)

    m1, m2 = st.columns([1, 2])
    with m1:
        market = st.selectbox("Market", MARKETS, key="signal_g_market")
    is_proxy = bool(proxy_note)

    nodes, zone, hub = [], None, None
    node_err = ""
    with st.spinner(f"Resolving {market} pricing nodes near the site…"):
        if market == "ERCOT" and not is_proxy:
            sp_path = settlement_points_file()
            sp_df, sp_names = None, None
            if sp_path:
                try:
                    sp_df = _cached_sp(str(sp_path), sp_path.stat().st_mtime)
                except Exception as exc:
                    node_err = f"Could not read {sp_path.name}: {exc}"
            if sp_df is None:
                try:
                    sp_names = _cached_ercot_names()
                except Exception as exc:
                    node_err = f"ERCOT settlement point list unavailable: {str(exc)[:120]}"
            nodes, zone, hub = resolve_ercot_nodes(subs, sp_df, sp_names, lat, lon)
            resolve_fn = lambda ss, _a=sp_df, _b=sp_names: resolve_ercot_nodes(ss, _a, _b, lat, lon)
            with m2:
                st.caption(("Substations matched to ERCOT resource nodes using **" + sp_path.name + "**.") if sp_df is not None else
                           "No ERCOT Settlement Points file in the repo, so node names are matched from ERCOT's price "
                           "file. Add `Settlement_Points_*.csv` beside app.py for substation-level matching.")
        elif is_proxy:
            proxy = NON_RTO.get(state_code, NON_RTO_WEST)
            hub = proxy[1] if market == proxy[0] else default_hub(market, state_code, lat, lon)
            nodes = [{"node": h, "type": "Proxy hub", "substation": "", "site_substation": "", "distance_mi": None,
                      "kv": "", "zone": "", "hub": hub, "confidence": "Proxy"}
                     for h in [hub] + [x for x in HUBS.get(market, []) if x != hub]]
            resolve_fn = lambda ss, _n=nodes, _h=hub: (_n, None, _h)
            with m2:
                st.caption("No organised market at this site, so only hub prices of the chosen market are offered as a proxy.")
        else:
            hub = default_hub(market, state_code, lat, lon)
            locations = []
            try:
                locations = _cached_gs_locations(market)
            except Exception as exc:
                node_err = str(exc)[:220]
            nodes = resolve_gs_nodes(subs, locations, market, hub)
            resolve_fn = lambda ss, _l=locations, _h=hub: (resolve_gs_nodes(ss, _l, market, _h), None, _h)
            if not nodes:
                nodes = [{"node": h, "type": "Hub / zone", "substation": "", "site_substation": "", "distance_mi": None,
                          "kv": "", "zone": "", "hub": hub, "confidence": "Reference"}
                         for h in [hub] + [x for x in HUBS.get(market, []) if x != hub]]
            with m2:
                st.caption(f"{market} node names come from the latest day-ahead file via gridstatus and are matched to "
                           "nearby substation names. ISOs do not publish node coordinates, so check the match.")
    if node_err:
        st.warning(node_err)

    if is_proxy:
        st.caption("No nodal market here, so every substation is priced at the proxy hub below: the ranking then "
                   "differs only by distance and estimated capacity.")
    render_node_ranking(site, dd, subs, resolve_fn, market, radius, eia_loader)
    st.markdown('<div class="section-title">LMP analysis for one node</div>', unsafe_allow_html=True)

    local = [n for n in nodes if n["confidence"] not in ("Reference", "Proxy")]
    if local:
        with st.expander(f"Pricing nodes matched near the site ({len(local)})", expanded=False):
            st.dataframe(pd.DataFrame([{"Node": n["node"], "Type": n["type"], "Near substation": n["site_substation"],
                                        "ERCOT substation": n["substation"], "Distance (mi)": n["distance_mi"],
                                        "kV": n["kv"], "Zone": n["zone"], "Match": n["confidence"]} for n in local]),
                         use_container_width=True, hide_index=True)
    elif market == "ERCOT" or not is_proxy:
        st.caption("No nearby substation name matched a pricing node; the load zone / hub is used. "
                   "You can type any node name below.")

    def fmt(n):
        d = f" · {n['distance_mi']} mi" if n["distance_mi"] is not None else ""
        via = f" · at {n['site_substation']}" if n["site_substation"] else ""
        return f"{n['node']}  ({n['type']}{via}{d}{' · ' + n['confidence'] + ' match' if n['confidence'] in ('High', 'Medium', 'Low') else ''})"

    n1, n2, n3 = st.columns([2.2, 1.3, 1])
    with n1:
        options = [n["node"] for n in nodes]
        by_node = {n["node"]: n for n in nodes}
        _sel = st.session_state.get(f"signal_g_node_{market}")
        if _sel and _sel not in by_node:
            st.session_state.pop(f"signal_g_node_{market}", None)
        node = st.selectbox("Pricing node", options, format_func=lambda x: fmt(by_node[x]), key=f"signal_g_node_{market}")
        custom = st.text_input("Or type a node / settlement point name", key=f"signal_g_custom_{market}",
                               placeholder="e.g. HB_WEST, DOMINION HUB, ARKANSAS.HUB")
        if custom.strip():
            node = custom.strip()
    with n2:
        hub_opts = [hub] + [h for h in HUBS.get(market, []) if h != hub] if hub else HUBS.get(market, [])
        hub_sel = st.selectbox("Reference hub (for basis)", hub_opts, key=f"signal_g_hub_{market}")
    with n3:
        days = st.selectbox("History", [7, 14, 30, 60], index=2, key="signal_g_days", format_func=lambda d: f"Last {d} days")
    sel = by_node.get(node, {})
    st.session_state["signal_g_highlight"] = sel.get("site_substation") or None

    b1, b2, b3, b4 = st.columns(4)
    with b1:
        duration = st.radio("BESS duration", [2, 4, 6], index=1, horizontal=True, key="signal_g_duration",
                            format_func=lambda h: f"{h}-hour")
    with b2:
        rte = st.slider("Round-trip efficiency", 0.75, 0.95, 0.85, 0.01, key="signal_g_rte")
    with b3:
        capture = st.slider("Capture rate vs perfect foresight", 0.5, 1.0, 0.75, 0.05, key="signal_g_capture",
                            help="Real bidding captures less than the perfect-foresight spread. Your assumption.")
    with b4:
        availability = st.slider("Ancillary availability", 0.5, 1.0, 0.9, 0.05, key="signal_g_avail")

    if st.button("Run LMP analysis", type="primary", key="signal_g_run") or st.session_state.pop("signal_g_autorun", False):
        try:
            with st.spinner(f"Loading {days} days of {market} day-ahead prices for {node} and {hub_sel}…"):
                locs = tuple(dict.fromkeys([node, hub_sel]))
                prices = _cached_prices(market, locs, days)
            if prices.empty or node.upper() not in set(prices["location"].str.upper()):
                st.error(f"No prices were returned for **{node}**. Check the node name, or pick the hub / zone.")
            else:
                up = prices["location"].str.upper()
                node_s = prices[up == node.upper()].groupby("time")["price"].mean().sort_index()
                hub_s = prices[up == hub_sel.upper()].groupby("time")["price"].mean().sort_index() if hub_sel else None
                as_df, as_err = None, ""
                try:
                    with st.spinner("Loading ancillary service prices…"):
                        as_df = _cached_as(market, days)
                except Exception as exc:
                    as_err = str(exc)[:160]
                st.session_state["signal_g_result"] = {
                    "site_sig": site_sig, "market": market, "node": node, "node_type": sel.get("type", "Custom"),
                    "hub": hub_sel, "node_s": node_s, "hub_s": hub_s, "as_df": as_df, "as_err": as_err,
                    "price_source": prices.attrs.get("source", market), "proxy_note": proxy_note if is_proxy else "",
                }
        except Exception as exc:
            st.error(f"Price download failed: {exc}")
            if market == "PJM":
                st.caption("PJM requires PJM_API_KEY in Streamlit Secrets (free from PJM Data Miner 2).")

    res = st.session_state.get("signal_g_result")
    if not res or res.get("site_sig") != site_sig or res["market"] != market:
        st.caption("Pick a node and press **Run LMP analysis** to load day-ahead prices, the BESS strategy and the "
                   "arbitrage vs ancillary comparison.")
        return
    _render_results(res, duration, rte, capture, availability, poi, nodes, go)


def _render_results(res, duration, rte, capture, availability, poi, nodes, go):
    import signal_site_ui as ui

    node_s, hub_s = res["node_s"], res["hub_s"]
    stats = price_stats(node_s, hub_s)
    strategies = {h: bess_strategy(node_s, h, rte, capture) for h in (2, 4, 6)}
    as_rows = as_summary(res["as_df"], res["market"], availability)
    comp = revenue_comparison(strategies, as_rows, duration)
    rec = recommendation(comp, stats, duration)

    st.markdown(f"#### {res['node']}  ·  {res['market']} day-ahead")
    if res.get("proxy_note"):
        st.caption("Proxy market prices - see the note above; not the price this site would settle at.")
    st.caption(f"{stats['start']:%b %d, %Y} to {stats['end']:%b %d, %Y} · {stats['hours']:,} hours · {res['price_source']}")
    a, b, c, d, e, f = st.columns(6)
    a.metric("Average", f"${stats['avg']:.2f}")
    b.metric("Lowest (charge)", f"${stats['min']:.2f}")
    c.metric("Highest (discharge)", f"${stats['max']:.2f}")
    d.metric("Avg daily spread", f"${stats['avg_daily_spread']:.2f}" if stats["avg_daily_spread"] is not None else "-")
    e.metric("Hours <= $0", f"{stats['zero_or_neg_pct']}%", stats["curtailment_risk"] + " curtailment risk", delta_color="off")
    f.metric(f"Basis to {res['hub']}", f"${stats['basis_avg']:.2f}" if "basis_avg" in stats else "-",
             (stats.get("congestion_risk", "") + " congestion") if "basis_avg" in stats else None, delta_color="off")

    # Average daily profile with the selected BESS windows
    mat = hourly_matrix(node_s)
    prof = mat.mean(axis=0)
    strat = strategies.get(duration)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=list(range(1, 25)), y=mat.quantile(0.9), line=dict(width=0), showlegend=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=list(range(1, 25)), y=mat.quantile(0.1), fill="tonexty", fillcolor="rgba(232,57,45,0.12)",
                             line=dict(width=0), name="P10-P90 range"))
    fig.add_trace(go.Scatter(x=list(range(1, 25)), y=prof, mode="lines+markers", name=f"{res['node']} average",
                             line=dict(color=RED, width=3), hovertemplate="HE%{x}: $%{y:.2f}<extra></extra>"))
    if hub_s is not None and len(hub_s):
        fig.add_trace(go.Scatter(x=list(range(1, 25)), y=hourly_matrix(hub_s).mean(axis=0), mode="lines",
                                 name=f"{res['hub']} average", line=dict(color=NAVY, width=1.6, dash="dot")))
    if strat and strat["typical_charge"]:
        c0, c1 = strat["typical_charge"]
        d0, d1 = strat["typical_discharge"]
        fig.add_vrect(x0=c0 - 0.5, x1=c1 + 0.5, fillcolor="rgba(26,127,75,0.13)", line_width=0,
                      annotation_text=f"Charge HE{c0}-{c1}", annotation_position="top left")
        fig.add_vrect(x0=d0 - 0.5, x1=d1 + 0.5, fillcolor="rgba(5,7,20,0.08)", line_width=0,
                      annotation_text=f"Discharge HE{d0}-{d1}", annotation_position="top right")
    fig.update_xaxes(title="Hour ending", dtick=1, range=[0.5, 24.5])
    st.plotly_chart(_plot_layout(fig, f"Average 24-hour price profile with {duration}-hour BESS windows", 430),
                    use_container_width=True)

    t1, t2, t3 = st.tabs(["BESS strategy", "Arbitrage vs ancillary services", "Price history"])
    with t1:
        rows = []
        for h in (2, 4, 6):
            s = strategies[h]
            if not s:
                continue
            rows.append({"Duration": f"{h}-hour", "Typical charge": "HE{}-{}".format(*s["typical_charge"]),
                         "Typical discharge": "HE{}-{}".format(*s["typical_discharge"]),
                         "Avg charge $/MWh": s["avg_charge_price"], "Avg discharge $/MWh": s["avg_discharge_price"],
                         "Avg spread $/MWh": s["avg_spread"], "$/MW-day": s["rev_per_mw_day"],
                         "$/kW-yr (perfect)": s["kw_yr_perfect"], f"$/kW-yr ({int(capture * 100)}% capture)": s["kw_yr_realistic"]})
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            best_h = max((h for h in (2, 4, 6) if strategies[h]), key=lambda h: strategies[h]["kw_yr_realistic"] / h)
            st.markdown(
                f"Each day the cheapest {duration}-hour block is charged and the most expensive later block is discharged "
                f"(one cycle, {int(rte * 100)}% round-trip). **Best value per MWh of storage: {best_h}-hour** "
                f"(${strategies[best_h]['kw_yr_realistic'] / best_h:,.1f}/kWh-yr); longer batteries earn more per kW "
                "but each extra hour captures a narrower spread.")
            if strat:
                dly = strat["daily"]
                fig2 = go.Figure(go.Bar(x=dly["date"], y=dly["revenue"], marker_color=[RED if v > 0 else "#9AA3AF" for v in dly["revenue"]],
                                        hovertemplate="%{x|%b %d}: $%{y:,.0f}/MW-day<extra></extra>"))
                st.plotly_chart(_plot_layout(fig2, f"Daily {duration}-hour arbitrage revenue (perfect foresight, $/MW-day)", 300,
                                             "$/MW-day"), use_container_width=True)
        else:
            st.info("Not enough complete days of prices for the strategy.")
    with t2:
        if comp:
            cdf = pd.DataFrame(comp).drop(columns=["_deep"])
            fig3 = go.Figure(go.Bar(y=cdf["Stream"], x=cdf["$/kW-yr"], orientation="h",
                                    marker_color=[RED if i == 0 else "#C9C2BC" for i in range(len(cdf))],
                                    text=[f"${v:,.0f}" for v in cdf["$/kW-yr"]], textposition="outside"))
            fig3.update_yaxes(autorange="reversed")
            st.plotly_chart(_plot_layout(fig3, f"Indicative annual value, {duration}-hour battery ($/kW-yr)", 120 + 46 * len(cdf), ""),
                            use_container_width=True)
            st.dataframe(cdf, use_container_width=True, hide_index=True)
        st.markdown(rec)
        if not as_rows:
            st.caption(("Ancillary prices not loaded: " + res["as_err"] + ". ") if res.get("as_err") else "")
            if res["market"] in AS_QUALITATIVE:
                st.caption(AS_QUALITATIVE[res["market"]])
        else:
            st.caption(f"Ancillary values = average clearing price × 8,760 h × {int(availability * 100)}% availability, per kW of "
                       "battery power. Historical prices; they do not include the price drop more storage would cause.")
    with t3:
        fig4 = go.Figure()
        fig4.add_trace(go.Scatter(x=node_s.index, y=node_s.values, name=res["node"], line=dict(color=RED, width=1.4)))
        if hub_s is not None and len(hub_s):
            fig4.add_trace(go.Scatter(x=hub_s.index, y=hub_s.values, name=res["hub"], line=dict(color=NAVY, width=1, dash="dot")))
        st.plotly_chart(_plot_layout(fig4, "Hourly day-ahead price", 360), use_container_width=True)
        hm = go.Figure(go.Heatmap(z=mat.values, x=list(range(1, 25)), y=[d.strftime("%b %d") for d in mat.index],
                                  colorscale=[[0, "#2F5DA8"], [0.5, "#FBF9F7"], [1, "#E8392D"]], zmid=float(np.nanmedian(mat.values)),
                                  hovertemplate="%{y} HE%{x}: $%{z:.2f}<extra></extra>", colorbar=dict(title="$/MWh")))
        hm.update_xaxes(title="Hour ending", dtick=1)
        st.plotly_chart(_plot_layout(hm, "Price heatmap (day × hour)", 120 + 14 * len(mat), ""), use_container_width=True)

    hourly = pd.DataFrame({"node": node_s})
    if hub_s is not None:
        hourly["hub"] = hub_s
    full = dict(res, stats=stats, strategies=strategies, comparison=comp, recommendation=rec, duration=duration,
                rte=rte, capture=capture, availability=availability, poi=poi, nodes=nodes, hourly=hourly)
    try:
        st.session_state["signal_g_detail_section"] = report_section(full)
        _write_g_section()
        st.success("Added to the site report and Excel workbook (rebuild the exports in **S** to include it).")
    except Exception as exc:
        st.caption(f"Report section not updated: {exc}")
    st.download_button("Download hourly prices (CSV)", hourly.to_csv().encode(), file_name=f"{res['node']}_DAM_prices.csv",
                       mime="text/csv", key="signal_g_csv")
