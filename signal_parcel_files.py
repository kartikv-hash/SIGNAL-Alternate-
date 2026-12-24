"""SIGNAL L - parcels from a file you upload or from a county's public GIS parcel layer.

Use it where there is no free statewide parcel layer and no Parceled key:
  * Upload a county parcel file: zipped shapefile (.zip with .shp/.dbf/.prj), GeoJSON, KML or KMZ.
    Sources: the county GIS / tax assessor office, Regrid or LandRecords county downloads, etc.
  * Paste the link of a county's public ArcGIS parcel layer (…/FeatureServer/0 or …/MapServer/0).
  * Search ArcGIS Online for public parcel layers that cover the site.

Every parcel is returned in the same format as the statewide layers (apn, owner, mail, acres,
values, rings in lon/lat, raw attributes), so the map, tables, report and KMZ all work unchanged.
Pure Python (no GDAL): shapefiles are read directly; .prj files are handled with pyproj.
"""

import io
import json
import math
import re
import struct
import zipfile
import xml.etree.ElementTree as ET

import requests

import signal_geo as sg

ARCGIS_SEARCH = "https://www.arcgis.com/sharing/rest/search"
MAX_FEATURES = 60000


# ============================================================
# Attribute mapping
# ============================================================

def _norm(k):
    return re.sub(r"[^a-z0-9]", "", str(k).lower())


EXTRA_ALIASES = {  # common county / Regrid / LandRecords names, added to signal_land.ALIASES
    "apn": ["parcelnumb", "parcelnumber", "parcel_id", "parcelid", "pin", "apn", "parid", "parcel", "parcelno", "mapparcel",
            "taxparcelid", "parcel_num", "realkey", "accountno"],
    "owner": ["owner", "ownername", "owner_name", "owner1", "ownnam", "own_name", "ownernme", "name1", "taxpayer", "owners"],
    "care_of": ["owner2", "ownername2", "careof", "name2"],
    "situs": ["address", "situsadd", "situs", "siteaddr", "siteaddress", "propaddr", "propertyaddress", "location", "locaddr"],
    "mail": ["mailadd", "mailaddr", "mailaddress", "mailingaddress", "ownaddr", "owneraddress", "mailingadd", "address1"],
    "mail_city": ["mailcity", "mail_city", "ownercity", "city"], "mail_state": ["mailstate2", "mailstate", "ownerstate", "state"],
    "mail_zip": ["mailzip", "mail_zip", "ownerzip", "zip", "zipcode"],
    "acres": ["llgisacre", "gisacre", "acres", "acreage", "calcacres", "deedacres", "totalacres", "acre", "acresgis", "legalacres"],
    "land_value": ["landval", "landvalue", "land_value", "lndval", "landappr", "assdland"],
    "imp_value": ["improvval", "impval", "improvementvalue", "bldgval", "buildingvalue", "assdimpr"],
    "total_value": ["parval", "totval", "totalvalue", "totalval", "fmv", "marketvalue", "apprval", "totappr", "assdtotal"],
    "sale_date": ["saledate", "sale_date", "lastsaledate", "deeddate"],
    "sale_price": ["saleprice", "sale_price", "lastsaleprice", "saleamt"],
    "land_use": ["usedesc", "landuse", "usecode", "propclass", "classdesc", "landusedesc", "propertyclass", "class"],
    "zoning": ["zoning", "zoningdescription", "zone"],
    "county": ["county", "countyname"],
    "legal": ["legaldesc", "legal", "legaldescription", "legal1"],
    "tax_year": ["taxyear", "year"],
}


def map_attributes(attrs):
    import signal_land as sl
    lookup = {}
    for k, v in (attrs or {}).items():
        if v in (None, "", " "):
            continue
        lookup.setdefault(_norm(k), v)
    rec = {}
    for field in set(sl.ALIASES) | set(EXTRA_ALIASES):
        for n in EXTRA_ALIASES.get(field, []) + sl.ALIASES.get(field, []):
            v = lookup.get(_norm(n))
            if v not in (None, "", " "):
                rec[field] = v
                break
    if rec.get("mail") and (rec.get("mail_city") or rec.get("mail_zip")) and str(rec.get("mail_city") or "") not in str(rec["mail"]):
        rec["mail"] = ", ".join(str(x) for x in (rec.get("mail"), rec.get("mail_city"),
                                                 " ".join(str(x) for x in (rec.get("mail_state"), rec.get("mail_zip")) if x)) if x)
    if rec.get("apn") is not None:
        rec["apn"] = str(rec["apn"]).strip()
    return rec


