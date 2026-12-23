"""SIGNAL S - Topography & contours from the newest public lidar / DEM for the active site.

Elevation sources and the newest-first selection live in signal_elev_sources.py (USGS 3DEP WESM + TNM 1 m tiles +
image service, NOAA Digital Coast, state programmes such as TxGIO).

Data
  * Elevation: USGS 3DEP bare-earth DEM image service (elevation.nationalmap.gov 3DEPElevation ImageServer).
    The service's default mosaic ranks sources by its own "Best" field, which is not always the newest flight.
    This module reads the service catalogue for the site, takes the highest-resolution primary DEMs and stacks
    them NEWEST ACQUISITION FIRST (each acquisition requested separately with a locked-raster mosaic), then fills
    any remaining gap from the default mosaic. Coverage by source is reported.
  * Lidar project metadata: USGS 3DEP Elevation Index, Lidar Point Cloud layer (WESM fields: project,
    collection start / end, quality level, DEM resolution).

Outputs (all in the coordinate system the user picks: State Plane US ft via pyproj, or UTM metres)
  * DXF (R12): 2D polylines at contour elevation (index / intermediate layers), elevation labels, site boundary.
    Civil 3D: Surfaces > Add Contour Data, or open and save as DWG.
  * LandXML 1.2 TIN surface (Civil 3D: Insert > LandXML) - a ready-made surface, not just lines.
  * Shapefile (PolyLineZ, ELEV field), KML / KMZ (labels for index contours), ESRI ASCII grid of the DEM.
  * Slope summary inside the site, preview image, and a report section.

Keep this file beside app.py. Needs tifffile (and pyproj for State Plane); both are in requirements.txt.
"""

import html
import io
import json
import math
import zipfile
from datetime import datetime, timezone

import numpy as np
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

DEM_SERVICE = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer"
LIDAR_INDEX = "https://index.nationalmap.gov/arcgis/rest/services/3DEPElevationIndex/MapServer/8"
US_FT = 1200.0 / 3937.0          # metres per US survey foot
NODATA = -9999.0
RED = "#E8392D"


# ============================================================
# COORDINATE SYSTEMS
# ============================================================

def _utm_fwd(lon, lat, zone):
    a, f = 6378137.0, 1 / 298.257222101
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    k0 = 0.9996
    lon0 = math.radians((zone - 1) * 6 - 180 + 3)
    phi, lam = np.radians(np.asarray(lat, float)), np.radians(np.asarray(lon, float))
    n = a / np.sqrt(1 - e2 * np.sin(phi) ** 2)
    t = np.tan(phi) ** 2
    c = ep2 * np.cos(phi) ** 2
    aa = np.cos(phi) * (lam - lon0)
    m = a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * phi
             - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * np.sin(2 * phi)
             + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * np.sin(4 * phi)
             - (35 * e2 ** 3 / 3072) * np.sin(6 * phi))
    x = k0 * n * (aa + (1 - t + c) * aa ** 3 / 6 + (5 - 18 * t + t * t + 72 * c - 58 * ep2) * aa ** 5 / 120) + 500000.0
    y = k0 * (m + n * np.tan(phi) * (aa ** 2 / 2 + (5 - t + 9 * c + 4 * c * c) * aa ** 4 / 24
                                      + (61 - 58 * t + t * t + 600 * c - 330 * ep2) * aa ** 6 / 720))
    return x, y


def _utm_inv(x, y, zone):
    a, f = 6378137.0, 1 / 298.257222101
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    k0 = 0.9996
    x = np.asarray(x, float) - 500000.0
    m = np.asarray(y, float) / k0
    mu = m / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    phi1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * np.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * np.sin(4 * mu)
            + (151 * e1 ** 3 / 96) * np.sin(6 * mu) + (1097 * e1 ** 4 / 512) * np.sin(8 * mu))
    n1 = a / np.sqrt(1 - e2 * np.sin(phi1) ** 2)
    t1 = np.tan(phi1) ** 2
    c1 = ep2 * np.cos(phi1) ** 2
    r1 = a * (1 - e2) / (1 - e2 * np.sin(phi1) ** 2) ** 1.5
    d = x / (n1 * k0)
    lat = phi1 - (n1 * np.tan(phi1) / r1) * (d ** 2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * ep2) * d ** 4 / 24
                                             + (61 + 90 * t1 + 298 * c1 + 45 * t1 ** 2 - 252 * ep2 - 3 * c1 ** 2) * d ** 6 / 720)
    lon = math.radians((zone - 1) * 6 - 180 + 3) + (d - (1 + 2 * t1 + c1) * d ** 3 / 6
                                                    + (5 - 2 * c1 + 28 * t1 - 3 * c1 ** 2 + 8 * ep2 + 24 * t1 ** 2) * d ** 5 / 120) / np.cos(phi1)
    return np.degrees(lon), np.degrees(lat)


def _utm_wkt(zone):
    cm = (zone - 1) * 6 - 180 + 3
    return (f'PROJCS["NAD_1983_UTM_Zone_{zone}N",GEOGCS["GCS_North_American_1983",DATUM["D_North_American_1983",'
            f'SPHEROID["GRS_1980",6378137.0,298.257222101]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]],'
            f'PROJECTION["Transverse_Mercator"],PARAMETER["False_Easting",500000.0],PARAMETER["False_Northing",0.0],'
            f'PARAMETER["Central_Meridian",{cm:.1f}],PARAMETER["Scale_Factor",0.9996],PARAMETER["Latitude_Of_Origin",0.0],'
            f'UNIT["Meter",1.0]]')


class Projector:
    """Forward / inverse transform between lon/lat and the output coordinate system."""

    def __init__(self, epsg, label, unit_m, wkt, fwd, inv):
        self.epsg, self.label, self.unit_m, self.wkt = epsg, label, unit_m, wkt
        self._fwd, self._inv = fwd, inv

    @property
    def unit_name(self):
        return "US ft" if abs(self.unit_m - US_FT) < 1e-9 else "m" if self.unit_m == 1 else f"{self.unit_m} m"

    def fwd(self, lon, lat):
        return self._fwd(lon, lat)

    def inv(self, x, y):
        return self._inv(x, y)


