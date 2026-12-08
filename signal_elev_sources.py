"""Newest-first elevation sources for SIGNAL contours (used by signal_topo.py).

Finds every lidar / DEM dataset covering a site, ranks them by collection date (newest first) and
reads the newest bare-earth DEMs onto one target grid, filling gaps from older data.

Sources (each queried with its own timeout; a failure is reported and the others continue)
  1. USGS 3DEP
     * WESM / 3DEP Elevation Index (lidar project footprints, collection dates, QL, 1 m DEM status)
       https://index.nationalmap.gov/arcgis/rest/services/3DEPElevationIndex/MapServer/8
     * TNM Access API, dataset "Digital Elevation Model (DEM) 1 meter": the per-project 1 m DEM GeoTIFF tiles.
       Only the site window is read, with HTTP range requests (tiles of a cloud-optimised GeoTIFF).
     * 3DEPElevation ImageServer: per-acquisition locked mosaics, then the default mosaic as gap filler.
  2. NOAA Digital Coast - Data Access Viewer elevation footprints (DEMs with an image service are read
     through that service for the site window; lidar-only collections are listed).
  3. State programmes (pluggable STATE_SOURCES). Texas: TxGIO lidar availability + tile index; DEM tiles are
     fetched from the TxGIO DataHub when its API returns a GeoTIFF for the tile (experimental).

Every source is harmonised to metres on the vertical datum of the USGS reference (NAVD88): sources that look like
feet are converted, sources offset by more than 3 m from the reference (other datum / geoid) are rejected and noted.
"""

import io
import json
import math
import re
import zipfile
from datetime import datetime, timezone

import numpy as np
import requests

import signal_geo as sg

WESM = "https://index.nationalmap.gov/arcgis/rest/services/3DEPElevationIndex/MapServer/8"
TNM_API = "https://tnmaccess.nationalmap.gov/api/v1/products"
TNM_1M = "Digital Elevation Model (DEM) 1 meter"
DEM_SERVICE = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer"
NOAA_FOOTPRINTS = "https://maps.coast.noaa.gov/arcgis/rest/services/DAV/ElevationFootprints/MapServer/3"
TX_AVAILABILITY = "https://feature.geographic.texas.gov/arcgis/rest/services/Status_Maps/Lidar_Availability/MapServer/0"
TX_INDEX = "https://feature.geographic.texas.gov/arcgis/rest/services/Status_Maps/Lidar_Index_Public/MapServer/0"
TX_RESOURCES = "https://api.tnris.org/api/v1/resources/"
FT = 1200.0 / 3937.0
NODATA = -9999.0
TIMEOUT = 30


# ============================================================
# SMALL HELPERS
# ============================================================

def _date(ms):
    try:
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d") if ms else ""
    except Exception:
        return ""


def _year(text):
    yrs = [int(y) for y in re.findall(r"(?<!\d)(19[89]\d|20[0-4]\d)(?!\d)", str(text or ""))]
    return max(yrs) if yrs else None


def _norm(text):
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _cover(site, rings):
    try:
        return round(100.0 * sg.area_in_site_acres(site, rings, samples=40) / max(site["acres"], 1e-6), 1)
    except Exception:
        return None


def _bbox_rings(b):
    return [[(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3]), (b[0], b[1])]]


def _arcgis_query(url, site, out_fields, where="1=1", timeout=TIMEOUT):
    minx, miny, maxx, maxy = site["bbox"]
    r = requests.get(url.rstrip("/") + "/query", params={
        "where": where, "geometry": json.dumps({"xmin": minx, "ymin": miny, "xmax": maxx, "ymax": maxy,
                                                "spatialReference": {"wkid": 4326}}),
        "geometryType": "esriGeometryEnvelope", "inSR": 4326, "outSR": 4326, "spatialRel": "esriSpatialRelIntersects",
        "outFields": out_fields, "returnGeometry": "true", "maxAllowableOffset": 0.0005, "f": "json"},
        headers=sg.HEADERS, timeout=timeout)
    r.raise_for_status()
    body = r.json()
    if "error" in body:
        raise RuntimeError(str(body["error"].get("message"))[:120])
    out = []
    for f in body.get("features") or []:
        g = sg._esri_geometry(f.get("geometry"))
        out.append({"attributes": f.get("attributes") or {}, "rings": (g or {}).get("parts") or []})
    return out


