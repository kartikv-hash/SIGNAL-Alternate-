"""SIGNAL L - Land & real estate for the active site: every parcel, APN, owner, all parcel fields and land cost.

Parcel sources (best available, in order):
  * Texas  - TxGIO StratMap statewide land parcels (free, with boundaries, appraisal-district values)
  * North Carolina - NC OneMap statewide parcels (free, with boundaries, county tax values)
  * Every state - Parceled API (PARCELED_API_KEY), queried at points spread across the site boundary;
    in TX / NC it can also enrich the free records.

Land cost benchmarks:
  * Assessor / appraisal land value per acre for the site's own parcels
  * Median assessed land value per acre of large parcels within a few miles (TX / NC layers)
  * USDA NASS: county average value of farmland & buildings ($/acre, Census of Agriculture) and the
    state cropland / pasture value ($/acre, annual survey) - needs a free NASS_API_KEY
  * Your own $/acre override

Keep this file beside app.py.
"""

import html
import io
import json
import math
import os
import re
from datetime import datetime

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
PALETTE = ["#2F80ED", "#F2A900", "#1A7F4B", "#8E44AD", "#E67E22", "#16A085", "#C0392B", "#34495E", "#D35400", "#7F8C8D"]

STATE_LAYERS = {
    "TX": {"url": "https://feature.geographic.texas.gov/arcgis/rest/services/Parcels/stratmap_land_parcels_48_most_recent/MapServer/0",
           "fallbacks": ["https://feature.geographic.texas.gov/arcgis/rest/services/Parcels/stratmap25_land_parcels_48/MapServer/0",
                         "https://feature.geographic.texas.gov/arcgis/rest/services/Parcels/stratmap24_land_parcels_48/MapServer/0"],
           "source": "TxGIO StratMap Land Parcels (county appraisal districts)",
           "map": {"apn": ["prop_id", "geo_id"], "owner": ["owner_name"], "care_of": ["name_care"],
                   "situs": ["situs_addr"], "mail": ["mail_addr"], "mail_parts": ["mail_line1", "mail_line2", "mail_city", "mail_stat", "mail_zip"],
                   "acres": ["legal_area", "gis_area"], "land_value": ["land_value"], "imp_value": ["imp_value"],
                   "total_value": ["mkt_value"], "sale_date": ["date_acq"], "land_use": ["loc_land_use", "stat_land_use"],
                   "county": ["county"], "tax_year": ["tax_year"], "legal": ["legal_desc"]}},
    "NC": {"url": "https://services.gis.nc.gov/secure/rest/services/NC1Map_Parcels/MapServer/1",
           "fallbacks": ["https://services.nconemap.gov/secure/rest/services/NC1Map_Parcels/MapServer/1",
                         "https://services.gis.nc.gov/secure/rest/services/NC1Map_Parcels/FeatureServer/1"],
           "source": "NC OneMap statewide parcels (county tax records)",
           "map": {"apn": ["parno", "nparno", "altparno"], "owner": ["ownname"], "care_of": ["ownname2"],
                   "situs": ["siteadd"], "mail": ["mailadd"], "mail_parts": ["mcity", "mstate", "mzip"],
                   "acres": ["gisacres", "recareano"], "land_value": ["landval"], "imp_value": ["improvval"],
                   "total_value": ["parval"], "present_use_value": ["presentval"], "sale_date": ["saledate", "saledatetx"],
                   "land_use": ["parusedesc", "parusecode"], "county": ["cntyname"], "legal": ["legdecfull"],
                   "owner_type": ["owntype"]}},
}

# Field aliases for Parceled (schema discovered at run time) and other generic records.
ALIASES = {
    "apn": ["apn", "parcelnumber", "assessorparcelnumber", "parcelid", "parcelno", "pin", "parno", "propid", "geoid", "taxid", "accountnumber"],
    "owner": ["ownername", "owner", "owner1", "ownername1", "primaryowner", "ownname", "ownerfullname"],
    "care_of": ["owner2", "ownername2", "secondaryowner", "careof", "namecare"],
    "situs": ["situsaddress", "siteaddress", "propertyaddress", "address", "fulladdress", "situs"],
    "mail": ["mailingaddress", "mailaddress", "owneraddress", "mailingfulladdress", "mailaddr"],
    "mail_city": ["mailingcity", "mailcity", "ownercity"], "mail_state": ["mailingstate", "mailstate", "ownerstate"],
    "mail_zip": ["mailingzip", "mailzip", "ownerzip", "mailingzipcode"],
    "acres": ["acres", "acreage", "lotacres", "gisacres", "calcacres", "deededacres", "legalarea", "landacres", "totalacres"],
    "sqft": ["lotsizesqft", "lotsqft", "landsqft", "lotsize", "areasqft"],
    "land_value": ["landvalue", "assessedlandvalue", "marketlandvalue", "appraisedlandvalue", "landval", "landmarketvalue"],
    "imp_value": ["improvementvalue", "assessedimprovementvalue", "buildingvalue", "impvalue", "improvval"],
    "total_value": ["marketvalue", "totalvalue", "totalmarketvalue", "appraisedvalue", "assessedvalue", "totalassessedvalue", "parval", "mktvalue", "justvalue"],
    "sale_date": ["lastsaledate", "saledate", "recordingdate", "deeddate", "transferdate", "dateacq"],
    "sale_price": ["lastsaleprice", "saleprice", "saleamount", "deedamount", "transferprice", "considerationamount"],
    "zoning": ["zoning", "zoningcode", "zoningdescription", "zone"],
    "land_use": ["landuse", "landusedescription", "usecode", "propertyuse", "propertytype", "landusecode", "parusedesc", "statlanduse"],
    "county": ["county", "countyname", "cntyname"],
    "tax_year": ["taxyear", "assessmentyear", "assessedyear"],
    "legal": ["legaldescription", "legaldesc", "legal"],
}


def _norm(k):
    return re.sub(r"[^a-z0-9]", "", str(k).lower())


def _num(v):
    try:
        f = float(str(v).replace(",", "").replace("$", ""))
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _secret(name):
    try:
        v = str(st.secrets.get(name, "")).strip().strip("\"'") if st else ""
    except Exception:
        v = ""
    return v or os.environ.get(name, "")


