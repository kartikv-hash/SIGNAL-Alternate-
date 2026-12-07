"""SIGNAL site model, geometry helpers and public-data due diligence.

Everything here is plain Python (requests + standard library) so it can be
tested without Streamlit. Each lookup returns a result dict:

    {"status": "ok" | "error" | "not_mapped", "source": str, "url": str,
     "items": [...], "error": str, ...}

so the UI, report and exports can always say where a number came from, and
never fill a gap with an invented value.

Keep this file beside app.py.
"""

import json
import math
import re
from datetime import datetime, timezone
from urllib.parse import quote_plus

import requests

HEADERS = {"User-Agent": "SunstripeSelect/1.0 (site due diligence)"}
ACRE_M2 = 4046.8564224
MILE_M = 1609.344

# Public layers (no API key). Verified service locations as of Dec 2026.
# Carto basemaps now need an API key, so maps use Esri's light-gray canvas.
LIGHT_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}"
LIGHT_ATTR = "Esri, HERE, Garmin, OpenStreetMap contributors"

LAYERS = {
    "transmission": {
        "url": "https://services2.arcgis.com/FiaPA4ga0iQKduv3/arcgis/rest/services/US_Electric_Power_Transmission_Lines/FeatureServer/0",
        "source": "HIFLD Electric Power Transmission Lines (ArcGIS)",
    },
    "substations": {
        "url": "https://services.arcgis.com/HQ0xoN0EzDPBOEci/ArcGIS/rest/services/Substations/FeatureServer/0",
        "source": "HIFLD-derived Electric Substations (ArcGIS)",
    },
    "wetlands": {
        "url": "https://fwspublicservices.wim.usgs.gov/wetlandsmapservice/rest/services/Wetlands/MapServer/0",
        "source": "USFWS National Wetlands Inventory",
    },
    "waterways": {
        "url": "https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer/6",
        "source": "USGS National Hydrography Dataset, Flowline (large scale)",
    },
    "flood": {
        "url": "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28",
        "source": "FEMA National Flood Hazard Layer",
    },
    "habitat": {
        "url": "https://services.arcgis.com/QVENGdaPbd4LUkLV/ArcGIS/rest/services/USFWS_Critical_Habitat/FeatureServer/0",
        "source": "USFWS Critical Habitat (final designations)",
    },
}

SEARCH_RADIUS_MI = {
    "transmission": 10.0,
    "substations": 15.0,
    "wetlands": 0.5,
    "waterways": 1.0,
    "flood": 0.0,
    "habitat": 5.0,
}

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
STATE_CODES = {v.lower(): k for k, v in STATE_NAMES.items()}


# ============================================================
# SITE MODEL AND GEOMETRY
# ============================================================

def _local_xy(lon, lat, lon0, lat0):
    """Equirectangular projection to metres around (lon0, lat0); fine at site scale."""
    return (
        (lon - lon0) * math.cos(math.radians(lat0)) * 111_320.0,
        (lat - lat0) * 110_540.0,
    )


def _ring_area_m2(ring, lon0, lat0):
    pts = [_local_xy(x, y, lon0, lat0) for x, y in ring]
    area = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


def polygon_rings(geometry):
    """Return every ring of a Polygon / MultiPolygon GeoJSON geometry."""
    if not geometry:
        return []
    gtype = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if gtype == "Polygon":
        return [list(map(tuple, r)) for r in coords]
    if gtype == "MultiPolygon":
        return [list(map(tuple, r)) for poly in coords for r in poly]
    return []


def site_area_acres(geometry):
    rings = polygon_rings(geometry)
    if not rings:
        return 0.0
    lon0, lat0 = rings[0][0]
    if geometry.get("type") == "Polygon":
        outer = _ring_area_m2(rings[0], lon0, lat0)
        holes = sum(_ring_area_m2(r, lon0, lat0) for r in rings[1:])
        return max(outer - holes, 0.0) / ACRE_M2
    total = 0.0
    for poly in geometry.get("coordinates") or []:
        outer = _ring_area_m2(poly[0], lon0, lat0)
        holes = sum(_ring_area_m2(r, lon0, lat0) for r in poly[1:])
        total += max(outer - holes, 0.0)
    return total / ACRE_M2


def site_bbox(geometry):
    pts = [p for r in polygon_rings(geometry) for p in r]
    lons = [p[0] for p in pts]
    lats = [p[1] for p in pts]
    return min(lons), min(lats), max(lons), max(lats)


def site_centroid(geometry):
    """Area-weighted centroid of the largest ring (lat, lon)."""
    rings = polygon_rings(geometry)
    if not rings:
        return None
    ring = max(rings, key=lambda r: _ring_area_m2(r, r[0][0], r[0][1]))
    lon0, lat0 = ring[0]
    pts = [_local_xy(x, y, lon0, lat0) for x, y in ring]
    a = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        cross = x1 * y2 - x2 * y1
        a += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    if abs(a) < 1e-9:
        return (sum(p[1] for p in ring) / len(ring), sum(p[0] for p in ring) / len(ring))
    cx /= 3 * a
    cy /= 3 * a
    lon = lon0 + cx / (math.cos(math.radians(lat0)) * 111_320.0)
    lat = lat0 + cy / 110_540.0
    return (lat, lon)