def crs_options(lat, lon):
    """[(label, epsg)] - State Plane (US ft) zones that contain the site (needs pyproj), then UTM."""
    zone = int((lon + 180) // 6) + 1
    opts = []
    try:
        from pyproj.aoi import AreaOfInterest
        from pyproj.database import query_crs_info
        from pyproj.enums import PJType
        infos = query_crs_info(auth_name="EPSG", pj_types=PJType.PROJECTED_CRS,
                               area_of_interest=AreaOfInterest(lon, lat, lon, lat), contains=True)
        sp = []
        for i in infos:
            if i.deprecated or "(ftUS)" not in i.name or not (i.name.startswith("NAD83 /") or i.name.startswith("NAD83(2011) /")):
                continue
            if any(x in i.name for x in ("BLM", "UTM", "Conus", "CONUS", "Albers")):
                continue  # State Plane zones only (BLM zones are UTM in feet)
            a = i.area_of_use
            inside = min(lon - a.west, a.east - lon, lat - a.south, a.north - lat) / max(a.east - a.west, a.north - a.south, 1e-6)
            classic = i.name.startswith("NAD83 /")
            sp.append((0 if classic else 1, -inside, f"{i.name} · EPSG {i.code}", int(i.code)))
        sp.sort()
        opts += [(lab, code) for _, _, lab, code in sp[:6]]
    except Exception:
        pass
    opts.append((f"NAD83 / UTM zone {zone}N (metres) · EPSG {26900 + zone}", 26900 + zone))
    return opts


def make_projector(epsg, lat, lon):
    if 26901 <= epsg <= 26923:
        zone = epsg - 26900
        return Projector(epsg, f"NAD83 / UTM zone {zone}N", 1.0, _utm_wkt(zone),
                         lambda lo, la: _utm_fwd(lo, la, zone), lambda x, y: _utm_inv(x, y, zone))
    from pyproj import CRS, Transformer
    crs = CRS.from_epsg(epsg)
    fwd = Transformer.from_crs(4326, crs, always_xy=True)
    inv = Transformer.from_crs(crs, 4326, always_xy=True)
    unit = crs.axis_info[0].unit_conversion_factor if crs.axis_info else 1.0
    return Projector(epsg, crs.name, unit, crs.to_wkt("WKT1_ESRI"),
                     lambda lo, la: fwd.transform(np.asarray(lo, float), np.asarray(la, float)),
                     lambda x, y: inv.transform(np.asarray(x, float), np.asarray(y, float)))


# ============================================================
# NEWEST-FIRST DEM (sources in signal_elev_sources.py)
# ============================================================

def make_grid(site, proj, res_m=1.0, buffer_units=100.0):
    ring = sg.polygon_rings(site["geometry"])[0]
    xs, ys = proj.fwd([p[0] for p in ring], [p[1] for p in ring])
    px = res_m / proj.unit_m
    xmin, xmax = float(np.min(xs)) - buffer_units - 2 * px, float(np.max(xs)) + buffer_units + 2 * px
    ymin, ymax = float(np.min(ys)) - buffer_units - 2 * px, float(np.max(ys)) + buffer_units + 2 * px
    while (xmax - xmin) / px > 7800 or (ymax - ymin) / px > 7800:
        px *= 1.5
    w, h = int(math.ceil((xmax - xmin) / px)), int(math.ceil((ymax - ymin) / px))
    return {"epsg": proj.epsg, "proj": proj, "bbox": (xmin, ymin, xmin + w * px, ymin + h * px), "px": px, "w": w, "h": h,
            "site_xy": np.column_stack([xs, ys])}


def fetch_dem(site, proj, res_m=1.0, buffer_units=100.0, state_code=None, cands=None, status=None, progress=None):
    """Newest-first DEM over the site + buffer from every source, harmonised to metres NAVD88."""
    import signal_elev_sources as es
    grid = make_grid(site, proj, res_m, buffer_units)
    inside, buffered, cx, cy = site_masks(grid, buffer_units)
    notes = []
    if cands is None:
        cands, status = es.find_candidates(site, state_code)
    status = list(status or [])
    ref = None
    try:
        if progress:
            progress("Reading the USGS 3DEP seamless reference…")
        ref = es.fetch_image_service(DEM_SERVICE, grid)
        status.append(("USGS 3DEP seamless mosaic (reference / gap fill)", "OK"))
    except Exception as exc:
        status.append(("USGS 3DEP seamless mosaic (reference / gap fill)", f"Unavailable: {str(exc)[:90]}"))
        notes.append("The USGS seamless reference was unavailable, so units / datum of other sources could not be checked.")
    z, src, log = es.stack_newest_first(cands, grid, inside, ref=ref, progress=progress)
    if np.isnan(z[inside]).all():
        raise RuntimeError("No elevation source returned data for this site. Source status: "
                           + "; ".join(f"{a}: {b}" for a, b in status))
    return {**grid, "z_m": z, "src": src, "log": log, "cands": cands, "status": status, "notes": notes,
            "inside": inside, "buffered": buffered, "cx": cx, "cy": cy}


# ============================================================
# GRID PROCESSING
# ============================================================

def _box_sum(a, r):
    """Sum over a (2r+1)^2 window (integral image)."""
    p = np.pad(a, r + 1, mode="constant").astype("float64")
    c = p.cumsum(0).cumsum(1)
    k = 2 * r + 1
    s = c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]
    return s[:a.shape[0], :a.shape[1]]


def site_masks(dem, buffer_units):
    """Pixel masks: inside the site, and inside site + buffer."""
    from matplotlib.path import Path
    xmin, ymin, xmax, ymax = dem["bbox"]
    px, w, h = dem["px"], dem["w"], dem["h"]
    cx = xmin + (np.arange(w) + 0.5) * px
    cy = ymax - (np.arange(h) + 0.5) * px
    gx, gy = np.meshgrid(cx, cy)
    inside = Path(dem["site_xy"]).contains_points(np.column_stack([gx.ravel(), gy.ravel()])).reshape(h, w)
    r = int(round(buffer_units / px))
    buffered = _box_sum(inside.astype("float32"), r) > 0 if r > 0 else inside
    return inside, buffered, cx, cy


def smooth(z, sigma_px):
    if sigma_px <= 0:
        return z.copy()
    r = int(math.ceil(3 * sigma_px))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma_px) ** 2)
    k /= k.sum()
    valid = (~np.isnan(z)).astype("float64")
    zz = np.where(np.isnan(z), 0.0, z).astype("float64")

    def conv(a):
        a = np.apply_along_axis(lambda m: np.convolve(m, k, mode="same"), 0, a)
        return np.apply_along_axis(lambda m: np.convolve(m, k, mode="same"), 1, a)
    num, den = conv(zz), conv(valid)
    out = np.where(den > 1e-6, num / np.maximum(den, 1e-6), np.nan)
    out[np.isnan(z)] = np.nan
    return out.astype("float32")