def _hav(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 3958.8 * math.asin(math.sqrt(a))


def _fmt_date(v):
    if v in (None, "", 0):
        return ""
    if isinstance(v, (int, float)) and v > 1e10:  # ArcGIS epoch ms
        return datetime.utcfromtimestamp(v / 1000).strftime("%Y-%m-%d")
    t = pd.to_datetime(str(v), errors="coerce")
    return t.strftime("%Y-%m-%d") if pd.notna(t) else str(v)


def flatten(value, parent=""):
    flat = {}
    if isinstance(value, dict):
        for k, v in value.items():
            label = f"{parent}.{k}" if parent else str(k)
            if isinstance(v, dict):
                flat.update(flatten(v, label))
            elif isinstance(v, list):
                if v and all(not isinstance(x, (dict, list)) for x in v):
                    flat[label] = ", ".join(map(str, v))
                elif v and isinstance(v[0], dict):
                    flat.update(flatten(v[0], label))
            elif v is not None and str(v).strip() not in ("", "None", "null"):
                flat[label] = v
    return flat


def _pick(flat, names):
    lookup = {}
    for k, v in flat.items():
        lookup.setdefault(_norm(k.split(".")[-1]), v)
        lookup.setdefault(_norm(k), v)
    for n in names:
        v = lookup.get(_norm(n))
        if v not in (None, "", " "):
            return v
    return None


# ============================================================
# STATEWIDE PARCEL LAYERS (TX, NC)
# ============================================================

def arcgis_query(urls, bbox, out_fields="*", geometry=True, timeout=40):
    """Envelope query that tries several request styles, because some ArcGIS servers reject
    POST, paging or generalisation parameters ("Requested operation is not supported")."""
    minx, miny, maxx, maxy = bbox
    base = {"where": "1=1", "geometry": f"{minx},{miny},{maxx},{maxy}", "geometryType": "esriGeometryEnvelope",
            "inSR": "4326", "spatialRel": "esriSpatialRelIntersects", "outFields": out_fields,
            "returnGeometry": "true" if geometry else "false", "outSR": "4326", "f": "json"}
    styles = [("get", base), ("post", base),
              ("get", {**base, "outFields": "*"}),
              ("get", {k: v for k, v in base.items() if k != "outSR"})]
    errors = []
    for url in urls:
        for method, params in styles:
            try:
                if method == "get":
                    r = requests.get(url.rstrip("/") + "/query", params=params, headers=sg.HEADERS, timeout=timeout)
                else:
                    r = requests.post(url.rstrip("/") + "/query", data=params, headers=sg.HEADERS, timeout=timeout)
                r.raise_for_status()
                body = r.json()
                if "error" in body:
                    err = body["error"]
                    errors.append(f"{url.split('/services/')[-1]} {method.upper()}: {err.get('message')} {err.get('details') or ''}".strip())
                    continue
                feats = []
                for f in body.get("features") or []:
                    g = sg._esri_geometry(f.get("geometry")) if geometry else None
                    feats.append({"attributes": f.get("attributes") or {}, "geometry": g})
                return feats, bool(body.get("exceededTransferLimit")), url
            except Exception as exc:
                errors.append(f"{url.split('/services/')[-1]} {method.upper()}: {str(exc)[:100]}")
    # Query is switched off on some public map services (TxGIO); "identify" uses the Map capability instead.
    for url in urls:
        try:
            feats, trunc = arcgis_identify(url, bbox, geometry, timeout)
            return feats, trunc, url + " (identify)"
        except Exception as exc:
            errors.append(f"{url.split('/services/')[-1]} identify: {str(exc)[:100]}")
    raise RuntimeError("; ".join(errors[:2] + errors[-2:]))


def arcgis_identify(layer_url, bbox, geometry=True, timeout=40):
    root, layer_id = layer_url.rstrip("/").rsplit("/", 1)
    minx, miny, maxx, maxy = bbox
    w = 1000
    h = max(200, int(w * (maxy - miny) / max(maxx - minx, 1e-9)))
    params = {"geometry": f"{minx},{miny},{maxx},{maxy}", "geometryType": "esriGeometryEnvelope", "sr": "4326",
              "layers": f"all:{layer_id}", "tolerance": "0", "mapExtent": f"{minx},{miny},{maxx},{maxy}",
              "imageDisplay": f"{w},{min(h, 4000)},96", "returnGeometry": "true" if geometry else "false",
              "f": "json"}
    r = requests.get(root + "/identify", params=params, headers=sg.HEADERS, timeout=timeout)
    r.raise_for_status()
    body = r.json()
    if "error" in body:
        err = body["error"]
        raise RuntimeError(f"{err.get('message')} {err.get('details') or ''}")
    feats = []
    for res in body.get("results") or []:
        attrs = {k: (None if str(v) in ("Null", "") else v) for k, v in (res.get("attributes") or {}).items()}
        g = sg._esri_geometry(res.get("geometry")) if geometry else None
        feats.append({"attributes": attrs, "geometry": g})
    return feats, len(feats) >= 2000


def state_parcels(site, state_code, buffer_mi=0.0):
    cfg = STATE_LAYERS[state_code]
    feats, truncated, used = arcgis_query([cfg["url"]] + cfg.get("fallbacks", []), site["bbox"])
    out = []
    for f in feats:
        a = f["attributes"]
        if not f.get("geometry") or not f["geometry"].get("parts"):
            continue
        rings = f["geometry"]["parts"]
        rec = {k: _pick(a, v) for k, v in cfg["map"].items() if k != "mail_parts"}
        mail_parts = [str(a.get(c) or a.get(c.upper()) or "").strip() for c in cfg["map"].get("mail_parts", [])]
        if rec.get("mail") and any(mail_parts):
            rec["mail"] = f"{rec['mail']}, " + " ".join(p for p in mail_parts if p)
        elif any(mail_parts):
            rec["mail"] = " ".join(p for p in mail_parts if p)
        rec.update(rings=rings, raw=dict(a), source=cfg["source"])
        out.append(rec)
    return out, truncated


def nearby_benchmark(site, state_code, radius_mi=3.0, min_acres=10):
    """Median assessed land value per acre of large parcels around the site (TX / NC layers)."""
    cfg = STATE_LAYERS[state_code]
    m = cfg["map"]
    fields = ",".join(dict.fromkeys(m["acres"] + m["land_value"] + m["total_value"] + m["land_use"] + m["apn"]))
    lat, lon = site["centroid"]
    dlat = radius_mi / 69.0
    dlon = radius_mi / (69.0 * max(math.cos(math.radians(lat)), 0.1))
    feats, _, _ = arcgis_query([cfg["url"]] + cfg.get("fallbacks", []), (lon - dlon, lat - dlat, lon + dlon, lat + dlat),
                               out_fields=fields, geometry=False)
    vals = []
    for f in feats:
        a = f.get("attributes") or {}
        acres = _num(_pick(a, m["acres"]))
        land = _num(_pick(a, m["land_value"]))
        if acres and acres >= min_acres and land and land > 0:
            vals.append(land / acres)
    if len(vals) < 3:
        raise RuntimeError(f"only {len(vals)} parcels of {min_acres}+ acres with land values within {radius_mi:.0f} mi "
                           f"({len(feats)} parcels returned)")
    s = pd.Series(vals)
    return {"median": round(float(s.median()), 0), "p25": round(float(s.quantile(0.25)), 0),
            "p75": round(float(s.quantile(0.75)), 0), "n": len(vals), "radius_mi": radius_mi, "min_acres": min_acres}


# ============================================================
# PARCELED (every state)
# ============================================================

def sample_points(site, n=16):
    """Up to n points spread inside the site boundary (always includes the centroid)."""
    rings = sg.polygon_rings(site["geometry"])
    minx, miny, maxx, maxy = site["bbox"]
    pts = [tuple(site["centroid"])]
    k = max(2, int(math.sqrt(n * 1.6)))
    for i in range(k):
        for j in range(k):
            x = minx + (i + 0.5) * (maxx - minx) / k
            y = miny + (j + 0.5) * (maxy - miny) / k
            if sg._point_in_rings(x, y, rings):
                pts.append((y, x))
    if len(pts) > n:
        step = len(pts) / n
        pts = [pts[int(i * step)] for i in range(n)]
    return pts


def _geometry_from_flat(flat):
    for k, v in flat.items():
        if not isinstance(v, str):
            continue
        s = v.strip()
        if s.startswith("{") and '"coordinates"' in s:
            try:
                g = json.loads(s)
                g = g.get("geometry", g)
                if g.get("type") == "Polygon":
                    return g["coordinates"]
                if g.get("type") == "MultiPolygon":
                    return [r for poly in g["coordinates"] for r in poly]
            except Exception:
                pass
        if s.upper().startswith(("POLYGON", "MULTIPOLYGON")):
            rings = re.findall(r"\(([-\d.\s,]+)\)", s)
            out = []
            for ring in rings:
                pts = [tuple(map(float, p.split()[:2])) for p in ring.split(",") if p.strip()]
                if len(pts) >= 3:
                    out.append(pts)
            if out:
                return out
    return None


def parceled_record(payload):
    """Normalise one Parceled getParcel payload."""
    data = (payload.get("data") or {}).get("getParcel") or {}
    if not isinstance(data, dict) or not data:
        return None
    flat = flatten(data)
    rec = {k: _pick(flat, v) for k, v in ALIASES.items()}
    if rec.get("acres") is None and _num(rec.get("sqft")):
        rec["acres"] = round(_num(rec["sqft"]) / 43560, 2)
    parts = [rec.get("mail"), rec.get("mail_city"), rec.get("mail_state"), rec.get("mail_zip")]
    if any(parts[1:]) and rec.get("mail") and str(rec.get("mail_city") or "") not in str(rec["mail"]):
        rec["mail"] = ", ".join(str(p) for p in parts if p)
    rec["rings"] = _geometry_from_flat(flat)
    rec["raw"] = flat
    rec["source"] = "Parceled"
    if not rec.get("apn"):
        rec["apn"] = _pick(flat, ["parcel.parcelId", "parcelId"])
    return rec if rec.get("apn") or rec.get("owner") else None


def parceled_parcels(site, lookup, api_key, n=16, progress=None):
    found, errors = {}, []
    pts = sample_points(site, n)
    for i, (lat, lon) in enumerate(pts):
        if progress:
            progress(i / len(pts))
        try:
            rec = parceled_record(lookup(lat, lon, api_key))
        except Exception as exc:
            errors.append(str(exc)[:160])
            if "credit" in str(exc).lower() or "auth" in str(exc).lower():
                break
            continue
        if not rec:
            continue
        key = _norm(rec.get("apn") or rec.get("owner"))
        if key in found:
            found[key]["hits"] += 1
            continue
        rec["hits"] = 1
        rec["point"] = (lat, lon)
        found[key] = rec
    recs = list(found.values())
    total = sum(r["hits"] for r in recs) or 1
    for r in recs:
        r["share_pct"] = round(100 * r["hits"] / total, 0)
    return recs, errors, len(pts)


# ============================================================
# USDA NASS LAND VALUES
# ============================================================

NASS = "https://quickstats.nass.usda.gov/api/api_GET/"


def _nass(key, **params):
    r = requests.get(NASS, params={"key": key, "format": "JSON", **params}, headers=sg.HEADERS, timeout=30)
    if r.status_code == 401:
        raise RuntimeError("NASS rejected the API key")
    r.raise_for_status()
    rows = r.json().get("data") or []
    out = []
    for row in rows:
        v = _num(row.get("Value"))
        if v:
            out.append((int(row.get("year") or 0), v, row))
    return sorted(out, key=lambda x: -x[0])


def nass_land_values(key, state_code, county):
    out = {}
    cname = re.sub(r"\s+(county|parish|borough)$", "", str(county or ""), flags=re.I).upper()
    try:
        rows = _nass(key, source_desc="CENSUS", sector_desc="ECONOMICS", commodity_desc="AG LAND",
                     short_desc="AG LAND, INCL BUILDINGS - ASSET VALUE, MEASURED IN $ / ACRE",
                     agg_level_desc="COUNTY", state_alpha=state_code, county_name=cname, domain_desc="TOTAL")
        if rows:
            out["county"] = {"value": rows[0][1], "year": rows[0][0],
                             "label": f"{cname.title()} County farmland & buildings (USDA Census of Agriculture {rows[0][0]})"}
    except Exception as exc:
        out["county_error"] = str(exc)[:120]
    for item, label in [("AG LAND, CROPLAND - ASSET VALUE, MEASURED IN $ / ACRE", "cropland"),
                        ("AG LAND, PASTURELAND - ASSET VALUE, MEASURED IN $ / ACRE", "pasture")]:
        try:
            rows = _nass(key, source_desc="SURVEY", commodity_desc="AG LAND", short_desc=item,
                         agg_level_desc="STATE", state_alpha=state_code, freq_desc="ANNUAL")
            if rows:
                out[label] = {"value": rows[0][1], "year": rows[0][0],
                              "label": f"{sg.STATE_NAMES.get(state_code, state_code)} {label} (USDA land values survey {rows[0][0]})"}
        except Exception as exc:
            out[f"{label}_error"] = str(exc)[:120]
    return out


# ============================================================
# ANALYSIS
# ============================================================

def finish_parcels(parcels, site):
    """Acres inside the site, $/acre, display fields."""
    site_acres = site["acres"]
    for i, p in enumerate(parcels):
        p["acres"] = _num(p.get("acres"))
        for k in ("land_value", "imp_value", "total_value", "sale_price", "present_use_value"):
            p[k] = _num(p.get(k))
        if p.get("rings"):
            p["in_site_acres"] = round(sg.area_in_site_acres(site, p["rings"], samples=60), 1)
            if not p["acres"]:
                p["acres"] = round(sg.site_area_acres({"type": "Polygon", "coordinates": [p["rings"][0]]}), 1)
        else:
            p["in_site_acres"] = round(site_acres * (p.get("share_pct") or 0) / 100, 1) if p.get("share_pct") else None
        p["land_per_acre"] = round(p["land_value"] / p["acres"], 0) if p["land_value"] and p["acres"] else None
        p["total_per_acre"] = round(p["total_value"] / p["acres"], 0) if p["total_value"] and p["acres"] else None
        p["sale_per_acre"] = round(p["sale_price"] / p["acres"], 0) if p.get("sale_price") and p["acres"] else None
        p["sale_date"] = _fmt_date(p.get("sale_date"))
        p["color"] = PALETTE[i % len(PALETTE)]
    parcels = [p for p in parcels if p.get("in_site_acres") is None or p["in_site_acres"] >= 0.05]
    parcels.sort(key=lambda p: -(p.get("in_site_acres") or 0))
    return parcels


# USDA NASS "Land Values 2026 Summary" (released July 31, 2026), state averages in $/acre:
# (farm real estate incl. buildings, cropland, pasture). Used when no county value is available.
# Update each August from https://www.nass.usda.gov (Land Values Summary).
STATE_LAND_VALUES_YEAR = 2026
STATE_LAND_VALUES = {
    "AL": (4250, 4650, 3500), "AR": (4350, 3850, 3500), "AZ": (4300, 8300, 980), "CA": (14100, 18430, 4250),
    "CO": (2360, 2960, 1200), "CT": (14600, 23200, 13000), "DE": (9700, 9550, 7800), "FL": (9150, 11100, 7650),
    "GA": (4950, 4670, 5100), "IA": (10100, 10700, 3800), "ID": (4750, 6170, 2500), "IL": (9250, 10200, 4300),
    "IN": (9150, 8600, 2850), "KS": (3200, 3540, 2400), "KY": (5600, 6630, 4050), "LA": (3950, 3660, 3600),
    "MA": (15200, 26600, 15400), "MD": (9950, 9250, 8300), "ME": (3400, 4700, 2700), "MI": (7000, 6600, 3200),
    "MN": (6950, 7300, 2400), "MO": (5200, 5310, 2850), "MS": (3650, 4060, 3310), "MT": (1260, 1350, 940),
    "NC": (5750, 5580, 6380), "ND": (2450, 2800, 1200), "NE": (4400, 6960, 1590), "NH": (6670, 10100, 8120),
    "NJ": (17000, 17100, 15600), "NM": (735, 2090, 650), "NV": (1230, 3090, 870), "NY": (4500, 4150, 2040),
    "OH": (9650, 10100, 4250), "OK": (2620, 2560, 2200), "OR": (3880, 4540, 1120), "PA": (8700, 9800, 4350),
    "RI": (23600, 34300, 17500), "SC": (4900, 4100, 4500), "SD": (3100, 4770, 1400), "TN": (6500, 6400, 5910),
    "TX": (3100, 2790, 2420), "UT": (3650, 6040, 2000), "VA": (6300, 6400, 5430), "VT": (4490, 4450, 2920),
    "WA": (3800, 3540, 980), "WI": (6700, 7600, 3500), "WV": (3640, 4400, 2400), "WY": (1030, 2080, 770),
}


def land_cost(site, parcels, bench, nass, override=None, state_code=None):
    """Benchmarks in $/acre and the resulting cost for the site acreage."""
    acres = site["acres"]
    rows = []
    vals = [(p["land_per_acre"], p.get("in_site_acres") or 0) for p in parcels if p.get("land_per_acre")]
    if vals:
        w = sum(a for _, a in vals) or len(vals)
        avg = sum(v * (a or 1) for v, a in vals) / (w if w else 1)
        rows.append(("Assessed land value of the site's parcels (area-weighted)", round(avg, 0), "County assessor / appraisal district"))
    sales = [p["sale_per_acre"] for p in parcels if p.get("sale_per_acre") and p.get("acres", 0) >= 5]
    if sales:
        rows.append(("Last recorded sale price of the site's parcels", round(sum(sales) / len(sales), 0), "Recorded sale (Parceled)"))
    if bench:
        rows.append((f"Median assessed land value, {bench['n']} parcels of {bench['min_acres']}+ ac within {bench['radius_mi']:.0f} mi",
                     bench["median"], "Statewide parcel layer"))
    for k in ("county", "cropland", "pasture"):
        if nass and k in nass:
            rows.append((nass[k]["label"], round(nass[k]["value"], 0), "USDA NASS Quick Stats"))
    sv = STATE_LAND_VALUES.get(str(state_code or "").upper())
    if sv and not any(nass and k in nass for k in ("county", "cropland", "pasture")):
        state = sg.STATE_NAMES.get(str(state_code).upper(), state_code)
        src = f"USDA NASS Land Values {STATE_LAND_VALUES_YEAR} Summary (state average)"
        rows.append((f"{state} pasture, state average {STATE_LAND_VALUES_YEAR}", sv[2], src))
        rows.append((f"{state} farm real estate (land + buildings), state average {STATE_LAND_VALUES_YEAR}", sv[0], src))
        rows.append((f"{state} cropland, state average {STATE_LAND_VALUES_YEAR}", sv[1], src))
    if override:
        rows.append(("Your $/acre", round(override, 0), "User input"))
    if not rows:
        return {"rows": [], "acres": acres}
    values = sorted(v for _, v, _ in rows)
    n = len(values)
    mid = override if override else (values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2)
    return {"rows": rows, "acres": acres, "low": values[0], "mid": round(mid, 0), "high": values[-1],
            "cost_low": round(values[0] * acres, -3), "cost_mid": round(mid * acres, -3), "cost_high": round(values[-1] * acres, -3)}


STATE_NOTES = {
    "TX": "Texas: minerals are often severed from the surface; get a mineral and title search and consider a surface-use / "
          "accommodation agreement. Agricultural (1-d-1) valuation ends on change of use and triggers a rollback tax "
          "(3 prior years plus interest), usually negotiated as a seller or buyer cost. Texas does not require sale prices "
          "to be disclosed, so assessor values are the main public benchmark.",
    "NC": "North Carolina: land in present-use value (PUV) loses it on conversion and owes deferred taxes for the current "
          "and 3 prior years plus interest; check 'presentval' on the parcel and agree who pays.",
    "SC": "South Carolina: agricultural-use land converted to another use owes rollback taxes (up to 5 years); confirm "
          "the parcel's assessment class with the county assessor.",
    "GA": "Georgia: parcels in a Conservation Use (CUVA) covenant carry a breach penalty if converted before the 10-year "
          "covenant ends; check the covenant start year with the county tax assessor.",
    "AL": "Alabama: current-use valued land converted to another use owes a recapture of the tax difference (up to 3 years).",
    "NM": "New Mexico: much of the land is federal (BLM) or State Trust land rather than private. BLM land needs a "
          "right-of-way grant (form SF-299 to the BLM field office) with BLM's per-acre rent and capacity fee; State Trust "
          "land is leased through the New Mexico State Land Office's renewable-energy leasing. In the Permian Basin, oil "
          "and gas leases, wells, pipelines and split mineral estates are common, so get a mineral and title search early.",
}


# ============================================================
# LAND OWNERSHIP (federal / state / private), every state, free
# ============================================================

SMA_LAYER = "https://gis.blm.gov/arcgis/rest/services/lands/BLM_Natl_SMA_LimitedScale/MapServer/1"
SMA_SOURCE = "BLM national Surface Management Agency layer"
SMA_AGENCY = {
    "BLM": "Federal - Bureau of Land Management", "USFS": "Federal - Forest Service", "NPS": "Federal - National Park Service",
    "FWS": "Federal - Fish & Wildlife Service", "BOR": "Federal - Bureau of Reclamation", "BIA": "Tribal / Bureau of Indian Affairs",
    "DOD": "Federal - Department of Defense", "DOE": "Federal - Department of Energy", "USACE": "Federal - Army Corps of Engineers",
    "OTHFE": "Federal - other agency", "ST": "State land", "SLB": "State land board / trust land", "LG": "Local government",
    "PVT": "Private", "PRI": "Private", "UND": "Private", "UNK": "Private",
}
# BLM's layer codes most private land as UND ("undetermined") or leaves it blank. Those areas are
# reported together as "Private (not federal, state or tribal)", computed as the rest of the site,
# which also avoids measuring the huge statewide UND polygons.
PRIVATE_CODES = {"PVT", "PRI", "UND", "UNK", ""}
LAND_RESULT_VERSION = 2   # bump when the land result format changes, so saved results are rebuilt
SMA_COLOR = {"Federal": "#E0A100", "Tribal": "#8E44AD", "State": "#2F80ED", "Local": "#16A085", "Private": "#1A7F4B",
             "Undetermined": "#7F8C8D"}


def _sma_label(code):
    c = str(code or "").strip().upper()
    if c in SMA_AGENCY:
        return SMA_AGENCY[c]
    if c.startswith("S"):
        return f"State land ({c})"
    return f"Other ({c})" if c else "Undetermined"


def _sma_group(label):
    for g in ("Federal", "Tribal", "State", "Local", "Private", "Undetermined"):
        if label.startswith(g):
            return g
    return "Undetermined"


def land_ownership(site):
    """Acres of the site by surface manager (BLM, Forest Service, State, Tribal, ...). Land that the
    layer does not map as public is reported as private (the layer leaves most private land blank)."""
    minx, miny, maxx, maxy = site["bbox"]
    params = {"where": "1=1", "geometry": f"{minx},{miny},{maxx},{maxy}", "geometryType": "esriGeometryEnvelope",
              "inSR": "4326", "spatialRel": "esriSpatialRelIntersects", "outSR": "4326", "f": "json",
              "outFields": "ADMIN_AGENCY_CODE,ADMIN_DEPT_CODE,ADMIN_UNIT_NAME,ADMIN_ST",
              "returnGeometry": "true", "maxAllowableOffset": "0.00005", "resultRecordCount": "500"}
    body = None
    errors = []
    for p in (params, {k: v for k, v in params.items() if k not in ("maxAllowableOffset", "resultRecordCount")}):
        try:
            r = requests.get(SMA_LAYER + "/query", params=p, headers=sg.HEADERS, timeout=45)
            r.raise_for_status()
            body = r.json()
            if "error" in body:
                errors.append(str(body["error"].get("message")))
                body = None
                continue
            break
        except Exception as exc:
            errors.append(str(exc)[:120])
    if body is None:
        raise RuntimeError("Land ownership layer unavailable: " + "; ".join(errors[:2]))
    groups = {}
    for f in body.get("features") or []:
        a = f.get("attributes") or {}
        g = sg._esri_geometry(f.get("geometry"))
        if not g or not g.get("parts"):
            continue
        if str(a.get("ADMIN_AGENCY_CODE") or "").strip().upper() in PRIVATE_CODES:
            continue
        label = _sma_label(a.get("ADMIN_AGENCY_CODE"))
        acres = sg.area_in_site_acres(site, g["parts"], samples=60)
        if acres < 0.05:
            continue
        d = groups.setdefault(label, {"label": label, "group": _sma_group(label), "acres": 0.0, "units": set(), "rings": []})
        d["acres"] += acres
        if a.get("ADMIN_UNIT_NAME"):
            d["units"].add(str(a["ADMIN_UNIT_NAME"]).strip())
        d["rings"].extend(g["parts"])
    total = site["acres"]
    public = sum(d["acres"] for d in groups.values() if d["group"] != "Private")
    mapped_private = sum(d["acres"] for d in groups.values() if d["group"] == "Private")
    rest = max(total - public - mapped_private, 0.0)
    if rest >= 0.05:
        d = groups.setdefault("Private", {"label": "Private (not federal, state or tribal)", "group": "Private", "acres": 0.0,
                                          "units": set(), "rings": []})
        d["acres"] += rest
    rows = []
    for d in sorted(groups.values(), key=lambda d: -d["acres"]):
        d["acres"] = round(min(d["acres"], total), 1)
        d["pct"] = round(100 * d["acres"] / total, 1) if total else 0
        d["units"] = ", ".join(sorted(d["units"]))[:160]
        d["color"] = SMA_COLOR.get(d["group"], "#7F8C8D")
        rows.append(d)
    return {"rows": rows, "source": SMA_SOURCE,
            "public_pct": round(100 * public / total, 1) if total else 0,
            "note": "Private acreage is the part of the site that BLM's layer does not map as federal, state or tribal land."}


def ownership_guidance(own):
    tips = []
    groups = {r["group"]: r for r in own.get("rows", [])}
    if "Federal" in groups:
        tips.append("**Federal land:** a BLM (or other agency) right-of-way grant is needed instead of a private lease. "
                    "Start with a pre-application meeting at the local BLM field office, then file form SF-299. "
                    "Expect NEPA review and BLM's per-acre rent plus a capacity fee.")
    if "State" in groups:
        tips.append("**State land:** state trust land is leased through the state land office (for example, the New Mexico "
                    "State Land Office or the Texas General Land Office), usually by application or competitive bid.")
    if "Tribal" in groups:
        tips.append("**Tribal land:** leases need the tribe's consent and Bureau of Indian Affairs approval.")
    if "Private" in groups:
        tips.append("**Private land:** find the owners in the parcel list (or the county assessor's records) for option-to-lease or purchase talks.")
    return tips


def county_links(county, state_name):
    q = lambda s: "https://www.google.com/search?q=" + requests.utils.quote(s)
    return [("County assessor / appraisal district parcel search", q(f"{county} {state_name} property appraiser assessor parcel search")),
            ("County register of deeds / recorder (deeds, easements)", q(f"{county} {state_name} register of deeds recorder online search")),
            ("County GIS parcel viewer", q(f"{county} {state_name} GIS parcel viewer")),
            ("State business registry (owner LLCs)", q(f"{state_name} secretary of state business entity search"))]


def outreach_letter(p, site, company="Sunstripe"):
    owner = p.get("owner") or "Property Owner"
    return (f"{datetime.now():%B %d, %Y}\n\n{owner}\n{p.get('mail') or ''}\n\n"
            f"Re: Parcel {p.get('apn') or ''}{' - ' + str(p.get('situs')) if p.get('situs') else ''}\n\n"
            f"Dear {owner.title() if owner.isupper() else owner},\n\n"
            f"{company} is evaluating land in {p.get('county') or 'your county'} for a renewable energy project. Your parcel "
            f"({p.get('acres') or '?'} acres) is within the area we are studying, and we would like to discuss a long-term "
            "land lease or purchase option on terms that work for you.\n\n"
            "Leases for projects like this typically provide steady annual payments for 20-40 years while you keep ownership "
            "of the land. There is no cost or obligation to talk with us.\n\n"
            "Could we set up a short call or visit at a time convenient to you?\n\n"
            f"Sincerely,\n\n[Name]\n{company}\n[Phone] | [Email]\n")


def report_section(res):
    c = res["cost"]
    ps = res["parcels"]
    paras = [
        (f"{len(ps)} parcel(s) found on the {res['site']['acres']:,.1f}-acre site from {res['source']}, owned by "
         f"{len({p.get('owner') for p in ps if p.get('owner')})} owner(s).") if ps else
        (f"No parcel records were available for the {res['site']['acres']:,.1f}-acre site (no parcel source for this state); "
         "owner names and APNs need a county assessor search or a Parceled lookup."),
    ]
    if c.get("rows"):
        paras.append(f"Indicative land cost for {c['acres']:,.1f} acres: ${c['cost_low']:,.0f} (low, ${c['low']:,.0f}/ac) - "
                     f"${c['cost_mid']:,.0f} (mid, ${c['mid']:,.0f}/ac) - ${c['cost_high']:,.0f} (high, ${c['high']:,.0f}/ac). "
                     "Assessed values often differ from market prices; confirm with a local land broker or appraisal.")
    if res.get("lease_rate"):
        paras.append(f"Lease budget at ${res['lease_rate']:,.0f}/acre/year: ${res['lease_rate'] * c['acres']:,.0f} per year.")
    if res.get("state_note"):
        paras.append(res["state_note"])
    own = res.get("ownership") or {}
    if own.get("rows"):
        paras.append("Land ownership: " + "; ".join(f"{r['label']} {r['acres']:,.1f} ac ({r['pct']:.0f}%)" for r in own["rows"])
                     + f" (source: {own['source']}).")
    tables = [
        {"title": "Land ownership on the site", "sheet": "L - Ownership",
         "columns": ["Surface owner / manager", "Acres in site", "% of site", "Managing unit"],
         "rows": [[r["label"], r["acres"], r["pct"], r.get("units") or ""] for r in own.get("rows", [])]},
        {"title": "Parcels on the site", "sheet": "L - Parcels",
         "columns": ["APN", "Owner", "Acres in site", "Parcel acres", "Land value $", "Total value $", "Land $/acre",
                     "Last sale", "Land use", "Zoning"],
         "rows": [[p.get("apn"), p.get("owner"), p.get("in_site_acres"), p.get("acres"), _money(p.get("land_value")),
                   _money(p.get("total_value")), _money(p.get("land_per_acre")), " ".join(x for x in [p.get("sale_date") or "", f"${p['sale_price']:,.0f}" if p.get("sale_price") else ""] if x),
                   p.get("land_use"), p.get("zoning")] for p in ps]},
        {"title": "Owners and mailing addresses", "sheet": "L - Owners",
         "columns": ["Owner", "Care of", "Mailing address", "Property address", "APN(s)"],
         "rows": [[o, d["care_of"], d["mail"], d["situs"], ", ".join(d["apns"])] for o, d in res["owners"].items()]},
        {"title": "Land cost benchmarks ($/acre)", "sheet": "L - Land Cost",
         "columns": ["Benchmark", "$/acre", "Cost for site", "Source"],
         "rows": [[b, _money(v), _money(round(v * c["acres"], -3)), src] for b, v, src in c.get("rows", [])]},
    ]
    allf = []
    for p in ps:
        for k, v in (p.get("raw") or {}).items():
            allf.append([p.get("apn"), k, str(v)[:300]])
    tables.append({"title": "All parcel fields", "sheet": "L - All Fields", "pdf": False,
                   "columns": ["APN", "Field", "Value"], "rows": allf})
    return {"title": "L - Land & Real Estate", "paragraphs": paras, "tables": tables}


# ============================================================
# STREAMLIT UI
# ============================================================

@_cache(ttl=24 * 3600, show_spinner=False)
def _cached_state_parcels(geom_json, bbox, state_code):
    site = {"geometry": json.loads(geom_json), "bbox": tuple(bbox)}
    return state_parcels(site, state_code)


@_cache(ttl=24 * 3600, show_spinner=False)
def _cached_bench(centroid, state_code, radius):
    return nearby_benchmark({"centroid": tuple(centroid)}, state_code, radius)


@_cache(ttl=7 * 24 * 3600, show_spinner=False)
def _cached_nass(key, state_code, county):
    return nass_land_values(key, state_code, county)


def _map(site, parcels):
    import folium
    from folium.plugins import Fullscreen
    lat, lon = site["centroid"]
    m = folium.Map(location=[lat, lon], zoom_start=15, tiles=None, control_scale=True)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                     attr="Esri World Imagery", name="Satellite").add_to(m)
    folium.TileLayer("OpenStreetMap", name="Street map").add_to(m)
    Fullscreen(position="topright").add_to(m)
    try:
        import signal_parcel_files as pf
        pf.add_regrid_tiles(m)
    except Exception:
        pass
    label_ok = len(parcels) <= 150
    for p in parcels:
        tip = f"{p.get('apn') or 'No APN'} · {p.get('owner') or 'Owner not returned'} · {p.get('acres') or '?'} ac"
        pop = (f"<b>APN {html.escape(str(p.get('apn') or ''))}</b><br>{html.escape(str(p.get('owner') or ''))}<br>"
               f"{p.get('acres') or '?'} acres · {p.get('in_site_acres') or '?'} in site<br>"
               f"Land value: {('$' + format(p['land_value'], ',.0f')) if p.get('land_value') else 'n/a'}")
        if p.get("rings"):
            for ring in p["rings"]:
                folium.Polygon([(y, x) for x, y in ring], color="#FFFFFF", weight=2, fill=True, fill_color=p["color"],
                               fill_opacity=0.35, tooltip=tip, popup=folium.Popup(pop, max_width=300)).add_to(m)
            cy = sum(y for _, y in p["rings"][0]) / len(p["rings"][0])
            cx = sum(x for x, _ in p["rings"][0]) / len(p["rings"][0])
        elif p.get("point"):
            cy, cx = p["point"]
            folium.CircleMarker([cy, cx], radius=9, color="#FFFFFF", weight=2, fill=True, fill_color=p["color"],
                                fill_opacity=0.9, tooltip=tip, popup=folium.Popup(pop, max_width=300)).add_to(m)
        else:
            continue
        if not label_ok and (p.get("in_site_acres") or 0) < 40:
            continue
        folium.Marker([cy, cx], icon=folium.DivIcon(html=f'<div style="font:700 11px Arial;color:#fff;text-shadow:0 0 3px #000;'
                                                         f'white-space:nowrap">{html.escape(str(p.get("apn") or "")[:22])}</div>')).add_to(m)
    folium.GeoJson({"type": "Feature", "geometry": site["geometry"], "properties": {}}, name="Site",
                   style_function=lambda _: {"color": RED, "weight": 3, "fill": False, "dashArray": "6 4"},
                   tooltip=f"Site · {site['acres']:,.1f} acres").add_to(m)
    folium.LayerControl(collapsed=True).add_to(m)
    try:
        bounds = [[min(y for p in parcels if p.get("rings") for r in p["rings"] for _, y in r),
                   min(x for p in parcels if p.get("rings") for r in p["rings"] for x, _ in r)],
                  [max(y for p in parcels if p.get("rings") for r in p["rings"] for _, y in r),
                   max(x for p in parcels if p.get("rings") for r in p["rings"] for x, _ in r)]]
        m.fit_bounds(bounds)
    except ValueError:
        minx, miny, maxx, maxy = site["bbox"]
        m.fit_bounds([[miny, minx], [maxy, maxx]])
    return m