# ============================================================
# Geometry helpers
# ============================================================

def _transformer_from_prj(prj_text):
    if not prj_text:
        return None
    try:
        from pyproj import CRS, Transformer
        crs = CRS.from_wkt(prj_text)
        if crs.to_epsg() == 4326 or (crs.is_geographic and "WGS" in crs.name.upper() and "84" in crs.name):
            return None
        return Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    except Exception:
        return None


def _apply(tr, rings):
    if tr is None:
        return rings
    out = []
    for r in rings:
        xs, ys = tr.transform([p[0] for p in r], [p[1] for p in r])
        out.append(list(zip(xs, ys)))
    return out


def _site_filter(site, pad_deg=0.0005):
    """Fast bbox test plus exact intersection with the site polygon (shapely when installed)."""
    minx, miny, maxx, maxy = site["bbox"]
    minx, miny, maxx, maxy = minx - pad_deg, miny - pad_deg, maxx + pad_deg, maxy + pad_deg
    try:
        from shapely.geometry import shape, Polygon
        site_shape = shape(site["geometry"]).buffer(0)
    except Exception:
        site_shape, Polygon = None, None

    def keep(rings):
        xs = [p[0] for r in rings for p in r]
        ys = [p[1] for r in rings for p in r]
        if not xs or max(xs) < minx or min(xs) > maxx or max(ys) < miny or min(ys) > maxy:
            return False
        if site_shape is None:
            return True
        try:
            return any(Polygon(r).buffer(0).intersects(site_shape) for r in rings if len(r) >= 4)
        except Exception:
            return True
    return keep


# ============================================================
# Shapefile (pure Python)
# ============================================================

def _read_dbf(data):
    n = struct.unpack("<I", data[4:8])[0]
    hlen, rlen = struct.unpack("<HH", data[8:12])
    fields, pos = [], 32
    while pos < hlen - 1 and data[pos] != 0x0D:
        name = data[pos:pos + 11].split(b"\x00")[0].decode("latin-1").strip()
        ftype = chr(data[pos + 11])
        flen = data[pos + 16]
        fields.append((name, ftype, flen))
        pos += 32
    out = []
    for i in range(n):
        rec = data[hlen + i * rlen: hlen + (i + 1) * rlen]
        if not rec or rec[:1] == b"*":
            out.append(None)
            continue
        vals, p = {}, 1
        for name, ftype, flen in fields:
            raw = rec[p:p + flen].decode("latin-1", errors="replace").strip()
            p += flen
            if ftype in "NF":
                try:
                    vals[name] = float(raw) if raw and ("." in raw or "e" in raw.lower()) else (int(raw) if raw else None)
                except ValueError:
                    vals[name] = raw or None
            elif ftype == "D" and len(raw) == 8:
                vals[name] = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
            else:
                vals[name] = raw or None
        out.append(vals)
    return out


def _read_shp(data):
    shape_type = struct.unpack("<i", data[32:36])[0]
    if shape_type not in (5, 15, 25):
        raise ValueError("the shapefile does not contain polygons (parcels must be polygons)")
    out, pos = [], 100
    while pos + 8 <= len(data):
        clen = struct.unpack(">i", data[pos + 4:pos + 8])[0] * 2
        rec = data[pos + 8: pos + 8 + clen]
        pos += 8 + clen
        if len(rec) < 4 or struct.unpack("<i", rec[:4])[0] == 0:
            out.append(None)
            continue
        nparts, npts = struct.unpack("<ii", rec[36:44])
        parts = list(struct.unpack(f"<{nparts}i", rec[44:44 + 4 * nparts]))
        p0 = 44 + 4 * nparts
        pts = struct.unpack(f"<{2 * npts}d", rec[p0:p0 + 16 * npts])
        xy = list(zip(pts[0::2], pts[1::2]))
        rings = [xy[parts[i]:(parts[i + 1] if i + 1 < nparts else npts)] for i in range(nparts)]
        out.append(rings)
    return out