def square_site(lat, lon, acres):
    """A square area of interest of the given acreage centred on a point."""
    side_m = math.sqrt(max(acres, 1.0) * ACRE_M2)
    dlat = side_m / 2 / 110_540.0
    dlon = side_m / 2 / (math.cos(math.radians(lat)) * 111_320.0)
    ring = [
        [lon - dlon, lat - dlat], [lon + dlon, lat - dlat],
        [lon + dlon, lat + dlat], [lon - dlon, lat + dlat], [lon - dlon, lat - dlat],
    ]
    return {"type": "Polygon", "coordinates": [ring]}


def make_site(geometry, name="Candidate site", source="drawn"):
    """Build the shared active-site record used by every SIGNAL tab."""
    if geometry.get("type") not in ("Polygon", "MultiPolygon"):
        raise ValueError("The site boundary must be a polygon.")
    rings = polygon_rings(geometry)
    for ring in rings:
        for x, y in ring:
            if not (-180 <= x <= 180 and -90 <= y <= 90):
                raise ValueError("The site boundary has coordinates outside the valid range.")
    centroid = site_centroid(geometry)
    return {
        "name": name or "Candidate site",
        "geometry": geometry,
        "centroid": centroid,
        "acres": round(site_area_acres(geometry), 1),
        "bbox": site_bbox(geometry),
        "source": source,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }


def _point_in_rings(x, y, rings):
    """Even-odd test across all rings (handles holes and multipart polygons)."""
    inside = False
    for ring in rings:
        n = len(ring)
        for i in range(n):
            x1, y1 = ring[i]
            x2, y2 = ring[(i + 1) % n]
            if (y1 > y) != (y2 > y):
                xin = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                if x < xin:
                    inside = not inside
    return inside


def _seg_dist(p, a, b):
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    if dx == dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _segments_cross(a, b, c, d):
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    return (o1 * o2 < 0) and (o3 * o4 < 0)


def distance_to_site_mi(site, paths):
    """Shortest distance (miles) from the site polygon to point/line vertices.

    `paths` is a list of coordinate lists [(lon, lat), ...]; a point is a
    one-element list. Returns 0 when the feature touches or enters the site.
    """
    lat0, lon0 = site["centroid"]
    rings = polygon_rings(site["geometry"])
    site_rings_xy = [[_local_xy(x, y, lon0, lat0) for x, y in r] for r in rings]
    site_edges = [(r[i], r[(i + 1) % len(r)]) for r in site_rings_xy for i in range(len(r))]
    best = float("inf")
    for path in paths:
        pts = [_local_xy(x, y, lon0, lat0) for x, y in path]
        for p in pts:
            if _point_in_rings(p[0], p[1], site_rings_xy):
                return 0.0
            for a, b in site_edges:
                best = min(best, _seg_dist(p, a, b))
        for p, q in zip(pts, pts[1:]):
            for a, b in site_edges:
                if _segments_cross(p, q, a, b):
                    return 0.0
                best = min(best, _seg_dist(a, p, q))
    return best / MILE_M if best < float("inf") else None


def area_in_site_acres(site, feature_rings, samples=48):
    """Approximate acres of the site covered by a polygon (grid sampling)."""
    lat0, lon0 = site["centroid"]
    rings = polygon_rings(site["geometry"])
    site_xy = [[_local_xy(x, y, lon0, lat0) for x, y in r] for r in rings]
    feat_xy = [[_local_xy(x, y, lon0, lat0) for x, y in r] for r in feature_rings]
    xs = [p[0] for r in site_xy for p in r]
    ys = [p[1] for r in site_xy for p in r]
    fx = [p[0] for r in feat_xy for p in r]
    fy = [p[1] for r in feat_xy for p in r]
    if not fx or max(fx) < min(xs) or min(fx) > max(xs) or max(fy) < min(ys) or min(fy) > max(ys):
        return 0.0
    inside_site = hits = 0
    for i in range(samples):
        for j in range(samples):
            x = min(xs) + (i + 0.5) * (max(xs) - min(xs)) / samples
            y = min(ys) + (j + 0.5) * (max(ys) - min(ys)) / samples
            if _point_in_rings(x, y, site_xy):
                inside_site += 1
                if _point_in_rings(x, y, feat_xy):
                    hits += 1
    if inside_site == 0:
        return 0.0
    return site["acres"] * hits / inside_site


# ============================================================
# ARCGIS QUERY
# ============================================================

def _esri_geometry(geom):
    """Convert Esri JSON geometry to {'kind': 'point'|'line'|'polygon', 'parts': [[(lon,lat),...]]}."""
    if not geom:
        return None
    if "rings" in geom:
        return {"kind": "polygon", "parts": [[tuple(p[:2]) for p in r] for r in geom["rings"] if len(r) >= 3]}
    if "paths" in geom:
        return {"kind": "line", "parts": [[tuple(p[:2]) for p in r] for r in geom["paths"] if len(r) >= 2]}
    if "x" in geom and "y" in geom and geom["x"] is not None:
        return {"kind": "point", "parts": [[(geom["x"], geom["y"])]]}
    return None


