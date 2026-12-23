"""SIGNAL A - Alternatives & competitors around the active site (map-first, no tables).

Layers, all tied to the site chosen in S:
  * EIA-860M generators (operating, under construction, planned, retired) - passed in by app.py
  * USGS U.S. Large-Scale Solar PV Database (USPVDB) - real solar-farm footprints
  * USGS U.S. Wind Turbine Database (USWTDB) - wind projects / turbines
  * Interconnection-queue projects from the I tab (placed at their POI substation or county)
  * Substations from S / G, with POI saturation (generation nearby + MW queued at that POI)

Outputs: interactive map with time slider, competitor / POI / similar-project cards, a capacity
timeline chart, a 0-100 competition pressure score, a KML of competitors and an A report section.

Keep this file beside app.py.
"""

import html
import io
import json
import math
import re
from datetime import datetime

import numpy as np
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
TECH_COLORS = {"Solar": "#F2A900", "Wind": "#2F80ED", "BESS": "#8E44AD", "Solar + BESS": "#E8392D",
               "Other": "#7F8C8D", "Gas": "#5D6D7E"}
STATUSES = ["Operating", "Under construction", "Planned", "Queued", "Retired"]
STATUS_STYLE = {  # fill opacity, dash
    "Operating": (0.85, None), "Under construction": (0.45, None), "Planned": (0.15, None),
    "Queued": (0.05, "4 4"), "Retired": (0.05, "1 4"),
}
USPVDB = "https://energy.usgs.gov/arcgis/rest/services/uspvdb/uspvdbDyn/MapServer/0"
USPVDB_FALLBACKS = ["https://energy.usgs.gov/arcgis/rest/services/Hosted/uspvdbDyn/FeatureServer/0",
                    "https://energy.usgs.gov/arcgis/rest/services/Hosted/Map_WFL1/FeatureServer/2"]
USPVDB_API = "https://energy.usgs.gov/api/uspvdb/v1/projects"
USWTDB = "https://energy.usgs.gov/api/uswtdb/v1/turbines"
SIMILAR = {"Solar": {"Solar", "Solar + BESS"}, "Solar + BESS": {"Solar", "BESS", "Solar + BESS"},
           "Standalone BESS": {"BESS", "Solar + BESS"}, "Wind": {"Wind"},
           "Large load / data center": {"Solar", "Wind", "BESS", "Solar + BESS", "Other"}}


# ============================================================
# HELPERS
# ============================================================