def _money(v):
    return f"${v:,.0f}" if v else "—"


def _render_parcel_sources(site, county_full, state_name, open_=False):
    """Upload a county parcel file, use a public county parcel layer, or search ArcGIS Online for one."""
    import signal_parcel_files as pf
    extra = st.session_state.get("signal_l_extra")
    if extra and (extra.get("geom") != site["geometry"] or extra.get("v") != 2):
        extra = st.session_state["signal_l_extra"] = None   # other site, or loaded before parcel checks existed
        st.session_state["signal_l_result"] = None
    label = "Add parcels from a county file or GIS layer" + (f" · using {extra['source']}" if extra else "")
    with st.expander(label, expanded=open_ and not extra):
        st.caption("For counties without a free statewide layer: get the parcel file from the county GIS / tax assessor "
                   "office (or a county download from Regrid or LandRecords), or use the county's public ArcGIS parcel layer.")
        t_up, t_url, t_find = st.tabs(["Upload a parcel file", "Paste a parcel layer link", "Search public layers"])
        loaded = None
        with t_up:
            up = st.file_uploader("Zipped shapefile (.zip), GeoJSON, KML or KMZ", type=["zip", "geojson", "json", "kml", "kmz"],
                                  key="signal_l_upload")
            if up is not None:
                fid = f"{up.name}:{up.size}"
                if st.session_state.get("signal_l_upload_id") != fid:
                    try:
                        with st.spinner("Reading the parcel file…"):
                            feats, fmt = pf.read_parcel_file(up.name, up.getvalue(), site)
                        st.session_state["signal_l_upload_id"] = fid
                        ok, why = pf.parcel_check(feats) if feats else (False, "")
                        if not feats:
                            st.warning("The file was read, but none of its parcels touch the site. Check that it covers this "
                                       "county and has a .prj (coordinate system) file.")
                        elif not ok:
                            st.error(f"This file does not look like land parcels: {why}.")
                        else:
                            loaded = (feats, f"Uploaded {fmt}: {up.name}", False)
                    except Exception as exc:
                        st.error(f"Could not read the file: {exc}")
        with t_url:
            url = st.text_input("ArcGIS parcel layer link", key="signal_l_layer_url",
                                placeholder="https://…/FeatureServer/0 or …/MapServer/0")
            if st.button("Load parcels from this layer", key="signal_l_layer_go", disabled=not url):
                try:
                    with st.spinner("Loading parcels from the county layer…"):
                        lyr = pf.normalise_layer_url(url)
                        feats, trunc = pf.layer_features(lyr, site)
                    if feats:
                        loaded = (feats, f"County GIS layer: {lyr}", trunc)
                    else:
                        st.warning("The layer answered, but returned no parcels at this site.")
                except Exception as exc:
                    st.error(f"Could not load that layer: {exc}")
        with t_find:
            st.caption(f"Searches ArcGIS Online for public parcel layers covering the site ({county_full}, {state_name}).")
            if st.button("Search public parcel layers", key="signal_l_layer_search"):
                with st.spinner("Searching for public parcel layers…"):
                    cands = pf.discover_layers(site, county_full, state_name)
                    feats, lyr, cand, trunc, errs = pf.try_layers(cands, site) if cands else ([], None, None, False, [])
                if feats:
                    loaded = (feats, f"Public parcel layer: {cand['title']} ({cand['owner']})", trunc)
                    st.success(f"Found parcels in **{cand['title']}**.")
                else:
                    st.warning("No public parcel layer with parcels at this site was found"
                               + (f" ({len(cands)} layer(s) checked)." if cands else ".")
                               + " Many rural counties publish parcels only through qPublic / Beacon, which has no open "
                                 "data access: ask the county assessor for a shapefile, or use a paid county download.")
                    for e in errs[:4]:
                        st.caption(e)
        if loaded:
            feats, src, trunc = loaded
            st.session_state["signal_l_extra"] = {"geom": site["geometry"], "parcels": pf.to_parcels(feats, src),
                                                  "source": src, "truncated": trunc, "v": 2}
            st.session_state["signal_l_result"] = None
            st.success(f"{len(feats)} parcel(s) loaded from {src}.")
            st.rerun()
        if extra:
            st.caption(f"Using {len(extra['parcels'])} parcel(s) from {extra['source']}.")
            if st.button("Stop using these parcels", key="signal_l_extra_clear"):
                st.session_state["signal_l_extra"] = None
                st.session_state["signal_l_result"] = None
                st.session_state.pop("signal_l_upload_id", None)
                st.rerun()