def query_layer(url, bbox, radius_mi=0.0, where="1=1", out_fields="*", max_records=1000, timeout=25, extra=None):
    """Query an ArcGIS layer for features in the site bbox expanded by radius."""
    minx, miny, maxx, maxy = bbox
    mid_lat = (miny + maxy) / 2
    dlat = radius_mi / 69.0
    dlon = radius_mi / (69.0 * max(math.cos(math.radians(mid_lat)), 0.1))
    envelope = {
        "xmin": minx - dlon, "ymin": miny - dlat, "xmax": maxx + dlon, "ymax": maxy + dlat,
        "spatialReference": {"wkid": 4326},
    }
    params = {
        "where": where,
        "geometry": json.dumps(envelope),
        "geometryType": "esriGeometryEnvelope",
        "inSR": 4326,
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": out_fields,
        "returnGeometry": "true",
        "outSR": 4326,
        "resultRecordCount": max_records,
        "f": "json",
    }
    params.update(extra or {})
    response = requests.post(url.rstrip("/") + "/query", data=params, headers=HEADERS, timeout=timeout)
    response.raise_for_status()
    body = response.json()
    if "error" in body:
        # Some MapServer layers reject resultRecordCount; retry without it.
        params.pop("resultRecordCount", None)
        response = requests.post(url.rstrip("/") + "/query", data=params, headers=HEADERS, timeout=timeout)
        response.raise_for_status()
        body = response.json()
        if "error" in body:
            raise RuntimeError(str(body["error"].get("message") or body["error"])[:200])
    features = []
    for f in body.get("features") or []:
        geom = _esri_geometry(f.get("geometry"))
        if geom and geom["parts"]:
            features.append({"attributes": f.get("attributes") or {}, "geometry": geom})
    return features, bool(body.get("exceededTransferLimit"))


def _attr(attrs, *names, default=None):
    lower = {str(k).lower(): v for k, v in attrs.items()}
    for name in names:
        value = lower.get(name.lower())
        if value not in (None, "", " ", -999999, "NOT AVAILABLE"):
            return value
    return default


def _num(value):
    try:
        v = float(value)
        return v if math.isfinite(v) and v > -9000 else None
    except (TypeError, ValueError):
        return None


def _result(key, **extra):
    base = {"status": "ok", "source": LAYERS[key]["source"], "url": LAYERS[key]["url"], "items": [], "error": ""}
    base.update(extra)
    return base


# ============================================================
# INDIVIDUAL LOOKUPS
# ============================================================

def lookup_location(site):
    """County, state and FIPS from the FCC Census Area API, elevation from USGS EPQS."""
    lat, lon = site["centroid"]
    out = {"status": "ok", "source": "FCC Census Area API; USGS 3DEP Elevation Point Query",
           "county": None, "state": None, "state_code": None, "county_fips": None,
           "elevation_ft": None, "error": ""}
    try:
        r = requests.get("https://geo.fcc.gov/api/census/area",
                         params={"lat": lat, "lon": lon, "format": "json"}, headers=HEADERS, timeout=12)
        r.raise_for_status()
        results = r.json().get("results") or []
        if results:
            res = results[0]
            out.update(county=res.get("county_name"), state=res.get("state_name"),
                       state_code=res.get("state_code"), county_fips=res.get("county_fips"))
    except Exception as exc:
        out["error"] = f"County lookup failed: {exc}"
    if not out["state_code"]:
        try:
            r = requests.get("https://nominatim.openstreetmap.org/reverse",
                             params={"lat": lat, "lon": lon, "format": "json"}, headers=HEADERS, timeout=10)
            addr = (r.json() or {}).get("address", {})
            out["county"] = out["county"] or addr.get("county")
            out["state"] = out["state"] or addr.get("state")
            out["state_code"] = STATE_CODES.get(str(out["state"] or "").lower())
        except Exception:
            pass
    try:
        r = requests.get("https://epqs.nationalmap.gov/v1/json",
                         params={"x": lon, "y": lat, "wkid": 4326, "units": "Feet", "includeDate": "false"},
                         headers=HEADERS, timeout=10)
        value = _num(r.json().get("value"))
        if value is not None and value > -1000:
            out["elevation_ft"] = round(value)
    except Exception:
        pass
    if not out["state_code"] and not out["county"]:
        out["status"] = "error"
    return out


def lookup_transmission(site):
    res = _result("transmission")
    try:
        feats, truncated = query_layer(
            LAYERS["transmission"]["url"], site["bbox"], SEARCH_RADIUS_MI["transmission"],
            out_fields="ID,VOLTAGE,VOLT_CLASS,OWNER,STATUS,SUB_1,SUB_2,TYPE", max_records=2000)
        for f in feats:
            a = f["attributes"]
            kv = _num(_attr(a, "VOLTAGE"))
            res["items"].append({
                "id": _attr(a, "ID", default=""),
                "voltage_kv": kv if kv and kv > 0 else None,
                "volt_class": _attr(a, "VOLT_CLASS", default="Not recorded"),
                "owner": _attr(a, "OWNER", default="Not recorded"),
                "status": _attr(a, "STATUS", default="Not recorded"),
                "sub_1": _attr(a, "SUB_1", default="Not recorded"),
                "sub_2": _attr(a, "SUB_2", default="Not recorded"),
                "distance_mi": round(distance_to_site_mi(site, f["geometry"]["parts"]) or 0, 2),
                "paths": f["geometry"]["parts"],
            })
        res["items"] = [i for i in res["items"] if i["distance_mi"] <= SEARCH_RADIUS_MI["transmission"]]
        res["items"].sort(key=lambda i: i["distance_mi"])
        res["truncated"] = truncated
    except Exception as exc:
        res.update(status="error", error=str(exc)[:240])
    return res