def _hav(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 3958.8 * 2 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def _key(text):
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def _num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _clean_owner(name):
    n = str(name or "").strip()
    if not n or n.lower() in {"unknown", "not reported", "nan", "none"}:
        return "Not reported"
    return n


def status_group(status, sheet=""):
    s, sh = str(status or "").lower(), str(sheet or "").lower()
    if "cancel" in sh or "postpon" in sh or "cancel" in s:
        return "Canceled"
    if "retire" in sh or re.search(r"\(re\)|retired", s):
        return "Retired"
    if re.search(r"\((u|v|ts)\)|under construction|construction complete|\bconstruction\b", s):
        return "Under construction"
    if "planned" in sh or re.search(r"\((p|l|t|ot)\)|planned|regulatory|proposed|development|permitting", s):
        return "Planned"
    if re.search(r"\((op|sb|os|oa)\)|operat|standby|existing|online|commercial", s) or "operating" in sh:
        return "Operating"
    return "Operating" if not s or s in ("unknown", "not reported") else "Planned"


# ============================================================
# EIA PROJECTS
# ============================================================

def eia_projects(assets, lat0, lon0, radius_mi):
    """Plant-level projects within radius from a standardised asset table (one row per generator)."""
    if assets is None or assets.empty:
        return pd.DataFrame()
    df = assets.copy()
    df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
    df = df.dropna(subset=["latitude", "longitude"])
    if df.empty:
        return pd.DataFrame()
    df["dist"] = _hav(lat0, lon0, df["latitude"].values, df["longitude"].values)
    df = df[df["dist"] <= radius_mi].copy()
    if df.empty:
        return pd.DataFrame()
    sheet_col = next((c for c in df.columns if _key(c) == "eiaworkbooksheet"), None)
    df = df.reset_index(drop=True)
    sheets = df[sheet_col].fillna("").astype(str) if sheet_col else pd.Series("", index=df.index)
    df["sgroup"] = [status_group(s, sh) for s, sh in zip(df["status"], sheets)]
    df = df[df["sgroup"] != "Canceled"]
    # Year: operating year, else any planned-year column
    plan_col = next((c for c in df.columns if "planned" in _key(c) and "year" in _key(c)), None)
    year = pd.to_numeric(df.get("operating_year"), errors="coerce")
    if plan_col is not None:
        year = year.fillna(pd.to_numeric(df[plan_col], errors="coerce"))
    df["year"] = year
    ret_col = next((c for c in df.columns if "retire" in _key(c) and "year" in _key(c)), None)
    df["retire_year"] = pd.to_numeric(df[ret_col], errors="coerce") if ret_col else np.nan
    df["mw"] = pd.to_numeric(df["nameplate_capacity_mw"], errors="coerce").fillna(0)
    df["mwh"] = pd.to_numeric(df.get("energy_capacity_mwh"), errors="coerce").fillna(0)
    code = df["plant_code"].astype(object).where(df["plant_code"].notna(), None)
    df["pkey"] = [f"c{c}" if c not in (None, "", "nan") and not (isinstance(c, float) and math.isnan(c))
                  else f"n{_key(n)}{round(a, 3)}{round(b, 3)}"
                  for c, n, a, b in zip(code, df["plant_name"], df["latitude"], df["longitude"])]
    # The same generator can arrive twice (live EIA + a repository copy): keep one.
    gen = df["generator_id"].astype(object).where(df["generator_id"].notna(), "") if "generator_id" in df else ""
    df["gkey"] = df["pkey"] + "|" + pd.Series(gen, index=df.index).astype(str) + "|" + df["sgroup"]
    has_gen = pd.Series(gen, index=df.index).astype(str).str.strip() != ""
    df = pd.concat([df[has_gen].drop_duplicates("gkey"), df[~has_gen]])
    rank = {"Operating": 0, "Under construction": 1, "Planned": 2, "Retired": 3}
    rows = []
    for pkey, g in df.groupby("pkey"):
        techs = set(g["technology_display"])
        tech = "Solar + BESS" if {"Solar", "BESS"} <= techs else next(iter(sorted(techs - {"Other"}) or ["Other"]))
        # A plant can mix statuses (e.g. operating PV + planned battery): one record per status.
        for sgrp, gs in g.groupby("sgroup"):
            ts = set(gs["technology_display"])
            t = "Solar + BESS" if {"Solar", "BESS"} <= ts else next(iter(sorted(ts - {"Other"}) or ["Other"]))
            rows.append({
                "id": f"{pkey}-{sgrp}", "name": str(gs["plant_name"].iloc[0]), "tech": t, "plant_tech": tech,
                "status": sgrp, "mw": round(float(gs["mw"].sum()), 1), "mwh": round(float(gs["mwh"].sum()), 1),
                "owner": _clean_owner(gs["entity_name"].iloc[0]), "year": _num(gs["year"].min()),
                "retire_year": _num(gs["retire_year"].min()),
                "lat": float(gs["latitude"].iloc[0]), "lon": float(gs["longitude"].iloc[0]),
                "dist": round(float(gs["dist"].iloc[0]), 1), "county": str(gs["county"].iloc[0]),
                "state": str(gs["state"].iloc[0]), "source": str(gs["source_dataset"].iloc[0]) if "source_dataset" in gs else "EIA",
                "_rank": rank.get(sgrp, 9),
            })
    return pd.DataFrame(rows)


# ============================================================
# USGS SOLAR FOOTPRINTS + WIND TURBINES
# ============================================================

def _uspvdb_api_points(site, radius_mi):
    """USGS USPVDB REST API (points, no array outlines): used when the map services refuse access."""
    lat0, lon0 = site["centroid"]
    dlat = radius_mi / 69.0
    dlon = radius_mi / (69.0 * max(math.cos(math.radians(lat0)), 0.1))
    r = requests.get(USPVDB_API, params={"ylat": [f"gte.{lat0 - dlat}", f"lte.{lat0 + dlat}"],
                                         "xlong": [f"gte.{lon0 - dlon}", f"lte.{lon0 + dlon}"]},
                     headers=sg.HEADERS, timeout=40)
    r.raise_for_status()
    return [{"attributes": a, "geometry": {"kind": "point", "parts": []}} for a in (r.json() or [])]


def uspvdb_footprints(site, radius_mi):
    feats, errors = None, []
    for url in [USPVDB] + USPVDB_FALLBACKS:
        try:
            feats, _ = sg.query_layer(url, site["bbox"], radius_mi,
                                      out_fields="p_name,p_cap_ac,p_cap_dc,p_year,p_battery,p_agrivolt,p_area,p_axis,eia_id,ylat,xlong",
                                      max_records=2000, extra={"maxAllowableOffset": 0.0002})
            break
        except Exception as exc:
            errors.append(str(exc)[:100])
    if feats is None:
        try:
            feats = _uspvdb_api_points(site, radius_mi)
        except Exception as exc:
            errors.append(str(exc)[:100])
            raise RuntimeError("USGS USPVDB map service and API both failed: " + " | ".join(errors[-2:]))
    lat0, lon0 = site["centroid"]
    out = []
    for f in feats:
        a = f["attributes"]
        ylat, xlong = _num(a.get("ylat")), _num(a.get("xlong"))
        if ylat is None:
            continue
        d = float(_hav(lat0, lon0, ylat, xlong))
        if d > radius_mi:
            continue
        out.append({"name": a.get("p_name") or "Unnamed solar facility", "mw_ac": _num(a.get("p_cap_ac")),
                    "mw_dc": _num(a.get("p_cap_dc")), "year": _num(a.get("p_year")),
                    "battery": str(a.get("p_battery") or "").lower() in ("yes", "y", "true", "1"),
                    "agrivoltaic": a.get("p_agrivolt") or "", "acres": round((_num(a.get("p_area")) or 0) / 4046.86, 0),
                    "axis": a.get("p_axis") or "", "eia_id": a.get("eia_id"), "lat": ylat, "lon": xlong,
                    "dist": round(d, 1), "rings": f["geometry"]["parts"]})
    return out


def uswtdb_projects(site, radius_mi):
    lat0, lon0 = site["centroid"]
    dlat = radius_mi / 69.0
    dlon = radius_mi / (69.0 * max(math.cos(math.radians(lat0)), 0.1))
    r = requests.get(USWTDB, params={
        "and": f"(xlong.gte.{lon0 - dlon:.4f},xlong.lte.{lon0 + dlon:.4f},ylat.gte.{lat0 - dlat:.4f},ylat.lte.{lat0 + dlat:.4f})",
        "select": "p_name,p_year,p_cap,p_tnum,t_manu,t_model,t_cap,xlong,ylat"}, headers=sg.HEADERS, timeout=30)
    r.raise_for_status()
    t = pd.DataFrame(r.json())
    if t.empty:
        return []
    t["dist"] = _hav(lat0, lon0, t["ylat"].values, t["xlong"].values)
    t = t[t["dist"] <= radius_mi]
    out = []
    for name, g in t.groupby(t["p_name"].fillna("Unnamed wind project")):
        out.append({"name": name, "mw": _num(g["p_cap"].iloc[0]) or round(float(g["t_cap"].fillna(0).sum()) / 1000, 1),
                    "turbines": int(len(g)), "year": _num(g["p_year"].iloc[0]),
                    "model": f"{g['t_manu'].iloc[0] or ''} {g['t_model'].iloc[0] or ''}".strip(),
                    "lat": float(g["ylat"].mean()), "lon": float(g["xlong"].mean()), "dist": round(float(g["dist"].min()), 1),
                    "points": list(zip(g["ylat"].round(5), g["xlong"].round(5)))[:400]})
    return out


# ============================================================
# QUEUE (from the I tab)
# ============================================================

def queued_projects(i_result, dd):
    """Active queued projects near the site, placed at their POI substation or county centroid."""
    if not i_result:
        return []
    an = i_result["analysis"]
    subs = {s["name"]: s for s in (dd.get("substations") or {}).get("items", [])}
    cents = {}
    for c in i_result.get("counties", []):
        pts = [p for ring in c.get("rings", []) for p in ring]
        if pts:
            cents[c["county"]] = (sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts))
    out = []
    c0 = (dd.get("site") or {}).get("centroid")
    active = an["active"]
    for i, (_, r) in enumerate(active.iterrows()):
        sub = subs.get(r.get("poi_match") or "")
        if sub:
            lat, lon, placed = sub["lat"], sub["lon"], f"at POI {sub['name']}"
        elif r.get("county_match") in cents:
            lat, lon = cents[r["county_match"]]
            placed = f"county centroid ({r['county_match']}) - exact location not published"
        else:
            continue
        ang = (i * 137.5) % 360  # spread stacked markers in a small spiral
        rad = 0.004 + 0.0012 * (i % 9)
        tech = str(r.get("technology") or "Other")
        t = "BESS" if "storage" in tech.lower() and "solar" not in tech.lower() else \
            "Solar + BESS" if "storage" in tech.lower() else \
            "Solar" if "solar" in tech.lower() else "Wind" if "wind" in tech.lower() else "Other"
        cod = pd.to_datetime(r.get("cod"), errors="coerce")
        out.append({"id": f"q{r.get('queue_id')}", "name": str(r.get("project") or r.get("queue_id") or "Queued project"),
                    "tech": t, "status": "Queued", "mw": _num(r.get("mw")) or 0, "mwh": 0,
                    "owner": _clean_owner(r.get("developer")), "year": float(cod.year) if pd.notna(cod) else None,
                    "lat": lat + rad * math.cos(math.radians(ang)), "lon": lon + rad * math.sin(math.radians(ang)),
                    "dist": round(float(_hav(c0[0], c0[1], lat, lon)), 1) if c0 else r.get("county_dist"),
                    "poi": str(r.get("poi") or ""), "queue_id": str(r.get("queue_id") or ""), "placed": placed,
                    "county": str(r.get("county") or ""), "state": str(r.get("state") or ""),
                    "source": str(r.get("source") or "Interconnection queue")})
    return out