def _parcel_kmz_button(dd, site, res, parcels):
    try:
        import signal_exports as sx
        import signal_kmz as K
        land = dict(res, parcels=parcels)
        data, manifest = K.build_site_kmz(dd, ["site", "parcels", "ownership"], land=land)
        c1, c2 = st.columns([1, 2])
        with c1:
            st.download_button("Download parcels as KMZ", data, file_name=f"{sx.safe_name(site['name'])}_Parcels.kmz",
                               mime="application/vnd.google-earth.kmz", type="primary", use_container_width=True,
                               key="signal_l_kmz")
        with c2:
            st.caption(f"{len(parcels)} parcel(s) with owner, APN, acres and values in each parcel's pop-up, plus the site "
                       "boundary. For everything in one file (terrain, wetlands, grid, FAA, FCC…) use **Complete site KMZ** in S.")
    except Exception as exc:
        st.caption(f"Parcel KMZ not available: {exc}")


@_cache(ttl=7 * 24 * 3600, show_spinner=False)
def _cached_regrid(geom_json, token):
    import signal_parcel_files as pf
    return pf.regrid_parcels(sg.make_site(json.loads(geom_json)), token)


@_cache(ttl=7 * 24 * 3600, show_spinner=False)
def _cached_ownership(geom_json, bbox, centroid, acres, version=2):
    site = {"geometry": json.loads(geom_json), "bbox": tuple(bbox), "centroid": tuple(centroid), "acres": acres}
    return land_ownership(site)