def lookup_substations(site):
    res = _result("substations")
    try:
        feats, truncated = query_layer(
            LAYERS["substations"]["url"], site["bbox"], SEARCH_RADIUS_MI["substations"],
            where="TYPE = 'SUBSTATION'",
            out_fields="NAME,CITY,STATE,COUNTY,TYPE,STATUS,LINES,MAX_VOLT,MIN_VOLT", max_records=1000)
        for f in feats:
            a = f["attributes"]
            (lon, lat), = f["geometry"]["parts"][0][:1]
            res["items"].append({
                "name": _attr(a, "NAME", default="Unnamed substation"),
                "max_kv": _num(_attr(a, "MAX_VOLT")),
                "min_kv": _num(_attr(a, "MIN_VOLT")),
                "lines": _attr(a, "LINES", default="Not recorded"),
                "status": _attr(a, "STATUS", default="Not recorded"),
                "city": _attr(a, "CITY", default=""),
                "county": _attr(a, "COUNTY", default=""),
                "lat": lat, "lon": lon,
                "distance_mi": round(distance_to_site_mi(site, [[(lon, lat)]]) or 0, 2),
            })
        res["items"] = [i for i in res["items"] if i["distance_mi"] <= SEARCH_RADIUS_MI["substations"]]
        res["items"].sort(key=lambda i: i["distance_mi"])
        res["truncated"] = truncated
    except Exception as exc:
        res.update(status="error", error=str(exc)[:240])
    return res


def lookup_wetlands(site):
    res = _result("wetlands", acres_in_site=0.0, pct_of_site=0.0)
    try:
        feats, truncated = query_layer(
            LAYERS["wetlands"]["url"], site["bbox"], SEARCH_RADIUS_MI["wetlands"],
            out_fields="ATTRIBUTE,WETLAND_TYPE,ACRES", max_records=1000)
        total_in = 0.0
        for f in feats:
            a = f["attributes"]
            rings = f["geometry"]["parts"]
            in_site = area_in_site_acres(site, rings) if f["geometry"]["kind"] == "polygon" else 0.0
            total_in += in_site
            res["items"].append({
                "type": _attr(a, "WETLAND_TYPE", default="Not recorded"),
                "code": _attr(a, "ATTRIBUTE", default=""),
                "feature_acres": _num(_attr(a, "ACRES")),
                "acres_in_site": round(in_site, 2),
                "distance_mi": round(distance_to_site_mi(site, rings) or 0, 2),
                "rings": rings,
            })
        res["items"].sort(key=lambda i: (-i["acres_in_site"], i["distance_mi"]))
        res["acres_in_site"] = round(min(total_in, site["acres"]), 2)
        res["pct_of_site"] = round(100 * res["acres_in_site"] / site["acres"], 1) if site["acres"] else 0.0
        res["truncated"] = truncated
    except Exception as exc:
        res.update(status="error", error=str(exc)[:240])
    return res


def lookup_waterways(site):
    res = _result("waterways", crosses_site=False)
    try:
        feats, truncated = query_layer(
            LAYERS["waterways"]["url"], site["bbox"], SEARCH_RADIUS_MI["waterways"],
            out_fields="*", max_records=1000)
        for f in feats:
            a = f["attributes"]
            d = distance_to_site_mi(site, f["geometry"]["parts"]) or 0
            fcode = _attr(a, "FCODE", "fcode")
            res["items"].append({
                "name": _attr(a, "GNIS_NAME", "gnis_name", default="Unnamed waterway"),
                "ftype": _attr(a, "FTYPE", "ftype", default=""),
                "fcode": fcode,
                "flow": _nhd_flow_label(fcode),
                "distance_mi": round(d, 2),
                "paths": f["geometry"]["parts"],
            })
        res["items"] = [i for i in res["items"] if i["distance_mi"] <= SEARCH_RADIUS_MI["waterways"]]
        res["items"].sort(key=lambda i: i["distance_mi"])
        res["crosses_site"] = any(i["distance_mi"] == 0 for i in res["items"])
        res["truncated"] = truncated
    except Exception as exc:
        res.update(status="error", error=str(exc)[:240])
    return res


def _nhd_flow_label(fcode):
    code = str(fcode or "")
    return {
        "46006": "Perennial stream", "46003": "Intermittent stream", "46007": "Ephemeral stream",
        "55800": "Artificial path", "33600": "Canal / ditch", "33400": "Connector", "42800": "Pipeline",
    }.get(code, "Stream / river" if code.startswith("460") else "Flowline")


def lookup_flood(site):
    res = _result("flood", sfha_acres=0.0, pct_sfha=0.0, zones=[])
    try:
        feats, _ = query_layer(
            LAYERS["flood"]["url"], site["bbox"], 0.0,
            out_fields="FLD_ZONE,ZONE_SUBTY,SFHA_TF", max_records=1000)
        if not feats:
            res.update(status="not_mapped",
                       error="No digitized FEMA NFHL flood-zone data at this site. Check the county's paper FIRM.")
            return res
        zones = {}
        for f in feats:
            a = f["attributes"]
            zone = str(_attr(a, "FLD_ZONE", default="Unknown"))
            sub = str(_attr(a, "ZONE_SUBTY", default="") or "")
            sfha = str(_attr(a, "SFHA_TF", default="F")).upper() == "T"
            acres = area_in_site_acres(site, f["geometry"]["parts"])
            key = (zone, sub, sfha)
            zones[key] = zones.get(key, 0.0) + acres
            if acres > 0:
                res["items"].append({"zone": zone, "subtype": sub, "sfha": sfha,
                                     "acres_in_site": round(acres, 2), "rings": f["geometry"]["parts"]})
        res["zones"] = sorted(
            [{"zone": z, "subtype": s, "sfha": t, "acres_in_site": round(a, 2)}
             for (z, s, t), a in zones.items() if a > 0],
            key=lambda r: -r["acres_in_site"])
        res["sfha_acres"] = round(min(sum(r["acres_in_site"] for r in res["zones"] if r["sfha"]), site["acres"]), 2)
        res["pct_sfha"] = round(100 * res["sfha_acres"] / site["acres"], 1) if site["acres"] else 0.0
    except Exception as exc:
        res.update(status="error", error=str(exc)[:240])
    return res


