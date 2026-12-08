"""SIGNAL site exports: Sunstripe PDF report, KML/KMZ, shapefile, DXF and Excel.

Only reportlab, matplotlib and openpyxl are needed. The shapefile and DXF
writers are plain Python so there is nothing extra to install.

Later SIGNAL phases (I, G, N, A, L) pass their results in as `extra_sections`
so every export grows without changing this interface:

    extra_sections = [
        {"title": "I - Interconnection", "paragraphs": ["..."],
         "tables": [{"title": "Queue near site", "columns": [...], "rows": [[...], ...]}]},
    ]

Keep this file beside app.py.
"""

import io
import math
import struct
import zipfile
from datetime import datetime
from xml.sax.saxutils import escape

NAVY = "#050714"
RED = "#E8392D"
IVORY = "#FBF9F7"
LINE = "#E7E0DB"


# ============================================================
# SHARED HELPERS
# ============================================================

def _site_rings(dd):
    geom = dd["site"]["geometry"]
    if geom["type"] == "Polygon":
        return [geom["coordinates"]]
    return geom["coordinates"]


def _fmt(value, unit="", digits=1, none="Not reported"):
    if value is None or value == "":
        return none
    if isinstance(value, (int, float)):
        text = f"{value:,.{digits}f}" if isinstance(value, float) else f"{value:,}"
        return f"{text}{(' ' + unit) if unit else ''}"
    return str(value)


def safe_name(text):
    keep = "".join(c if c.isalnum() or c in " -_" else "" for c in str(text or "site"))
    return "_".join(keep.split())[:60] or "site"


def key_findings(dd):
    """Plain-language findings built only from retrieved data."""
    out = []
    site = dd["site"]
    loc = dd.get("location") or {}
    out.append(f"{site['name']} covers {site['acres']:,.1f} acres in "
               f"{loc.get('county') or 'an unidentified county'}, {loc.get('state') or 'state not identified'}.")
    tx = dd.get("transmission") or {}
    if tx.get("status") == "ok":
        hv = [i for i in tx["items"] if (i["voltage_kv"] or 0) >= 69]
        if hv:
            i = hv[0]
            out.append(f"Nearest 69 kV+ transmission line: {_fmt(i['voltage_kv'], 'kV', 0)}, owner {i['owner']}, "
                       f"{i['distance_mi']} mi from the site boundary.")
        else:
            out.append("No mapped transmission line of 69 kV or above within 10 miles.")
    else:
        out.append("Transmission lookup did not complete; see the data limitations section.")
    sub = dd.get("substations") or {}
    if sub.get("status") == "ok":
        if sub["items"]:
            s = sub["items"][0]
            out.append(f"Nearest substation: {s['name']} ({_fmt(s['max_kv'], 'kV max', 0)}), {s['distance_mi']} mi away; "
                       f"{len(sub['items'])} substations within 15 miles.")
        else:
            out.append("No mapped substation within 15 miles.")
    wet = dd.get("wetlands") or {}
    if wet.get("status") == "ok":
        out.append(f"Mapped NWI wetlands cover about {wet['acres_in_site']:,.1f} acres ({wet['pct_of_site']}%) of the site.")
    wat = dd.get("waterways") or {}
    if wat.get("status") == "ok":
        out.append("A mapped stream crosses the site." if wat.get("crosses_site")
                   else f"No mapped stream crosses the site; {len(wat['items'])} flowlines within 1 mile.")
    fl = dd.get("flood") or {}
    if fl.get("status") == "ok":
        out.append(f"FEMA Special Flood Hazard Area covers about {fl['sfha_acres']:,.1f} acres ({fl['pct_sfha']}%) of the site.")
    elif fl.get("status") == "not_mapped":
        out.append("FEMA has no digitized flood map for this location; check the paper FIRM.")
    hab = dd.get("habitat") or {}
    if hab.get("status") == "ok":
        if hab["items"]:
            h = hab["items"][0]
            out.append(f"Nearest designated critical habitat: {h['common']} ({h['status']}), {h['distance_mi']} mi away.")
        else:
            out.append("No designated critical habitat within 5 miles (listed species may still be present; run IPaC).")
    likely = [p for p in dd.get("permits", []) if p["status"].startswith("Likely")]
    out.append(f"{len(likely)} permits are flagged as likely required; see the permit register.")
    return out


# ============================================================
# KML / KMZ
# ============================================================

def _kml_coords(points):
    return " ".join(f"{x:.7f},{y:.7f},0" for x, y in points)


def _kml_desc(rows):
    body = "".join(f"<tr><td><b>{escape(str(k))}</b></td><td>{escape(str(v))}</td></tr>" for k, v in rows)
    return f"<![CDATA[<table>{body}</table>]]>"