def _render_ownership(own, site, show_map=True):
    st.markdown('<div class="section-title">Land ownership on the site</div>', unsafe_allow_html=True)
    if not own or not own.get("rows"):
        st.caption("Land ownership could not be loaded from BLM's public layer right now.")
        return
    bar = "".join(f'<div title="{html.escape(r["label"])}" style="width:{max(r["pct"], 0.5)}%;background:{r["color"]}"></div>'
                  for r in own["rows"])
    legend = " ".join(f'<span style="display:inline-flex;align-items:center;gap:6px;margin:4px 14px 0 0;font-size:13px;color:#111827">'
                      f'<span style="width:12px;height:12px;border-radius:3px;background:{r["color"]};display:inline-block"></span>'
                      f'<b>{html.escape(r["label"])}</b>&nbsp;{r["acres"]:,.1f} ac ({r["pct"]:.0f}%)</span>' for r in own["rows"])
    st.markdown(f'<div style="border:1px solid #E7E0DB;border-radius:10px;padding:12px 16px;background:#FFFDFA;color:#111827;margin:4px 0 10px">'
                f'<div style="display:flex;height:16px;border-radius:6px;overflow:hidden;margin-bottom:6px">{bar}</div>{legend}</div>',
                unsafe_allow_html=True)
    df = pd.DataFrame([{"Surface owner / manager": r["label"], "Acres in site": r["acres"], "% of site": r["pct"],
                        "Managing unit": r.get("units") or ""} for r in own["rows"]])
    st.dataframe(df, use_container_width=True, hide_index=True,
                 column_config={"% of site": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100)})
    if own["rows"] and all(r["group"] == "Private" for r in own["rows"]):
        st.caption("No federal, state or tribal land mapped on the site: it is all private land, so use the parcel owners "
                   "(or the county assessor) for lease or purchase talks.")
    if show_map and any(r.get("rings") for r in own["rows"]):
        from streamlit_folium import st_folium
        import folium
        lat, lon = site["centroid"]
        m = folium.Map(location=[lat, lon], zoom_start=14, tiles=None, control_scale=True)
        folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                         attr="Esri World Imagery", name="Satellite").add_to(m)
        for r in own["rows"]:
            for ring in r.get("rings") or []:
                folium.Polygon([(y, x) for x, y in ring], color=r["color"], weight=1, fill=True, fill_color=r["color"],
                               fill_opacity=0.35, tooltip=r["label"]).add_to(m)
        folium.GeoJson({"type": "Feature", "geometry": site["geometry"], "properties": {}},
                       style_function=lambda _: {"color": RED, "weight": 3, "fill": False, "dashArray": "6 4"},
                       tooltip=f"Site · {site['acres']:,.1f} acres").add_to(m)
        minx, miny, maxx, maxy = site["bbox"]
        m.fit_bounds([[miny, minx], [maxy, maxx]])
        st_folium(m, height=420, use_container_width=True, key="signal_l_own_map", returned_objects=[])
    st.caption(f"Source: {own['source']}. {own['note']}")
    for t in ownership_guidance(own):
        st.markdown(t)