def read_shapefile_zip(zf, keep):
    names = zf.namelist()
    shps = [n for n in names if n.lower().endswith(".shp") and not n.startswith("__MACOSX")]
    if not shps:
        return None
    feats = []
    for shp in shps:
        stem = shp[:-4]
        find = lambda ext: next((n for n in names if n.lower() == (stem + ext).lower()), None)
        dbf, prj = find(".dbf"), find(".prj")
        geoms = _read_shp(zf.read(shp))
        recs = _read_dbf(zf.read(dbf)) if dbf else [{}] * len(geoms)
        tr = _transformer_from_prj(zf.read(prj).decode("latin-1", errors="replace") if prj else "")
        if tr is None and geoms:
            g = next((g for g in geoms if g), None)
            if g and abs(g[0][0][0]) > 360:
                raise ValueError("the shapefile is in a projected coordinate system but has no .prj file; include the .prj")
        for g, a in zip(geoms, recs):
            if not g or a is None:
                continue
            rings = _apply(tr, g)
            if keep(rings):
                feats.append((a, rings))
            if len(feats) > MAX_FEATURES:
                break
    return feats


# ============================================================
# GeoJSON, KML / KMZ
# ============================================================

def read_geojson(data, keep):
    gj = json.loads(data.decode("utf-8-sig") if isinstance(data, bytes) else data)
    feats_in = gj.get("features") if gj.get("type") == "FeatureCollection" else [gj]
    tr = None
    crs_name = (((gj.get("crs") or {}).get("properties") or {}).get("name") or "")
    if crs_name and "4326" not in crs_name and "CRS84" not in crs_name.upper():
        try:
            from pyproj import Transformer
            tr = Transformer.from_crs(crs_name, "EPSG:4326", always_xy=True)
        except Exception:
            tr = None
    out = []
    for f in feats_in or []:
        g = (f or {}).get("geometry") or {}
        polys = [g["coordinates"]] if g.get("type") == "Polygon" else g.get("coordinates", []) if g.get("type") == "MultiPolygon" else []
        rings = [[(float(p[0]), float(p[1])) for p in r] for poly in polys for r in poly]
        if not rings:
            continue
        rings = _apply(tr, rings)
        if keep(rings):
            out.append((f.get("properties") or {}, rings))
    return out


def _strip_ns(root):
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def _html_table_attrs(text):
    """Attributes from a KML description that holds an HTML table (common in county exports)."""
    out = {}
    for k, v in re.findall(r"<t[dh][^>]*>\s*([^<]{1,60}?)\s*</t[dh]>\s*<td[^>]*>\s*([^<]*?)\s*</td>", text or "", re.I):
        if k.strip():
            out[k.strip()] = v.strip()
    return out


def read_kml(data, keep):
    root = _strip_ns(ET.fromstring(data))
    out = []
    for pm in root.iter("Placemark"):
        attrs = {}
        name = pm.findtext("name")
        if name:
            attrs["name"] = name.strip()
        for sd in pm.iter("SimpleData"):
            attrs[sd.get("name")] = (sd.text or "").strip()
        for d in pm.iter("Data"):
            attrs[d.get("name")] = (d.findtext("value") or "").strip()
        attrs.update({k: v for k, v in _html_table_attrs(pm.findtext("description")).items() if k not in attrs})
        rings = []
        for poly in pm.iter("Polygon"):
            for tag in ("outerBoundaryIs", "innerBoundaryIs"):
                for lr in poly.iter(tag):
                    c = lr.findtext(".//coordinates") or ""
                    pts = [tuple(map(float, t.split(",")[:2])) for t in c.split() if "," in t]
                    if len(pts) >= 3:
                        rings.append(pts)
        if rings and keep(rings):
            out.append((attrs, rings))
    return out


def read_parcel_file(name, data, site):
    """Return (features [(attrs, rings)], format label). Raises ValueError with a readable message."""
    keep = _site_filter(site)
    low = name.lower()
    if low.endswith((".geojson", ".json")):
        return read_geojson(data, keep), "GeoJSON"
    if low.endswith(".kml"):
        return read_kml(data, keep), "KML"
    if low.endswith((".zip", ".kmz")):
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise ValueError("the file is not a valid zip / KMZ (try downloading it again)")
        feats = read_shapefile_zip(zf, keep)
        if feats is not None:
            return feats, "Shapefile"
        for n in zf.namelist():
            if n.lower().endswith(".kml"):
                return read_kml(zf.read(n), keep), "KMZ"
            if n.lower().endswith((".geojson", ".json")):
                return read_geojson(zf.read(n), keep), "GeoJSON"
        raise ValueError("the zip has no .shp, .kml or .geojson file inside")
    raise ValueError("use a zipped shapefile (.zip), GeoJSON, KML or KMZ file")