def rdp(pts, eps):
    """Douglas-Peucker simplification."""
    n = len(pts)
    if n < 3 or eps <= 0:
        return pts
    keep = np.zeros(n, bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        s, e = stack.pop()
        if e <= s + 1:
            continue
        a, b = pts[s], pts[e]
        seg = b - a
        L = math.hypot(seg[0], seg[1])
        rel = pts[s + 1:e] - a
        d = np.abs(seg[0] * rel[:, 1] - seg[1] * rel[:, 0]) / L if L > 0 else np.hypot(rel[:, 0], rel[:, 1])
        i = int(np.argmax(d))
        if d[i] > eps:
            idx = s + 1 + i
            keep[idx] = True
            stack += [(s, idx), (idx, e)]
    return pts[keep]


def contour_lines(z_units, cx, cy, mask, interval, index_every, simplify):
    """[(elevation, Nx2 array, is_index, closed)] in output-CRS coordinates."""
    import contourpy
    zz = np.where(mask, z_units, np.nan)[::-1]          # rows bottom-to-top so y increases
    ys = cy[::-1]
    lo, hi = np.nanmin(zz), np.nanmax(zz)
    if not np.isfinite(lo):
        return [], []
    levels = np.arange(math.ceil(lo / interval) * interval, hi + interval * 0.001, interval)
    if len(levels) > 2000:
        raise ValueError(f"{len(levels)} contour levels - choose a larger interval.")
    gen = contourpy.contour_generator(cx, ys, np.ma.masked_invalid(zz), line_type=contourpy.LineType.Separate,
                                      corner_mask=True)
    out = []
    major = interval * index_every
    for lev in levels:
        is_index = abs((lev / major) - round(lev / major)) < 1e-6
        for line in gen.lines(lev):
            if len(line) < 3:
                continue
            closed = bool(np.allclose(line[0], line[-1]))
            pts = rdp(np.asarray(line, float), simplify)
            if len(pts) >= 2:
                out.append((round(float(lev), 4), pts, is_index, closed))
    return out, levels


def slope_stats(z_m, px_m, inside):
    gy, gx = np.gradient(z_m.astype("float64"), px_m)
    slope = np.hypot(gx, gy) * 100
    s = slope[inside & ~np.isnan(slope)]
    if not s.size:
        return slope, []
    bins = [(0, 2, "0-2% (flat)"), (2, 5, "2-5% (gentle)"), (5, 10, "5-10% (moderate)"), (10, 15, "10-15% (steep)"),
            (15, 1e9, "over 15% (very steep)")]
    rows = [(lab, round(100 * float(((s >= lo) & (s < hi)).mean()), 1)) for lo, hi, lab in bins]
    return slope, rows


# ============================================================
# WRITERS
# ============================================================

def write_dxf(lines, proj, z_unit, site_xy, interval, label_h):
    out = []

    def g(code, value):
        out.append(f"{code}\n{value}")
    allx = np.concatenate([l[1][:, 0] for l in lines] + [site_xy[:, 0]])
    ally = np.concatenate([l[1][:, 1] for l in lines] + [site_xy[:, 1]])
    zs = [l[0] for l in lines] or [0]
    g(0, "SECTION"); g(2, "HEADER")
    g(9, "$ACADVER"); g(1, "AC1009")
    g(9, "$EXTMIN"); g(10, f"{allx.min():.3f}"); g(20, f"{ally.min():.3f}"); g(30, f"{min(zs):.3f}")
    g(9, "$EXTMAX"); g(10, f"{allx.max():.3f}"); g(20, f"{ally.max():.3f}"); g(30, f"{max(zs):.3f}")
    g(0, "ENDSEC")
    layers = [("C-TOPO-MAJR", 30), ("C-TOPO-MINR", 8), ("C-TOPO-TEXT", 7), ("C-PROP-BNDY", 1)]
    g(0, "SECTION"); g(2, "TABLES")
    g(0, "TABLE"); g(2, "LTYPE"); g(70, 1)
    g(0, "LTYPE"); g(2, "CONTINUOUS"); g(70, 0); g(3, "Solid line"); g(72, 65); g(73, 0); g(40, "0.0")
    g(0, "ENDTAB")
    g(0, "TABLE"); g(2, "LAYER"); g(70, len(layers))
    for name, color in layers:
        g(0, "LAYER"); g(2, name); g(70, 0); g(62, color); g(6, "CONTINUOUS")
    g(0, "ENDTAB"); g(0, "ENDSEC")
    g(0, "SECTION"); g(2, "ENTITIES")

    def poly(layer, pts, elev, closed):
        g(0, "POLYLINE"); g(8, layer); g(66, 1); g(10, "0.0"); g(20, "0.0"); g(30, f"{elev:.3f}"); g(70, 1 if closed else 0)
        for x, y in pts:
            g(0, "VERTEX"); g(8, layer); g(10, f"{x:.3f}"); g(20, f"{y:.3f}"); g(30, f"{elev:.3f}")
        g(0, "SEQEND"); g(8, layer)

    dec = 0 if interval >= 1 else 1
    for elev, pts, is_index, closed in lines:
        p = pts[:-1] if closed and len(pts) > 3 else pts
        poly("C-TOPO-MAJR" if is_index else "C-TOPO-MINR", p, elev, closed)
        if is_index and len(pts) >= 4:
            seglen = np.hypot(*np.diff(pts, axis=0).T)
            total = seglen.sum()
            for frac in ((0.5,) if total < label_h * 120 else (0.25, 0.75)):
                i = int(np.searchsorted(np.cumsum(seglen), total * frac))
                i = min(i, len(pts) - 2)
                (x0, y0), (x1, y1) = pts[i], pts[i + 1]
                ang = math.degrees(math.atan2(y1 - y0, x1 - x0))
                if ang > 90:
                    ang -= 180
                elif ang < -90:
                    ang += 180
                mx, my = (x0 + x1) / 2, (y0 + y1) / 2
                g(0, "TEXT"); g(8, "C-TOPO-TEXT"); g(10, f"{mx:.3f}"); g(20, f"{my:.3f}"); g(30, f"{elev:.3f}")
                g(40, f"{label_h:.3f}"); g(1, f"{elev:.{dec}f}"); g(50, f"{ang:.2f}"); g(72, 1)
                g(11, f"{mx:.3f}"); g(21, f"{my:.3f}"); g(31, f"{elev:.3f}"); g(73, 2)
    poly("C-PROP-BNDY", site_xy[:-1] if np.allclose(site_xy[0], site_xy[-1]) else site_xy, 0.0, True)
    g(0, "ENDSEC"); g(0, "EOF")
    return ("\n".join(out) + "\n").encode("ascii", "replace")


def write_landxml(z_units, cx, cy, mask, proj, z_unit, name, max_points=150000):
    """LandXML 1.2 TIN surface from the DEM grid (decimated to at most max_points)."""
    valid = mask & ~np.isnan(z_units)
    n = int(valid.sum())
    step = max(1, int(math.ceil(math.sqrt(n / max_points)))) if n else 1
    zs = z_units[::step, ::step]
    vs = valid[::step, ::step]
    xs, ys = cx[::step], cy[::step]
    ids = np.zeros(zs.shape, dtype=np.int64)
    ids[vs] = np.arange(1, int(vs.sum()) + 1)
    pnts = []
    rr, cc = np.nonzero(vs)
    for i, r_, c_ in zip(ids[vs], rr, cc):
        pnts.append(f'<P id="{i}">{ys[r_]:.3f} {xs[c_]:.3f} {zs[r_, c_]:.3f}</P>')   # LandXML order: N E Z
    a, b, c, d = ids[:-1, :-1], ids[:-1, 1:], ids[1:, :-1], ids[1:, 1:]
    ok = (a > 0) & (b > 0) & (c > 0) & (d > 0)
    faces = [f"<F>{p} {q} {r}</F>" for p, q, r in zip(a[ok], c[ok], b[ok])]
    faces += [f"<F>{p} {q} {r}</F>" for p, q, r in zip(b[ok], c[ok], d[ok])]
    imperial = z_unit == "ft"
    units = ('<Imperial areaUnit="squareFoot" linearUnit="USSurveyFoot" volumeUnit="cubicYard" temperatureUnit="fahrenheit" '
             'pressureUnit="inHG" angularUnit="decimal degrees" directionUnit="decimal degrees"/>' if imperial else
             '<Metric areaUnit="squareMeter" linearUnit="meter" volumeUnit="cubicMeter" temperatureUnit="celsius" '
             'pressureUnit="milliBars" angularUnit="decimal degrees" directionUnit="decimal degrees"/>')
    stamp = datetime.now(timezone.utc)
    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           f'<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2" date="{stamp:%Y-%m-%d}" '
           f'time="{stamp:%H:%M:%S}">',
           f'<Units>{units}</Units>',
           f'<CoordinateSystem name="{html.escape(proj.label)}" epsgCode="{proj.epsg}"/>',
           '<Application name="Sunstripe SELECT" manufacturer="Sunstripe" version="1.0"/>',
           f'<Surfaces><Surface name="{html.escape(name)}" desc="USGS 3DEP bare-earth DEM">',
           '<Definition surfType="TIN">', '<Pnts>'] + pnts + ['</Pnts>', '<Faces>'] + faces + \
          ['</Faces>', '</Definition>', '</Surface></Surfaces>', '</LandXML>']
    return "\n".join(xml).encode("utf-8"), step