def build_kml(dd):
    site = dd["site"]
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
        f"<name>{escape(site['name'])} - Sunstripe SELECT</name>",
        '<Style id="site"><LineStyle><color>ff2d39e8</color><width>3</width></LineStyle>'
        '<PolyStyle><color>402d39e8</color></PolyStyle></Style>',
        '<Style id="line"><LineStyle><color>ff2828c8</color><width>2</width></LineStyle></Style>',
        '<Style id="sub"><IconStyle><color>ff28a0f2</color><scale>0.9</scale><Icon>'
        '<href>http://maps.google.com/mapfiles/kml/shapes/placemark_square.png</href></Icon></IconStyle></Style>',
        '<Style id="wet"><LineStyle><color>ff7a9a2e</color></LineStyle><PolyStyle><color>607a9a2e</color></PolyStyle></Style>',
        '<Style id="water"><LineStyle><color>ffd2862f</color><width>2</width></LineStyle></Style>',
        '<Style id="flood"><LineStyle><color>ffd28a3c</color></LineStyle><PolyStyle><color>50d28a3c</color></PolyStyle></Style>',
    ]
    loc = dd.get("location") or {}
    parts.append("<Folder><name>Site boundary</name>")
    for poly in _site_rings(dd):
        inner = "".join(f"<innerBoundaryIs><LinearRing><coordinates>{_kml_coords(r)}</coordinates></LinearRing></innerBoundaryIs>"
                        for r in poly[1:])
        parts.append(
            f"<Placemark><name>{escape(site['name'])}</name><styleUrl>#site</styleUrl>"
            f"<description>{_kml_desc([('Acres', site['acres']), ('County', loc.get('county')), ('State', loc.get('state')), ('Screening score', (dd.get('score') or {}).get('score'))])}</description>"
            f"<Polygon><outerBoundaryIs><LinearRing><coordinates>{_kml_coords(poly[0])}</coordinates></LinearRing></outerBoundaryIs>{inner}</Polygon></Placemark>")
    parts.append("</Folder>")

    def folder(name, items, fn):
        if items:
            parts.append(f"<Folder><name>{escape(name)}</name>")
            for it in items:
                parts.append(fn(it))
            parts.append("</Folder>")

    folder("Substations (15 mi)", (dd.get("substations") or {}).get("items", []), lambda s: (
        f"<Placemark><name>{escape(str(s['name']))}</name><styleUrl>#sub</styleUrl>"
        f"<description>{_kml_desc([('Max kV', s['max_kv']), ('Min kV', s['min_kv']), ('Lines', s['lines']), ('Status', s['status']), ('Distance (mi)', s['distance_mi'])])}</description>"
        f"<Point><coordinates>{s['lon']:.7f},{s['lat']:.7f},0</coordinates></Point></Placemark>"))
    folder("Transmission lines (10 mi)", (dd.get("transmission") or {}).get("items", [])[:400], lambda t: (
        f"<Placemark><name>{escape(_fmt(t['voltage_kv'], 'kV', 0))} {escape(str(t['owner']))}</name><styleUrl>#line</styleUrl>"
        f"<description>{_kml_desc([('Voltage (kV)', t['voltage_kv']), ('Owner', t['owner']), ('Status', t['status']), ('From', t['sub_1']), ('To', t['sub_2']), ('Distance (mi)', t['distance_mi'])])}</description>"
        "<MultiGeometry>" + "".join(f"<LineString><coordinates>{_kml_coords(p)}</coordinates></LineString>" for p in t["paths"]) +
        "</MultiGeometry></Placemark>"))
    folder("NWI wetlands", (dd.get("wetlands") or {}).get("items", [])[:400], lambda w: (
        f"<Placemark><name>{escape(str(w['type']))}</name><styleUrl>#wet</styleUrl>"
        f"<description>{_kml_desc([('NWI code', w['code']), ('Acres in site', w['acres_in_site']), ('Distance (mi)', w['distance_mi'])])}</description>"
        "<MultiGeometry>" + "".join(f"<Polygon><outerBoundaryIs><LinearRing><coordinates>{_kml_coords(r)}</coordinates></LinearRing></outerBoundaryIs></Polygon>" for r in w["rings"]) +
        "</MultiGeometry></Placemark>"))
    folder("Streams and rivers (1 mi)", (dd.get("waterways") or {}).get("items", [])[:400], lambda w: (
        f"<Placemark><name>{escape(str(w['name']))}</name><styleUrl>#water</styleUrl>"
        f"<description>{_kml_desc([('Type', w['flow']), ('Distance (mi)', w['distance_mi'])])}</description>"
        "<MultiGeometry>" + "".join(f"<LineString><coordinates>{_kml_coords(p)}</coordinates></LineString>" for p in w["paths"]) +
        "</MultiGeometry></Placemark>"))
    folder("FEMA flood zones on site", (dd.get("flood") or {}).get("items", [])[:200], lambda f: (
        f"<Placemark><name>Zone {escape(str(f['zone']))}</name><styleUrl>#flood</styleUrl>"
        f"<description>{_kml_desc([('Subtype', f['subtype']), ('SFHA', 'Yes' if f['sfha'] else 'No'), ('Acres in site', f['acres_in_site'])])}</description>"
        "<MultiGeometry>" + "".join(f"<Polygon><outerBoundaryIs><LinearRing><coordinates>{_kml_coords(r)}</coordinates></LinearRing></outerBoundaryIs></Polygon>" for r in f["rings"]) +
        "</MultiGeometry></Placemark>"))
    parts.append("</Document></kml>")
    return "\n".join(parts).encode("utf-8")


def build_kmz(dd):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", build_kml(dd))
    return buf.getvalue()


# ============================================================
# SHAPEFILE (pure Python writer)
# ============================================================

WGS84_PRJ = ('GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],'
             'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]')


def _signed_area(ring):
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1])) / 2


def _shp_record(shape_type, parts):
    if shape_type == 1:
        x, y = parts[0][0]
        return struct.pack("<i2d", 1, x, y)
    pts = [p for part in parts for p in part]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    content = struct.pack("<i4d2i", shape_type, min(xs), min(ys), max(xs), max(ys), len(parts), len(pts))
    offset = 0
    for part in parts:
        content += struct.pack("<i", offset)
        offset += len(part)
    for x, y in pts:
        content += struct.pack("<2d", x, y)
    return content


def _dbf(fields, records):
    """fields: [(name, 'C'|'N', length, decimals)], records: list of lists."""
    now = datetime.now()
    header_len = 32 + 32 * len(fields) + 1
    record_len = 1 + sum(f[2] for f in fields)
    out = struct.pack("<BBBBIHH20x", 3, now.year - 1900, now.month, now.day, len(records), header_len, record_len)
    for name, ftype, length, dec in fields:
        out += struct.pack("<11sc4xBB14x", name.encode("ascii")[:10], ftype.encode("ascii"), length, dec)
    out += b"\r"
    for rec in records:
        row = b" "
        for (name, ftype, length, dec), value in zip(fields, rec):
            if ftype == "N":
                try:
                    text = f"{float(value):.{dec}f}" if value is not None and value != "" else ""
                except (TypeError, ValueError):
                    text = ""
                cell = text.rjust(length)[:length].encode("ascii")
            else:
                cell = str("" if value is None else value).encode("utf-8", "replace")[:length].ljust(length)
            row += cell
        out += row
    return out + b"\x1a"