# ============================================================
# ANALYSIS
# ============================================================

def poi_saturation(subs, projects, i_result, radius_gen=2.0):
    """Per nearby substation: generation within radius_gen miles + MW queued at that POI."""
    by_poi = {p["substation"]: p for p in ((i_result or {}).get("analysis") or {}).get("by_poi", [])}
    out = []
    ops = projects[projects["status"].isin(["Operating", "Under construction"])] if not projects.empty else projects
    for s in subs[:30]:
        kv = s.get("max_kv") or 0
        if kv and kv < 60:
            continue
        gen = 0.0
        names = []
        if not ops.empty:
            d = _hav(s["lat"], s["lon"], ops["lat"].values, ops["lon"].values)
            near = ops[d <= radius_gen]
            gen = float(near["mw"].sum())
            names = near.sort_values("mw", ascending=False)["name"].head(3).tolist()
        q = by_poi.get(s["name"], {})
        qmw = float(q.get("active_mw") or 0)
        load = gen + qmw
        level = "Likely crowded" if load >= 500 or q.get("active_n", 0) >= 5 else \
            "Some competition" if load >= 150 or q.get("active_n", 0) >= 2 else "Open on paper"
        out.append({"name": s["name"], "kv": kv or None, "dist": s["distance_mi"], "lat": s["lat"], "lon": s["lon"],
                    "gen_mw": round(gen, 0), "gen_names": names, "queued_mw": round(qmw, 0),
                    "queued_n": int(q.get("active_n", 0)), "level": level, "queue_known": bool(i_result)})
    out.sort(key=lambda r: r["dist"])
    return out[:8]


def competitors(projects, limit=6):
    if projects.empty:
        return []
    p = projects[(projects["owner"] != "Not reported") & (projects["status"] != "Retired")]
    out = []
    for owner, g in p.groupby("owner"):
        out.append({"owner": owner, "mw": round(float(g["mw"].sum()), 0), "n": int(len(g)),
                    "techs": ", ".join(sorted(set(g["tech"]))), "nearest": float(g["dist"].min()) if g["dist"].notna().any() else None,
                    "nearest_name": g.sort_values("dist").iloc[0]["name"],
                    "statuses": ", ".join(s for s in STATUSES if s in set(g["status"])),
                    "pipeline_mw": round(float(g[g["status"].isin(["Planned", "Under construction", "Queued"])]["mw"].sum()), 0)})
    out.sort(key=lambda r: -r["mw"])
    return out[:limit]


def similar_projects(projects, my_tech, limit=6):
    if projects.empty:
        return []
    want = SIMILAR.get(my_tech, {my_tech})
    p = projects[projects["tech"].isin(want) & (projects["status"] != "Retired")].sort_values("dist", na_position="last")
    return p.head(limit).to_dict("records")


def competition_score(projects, i_result, sat, similar_n):
    parts = []
    def mw(status, radius):
        if projects.empty:
            return 0.0
        p = projects[projects["status"].isin(status) & (projects["dist"].fillna(999) <= radius)]
        return float(p["mw"].sum())
    op10 = mw(["Operating"], 10)
    pipe25 = mw(["Under construction", "Planned"], 25)
    q = float((((i_result or {}).get("analysis") or {}).get("metrics") or {}).get("active_mw") or 0)
    poi_q = max([s["queued_mw"] for s in sat[:3]] or [0])
    comps = [
        (f"Operating generation within 10 mi: {op10:,.0f} MW", min(25, op10 / 40)),
        (f"Under construction + planned within 25 mi (EIA): {pipe25:,.0f} MW", min(20, pipe25 / 50)),
        (f"Active queue in nearby counties: {q:,.0f} MW" if i_result else "Queue not loaded (run I) - 0", min(25, q / 80)),
        (f"Most-queued POI among the 3 nearest substations: {poi_q:,.0f} MW", min(15, poi_q / 30)),
        (f"Similar projects (same technology) within 25 mi: {similar_n}", min(15, 3 * similar_n)),
    ]
    score = round(sum(v for _, v in comps))
    label = "High" if score > 65 else "Moderate" if score >= 35 else "Low"
    return {"score": score, "label": label, "parts": [(t, round(v, 1)) for t, v in comps]}