def write_asc(z_units, dem, mask):
    zz = np.where(mask, z_units, np.nan)
    xmin, ymin, _, _ = dem["bbox"]
    buf = io.StringIO()
    buf.write(f"ncols {dem['w']}\nnrows {dem['h']}\nxllcorner {xmin:.4f}\nyllcorner {ymin:.4f}\n"
              f"cellsize {dem['px']:.6f}\nNODATA_value -9999\n")
    np.savetxt(buf, np.where(np.isnan(zz), -9999, zz), fmt="%.2f")
    return buf.getvalue().encode("ascii")


def write_shapefile(lines, wkt, z_unit):
    import struct
    shp_recs, offsets = [], []
    xmin = ymin = zmin = float("inf")
    xmax = ymax = zmax = float("-inf")
    for elev, pts, _, _ in lines:
        n = len(pts)
        bx0, by0 = pts[:, 0].min(), pts[:, 1].min()
        bx1, by1 = pts[:, 0].max(), pts[:, 1].max()
        xmin, ymin, xmax, ymax = min(xmin, bx0), min(ymin, by0), max(xmax, bx1), max(ymax, by1)
        zmin, zmax = min(zmin, elev), max(zmax, elev)
        body = struct.pack("<i4d2i", 13, bx0, by0, bx1, by1, 1, n) + struct.pack("<i", 0)
        body += pts.astype("<f8").tobytes()
        body += struct.pack("<2d", elev, elev) + np.full(n, elev, "<f8").tobytes()
        body += struct.pack("<2d", 0.0, 0.0) + np.zeros(n, "<f8").tobytes()
        shp_recs.append(body)

    def header(length_words):
        return (struct.pack(">7i", 9994, 0, 0, 0, 0, 0, length_words) + struct.pack("<2i", 1000, 13)
                + struct.pack("<4d", xmin, ymin, xmax, ymax) + struct.pack("<4d", zmin, zmax, 0.0, 0.0))
    shp_body, shx_body, off = b"", b"", 50
    for i, rec in enumerate(shp_recs, 1):
        shp_body += struct.pack(">2i", i, len(rec) // 2) + rec
        shx_body += struct.pack(">2i", off, len(rec) // 2)
        off += 4 + len(rec) // 2
    shp = header(50 + len(shp_body) // 2) + shp_body
    shx = header(50 + len(shx_body) // 2) + shx_body
    # DBF: ELEV N(12,2), TYPE C(12), UNITS C(6)
    fields = [("ELEV", "N", 12, 2), ("TYPE", "C", 12, 0), ("UNITS", "C", 6, 0)]
    rec_len = 1 + sum(f[2] for f in fields)
    now = datetime.now()
    dbf = struct.pack("<4BIHH20x", 3, now.year - 1900, now.month, now.day, len(lines), 32 + 32 * len(fields) + 1, rec_len)
    for name, typ, ln, dec in fields:
        dbf += struct.pack("<11sc4xBB14x", name.encode(), typ.encode(), ln, dec)
    dbf += b"\r"
    for elev, _, is_index, _ in lines:
        dbf += b" " + f"{elev:12.2f}".encode() + ("Index" if is_index else "Intermediate").ljust(12).encode() \
               + z_unit.ljust(6).encode()
    dbf += b"\x1a"
    return {"shp": shp, "shx": shx, "dbf": dbf, "prj": wkt.encode(), "cpg": b"UTF-8"}


CONTOUR_STYLES = ('<Style id="major"><LineStyle><color>ff1f5fa6</color><width>2.2</width></LineStyle></Style>'
                  '<Style id="minor"><LineStyle><color>b35f8fc8</color><width>1</width></LineStyle></Style>'
                  '<Style id="lab"><IconStyle><scale>0</scale></IconStyle><LabelStyle><scale>0.8</scale></LabelStyle></Style>')


def contour_folders(lines, proj, z_unit, max_vertices=400000, style_prefix=""):
    """KML folders (index contours, intermediate contours, labels) in lon/lat. Used by the contour
    KMZ and by the master site KMZ."""
    total = sum(len(l[1]) for l in lines)
    stride = max(1, int(math.ceil(total / max_vertices)))
    out, labels = [], []
    for folder, want in (("Index contours", True), ("Intermediate contours", False)):
        out.append(f"<Folder><name>{folder}</name>")
        for elev, pts, is_index, _ in lines:
            if is_index != want:
                continue
            p = pts[::stride] if len(pts) > 2 * stride else pts
            if len(p) < 2:
                continue
            lon, lat = proj.inv(p[:, 0], p[:, 1])
            coords = " ".join(f"{a:.7f},{b:.7f},0" for a, b in zip(lon, lat))
            out.append(f'<Placemark><name>{elev:g} {z_unit}</name><styleUrl>#{style_prefix}{"major" if want else "minor"}</styleUrl>'
                       f'<ExtendedData><Data name="Elevation ({z_unit}, NAVD88)"><value>{elev:g}</value></Data></ExtendedData>'
                       f'<LineString><tessellate>1</tessellate><coordinates>{coords}</coordinates></LineString></Placemark>')
            if want:
                m = len(lon) // 2
                labels.append(f'<Placemark><name>{elev:g}</name><styleUrl>#{style_prefix}lab</styleUrl><Point><coordinates>'
                              f'{lon[m]:.7f},{lat[m]:.7f},0</coordinates></Point></Placemark>')
        out.append("</Folder>")
    out.append("<Folder><name>Elevation labels</name>" + "".join(labels) + "</Folder>")
    return "".join(out)


def write_kml(lines, proj, name, z_unit, max_vertices=400000):
    esc = html.escape
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
           f"<name>{esc(name)} - contours ({z_unit})</name>", CONTOUR_STYLES,
           contour_folders(lines, proj, z_unit, max_vertices), "</Document></kml>"]
    return "\n".join(out).encode("utf-8")


def kmz_layers(dem, z_units, slope, inside, lines, proj, z_unit, interval, max_px=2048):
    """Terrain shading and slope images (with their four corners in lon/lat) plus contour folders,
    for the master site KMZ."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import cm, colors

    zz, bm = dem["z_m"], dem["buffered"]
    step = max(1, int(math.ceil(max(zz.shape) / max_px)))
    z = zz[::step, ::step]
    zu = z_units[::step, ::step]
    ok = bm[::step, ::step] & ~np.isnan(z)
    px_m = dem["px"] * step * proj.unit_m
    fill = np.where(np.isnan(z), np.nanmean(z) if np.isfinite(np.nanmean(z)) else 0.0, z)
    gy, gx = np.gradient(fill, px_m)
    slope_r = np.arctan(np.hypot(gx, gy) * 2)
    aspect = np.arctan2(-gx, gy)
    az, alt = math.radians(315), math.radians(45)
    hs = np.clip(np.sin(alt) * np.cos(slope_r) + np.cos(alt) * np.sin(slope_r) * np.cos(az - aspect), 0, 1)
    lo, hi = (np.nanpercentile(zu[ok], 1), np.nanpercentile(zu[ok], 99)) if ok.any() else (0, 1)
    rgb = cm.terrain(colors.Normalize(lo, hi if hi > lo else lo + 1)(np.where(ok, zu, lo)))[..., :3]
    rgba = np.zeros(z.shape + (4,), float)
    rgba[..., :3] = np.clip(rgb * (0.45 + 0.55 * hs[..., None]), 0, 1)
    rgba[..., 3] = np.where(ok, 0.85, 0.0)
    tb = io.BytesIO()
    plt.imsave(tb, rgba, format="png")
    sl = slope[::step, ::step]
    ins = inside[::step, ::step] & ~np.isnan(sl)
    cls = [(2, "#1A7F4B"), (5, "#8BC34A"), (10, "#F2C200"), (15, "#F28C28"), (1e9, "#C1121F")]
    srgba = np.zeros(sl.shape + (4,), float)
    prev = -1
    for lim, col in cls:
        m = ins & (sl > prev) & (sl <= lim) if prev >= 0 else ins & (sl <= lim)
        srgba[m] = colors.to_rgba(col, 0.72)
        prev = lim
    sb = io.BytesIO()
    plt.imsave(sb, srgba, format="png")
    xmin, ymin, xmax, ymax = dem["bbox"]
    lon, lat = proj.inv(np.array([xmin, xmax, xmax, xmin], float), np.array([ymin, ymin, ymax, ymax], float))
    quad = [(float(a), float(b)) for a, b in zip(np.atleast_1d(lon), np.atleast_1d(lat))]
    return {"terrain_png": tb.getvalue(), "slope_png": sb.getvalue(), "quad": quad,
            "contours": contour_folders(lines, proj, z_unit, max_vertices=150000, style_prefix="topo_"),
            "z_unit": z_unit, "interval": interval, "zmin": float(lo), "zmax": float(hi), "crs": proj.label}


def preview_png(dem, z_units, slope, inside, lines, z_unit, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    from matplotlib.colors import ListedColormap, BoundaryNorm
    xmin, ymin, xmax, ymax = dem["bbox"]
    ext = (xmin, xmax, ymin, ymax)
    zz = dem["z_m"]
    gy, gx = np.gradient(np.where(np.isnan(zz), np.nanmean(zz), zz), dem["px"] * 1.0)
    az, alt = math.radians(315), math.radians(45)
    hs = np.sin(alt) * np.cos(np.arctan(np.hypot(gx, gy) * 2)) + np.cos(alt) * np.sin(np.arctan(np.hypot(gx, gy) * 2)) * \
        np.cos(az - np.arctan2(-gx, gy))
    fig, axes = plt.subplots(1, 2, figsize=(12, 6), dpi=140)
    ax = axes[0]
    ax.imshow(hs, cmap="gray", extent=ext, alpha=0.55)
    ax.imshow(z_units, cmap="terrain", extent=ext, alpha=0.45)
    minor = [l[1] for l in lines if not l[2]]
    major = [l[1] for l in lines if l[2]]
    ax.add_collection(LineCollection(minor, colors="#8B5A2B", linewidths=0.35, alpha=0.8))
    ax.add_collection(LineCollection(major, colors="#5C3317", linewidths=1.0))
    ax.plot(dem["site_xy"][:, 0], dem["site_xy"][:, 1], color=RED, lw=2)
    ax.set_title(title, fontsize=9, loc="left")
    ax2 = axes[1]
    cmap = ListedColormap(["#1A7F4B", "#8BC34A", "#F2C200", "#F28C28", "#C1121F"])
    norm = BoundaryNorm([0, 2, 5, 10, 15, 1000], cmap.N)
    ax2.imshow(np.where(inside, slope, np.nan), cmap=cmap, norm=norm, extent=ext)
    ax2.plot(dem["site_xy"][:, 0], dem["site_xy"][:, 1], color="#050714", lw=1.5)
    ax2.set_title("Slope inside the site: green <2%, light green 2-5%, yellow 5-10%, orange 10-15%, red >15%",
                  fontsize=8, loc="left")
    for a in axes:
        a.ticklabel_format(useOffset=False, style="plain")
        a.set_aspect("equal")
        a.tick_params(labelsize=6)
        a.set_xlim(xmin, xmax)
        a.set_ylim(ymin, ymax)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


# ============================================================
# PIPELINE
# ============================================================

def _cand_row(c, used=None):
    period = f"{c['start']} to {c['end']}" if c["start"] and c["end"] else (c["end"] or (str(c["year"]) if c["year"] else "unknown"))
    return {"Source": c["source"], "Project": c["project"], "Collected": period, "Year": c["year"], "QL": c["ql"] or "",
            "Resolution (m)": c["res_m"], "% of site covered": c["coverage"], "Vertical datum": c["vdatum"] or "",
            "Status": c["status"], "Used in contours (% of site)": used, "Link": (c["links"] or [""])[0], "Note": c["note"]}


def build_topography(site, epsg, z_unit="ft", interval=2.0, index_every=5, buffer_units=100.0, res_m=1.0, sigma_px=1.0,
                     safe="site", state_code=None, min_year=2023, progress=None):
    lat, lon = site["centroid"]
    proj = make_projector(epsg, lat, lon)
    dem = fetch_dem(site, proj, res_m, buffer_units, state_code, progress=progress)
    inside, buffered, cx, cy = dem["inside"], dem["buffered"], dem["cx"], dem["cy"]
    if progress:
        progress("Drawing contours and writing CAD / GIS files…")
    zf = 1.0 if z_unit == "m" else 1.0 / US_FT
    z_units = dem["z_m"] * zf
    zs = smooth(z_units, sigma_px)
    lines, levels = contour_lines(zs, cx, cy, buffered, interval, index_every, simplify=0.25 * dem["px"])
    px_m = dem["px"] * proj.unit_m
    # Slope from a DEM smoothed to ~3 m: raw 1 m lidar noise inflates slope on flat ground.
    slope, slope_rows = slope_stats(smooth(dem["z_m"], max(1.0, 1.5 / px_m)), px_m, inside)
    zin = z_units[inside & ~np.isnan(z_units)]
    total = max(int(inside.sum()), 1)
    cands = dem["cands"]
    used_pct = {e["index"]: e["used_pct"] for e in dem["log"]}
    fetch_notes = {e["index"]: e["note"] for e in dem["log"] if e["note"]}
    used = [(cands[i], pct) for i, pct in used_pct.items() if pct > 0]
    used.sort(key=lambda x: -x[1])
    fill_pct = round(100 * float((dem["src"][inside] == 9999).sum()) / total, 1)
    nodata_pct = round(100 * float(np.isnan(dem["z_m"][inside]).sum()) / total, 1)
    cover = {f"{c['source']} · {c['project']} ({c['year'] or '?'})": pct for c, pct in used}
    if fill_pct:
        cover["USGS 3DEP seamless mosaic (gap fill)"] = fill_pct
    newest_any = next((c for c in cands if c["year"]), None)
    newest_used = max(used, key=lambda x: (x[0]["sort"], x[1]))[0] if used else None
    newest_used_year = newest_used["year"] if newest_used else None
    warnings = []
    if not newest_used_year or newest_used_year < min_year:
        warnings.append(f"Newest public elevation used here: {newest_used_year or 'unknown year'} (target {min_year} or newer). "
                        "For current terrain, order a drone lidar flight or a topographic survey.")
    if newest_any and newest_used and newest_any["sort"] > newest_used["sort"]:
        warnings.append(f"Newer data exists but could not be used automatically: {newest_any['project']} "
                        f"({newest_any['source']}, {newest_any['year']}) — {fetch_notes.get(cands.index(newest_any), newest_any['status'])}."
                        + (f" Download: {newest_any['links'][0]}" if newest_any["links"] else ""))
    unit_xy = proj.unit_name
    label_h = max((dem["bbox"][2] - dem["bbox"][0]), (dem["bbox"][3] - dem["bbox"][1])) / 350
    name = f"{site['name']} DEM {newest_used_year or ''}".strip()
    files = {}
    files[f"{safe}_Contours.dxf"] = write_dxf(lines, proj, z_unit, dem["site_xy"], interval, label_h)
    xml, step = write_landxml(z_units, cx, cy, buffered, proj, z_unit, name)
    files[f"{safe}_Surface_LandXML.xml"] = xml
    shp = write_shapefile(lines, proj.wkt, z_unit)
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w", zipfile.ZIP_DEFLATED) as z:
        for ext, data in shp.items():
            z.writestr(f"{safe}_Contours.{ext}", data)
    files[f"{safe}_Contours_Shapefile.zip"] = zb.getvalue()
    kml = write_kml(lines, proj, site["name"], z_unit)
    files[f"{safe}_Contours.kml"] = kml
    kb = io.BytesIO()
    with zipfile.ZipFile(kb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", kml)
    files[f"{safe}_Contours.kmz"] = kb.getvalue()
    gb = io.BytesIO()
    with zipfile.ZipFile(gb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{safe}_DEM.asc", write_asc(z_units, dem, buffered))
        z.writestr(f"{safe}_DEM.prj", proj.wkt)
    files[f"{safe}_DEM_ASCII_Grid.zip"] = gb.getvalue()
    title = f"{site['name']} · {interval:g} {z_unit} contours · {proj.label}"
    png = preview_png(dem, z_units, slope, inside, lines, z_unit, title)
    files[f"{safe}_Contours_Preview.png"] = png
    src_lines = []
    for c, pct in used:
        idx = cands.index(c)
        src_lines.append(f" - {pct}% of site: {c['source']} | {c['project']} | collected "
                         f"{(c['start'] + ' to ' + c['end']) if c['start'] else (c['end'] or c['year'] or 'unknown')} | "
                         f"QL {c['ql'] or 'n/a'} | {c['res_m'] or '?'} m | vertical datum: {c['vdatum'] or 'not stated'}"
                         + (f", geoid {c['geoid']}" if c.get("geoid") else "")
                         + (f" | {fetch_notes[idx]}" if idx in fetch_notes else "")
                         + (f" | {c['links'][0]}" if c["links"] else ""))
    if fill_pct:
        src_lines.append(f" - {fill_pct}% of site: USGS 3DEP seamless mosaic (gap fill, NAVD88, best-available, may be older)")
    rejected = [f" - {cands[e['index']]['project']} ({cands[e['index']]['source']}): {e['note']}" for e in dem["log"]
                if e["used_pct"] == 0 and e["note"]]
    readme = (f"Sunstripe SELECT contour package - {site['name']}\n"
              f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}\n\n"
              f"Coordinate system: {proj.label} (EPSG {proj.epsg}), horizontal units {unit_xy}\n"
              f"Elevations: {'US survey feet' if z_unit == 'ft' else 'metres'}, NAVD88. Every source was checked against the "
              "USGS 3DEP reference: sources in feet were converted, sources offset by more than 3 m (another datum / geoid) "
              "were not used.\n"
              f"Contour interval {interval:g} {z_unit}, index every {interval * index_every:g} {z_unit}\n"
              f"DEM pixel {dem['px']:.2f} {unit_xy}; smoothing sigma {sigma_px} px before contouring\n\n"
              "Elevation sources used (newest collection first, older data only fills gaps):\n" + "\n".join(src_lines) + "\n"
              + ("\nSources not used:\n" + "\n".join(rejected) + "\n" if rejected else "")
              + ("\nWarnings:\n" + "\n".join(" - " + w for w in warnings) + "\n" if warnings else "")
              + "\nAll datasets found over the site (newest first):\n"
              + "\n".join(f" - {c['year'] or '?'} | {c['source']} | {c['project']} | {c['status']}" for c in cands[:40]) + "\n\n"
              "Civil 3D:\n"
              " - LandXML: Insert > LandXML, pick the .xml -> TIN surface with elevations.\n"
              " - DXF: open or INSERT; contours are 2D polylines at their elevation on C-TOPO-MAJR / C-TOPO-MINR.\n"
              "   Create a surface and use Definition > Contours > Add, or save the DXF as DWG.\n"
              " - DEM: Surface Definition > DEM Files > Add, pick the .asc (set the coordinate system above).\n"
              "Screening data from public lidar, not a boundary or topographic survey.\n")
    files[f"{safe}_README.txt"] = readme.encode()
    allb = io.BytesIO()
    with zipfile.ZipFile(allb, "w", zipfile.ZIP_DEFLATED) as z:
        for fn, data in files.items():
            z.writestr(fn, data)
    files[f"{safe}_Contour_Package.zip"] = allb.getvalue()
    table = [_cand_row(c, used_pct.get(i)) for i, c in enumerate(cands)]
    try:
        kmz = kmz_layers(dem, z_units, slope, inside, lines, proj, z_unit, interval)
        kmz["geom"] = site["geometry"]
        kmz["source"] = (f"{newest_used['source']} · {newest_used['project']} ({newest_used_year})" if newest_used
                         else "USGS 3DEP seamless mosaic")
    except Exception as exc:
        kmz = {"error": str(exc)[:200]}
    return {"files": files, "png": png, "proj_label": proj.label, "epsg": proj.epsg, "unit_xy": unit_xy, "z_unit": z_unit,
            "interval": interval, "index_every": index_every, "n_lines": len(lines), "n_levels": len(levels),
            "zmin": float(np.nanmin(zin)) if zin.size else None, "zmax": float(np.nanmax(zin)) if zin.size else None,
            "zmean": float(np.nanmean(zin)) if zin.size else None, "slope_rows": slope_rows,
            "mean_slope": float(np.nanmean(slope[inside])) if inside.any() else None,
            "coverage": cover, "nodata_pct": nodata_pct, "px": dem["px"], "notes": dem["notes"] + rejected,
            "landxml_step": step, "table": table, "status": dem["status"], "warnings": warnings, "min_year": min_year,
            "newest_used": _cand_row(newest_used) if newest_used else None, "newest_used_year": newest_used_year,
            "newest_any": _cand_row(newest_any) if newest_any else None, "kmz": kmz}


def report_section(t):
    nu = t.get("newest_used") or {}
    paras = [
        "Topography from the newest public bare-earth elevation over the site (USGS 3DEP 1 m DEM tiles, NOAA Digital Coast "
        "and state programmes, stacked newest collection first). "
        + (f"Newest data used: {nu.get('Project')} ({nu.get('Source')}, collected {nu.get('Collected')}, QL "
           f"{nu.get('QL') or 'n/a'}, {nu.get('Resolution (m)') or '?'} m). " if nu else "")
        + "Coverage by source: " + "; ".join(f"{k} {v}%" for k, v in t["coverage"].items()) + ".",
        f"Elevation on site {t['zmin']:,.1f} to {t['zmax']:,.1f} {t['z_unit']} (relief {t['zmax'] - t['zmin']:,.1f} {t['z_unit']}); "
        f"mean slope {t['mean_slope']:.1f}%. Contours every {t['interval']:g} {t['z_unit']} (index every "
        f"{t['interval'] * t['index_every']:g}) in {t['proj_label']} (EPSG {t['epsg']}), elevations NAVD88.",
    ] + t["warnings"] + [
        "Files: DXF (polylines at elevation), LandXML TIN surface, PolyLineZ shapefile, KML/KMZ and an ASCII DEM grid. "
        "Public lidar is a screening source, not a topographic survey.",
    ]
    tables = [{"title": "Slope distribution inside the site", "sheet": "S - Slope", "columns": ["Slope class", "% of site"],
               "rows": [list(r) for r in t["slope_rows"]]}]
    cols = ["Source", "Project", "Collected", "QL", "Resolution (m)", "% of site covered", "Used in contours (% of site)", "Status"]
    tables.append({"title": "Elevation datasets over the site (newest first)", "sheet": "S - Elevation Sources",
                   "columns": cols, "rows": [[r[c] for c in cols] for r in t["table"][:15]]})
    allcols = list(t["table"][0].keys()) if t["table"] else cols
    tables.append({"title": "Elevation datasets (all fields)", "sheet": "S - Elevation Sources (all)", "pdf": False,
                   "columns": allcols, "rows": [[r.get(c) for c in allcols] for r in t["table"]]})
    return {"title": "S - Topography & Contours", "paragraphs": paras, "tables": tables,
            "images": [{"png": t["png"], "height_in": 3.4}]}


# ============================================================
# STREAMLIT UI
# ============================================================

TEST_SITES = [("Brazos basin, TX (2025 TxGIO lidar area)", 30.98, -96.68, "TX"),
              ("Llano County, TX (Hill Country)", 30.75, -98.68, "TX"),
              ("Pike County, GA (outside Texas)", 33.12, -84.31, "GA")]


@_cache(ttl=7 * 24 * 3600, show_spinner=False, max_entries=3)
def _cached_build(geom_json, name, epsg, z_unit, interval, index_every, buffer_units, res_m, sigma, safe, state_code, min_year):
    site = sg.make_site(json.loads(geom_json), name)
    return build_topography(site, epsg, z_unit, interval, index_every, buffer_units, res_m, sigma, safe, state_code, min_year)


@_cache(ttl=7 * 24 * 3600, show_spinner=False)
def _cached_candidates(geom_json, state_code):
    import signal_elev_sources as es
    return es.find_candidates(sg.make_site(json.loads(geom_json)), state_code)


@_cache(ttl=24 * 3600, show_spinner=False)
def _cached_diagnose(lat, lon, state_code):
    import signal_elev_sources as es
    cands, status, by = es.diagnose(lat, lon, state_code)
    return [_cand_row(c) for c in cands], status, {k: _cand_row(v) for k, v in by.items()}


def _card(color, html_body):
    st.markdown(f'<div style="border:1px solid #E7E0DB;border-left:4px solid {color};border-radius:10px;padding:10px 14px;'
                f'background:#fff;color:#171923;margin:4px 0 10px;font-size:14px">{html_body}</div>', unsafe_allow_html=True)


def render_topography(site, dd=None):
    import pandas as pd

    import signal_exports as sx
    import signal_site_ui as ui

    st.markdown('<div class="section-title">Topography & contours (newest public lidar)</div>', unsafe_allow_html=True)
    lat, lon = site["centroid"]
    gj = json.dumps(site["geometry"], sort_keys=True)
    state_code = ((dd or {}).get("location") or {}).get("state_code") or ""
    min_year = st.number_input("Minimum collection year", 2000, datetime.now().year, 2023, 1, key="signal_topo_minyear",
                               help="Contours always use the newest data available; if it is older than this year you get a warning.")
    try:
        with st.spinner("Searching USGS 3DEP, NOAA Digital Coast and state lidar programmes for this site…"):
            cands, status = _cached_candidates(gj, state_code)
    except Exception as exc:
        cands, status = [], [("All sources", f"Search failed: {str(exc)[:120]}")]
    newest = next((c for c in cands if c["year"]), None)
    newest_dl = next((c for c in cands if c["year"] and c["fetch"]), None)
    if newest:
        ok = (newest["year"] or 0) >= min_year
        coll = (f"{newest['start']} – {newest['end']}" if newest["start"] else (newest["end"] or str(newest["year"])))
        _card("#1A7F4B" if ok else RED,
              f"<b>Newest elevation over this site:</b> {html.escape(newest['project'])} · {html.escape(newest['source'])} · "
              f"collected {html.escape(coll)}{' · ' + html.escape(str(newest['ql'])) if newest['ql'] else ''}"
              f"{' · ' + str(newest['res_m']) + ' m' if newest['res_m'] else ''}"
              + (f"<br><span style='font-size:12px;color:#6B6F76'>{html.escape(newest['status'])}</span>")
              + ("" if ok else f"<br><b style='color:{RED}'>Newest public elevation here: {newest['year']}. For current terrain, "
                               "order a drone lidar flight or topographic survey.</b>")
              + (f"<br><span style='font-size:12px;color:#8A5A00'>This dataset is listed but not downloadable automatically; "
                 f"the newest downloadable one is {html.escape(newest_dl['project'])} ({newest_dl['year']}).</span>"
                 if newest_dl and newest_dl is not newest and not newest["fetch"] else ""))
    else:
        _card(RED, "No dated lidar or DEM dataset was found over this site; the USGS seamless DEM will be used.")
    with st.expander(f"All elevation datasets over this site ({len(cands)}) and source status"):
        if cands:
            st.dataframe(pd.DataFrame([_cand_row(c) for c in cands]).drop(columns=["Used in contours (% of site)"]),
                         hide_index=True, use_container_width=True,
                         column_config={"Link": st.column_config.LinkColumn("Link", display_text="open"),
                                        "Year": st.column_config.NumberColumn(format="%d")})
        st.dataframe(pd.DataFrame(status, columns=["Source", "Status"]), hide_index=True, use_container_width=True)

    opts = crs_options(lat, lon)
    c = st.columns([2.2, 1, 1, 1])
    with c[0]:
        crs_label = st.selectbox("Coordinate system for CAD files", [o[0] for o in opts], key="signal_topo_crs",
                                 help="State Plane (US survey feet) is what most Civil 3D drawings use. Options need "
                                      "pyproj; UTM is always available.")
    epsg = dict(opts)[crs_label]
    with c[1]:
        z_unit = st.selectbox("Elevation units", ["ft", "m"], key="signal_topo_zunit",
                              format_func=lambda u: "US survey feet" if u == "ft" else "metres")
    with c[2]:
        ints = [0.5, 1, 2, 5, 10, 20] if z_unit == "ft" else [0.25, 0.5, 1, 2, 5]
        interval = st.selectbox("Contour interval", ints, index=2, key=f"signal_topo_int_{z_unit}",
                                format_func=lambda v: f"{v:g} {z_unit}")
    with c[3]:
        index_every = st.selectbox("Index contour every", [4, 5, 10], index=1, key="signal_topo_index",
                                   format_func=lambda v: f"{v} lines")
    d = st.columns([1, 1, 1, 1.2])
    xy_ft = "ftUS" in crs_label or "(ftUS)" in crs_label
    with d[0]:
        buf_opts = [0, 100, 250, 500, 1000] if xy_ft else [0, 30, 75, 150, 300]
        buffer_units = st.selectbox("Extend beyond boundary", buf_opts, index=1, key=f"signal_topo_buf_{xy_ft}",
                                    format_func=lambda v: f"{v} {'ft' if xy_ft else 'm'}")
    with d[1]:
        res_m = st.selectbox("DEM resolution", [1.0, 2.0, 3.0], key="signal_topo_res",
                             format_func=lambda v: f"{v:g} m" + (" (best)" if v == 1 else ""))
    with d[2]:
        sigma = st.selectbox("Smoothing", [0.0, 1.0, 2.0], index=1, key="signal_topo_smooth",
                             format_func=lambda v: {0.0: "None (raw lidar)", 1.0: "Light", 2.0: "Medium"}[v],
                             help="Light smoothing removes lidar noise so contours are clean to draft; slope uses the raw DEM.")
    with d[3]:
        st.write("")
        go_ = st.button("Generate contours", type="primary", key="signal_topo_run", use_container_width=True)

    key = (gj, epsg, z_unit, interval, index_every, buffer_units, res_m, sigma, int(min_year))
    if go_:
        try:
            with st.spinner("Reading the newest elevation for the site window and drawing contours… (30-120 s)"):
                t = _cached_build(gj, site["name"], epsg, z_unit, float(interval), int(index_every), float(buffer_units),
                                  float(res_m), float(sigma), sx.safe_name(site["name"]), state_code, int(min_year))
            st.session_state["signal_topo"] = {"key": key, "result": t}
            ui.set_extra_section("T", report_section(t))
        except Exception as exc:
            st.error(f"Contours could not be generated: {exc}")
    res = st.session_state.get("signal_topo")
    if res and res["key"][0] == gj:
        t = res["result"]
        if res["key"] != key:
            st.caption("Settings changed: press **Generate contours** to rebuild with them. Showing the last result.")
        for w in t["warnings"]:
            _card(RED, html.escape(w))
        for n in t["notes"]:
            st.caption(f"Note: {n}")
        k = st.columns(5)
        k[0].metric("Lowest on site", f"{t['zmin']:,.1f} {t['z_unit']}" if t["zmin"] is not None else "n/a")
        k[1].metric("Highest on site", f"{t['zmax']:,.1f} {t['z_unit']}" if t["zmax"] is not None else "n/a")
        k[2].metric("Relief", f"{t['zmax'] - t['zmin']:,.1f} {t['z_unit']}" if t["zmin"] is not None else "n/a")
        k[3].metric("Mean slope", f"{t['mean_slope']:.1f}%" if t["mean_slope"] is not None else "n/a")
        k[4].metric("Contour lines", f"{t['n_lines']:,}", f"{t['n_levels']} levels", delta_color="off")
        st.markdown("**Elevation used (newest first):** " + " · ".join(f"{k_} — {v}% of site" for k_, v in t["coverage"].items())
                    + (f" · no data on {t['nodata_pct']}%" if t["nodata_pct"] else ""))
        st.image(t["png"])
        if t["slope_rows"]:
            st.markdown("**Slope inside the site:** " + " · ".join(f"{lab}: {pct}%" for lab, pct in t["slope_rows"]))
        st.caption(f"Coordinates: {t['proj_label']} (EPSG {t['epsg']}, {t['unit_xy']}). Elevations NAVD88 in "
                   f"{'US survey feet' if t['z_unit'] == 'ft' else 'metres'}. DEM pixel {t['px']:.2f} {t['unit_xy']}"
                   + (f"; LandXML surface uses every {t['landxml_step']} pixel(s)." if t["landxml_step"] > 1 else "."))
        files = t["files"]
        order = [("_Contour_Package.zip", "Everything (zip)", "application/zip"),
                 ("_Contours.dxf", "DXF (Civil 3D / AutoCAD)", "application/dxf"),
                 ("_Surface_LandXML.xml", "LandXML surface", "application/xml"),
                 ("_Contours_Shapefile.zip", "Shapefile", "application/zip"),
                 ("_Contours.kmz", "KMZ", "application/vnd.google-earth.kmz"),
                 ("_Contours.kml", "KML", "application/vnd.google-earth.kml+xml"),
                 ("_DEM_ASCII_Grid.zip", "DEM grid (.asc)", "application/zip")]
        cols = st.columns(len(order))
        for col, (suffix, label, mime) in zip(cols, order):
            fn = next((f for f in files if f.endswith(suffix)), None)
            if fn:
                col.download_button(label, files[fn], file_name=fn, mime=mime, key=f"signal_topo_dl_{suffix}",
                                    use_container_width=True)
        st.caption("Civil 3D: **Insert > LandXML** for a ready TIN surface, or open the DXF (contours are polylines at their "
                   "elevation) and save as DWG. Public lidar is a screening source, not a topographic survey.")
    else:
        st.caption("Pick the coordinate system, units and interval, then **Generate contours**.")

    with st.expander("Source check: newest elevation year at three test sites"):
        st.caption("Runs the same search on three reference points (Texas Brazos basin, Texas Hill Country, Georgia) so you "
                   "can confirm every source is reachable from this server.")
        if st.button("Run source check", key="signal_topo_diag"):
            rows = []
            for label, la, lo, stc in TEST_SITES:
                try:
                    _, stat, by = _cached_diagnose(la, lo, stc)
                    newest_r = max(by.values(), key=lambda r: r["Year"] or 0) if by else None
                    rows.append({"Test site": label, "Newest year found": newest_r["Year"] if newest_r else None,
                                 "Newest dataset": f"{newest_r['Project']} ({newest_r['Source']})" if newest_r else "none",
                                 "Newest per source": "; ".join(f"{k}: {v['Year']}" for k, v in by.items()),
                                 "Source status": "; ".join(f"{a}: {b}" for a, b in stat)})
                except Exception as exc:
                    rows.append({"Test site": label, "Newest year found": None, "Newest dataset": f"failed: {exc}",
                                 "Newest per source": "", "Source status": ""})
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