def candidate(**kw):
    base = {"source": "", "project": "", "start": "", "end": "", "year": None, "ql": "", "res_m": None, "coverage": None,
            "vdatum": "", "geoid": "", "fetch": None, "status": "Listed only", "links": [], "note": ""}
    base.update(kw)
    if not base["year"]:
        base["year"] = _year(base["end"]) or _year(base["project"])
    base["sort"] = base["end"] or (f"{base['year']}-07-01" if base["year"] else "0000")
    return base


# ============================================================
# 1. USGS 3DEP
# ============================================================

def wesm_projects(site):
    feats = _arcgis_query(WESM, site, "project,workunit,collect_start,collect_end,ql,dem_gsd_meters,onemeter_category,"
                                      "lpc_category,horiz_crs,vert_crs,geoid,metadata_link")
    out = {}
    for f in feats:
        a = f["attributes"]
        key = a.get("workunit") or a.get("project")
        rec = out.get(key)
        cov = _cover(site, f["rings"]) if f["rings"] else None
        if rec:
            rec["coverage"] = min(100.0, (rec["coverage"] or 0) + (cov or 0))
            continue
        out[key] = {"project": a.get("project") or "", "workunit": a.get("workunit") or "",
                    "start": _date(a.get("collect_start")), "end": _date(a.get("collect_end")), "ql": a.get("ql") or "",
                    "res_m": a.get("dem_gsd_meters"), "one_meter": a.get("onemeter_category") or "",
                    "vdatum": a.get("vert_crs") or "", "geoid": a.get("geoid") or "", "metadata": a.get("metadata_link") or "",
                    "coverage": cov}
    return list(out.values())