def lookup_habitat(site):
    res = _result("habitat", in_site=False,
                  ipac_url="https://ipac.ecosphere.fws.gov/location/index")
    try:
        feats, _ = query_layer(
            LAYERS["habitat"]["url"], site["bbox"], SEARCH_RADIUS_MI["habitat"], max_records=500)
        seen = {}
        for f in feats:
            a = f["attributes"]
            d = distance_to_site_mi(site, f["geometry"]["parts"]) or 0
            common = _attr(a, "comname", "common_name", "COMNAME", default="Not recorded")
            sci = _attr(a, "sciname", "scientific_name", "SCINAME", default="")
            status = _attr(a, "listing_st", "status", "LISTING_ST", default="Not recorded")
            key = (common, sci)
            if key not in seen or d < seen[key]["distance_mi"]:
                seen[key] = {"common": common, "scientific": sci, "status": status,
                             "distance_mi": round(d, 2), "kind": f["geometry"]["kind"],
                             "parts": f["geometry"]["parts"]}
        res["items"] = sorted(seen.values(), key=lambda i: i["distance_mi"])
        res["items"] = [i for i in res["items"] if i["distance_mi"] <= SEARCH_RADIUS_MI["habitat"]]
        res["in_site"] = any(i["distance_mi"] == 0 for i in res["items"])
    except Exception as exc:
        res.update(status="error", error=str(exc)[:240])
    return res


# ============================================================
# MARKET, PERMITS, ZONING, SCREENING SCORE
# ============================================================

ISO_BY_STATE = {
    "TX": "ERCOT (most of Texas; parts of East TX, the Panhandle and El Paso are in MISO, SPP or WECC)",
    "GA": "Southern Company Services balancing area (no RTO; SERC)",
    "AL": "Southern Company Services balancing area (no RTO; SERC)",
    "MS": "MISO South or Southern Company, depending on the utility",
    "NC": "Duke Energy Carolinas / Progress balancing areas (no RTO); PJM in the northeast corner",
    "SC": "Duke Energy, Dominion Energy SC or Santee Cooper balancing areas (no RTO)",
    "FL": "Florida utilities (no RTO; FRCC)", "TN": "TVA (no RTO)",
    "CA": "CAISO", "NY": "NYISO",
    "ME": "ISO-NE", "NH": "ISO-NE", "VT": "ISO-NE", "MA": "ISO-NE", "RI": "ISO-NE", "CT": "ISO-NE",
    "PA": "PJM", "NJ": "PJM", "MD": "PJM", "DE": "PJM", "DC": "PJM", "VA": "PJM", "WV": "PJM", "OH": "PJM",
    "IL": "PJM (north) or MISO (central / south)", "IN": "MISO (most) or PJM", "MI": "MISO (most) or PJM",
    "KY": "PJM, MISO, TVA or LG&E/KU", "MN": "MISO", "WI": "MISO", "IA": "MISO", "MO": "MISO or SPP",
    "AR": "MISO or SPP", "LA": "MISO South (most)", "ND": "MISO or SPP", "SD": "SPP or MISO",
    "KS": "SPP", "OK": "SPP", "NE": "SPP", "NM": "SPP (east) or WECC utilities",
}


def indicative_market(state_code):
    return ISO_BY_STATE.get(state_code or "", "Not mapped; confirm the balancing authority with the local utility")


def _permit(level, permit, agency, trigger, status, link=""):
    return {"level": level, "permit": permit, "agency": agency, "trigger": trigger,
            "status": status, "link": link}