def timeline(projects):
    """MW coming online by year and technology (operating + pipeline)."""
    if projects.empty:
        return pd.DataFrame()
    p = projects[projects["year"].notna() & (projects["status"] != "Retired")]
    return p.groupby(["year", "tech", "status"])["mw"].sum().reset_index()


# ============================================================
# EXPORTS
# ============================================================

def build_kml(site, projects, solar_fp, wind):
    def esc(t):
        return html.escape(str(t if t is not None else ""))
    colors = {"Solar": "ff00a9f2", "Wind": "ffed802f", "BESS": "ffad448e", "Solar + BESS": "ff2d39e8", "Other": "ff8d8c7f"}
    out = ['<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
           f"<name>{esc(site['name'])} - competitors</name>"]
    for t, c in colors.items():
        out.append(f'<Style id="{_key(t)}"><IconStyle><color>{c}</color><scale>1.0</scale></IconStyle></Style>')
    out.append('<Style id="fp"><LineStyle><color>ff00a9f2</color><width>2</width></LineStyle><PolyStyle><color>4000a9f2</color></PolyStyle></Style>')
    out.append('<Style id="site"><LineStyle><color>ff2d39e8</color><width>3</width></LineStyle><PolyStyle><color>402d39e8</color></PolyStyle></Style>')
    out.append("<Folder><name>Site</name>")
    for ring in sg.polygon_rings(site["geometry"])[:1]:
        coords = " ".join(f"{x},{y},0" for x, y in ring)
        out.append(f'<Placemark><name>{esc(site["name"])}</name><styleUrl>#site</styleUrl><Polygon><outerBoundaryIs>'
                   f'<LinearRing><coordinates>{coords}</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>')
    out.append("</Folder>")
    for status in STATUSES:
        sub = projects[projects["status"] == status] if not projects.empty else projects
        if sub.empty:
            continue
        out.append(f"<Folder><name>{status}</name>")
        for _, p in sub.iterrows():
            desc = f"{p['tech']} · {p['mw']:,.1f} MW · {p['owner']} · {status}" + (f" · {int(p['year'])}" if pd.notna(p.get("year")) else "")
            out.append(f'<Placemark><name>{esc(p["name"])}</name><description>{esc(desc)}</description>'
                       f'<styleUrl>#{_key(p["tech"])}</styleUrl><Point><coordinates>{p["lon"]},{p["lat"]},0</coordinates></Point></Placemark>')
        out.append("</Folder>")
    if solar_fp:
        out.append("<Folder><name>Solar footprints (USGS USPVDB)</name>")
        for f in solar_fp:
            for ring in f["rings"][:3]:
                coords = " ".join(f"{x},{y},0" for x, y in ring)
                out.append(f'<Placemark><name>{esc(f["name"])}</name><description>{esc(f.get("mw_ac"))} MWac</description>'
                           f'<styleUrl>#fp</styleUrl><Polygon><outerBoundaryIs><LinearRing><coordinates>{coords}</coordinates>'
                           f'</LinearRing></outerBoundaryIs></Polygon></Placemark>')
        out.append("</Folder>")
    if wind:
        out.append("<Folder><name>Wind projects (USGS USWTDB)</name>")
        for w in wind:
            out.append(f'<Placemark><name>{esc(w["name"])}</name><description>{esc(w["turbines"])} turbines, {esc(w["mw"])} MW</description>'
                       f'<styleUrl>#wind</styleUrl><Point><coordinates>{w["lon"]},{w["lat"]},0</coordinates></Point></Placemark>')
        out.append("</Folder>")
    out.append("</Document></kml>")
    return "\n".join(out).encode("utf-8")


def map_png(site, projects, solar_fp, radius):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    lat0, lon0 = site["centroid"]
    k = math.cos(math.radians(lat0))
    fig, ax = plt.subplots(figsize=(7.5, 5.2), dpi=150)
    for r in (10, 25):
        if r <= radius:
            t = np.linspace(0, 2 * np.pi, 200)
            ax.plot(lon0 + r / 69 / k * np.cos(t), lat0 + r / 69 * np.sin(t), color="#B9B2AC", lw=0.8, ls="--")
            ax.text(lon0, lat0 + r / 69, f"{r} mi", fontsize=7, color="#8A8F98", ha="center", va="bottom")
    for f in solar_fp:
        for ring in f["rings"][:2]:
            xs, ys = zip(*ring)
            ax.fill(xs, ys, color=TECH_COLORS["Solar"], alpha=0.35, lw=0)
    for ring in sg.polygon_rings(site["geometry"]):
        xs, ys = zip(*ring)
        ax.fill(xs, ys, color=RED, alpha=0.5, lw=1.5, ec=RED)
    projects = projects[projects["status"] != "Retired"] if not projects.empty else projects
    if not projects.empty:
        for tech, g in projects.groupby("tech"):
            filled = g["status"] == "Operating"
            size = 12 + np.sqrt(g["mw"].clip(lower=1)) * 6
            ax.scatter(g.loc[filled, "lon"], g.loc[filled, "lat"], s=size[filled], c=TECH_COLORS.get(tech, "#777"),
                       alpha=0.85, edgecolors="white", lw=0.5, label=f"{tech} (operating)")
            if (~filled).any():
                ax.scatter(g.loc[~filled, "lon"], g.loc[~filled, "lat"], s=size[~filled], facecolors="none",
                           edgecolors=TECH_COLORS.get(tech, "#777"), lw=1.2, label=f"{tech} (pipeline)")
    span = min(radius, 25) / 69
    ax.set_xlim(lon0 - span / k * 1.1, lon0 + span / k * 1.1)
    ax.set_ylim(lat0 - span * 1.1, lat0 + span * 1.1)
    ax.set_aspect(1 / k)
    ax.tick_params(labelsize=6)
    ax.legend(fontsize=6, loc="lower left", frameon=True, ncol=2)
    ax.set_title("Competitors around the site (filled = operating, hollow = planned / queued)", fontsize=9, loc="left")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


