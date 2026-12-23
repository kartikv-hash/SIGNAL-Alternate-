"""SIGNAL - Aviation (FAA), telecom (FCC) and the complete site KMZ.

1. FAA screening (free, public FAA Aeronautical Information Services layers):
   airports and heliports, runways, Daily Digital Obstacle File, Class B/C/D/E airspace,
   Special Use Airspace (restricted, MOA, warning, prohibited), UAS Facility Map ceilings, and a
   14 CFR Part 77 notice screen (when a structure needs FAA Form 7460-1).
2. FCC screening: Antenna Structure Registration, cellular, microwave and AM/FM towers (FCC data
   hosted by HIFLD), and FCC Broadband Data Collection (BDC) fixed broadband by H3 hexagon
   (fiber coverage and providers), giving a connectivity score for data-center siting.
3. One KMZ with everything the user ticks: site boundary and due-diligence report balloon,
   terrain shading, slope and contours, wetlands, streams, FEMA flood zones, critical habitat,
   transmission and substations, land parcels with owner details, land ownership, FAA, FCC and
   competing projects. Each layer is its own folder, so it can be switched on and off in
   Google Earth, ArcGIS or Civil 3D.

Called from signal_site_ui.render_signal_s():
    render_aviation_telecom(site, dd)
    render_kmz_builder(site, dd)
"""

import html
import io
import json
import math
import zipfile
from datetime import datetime, timezone

import signal_geo as sg

try:
    import streamlit as st
except Exception:  # pragma: no cover
    st = None

RED = "#E8392D"
MI_FT = 5280.0

# ---------------- FAA (Aeronautical Information Services open data) ----------------
FAA_BASE = "https://services6.arcgis.com/ssFJjBXIUyZDrSYZ/arcgis/rest/services"
FAA = {
    "airports": f"{FAA_BASE}/US_Airport/FeatureServer/0",
    "runways": f"{FAA_BASE}/Runways/FeatureServer/0",
    "obstacles": f"{FAA_BASE}/Digital_Obstacle_File/FeatureServer/0",
    "class_airspace": f"{FAA_BASE}/Class_Airspace/FeatureServer/0",
    "sua": f"{FAA_BASE}/Special_Use_Airspace/FeatureServer/0",
    "uas": f"{FAA_BASE}/FAA_UAS_FacilityMap_Data/FeatureServer/0",
}
FAA_SOURCE = "FAA Aeronautical Information Services open data (ais-faa.opendata.arcgis.com)"
FAA_OEAAA = "https://oeaaa.faa.gov/oeaaa/external/portal.jsp"

# ---------------- FCC (FCC data hosted by HIFLD; NASA NCCS mirror first) ----------------
HIFLD_COMMS = ["https://maps.nccs.nasa.gov/mapping/rest/services/hifld_open/communications/FeatureServer"]
FCC_TOWERS = {  # key: (layer id in the HIFLD communications service, label)
    "asr": (1, "Antenna structures (FCC ASR)"),
    "cell": (3, "Cellular towers"),
    "microwave": (8, "Microwave towers"),
    "am": (0, "AM broadcast towers"),
    "fm": (4, "FM broadcast towers"),
}
FCC_CELL_FALLBACK = "https://services1.arcgis.com/Hp6G80Pky0om7QvQ/ArcGIS/rest/services/Cellular_Towers_New/FeatureServer/0"
BDC_BASE = "https://services.arcgis.com/jIL9msH9OI208GCb/ArcGIS/rest/services"
BDC_SERVICES = [  # newest first; the first one that answers is used
    "FCC_Broadband_Data_Collection_December_2025", "FCC_Broadband_Data_Collection_June_2025",
    "FCC_Broadband_Data_Collection_December_2024", "FCC_Broadband_Data_Collection_June_2024",
    "FCC_Broadband_Data_Collection_June_2024_TEST", "FCC_Broadband_Data_Collection_December_2023_ver3",
]
FCC_SOURCE = "FCC Antenna Structure Registration and ULS towers (via HIFLD) and FCC Broadband Data Collection (Esri Living Atlas)"


# ============================================================
# SMALL HELPERS
# ============================================================

def _a(attrs, *names, default=None):
    return sg._attr(attrs or {}, *names, default=default)


def _num(v):
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except Exception:
        return None


def _esc(t):
    return html.escape(str(t if t is not None else ""))


def _kcolor(hex_color, alpha=1.0):
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"{int(round(alpha * 255)):02x}{b}{g}{r}".lower()


def _coords(points, z=0):
    return " ".join(f"{x:.6f},{y:.6f},{z}" for x, y in points)


def _ring_area(ring):
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1])) / 2.0


def _polygons(rings):
    """Group Esri rings (outer clockwise, holes counter-clockwise) into [outer, *holes] polygons."""
    polys = []
    for r in rings:
        if len(r) < 3:
            continue
        if _ring_area(list(r)) <= 0 or not polys:   # clockwise in lon/lat = outer ring
            polys.append([r])
        else:
            polys[-1].append(r)
    return polys


def _poly_kml(rings, extrude=False):
    out = []
    for poly in _polygons(rings):
        inner = "".join(f"<innerBoundaryIs><LinearRing><coordinates>{_coords(h)}</coordinates></LinearRing></innerBoundaryIs>"
                        for h in poly[1:])
        out.append(f"<Polygon><tessellate>1</tessellate><outerBoundaryIs><LinearRing><coordinates>{_coords(poly[0])}"
                   f"</coordinates></LinearRing></outerBoundaryIs>{inner}</Polygon>")
    return "<MultiGeometry>" + "".join(out) + "</MultiGeometry>" if len(out) != 1 else out[0]


def _lines_kml(paths):
    out = [f"<LineString><tessellate>1</tessellate><coordinates>{_coords(p)}</coordinates></LineString>" for p in paths if len(p) >= 2]
    return "<MultiGeometry>" + "".join(out) + "</MultiGeometry>" if len(out) != 1 else (out[0] if out else "")


def _point_kml(lon, lat):
    return f"<Point><coordinates>{lon:.6f},{lat:.6f},0</coordinates></Point>"


def _table(rows, title=None, color=RED):
    body = "".join(f'<tr><td style="padding:3px 10px 3px 0;color:#555;white-space:nowrap">{_esc(k)}</td>'
                   f'<td style="padding:3px 0;color:#111"><b>{_esc(v)}</b></td></tr>'
                   for k, v in rows if v not in (None, "", "None"))
    head = (f'<div style="font:700 13px Arial;color:{color};margin-bottom:4px">{_esc(title)}</div>' if title else "")
    return f'<![CDATA[<div style="font:12px Arial;max-width:420px">{head}<table>{body}</table></div>]]>'


def _ext(rows):
    return "<ExtendedData>" + "".join(f'<Data name="{_esc(k)}"><value>{_esc(v)}</value></Data>'
                                       for k, v in rows if v not in (None, "")) + "</ExtendedData>"


def _placemark(name, style, geom, rows=None, title=None, visible=True):
    rows = rows or []
    return (f"<Placemark><name>{_esc(name)}</name>" + ("" if visible else "<visibility>0</visibility>")
            + f"<styleUrl>#{style}</styleUrl><description>{_table(rows, title or name)}</description>{_ext(rows)}{geom}</Placemark>")


def _dist(site, geom):
    """Miles from the site boundary; 0 when the feature touches the site or the site lies inside it."""
    if not geom or not geom.get("parts"):
        return None
    if geom["kind"] == "polygon":
        lat, lon = site["centroid"]
        if sg._point_in_rings(lon, lat, geom["parts"]):
            return 0.0
    d = sg.distance_to_site_mi(site, geom["parts"])
    return round(d, 2) if d is not None else None


def _first_point(geom):
    p = geom["parts"][0][0]
    return float(p[0]), float(p[1])


def _query(url, site, radius_mi, max_records=1000, simplify=None, where="1=1", timeout=40):
    extra = {"maxAllowableOffset": simplify} if simplify else None
    feats, truncated = sg.query_layer(url, site["bbox"], radius_mi, where=where, max_records=max_records,
                                      timeout=timeout, extra=extra)
    return feats, truncated


# ============================================================
# FAA
# ============================================================

def _airport_type(code):
    c = str(code or "").upper()
    return {"AD": "Airport", "HP": "Heliport", "SP": "Seaplane base", "GL": "Gliderport", "UL": "Ultralight park",
            "BP": "Balloonport"}.get(c, c.title() or "Landing facility")


def _is_public(a):
    v = _a(a, "PRIVATEUSE", "private_use", "FAC_USE", "fac_use")
    s = str(v).strip().upper() if v is not None else ""
    if s in ("0", "N", "NO", "FALSE", "PU", "PUBLIC"):
        return True
    if s in ("1", "Y", "YES", "TRUE", "PR", "PRIVATE"):
        return False
    return True  # unknown -> treat as public (conservative for Part 77)