def build_permits(dd, technology="Solar"):
    """Indicative permit list driven by what the screening found. Not legal advice."""
    st_code = (dd.get("location") or {}).get("state_code") or ""
    wet = dd.get("wetlands") or {}
    water = dd.get("waterways") or {}
    flood = dd.get("flood") or {}
    hab = dd.get("habitat") or {}
    near_wet = any(i["distance_mi"] <= 0.1 for i in wet.get("items", []))
    in_wet = (wet.get("acres_in_site") or 0) > 0
    crosses = water.get("crosses_site")
    near_water = any(i["distance_mi"] <= 0.1 for i in water.get("items", []))
    sfha = (flood.get("sfha_acres") or 0) > 0
    hab_in = hab.get("in_site")
    hab_near = bool(hab.get("items"))
    wind = "wind" in technology.lower()
    fed_nexus = in_wet or crosses

    p = []
    # ---------------- Federal ----------------
    p.append(_permit("Federal", "Clean Water Act Section 404 permit (Nationwide 51/57 or Individual)",
                     "U.S. Army Corps of Engineers",
                     "Wetlands or streams mapped inside the site" if (in_wet or crosses)
                     else "Wetlands or streams mapped within 0.1 mi" if (near_wet or near_water)
                     else "No mapped wetlands or streams on site; confirm with a delineation",
                     "Likely required if any fill" if (in_wet or crosses)
                     else "Screen / confirm" if (near_wet or near_water) else "Unlikely (confirm)",
                     "https://www.usace.army.mil/Missions/Civil-Works/Regulatory-Program-and-Permits/"))
    p.append(_permit("Federal", "Wetland delineation and Approved / Preliminary Jurisdictional Determination",
                     "U.S. Army Corps of Engineers", "Recommended for every site before layout",
                     "Recommended", "https://www.usace.army.mil/Missions/Civil-Works/Regulatory-Program-and-Permits/"))
    p.append(_permit("Federal", "Endangered Species Act review (IPaC; Section 7 or 10 consultation)",
                     "U.S. Fish and Wildlife Service",
                     "Designated critical habitat inside the site" if hab_in
                     else "Critical habitat within 5 mi" if hab_near
                     else "No critical habitat within 5 mi; listed species can still occur",
                     "Likely consultation" if hab_in else "Screen / confirm",
                     "https://ipac.ecosphere.fws.gov/location/index"))
    p.append(_permit("Federal", "Bald and Golden Eagle Protection Act / Migratory Bird Treaty Act review",
                     "U.S. Fish and Wildlife Service",
                     "Wind turbines" if wind else "Nest or roost surveys during clearing",
                     "Screen / confirm", "https://www.fws.gov/program/eagle-management"))
    p.append(_permit("Federal", "FAA Form 7460-1 Notice of Proposed Construction",
                     "Federal Aviation Administration",
                     "Wind turbines or any structure over 200 ft, or near an airport" if wind
                     else "Tall structures (e.g. transmission poles) or proximity to airports",
                     "Likely required" if wind else "Screen / confirm",
                     "https://oeaaa.faa.gov/"))
    p.append(_permit("Federal", "NHPA Section 106 and NEPA review",
                     "Lead federal agency with the State Historic Preservation Office",
                     "Federal nexus (e.g. a Section 404 permit, federal land or funding)",
                     "Required if federal nexus" if fed_nexus else "Only with federal nexus",
                     "https://www.achp.gov/protecting-historic-properties"))

    # ---------------- State ----------------
    state_rules = {
        "GA": [
            ("NPDES Construction Stormwater General Permit GAR100001 (NOI, ES&PC plan)", "Georgia EPD", "Land disturbance of 1 acre or more", "Likely required", "https://epd.georgia.gov/"),
            ("25-ft state waters buffer (variance if encroaching)", "Georgia EPD", "Streams mapped in or next to the site", "Likely required" if (crosses or near_water) else "Screen / confirm", "https://epd.georgia.gov/"),
            ("Section 401 Water Quality Certification", "Georgia EPD", "Needed with a Section 404 permit", "Required if 404" , "https://epd.georgia.gov/"),
            ("Cultural resources review", "Georgia Historic Preservation Division (SHPO)", "With federal nexus or as diligence", "Screen / confirm", "https://dca.georgia.gov/"),
        ],
        "AL": [
            ("NPDES Construction Stormwater General Permit ALR100000", "Alabama Department of Environmental Management", "Land disturbance of 1 acre or more", "Likely required", "https://adem.alabama.gov/"),
            ("Section 401 Water Quality Certification", "ADEM", "Needed with a Section 404 permit", "Required if 404", "https://adem.alabama.gov/"),
            ("Cultural resources review", "Alabama Historical Commission (SHPO)", "With federal nexus or as diligence", "Screen / confirm", "https://ahc.alabama.gov/"),
        ],
        "NC": [
            ("NPDES Construction Stormwater General Permit NCG010000", "NC DEQ, Division of Energy, Mineral and Land Resources", "Land disturbance of 1 acre or more", "Likely required", "https://www.deq.nc.gov/"),
            ("Erosion and Sedimentation Control Plan approval", "NC DEMLR or delegated local program", "Land disturbance of 1 acre or more", "Likely required", "https://www.deq.nc.gov/"),
            ("Riparian buffer rules (Neuse, Tar-Pamlico, Catawba, Jordan Lake and others)", "NC DEQ, Division of Water Resources", "Streams in a buffered river basin", "Screen / confirm" if (crosses or near_water) else "Unlikely (confirm)", "https://www.deq.nc.gov/"),
            ("Certificate of Public Convenience and Necessity / Report of Proposed Construction (G.S. 62-110.1)", "NC Utilities Commission", "New electric generating facility", "Likely required", "https://www.ncuc.gov/"),
            ("Section 401 Water Quality Certification", "NC DEQ, Division of Water Resources", "Needed with a Section 404 permit", "Required if 404", "https://www.deq.nc.gov/"),
            ("Cultural resources review", "NC State Historic Preservation Office", "With federal nexus or as diligence", "Screen / confirm", "https://www.ncdcr.gov/"),
        ],
        "SC": [
            ("NPDES Construction Stormwater General Permit SCR100000", "SC Department of Environmental Services", "Land disturbance of 1 acre or more", "Likely required", "https://des.sc.gov/"),
            ("Section 401 Water Quality Certification", "SC Department of Environmental Services", "Needed with a Section 404 permit", "Required if 404", "https://des.sc.gov/"),
            ("Siting certificate under the Utility Facility Siting and Environmental Protection Act", "SC Public Service Commission", "Large generating facilities; confirm applicability by size and owner", "Screen / confirm", "https://psc.sc.gov/"),
            ("Cultural resources review", "SC Department of Archives and History (SHPO)", "With federal nexus or as diligence", "Screen / confirm", "https://scdah.sc.gov/"),
        ],
        "TX": [
            ("TPDES Construction Stormwater General Permit TXR150000 (SWPPP; NOI if 5 acres or more)", "Texas Commission on Environmental Quality", "Land disturbance of 1 acre or more", "Likely required", "https://www.tceq.texas.gov/"),
            ("Power Generation Company registration", "Public Utility Commission of Texas", "Selling power in ERCOT", "Likely required", "https://www.puc.texas.gov/"),
            ("Generation interconnection request (RIOO)", "ERCOT and the transmission service provider", "Connecting to the ERCOT grid", "Likely required", "https://www.ercot.com/"),
            ("Wildlife coordination", "Texas Parks and Wildlife Department", "Recommended early coordination; required in some cases", "Screen / confirm", "https://tpwd.texas.gov/"),
            ("Section 401 Water Quality Certification", "TCEQ", "Needed with a Section 404 permit", "Required if 404", "https://www.tceq.texas.gov/"),
            ("Solar lease decommissioning financial assurance (HB 2845, 2023)", "Landowner lease terms under state law", "Solar facilities on leased land", "Screen / confirm", "https://capitol.texas.gov/"),
        ],
    }
    generic_state = [
        ("Construction Stormwater General Permit (state program, or EPA CGP where not delegated)", "State environmental agency or EPA", "Land disturbance of 1 acre or more", "Likely required", "https://www.epa.gov/npdes/stormwater-discharges-construction-activities"),
        ("Section 401 Water Quality Certification", "State environmental agency", "Needed with a Section 404 permit", "Required if 404", ""),
        ("State energy facility siting certificate", "State utility commission or siting board", "Depends on state law and project size", "Screen / confirm", ""),
        ("Cultural resources review", "State Historic Preservation Office", "With federal nexus or as diligence", "Screen / confirm", ""),
        ("State wildlife agency coordination", "State fish and wildlife agency", "Recommended early coordination", "Screen / confirm", ""),
    ]
    for name, agency, trig, status, link in state_rules.get(st_code, generic_state):
        p.append(_permit("State", name, agency, trig, status, link))

    # ---------------- County / local ----------------
    county = (dd.get("location") or {}).get("county") or "County"
    p.append(_permit("County / local", "Zoning approval (permitted use, conditional or special use permit, or rezoning)",
                     f"{county} planning and zoning",
                     "Texas counties generally have no zoning; check city limits and ETJ" if st_code == "TX"
                     else "Required wherever the county or city zones the parcel",
                     "Screen / confirm" if st_code == "TX" else "Likely required", ""))
    p.append(_permit("County / local", "Building, electrical and grading permits", f"{county} building department",
                     "Construction of the facility", "Likely required", ""))
    p.append(_permit("County / local", "Floodplain development permit", f"{county} floodplain administrator",
                     "Part of the site is in a FEMA Special Flood Hazard Area" if sfha else "Only if work is in a mapped floodplain",
                     "Likely required" if sfha else "Unlikely (confirm)", "https://msc.fema.gov/portal/home"))
    p.append(_permit("County / local", "Driveway / road-use and haul-route agreements", "County road department or state DOT",
                     "New site access and heavy construction traffic", "Likely required", ""))
    p.append(_permit("County / local", "Decommissioning plan and financial assurance", f"{county} (per local ordinance)",
                     "Many solar and BESS ordinances require it", "Screen / confirm", ""))
    if "bess" in technology.lower() or "storage" in technology.lower():
        p.append(_permit("County / local", "Fire code review for battery storage (NFPA 855 / IFC)", "Local fire marshal",
                         "Battery energy storage system", "Likely required", "https://www.nfpa.org/"))
    return p