def _shapefile_layer(name, shape_type, geoms, fields, records):
    """Return {filename: bytes} for one layer (.shp .shx .dbf .prj .cpg)."""
    recs = [_shp_record(shape_type, g) for g in geoms]
    all_pts = [p for g in geoms for part in g for p in part]
    xs, ys = [p[0] for p in all_pts], [p[1] for p in all_pts]
    bbox = (min(xs), min(ys), max(xs), max(ys)) if all_pts else (0, 0, 0, 0)
    shp_body, shx_body, offset = b"", b"", 50
    for i, rec in enumerate(recs, start=1):
        words = len(rec) // 2
        shp_body += struct.pack(">2i", i, words) + rec
        shx_body += struct.pack(">2i", offset, words)
        offset += 4 + words

    def header(total_bytes):
        return (struct.pack(">7i", 9994, 0, 0, 0, 0, 0, total_bytes // 2)
                + struct.pack("<2i", 1000, shape_type)
                + struct.pack("<4d", *bbox) + struct.pack("<4d", 0, 0, 0, 0))

    shp = header(100 + len(shp_body)) + shp_body
    shx = header(100 + len(shx_body)) + shx_body
    return {
        f"{name}.shp": shp, f"{name}.shx": shx, f"{name}.dbf": _dbf(fields, records),
        f"{name}.prj": WGS84_PRJ.encode("ascii"), f"{name}.cpg": b"UTF-8",
    }


def build_shapefile_zip(dd):
    files = {}
    site = dd["site"]
    loc = dd.get("location") or {}
    polys = []
    for poly in _site_rings(dd):
        rings = []
        for k, ring in enumerate(poly):
            ring = [tuple(p) for p in ring]
            if ring[0] != ring[-1]:
                ring.append(ring[0])
            cw = _signed_area(ring) < 0
            if (k == 0 and not cw) or (k > 0 and cw):  # outer clockwise, holes counter-clockwise
                ring = ring[::-1]
            rings.append(ring)
        polys.append(rings)
    files.update(_shapefile_layer(
        "site_boundary", 5, [[r for p in polys for r in p]],
        [("NAME", "C", 80, 0), ("ACRES", "N", 14, 2), ("COUNTY", "C", 60, 0), ("STATE", "C", 40, 0), ("SCORE", "N", 6, 0)],
        [[site["name"], site["acres"], loc.get("county"), loc.get("state"), (dd.get("score") or {}).get("score")]]))
    subs = (dd.get("substations") or {}).get("items", [])
    if subs:
        files.update(_shapefile_layer(
            "substations", 1, [[[(s["lon"], s["lat"])]] for s in subs],
            [("NAME", "C", 80, 0), ("MAX_KV", "N", 10, 1), ("MIN_KV", "N", 10, 1), ("STATUS", "C", 30, 0), ("DIST_MI", "N", 10, 2)],
            [[s["name"], s["max_kv"], s["min_kv"], s["status"], s["distance_mi"]] for s in subs]))
    lines = (dd.get("transmission") or {}).get("items", [])
    if lines:
        files.update(_shapefile_layer(
            "transmission", 3, [t["paths"] for t in lines],
            [("VOLT_KV", "N", 10, 1), ("OWNER", "C", 80, 0), ("STATUS", "C", 30, 0), ("SUB_1", "C", 60, 0), ("SUB_2", "C", 60, 0), ("DIST_MI", "N", 10, 2)],
            [[t["voltage_kv"], t["owner"], t["status"], t["sub_1"], t["sub_2"], t["distance_mi"]] for t in lines]))
    wets = (dd.get("wetlands") or {}).get("items", [])
    if wets:
        files.update(_shapefile_layer(
            "wetlands", 5, [w["rings"] for w in wets],
            [("TYPE", "C", 60, 0), ("NWI_CODE", "C", 20, 0), ("AC_IN_SITE", "N", 12, 2), ("DIST_MI", "N", 10, 2)],
            [[w["type"], w["code"], w["acres_in_site"], w["distance_mi"]] for w in wets]))
    waters = (dd.get("waterways") or {}).get("items", [])
    if waters:
        files.update(_shapefile_layer(
            "waterways", 3, [w["paths"] for w in waters],
            [("NAME", "C", 80, 0), ("FLOW_TYPE", "C", 30, 0), ("DIST_MI", "N", 10, 2)],
            [[w["name"], w["flow"], w["distance_mi"]] for w in waters]))
    floods = (dd.get("flood") or {}).get("items", [])
    if floods:
        files.update(_shapefile_layer(
            "flood_zones", 5, [f["rings"] for f in floods],
            [("ZONE", "C", 10, 0), ("SUBTYPE", "C", 80, 0), ("SFHA", "C", 3, 0), ("AC_IN_SITE", "N", 12, 2)],
            [[f["zone"], f["subtype"], "Yes" if f["sfha"] else "No", f["acres_in_site"]] for f in floods]))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
        z.writestr("README.txt", "Sunstripe SELECT site shapefiles. Coordinates: WGS84 (EPSG:4326). "
                                 "Layers include only features retrieved from public sources at screening time.\n")
    return buf.getvalue()


# ============================================================
# DXF (AutoCAD R12, UTM metres)
# ============================================================

def latlon_to_utm(lat, lon, zone=None):
    a, f = 6378137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    k0 = 0.9996
    zone = zone or int((lon + 180) // 6) + 1
    lon0 = math.radians((zone - 1) * 6 - 180 + 3)
    phi, lam = math.radians(lat), math.radians(lon)
    n = a / math.sqrt(1 - e2 * math.sin(phi) ** 2)
    t = math.tan(phi) ** 2
    c = ep2 * math.cos(phi) ** 2
    aa = math.cos(phi) * (lam - lon0)
    m = a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * phi
             - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * math.sin(2 * phi)
             + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * math.sin(4 * phi)
             - (35 * e2 ** 3 / 3072) * math.sin(6 * phi))
    x = k0 * n * (aa + (1 - t + c) * aa ** 3 / 6 + (5 - 18 * t + t * t + 72 * c - 58 * ep2) * aa ** 5 / 120) + 500000.0
    y = k0 * (m + n * math.tan(phi) * (aa ** 2 / 2 + (5 - t + 9 * c + 4 * c * c) * aa ** 4 / 24
                                        + (61 - 58 * t + t * t + 600 * c - 330 * ep2) * aa ** 6 / 720))
    if lat < 0:
        y += 10000000.0
    return x, y, zone


def build_dxf(dd):
    site = dd["site"]
    zone = int((site["centroid"][1] + 180) // 6) + 1
    out = []

    def g(code, value):
        out.append(f"{code}\n{value}")

    def poly(layer, pts, closed):
        g(0, "POLYLINE"); g(8, layer); g(66, 1)
        g(10, "0.0"); g(20, "0.0"); g(30, "0.0"); g(70, 1 if closed else 0)
        for lon, lat in pts:
            x, y, _ = latlon_to_utm(lat, lon, zone)
            g(0, "VERTEX"); g(8, layer); g(10, f"{x:.3f}"); g(20, f"{y:.3f}"); g(30, "0.0")
        g(0, "SEQEND"); g(8, layer)

    def text(layer, lon, lat, label, height=12.0):
        x, y, _ = latlon_to_utm(lat, lon, zone)
        g(0, "TEXT"); g(8, layer); g(10, f"{x:.3f}"); g(20, f"{y:.3f}"); g(30, "0.0"); g(40, height)
        g(1, str(label).replace("\n", " ")[:120])

    layers = [("SITE_BOUNDARY", 1), ("TRANSMISSION", 5), ("SUBSTATIONS", 30), ("WETLANDS", 3),
              ("WATERWAYS", 4), ("FLOOD_SFHA", 6), ("LABELS", 7)]
    g(0, "SECTION"); g(2, "HEADER"); g(9, "$ACADVER"); g(1, "AC1009"); g(0, "ENDSEC")
    g(0, "SECTION"); g(2, "TABLES"); g(0, "TABLE"); g(2, "LAYER"); g(70, len(layers))
    for name, color in layers:
        g(0, "LAYER"); g(2, name); g(70, 0); g(62, color); g(6, "CONTINUOUS")
    g(0, "ENDTAB"); g(0, "ENDSEC")
    g(0, "SECTION"); g(2, "ENTITIES")
    for p in _site_rings(dd):
        for ring in p:
            poly("SITE_BOUNDARY", ring, True)
    lat_c, lon_c = site["centroid"]
    text("LABELS", lon_c, lat_c, f"{site['name']} - {site['acres']:,.1f} ac", 25.0)
    for t in (dd.get("transmission") or {}).get("items", []):
        for path in t["paths"]:
            poly("TRANSMISSION", path, False)
        if t["paths"] and t["paths"][0]:
            lon, lat = t["paths"][0][len(t["paths"][0]) // 2]
            text("LABELS", lon, lat, f"{_fmt(t['voltage_kv'], 'kV', 0)} {t['owner']}")
    for s in (dd.get("substations") or {}).get("items", []):
        x, y, _ = latlon_to_utm(s["lat"], s["lon"], zone)
        g(0, "POINT"); g(8, "SUBSTATIONS"); g(10, f"{x:.3f}"); g(20, f"{y:.3f}"); g(30, "0.0")
        g(0, "CIRCLE"); g(8, "SUBSTATIONS"); g(10, f"{x:.3f}"); g(20, f"{y:.3f}"); g(30, "0.0"); g(40, "40.0")
        text("LABELS", s["lon"], s["lat"], f"{s['name']} ({_fmt(s['max_kv'], 'kV', 0)})")
    for w in (dd.get("wetlands") or {}).get("items", []):
        for ring in w["rings"]:
            poly("WETLANDS", ring, True)
    for w in (dd.get("waterways") or {}).get("items", []):
        for path in w["paths"]:
            poly("WATERWAYS", path, False)
    for f in (dd.get("flood") or {}).get("items", []):
        if f["sfha"]:
            for ring in f["rings"]:
                poly("FLOOD_SFHA", ring, True)
    g(0, "ENDSEC"); g(0, "EOF")
    note = f"999\nSunstripe SELECT site drawing. Coordinates: WGS84 / UTM zone {zone}N, metres.\n"
    return (note + "\n".join(out) + "\n").encode("ascii", "replace"), zone


# ============================================================
# EXCEL WORKBOOK
# ============================================================

def build_excel(dd, extra_sections=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    site = dd["site"]
    loc = dd.get("location") or {}
    score = dd.get("score") or {}

    def sheet(title, columns, rows, first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title[:31]
        ws.append(columns)
        for r in rows:
            ws.append([("" if v is None else v) for v in r])
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=NAVY.strip("#"))
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.freeze_panes = "A2"
        for i, col in enumerate(columns, start=1):
            width = max([len(str(col))] + [len(str(r[i - 1])) for r in rows if i - 1 < len(r)] + [10])
            ws.column_dimensions[get_column_letter(i)].width = min(width + 2, 60)
        if rows:
            ws.auto_filter.ref = ws.dimensions
        return ws

    summary = [
        ["Site name", site["name"]], ["Acres", site["acres"]],
        ["Centroid latitude", round(site["centroid"][0], 6)], ["Centroid longitude", round(site["centroid"][1], 6)],
        ["County", loc.get("county")], ["State", loc.get("state")], ["County FIPS", loc.get("county_fips")],
        ["Elevation at centroid (ft)", loc.get("elevation_ft")], ["Indicative market / balancing area", dd.get("market")],
        ["Technology screened", dd.get("technology")], ["Screening score (0-100)", score.get("score")],
        ["Score data coverage (% of weights)", score.get("coverage_pct")], ["Boundary source", site.get("source")],
        ["Analysis run (UTC)", dd.get("run_utc")],
    ] + [["Finding", f] for f in key_findings(dd)]
    sheet("Summary", ["Field", "Value"], summary, first=True)
    sheet("Site Boundary", ["Ring", "Vertex", "Longitude", "Latitude"],
          [[ri + 1, vi + 1, round(x, 7), round(y, 7)]
           for p in _site_rings(dd) for ri, ring in enumerate(p) for vi, (x, y) in enumerate(ring)])
    sheet("Score", ["Factor", "Weight", "Score", "Basis"],
          [[f["factor"], f["weight"], f["score"], f["basis"]] for f in score.get("factors", [])])
    sheet("Transmission", ["Distance (mi)", "Voltage (kV)", "Voltage class", "Owner", "Status", "From substation", "To substation", "Line ID"],
          [[t["distance_mi"], t["voltage_kv"], t["volt_class"], t["owner"], t["status"], t["sub_1"], t["sub_2"], t["id"]]
           for t in (dd.get("transmission") or {}).get("items", [])])
    sheet("Substations", ["Distance (mi)", "Name", "Max kV", "Min kV", "Lines", "Status", "City", "County", "Latitude", "Longitude"],
          [[s["distance_mi"], s["name"], s["max_kv"], s["min_kv"], s["lines"], s["status"], s["city"], s["county"], s["lat"], s["lon"]]
           for s in (dd.get("substations") or {}).get("items", [])])
    sheet("Wetlands", ["Wetland type", "NWI code", "Acres in site", "Feature acres", "Distance (mi)"],
          [[w["type"], w["code"], w["acres_in_site"], w["feature_acres"], w["distance_mi"]] for w in (dd.get("wetlands") or {}).get("items", [])])
    sheet("Waterways", ["Name", "Flow type", "NHD FCode", "Distance (mi)"],
          [[w["name"], w["flow"], w["fcode"], w["distance_mi"]] for w in (dd.get("waterways") or {}).get("items", [])])
    fl = dd.get("flood") or {}
    sheet("Flood Zones", ["Zone", "Subtype", "Special Flood Hazard Area", "Acres in site"],
          [[z["zone"], z["subtype"], "Yes" if z["sfha"] else "No", z["acres_in_site"]] for z in fl.get("zones", [])]
          or [["Not mapped" if fl.get("status") == "not_mapped" else "Not available", fl.get("error", ""), "", ""]])
    sheet("Critical Habitat", ["Common name", "Scientific name", "Listing status", "Distance (mi)"],
          [[h["common"], h["scientific"], h["status"], h["distance_mi"]] for h in (dd.get("habitat") or {}).get("items", [])])
    sheet("Permits", ["Level", "Permit / approval", "Agency", "Trigger", "Screening status", "Link"],
          [[p["level"], p["permit"], p["agency"], p["trigger"], p["status"], p["link"]] for p in dd.get("permits", [])])
    z = dd.get("zoning") or {}
    sheet("Zoning", ["Field", "Value"],
          [["County", z.get("county")], ["State", z.get("state")], ["Parcel zoning code", z.get("parcel_zoning") or "Not returned; check county records"],
           ["State context", z.get("state_note")]] + [[l["label"], l["url"]] for l in z.get("links", [])])
    for sec in extra_sections or []:
        for tbl in sec.get("tables", []):
            sheet(tbl.get("sheet") or tbl["title"], tbl["columns"], tbl["rows"])
    sheet("Sources", ["Dataset", "Status", "Service", "Note"], _source_rows(dd))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _source_rows(dd):
    rows = []
    for key, label in [("location", "County / elevation"), ("transmission", "Transmission"), ("substations", "Substations"),
                       ("wetlands", "Wetlands"), ("waterways", "Waterways"), ("flood", "Flood zones"), ("habitat", "Critical habitat")]:
        r = dd.get(key) or {}
        rows.append([r.get("source", label), r.get("status", "not run"), r.get("url", ""), r.get("error", "") or ""])
    return rows


# ============================================================
# SITE MAP IMAGE (matplotlib schematic)
# ============================================================

def site_map_png(dd, radius_mi=5.0):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    lat0, lon0 = dd["site"]["centroid"]
    kx = math.cos(math.radians(lat0)) * 69.17
    ky = 69.0

    def xy(lon, lat):
        return (lon - lon0) * kx, (lat - lat0) * ky

    fig, ax = plt.subplots(figsize=(7.2, 6.2), dpi=170)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("#F7F4F1")
    for f in (dd.get("flood") or {}).get("items", []):
        if f["sfha"]:
            for r in f["rings"]:
                pts = [xy(*p) for p in r]
                ax.fill([p[0] for p in pts], [p[1] for p in pts], color="#8FB8DE", alpha=0.5, lw=0)
    for w in (dd.get("wetlands") or {}).get("items", []):
        for r in w["rings"]:
            pts = [xy(*p) for p in r]
            ax.fill([p[0] for p in pts], [p[1] for p in pts], color="#7FB069", alpha=0.55, lw=0)
    for w in (dd.get("waterways") or {}).get("items", []):
        for path in w["paths"]:
            pts = [xy(*p) for p in path]
            ax.plot([p[0] for p in pts], [p[1] for p in pts], color="#2F80ED", lw=0.8)
    for t in (dd.get("transmission") or {}).get("items", []):
        kv = t["voltage_kv"] or 0
        color = "#C1121F" if kv >= 345 else "#F28C28" if kv >= 100 else "#8E44AD" if kv > 0 else "#888888"
        for path in t["paths"]:
            pts = [xy(*p) for p in path]
            ax.plot([p[0] for p in pts], [p[1] for p in pts], color=color, lw=1.6 if kv >= 100 else 1.0)
    subs = (dd.get("substations") or {}).get("items", [])
    for s in subs:
        x, y = xy(s["lon"], s["lat"])
        ax.scatter([x], [y], marker="s", s=28, color=NAVY, zorder=5)
    for s in subs[:6]:
        x, y = xy(s["lon"], s["lat"])
        if abs(x) <= radius_mi and abs(y) <= radius_mi:
            ax.annotate(str(s["name"])[:22], (x, y), xytext=(4, 4), textcoords="offset points", fontsize=6.5, color=NAVY)
    for p in _site_rings(dd):
        pts = [xy(*q) for q in p[0]]
        ax.fill([q[0] for q in pts], [q[1] for q in pts], color=RED, alpha=0.25, zorder=6)
        ax.plot([q[0] for q in pts], [q[1] for q in pts], color=RED, lw=2, zorder=7)
    ax.set_xlim(-radius_mi, radius_mi)
    ax.set_ylim(-radius_mi, radius_mi)
    ax.set_aspect("equal")
    ax.set_xlabel("Miles east of site centre", fontsize=8)
    ax.set_ylabel("Miles north of site centre", fontsize=8)
    ax.tick_params(labelsize=7)
    ax.grid(color="white", lw=0.8)
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    handles = [Patch(color=RED, alpha=0.5, label="Site"),
               Line2D([], [], color="#C1121F", lw=1.6, label="345 kV+"),
               Line2D([], [], color="#F28C28", lw=1.6, label="100-344 kV"),
               Line2D([], [], color="#8E44AD", lw=1.0, label="< 100 kV"),
               Line2D([], [], marker="s", color=NAVY, lw=0, label="Substation"),
               Patch(color="#7FB069", alpha=0.6, label="NWI wetland"),
               Line2D([], [], color="#2F80ED", lw=0.8, label="Stream"),
               Patch(color="#8FB8DE", alpha=0.6, label="FEMA SFHA")]
    ax.legend(handles=handles, loc="upper left", fontsize=6.5, framealpha=0.92)
    for spine in ax.spines.values():
        spine.set_color(LINE)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


# ============================================================
# SUNSTRIPE PDF REPORT
# ============================================================

def build_pdf(dd, extra_sections=None):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                    Spacer, Table, TableStyle)

    navy, red, line = colors.HexColor(NAVY), colors.HexColor(RED), colors.HexColor(LINE)
    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["BodyText"], fontName="Helvetica", fontSize=9.5, leading=13.5, alignment=TA_LEFT)
    small = ParagraphStyle("small", parent=body, fontSize=8, leading=10.5, textColor=colors.HexColor("#444444"))
    cell = ParagraphStyle("cell", parent=body, fontSize=7.8, leading=9.6)
    h1 = ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=navy, spaceBefore=4, spaceAfter=6)
    h2 = ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=red, spaceBefore=8, spaceAfter=4)
    site = dd["site"]
    loc = dd.get("location") or {}
    score = dd.get("score") or {}

    def P(text, style=body):
        return Paragraph(escape(str(text)), style)

    def table(columns, rows, widths=None):
        data = [[Paragraph(f"<b>{escape(str(c))}</b>", ParagraphStyle('hc', parent=cell, textColor=colors.white)) for c in columns]]
        data += [[Paragraph(escape(str("" if v is None else v)), cell) for v in r] for r in rows]
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), navy),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FAF7F4")]),
            ("GRID", (0, 0), (-1, -1), 0.4, line),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]))
        return t

    def decorate(canvas, doc):
        canvas.saveState()
        w, h = letter
        canvas.setFillColor(navy)
        canvas.rect(0, h - 0.42 * inch, w, 0.42 * inch, fill=1, stroke=0)
        canvas.setFillColor(red)
        canvas.rect(0, h - 0.45 * inch, w, 0.03 * inch, fill=1, stroke=0)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.setFillColor(colors.white)
        canvas.drawString(0.6 * inch, h - 0.28 * inch, "Sunstripe")
        canvas.setFillColor(red)
        canvas.drawString(0.6 * inch + canvas.stringWidth("Sunstripe ", "Helvetica-Bold", 10), h - 0.28 * inch, "SELECT")
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(w - 0.6 * inch, h - 0.28 * inch, f"Site Intelligence Report · {site['name'][:50]}")
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.setFont("Helvetica", 7.5)
        canvas.drawString(0.6 * inch, 0.45 * inch, "Screening-level report built from public data. Not a substitute for surveys, studies or legal review.")
        canvas.drawRightString(w - 0.6 * inch, 0.45 * inch, f"Page {doc.page}")
        canvas.restoreState()

    def cover(canvas, doc):
        canvas.saveState()
        w, h = letter
        canvas.setFillColor(navy)
        canvas.rect(0, 0, w, h, fill=1, stroke=0)
        canvas.setFillColor(red)
        canvas.rect(0, h * 0.58, w, 0.05 * inch, fill=1, stroke=0)
        canvas.setFont("Helvetica-Bold", 34)
        canvas.setFillColor(colors.white)
        canvas.drawString(0.8 * inch, h * 0.70, "Sunstripe")
        canvas.setFillColor(red)
        canvas.drawString(0.8 * inch + canvas.stringWidth("Sunstripe ", "Helvetica-Bold", 34), h * 0.70, "SELECT")
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(0.8 * inch, h * 0.665, "KNOW WHERE TO BUILD")
        canvas.setFont("Helvetica-Bold", 22)
        canvas.drawString(0.8 * inch, h * 0.50, "Site Intelligence Report")
        canvas.setFont("Helvetica", 13)
        canvas.drawString(0.8 * inch, h * 0.46, site["name"][:70])
        canvas.setFont("Helvetica", 10.5)
        lines = [
            f"{loc.get('county') or 'County not identified'}, {loc.get('state') or ''}",
            f"{site['acres']:,.1f} acres · centroid {site['centroid'][0]:.5f}, {site['centroid'][1]:.5f}",
            f"Technology screened: {dd.get('technology', 'Solar')}",
            f"Screening score: {score.get('score') if score.get('score') is not None else 'n/a'} / 100",
            f"Prepared {datetime.now().strftime('%B %d, %Y')}",
        ]
        for i, text in enumerate(lines):
            canvas.drawString(0.8 * inch, h * 0.41 - i * 17, text)
        canvas.setFont("Helvetica-Bold", 20)
        letters = [("S", "Site"), ("I", "Interconnection"), ("G", "Grid & Nodal"), ("N", "Neighborhood"),
                   ("A", "Alternatives"), ("L", "Land")]
        for i, (ch, label) in enumerate(letters):
            x = 0.8 * inch + i * 1.15 * inch
            canvas.setFillColor(red if ch == "S" else colors.white)
            canvas.setFont("Helvetica-Bold", 20)
            canvas.drawString(x, 1.3 * inch, ch)
            canvas.setFont("Helvetica", 7.5)
            canvas.setFillColor(colors.HexColor("#B9B9C3"))
            canvas.drawString(x, 1.1 * inch, label)
        canvas.restoreState()

    story = [PageBreak()]
    # 1 Executive summary
    story.append(P("1. Executive summary", h1))
    story.append(P(f"Screening score: {score.get('score') if score.get('score') is not None else 'not available'} / 100 "
                   f"(based on {score.get('coverage_pct', 0)}% of the scoring weights; factors without data are excluded rather than guessed).", body))
    story.append(Spacer(1, 6))
    for f in key_findings(dd):
        story.append(P(f"• {f}", body))
    story.append(Spacer(1, 8))
    story.append(table(["Factor", "Weight", "Score", "Basis"],
                       [[f["factor"], f["weight"], f["score"], f["basis"]] for f in score.get("factors", [])],
                       [1.8 * inch, 0.7 * inch, 0.7 * inch, 3.6 * inch]))

    # 2 Site
    story.append(PageBreak())
    story.append(P("2. Site and location", h1))
    story.append(table(["Field", "Value"], [
        ["Site name", site["name"]], ["Area", f"{site['acres']:,.1f} acres"],
        ["Centroid", f"{site['centroid'][0]:.6f}, {site['centroid'][1]:.6f}"],
        ["County / state", f"{loc.get('county') or 'Not identified'}, {loc.get('state') or ''}"],
        ["County FIPS", loc.get("county_fips") or "Not identified"],
        ["Elevation at centroid", _fmt(loc.get("elevation_ft"), "ft", 0)],
        ["Indicative market / balancing area", dd.get("market")],
        ["Boundary source", site.get("source")],
    ], [2.2 * inch, 4.6 * inch]))
    story.append(Spacer(1, 8))
    try:
        story.append(Image(io.BytesIO(site_map_png(dd)), width=6.4 * inch, height=5.5 * inch))
        story.append(P("Schematic of mapped features within 5 miles of the site centre. Use the KMZ export for an interactive view.", small))
    except Exception as exc:
        story.append(P(f"Site map could not be drawn: {exc}", small))

    # 3 Grid
    story.append(PageBreak())
    story.append(P("3. Grid access", h1))
    tx = dd.get("transmission") or {}
    story.append(P("Transmission lines within 10 miles (nearest first)", h2))
    if tx.get("status") == "ok" and tx["items"]:
        story.append(table(["Dist (mi)", "kV", "Owner", "Status", "From", "To"],
                           [[t["distance_mi"], _fmt(t["voltage_kv"], "", 0, "n/r"), t["owner"], t["status"], t["sub_1"], t["sub_2"]] for t in tx["items"][:20]],
                           [0.65 * inch, 0.5 * inch, 1.8 * inch, 0.9 * inch, 1.45 * inch, 1.45 * inch]))
    else:
        story.append(P(tx.get("error") or "No mapped transmission lines within 10 miles.", small))
    sub = dd.get("substations") or {}
    story.append(P("Substations within 15 miles (nearest first)", h2))
    if sub.get("status") == "ok" and sub["items"]:
        story.append(table(["Dist (mi)", "Name", "Max kV", "Min kV", "Lines", "Status"],
                           [[s["distance_mi"], s["name"], _fmt(s["max_kv"], "", 0, "n/r"), _fmt(s["min_kv"], "", 0, "n/r"), s["lines"], s["status"]] for s in sub["items"][:20]],
                           [0.65 * inch, 2.4 * inch, 0.7 * inch, 0.7 * inch, 0.6 * inch, 1.7 * inch]))
    else:
        story.append(P(sub.get("error") or "No mapped substations within 15 miles.", small))
    story.append(P("Line and substation records come from HIFLD-derived datasets and do not indicate available capacity. "
                   "Confirm the point of interconnection and hosting capacity with the transmission owner.", small))

    # 4 Environmental
    story.append(PageBreak())
    story.append(P("4. Environmental constraints", h1))
    wet = dd.get("wetlands") or {}
    story.append(P("Wetlands (USFWS NWI)", h2))
    if wet.get("status") == "ok":
        story.append(P(f"About {wet['acres_in_site']:,.1f} acres ({wet['pct_of_site']}%) of the site is mapped NWI wetland. "
                       "NWI is a planning dataset; a field delineation is needed for permitting.", body))
        if wet["items"]:
            story.append(table(["Type", "NWI code", "Acres in site", "Distance (mi)"],
                               [[w["type"], w["code"], w["acres_in_site"], w["distance_mi"]] for w in wet["items"][:15]],
                               [2.6 * inch, 1.4 * inch, 1.3 * inch, 1.5 * inch]))
    else:
        story.append(P(wet.get("error") or "Not available.", small))
    wat = dd.get("waterways") or {}
    story.append(P("Streams and rivers (USGS NHD)", h2))
    if wat.get("status") == "ok":
        story.append(P("A mapped stream crosses the site." if wat.get("crosses_site") else "No mapped stream crosses the site.", body))
        if wat["items"]:
            story.append(table(["Name", "Type", "Distance (mi)"],
                               [[w["name"], w["flow"], w["distance_mi"]] for w in wat["items"][:15]],
                               [3.2 * inch, 2.0 * inch, 1.6 * inch]))
    else:
        story.append(P(wat.get("error") or "Not available.", small))
    fl = dd.get("flood") or {}
    story.append(P("FEMA flood zones", h2))
    if fl.get("status") == "ok":
        story.append(P(f"Special Flood Hazard Area covers about {fl['sfha_acres']:,.1f} acres ({fl['pct_sfha']}%) of the site.", body))
        story.append(table(["Zone", "Subtype", "SFHA", "Acres in site"],
                           [[z["zone"], z["subtype"], "Yes" if z["sfha"] else "No", z["acres_in_site"]] for z in fl["zones"]],
                           [0.9 * inch, 3.4 * inch, 0.8 * inch, 1.7 * inch]))
    else:
        story.append(P(fl.get("error") or "Not available.", small))
    hab = dd.get("habitat") or {}
    story.append(P("Endangered species: designated critical habitat within 5 miles", h2))
    if hab.get("status") == "ok":
        if hab["items"]:
            story.append(table(["Common name", "Scientific name", "Status", "Distance (mi)"],
                               [[h["common"], h["scientific"], h["status"], h["distance_mi"]] for h in hab["items"][:15]],
                               [2.0 * inch, 2.2 * inch, 1.3 * inch, 1.3 * inch]))
        else:
            story.append(P("No designated critical habitat within 5 miles.", body))
    else:
        story.append(P(hab.get("error") or "Not available.", small))
    story.append(P("Critical habitat is not the full list of species that may occur. Run USFWS IPaC "
                   "(ipac.ecosphere.fws.gov) for the official species list for this boundary.", small))

    # 5 Permits
    story.append(PageBreak())
    story.append(P("5. Permits and approvals", h1))
    story.append(P("Indicative register driven by the screening results and state rules. It is not legal advice; "
                   "confirm applicability with the agencies and counsel.", small))
    story.append(table(["Level", "Permit / approval", "Agency", "Trigger", "Status"],
                       [[p["level"], p["permit"], p["agency"], p["trigger"], p["status"]] for p in dd.get("permits", [])],
                       [0.75 * inch, 2.05 * inch, 1.45 * inch, 1.65 * inch, 0.9 * inch]))

    # 6 Zoning
    z = dd.get("zoning") or {}
    story.append(Spacer(1, 10))
    story.append(KeepTogether([P("6. Zoning", h1), table(["Field", "Value"], [
        ["Jurisdiction", f"{z.get('county') or 'Not identified'}, {z.get('state') or ''}"],
        ["Parcel zoning code", z.get("parcel_zoning") or "Not returned by parcel data; confirm with county records"],
        ["State context", z.get("state_note")],
    ] + [[l["label"], l["url"]] for l in z.get("links", [])], [1.9 * inch, 4.9 * inch])]))

    # Later SIGNAL modules
    n = 7
    for sec in extra_sections or []:
        story.append(PageBreak())
        story.append(P(f"{n}. {sec['title']}", h1))
        n += 1
        for para in sec.get("paragraphs", []):
            story.append(P(para, body))
            story.append(Spacer(1, 4))
        for tbl in sec.get("tables", []):
            if tbl.get("pdf") is False or not tbl.get("rows"):  # workbook-only or empty tables
                continue
            story.append(P(tbl["title"], h2))
            story.append(table(tbl["columns"], tbl["rows"][:40]))
        for img in sec.get("images", []):
            story.append(Image(io.BytesIO(img["png"]), width=6.4 * inch, height=img.get("height_in", 3.6) * inch))

    # Sources
    story.append(PageBreak())
    story.append(P(f"{n}. Data sources and limitations", h1))
    story.append(table(["Dataset", "Status", "Service / note"],
                       [[r[0], r[1], (r[3] or r[2])] for r in _source_rows(dd)],
                       [2.4 * inch, 0.8 * inch, 3.6 * inch]))
    story.append(Spacer(1, 6))
    for text in [
        "Distances are measured from the site boundary to the nearest mapped feature and are straight-line, not electrical, distances.",
        "Acreages inside the site are estimated by sampling the boundary and are suitable for screening only.",
        "Datasets are public, may be incomplete or out of date, and were retrieved at the analysis time shown in the workbook.",
        "No values were estimated where a dataset was unavailable; those factors are marked and excluded from the score.",
    ]:
        story.append(P(f"• {text}", small))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=0.6 * inch, rightMargin=0.6 * inch,
                            topMargin=0.75 * inch, bottomMargin=0.75 * inch,
                            title=f"Sunstripe SELECT - {site['name']}", author="Sunstripe SELECT")
    doc.build(story, onFirstPage=cover, onLaterPages=decorate)
    return buf.getvalue()


def build_bundle(dd, extra_sections=None):
    """Every export in one zip, plus each file on its own for separate download."""
    name = safe_name(dd["site"]["name"])
    dxf, _ = build_dxf(dd)
    files = {
        f"{name}_Sunstripe_Report.pdf": build_pdf(dd, extra_sections),
        f"{name}_Site_Analysis.xlsx": build_excel(dd, extra_sections),
        f"{name}_Site.kmz": build_kmz(dd),
        f"{name}_Site.kml": build_kml(dd),
        f"{name}_Shapefiles.zip": build_shapefile_zip(dd),
        f"{name}_Site.dxf": dxf,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for fname, data in files.items():
            z.writestr(fname, data)
    files[f"{name}_SIGNAL_Package.zip"] = buf.getvalue()
    return files