def _render_cost(site, parcels, res, nass_key, state_code=None):
    st.markdown('<div class="section-title">Land cost</div>', unsafe_allow_html=True)
    l1, l2 = st.columns(2)
    with l1:
        override = st.number_input("Your land price ($/acre, optional)", min_value=0, value=0, step=250, key="signal_l_override",
                                   help="From a broker, a recent comparable or an offer. Leave 0 to use the public benchmarks.")
    with l2:
        lease = st.number_input("Lease rate to budget ($/acre/year, optional)", min_value=0, value=0, step=50, key="signal_l_lease")
    cost = land_cost(site, parcels, res["bench"], res["nass"], override or None, state_code)
    if cost.get("rows"):
        st.markdown(
            f'<div style="border:1px solid #E7E0DB;border-left:4px solid {RED};border-radius:10px;padding:12px 16px;'
            f'background:#FFFDFA;color:#171923;margin:4px 0 10px"><b>Land cost for {cost["acres"]:,.1f} acres:</b> '
            f'{_money(cost["cost_low"])} (low, ${cost["low"]:,.0f}/ac) · <b>{_money(cost["cost_mid"])}</b> (mid, ${cost["mid"]:,.0f}/ac) · '
            f'{_money(cost["cost_high"])} (high, ${cost["high"]:,.0f}/ac)'
            + (f'<br><b>Lease budget:</b> ${lease * cost["acres"]:,.0f} per year at ${lease:,.0f}/acre/year' if lease else "")
            + '</div>', unsafe_allow_html=True)
        bdf = pd.DataFrame([{"Benchmark": b, "$/acre": f"${v:,.0f}", "Cost for site": f"${round(v * cost['acres'], -3):,.0f}",
                             "Source": src} for b, v, src in cost["rows"]])
        st.dataframe(bdf, use_container_width=True, hide_index=True)
        if any(str(r[2]).startswith("USDA NASS Land Values") for r in cost["rows"]):
            st.caption(f"State averages from USDA's Land Values {STATE_LAND_VALUES_YEAR} Summary: farmland value, not what "
                       "a developer pays. Large solar / BESS / data-center tracts near transmission often sell above it. For "
                       "county-level values add a free **NASS_API_KEY** (quickstats.nass.usda.gov/api) in Streamlit Secrets, "
                       "or enter a broker or comparable-sale price above.")
    else:
        st.caption("No land values yet. Enter a $/acre above, or add a free **NASS_API_KEY** "
                   "(quickstats.nass.usda.gov/api) in Streamlit Secrets for USDA county and state land values.")
    for k in ("county_error", "cropland_error", "pasture_error"):
        if (res.get("nass") or {}).get(k):
            st.caption(f"USDA NASS {k.split('_')[0]}: {res['nass'][k]}")
    return cost, lease