def tnm_tiles(site):
    """1 m DEM GeoTIFF tiles from the TNM Access API, grouped by project."""
    minx, miny, maxx, maxy = site["bbox"]
    r = requests.get(TNM_API, params={"datasets": TNM_1M, "bbox": f"{minx},{miny},{maxx},{maxy}", "prodFormats": "GeoTIFF",
                                      "outputFormat": "JSON", "max": 200}, headers=sg.HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    groups = {}
    for it in r.json().get("items") or []:
        url = it.get("downloadURL") or ""
        if not url.lower().endswith((".tif", ".tiff")):
            continue
        title = it.get("title") or ""
        m = re.search(r"\b[xX]\d+[yY]\d+\s+(.+)$", title)
        proj = (m.group(1) if m else title).strip()
        bb = it.get("boundingBox") or {}
        box = (bb.get("minX"), bb.get("minY"), bb.get("maxX"), bb.get("maxY"))
        g = groups.setdefault(proj, {"project": proj, "tiles": [], "published": it.get("publicationDate") or ""})
        g["tiles"].append({"url": url, "bbox": box, "title": title})
        g["published"] = max(g["published"], it.get("publicationDate") or "")
    return list(groups.values())


def threedep_candidates(site):
    cands, status = [], []
    try:
        wesm = wesm_projects(site)
        status.append(("USGS 3DEP index (WESM)", f"OK - {len(wesm)} lidar project(s)"))
    except Exception as exc:
        wesm = []
        status.append(("USGS 3DEP index (WESM)", f"Unavailable: {str(exc)[:90]}"))
    try:
        tnm = tnm_tiles(site)
        status.append(("USGS TNM 1 m DEM tiles", f"OK - {sum(len(g['tiles']) for g in tnm)} tile(s) in {len(tnm)} project(s)"))
    except Exception as exc:
        tnm = []
        status.append(("USGS TNM 1 m DEM tiles", f"Unavailable: {str(exc)[:90]}"))
    used = set()
    for g in tnm:
        k = _norm(g["project"])
        w = next((w for w in wesm if k and (k == _norm(w["workunit"]) or k == _norm(w["project"])
                                            or k in _norm(w["workunit"]) or _norm(w["workunit"]) in k)), None)
        if w:
            used.add(id(w))
        cov = 0.0
        for t in g["tiles"]:
            if None not in t["bbox"]:
                cov += _cover(site, _bbox_rings(t["bbox"])) or 0
        cands.append(candidate(
            source="USGS 3DEP 1 m DEM (TNM)", project=g["project"], start=(w or {}).get("start", ""),
            end=(w or {}).get("end", ""), ql=(w or {}).get("ql", ""), res_m=1.0, coverage=round(min(cov, 100.0), 1),
            vdatum=(w or {}).get("vdatum") or "NAVD88", geoid=(w or {}).get("geoid", ""),
            fetch={"kind": "cog", "urls": [t["url"] for t in g["tiles"]]}, status="Downloadable (1 m tiles)",
            links=[t["url"] for t in g["tiles"]][:3] + ([w["metadata"]] if w and w.get("metadata") else []),
            note="" if w else "Collection dates not in the 3DEP index; year from the project name."))
    for w in wesm:
        if id(w) in used:
            continue
        cands.append(candidate(
            source="USGS 3DEP lidar project", project=w["workunit"] or w["project"], start=w["start"], end=w["end"],
            ql=w["ql"], res_m=w["res_m"], coverage=w["coverage"], vdatum=w["vdatum"], geoid=w["geoid"],
            status="Listed (no 1 m DEM tiles published for the site)" if "meet" not in str(w["one_meter"]).lower()
            else "Listed (read through the 3DEP image service)",
            links=[w["metadata"]] if w["metadata"] else []))
    # 3DEP image-service acquisitions (locked mosaics) as fetchable fallbacks
    try:
        minx, miny, maxx, maxy = site["bbox"]
        r = requests.get(DEM_SERVICE + "/query", params={
            "where": "Category = 1", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects",
            "geometry": json.dumps({"xmin": minx, "ymin": miny, "xmax": maxx, "ymax": maxy, "spatialReference": {"wkid": 4326}}),
            "outFields": "OBJECTID,Name,LowPS,ProductName,AcquisitionDate", "returnGeometry": "false", "f": "json"},
            headers=sg.HEADERS, timeout=TIMEOUT)
        rows = [f.get("attributes") or {} for f in (r.json().get("features") or [])]
        rows = [c for c in rows if c.get("LowPS")]
        if rows:
            best = min(c["LowPS"] for c in rows)
            groups = {}
            for c in rows:
                if c["LowPS"] <= best * 1.5:
                    groups.setdefault(c.get("AcquisitionDate") or 0, []).append(c)
            for when, g in sorted(groups.items(), reverse=True)[:4]:
                names = sorted({(c.get("ProductName") or c.get("Name") or "").strip() for c in g} - {""})
                cands.append(candidate(
                    source="USGS 3DEP image service", project=", ".join(names[:2]) or "3DEP DEM",
                    end=_date(when) if when else "", res_m=round(float(best), 2), vdatum="NAVD88",
                    fetch={"kind": "imageservice", "url": DEM_SERVICE,
                           "mosaic": {"mosaicMethod": "esriMosaicLockRaster", "lockRasterIds": [c["OBJECTID"] for c in g][:50]}},
                    status="Downloadable (image service)", note="Acquisition date from the image-service catalogue."))
        status.append(("USGS 3DEP image service", f"OK - {len(rows)} raster(s)"))
    except Exception as exc:
        status.append(("USGS 3DEP image service", f"Unavailable: {str(exc)[:90]}"))
    return cands, status


# ============================================================
# 2. NOAA DIGITAL COAST
# ============================================================

def noaa_candidates(site):
    feats = _arcgis_query(NOAA_FOOTPRINTS, site, "ID,Name,DataType,Year,Project,NativeVdatum,CellSizeM,MinCellSizeMeters,"
                                                 "Vertical_Accuracy,ImageService_FullURL,dclink,Metalink,InfoLink")
    out = []
    for f in feats:
        a = f["attributes"]
        dtype = str(a.get("DataType") or "")
        url = str(a.get("ImageService_FullURL") or "").strip()
        is_dem = "dem" in dtype.lower()
        fetchable = is_dem and "imageserver" in url.lower()
        out.append(candidate(
            source=f"NOAA Digital Coast ({dtype or 'elevation'})", project=a.get("Name") or a.get("Project") or "",
            year=a.get("Year"), res_m=a.get("CellSizeM") or a.get("MinCellSizeMeters"), coverage=_cover(site, f["rings"]),
            vdatum=a.get("NativeVdatum") or "", fetch={"kind": "imageservice", "url": url.split("?")[0].rstrip("/")} if fetchable else None,
            status="Downloadable (image service)" if fetchable else ("Lidar point cloud (no DEM service)" if not is_dem else "Listed"),
            links=[x for x in (a.get("dclink"), a.get("InfoLink"), a.get("Metalink")) if x][:3],
            note=f"NOAA dataset ID {a.get('ID')}; year only."))
    return out


# ============================================================
# 3. STATE PROGRAMMES (pluggable)
# ============================================================

def txgio_candidates(site):
    out = []
    avail = _arcgis_query(TX_AVAILABILITY, site, "project_name,source,flight_yea,nps,datacatalog,datasets,lstatus")
    try:
        tiles = _arcgis_query(TX_INDEX, site, "year,source,collname,collid,tileid,demres,bestavail")
    except Exception:
        tiles = []
    by_coll = {}
    for t in tiles:
        a = t["attributes"]
        by_coll.setdefault(_norm(a.get("collname")), []).append(a)
    for f in avail:
        a = f["attributes"]
        name = a.get("project_name") or ""
        tl = by_coll.get(_norm(name)) or next((v for k, v in by_coll.items() if k and (k in _norm(name) or _norm(name) in k)), [])
        collid = next((t.get("collid") for t in tl if t.get("collid")), None)
        res = next((t.get("demres") for t in tl if t.get("demres")), None)
        fetch = {"kind": "txgio", "collid": collid, "tiles": sorted({t.get("tileid") for t in tl if t.get("tileid")})} if collid else None
        status_code = {"A": "active project", "B": "best available", "O": "superseded"}.get(str(a.get("lstatus") or ""), "")
        out.append(candidate(
            source="TxGIO (Texas)", project=name, year=int(a["flight_yea"]) if a.get("flight_yea") else None, res_m=res,
            coverage=_cover(site, f["rings"]), vdatum="NAVD88 (TxGIO specification)", fetch=fetch,
            status=("Downloadable (TxGIO DataHub, experimental)" if fetch else "Listed") + (f" · {status_code}" if status_code else ""),
            links=[a["datacatalog"]] if a.get("datacatalog") else [], note=f"Source: {a.get('source') or 'TxGIO'}; year only."))
    return out


STATE_SOURCES = {"TX": [("TxGIO DataHub (Texas)", txgio_candidates)]}


# ============================================================
# DISCOVERY
# ============================================================

def find_candidates(site, state_code=None):
    """All datasets over the site, newest collection first, plus a per-source status list."""
    cands, status = threedep_candidates(site)
    try:
        n = noaa_candidates(site)
        cands += n
        status.append(("NOAA Digital Coast", f"OK - {len(n)} dataset(s)"))
    except Exception as exc:
        status.append(("NOAA Digital Coast", f"Unavailable: {str(exc)[:90]}"))
    for label, fn in STATE_SOURCES.get(state_code or "", []):
        try:
            s = fn(site)
            cands += s
            status.append((label, f"OK - {len(s)} project(s)"))
        except Exception as exc:
            status.append((label, f"Unavailable: {str(exc)[:90]}"))
    cands = [c for c in cands if c["coverage"] is None or c["coverage"] > 0.5]

    def rank(c):
        res = c["res_m"] or 9.0
        ql = {"QL0": 0, "QL1": 1, "QL2": 2, "QL3": 3}.get(str(c["ql"]).upper().replace(" ", "")[:3], 4)
        return (c["sort"], -min(res, 30.0) if res else -30.0, -ql, 1 if c["fetch"] else 0)
    cands.sort(key=rank, reverse=True)
    return cands, status


# ============================================================
# READING: HTTP range GeoTIFF window + reprojection onto the grid
# ============================================================

class HttpRangeFile:
    """Seekable read-only file over HTTP range requests (block cached) for tifffile."""

    def __init__(self, url, block=256 * 1024, timeout=60):
        self.url, self.block, self.timeout, self.pos, self.blocks = url, block, timeout, 0, {}
        r = requests.get(url, headers={**sg.HEADERS, "Range": "bytes=0-0"}, timeout=timeout)
        r.raise_for_status()
        cr = r.headers.get("Content-Range", "")
        self.size = int(cr.split("/")[-1]) if "/" in cr else int(r.headers.get("Content-Length") or 0)
        if not self.size:
            raise RuntimeError("server does not report a file size")
        self.name = url.rsplit("/", 1)[-1]

    def seek(self, offset, whence=0):
        self.pos = offset if whence == 0 else self.pos + offset if whence == 1 else self.size + offset
        return self.pos

    def tell(self):
        return self.pos

    def seekable(self):
        return True

    def readable(self):
        return True

    def range(self, start, length):
        r = requests.get(self.url, headers={**sg.HEADERS, "Range": f"bytes={start}-{start + length - 1}"}, timeout=self.timeout)
        r.raise_for_status()
        return r.content[:length] if r.status_code == 206 else r.content[start:start + length]

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.size - self.pos
        n = max(0, min(n, self.size - self.pos))
        if n > 4 * self.block:
            data = self.range(self.pos, n)
        else:
            out = bytearray()
            p, end = self.pos, self.pos + n
            while p < end:
                b = p // self.block
                if b not in self.blocks:
                    self.blocks[b] = self.range(b * self.block, min(self.block, self.size - b * self.block))
                off = p - b * self.block
                take = self.blocks[b][off:off + (end - p)]
                if not take:
                    break
                out += take
                p += len(take)
            data = bytes(out)
        self.pos += len(data)
        return data

    def close(self):
        pass


def _src_transformer(epsg):
    if 26901 <= epsg <= 26923 or 32601 <= epsg <= 32660:
        zone = epsg - 26900 if epsg < 27000 else epsg - 32600
        import signal_topo as tp
        return lambda lon, lat: tp._utm_fwd(lon, lat, zone)
    from pyproj import Transformer
    t = Transformer.from_crs(4326, epsg, always_xy=True)
    return lambda lon, lat: t.transform(lon, lat)


def grid_lonlat(grid):
    if "lonlat" not in grid:
        xmin, ymin, xmax, ymax = grid["bbox"]
        cx = xmin + (np.arange(grid["w"]) + 0.5) * grid["px"]
        cy = ymax - (np.arange(grid["h"]) + 0.5) * grid["px"]
        gx, gy = np.meshgrid(cx, cy)
        lon, lat = grid["proj"].inv(gx.ravel(), gy.ravel())
        grid["lonlat"] = (np.asarray(lon).reshape(gx.shape), np.asarray(lat).reshape(gx.shape))
    return grid["lonlat"]


def _sample(win, rows, cols):
    """Bilinear sample with NaN-aware fallback to nearest."""
    h, w = win.shape
    r0 = np.floor(rows).astype(int)
    c0 = np.floor(cols).astype(int)
    fr, fc = rows - r0, cols - c0
    ok = (r0 >= 0) & (c0 >= 0) & (r0 + 1 < h) & (c0 + 1 < w)
    out = np.full(rows.shape, np.nan, dtype="float32")
    r, c, a, b = r0[ok], c0[ok], fr[ok], fc[ok]
    v00, v01, v10, v11 = win[r, c], win[r, c + 1], win[r + 1, c], win[r + 1, c + 1]
    val = v00 * (1 - a) * (1 - b) + v01 * (1 - a) * b + v10 * a * (1 - b) + v11 * a * b
    nn = np.where(a < 0.5, np.where(b < 0.5, v00, v01), np.where(b < 0.5, v10, v11))
    out[ok] = np.where(np.isnan(val), nn, val)
    return out


def read_geotiff_to_grid(fileobj, grid):
    """Read only the window of a (tiled or striped) GeoTIFF that covers the grid, and resample onto it."""
    import tifffile
    with tifffile.TiffFile(fileobj) as tf:
        p = tf.pages[0]
        gt = p.geotiff_tags or {}
        scale, tie = gt.get("ModelPixelScale"), gt.get("ModelTiepoint")
        epsg = int(gt.get("ProjectedCSTypeGeoKey") or 0)
        if not scale or not tie or not epsg or epsg == 32767:
            raise RuntimeError("GeoTIFF has no EPSG-coded projected CRS")
        sx, sy = float(scale[0]), float(scale[1])
        x0 = float(tie[3]) - float(tie[0]) * sx
        y0 = float(tie[4]) + float(tie[1]) * sy
        if int(gt.get("GTRasterTypeGeoKey") or 1) == 2:   # PixelIsPoint
            x0, y0 = x0 - sx / 2, y0 + sy / 2
        nod = p.tags.get("GDAL_NODATA")
        nodata = float(str(nod.value).strip("\x00 ")) if nod else None
        H, W = p.imagelength, p.imagewidth
        lon, lat = grid_lonlat(grid)
        fx, fy = _src_transformer(epsg)(lon, lat)
        cols = (np.asarray(fx) - x0) / sx - 0.5
        rows = (y0 - np.asarray(fy)) / sy - 0.5
        r0, r1 = int(max(0, np.floor(np.nanmin(rows)) - 1)), int(min(H, np.ceil(np.nanmax(rows)) + 2))
        c0, c1 = int(max(0, np.floor(np.nanmin(cols)) - 1)), int(min(W, np.ceil(np.nanmax(cols)) + 2))
        if r0 >= r1 or c0 >= c1:
            return None
        win = np.full((r1 - r0, c1 - c0), np.nan, dtype="float32")
        offs, cnts = p.dataoffsets, p.databytecounts
        fh = tf.filehandle
        if p.is_tiled:
            tw, tl = p.tilewidth, p.tilelength
            ntx = (W + tw - 1) // tw
            segs = [ty * ntx + tx for ty in range(r0 // tl, (r1 - 1) // tl + 1) for tx in range(c0 // tw, (c1 - 1) // tw + 1)]
        else:
            rps = p.rowsperstrip or H
            segs = list(range(r0 // rps, (r1 - 1) // rps + 1))
        segs = [s for s in segs if s < len(offs)]
        # coalesce neighbouring byte ranges into fewer requests
        order = sorted((s for s in segs if cnts[s]), key=lambda s: offs[s])
        chunks, cur = [], None
        for s in order:
            if cur and offs[s] - (cur[1]) <= 65536 and offs[s] + cnts[s] - cur[0] <= 16 * 1024 * 1024:
                cur[1] = max(cur[1], offs[s] + cnts[s])
                cur[2].append(s)
            else:
                cur = [offs[s], offs[s] + cnts[s], [s]]
                chunks.append(cur)
        for start, end, members in chunks:
            fh.seek(start)
            blob = fh.read(end - start)
            for s in members:
                data = blob[offs[s] - start: offs[s] - start + cnts[s]]
                arr, idx, shape = p.decode(data, s)
                if arr is None:
                    continue
                a = np.asarray(arr, dtype="float32").reshape(shape[1], shape[2], -1)[..., 0]
                y, x = idx[2], idx[3]
                ys, xs = max(y, r0), max(x, c0)
                ye, xe = min(y + a.shape[0], r1, H), min(x + a.shape[1], c1, W)
                if ys < ye and xs < xe:
                    win[ys - r0:ye - r0, xs - c0:xe - c0] = a[ys - y:ye - y, xs - x:xe - x]
        if nodata is not None:
            win[np.isclose(win, nodata)] = np.nan
        win[(win < -1000) | (win > 9000)] = np.nan
        return _sample(win, rows - r0, cols - c0)


def fetch_cog_urls(urls, grid, max_tiles=12):
    z = np.full((grid["h"], grid["w"]), np.nan, dtype="float32")
    errors = []
    for url in urls[:max_tiles]:
        try:
            part = read_geotiff_to_grid(HttpRangeFile(url), grid)
        except Exception as exc:
            errors.append(f"{url.rsplit('/', 1)[-1]}: {str(exc)[:80]}")
            continue
        if part is not None:
            fill = np.isnan(z) & ~np.isnan(part)
            z[fill] = part[fill]
    if np.isnan(z).all() and errors:
        raise RuntimeError("; ".join(errors[:2]))
    return z


def _read_tiff_bytes(content):
    import tifffile
    return np.asarray(tifffile.imread(io.BytesIO(content)), dtype="float32")


def fetch_image_service(url, grid, mosaic=None):
    params = {"bbox": ",".join(f"{v:.3f}" for v in grid["bbox"]), "bboxSR": grid["epsg"], "imageSR": grid["epsg"],
              "size": f"{grid['w']},{grid['h']}", "format": "tiff", "pixelType": "F32", "noData": NODATA,
              "noDataInterpretation": "esriNoDataMatchAny", "interpolation": "RSP_BilinearInterpolation",
              "compression": "None", "f": "image"}
    if mosaic:
        params["mosaicRule"] = json.dumps(mosaic)
    r = requests.post(url.rstrip("/") + "/exportImage", data=params, headers=sg.HEADERS, timeout=120)
    r.raise_for_status()
    if "json" in r.headers.get("Content-Type", "") or r.content[:1] == b"{":
        raise RuntimeError(r.text[:160])
    z = _read_tiff_bytes(r.content)
    if z.ndim == 3:
        z = z[..., 0] if z.shape[-1] < z.shape[0] else z[0]
    z = z.astype("float32")
    z[(z <= -1000) | (z > 9000) | np.isclose(z, NODATA)] = np.nan
    return z


def fetch_txgio(spec, grid, max_tiles=4, max_mb=400):
    """Experimental: DEM tiles of a TxGIO collection from the DataHub API (zip / GeoTIFF resources)."""
    r = requests.get(TX_RESOURCES, params={"collection_id": spec["collid"], "limit": 2000}, headers=sg.HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    body = r.json()
    rows = body.get("results") if isinstance(body, dict) else body
    want = {str(t).lower() for t in spec.get("tiles") or []}
    picks = []
    for row in rows or []:
        url = str(row.get("resource") or row.get("url") or "")
        typ = str(row.get("resource_type_abbreviation") or row.get("resource_type_name") or "").lower()
        if "dem" not in typ and "dem" not in url.lower():
            continue
        if want and not any(t in url.lower() or t == str(row.get("area_code") or "").lower() for t in want):
            continue
        picks.append(url)
    if not picks:
        raise RuntimeError("the DataHub API returned no DEM tile for this site")
    z = np.full((grid["h"], grid["w"]), np.nan, dtype="float32")
    total = 0
    for url in picks[:max_tiles]:
        if url.lower().endswith((".tif", ".tiff")):
            part = read_geotiff_to_grid(HttpRangeFile(url), grid)
        else:
            resp = requests.get(url, headers=sg.HEADERS, timeout=180)
            resp.raise_for_status()
            total += len(resp.content)
            if total > max_mb * 1024 * 1024:
                break
            with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
                name = next((n for n in zf.namelist() if n.lower().endswith((".tif", ".tiff"))), None)
                if not name:
                    raise RuntimeError("tile zip has no GeoTIFF (other raster formats are not read)")
                part = read_geotiff_to_grid(io.BytesIO(zf.read(name)), grid)
        if part is not None:
            fill = np.isnan(z) & ~np.isnan(part)
            z[fill] = part[fill]
    return z


def fetch_candidate(c, grid):
    f = c["fetch"] or {}
    if f.get("kind") == "cog":
        return fetch_cog_urls(f["urls"], grid)
    if f.get("kind") == "imageservice":
        return fetch_image_service(f["url"], grid, f.get("mosaic"))
    if f.get("kind") == "txgio":
        return fetch_txgio(f, grid)
    raise RuntimeError("not downloadable")


def harmonise(part, ref):
    """Bring a source onto the reference's units / datum (metres, NAVD88). Returns (array or None, note)."""
    if ref is None:
        return part, ""
    both = ~np.isnan(part) & ~np.isnan(ref)
    if both.sum() < 200:
        return part, ""
    d_m = float(np.median(part[both] - ref[both]))
    d_ft = float(np.median(part[both] * FT - ref[both]))
    if abs(d_ft) + 0.05 < abs(d_m) and abs(d_ft) < 3:
        return part * FT, "converted from feet to metres"
    if abs(d_m) > 3:
        return None, f"rejected: {d_m:+.1f} m offset from the USGS reference (different vertical datum or geoid)"
    return part, ""


def stack_newest_first(cands, grid, inside, ref=None, max_fetch=5, progress=None):
    """Fill the grid newest source first; returns z (metres), per-pixel source index and a usage log."""
    z = np.full((grid["h"], grid["w"]), np.nan, dtype="float32")
    src = np.full(z.shape, -1, dtype="int16")
    log = []
    tries = 0
    for i, c in enumerate(cands):
        if not c["fetch"] or tries >= max_fetch:
            continue
        if not np.isnan(z).any():
            break
        tries += 1
        if progress:
            progress(f"Reading {c['source']}: {c['project'][:60]}…")
        try:
            part = fetch_candidate(c, grid)
        except Exception as exc:
            log.append({"index": i, "used_pct": 0.0, "note": f"could not be read: {str(exc)[:110]}"})
            continue
        part, note = harmonise(part, ref)
        if part is None:
            log.append({"index": i, "used_pct": 0.0, "note": note})
            continue
        fill = np.isnan(z) & ~np.isnan(part)
        z[fill] = part[fill]
        src[fill] = i
        pct = round(100.0 * float((src[inside] == i).sum()) / max(int(inside.sum()), 1), 1)
        log.append({"index": i, "used_pct": pct, "note": note})
    if ref is not None and np.isnan(z).any():
        fill = np.isnan(z) & ~np.isnan(ref)
        z[fill] = ref[fill]
        src[fill] = 9999
    return z, src, log


def diagnose(lat, lon, state_code=None):
    """Newest year per source for a small test site at a point (used by the diagnostics panel)."""
    site = sg.square_site(lat, lon, 40)
    cands, status = find_candidates(site, state_code)
    by = {}
    for c in cands:
        if c["year"] and (c["source"] not in by or c["year"] > by[c["source"]]["year"]):
            by[c["source"]] = c
    return cands, status, by