def report_section(res):
    sc = res["score"]
    P = res["projects"]
    def mw_in(statuses, r):
        if P.empty:
            return 0
        return float(P[P["status"].isin(statuses) & (P["dist"].fillna(999) <= r)]["mw"].sum())
    paras = [
        f"Competition pressure: {sc['score']}/100 ({sc['label']}). Within {res['radius']} miles: "
        f"{mw_in(['Operating'], res['radius']):,.0f} MW operating, "
        f"{mw_in(['Under construction', 'Planned'], res['radius']):,.0f} MW under construction or planned (EIA-860M) and "
        f"{mw_in(['Queued'], 999):,.0f} MW active in the interconnection queue nearby"
        + ("" if res["queue_loaded"] else " (queue not loaded - run the I tab)") + ".",
        "Score parts: " + "; ".join(f"{t} ({v:+g})" for t, v in sc["parts"]) + ".",
        f"Largest owners / developers nearby: " + ", ".join(f"{c['owner']} ({c['mw']:,.0f} MW)" for c in res["competitors"][:5])
        + "." if res["competitors"] else "No owners reported nearby.",
        f"{len(res['solar_fp'])} solar-farm footprints (USGS USPVDB) and {len(res['wind'])} wind projects (USGS USWTDB) are within the radius.",
        "Sources: EIA-860M monthly generator inventory; USGS USPVDB and USWTDB; interconnection queue from the I tab. "
        "Queued projects are placed at their POI substation or county because ISOs do not publish project locations.",
    ]
    tables = [
        {"title": "Main competitors nearby", "sheet": "A - Competitors",
         "columns": ["Owner / developer", "MW", "Projects", "Technologies", "Status", "Pipeline MW", "Nearest (mi)", "Nearest project"],
         "rows": [[c["owner"], c["mw"], c["n"], c["techs"], c["statuses"], c["pipeline_mw"], c["nearest"], c["nearest_name"]]
                  for c in res["competitors"]]},
        {"title": "POI saturation (nearest substations)", "sheet": "A - POI Saturation",
         "columns": ["Substation", "kV", "Distance (mi)", "Generation within 2 mi (MW)", "Queued at POI (MW)", "Queued projects", "Read"],
         "rows": [[s["name"], s["kv"], s["dist"], s["gen_mw"], s["queued_mw"] if s["queue_known"] else "Run I",
                   s["queued_n"] if s["queue_known"] else "", s["level"]] for s in res["saturation"]]},
        {"title": f"Similar projects ({res['my_tech']})", "sheet": "A - Similar Projects",
         "columns": ["Project", "Technology", "Status", "MW", "MWh", "Owner", "Year", "Distance (mi)"],
         "rows": [[p["name"], p["tech"], p["status"], p["mw"], p.get("mwh") or "", p["owner"],
                   int(p["year"]) if p.get("year") and not pd.isna(p["year"]) else "", p.get("dist")] for p in res["similar"]]},
        {"title": "All projects in radius", "sheet": "A - All Projects", "pdf": False,
         "columns": ["Project", "Technology", "Status", "MW", "MWh", "Owner", "Year", "Distance (mi)", "Latitude", "Longitude", "Source"],
         "rows": [[p["name"], p["tech"], p["status"], p["mw"], p.get("mwh"), p["owner"],
                   int(p["year"]) if pd.notna(p.get("year")) else "", p.get("dist"), round(p["lat"], 5), round(p["lon"], 5), p.get("source", "")]
                  for p in P.to_dict("records")] if not P.empty else []},
    ]
    images = []
    try:
        images.append({"png": map_png(res["site"], P, res["solar_fp"], res["radius"]), "height_in": 4.4})
    except Exception:
        pass
    return {"title": "A - Alternatives & Competitors", "paragraphs": paras, "tables": tables, "images": images}


# ============================================================
# STREAMLIT UI
# ============================================================

@_cache(ttl=24 * 3600, show_spinner=False)
def _cached_uspvdb(geom_json, bbox, centroid, radius):
    return uspvdb_footprints({"geometry": json.loads(geom_json), "bbox": tuple(bbox), "centroid": tuple(centroid)}, radius)


@_cache(ttl=24 * 3600, show_spinner=False)
def _cached_uswtdb(centroid, radius):
    return uswtdb_projects({"centroid": tuple(centroid)}, radius)


def _popup(rows):
    body = "".join(f'<tr><td style="color:#6B6F76;padding-right:8px">{html.escape(str(k))}</td>'
                   f'<td style="font-weight:600">{html.escape(str(v))}</td></tr>' for k, v in rows if v not in (None, "", "nan"))
    return f'<table style="font:12px Arial;color:#171923">{body}</table>'