def render_signal_l(site, dd, lookup_parcel=None, api_key=""):
    from streamlit_folium import st_folium

    import signal_site_ui as ui

    st.markdown('<div class="section-title">Land, parcels and land cost for this site</div>', unsafe_allow_html=True)
    if not site:
        return
    loc = (dd or {}).get("location") or {}
    state_code = loc.get("state_code") or ""
    state_name = loc.get("state") or sg.STATE_NAMES.get(state_code, "")
    county = loc.get("county") or ""
    county_full = county if re.search(r"county|parish", county, re.I) else (f"{county} County" if county else "")
    if not state_code:
        ui.location_missing_notice(dd)
        return
    key = (api_key or "").strip() or _secret("PARCELED_API_KEY") or _secret("PARCEL_DATA_API_KEY")
    nass_key = _secret("NASS_API_KEY")

    has_state = state_code in STATE_LAYERS
    import signal_parcel_files as pf
    regrid = pf.regrid_token()
    c1, c2, c3 = st.columns([1.4, 1, 1])
    with c1:
        st.caption(("Parcels from **" + STATE_LAYERS[state_code]["source"] + "** (free, with boundaries)"
                    + (", enriched with Parceled" if key else "") + ".") if has_state else
                   ("Parcels from **Regrid** (nationwide parcel outlines with owner details)." if regrid else
                    "Parcels from **Parceled**, checked at points spread across the whole site." if key else
                    "No free statewide parcel layer for this state; add **REGRID_API_KEY** (nationwide parcels) in "
                    "Streamlit Secrets, or load a county parcel file below."))
    with c2:
        enrich = st.toggle("Use Parceled" + (" too" if has_state else ""), value=bool(key) and not has_state,
                           disabled=not key, key="signal_l_enrich",
                           help="Each check point uses one Parceled credit.")
    with c3:
        n_pts = st.select_slider("Parceled check points", [4, 8, 16, 25], value=16 if not has_state else 8,
                                 key="signal_l_points", disabled=not (key and enrich))

    _render_parcel_sources(site, county_full, state_name, open_=not has_state and not key)

    res = st.session_state.get("signal_l_result")
    stale = (not res or res.get("geom") != site["geometry"] or res.get("enrich") != enrich
             or res.get("v") != LAND_RESULT_VERSION)
    if st.button("Find parcels and land cost", type="primary", key="signal_l_run") or stale:
        parcels, notes, source = [], [], []
        ownership = None
        try:
            with st.spinner("Checking land ownership (federal / state / private)…"):
                ownership = _cached_ownership(json.dumps(site["geometry"]), list(site["bbox"]), list(site["centroid"]),
                                              site["acres"])
        except Exception as exc:
            notes.append(f"Land ownership: {str(exc)[:140]}")
        if has_state:
            try:
                with st.spinner("Loading parcels from the statewide parcel layer…"):
                    parcels, trunc = _cached_state_parcels(json.dumps(site["geometry"]), list(site["bbox"]), state_code)
                parcels = [dict(p) for p in parcels]
                source.append(STATE_LAYERS[state_code]["source"])
                if trunc:
                    notes.append("The parcel layer returned its maximum number of records; very large sites may be missing parcels.")
            except Exception as exc:
                notes.append(f"Statewide parcel layer unavailable: {str(exc)[:140]}")
        if not parcels and regrid and not (st.session_state.get("signal_l_extra") or {}).get("parcels"):
            try:
                with st.spinner("Loading every parcel inside the site from Regrid…"):
                    feats, rinfo = _cached_regrid(json.dumps(site["geometry"]), regrid)
                parcels = pf.to_parcels(feats, "Regrid")
                source.append(f"Regrid Parcel API ({len(parcels)} parcels)")
                if not rinfo.get("complete"):
                    notes.append("Regrid: the site is very large, so not every piece was searched; some parcels may be missing.")
            except Exception as exc:
                notes.append(f"Regrid: {str(exc)[:180]}")
        use_parceled = key and lookup_parcel is not None and (enrich or not parcels)
        if has_state and not parcels and key and not enrich:
            notes.append("The statewide layer returned no parcels, so Parceled was used instead.")
        if use_parceled:
            bar = st.progress(0.0, text="Checking parcels with Parceled…")
            precs, errs, n_checked = parceled_parcels(site, lookup_parcel, key, n_pts if enrich else 8,
                                                      progress=lambda f: bar.progress(f))
            bar.empty()
            source.append(f"Parceled ({n_checked} check points)")
            if errs:
                notes.append("Parceled: " + errs[0])
            if parcels:
                # enrich state records with Parceled fields (match on APN or point-in-parcel)
                for pr in precs:
                    target = next((p for p in parcels if _norm(p.get("apn")) and _norm(p.get("apn")) == _norm(pr.get("apn"))), None)
                    if target is None and pr.get("point"):
                        y, x = pr["point"]
                        target = next((p for p in parcels if p.get("rings") and sg._point_in_rings(x, y, p["rings"])), None)
                    if target is not None:
                        for k, v in pr.items():
                            if k in ("rings", "raw", "source", "point", "hits", "share_pct"):
                                continue
                            if v not in (None, "") and target.get(k) in (None, ""):
                                target[k] = v
                        target["raw"] = {**(target.get("raw") or {}), **{f"parceled.{k}": v for k, v in (pr.get("raw") or {}).items()}}
            else:
                parcels = precs
        extra = st.session_state.get("signal_l_extra")
        if extra and extra.get("geom") == site["geometry"] and extra.get("parcels"):
            parcels = [dict(p) for p in extra["parcels"]]
            source = [extra["source"]] + [s_ for s_ in source if s_.startswith("Parceled")]
            if extra.get("truncated"):
                notes.append("The parcel layer returned its maximum number of records; large sites may be missing parcels.")
        parcels = finish_parcels(parcels, site)
        bench, nass = None, {}
        if has_state:
            try:
                bench = _cached_bench(list(site["centroid"]), state_code, 3.0)
            except Exception as exc:
                notes.append(f"Nearby land-value benchmark: {str(exc)[:120]}")
        if nass_key:
            try:
                nass = _cached_nass(nass_key, state_code, county)
            except Exception as exc:
                notes.append(f"USDA NASS: {str(exc)[:120]}")
        res = {"geom": site["geometry"], "enrich": enrich, "parcels": parcels, "bench": bench, "nass": nass,
               "notes": notes, "source": " + ".join(source) or "no parcel source", "ownership": ownership,
               "v": LAND_RESULT_VERSION}
        st.session_state["signal_l_result"] = res
        zoning = next((p.get("zoning") for p in parcels if p.get("zoning")), None)
        if zoning and dd:
            st.session_state["signal_parcel_zoning"] = zoning
            try:
                dd["zoning"] = sg.build_zoning(dd, zoning)
            except Exception:
                pass

    if not res or res.get("geom") != site["geometry"]:
        return

    parcels = res["parcels"]
    own = res.get("ownership")
    for n in res["notes"]:
        st.caption(f"Note: {n}")
    if not parcels:
        if not has_state and not key:
            st.info(f"Parcels need a parcel source. {state_name or 'This state'} has no free statewide parcel layer: use "
                    "**Add parcels from a county file or GIS layer** above (upload the county's parcel file, paste its "
                    "public parcel-layer link, or search for one), or add **REGRID_API_KEY** (nationwide parcels) in Streamlit Secrets. "
                    "Land ownership and land cost below work without parcels.")
        else:
            st.warning("No parcels were returned for this site. Land ownership and land cost below still apply.")
        _render_ownership(own, site)
        cost, lease = _render_cost(site, [], res, nass_key, state_code)
        result = dict(res, site=site, cost=cost, owners={}, lease_rate=lease or None, state_note=STATE_NOTES.get(state_code, ""))
        if STATE_NOTES.get(state_code):
            st.info(STATE_NOTES[state_code])
        st.markdown(" · ".join(f"[{t}]({u})" for t, u in county_links(county_full, state_name)))
        try:
            ui.set_extra_section("L", report_section(result))
            st.caption("Added to the site report, Excel workbook and the complete site KMZ (build them in **S**).")
        except Exception as exc:
            st.caption(f"Report section not updated: {exc}")
        return

    # ---------- land cost ----------
    l1, l2 = st.columns(2)
    with l1:
        override = st.number_input("Your land price ($/acre, optional)", min_value=0, value=0, step=250, key="signal_l_override",
                                   help="From a broker, a recent comparable or an offer. Leave 0 to use the public benchmarks.")
    with l2:
        lease = st.number_input("Lease rate to budget ($/acre/year, optional)", min_value=0, value=0, step=50, key="signal_l_lease")
    cost = land_cost(site, parcels, res["bench"], res["nass"], override or None, state_code)
    owners = {}
    for p in parcels:
        o = p.get("owner") or "Owner not returned"
        d = owners.setdefault(o, {"care_of": p.get("care_of") or "", "mail": p.get("mail") or "", "situs": p.get("situs") or "",
                                  "apns": [], "acres": 0.0})
        d["apns"].append(str(p.get("apn") or "?"))
        d["acres"] += p.get("in_site_acres") or 0

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Parcels on site", len(parcels))
    k2.metric("Owners", len(owners))
    k3.metric("Site acres", f"{site['acres']:,.1f}")
    if cost.get("rows"):
        k4.metric("Indicative land cost (mid)", _money(cost["cost_mid"]), f"${cost['mid']:,.0f}/acre", delta_color="off")
        st.markdown(
            f'<div style="border:1px solid #E7E0DB;border-left:4px solid {RED};border-radius:10px;padding:12px 16px;'
            f'background:#FFFDFA;color:#171923;margin:4px 0 10px"><b>Land cost for {cost["acres"]:,.1f} acres:</b> '
            f'{_money(cost["cost_low"])} (low, ${cost["low"]:,.0f}/ac) · <b>{_money(cost["cost_mid"])}</b> (mid, ${cost["mid"]:,.0f}/ac) · '
            f'{_money(cost["cost_high"])} (high, ${cost["high"]:,.0f}/ac)'
            + (f'<br><b>Lease budget:</b> ${lease * cost["acres"]:,.0f} per year at ${lease:,.0f}/acre/year' if lease else "")
            + '</div>', unsafe_allow_html=True)
    else:
        k4.metric("Indicative land cost", "No benchmark")
        st.caption("No land values were returned. Enter a $/acre above, or add a free **NASS_API_KEY** for USDA county land values.")

    st_folium(_map(site, parcels), height=520, use_container_width=True, key="signal_l_map", returned_objects=[])
    st.caption(f"Source: {res['source']}. Parcel lines are approximate; a survey sets the legal boundary.")
    _parcel_kmz_button(dd, site, res, parcels)
    _render_ownership(own, site, show_map=False)

    t1, t2, t3, t4, t5 = st.tabs(["Parcels (APN & details)", "Land cost", "Owners & contacts", "How to secure the land", "All parcel fields"])
    with t1:
        rows = [{"APN": p.get("apn"), "Owner": p.get("owner"), "Acres in site": p.get("in_site_acres"),
                 "Parcel acres": p.get("acres"), "Land value": p.get("land_value"), "Improvements": p.get("imp_value"),
                 "Total value": p.get("total_value"), "Land $/acre": p.get("land_per_acre"),
                 "Last sale": p.get("sale_date"), "Sale price": p.get("sale_price"), "Land use": p.get("land_use"),
                 "Zoning": p.get("zoning"), "Property address": p.get("situs"), "Tax year": p.get("tax_year")} for p in parcels]
        df = pd.DataFrame(rows).dropna(axis=1, how="all")
        money = {c: st.column_config.NumberColumn(format="dollar") for c in ["Land value", "Improvements", "Total value", "Land $/acre", "Sale price"] if c in df}
        st.dataframe(df, use_container_width=True, hide_index=True, column_config=money)
        st.caption("APNs are labelled on the map. Values are the county's assessed / appraised values for the tax year shown.")
    with t2:
        if cost.get("rows"):
            bdf = pd.DataFrame([{"Benchmark": b, "$/acre": f"${v:,.0f}", "Cost for site": f"${round(v * cost['acres'], -3):,.0f}",
                                 "Source": src} for b, v, src in cost["rows"]])
            st.dataframe(bdf, use_container_width=True, hide_index=True)
            st.caption("Low and high are the lowest and highest benchmarks; mid is their median (or your own $/acre). "
                       "Assessor values in agricultural use are often well below market; solar / storage developers usually pay a premium.")
        if not res["nass"] and not nass_key:
            st.info("Add a free **NASS_API_KEY** (quickstats.nass.usda.gov/api) in Streamlit Secrets to include USDA county "
                    "and state land values.")
        for k in ("county_error", "cropland_error", "pasture_error"):
            if res["nass"].get(k):
                st.caption(f"USDA NASS {k.split('_')[0]}: {res['nass'][k]}")
    with t3:
        for o, d in owners.items():
            st.markdown(
                f'<div style="border:1px solid #E7E0DB;border-radius:10px;padding:10px 14px;background:#fff;color:#171923;margin-bottom:8px">'
                f'<b>{html.escape(o)}</b>' + (f' <span style="color:#6B6F76">c/o {html.escape(d["care_of"])}</span>' if d["care_of"] else "")
                + f'<br><span style="font-size:13px">Mailing: {html.escape(d["mail"] or "not returned")}</span>'
                + (f'<br><span style="font-size:13px">Property: {html.escape(d["situs"])}</span>' if d["situs"] else "")
                + f'<br><span style="font-size:12px;color:#6B6F76">APN {html.escape(", ".join(d["apns"]))} · {d["acres"]:,.1f} acres of the site</span>'
                + (' <span style="font-size:12px;color:#E8392D">· entity: look up the registered agent</span>'
                   if re.search(r"\b(LLC|L\.L\.C|INC|LP|LTD|TRUST|CORP|COMPANY|PARTNERS)\b", o, re.I) else "")
                + '</div>', unsafe_allow_html=True)
        st.markdown(" · ".join(f"[{t}]({u})" for t, u in county_links(county_full, state_name)))
        st.caption("Owner names and mailing addresses come from public tax records. Phone numbers and emails are not looked up.")
        pick = st.selectbox("Draft a first-contact letter for", [p for p in parcels if p.get("owner")],
                            format_func=lambda p: f"{p.get('owner')} · APN {p.get('apn')}", key="signal_l_letter") \
            if any(p.get("owner") for p in parcels) else None
        if pick:
            letter = st.text_area("Letter (edit before sending)", outreach_letter(pick, site), height=320, key=f"signal_l_letter_{pick.get('apn')}")
            st.download_button("Download letter (.txt)", letter.encode(), file_name=f"letter_{re.sub(r'[^A-Za-z0-9]+', '_', str(pick.get('apn')))}.txt",
                               key="signal_l_letter_dl")
        odf = pd.DataFrame([{"Owner": o, "Care of": d["care_of"], "Mailing address": d["mail"], "Property address": d["situs"],
                             "APNs": ", ".join(d["apns"]), "Acres in site": round(d["acres"], 1)} for o, d in owners.items()])
        st.download_button("Download owner mailing list (CSV)", odf.to_csv(index=False).encode(), file_name="owner_mailing_list.csv",
                           mime="text/csv", key="signal_l_owners_csv")
    with t4:
        st.markdown(
            "**Option to lease (most common for solar / storage)**: LOI → option agreement with an option fee (often paid yearly "
            "during development) → title commitment and ALTA survey → Phase I environmental site assessment → lease begins at "
            "construction, with rent per acre and an escalator.\n\n"
            "**Purchase**: LOI → purchase and sale agreement with an earnest-money deposit and a due-diligence period → title, "
            "survey, Phase I, zoning confirmation → closing.\n\n"
            "**Check on every parcel**: title and liens, existing easements (pipelines, transmission, access), mineral and "
            "water rights, agricultural tax status and rollback / recapture taxes, leases to farmers or hunters, and road access.")
        if STATE_NOTES.get(state_code):
            st.info(STATE_NOTES[state_code])
    with t5:
        for p in parcels:
            with st.expander(f"APN {p.get('apn') or '?'} · {p.get('owner') or ''} · {len(p.get('raw') or {})} fields"):
                raw = p.get("raw") or {}
                st.dataframe(pd.DataFrame([{"Field": k, "Value": _fmt_date(v) if "date" in k.lower() else str(v)} for k, v in raw.items()]),
                             use_container_width=True, hide_index=True, height=min(600, 38 + 35 * len(raw)))

    result = dict(res, site=site, cost=cost, owners=owners, lease_rate=lease or None, state_note=STATE_NOTES.get(state_code, ""))
    try:
        ui.set_extra_section("L", report_section(result))
        st.caption("Added to the site report, Excel workbook and the complete site KMZ (build them in **S**).")
    except Exception as exc:
        st.caption(f"Report section not updated: {exc}")