def faa_lookup(site, radius_mi=20.0):
    out = {"radius_mi": radius_mi, "source": FAA_SOURCE, "errors": {}, "airports": [], "runways": [], "obstacles": [],
           "class_airspace": [], "sua": [], "uas": [], "run_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    # Airports and heliports
    try:
        feats, _ = _query(FAA["airports"], site, max(radius_mi, 5.0))
        for f in feats:
            a, g = f["attributes"], f["geometry"]
            lon, lat = _first_point(g)
            out["airports"].append({
                "ident": _a(a, "IDENT", "ICAO_ID", default=""), "name": _a(a, "NAME", default="Unnamed"),
                "type": _airport_type(_a(a, "TYPE_CODE")), "public": _is_public(a),
                "military": str(_a(a, "MIL_CODE", default="") or "").upper() not in ("", "CIVIL", "N", "NONE"),
                "elev_ft": _num(_a(a, "ELEVATION")), "city": _a(a, "SERVCITY", default=""), "state": _a(a, "STATE", default=""),
                "status": _a(a, "OPERSTATUS", default=""), "lon": lon, "lat": lat, "distance_mi": _dist(site, g), "raw": a})
        out["airports"].sort(key=lambda r: r["distance_mi"] if r["distance_mi"] is not None else 999)
    except Exception as exc:
        out["errors"]["airports"] = str(exc)[:160]
    # Runways (for the Part 77 distance to the nearest runway)
    try:
        if any(r["distance_mi"] is not None and r["distance_mi"] <= 6 and r["type"] != "Heliport" for r in out["airports"]):
            feats, _ = _query(FAA["runways"], site, 6.0, simplify=0.0001)
            for f in feats:
                a, g = f["attributes"], f["geometry"]
                out["runways"].append({"designator": _a(a, "DESIGNATOR", "NAME", "RWY_ID", default="Runway"),
                                       "length_ft": _num(_a(a, "LENGTH", "LENGTH_FT", "RWY_LEN")),
                                       "airport": _a(a, "AIRPORT_ID", "ARPT_ID", "IDENT", default=""),
                                       "kind": g["kind"], "parts": g["parts"], "distance_mi": _dist(site, g)})
    except Exception as exc:
        out["errors"]["runways"] = str(exc)[:160]
    # Obstacles (Digital Obstacle File)
    try:
        feats, _ = _query(FAA["obstacles"], site, min(radius_mi, 10.0), max_records=1000)
        for f in feats:
            a, g = f["attributes"], f["geometry"]
            lon, lat = _first_point(g)
            out["obstacles"].append({
                "oas": _a(a, "OAS_NUMBER", "OAS", "OAS_NUM", default=""),
                "type": _a(a, "TYPE_CODE", "OBSTACLE_TYPE", "TYPE", default="Obstacle"),
                "agl_ft": _num(_a(a, "AGL", "AGL_HT", "HEIGHT_AGL")), "amsl_ft": _num(_a(a, "AMSL", "AMSL_HT")),
                "lighting": _a(a, "LIGHTING", "LIGHT", default=""), "marking": _a(a, "MARKING", "MARK", default=""),
                "verified": _a(a, "VERIFIED", "VERIFIED_S", "VERIFY_STATUS", default=""),
                "study": _a(a, "STUDY", "STUDY_NUMBER", "FAA_STUDY", default=""),
                "lon": lon, "lat": lat, "distance_mi": _dist(site, g)})
        out["obstacles"].sort(key=lambda r: r["distance_mi"] if r["distance_mi"] is not None else 999)
    except Exception as exc:
        out["errors"]["obstacles"] = str(exc)[:160]
    # Class airspace and special use airspace (polygons, simplified)
    for key, rad in (("class_airspace", 5.0), ("sua", 10.0)):
        try:
            feats, _ = _query(FAA[key], site, rad, max_records=300, simplify=0.0005)
            for f in feats:
                a, g = f["attributes"], f["geometry"]
                if g["kind"] != "polygon":
                    continue
                rec = {"name": _a(a, "NAME", "IDENT", default="Airspace"),
                       "class": _a(a, "CLASS", "LOCAL_TYPE", "TYPE_CODE", default=""),
                       "local_type": _a(a, "LOCAL_TYPE", default=""),
                       "type": _a(a, "TYPE_CODE", "TYPE", default=""),
                       "lower": _a(a, "LOWER_DESC", "LOWER_VAL", default=""), "upper": _a(a, "UPPER_DESC", "UPPER_VAL", default=""),
                       "lower_uom": _a(a, "LOWER_UOM", default=""), "upper_uom": _a(a, "UPPER_UOM", default=""),
                       "times": _a(a, "TIMESOFUSE", "TIMES_OF_USE", default=""), "agency": _a(a, "CONT_AGENT", "CONTROLLING_AGENCY", default=""),
                       "parts": g["parts"], "distance_mi": _dist(site, g)}
                out[key].append(rec)
            out[key].sort(key=lambda r: r["distance_mi"] if r["distance_mi"] is not None else 999)
        except Exception as exc:
            out["errors"][key] = str(exc)[:160]
    # UAS Facility Map grid (ceiling in ft AGL inside controlled airspace)
    try:
        feats, _ = _query(FAA["uas"], site, 0.5, max_records=1000)
        for f in feats:
            a, g = f["attributes"], f["geometry"]
            if g["kind"] != "polygon":
                continue
            d = _dist(site, g)
            out["uas"].append({"ceiling_ft": _num(_a(a, "CEILING")), "airport": _a(a, "APT1_NAME", "ARPT_NAME", "APT1_FAAID", default=""),
                               "parts": g["parts"], "distance_mi": d})
    except Exception as exc:
        out["errors"]["uas"] = str(exc)[:160]
    out["summary"] = faa_summary(site, out)
    return out


def part77(site, faa):
    """14 CFR 77.9 notice screen. Distances are measured from the site boundary to the nearest runway
    (or the airport reference point when no runway geometry is available). Runway length is not
    checked, so the stricter 100:1 / 20,000 ft rule is used for every airport (conservative)."""
    checks = []
    for ap in faa.get("airports", []):
        d = ap.get("distance_mi")
        if d is None:
            continue
        if ap["type"] == "Heliport":
            if d * MI_FT <= 5000 and (ap["public"] or ap["military"]):
                checks.append({"facility": f"{ap['ident']} {ap['name']}".strip(), "kind": "Heliport (25:1 within 5,000 ft)",
                               "distance_ft": round(d * MI_FT), "max_height_ft": round(d * MI_FT / 25)})
            continue
        if not (ap["public"] or ap["military"]):
            continue
        rw = [r["distance_mi"] for r in faa.get("runways", []) if r.get("distance_mi") is not None
              and _close(r, ap)]
        dr = min(rw) if rw else d
        if dr * MI_FT <= 20000:
            checks.append({"facility": f"{ap['ident']} {ap['name']}".strip(), "kind": "Airport (100:1 within 20,000 ft)",
                           "distance_ft": round(dr * MI_FT), "max_height_ft": round(dr * MI_FT / 100)})
    checks.sort(key=lambda c: c["max_height_ft"])
    limit = min([c["max_height_ft"] for c in checks] + [200])
    return {"checks": checks, "max_height_no_notice_ft": limit,
            "text": (f"Structures taller than about {limit:,} ft above ground at the closest point of the site need FAA "
                     f"notice (Form 7460-1) because of {checks[0]['facility']}." if checks else
                     "No public or military airport within 20,000 ft or heliport within 5,000 ft: FAA notice is needed only "
                     "for structures over 200 ft above ground (and for cranes over that height during construction).")}


def _close(runway, airport):
    """Runway belongs to the airport when it is within ~2 miles of the airport reference point."""
    try:
        x, y = runway["parts"][0][0]
        return math.hypot((x - airport["lon"]) * math.cos(math.radians(airport["lat"])), y - airport["lat"]) * 69.0 <= 2.0
    except Exception:
        return False


def faa_summary(site, faa):
    p77 = part77(site, faa)
    airports = faa.get("airports", [])
    public = [a for a in airports if a["type"] != "Heliport" and (a["public"] or a["military"])]
    heli = [a for a in airports if a["type"] == "Heliport"]
    in_class = [c for c in faa.get("class_airspace", []) if c["distance_mi"] == 0]
    cls_names = sorted({str(c["class"] or c["local_type"]) for c in in_class if (c["class"] or c["local_type"])})
    in_sua = [s for s in faa.get("sua", []) if s["distance_mi"] == 0]
    ceilings = [u["ceiling_ft"] for u in faa.get("uas", []) if u["distance_mi"] == 0 and u["ceiling_ft"] is not None]
    tall = [o for o in faa.get("obstacles", []) if (o["distance_mi"] or 99) <= 2]
    score = 100
    flags = []
    if p77["checks"]:
        lim = p77["max_height_no_notice_ft"]
        score -= 30 if lim < 50 else 20 if lim < 100 else 10
        flags.append(p77["text"])
    if any(str(c).upper().startswith(("B", "C", "D", "CLASS B", "CLASS C", "CLASS D")) for c in cls_names):
        score -= 15
        flags.append(f"Site is inside controlled airspace ({', '.join(cls_names)}): drone surveys need LAANC authorization and "
                     "cranes / stacks need FAA review.")
    restricted = [s for s in in_sua if str(s["type"]).upper().startswith(("R", "P"))]
    if restricted:
        score -= 25
        flags.append("Site is under restricted or prohibited airspace (" + ", ".join(sorted({s['name'] for s in restricted})) +
                     "): coordinate with the military before planning tall structures or wind turbines.")
    elif in_sua:
        score -= 10
        flags.append("Site is under special use airspace (" + ", ".join(sorted({s['name'] for s in in_sua})[:4]) +
                     "), usually a military operations area: low-level military flights; relevant to wind turbines and tall stacks.")
    if ceilings:
        flags.append(f"FAA UAS Facility Map ceiling over the site: {min(ceilings):,.0f} ft AGL (drone flights above it need LAANC).")
    return {"score": max(score, 0), "part77": p77, "nearest_public": public[0] if public else None,
            "nearest_heliport": heli[0] if heli else None, "class_in_site": cls_names, "sua_in_site": [s["name"] for s in in_sua],
            "uas_ceiling_ft": min(ceilings) if ceilings else None, "obstacles_2mi": len(tall), "flags": flags}


# ============================================================
# FCC
# ============================================================

def _layer_url(base, lid):
    return f"{base.rstrip('/')}/{lid}"


def fcc_lookup(site, radius_mi=5.0, hex_radius_mi=5.0):
    out = {"radius_mi": radius_mi, "hex_radius_mi": hex_radius_mi, "source": FCC_SOURCE, "errors": {},
           "towers": {k: [] for k in FCC_TOWERS}, "hexes": [], "bdc_vintage": None,
           "run_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    for key, (lid, label) in FCC_TOWERS.items():
        rad = radius_mi * (2 if key == "microwave" else 1)
        urls = [_layer_url(b, lid) for b in HIFLD_COMMS] + ([FCC_CELL_FALLBACK] if key == "cell" else [])
        last = None
        for url in urls:
            try:
                feats, _ = _query(url, site, rad, max_records=1000)
                for f in feats:
                    a, g = f["attributes"], f["geometry"]
                    if g["kind"] != "point":
                        continue
                    lon, lat = _first_point(g)
                    out["towers"][key].append({
                        "name": _a(a, "contname", "licensee", "entity", "callsign", default=label),
                        "id": _a(a, "regnum", "callsign", "facid", "lic_id", default=""),
                        "callsign": _a(a, "callsign", default=""), "licensee": _a(a, "licensee", "contname", "entity", default=""),
                        "height": _a(a, "allstruc", "strucht", "supstruc", "overallht", default=""),
                        "structure": _a(a, "structype", "struc_type", default=""),
                        "city": _a(a, "loccity", "struccity", "city", default=""), "state": _a(a, "locstate", "strucstate", "state", default=""),
                        "frequency": _a(a, "frequency", default=""), "faa_study": _a(a, "faastudy", default=""),
                        "lon": lon, "lat": lat, "distance_mi": _dist(site, g)})
                last = None
                break
            except Exception as exc:
                last = str(exc)[:160]
        if last:
            out["errors"][key] = last
        out["towers"][key].sort(key=lambda r: r["distance_mi"] if r["distance_mi"] is not None else 999)
    # Fixed broadband (FCC BDC) by H3 resolution-8 hexagon
    last = None
    for svc in BDC_SERVICES:
        try:
            feats, _ = _query(f"{BDC_BASE}/{svc}/FeatureServer/5", site, hex_radius_mi, max_records=2000, timeout=45)
            for f in feats:
                a, g = f["attributes"], f["geometry"]
                if g["kind"] != "polygon":
                    continue
                out["hexes"].append({
                    "geoid": _a(a, "GEOID", default=""), "total": _num(_a(a, "TotalBSLs")) or 0,
                    "served": _num(_a(a, "ServedBSLs")) or 0, "unserved": _num(_a(a, "UnservedBSLs")) or 0,
                    "fiber": _num(_a(a, "ServedBSLsFiber")) or 0, "cable": _num(_a(a, "ServedBSLsCable")) or 0,
                    "providers": _num(_a(a, "UniqueProviders")) or 0, "fiber_providers": _num(_a(a, "UniqueProvidersFiber")) or 0,
                    "parts": g["parts"], "distance_mi": _dist(site, g)})
            out["bdc_vintage"] = svc.replace("FCC_Broadband_Data_Collection_", "").replace("_", " ").replace(" ver3", "").replace(" TEST", "")
            last = None
            break
        except Exception as exc:
            last = str(exc)[:160]
    if last:
        out["errors"]["broadband"] = last
    out["summary"] = fcc_summary(out)
    return out


def fcc_summary(fcc):
    hexes = fcc.get("hexes", [])
    total = sum(h["total"] for h in hexes)
    fiber = sum(h["fiber"] for h in hexes)
    share = fiber / total if total else 0.0
    fprov = max([h["fiber_providers"] for h in hexes] + [0])
    prov = max([h["providers"] for h in hexes] + [0])
    with_fiber = [h["distance_mi"] for h in hexes if h["fiber"] > 0 and h["distance_mi"] is not None]
    nearest_fiber = min(with_fiber) if with_fiber else None
    t = fcc.get("towers", {})
    n_cell = len([x for x in t.get("cell", []) if (x["distance_mi"] or 99) <= fcc.get("radius_mi", 5)])
    n_mw = len(t.get("microwave", []))
    n_asr = len(t.get("asr", []))
    score = (35 * min(share / 0.6, 1.0) + 15 * min(fprov / 3.0, 1.0)
             + 20 * (max(0.0, 1 - nearest_fiber / 10.0) if nearest_fiber is not None else 0.0)
             + 15 * min(n_cell / 10.0, 1.0) + 15 * min(n_mw / 5.0, 1.0))
    if not hexes and not any(t.values()):
        score = None
    grade = None if score is None else ("Strong" if score >= 70 else "Moderate" if score >= 45 else "Weak")
    return {"score": None if score is None else round(score), "grade": grade, "fiber_share_pct": round(100 * share, 1),
            "fiber_providers": int(fprov), "providers": int(prov), "nearest_fiber_mi": nearest_fiber,
            "cell_towers": n_cell, "microwave": n_mw, "asr": n_asr, "locations": int(total), "hexes": len(hexes)}


# ============================================================
# REPORT SECTION
# ============================================================

def report_section(faa, fcc):
    paras, tables = [], []
    if faa:
        s = faa["summary"]
        np_ = s.get("nearest_public")
        paras.append(f"Aviation (FAA) screening score {s['score']}/100. "
                     + (f"Nearest public-use airport: {np_['ident']} {np_['name']}, {np_['distance_mi']} mi. " if np_ else
                        f"No public-use airport within {faa['radius_mi']:g} mi. ")
                     + s["part77"]["text"])
        paras.extend(s["flags"][1:] if s["part77"]["checks"] else s["flags"])
        tables.append({"title": "FAA airports and heliports nearby", "sheet": "S - FAA Airports",
                       "columns": ["ID", "Name", "Type", "Public", "Distance (mi)", "City", "State"],
                       "rows": [[a["ident"], a["name"], a["type"], "Yes" if a["public"] else "No", a["distance_mi"], a["city"], a["state"]]
                                for a in faa["airports"][:25]]})
        if s["part77"]["checks"]:
            tables.append({"title": "FAA Part 77 notice screen", "sheet": "S - FAA Part 77",
                           "columns": ["Facility", "Rule", "Distance (ft)", "Max height without notice (ft)"],
                           "rows": [[c["facility"], c["kind"], c["distance_ft"], c["max_height_ft"]] for c in s["part77"]["checks"]]})
        if faa["obstacles"]:
            tables.append({"title": "FAA obstacles (Digital Obstacle File)", "sheet": "S - FAA Obstacles",
                           "columns": ["OAS", "Type", "AGL (ft)", "AMSL (ft)", "Lighting", "Distance (mi)"],
                           "rows": [[o["oas"], o["type"], o["agl_ft"], o["amsl_ft"], o["lighting"], o["distance_mi"]]
                                    for o in faa["obstacles"][:40]], "pdf": len(faa["obstacles"]) <= 15})
    if fcc:
        s = fcc["summary"]
        if s["score"] is not None:
            paras.append(f"Connectivity (FCC) score {s['score']}/100 ({s['grade']}). Fixed broadband ({fcc.get('bdc_vintage') or 'FCC BDC'}) "
                         f"within {fcc['hex_radius_mi']:g} mi: {s['fiber_share_pct']}% of {s['locations']:,} locations served by fiber, "
                         f"up to {s['fiber_providers']} fiber provider(s)"
                         + ((", with fiber-served locations on or touching the site" if s["nearest_fiber_mi"] == 0 else
                             f", nearest fiber-served hexagon {s['nearest_fiber_mi']} mi from the site") if s["nearest_fiber_mi"] is not None else "")
                         + f". {s['cell_towers']} cellular tower(s) within {fcc['radius_mi']:g} mi and {s['microwave']} microwave tower(s) "
                         f"within {2 * fcc['radius_mi']:g} mi. Fixed broadband to homes and businesses is a proxy for local fiber: "
                         "data centers need diverse long-haul routes, so confirm with carriers.")
        rows = []
        for key, (_, label) in FCC_TOWERS.items():
            for t in fcc["towers"][key][:10]:
                rows.append([label, t["name"], t["id"], t["height"], t["distance_mi"]])
        if rows:
            tables.append({"title": "FCC towers and antenna structures nearby", "sheet": "S - FCC Towers",
                           "columns": ["Layer", "Owner / licensee", "Registration / call sign", "Height", "Distance (mi)"],
                           "rows": rows, "pdf": len(rows) <= 20})
    return {"title": "S - Aviation (FAA) and telecom (FCC)", "paragraphs": paras, "tables": tables}


# ============================================================
# COMPLETE SITE KMZ
# ============================================================

LAYERS = [
    # (group, key, label, default)
    ("Site", "site", "Site boundary + report", True),
    ("Terrain", "terrain", "Terrain shading", True),
    ("Terrain", "slope", "Slope classes", False),
    ("Terrain", "contours", "Contours with elevations", True),
    ("Environmental", "wetlands", "Wetlands (NWI)", True),
    ("Environmental", "streams", "Streams and rivers", True),
    ("Environmental", "flood", "FEMA floodplains", True),
    ("Environmental", "habitat", "Critical habitat", True),
    ("Grid", "transmission", "Transmission lines", True),
    ("Grid", "substations", "Substations", True),
    ("Land", "parcels", "Parcels + owners", True),
    ("Land", "ownership", "Federal / state land", True),
    ("FAA", "airports", "Airports and runways", True),
    ("FAA", "part77", "Part 77 notice zones", True),
    ("FAA", "obstacles", "Obstacles (DOF)", True),
    ("FAA", "airspace", "Class B–E airspace", True),
    ("FAA", "sua", "Special use airspace", True),
    ("FAA", "uas", "Drone (UAS) ceilings", False),
    ("FCC", "towers", "Towers and antennas", True),
    ("FCC", "broadband", "Broadband / fiber", True),
    ("Market", "competitors", "Competing projects", True),
]
GROUP_ICONS = {"Site": "📍", "Terrain": "⛰️", "Environmental": "🌿", "Grid": "⚡", "Land": "🏡", "FAA": "✈️",
               "FCC": "📡", "Market": "☀️"}
GROUP_SHORT = {"Site": "Site", "Terrain": "Terrain", "Environmental": "Environmental", "Grid": "Grid",
               "Land": "Land", "FAA": "FAA aviation", "FCC": "FCC telecom", "Market": "Competitors"}
PICKER_COLUMNS = [["Site", "Terrain", "Land"], ["Environmental", "Grid"], ["FAA"], ["FCC", "Market"]]
GROUP_TITLES = {"Site": "1 · Site and due diligence", "Terrain": "2 · Terrain and contours",
                "Environmental": "3 · Environmental constraints", "Grid": "4 · Grid: transmission and substations",
                "Land": "5 · Land parcels and ownership", "FAA": "6 · FAA aviation", "FCC": "7 · FCC telecom and broadband",
                "Market": "8 · Competing projects"}

STYLE_DEFS = {
    # id: (line hex, line alpha, width, fill hex, fill alpha, icon href, icon scale, icon hex)
    "site": ("#E8392D", 1, 3.5, "#E8392D", 0.12, None, 0, None),
    "tx": ("#C8282B", 1, 2.4, None, 0, None, 0, None),
    "tx_hv": ("#7A0D9C", 1, 3.2, None, 0, None, 0, None),
    "sub": (None, 0, 0, None, 0, "http://maps.google.com/mapfiles/kml/shapes/placemark_square.png", 1.0, "#F2A028"),
    "wet": ("#2E9A7A", 1, 1.2, "#2E9A7A", 0.40, None, 0, None),
    "water": ("#2F86D2", 1, 2.0, None, 0, None, 0, None),
    "flood": ("#3C8AD2", 1, 1.2, "#3C8AD2", 0.35, None, 0, None),
    "flood_x": ("#9AB6D8", 1, 1.0, "#9AB6D8", 0.18, None, 0, None),
    "habitat": ("#8E44AD", 1, 1.5, "#8E44AD", 0.25, None, 0, None),
    "parcel": ("#F2C200", 1, 1.8, "#F2C200", 0.06, None, 0, None),
    "own_fed": ("#E0A100", 1, 1.0, "#E0A100", 0.30, None, 0, None),
    "own_state": ("#2F80ED", 1, 1.0, "#2F80ED", 0.30, None, 0, None),
    "own_tribal": ("#8E44AD", 1, 1.0, "#8E44AD", 0.30, None, 0, None),
    "own_other": ("#16A085", 1, 1.0, "#16A085", 0.30, None, 0, None),
    "airport": (None, 0, 0, None, 0, "http://maps.google.com/mapfiles/kml/shapes/airports.png", 1.2, "#1F4E9A"),
    "heliport": (None, 0, 0, None, 0, "http://maps.google.com/mapfiles/kml/shapes/heliport.png", 1.0, "#1F4E9A"),
    "runway": ("#1F4E9A", 1, 4.0, "#1F4E9A", 0.6, None, 0, None),
    "p77": ("#1F4E9A", 0.9, 1.6, "#1F4E9A", 0.06, None, 0, None),
    "obstacle": (None, 0, 0, None, 0, "http://maps.google.com/mapfiles/kml/shapes/triangle.png", 0.8, "#D35400"),
    "air_bcd": ("#1F4E9A", 1, 2.0, "#1F4E9A", 0.10, None, 0, None),
    "air_e": ("#C2185B", 0.8, 1.2, "#C2185B", 0.04, None, 0, None),
    "sua_r": ("#C1121F", 1, 2.0, "#C1121F", 0.10, None, 0, None),
    "sua_m": ("#6D4C41", 1, 1.6, "#6D4C41", 0.07, None, 0, None),
    "uas": ("#455A64", 0.8, 0.8, "#455A64", 0.08, None, 0, None),
    "asr": (None, 0, 0, None, 0, "http://maps.google.com/mapfiles/kml/shapes/target.png", 0.9, "#6A1B9A"),
    "cell": (None, 0, 0, None, 0, "http://maps.google.com/mapfiles/kml/shapes/target.png", 0.8, "#00897B"),
    "microwave": (None, 0, 0, None, 0, "http://maps.google.com/mapfiles/kml/shapes/target.png", 0.8, "#F57C00"),
    "broadcast": (None, 0, 0, None, 0, "http://maps.google.com/mapfiles/kml/shapes/target.png", 0.8, "#5D4037"),
    "bb0": ("#9E9E9E", 0.7, 0.6, "#9E9E9E", 0.18, None, 0, None),
    "bb1": ("#90CAF9", 0.7, 0.6, "#90CAF9", 0.35, None, 0, None),
    "bb2": ("#42A5F5", 0.7, 0.6, "#42A5F5", 0.40, None, 0, None),
    "bb3": ("#1565C0", 0.7, 0.6, "#1565C0", 0.45, None, 0, None),
    "comp_solar": (None, 0, 0, None, 0, "http://maps.google.com/mapfiles/kml/paddle/ylw-circle.png", 0.9, None),
    "comp_wind": (None, 0, 0, None, 0, "http://maps.google.com/mapfiles/kml/paddle/ltblu-circle.png", 0.9, None),
    "comp_bess": (None, 0, 0, None, 0, "http://maps.google.com/mapfiles/kml/paddle/purple-circle.png", 0.9, None),
    "comp_other": (None, 0, 0, None, 0, "http://maps.google.com/mapfiles/kml/paddle/wht-circle.png", 0.9, None),
    "fp": ("#F2A900", 1, 1.5, "#F2A900", 0.25, None, 0, None),
}
LEGEND = [("site", "Site boundary"), ("tx", "Transmission line"), ("tx_hv", "Transmission 230 kV+"), ("sub", "Substation"),
          ("wet", "Wetland (NWI)"), ("water", "Stream / river"), ("flood", "FEMA SFHA (1% annual)"), ("flood_x", "FEMA other zone"),
          ("habitat", "Critical habitat"), ("parcel", "Parcel"), ("own_fed", "Federal land"), ("own_state", "State land"),
          ("airport", "Airport / heliport"), ("p77", "Part 77 notice zone"), ("obstacle", "FAA obstacle"),
          ("air_bcd", "Class B/C/D airspace"), ("sua_r", "Restricted / prohibited"), ("sua_m", "MOA / other SUA"),
          ("asr", "Antenna structure"), ("cell", "Cell tower"), ("microwave", "Microwave tower"),
          ("bb3", "Fiber-served hexagon"), ("bb0", "No fiber")]


def _styles():
    out = []
    for sid, (lc, la, lw, fc, fa, icon, isc, ic) in STYLE_DEFS.items():
        parts = []
        if icon:
            col = f"<color>{_kcolor(ic)}</color>" if ic else ""
            parts.append(f"<IconStyle>{col}<scale>{isc}</scale><Icon><href>{icon}</href></Icon></IconStyle>"
                         "<LabelStyle><scale>0.7</scale></LabelStyle>")
        else:
            parts.append("<IconStyle><scale>0</scale></IconStyle><LabelStyle><scale>0</scale></LabelStyle>")
        if lc:
            parts.append(f"<LineStyle><color>{_kcolor(lc, la)}</color><width>{lw}</width></LineStyle>")
        if fc:
            parts.append(f"<PolyStyle><color>{_kcolor(fc, fa)}</color></PolyStyle>")
        elif lc:
            parts.append("<PolyStyle><fill>0</fill></PolyStyle>")
        parts.append('<BalloonStyle><text><![CDATA[<b><font size="+1">$[name]</font></b><br/>$[description]]]></text></BalloonStyle>')
        out.append(f'<Style id="{sid}">' + "".join(parts) + "</Style>")
    return "".join(out)


def _legend_png(keys):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    items = [(k, lab) for k, lab in LEGEND if k in keys]
    if not items:
        return None
    h = 0.42 + 0.26 * len(items)
    fig = plt.figure(figsize=(2.6, h), dpi=130)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 2.6)
    ax.set_ylim(0, h)
    ax.axis("off")
    ax.add_patch(Rectangle((0.02, 0.02), 2.56, h - 0.04, facecolor="white", edgecolor="#CCCCCC", alpha=0.93))
    ax.text(0.14, h - 0.24, "SUNSTRIPE SELECT", fontsize=7.5, fontweight="bold", color=RED)
    for i, (k, lab) in enumerate(items):
        y = h - 0.52 - 0.26 * i
        lc, la, lw, fc, fa, icon, isc, ic = STYLE_DEFS[k]
        if icon:
            ax.plot([0.26], [y + 0.07], marker="^" if k == "obstacle" else "o", color=ic or "#888", markersize=6)
        elif fc:
            ax.add_patch(Rectangle((0.14, y), 0.24, 0.15, facecolor=fc, alpha=max(fa, 0.35), edgecolor=lc, lw=1))
        else:
            ax.plot([0.14, 0.38], [y + 0.07, y + 0.07], color=lc, lw=min(lw, 3))
        ax.text(0.48, y + 0.07, lab, fontsize=7, va="center", color="#111827")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", transparent=True)
    plt.close(fig)
    return buf.getvalue()


def _site_balloon(dd, faa=None, fcc=None, extras=None):
    import signal_exports as sx
    site, loc, score = dd["site"], dd.get("location") or {}, dd.get("score") or {}
    lat, lon = site["centroid"]
    rows = [("Acres", f"{site['acres']:,.1f}"), ("County", loc.get("county")), ("State", loc.get("state")),
            ("Technology", dd.get("technology")), ("Screening score", f"{score.get('score', '—')}/100"),
            ("Wholesale market", dd.get("market")), ("Centroid", f"{lat:.5f}, {lon:.5f}"),
            ("Elevation (ft)", loc.get("elevation_ft")), ("Due diligence run", dd.get("run_utc"))]
    if faa:
        rows.append(("Aviation score (FAA)", f"{faa['summary']['score']}/100"))
        rows.append(("FAA notice above (ft AGL)", faa["summary"]["part77"]["max_height_no_notice_ft"]))
    if fcc and fcc["summary"]["score"] is not None:
        rows.append(("Connectivity score (FCC)", f"{fcc['summary']['score']}/100 ({fcc['summary']['grade']})"))
        rows.append(("Fiber-served locations nearby", f"{fcc['summary']['fiber_share_pct']}%"))
    topo = (extras or {}).get("topo")
    if topo and topo.get("zmin") is not None:
        rows.append(("Elevation range on site", f"{topo['zmin']:,.0f} to {topo['zmax']:,.0f} {topo['z_unit']}"))
    land = (extras or {}).get("land")
    if land and land.get("parcels"):
        rows.append(("Parcels / owners", f"{len(land['parcels'])} / {len({p.get('owner') for p in land['parcels'] if p.get('owner')})}"))
    facts = "".join(f"<li>{_esc(f)}</li>" for f in sx.key_findings(dd))
    factors = "".join(f'<tr><td style="padding:2px 8px 2px 0">{_esc(f["factor"])}</td><td style="padding:2px 8px">{_esc(f["weight"])}</td>'
                      f'<td style="padding:2px 0"><b>{_esc(f["score"])}</b></td></tr>' for f in score.get("factors", []))
    permits = "".join(f"<li>{_esc(p.get('permit'))} ({_esc(p.get('agency'))})</li>"
                      for p in dd.get("permits", []) if str(p.get("status", "")).startswith("Likely"))
    table = "".join(f'<tr><td style="padding:2px 10px 2px 0;color:#555">{_esc(k)}</td><td><b>{_esc(v)}</b></td></tr>'
                    for k, v in rows if v not in (None, ""))
    body = (f'<div style="font:12px Arial;max-width:520px;color:#111">'
            f'<div style="background:#050714;color:#fff;padding:8px 10px;font:700 14px Arial">Sunstripe <span style="color:{RED}">SELECT</span>'
            f' · {_esc(site["name"])}</div><table style="margin:8px 0">{table}</table>'
            f'<div style="font:700 12px Arial;color:{RED};margin-top:6px">KEY FINDINGS</div><ul style="margin:4px 0 6px 16px;padding:0">{facts}</ul>'
            + (f'<div style="font:700 12px Arial;color:{RED}">SCORE FACTORS</div><table><tr><th align="left">Factor</th>'
               f'<th align="left">Weight</th><th align="left">Score</th></tr>{factors}</table>' if factors else "")
            + (f'<div style="font:700 12px Arial;color:{RED};margin-top:6px">PERMITS LIKELY REQUIRED</div><ul style="margin:4px 0 6px 16px;padding:0">{permits}</ul>' if permits else "")
            + ((f'<div style="font:700 12px Arial;color:{RED};margin-top:6px">AVIATION</div><ul style="margin:4px 0 6px 16px;padding:0">'
                + "".join(f"<li>{_esc(f)}</li>" for f in faa["summary"]["flags"] or [faa["summary"]["part77"]["text"]]) + "</ul>") if faa else "")
            + '<div style="color:#777;font-size:10px;margin-top:6px">Screening from public GIS data; not a survey, title or legal opinion.</div></div>')
    return rows, f"<![CDATA[{body}]]>"


def _folder(name, content, open_=False, visible=True):
    if not content:
        return ""
    return (f"<Folder><name>{_esc(name)}</name>" + ("<open>1</open>" if open_ else "")
            + ("" if visible else "<visibility>0</visibility>") + "".join(content) + "</Folder>")


def build_site_kmz(dd, selected, faa=None, fcc=None, topo=None, land=None, comps=None):
    """Return (kmz bytes, manifest rows [layer, features])."""
    site = dd["site"]
    sel = set(selected)
    manifest, used_styles = [], set()
    files = {}
    groups = {g: [] for g in GROUP_TITLES}

    def add(group, folder_name, items, styles=(), visible=True):
        items = [i for i in items if i]
        if items:
            groups[group].append(_folder(folder_name, items, visible=visible))
            manifest.append([GROUP_TITLES[group], folder_name, len(items)])
            used_styles.update(x for x in styles if any(f"#{x}<" in i for i in items))

    # 1 Site
    if "site" in sel:
        rows, balloon = _site_balloon(dd, faa, fcc, {"topo": topo, "land": land})
        polys = [site["geometry"]["coordinates"]] if site["geometry"]["type"] == "Polygon" else site["geometry"]["coordinates"]
        gparts = []
        for poly in polys:
            rr = [[tuple(p[:2]) for p in r] for r in poly]
            inner = "".join(f"<innerBoundaryIs><LinearRing><coordinates>{_coords(h)}</coordinates></LinearRing></innerBoundaryIs>"
                            for h in rr[1:])
            gparts.append(f"<Polygon><tessellate>1</tessellate><outerBoundaryIs><LinearRing><coordinates>{_coords(rr[0])}"
                          f"</coordinates></LinearRing></outerBoundaryIs>{inner}</Polygon>")
        geom = gparts[0] if len(gparts) == 1 else "<MultiGeometry>" + "".join(gparts) + "</MultiGeometry>"
        pm = (f"<Placemark><name>{_esc(site['name'])}</name><styleUrl>#site</styleUrl><description>{balloon}</description>"
              f"{_ext(rows)}{geom}</Placemark>")
        lat, lon = site["centroid"]
        ctr = (f"<Placemark><name>{_esc(site['name'])} (centroid)</name><styleUrl>#site</styleUrl>"
               f"<description>{balloon}</description>{_point_kml(lon, lat)}</Placemark>")
        add("Site", "Site boundary and due-diligence report", [pm, ctr], ["site"])

    # 2 Terrain
    if topo and topo.get("geom") == site["geometry"] and not topo.get("error"):
        quad = " ".join(f"{x:.7f},{y:.7f}" for x, y in topo["quad"])
        rng = f"{topo['zmin']:,.0f} to {topo['zmax']:,.0f} {topo['z_unit']} (NAVD88)"
        if "terrain" in sel and topo.get("terrain_png"):
            files["files/terrain.png"] = topo["terrain_png"]
            add("Terrain", "Terrain shading (elevation)", [
                f"<GroundOverlay><name>Terrain {topo['zmin']:,.0f}–{topo['zmax']:,.0f} {topo['z_unit']} NAVD88</name>"
                f"<description>{_table([('Source', topo.get('source')), ('CRS of the DEM', topo.get('crs')), ('Range', rng)], 'Terrain')}</description>"
                f"<color>d9ffffff</color><drawOrder>1</drawOrder><Icon><href>files/terrain.png</href></Icon>"
                f"<gx:LatLonQuad><coordinates>{quad}</coordinates></gx:LatLonQuad></GroundOverlay>"])
        if "slope" in sel and topo.get("slope_png"):
            files["files/slope.png"] = topo["slope_png"]
            add("Terrain", "Slope classes (green <2%, light green 2–5%, yellow 5–10%, orange 10–15%, red >15%)", [
                f"<GroundOverlay><name>Slope inside the site</name><drawOrder>2</drawOrder><Icon><href>files/slope.png</href></Icon>"
                f"<gx:LatLonQuad><coordinates>{quad}</coordinates></gx:LatLonQuad></GroundOverlay>"], visible="terrain" not in sel)
        if "contours" in sel and topo.get("contours"):
            groups["Terrain"].append(f"<Folder><name>Contours ({topo['interval']:g} {topo['z_unit']}, NAVD88)</name>{topo['contours']}</Folder>")
            manifest.append([GROUP_TITLES["Terrain"], f"Contours ({topo['interval']:g} {topo['z_unit']})", topo["contours"].count("<LineString>")])

    # 3 Environmental
    wet = (dd.get("wetlands") or {}).get("items", [])
    if "wetlands" in sel:
        add("Environmental", "Wetlands (USFWS NWI)", [
            _placemark(w["type"], "wet", _poly_kml(w["rings"]), [("NWI code", w["code"]), ("Type", w["type"]),
                       ("Acres in site", w["acres_in_site"]), ("Distance (mi)", w["distance_mi"])]) for w in wet[:600] if w.get("rings")], ["wet"])
    if "streams" in sel:
        add("Environmental", "Streams and rivers (USGS NHD)", [
            _placemark(w["name"], "water", _lines_kml(w["paths"]), [("Name", w["name"]), ("Type", w["flow"]),
                       ("Distance (mi)", w["distance_mi"])]) for w in (dd.get("waterways") or {}).get("items", [])[:600] if w.get("paths")], ["water"])
    if "flood" in sel:
        add("Environmental", "FEMA flood zones (NFHL)", [
            _placemark(f"Zone {f['zone']}", "flood" if f["sfha"] else "flood_x", _poly_kml(f["rings"]),
                       [("Zone", f["zone"]), ("Subtype", f["subtype"]), ("Special Flood Hazard Area", "Yes" if f["sfha"] else "No"),
                        ("Acres in site", f["acres_in_site"])]) for f in (dd.get("flood") or {}).get("items", [])[:400] if f.get("rings")],
            ["flood", "flood_x"])
    if "habitat" in sel:
        hab = []
        for h in (dd.get("habitat") or {}).get("items", [])[:200]:
            g = _poly_kml(h["parts"]) if h.get("kind") == "polygon" else _lines_kml(h["parts"])
            hab.append(_placemark(h["common"], "habitat", g, [("Species", h["common"]), ("Scientific name", h["scientific"]),
                                                               ("Listing status", h["status"]), ("Distance (mi)", h["distance_mi"])]))
        add("Environmental", "USFWS critical habitat", hab, ["habitat"])

    # 4 Grid
    if "transmission" in sel:
        add("Grid", "Transmission lines (HIFLD, 10 mi)", [
            _placemark(f"{t['voltage_kv'] or '?'} kV {t['owner']}", "tx_hv" if (t["voltage_kv"] or 0) >= 230 else "tx", _lines_kml(t["paths"]),
                       [("Voltage (kV)", t["voltage_kv"]), ("Owner", t["owner"]), ("Status", t["status"]), ("From", t["sub_1"]),
                        ("To", t["sub_2"]), ("Distance (mi)", t["distance_mi"])])
            for t in (dd.get("transmission") or {}).get("items", [])[:500] if t.get("paths")], ["tx", "tx_hv"])
    if "substations" in sel:
        add("Grid", "Substations (15 mi)", [
            _placemark(s["name"], "sub", _point_kml(s["lon"], s["lat"]),
                       [("Max kV", s["max_kv"]), ("Min kV", s["min_kv"]), ("Lines", s["lines"]), ("Status", s["status"]),
                        ("Distance (mi)", s["distance_mi"])]) for s in (dd.get("substations") or {}).get("items", [])], ["sub"])

    # 5 Land
    if land and land.get("geom") == site["geometry"]:
        if "parcels" in sel:
            pms = []
            for p in land.get("parcels", []):
                if not p.get("rings"):
                    continue
                rows = [("APN / parcel ID", p.get("apn")), ("Owner", p.get("owner")), ("Care of", p.get("care_of")),
                        ("Mailing address", p.get("mail")), ("Situs address", p.get("situs")), ("Parcel acres", p.get("acres")),
                        ("Acres inside site", p.get("in_site_acres")), ("Land value ($)", p.get("land_value")),
                        ("Improvement value ($)", p.get("imp_value")), ("Total value ($)", p.get("total_value")),
                        ("Land use", p.get("land_use")), ("Last sale", p.get("sale_date")), ("County", p.get("county")),
                        ("Legal description", p.get("legal")), ("Source", p.get("source"))]
                pms.append(_placemark(p.get("owner") or p.get("apn") or "Parcel", "parcel", _poly_kml(p["rings"]), rows,
                                      title=f"Parcel {p.get('apn') or ''}"))
            add("Land", "Land parcels with owner information", pms, ["parcel"])
        own = (land.get("ownership") or {}).get("rows", [])
        if "ownership" in sel and own:
            style = {"Federal": "own_fed", "State": "own_state", "Tribal": "own_tribal"}
            add("Land", "Land ownership (BLM Surface Management Agency)", [
                _placemark(r["label"], style.get(r["group"], "own_other"), _poly_kml(r["rings"]),
                           [("Surface manager", r["label"]), ("Acres in site", r["acres"]), ("% of site", r["pct"]),
                            ("Managing unit", r.get("units"))]) for r in own if r.get("rings") and r["group"] != "Private"],
                ["own_fed", "own_state", "own_tribal", "own_other"])

    # 6 FAA
    if faa:
        if "airports" in sel:
            pms = [_placemark(f"{a['ident']} {a['name']}".strip(), "heliport" if a["type"] == "Heliport" else "airport",
                              _point_kml(a["lon"], a["lat"]),
                              [("Identifier", a["ident"]), ("Name", a["name"]), ("Type", a["type"]),
                               ("Public use", "Yes" if a["public"] else "No"), ("Military", "Yes" if a["military"] else "No"),
                               ("Elevation (ft)", a["elev_ft"]), ("City", a["city"]), ("State", a["state"]),
                               ("Distance from site (mi)", a["distance_mi"])]) for a in faa["airports"]]
            pms += [_placemark(f"Runway {r['designator']}", "runway",
                               _poly_kml(r["parts"]) if r["kind"] == "polygon" else _lines_kml(r["parts"]),
                               [("Runway", r["designator"]), ("Length (ft)", r["length_ft"]), ("Distance (mi)", r["distance_mi"])])
                    for r in faa.get("runways", [])]
            add("FAA", "Airports, heliports and runways", pms, ["airport", "heliport", "runway"])
        if "part77" in sel:
            zones = []
            for a in faa["airports"]:
                if a["distance_mi"] is None or not (a["public"] or a["military"]):
                    continue
                r_ft = 5000 if a["type"] == "Heliport" else 20000
                if a["distance_mi"] * MI_FT > r_ft + 15000:
                    continue
                ring = [(a["lon"] + (r_ft / 364000.0) / max(math.cos(math.radians(a["lat"])), 0.2) * math.cos(t),
                         a["lat"] + (r_ft / 364000.0) * math.sin(t)) for t in [2 * math.pi * i / 72 for i in range(72, -1, -1)]]
                zones.append(_placemark(f"Part 77 notice zone – {a['ident']}", "p77",
                                        f"<Polygon><tessellate>1</tessellate><outerBoundaryIs><LinearRing><coordinates>{_coords(ring)}</coordinates></LinearRing></outerBoundaryIs></Polygon>",
                                        [("Facility", f"{a['ident']} {a['name']}"),
                                         ("Rule", "25:1 within 5,000 ft (heliport)" if a["type"] == "Heliport" else "100:1 within 20,000 ft (airport)"),
                                         ("Meaning", "Inside this ring, structures above the slope from the runway need FAA Form 7460-1"),
                                         ("Check", FAA_OEAAA)]))
            add("FAA", "Part 77 notice zones (approximate, from the airport reference point)", zones, ["p77"])
        if "obstacles" in sel:
            add("FAA", "Obstacles (FAA Digital Obstacle File)", [
                _placemark(f"{o['type']} {int(o['agl_ft']) if o['agl_ft'] else ''} ft AGL".strip(), "obstacle", _point_kml(o["lon"], o["lat"]),
                           [("OAS number", o["oas"]), ("Type", o["type"]), ("Height AGL (ft)", o["agl_ft"]), ("Height AMSL (ft)", o["amsl_ft"]),
                            ("Lighting", o["lighting"]), ("Marking", o["marking"]), ("Verified", o["verified"]), ("FAA study", o["study"]),
                            ("Distance (mi)", o["distance_mi"])]) for o in faa["obstacles"][:800]], ["obstacle"])
        if "airspace" in sel:
            add("FAA", "Class B / C / D / E airspace", [
                _placemark(f"{c['name']} (Class {c['class']})" if c["class"] else c["name"],
                           "air_e" if str(c["class"]).upper().startswith("E") else "air_bcd", _poly_kml(c["parts"]),
                           [("Name", c["name"]), ("Class", c["class"]), ("Local type", c["local_type"]),
                            ("Floor", f"{c['lower']} {c['lower_uom']}".strip()), ("Ceiling", f"{c['upper']} {c['upper_uom']}".strip()),
                            ("Over the site", "Yes" if c["distance_mi"] == 0 else "No"), ("Distance (mi)", c["distance_mi"])])
                for c in faa["class_airspace"][:150]], ["air_bcd", "air_e"], visible=True)
        if "sua" in sel:
            add("FAA", "Special use airspace (restricted, MOA, warning)", [
                _placemark(s["name"], "sua_r" if str(s["type"]).upper().startswith(("R", "P")) else "sua_m", _poly_kml(s["parts"]),
                           [("Name", s["name"]), ("Type", s["type"]), ("Floor", f"{s['lower']} {s['lower_uom']}".strip()),
                            ("Ceiling", f"{s['upper']} {s['upper_uom']}".strip()), ("Times of use", s["times"]),
                            ("Controlling agency", s["agency"]), ("Over the site", "Yes" if s["distance_mi"] == 0 else "No")])
                for s in faa["sua"][:100]], ["sua_r", "sua_m"])
        if "uas" in sel:
            add("FAA", "UAS facility map ceilings (ft AGL)", [
                _placemark(f"{int(u['ceiling_ft']) if u['ceiling_ft'] is not None else '?'} ft", "uas", _poly_kml(u["parts"]),
                           [("Max drone altitude with LAANC (ft AGL)", u["ceiling_ft"]), ("Airport", u["airport"])])
                for u in faa["uas"][:600]], ["uas"], visible=False)

    # 7 FCC
    if fcc:
        if "towers" in sel:
            sty = {"asr": "asr", "cell": "cell", "microwave": "microwave", "am": "broadcast", "fm": "broadcast"}
            for key, (_, label) in FCC_TOWERS.items():
                add("FCC", label, [
                    _placemark(t["name"], sty[key], _point_kml(t["lon"], t["lat"]),
                               [("Owner / licensee", t["licensee"] or t["name"]), ("Registration / ID", t["id"]), ("Call sign", t["callsign"]),
                                ("Height", t["height"]), ("Structure type", t["structure"]), ("Frequency", t["frequency"]),
                                ("FAA study", t["faa_study"]), ("City", t["city"]), ("State", t["state"]),
                                ("Distance (mi)", t["distance_mi"])]) for t in fcc["towers"][key][:600]], [sty[key]])
        if "broadband" in sel and fcc.get("hexes"):
            pms = []
            for h in fcc["hexes"]:
                share = h["fiber"] / h["total"] if h["total"] else 0
                st_ = "bb0" if h["fiber"] <= 0 else "bb1" if share < 0.34 else "bb2" if share < 0.67 else "bb3"
                pms.append(_placemark(f"{100 * share:.0f}% fiber", st_, _poly_kml(h["parts"]),
                                      [("H3 hexagon", h["geoid"]), ("Broadband locations", int(h["total"])),
                                       ("Served by fiber", int(h["fiber"])), ("Served by cable", int(h["cable"])),
                                       ("Unserved", int(h["unserved"])), ("Providers (any)", int(h["providers"])),
                                       ("Fiber providers", int(h["fiber_providers"])), ("Distance (mi)", h["distance_mi"]),
                                       ("Vintage", fcc.get("bdc_vintage"))]))
            add("FCC", f"Fixed broadband by hexagon (FCC BDC {fcc.get('bdc_vintage') or ''})".strip(), pms, ["bb0", "bb1", "bb2", "bb3"])

    # 8 Competitors
    if comps and comps.get("geom") == site["geometry"] and "competitors" in sel:
        def cstyle(t):
            t = str(t or "").lower()
            return "comp_bess" if "bess" in t or "storage" in t or "battery" in t else "comp_wind" if "wind" in t else \
                "comp_solar" if "solar" in t else "comp_other"
        add("Market", "Competing projects (EIA, queue)", [
            _placemark(r.get("name") or "Project", cstyle(r.get("tech")), _point_kml(r["lon"], r["lat"]),
                       [("Technology", r.get("tech")), ("MW", r.get("mw")), ("Owner", r.get("owner")), ("Status", r.get("status")),
                        ("Year", r.get("year")), ("Distance (mi)", r.get("dist"))]) for r in comps.get("rows", [])[:1500]],
            ["comp_solar", "comp_wind", "comp_bess", "comp_other"])
        add("Market", "Solar project footprints (USGS USPVDB)", [
            _placemark(f.get("name") or "Solar footprint", "fp", _poly_kml(f["rings"]),
                       [("Name", f.get("name")), ("MW (AC)", f.get("mw_ac")), ("MW (DC)", f.get("mw_dc")), ("Year", f.get("year")),
                        ("Acres", f.get("acres"))])
            for f in comps.get("solar_fp", [])[:400] if f.get("rings")], ["fp"])

    # Document
    lat, lon = site["centroid"]
    minx, miny, maxx, maxy = site["bbox"]
    span_m = max((maxx - minx) * 111000 * math.cos(math.radians(lat)), (maxy - miny) * 111000, 500)
    legend = _legend_png(used_styles | ({"site"} if "site" in sel else set()))
    overlay = ""
    if legend:
        files["files/legend.png"] = legend
        overlay = ('<ScreenOverlay><name>Legend</name><Icon><href>files/legend.png</href></Icon>'
                   '<overlayXY x="0" y="1" xunits="fraction" yunits="fraction"/><screenXY x="0.01" y="0.97" xunits="fraction" yunits="fraction"/>'
                   '<size x="0" y="0" xunits="pixels" yunits="pixels"/></ScreenOverlay>')
    body = "".join(f"<Folder><name>{_esc(GROUP_TITLES[g])}</name><open>{1 if g in ('Site',) else 0}</open>{''.join(items)}</Folder>"
                   for g, items in groups.items() if items)
    readme = ("Sunstripe SELECT site KMZ. Layers are grouped in folders you can switch on and off. Click any feature for its details. "
              "Sources: HIFLD, USFWS NWI and critical habitat, USGS NHD and 3DEP, FEMA NFHL, county / state parcel layers, "
              f"BLM SMA, {FAA_SOURCE}, {FCC_SOURCE}. Screening data, not a survey.")
    doc = ('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2" xmlns:gx="http://www.google.com/kml/ext/2.2">'
           f"<Document><name>{_esc(site['name'])} – Sunstripe SELECT</name><open>1</open>"
           f"<Snippet maxLines=\"2\">{_esc(readme[:180])}</Snippet><description>{_esc(readme)}</description>"
           f"<LookAt><longitude>{lon:.6f}</longitude><latitude>{lat:.6f}</latitude><altitude>0</altitude>"
           f"<heading>0</heading><tilt>0</tilt><range>{span_m * 2.6:.0f}</range></LookAt>"
           + _styles() + (topo_styles() if "contours" in sel else "") + overlay + body + "</Document></kml>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", doc.encode("utf-8"))
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue(), manifest


def topo_styles():
    return ('<Style id="topo_major"><LineStyle><color>ff1f5fa6</color><width>2.2</width></LineStyle></Style>'
            '<Style id="topo_minor"><LineStyle><color>b35f8fc8</color><width>1</width></LineStyle></Style>'
            '<Style id="topo_lab"><IconStyle><scale>0</scale></IconStyle><LabelStyle><scale>0.8</scale></LabelStyle></Style>')


# ============================================================
# UI
# ============================================================

if st is not None:
    _cache = st.cache_data
else:  # pragma: no cover
    def _cache(**_k):
        return lambda f: f


@_cache(ttl=24 * 3600, show_spinner=False)
def _cached_faa(geom_json, radius_mi):
    return faa_lookup(sg.make_site(json.loads(geom_json)), radius_mi)


@_cache(ttl=24 * 3600, show_spinner=False)
def _cached_fcc(geom_json, radius_mi):
    return fcc_lookup(sg.make_site(json.loads(geom_json)), radius_mi, radius_mi)


def _card(title, value, sub, color):
    return (f'<div style="border:1px solid #E7E0DB;border-top:4px solid {color};border-radius:10px;padding:12px 14px;'
            f'background:#FFFFFF;height:100%"><div style="font-size:11px;font-weight:800;letter-spacing:1.2px;color:#6B7280">'
            f'{html.escape(title)}</div><div style="font-size:26px;font-weight:800;color:#111827;margin:2px 0">{value}</div>'
            f'<div style="font-size:12.5px;color:#374151">{sub}</div></div>')


def _score_color(v):
    return "#1A7F4B" if v is not None and v >= 70 else "#E0A100" if v is not None and v >= 45 else RED


def get_faa_fcc(site):
    """Results already fetched for this site in this session (or None)."""
    r = st.session_state.get("signal_faa_fcc")
    if r and r.get("geom") == site["geometry"]:
        return r
    return None


def render_aviation_telecom(site, dd):
    import pandas as pd
    import signal_site_ui as ui
    st.markdown('<div class="section-title">Aviation (FAA) and telecom (FCC)</div>', unsafe_allow_html=True)
    st.caption("FAA airports, airspace, obstacles and the Part 77 notice screen; FCC towers and broadband (fiber) coverage. "
               "Use it to check tall structures (wind, stacks, cranes) and data-center connectivity.")
    c1, c2, c3 = st.columns([1, 1, 1.2])
    with c1:
        faa_r = st.select_slider("FAA search radius", [5, 10, 20, 30], value=20, key="signal_faa_radius",
                                 format_func=lambda v: f"{v} mi")
    with c2:
        fcc_r = st.select_slider("FCC search radius", [2, 5, 10], value=5, key="signal_fcc_radius", format_func=lambda v: f"{v} mi")
    with c3:
        st.write("")
        run = st.button("Check FAA and FCC", type="primary", use_container_width=True, key="signal_faa_fcc_run")
    cur = get_faa_fcc(site)
    first_time = cur is None and st.session_state.get("signal_faa_fcc_tried") != site["geometry"]
    if run or first_time:
        st.session_state["signal_faa_fcc_tried"] = site["geometry"]
        gj = json.dumps(site["geometry"])
        faa = fcc = None
        with st.spinner("Checking FAA airports, airspace and obstacles…"):
            try:
                faa = _cached_faa(gj, float(faa_r))
            except Exception as exc:
                st.warning(f"FAA lookup failed: {exc}")
        with st.spinner("Checking FCC towers and broadband coverage…"):
            try:
                fcc = _cached_fcc(gj, float(fcc_r))
            except Exception as exc:
                st.warning(f"FCC lookup failed: {exc}")
        cur = {"geom": site["geometry"], "faa": faa, "fcc": fcc, "faa_r": faa_r, "fcc_r": fcc_r}
        st.session_state["signal_faa_fcc"] = cur
        try:
            ui.set_extra_section("FA", report_section(faa, fcc))
        except Exception:
            pass
    if not cur:
        return
    if (cur["faa_r"], cur["fcc_r"]) != (faa_r, fcc_r):
        st.caption("Search radius changed: press **Check FAA and FCC** to refresh.")
    faa, fcc = cur.get("faa"), cur.get("fcc")
    k = st.columns(4)
    if faa:
        s = faa["summary"]
        np_ = s.get("nearest_public")
        k[0].markdown(_card("AVIATION SCORE", f"{s['score']}/100", "Higher = fewer FAA constraints", _score_color(s["score"])),
                      unsafe_allow_html=True)
        k[1].markdown(_card("FAA NOTICE ABOVE", f"{s['part77']['max_height_no_notice_ft']:,} ft",
                            "Structure height (AGL) that triggers Form 7460-1", "#1F4E9A"), unsafe_allow_html=True)
        k[2].markdown(_card("NEAREST PUBLIC AIRPORT", f"{np_['distance_mi']} mi" if np_ else "None",
                            html.escape(f"{np_['ident']} {np_['name']}") if np_ else f"within {faa['radius_mi']:g} mi", "#1F4E9A"),
                      unsafe_allow_html=True)
    if fcc:
        s2 = fcc["summary"]
        k[3].markdown(_card("CONNECTIVITY SCORE", f"{s2['score']}/100" if s2["score"] is not None else "n/a",
                            f"{s2['grade'] or 'No data'} · {s2['fiber_share_pct']}% fiber nearby", _score_color(s2["score"])),
                      unsafe_allow_html=True)
    t_faa, t_fcc = st.tabs([":material/flight: FAA aviation", ":material/cell_tower: FCC telecom and broadband"])
    with t_faa:
        if not faa:
            st.info("FAA data could not be loaded right now.")
        else:
            st.markdown(f"**Part 77:** {faa['summary']['part77']['text']}")
            for f in faa["summary"]["flags"]:
                if f != faa["summary"]["part77"]["text"]:
                    st.markdown(f"- {f}")
            if faa["airports"]:
                st.dataframe(pd.DataFrame([{"ID": a["ident"], "Name": a["name"], "Type": a["type"], "Public": "Yes" if a["public"] else "No",
                                            "Distance (mi)": a["distance_mi"], "City": a["city"], "State": a["state"]}
                                           for a in faa["airports"][:25]]), hide_index=True, use_container_width=True)
            if faa["summary"]["part77"]["checks"]:
                st.dataframe(pd.DataFrame([{"Facility": c["facility"], "Rule": c["kind"], "Distance (ft)": c["distance_ft"],
                                            "Max height without notice (ft)": c["max_height_ft"]} for c in faa["summary"]["part77"]["checks"]]),
                             hide_index=True, use_container_width=True)
            st.caption(f"{len(faa['obstacles'])} FAA obstacle(s), {len(faa['class_airspace'])} class-airspace area(s) and "
                       f"{len(faa['sua'])} special-use airspace area(s) found. Distances to airports use the nearest runway when FAA "
                       f"runway data is available. Confirm with the FAA Notice Criteria Tool: {FAA_OEAAA}")
            for k_, e in faa["errors"].items():
                st.caption(f"FAA {k_}: not loaded ({e})")
    with t_fcc:
        if not fcc:
            st.info("FCC data could not be loaded right now.")
        else:
            s2 = fcc["summary"]
            m = st.columns(4)
            m[0].metric("Fiber-served locations", f"{s2['fiber_share_pct']}%")
            m[1].metric("Fiber providers (max)", s2["fiber_providers"])
            m[2].metric("Cell towers", s2["cell_towers"])
            m[3].metric("Microwave towers", s2["microwave"])
            st.caption(f"Broadband: FCC Broadband Data Collection {fcc.get('bdc_vintage') or ''} by H3 hexagon within "
                       f"{fcc['hex_radius_mi']:g} mi ({s2['locations']:,} locations). For data centers this shows local fiber; "
                       "long-haul routes and carrier diversity need carrier confirmation.")
            rows = [{"Layer": label, "Owner / licensee": t["licensee"] or t["name"], "ID / call sign": t["id"],
                     "Height": t["height"], "Distance (mi)": t["distance_mi"]}
                    for key, (_, label) in FCC_TOWERS.items() for t in fcc["towers"][key][:15]]
            if rows:
                st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
            for k_, e in fcc["errors"].items():
                st.caption(f"FCC {k_}: not loaded ({e})")


def render_kmz_builder(site, dd):
    st.markdown('<div class="section-title">Complete site KMZ</div>', unsafe_allow_html=True)
    st.caption("Pick what goes into one KMZ for Google Earth, ArcGIS or Civil 3D. Each layer is its own folder with full details "
               "when you click a feature, plus a legend.")
    topo_res = (st.session_state.get("signal_topo") or {}).get("result") or {}
    topo = topo_res.get("kmz") if topo_res else None
    if topo and topo.get("geom") != site["geometry"]:
        topo = None
    land = st.session_state.get("signal_l_result")
    if land and land.get("geom") != site["geometry"]:
        land = None
    comps = st.session_state.get("signal_a_points")
    if comps and comps.get("geom") != site["geometry"]:
        comps = None
    ff = get_faa_fcc(site) or {}
    avail = {
        "terrain": (bool(topo), "Generate contours in Topography above"), "slope": (bool(topo), "Generate contours above"),
        "contours": (bool(topo), "Generate contours above"),
        "parcels": (bool(land and land.get("parcels")), "Run **L · Land** for this site"),
        "ownership": (bool(land and (land.get("ownership") or {}).get("rows")), "Run **L · Land** for this site"),
        "competitors": (bool(comps), "Open **A · Alternatives** for this site"),
    }
    hints = {"Terrain": "Click **Generate contours** in Topography above to add these.",
             "Land": "Run the **L** tab for this site to add these.",
             "Market": "Open the **A** tab for this site to add this."}
    sel = []
    allon = st.toggle("Select every available layer", value=True, key="signal_kmz_all")
    cols = st.columns(4, gap="small")
    for col, col_groups in zip(cols, PICKER_COLUMNS):
        with col:
            for g in col_groups:
                with st.container(border=True):
                    st.markdown(f'<div style="font-size:16px;font-weight:700;color:#111827;margin-bottom:4px">'
                                f'<span style="font-size:20px;margin-right:6px">{GROUP_ICONS[g]}</span>{html.escape(GROUP_SHORT[g])}</div>',
                                unsafe_allow_html=True)
                    missing = False
                    for grp, key, label, default in LAYERS:
                        if grp != g:
                            continue
                        ok, _ = avail.get(key, (True, ""))
                        if not ok:
                            missing = True
                            st.markdown(f'<div style="color:#9CA3AF;font-size:14px;margin:2px 0 6px 2px">'
                                        f'<span style="display:inline-block;width:14px;height:14px;border:1.5px solid #D1D5DB;'
                                        f'border-radius:3px;margin-right:8px;vertical-align:-2px"></span>{html.escape(label)}</div>',
                                        unsafe_allow_html=True)
                            continue
                        if st.checkbox(label, value=allon or default, key=f"signal_kmz_{key}_{int(allon)}"):
                            sel.append(key)
                    if missing and g in hints:
                        st.caption(hints[g])
    if st.button("Build complete KMZ", type="primary", key="signal_kmz_build"):
        faa, fcc = ff.get("faa"), ff.get("fcc")
        need_faa = any(k in sel for k in ("airports", "part77", "obstacles", "airspace", "sua", "uas"))
        need_fcc = any(k in sel for k in ("towers", "broadband"))
        gj = json.dumps(site["geometry"])
        with st.spinner("Building the KMZ…"):
            if need_faa and faa is None:
                try:
                    faa = _cached_faa(gj, float(st.session_state.get("signal_faa_radius", 20)))
                except Exception as exc:
                    st.warning(f"FAA layers skipped: {exc}")
            if need_fcc and fcc is None:
                try:
                    fcc = _cached_fcc(gj, float(st.session_state.get("signal_fcc_radius", 5)))
                except Exception as exc:
                    st.warning(f"FCC layers skipped: {exc}")
            try:
                data, manifest = build_site_kmz(dd, sel, faa=faa, fcc=fcc, topo=topo, land=land, comps=comps)
                st.session_state["signal_kmz"] = {"geom": site["geometry"], "data": data, "manifest": manifest}
            except Exception as exc:
                st.error(f"The KMZ could not be built: {exc}")
    res = st.session_state.get("signal_kmz")
    if res and res.get("geom") == site["geometry"]:
        import pandas as pd
        import signal_exports as sx
        c1, c2 = st.columns([1, 2])
        with c1:
            st.download_button("Download complete KMZ", res["data"], file_name=f"{sx.safe_name(site['name'])}_SELECT_Complete.kmz",
                               mime="application/vnd.google-earth.kmz", type="primary", use_container_width=True,
                               key="signal_kmz_dl")
            st.caption(f"{len(res['data']) / 1e6:,.1f} MB · {sum(r[2] for r in res['manifest']):,} features in "
                       f"{len(res['manifest'])} layers")
        with c2:
            st.dataframe(pd.DataFrame(res["manifest"], columns=["Group", "Layer", "Features"]), hide_index=True,
                         use_container_width=True, height=min(38 + 35 * len(res["manifest"]), 360))
        st.caption("Civil 3D: use MAPIMPORT (or Insert › Map Data) with the KMZ, set the drawing's coordinate system first. "
                   "For contours with true elevations in Civil 3D, use the LandXML / DXF from Topography.")