# ============================================================
# Public county GIS layers (ArcGIS REST)
# ============================================================

def normalise_layer_url(url):
    url = (url or "").strip().split("?")[0].rstrip("/")
    if not re.search(r"/(FeatureServer|MapServer)(/\d+)?$", url, re.I):
        raise ValueError("paste a layer link ending in /FeatureServer/0 or /MapServer/0 (the parcel layer)")
    if re.search(r"/(FeatureServer|MapServer)$", url, re.I):
        url = _parcel_sublayer(url)
    return url


def _parcel_sublayer(service_url):
    r = requests.get(service_url, params={"f": "json"}, headers=sg.HEADERS, timeout=30)
    r.raise_for_status()
    layers = r.json().get("layers") or []
    best = None
    for lyr in layers:
        nm = str(lyr.get("name", "")).lower()
        if lyr.get("geometryType") in (None, "esriGeometryPolygon") and ("parcel" in nm or "tax" in nm or "propert" in nm):
            best = lyr
            break
    if best is None:
        raise ValueError("no parcel layer in this service (no layer named parcel / tax / property); paste the "
                         "parcel layer's own link ending in /0, /1 …")
    return f"{service_url}/{best['id']}"


NOT_PARCEL_WORDS = ("stream", "buffer", "flood", "wetland", "hydro", "river", "riparian", "creek", "soil", "contour",
                    "watershed", "basin", "road", "centerline", "easement", "zoning", "landcover", "land cover", "fema")


def _compactness(rings):
    r = rings[0]
    area = abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(r, r[1:] + r[:1]))) / 2.0
    per = sum(math.hypot(x2 - x1, y2 - y1) for (x1, y1), (x2, y2) in zip(r, r[1:] + r[:1]))
    return 4 * math.pi * area / (per * per) if per else 0.0