def _map(site, projects, solar_fp, wind, sat, radius, my_set):
    import folium
    from folium.plugins import Fullscreen
    lat0, lon0 = site["centroid"]
    m = folium.Map(location=[lat0, lon0], zoom_start=11 if radius <= 10 else 10 if radius <= 25 else 9,
                   tiles=sg.LIGHT_TILES, attr=sg.LIGHT_ATTR, control_scale=True, prefer_canvas=True)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                     attr="Esri World Imagery", name="Satellite").add_to(m)
    Fullscreen(position="topright").add_to(m)
    for r in (10, 25, 50):
        if r <= radius:
            folium.Circle([lat0, lon0], radius=r * 1609.34, color="#8A8F98", weight=1, fill=False, dash_array="5 6",
                          tooltip=f"{r} miles").add_to(m)
    folium.GeoJson({"type": "Feature", "geometry": site["geometry"], "properties": {}}, name="Your site",
                   style_function=lambda _: {"color": RED, "weight": 3, "fillColor": RED, "fillOpacity": 0.3},
                   tooltip=f"Your site · {site['name']}").add_to(m)
    if solar_fp:
        fg = folium.FeatureGroup(name="Solar-farm footprints (USGS)")
        for f in solar_fp:
            pop = _popup([("Solar facility", f["name"]), ("Capacity", f"{f['mw_ac'] or '?'} MWac / {f['mw_dc'] or '?'} MWdc"),
                          ("Online", int(f["year"]) if f["year"] else ""), ("Footprint", f"{f['acres']:,.0f} acres"),
                          ("Tracking", f["axis"]), ("Battery on site", "Yes" if f["battery"] else ""),
                          ("Distance", f"{f['dist']} mi")])
            for ring in f["rings"]:
                folium.Polygon([(y, x) for x, y in ring], color="#C98A00", weight=1, fill=True, fill_color=TECH_COLORS["Solar"],
                               fill_opacity=0.45, popup=folium.Popup(pop, max_width=320), tooltip=f["name"]).add_to(fg)
        fg.add_to(m)
    if wind:
        fg = folium.FeatureGroup(name="Wind turbines (USGS)")
        for w in wind:
            for (y, x) in w["points"]:
                folium.CircleMarker([y, x], radius=2, color=TECH_COLORS["Wind"], weight=0, fill=True, fill_opacity=0.7).add_to(fg)
            folium.Marker([w["lat"], w["lon"]], tooltip=f"{w['name']} · {w['turbines']} turbines · {w['mw']} MW",
                          icon=folium.DivIcon(html=f'<div style="font:11px Arial;color:{TECH_COLORS["Wind"]};font-weight:700;'
                                                   f'white-space:nowrap">&#9775; {html.escape(w["name"][:28])}</div>')).add_to(fg)
        fg.add_to(m)
    groups = {s: folium.FeatureGroup(name=f"{s} projects") for s in STATUSES}
    if not projects.empty:
        for _, p in projects.sort_values("mw", ascending=False).iterrows():
            op, dash = STATUS_STYLE.get(p["status"], (0.5, None))
            color = TECH_COLORS.get(p["tech"], "#777")
            similar = p["tech"] in my_set
            rows = [("Project", p["name"]), ("Technology", p["tech"]), ("Status", p["status"]),
                    ("Capacity", f"{p['mw']:,.1f} MW" + (f" / {p['mwh']:,.0f} MWh" if p.get("mwh") else "")),
                    ("Owner / developer", p["owner"]),
                    ("Online" if p["status"] == "Operating" else "Expected", int(p["year"]) if pd.notna(p.get("year")) else ""),
                    ("Distance", f"{p['dist']} mi" if pd.notna(p.get("dist")) else ""),
                    ("POI", p.get("poi", "")), ("Placed", p.get("placed", "")), ("Queue ID", p.get("queue_id", "")),
                    ("Source", p.get("source", ""))]
            folium.CircleMarker(
                [p["lat"], p["lon"]], radius=4 + min(16, math.sqrt(max(p["mw"], 1)) * 1.1),
                color=NAVY if similar else color, weight=2.2 if similar else 1.4, dash_array=dash,
                fill=True, fill_color=color, fill_opacity=op,
                popup=folium.Popup(_popup(rows), max_width=340),
                tooltip=f"{p['name']} · {p['tech']} · {p['mw']:,.0f} MW · {p['status']}").add_to(groups[p["status"]])
    for g in groups.values():
        g.add_to(m)
    if sat:
        fg = folium.FeatureGroup(name="POI saturation (substations)")
        for s in sat:
            color = {"Likely crowded": RED, "Some competition": "#E0A100"}.get(s["level"], "#1A7F4B")
            pop = _popup([("Substation", s["name"]), ("Voltage", f"{s['kv']:.0f} kV" if s["kv"] else "not recorded"),
                          ("Distance", f"{s['dist']} mi"), ("Generation within 2 mi", f"{s['gen_mw']:,.0f} MW"),
                          ("Queued at this POI", f"{s['queued_mw']:,.0f} MW ({s['queued_n']} projects)" if s["queue_known"] else "Run I tab"),
                          ("Read", s["level"])])
            folium.RegularPolygonMarker([s["lat"], s["lon"]], number_of_sides=4, rotation=45, radius=9, color="#FFFFFF",
                                        weight=1.5, fill=True, fill_color=color, fill_opacity=0.95,
                                        popup=folium.Popup(pop, max_width=320), tooltip=f"{s['name']} · {s['level']}").add_to(fg)
        fg.add_to(m)
    folium.LayerControl(collapsed=False).add_to(m)
    legend = "".join(f'<span style="color:{c}">&#9679;</span> {t}<br>' for t, c in TECH_COLORS.items() if t not in ("Gas",))
    m.get_root().html.add_child(folium.Element(
        '<div style="position:absolute;bottom:20px;left:10px;z-index:9999;background:#fff;border:1px solid #E7E0DB;'
        'border-radius:8px;padding:8px 10px;font:12px Arial;color:#171923;line-height:1.55"><b>Technology</b><br>' + legend +
        '<b>Status</b><br>filled = operating<br>light = under construction / planned<br>dashed = queued<br>'
        '<span style="color:#050714">&#9711;</span> dark ring = similar to your project<br>'
        f'<span style="color:{RED}">&#9670;</span> substation (POI read)</div>'))
    return m


def _card(title, lines, accent="#E7E0DB", badge=""):
    b = (f'<span style="float:right;font-size:11px;font-weight:800;color:{accent}">{html.escape(badge)}</span>' if badge else "")
    body = "".join(f'<div style="font-size:12px;color:#4A4F57;margin-top:2px">{l}</div>' for l in lines)
    return (f'<div style="border:1px solid #E7E0DB;border-top:3px solid {accent};border-radius:10px;padding:10px 12px;'
            f'background:#FFFFFF;color:#171923;height:100%;margin-bottom:10px">{b}'
            f'<div style="font-weight:800;font-size:14px;margin-bottom:4px">{html.escape(title)}</div>{body}</div>')


def _grid(cards, per_row=3):
    for i in range(0, len(cards), per_row):
        cols = st.columns(per_row)
        for c, h in zip(cols, cards[i:i + per_row]):
            c.markdown(h, unsafe_allow_html=True)