def build_zoning(dd, parcel_zoning=None):
    loc = dd.get("location") or {}
    county = loc.get("county") or ""
    state = loc.get("state") or ""
    st_code = loc.get("state_code") or ""
    q = quote_plus(f"{county} {state} zoning ordinance solar battery storage")
    notes = {
        "TX": "Texas counties generally cannot zone land; zoning applies inside city limits. Check for a city ETJ, county subdivision and floodplain rules, and any local solar or BESS ordinance.",
        "GA": "Most Georgia counties zone land, and many have adopted solar ordinances (setbacks, screening, decommissioning). Check for a conditional use or special use requirement.",
        "AL": "Many rural Alabama counties have no zoning; municipalities usually do. Confirm whether the parcel is inside a zoned jurisdiction.",
        "NC": "North Carolina counties commonly zone land and many have solar ordinances, often requiring a special use permit with decommissioning provisions.",
        "SC": "South Carolina counties increasingly zone rural land and have adopted solar ordinances; several have moratoria at times. Confirm current status.",
    }
    return {
        "county": county, "state": state,
        "parcel_zoning": parcel_zoning,
        "state_note": notes.get(st_code, "Zoning is set by the county or municipality. Check the local zoning map, ordinance and any solar, wind or BESS provisions."),
        "links": [
            {"label": f"Search: {county} zoning ordinance (solar / BESS)", "url": f"https://www.google.com/search?q={q}"},
            {"label": "Municode code library", "url": "https://library.municode.com/"},
            {"label": f"Search: {county} GIS / parcel viewer", "url": "https://www.google.com/search?q=" + quote_plus(f"{county} {state} GIS parcel zoning map")},
        ],
        "source": "Parcel zoning field from Parceled when available; otherwise county records to confirm",
    }