def parcel_check(features):
    """Is this really a parcel layer? Needs owner or parcel-number fields on most features and
    reasonably compact shapes (stream buffers and road strips are long and thin). Returns (ok, why)."""
    if not features:
        return False, "no features at the site"
    sample = features[:300]
    with_id = sum(1 for a, _ in sample if (lambda m: m.get("owner") or m.get("apn"))(map_attributes(a)))
    if with_id < max(1, 0.5 * len(sample)):
        return False, ("this layer has no owner or parcel-number (APN) fields, so it is not a parcel layer "
                       f"(fields: {', '.join(list(sample[0][0].keys())[:8])})")
    comp = sorted(_compactness(r) for _, r in sample if r)
    med = comp[len(comp) // 2] if comp else 1
    if med < 0.04:
        return False, "the shapes are long, thin strips (streams or roads), not land parcels"
    return True, ""


def layer_features(url, site):
    import signal_land as sl
    feats, truncated, used = sl.arcgis_query([url], site["bbox"])
    keep = _site_filter(site)
    out = [(f.get("attributes") or {}, f["geometry"]["parts"]) for f in feats
           if f.get("geometry") and f["geometry"].get("kind") == "polygon" and f["geometry"].get("parts")
           and keep(f["geometry"]["parts"])]
    if out:
        ok, why = parcel_check(out)
        if not ok:
            raise ValueError(why)
    return out, truncated


def discover_layers(site, county="", state=""):
    """ArcGIS Online items whose extent covers the site and whose title or tags mention parcels."""
    minx, miny, maxx, maxy = site["bbox"]
    q = '(parcel OR parcels OR "tax parcels" OR cadastral) AND (type:"Feature Service" OR type:"Map Service")'
    found = []
    for query in ([f'{q} AND "{county.replace(" County", "")}"'] if county else []) + [q]:
        try:
            r = requests.get(ARCGIS_SEARCH, params={"q": query, "bbox": f"{minx},{miny},{maxx},{maxy}", "num": 25,
                                                   "sortField": "numviews", "sortOrder": "desc", "f": "json"},
                             headers=sg.HEADERS, timeout=30)
            r.raise_for_status()
            for it in r.json().get("results") or []:
                url = it.get("url") or ""
                if not url or any(x["url"] == url for x in found):
                    continue
                title = str(it.get("title") or "").lower()
                if any(w in title for w in NOT_PARCEL_WORDS):
                    continue
                ext = it.get("extent") or []
                if ext and len(ext) == 2:   # skip national / statewide items much bigger than a county
                    w = abs(ext[1][0] - ext[0][0])
                    if w > 12:
                        continue
                found.append({"title": it.get("title") or url, "url": url, "owner": it.get("owner") or "",
                              "type": it.get("type") or "", "views": it.get("numViews") or 0})
        except Exception:
            continue
        if len(found) >= 8:
            break
    return found[:12]


def try_layers(candidates, site, limit=6):
    """First public layer that returns parcels inside the site."""
    errors = []
    for c in candidates[:limit]:
        try:
            url = normalise_layer_url(c["url"])
            feats, trunc = layer_features(url, site)
            if feats:
                return feats, url, c, trunc, errors
            errors.append(f"{c['title']}: no parcels at the site")
        except Exception as exc:
            errors.append(f"{c['title']}: {str(exc)[:80]}")
    return [], None, None, False, errors


# ============================================================
# To SIGNAL parcel records
# ============================================================

def to_parcels(features, source):
    out = []
    for attrs, rings in features:
        rec = map_attributes(attrs)
        rec.update(rings=rings, raw={k: v for k, v in attrs.items() if v not in (None, "")}, source=source)
        if not rec.get("apn"):
            rec["apn"] = str(attrs.get("name") or attrs.get("Name") or attrs.get("OBJECTID") or attrs.get("FID") or "") or None
        out.append(rec)
    return out


# ============================================================
# Regrid: nationwide parcels (Parcel API area search + parcel map tiles)
# ============================================================
# One Regrid token (Streamlit Secrets: REGRID_API_KEY) gives:
#   * parcel outlines + owner / APN / values for every parcel inside the site (POST /api/v2/parcels/area)
#   * a nationwide parcel-line map layer (raster tiles) for every map in SIGNAL
# Each area request is limited to 80 sq mi and 1,000 parcels, so large sites are split into pieces.
# Each parcel returned counts against the Regrid plan's record quota.

REGRID_AREA = ["https://app.regrid.com/api/v2/parcels/area", "https://app.regrid.com/api/v2/area"]
REGRID_TILE_URL = "https://tiles.regrid.com/api/v1/parcels/{z}/{x}/{y}.png?token="
REGRID_MAX_SQMI = 75.0
REGRID_LIMIT = 1000


def regrid_token():
    import os
    for name in ("REGRID_API_KEY", "REGRID_TOKEN"):
        try:
            import streamlit as st
            v = str(st.secrets.get(name, "")).strip().strip("\"'")
        except Exception:
            v = ""
        v = v or os.environ.get(name, "")
        if v:
            return v
    return ""


def add_regrid_tiles(m, token=None, show=True):
    """Add Regrid's nationwide parcel lines to a folium map (visible from about zoom 13)."""
    token = token or regrid_token()
    if not token:
        return False
    import folium
    folium.TileLayer(REGRID_TILE_URL + token, attr="Parcels © Regrid", name="Parcels (Regrid, nationwide)",
                     overlay=True, control=True, show=show, max_zoom=21, opacity=0.9).add_to(m)
    return True


def _regrid_post(geom, token, limit, count_only=False):
    body = {"token": token, "geojson": {"type": "Feature", "geometry": geom, "properties": {}},
            "limit": 1 if count_only else limit, "return_geometry": not count_only}
    if count_only:
        body["return_count"] = True
    last = None
    for url in REGRID_AREA:
        r = requests.post(url, json=body, headers=sg.HEADERS, timeout=90)
        if r.status_code == 404:
            last = f"{url} not found"
            continue
        if r.status_code in (401, 403):
            raise RuntimeError("Regrid refused the token: check REGRID_API_KEY in Streamlit Secrets and that the plan "
                               "includes the Parcel API.")
        if r.status_code == 429:
            raise RuntimeError("Regrid rate limit or record quota reached: try again later or upgrade the plan.")
        r.raise_for_status()
        j = r.json()
        if isinstance(j, dict) and j.get("error"):
            raise RuntimeError(f"Regrid: {str(j['error'])[:160]}")
        feats = ((j.get("parcels") or {}).get("features")) if isinstance(j.get("parcels"), dict) else j.get("features")
        return feats or [], j.get("count")
    raise RuntimeError(f"Regrid area endpoint unavailable ({last})")


class _Box:
    """Minimal stand-in for a shapely polygon (used when shapely is not installed): an axis-aligned box."""
    def __init__(self, minx, miny, maxx, maxy):
        self.bounds = (minx, miny, maxx, maxy)
        self.area = (maxx - minx) * (maxy - miny)
        self.is_empty = self.area <= 0

    def intersection(self, other):
        a, b = self.bounds, other.bounds
        return _Box(max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))

    @property
    def geojson(self):
        x0, y0, x1, y1 = self.bounds
        return {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


def _to_geojson(piece):
    if isinstance(piece, _Box):
        return piece.geojson
    from shapely.geometry import mapping
    return mapping(piece)


def _cells(shp, max_sqmi):
    """Split a polygon (shapely, or _Box) into grid pieces of at most max_sqmi each."""
    try:
        from shapely.geometry import box
    except Exception:
        box = _Box
    minx, miny, maxx, maxy = shp.bounds
    lat = (miny + maxy) / 2
    w_mi = (maxx - minx) * 69.17 * math.cos(math.radians(lat))
    h_mi = (maxy - miny) * 69.0
    n = max(1, math.ceil(w_mi * h_mi / max_sqmi))
    k = max(1, math.ceil(math.sqrt(n)))
    out = []
    for i in range(k):
        for j in range(k):
            cell = box(minx + i * (maxx - minx) / k, miny + j * (maxy - miny) / k,
                       minx + (i + 1) * (maxx - minx) / k, miny + (j + 1) * (maxy - miny) / k)
            piece = shp.intersection(cell)
            if not piece.is_empty and piece.area > 0:
                out.append(piece)
    return out


def _sqmi(piece):
    minx, miny, maxx, maxy = piece.bounds
    return piece.area * 69.17 * 69.0 * math.cos(math.radians((miny + maxy) / 2))


def _regrid_features(features):
    out = []
    for f in features:
        props = f.get("properties") or {}
        attrs = dict(props.get("fields") or {})
        if props.get("headline") and "address" not in attrs:
            attrs["headline"] = props["headline"]
        g = f.get("geometry") or {}
        polys = [g["coordinates"]] if g.get("type") == "Polygon" else g.get("coordinates", []) if g.get("type") == "MultiPolygon" else []
        rings = [[(float(p[0]), float(p[1])) for p in r] for poly in polys for r in poly]
        if rings:
            out.append((attrs, rings))
    return out


def regrid_parcels(site, token, max_calls=80, progress=None):
    """Every Regrid parcel touching the site. Returns (features [(attrs, rings)], info dict)."""
    try:
        from shapely.geometry import shape
        shp = shape(site["geometry"]).buffer(0)
    except Exception:   # no shapely: search the site's bounding box (parcels outside the site are dropped later)
        shp = _Box(*site["bbox"])
    queue = [(p, 0) for p in _cells(shp, REGRID_MAX_SQMI)]
    found, calls, split = {}, 0, 0
    total_pieces = len(queue)
    while queue and calls < max_calls:
        piece, depth = queue.pop(0)
        _, count = _regrid_post(_to_geojson(piece), token, REGRID_LIMIT, count_only=True)
        calls += 1
        if count is not None and count >= REGRID_LIMIT and depth < 4:
            sub = _cells(piece, max(_sqmi(piece) / 4.0, 0.01))  # ~4 pieces
            if len(sub) > 1:
                queue.extend((s_, depth + 1) for s_ in sub)
                total_pieces += len(sub) - 1
                split += 1
                continue
        feats, _ = _regrid_post(_to_geojson(piece), token, REGRID_LIMIT)
        calls += 1
        for f in feats:
            fields = (f.get("properties") or {}).get("fields") or {}
            key = fields.get("ll_uuid") or fields.get("ogc_fid") or f.get("id") or json.dumps(f.get("geometry"))[:200]
            found[key] = f
        if progress:
            progress(min(0.99, (total_pieces - len(queue)) / max(total_pieces, 1)))
    info = {"calls": calls, "pieces": total_pieces, "complete": not queue, "records": len(found)}
    return _regrid_features(list(found.values())), info