def render_signal_a(site, dd, assets=None, eia_loader=None, asset_source=""):
    import plotly.graph_objects as go
    from streamlit_folium import st_folium

    import signal_site_ui as ui

    st.markdown('<div class="section-title">Competitors and alternative projects around this site</div>', unsafe_allow_html=True)
    if not site:
        return
    lat0, lon0 = site["centroid"]
    my_tech = (dd or {}).get("technology") or "Solar"

    c1, c2, c3 = st.columns([1.1, 1.6, 1.6])
    with c1:
        radius = st.select_slider("Radius", [10, 25, 50], value=25, key="signal_a_radius", format_func=lambda v: f"{v} miles")
    with c2:
        techs = st.multiselect("Technology", ["Solar", "Solar + BESS", "BESS", "Wind", "Other"],
                               default=["Solar", "Solar + BESS", "BESS", "Wind"], key="signal_a_tech")
    with c3:
        statuses = st.multiselect("Status", STATUSES, default=STATUSES[:4], key="signal_a_status")

    # ---------- data ----------
    eia = assets if assets is not None else pd.DataFrame()
    src_note = asset_source
    if eia_loader is not None and "EIA" not in str(asset_source):
        try:
            with st.spinner("Loading the EIA-860M generator inventory (cached for a day)…"):
                live = eia_loader()
            eia = pd.concat([live, eia], ignore_index=True) if not eia.empty else live
            src_note = "EIA-860M monthly inventory" + (f" + {asset_source}" if asset_source and "No asset" not in asset_source else "")
        except Exception as exc:
            st.caption(f"EIA-860M could not be downloaded ({str(exc)[:120]}); using {asset_source or 'no project register'}.")
    projects = eia_projects(eia, lat0, lon0, radius)
    if not projects.empty:
        projects = projects.sort_values("_rank").drop_duplicates(
            subset=["name", "status", "tech"], keep="first").drop(columns=["_rank"], errors="ignore")

    solar_fp, wind, notes = [], [], []
    try:
        with st.spinner("Loading USGS solar footprints…"):
            solar_fp = _cached_uspvdb(json.dumps(site["geometry"]), list(site["bbox"]), list(site["centroid"]), radius)
    except Exception as exc:
        notes.append(f"USGS solar footprints unavailable: {str(exc)[:100]}")
    try:
        wind = _cached_uswtdb(list(site["centroid"]), radius)
    except Exception as exc:
        notes.append(f"USGS wind turbines unavailable: {str(exc)[:100]}")

    i_res = st.session_state.get("signal_i_result")
    i_res = i_res if i_res and i_res.get("site_geom") == site["geometry"] else None
    queued = pd.DataFrame(queued_projects(i_res, dd or {}))
    if not queued.empty:
        projects = pd.concat([projects, queued], ignore_index=True)
    if not i_res:
        st.info("Queued (not yet built) projects come from the **I** tab. Open I and load the queue for this site, "
                "then come back; they appear here as dashed markers at their POI substation or county.")

    # ---------- time slider ----------
    if not projects.empty and projects["year"].notna().any():
        yrs = projects["year"].dropna()
        y_min, y_max = int(max(1990, yrs.min())), int(max(yrs.max(), datetime.now().year))
        as_of = st.slider("Show the area as of year", y_min, y_max, y_max, key="signal_a_year",
                          help="Projects appear in the year they came online (or are expected to); retired plants disappear after retirement.")
    else:
        as_of = None

    view = projects.copy()
    if not view.empty:
        view = view[view["tech"].isin(techs) & view["status"].isin(statuses)]
        if as_of is not None:
            view = view[view["year"].isna() | (view["year"] <= as_of)]
            if "retire_year" in view.columns:
                view = view[~((view["status"] == "Retired") & (view["retire_year"].fillna(9999) > as_of))]
                view = view[~((view["status"] != "Retired") & (view["retire_year"].fillna(9999) <= as_of))]
    fp_view = [f for f in solar_fp if "Solar" in techs and (as_of is None or not f["year"] or f["year"] <= as_of)]
    wind_view = [w for w in wind if "Wind" in techs and (as_of is None or not w["year"] or w["year"] <= as_of)]

    subs = ((dd or {}).get("substations") or {}).get("items", [])
    sat = poi_saturation(subs, projects, i_res)
    my_set = SIMILAR.get(my_tech, {my_tech})
    sim = similar_projects(projects[projects["dist"].fillna(999) <= 25] if not projects.empty else projects, my_tech)
    score = competition_score(projects, i_res, sat, len(similar_projects(
        projects[projects["dist"].fillna(999) <= 25] if not projects.empty else projects, my_tech, 99)))
    comps = competitors(projects)

    # ---------- headline ----------
    color = RED if score["label"] == "High" else "#E0A100" if score["label"] == "Moderate" else "#1A7F4B"
    def mw(stat, r=radius):
        return 0 if projects.empty else float(projects[projects["status"].isin(stat) & (projects["dist"].fillna(0) <= r)]["mw"].sum())
    st.markdown(
        f'<div style="display:flex;gap:16px;align-items:center;border:1px solid #E7E0DB;border-radius:12px;padding:12px 18px;'
        f'background:#FFFDFA;margin:6px 0 10px;color:#171923"><div style="font-size:40px;font-weight:800;color:{color}">{score["score"]}</div>'
        f'<div><div style="font-size:11px;font-weight:800;letter-spacing:1.2px;color:{color}">COMPETITION PRESSURE · {score["label"].upper()}</div>'
        f'<div style="font-size:13px">Your project: <b>{html.escape(my_tech)}</b> · {radius}-mile view · '
        f'0 = open area, 100 = crowded</div></div></div>', unsafe_allow_html=True)
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Operating", f"{mw(['Operating']):,.0f} MW")
    k2.metric("Under construction", f"{mw(['Under construction']):,.0f} MW")
    k3.metric("Planned (EIA)", f"{mw(['Planned']):,.0f} MW")
    k4.metric("Queued nearby", f"{mw(['Queued'], 9999):,.0f} MW" if i_res else "Run I")
    k5.metric("Owners / developers", len({o for o in projects.get("owner", []) if o != "Not reported"}) if not projects.empty else 0)

    st_folium(_map(site, view, fp_view, wind_view, sat, radius, my_set), height=600, use_container_width=True,
              key=f"signal_a_map_{radius}", returned_objects=[])
    st.caption(f"Sources: {src_note or 'no EIA data'}; USGS USPVDB ({len(solar_fp)} footprints) and USWTDB ({len(wind)} wind projects)"
               + ("; interconnection queue from the I tab" if i_res else "") + ". Click any marker for details.")
    for n in notes:
        st.caption(f"Note: {n}")

    # ---------- cards ----------
    t1, t2, t3, t4, t5 = st.tabs(["Main competitors", "POI saturation", f"Similar to your {my_tech}", "Capacity over time",
                                  "How the score works"])
    with t1:
        if comps:
            _grid([_card(c["owner"], [f"<b>{c['mw']:,.0f} MW</b> across {c['n']} project(s) · {html.escape(c['techs'])}",
                                      f"Status: {html.escape(c['statuses'])}",
                                      f"Pipeline (planned / building / queued): {c['pipeline_mw']:,.0f} MW",
                                      f"Nearest: {html.escape(str(c['nearest_name']))}" + (f" · {c['nearest']:.1f} mi" if c["nearest"] is not None else "")],
                         accent=RED if i == 0 else "#E7E0DB", badge=f"#{i + 1}") for i, c in enumerate(comps)])
            st.caption("Owners are EIA-reported entities (often the operating utility or project company); queued projects show "
                       "the interconnection customer where the ISO publishes it.")
        else:
            st.info("No owners reported within the radius.")
    with t2:
        if sat:
            _grid([_card(s["name"], [f"{s['kv']:.0f} kV" if s["kv"] else "Voltage not recorded",
                                     f"{s['dist']} mi from site",
                                     f"Generation within 2 mi: <b>{s['gen_mw']:,.0f} MW</b>"
                                     + (f" ({html.escape(', '.join(map(str, s['gen_names'])))})" if s["gen_names"] else ""),
                                     (f"Queued at this POI: <b>{s['queued_mw']:,.0f} MW</b> in {s['queued_n']} project(s)"
                                      if s["queue_known"] else "Queued at this POI: run the I tab")],
                         accent={"Likely crowded": RED, "Some competition": "#E0A100"}.get(s["level"], "#1A7F4B"),
                         badge=s["level"]) for s in sat])
            st.caption("A screening read, not a hosting-capacity study: generation within 2 miles is assumed to use the substation, "
                       "and queue MW counts projects whose POI text names it. Confirm available capacity with the utility / ISO.")
        else:
            st.info("Run site due diligence in S to find nearby substations.")
    with t3:
        if sim:
            _grid([_card(p["name"], [f"{p['tech']} · <b>{p['mw']:,.0f} MW</b>" + (f" / {p['mwh']:,.0f} MWh" if p.get("mwh") else ""),
                                     f"{p['status']}" + (f" · {int(p['year'])}" if p.get("year") and not pd.isna(p["year"]) else ""),
                                     f"Owner: {html.escape(p['owner'])}",
                                     f"{p['dist']:.1f} mi away" if p.get("dist") is not None and not pd.isna(p.get("dist")) else html.escape(p.get("placed", ""))],
                         accent=TECH_COLORS.get(p["tech"], "#777")) for p in sim])
            st.caption("These are your closest comparables: same offtakers, same POIs and similar timelines.")
        else:
            st.info(f"No {my_tech} projects within 25 miles. Being first can mean an open POI, but also an untested local permitting path.")
    with t4:
        tl = timeline(projects[projects["tech"].isin(techs)] if not projects.empty else projects)
        if not tl.empty:
            fig = go.Figure()
            for tech in [t for t in TECH_COLORS if t in set(tl["tech"])]:
                for stt, op in [("Operating", 1.0), ("Under construction", 0.7), ("Planned", 0.45), ("Queued", 0.25)]:
                    g = tl[(tl["tech"] == tech) & (tl["status"] == stt)]
                    if g.empty:
                        continue
                    fig.add_trace(go.Bar(x=g["year"], y=g["mw"], name=f"{tech} · {stt}", marker_color=TECH_COLORS[tech],
                                         opacity=op, hovertemplate="%{x}: %{y:,.0f} MW<extra>" + f"{tech} · {stt}</extra>"))
            fig.add_vline(x=datetime.now().year - 0.5, line_dash="dot", line_color=NAVY, annotation_text="today")
            fig.update_layout(barmode="stack", height=380, paper_bgcolor="#FFFFFF", plot_bgcolor="#FBF9F7",
                              font=dict(color="#171923"), margin=dict(l=40, r=10, t=30, b=40),
                              yaxis=dict(title="MW coming online", gridcolor="#E7E0DB"), xaxis=dict(title=""),
                              legend=dict(orientation="h", y=-0.2, x=0))
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No dated projects in the radius.")
    with t5:
        st.markdown("\n".join(f"- {t}: **{v:+g}**" for t, v in score["parts"]) + f"\n\n**Score: {score['score']} / 100**")
        st.caption("Operating MW within 10 mi ÷ 40 (max 25) · EIA under-construction + planned MW within 25 mi ÷ 50 (max 20) · "
                   "active queue MW in nearby counties ÷ 80 (max 25) · most-queued of the 3 nearest POIs ÷ 30 (max 15) · "
                   "3 points per similar project within 25 mi (max 15). Under 35 = Low, 35–65 = Moderate, above 65 = High.")

    res = {"site": site, "projects": projects, "solar_fp": solar_fp, "wind": wind, "saturation": sat, "competitors": comps,
           "similar": sim, "score": score, "radius": radius, "my_tech": my_tech, "queue_loaded": bool(i_res)}
    try:
        ui.set_extra_section("A", report_section(res))
    except Exception as exc:
        st.caption(f"Report section not updated: {exc}")
    try:  # for the master KMZ builder in S
        pts = projects[projects["lat"].notna() & projects["lon"].notna()] if not projects.empty else projects
        st.session_state["signal_a_points"] = {
            "geom": site["geometry"],
            "rows": [{k: (None if pd.isna(v) else v) for k, v in r.items()}
                     for r in pts[[c for c in ("name", "tech", "mw", "owner", "status", "year", "lat", "lon", "dist")
                                   if c in pts.columns]].to_dict("records")],
            "solar_fp": solar_fp or []}
    except Exception:
        pass
    st.download_button("Download competitors as KML (Google Earth)", build_kml(site, projects, solar_fp, wind),
                       file_name=f"{re.sub(r'[^A-Za-z0-9]+', '_', site['name'])}_competitors.kml",
                       mime="application/vnd.google-earth.kml+xml", key="signal_a_kml")
    st.caption("Added to the site report and Excel workbook (rebuild the exports in **S** to include it).")