def screening_score(dd):
    """Transparent screening score built only from fields that were actually retrieved."""
    factors = []

    def add(name, weight, score, basis):
        factors.append({"factor": name, "weight": weight, "score": score, "basis": basis})

    tx = dd.get("transmission") or {}
    if tx.get("status") == "ok":
        hv = [i for i in tx["items"] if (i["voltage_kv"] or 0) >= 69]
        d = hv[0]["distance_mi"] if hv else None
        s = 10 if d is None else 100 if d <= 1 else 80 if d <= 3 else 60 if d <= 5 else 35
        add("Transmission (69 kV+)", 25, s, f"Nearest line {d} mi" if d is not None else "None within 10 mi")
    sub = dd.get("substations") or {}
    if sub.get("status") == "ok":
        d = sub["items"][0]["distance_mi"] if sub["items"] else None
        s = 10 if d is None else 100 if d <= 2 else 80 if d <= 5 else 55 if d <= 10 else 30
        add("Substation proximity", 20, s, f"Nearest substation {d} mi" if d is not None else "None within 15 mi")
    wet = dd.get("wetlands") or {}
    if wet.get("status") == "ok":
        pct = wet.get("pct_of_site", 0)
        s = 100 if pct == 0 else 80 if pct < 5 else 55 if pct < 15 else 25
        add("Wetlands", 20, s, f"{pct}% of site mapped NWI wetland")
    fl = dd.get("flood") or {}
    if fl.get("status") == "ok":
        pct = fl.get("pct_sfha", 0)
        s = 100 if pct == 0 else 80 if pct < 5 else 50 if pct < 20 else 20
        add("FEMA flood (SFHA)", 15, s, f"{pct}% of site in SFHA")
    hab = dd.get("habitat") or {}
    if hab.get("status") == "ok":
        near = hab["items"][0]["distance_mi"] if hab["items"] else None
        s = 100 if near is None else 20 if near == 0 else 60 if near <= 1 else 85
        add("Critical habitat", 10, s, "None within 5 mi" if near is None else f"Nearest {near} mi")
    wat = dd.get("waterways") or {}
    if wat.get("status") == "ok":
        add("Streams crossing site", 10, 60 if wat.get("crosses_site") else 100,
            "Stream crosses site" if wat.get("crosses_site") else "No mapped stream crosses site")
    total_w = sum(f["weight"] for f in factors)
    score = round(sum(f["weight"] * f["score"] for f in factors) / total_w) if total_w else None
    return {"score": score, "coverage_pct": total_w, "factors": factors}


def run_due_diligence(site, technology="Solar", progress=None):
    """Run every lookup for the site. `progress(label, fraction)` is optional."""
    steps = [
        ("location", "County, state and elevation", lookup_location),
        ("transmission", "Transmission lines", lookup_transmission),
        ("substations", "Substations", lookup_substations),
        ("wetlands", "Wetlands (NWI)", lookup_wetlands),
        ("waterways", "Streams and rivers (NHD)", lookup_waterways),
        ("flood", "FEMA flood zones", lookup_flood),
        ("habitat", "Critical habitat (USFWS)", lookup_habitat),
    ]
    dd = {"site": site, "technology": technology,
          "run_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    for idx, (key, label, fn) in enumerate(steps):
        if progress:
            progress(label, idx / len(steps))
        dd[key] = fn(site)
    loc = dd["location"]
    dd["market"] = indicative_market(loc.get("state_code"))
    dd["permits"] = build_permits(dd, technology)
    dd["zoning"] = build_zoning(dd)
    dd["score"] = screening_score(dd)
    if progress:
        progress("Done", 1.0)
    return dd


def compat_site_data(dd):
    """Fields the existing I and N tabs read from st.session_state['site_data']."""
    site = dd["site"]
    tx = dd.get("transmission", {}).get("items") or []
    sub = dd.get("substations", {}).get("items") or []
    loc = dd.get("location") or {}
    flood = dd.get("flood") or {}
    zone = flood["zones"][0]["zone"] if flood.get("zones") else ("Not mapped" if flood.get("status") == "not_mapped" else "Not available")
    hab = dd.get("habitat") or {}
    return {
        "lat": site["centroid"][0], "lon": site["centroid"][1],
        "county": loc.get("county") or "Unknown", "state": loc.get("state") or "Unknown",
        "total_acres": site["acres"],
        "nearest_trans_dist_mi": tx[0]["distance_mi"] if tx else "None within 10",
        "nearest_sub_dist_mi": sub[0]["distance_mi"] if sub else "None within 15",
        "wholesale_market": dd.get("market"),
        "flood_zone": zone,
        "species_concerns": "Critical habitat in site" if hab.get("in_site") else (f"{len(hab.get('items', []))} within 5 mi" if hab.get("status") == "ok" else "Not available"),
        "permits_needed": sum(1 for p in dd.get("permits", []) if p["status"].startswith("Likely")),
        "community_sentiment": "Not assessed (upload records in N)",
        "provenance": {"Screening": "Public GIS lookups (see report sources)"},
    }
