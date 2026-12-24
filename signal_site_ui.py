"""SIGNAL S tab: define a site, run public-data due diligence, export the package.

The selected site is stored once in st.session_state and read by every other
SIGNAL tab (I, G, N, A, L):

    st.session_state["signal_site"]  -> site record (polygon, centroid, acres)
    st.session_state["signal_dd"]    -> due-diligence results for that site
    st.session_state["signal_extra_sections"] -> results other tabs add to the report

Keep this file beside app.py with signal_geo.py and signal_exports.py.
"""

import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from html import escape

import folium
import pandas as pd
import requests
import streamlit as st
from folium.plugins import Draw, Fullscreen, MeasureControl, MousePosition
from streamlit_folium import st_folium

import signal_exports as sx
import signal_geo as sg

TECHNOLOGIES = ["Solar", "Solar + BESS", "Standalone BESS", "Wind", "Large load / data center"]


# ============================================================
# SHARED STATE (used by every SIGNAL tab)
# ============================================================

def _round_geom(obj, nd):
    if isinstance(obj, float):
        return round(obj, nd)
    if isinstance(obj, (list, tuple)):
        return [_round_geom(v, nd) for v in obj]
    if isinstance(obj, dict):
        return {k: _round_geom(v, nd) for k, v in obj.items()}
    return obj


def _remember_site(site, technology=None):
    """Keep the active site in the page URL so it survives an app restart (e.g. after a GitHub update)."""
    import base64
    import zlib
    try:
        for nd in (6, 5):
            payload = {"g": _round_geom(site["geometry"], nd), "n": site.get("name", "Site"),
                       "s": site.get("source", ""), "t": technology or st.session_state.get("signal_site_tech")}
            token = base64.urlsafe_b64encode(zlib.compress(json.dumps(payload, separators=(",", ":")).encode(), 9)).decode()
            if len(token) <= 6000:
                st.query_params["site"] = token
                return
    except Exception:
        pass


def _restore_site_from_url():
    """After a restart the session is empty: rebuild the site from the URL and re-run due diligence once."""
    import base64
    import zlib
    token = st.query_params.get("site")
    if not token or st.session_state.get("signal_restore_failed") == token:
        return None
    try:
        payload = json.loads(zlib.decompress(base64.urlsafe_b64decode(token.encode())).decode())
        site = sg.make_site(payload["g"], payload.get("n") or "Site", payload.get("s") or "Restored")
    except Exception:
        st.session_state["signal_restore_failed"] = token
        return None
    st.session_state["signal_site"] = site
    st.session_state.setdefault("signal_extra_sections", {})
    st.session_state["sel_lat"], st.session_state["sel_lon"] = site["centroid"]
    tech = payload.get("t")
    if tech:
        try:
            st.session_state["signal_site_tech"] = tech
        except Exception:
            pass  # the Technology dropdown is already on the page; it keeps its own value
        try:
            st.caption(f"The app restarted, so **{site['name']}** was restored from the page link and its due diligence "
                       "is being re-run.")
            _run_dd(site, tech)
        except Exception as exc:
            st.warning(f"Site restored, but due diligence could not be re-run automatically ({str(exc)[:120]}). "
                       "Open **S** and run it again.")
    return site


def get_active_site():
    site = st.session_state.get("signal_site")
    if site is None and not st.session_state.get("_signal_restoring"):
        st.session_state["_signal_restoring"] = True
        try:
            site = _restore_site_from_url()
        finally:
            st.session_state["_signal_restoring"] = False
    return site


def get_due_diligence():
    dd = st.session_state.get("signal_dd")
    site = get_active_site()
    if dd and site and dd["site"]["geometry"] == site["geometry"]:
        loc = dd.get("location") or {}
        if not (loc.get("county") and loc.get("state_code")):
            # The county lookup failed when due diligence ran; retry once per site (other services as fallback).
            tried = st.session_state.setdefault("signal_loc_retry", set())
            key = json.dumps(site["geometry"], sort_keys=True)[:400]
            if key not in tried:
                tried.add(key)
                try:
                    if sg.repair_location(dd):
                        st.session_state["signal_dd"] = dd
                except Exception:
                    pass
        return dd
    return None


def location_missing_notice(dd):
    """Shown by tabs that need the county when due diligence ran but the county lookup failed."""
    if not dd:
        st.info("Run **site due diligence** in S first; this tab needs the site's county and state.")
        return
    err = (dd.get("location") or {}).get("error") or ""
    st.warning("Due diligence ran, but the site's county and state could not be identified from the public lookup "
               "services" + (f" ({err[:160]})" if err else "") + ".")
    if st.button("Retry county lookup", key="signal_loc_retry_btn"):
        st.session_state.pop("signal_loc_retry", None)
        st.rerun()


def set_extra_section(key, section):
    """Other tabs call this to add their findings to the report and workbook."""
    sections = st.session_state.setdefault("signal_extra_sections", {})
    sections[key] = section


def extra_sections():
    order = ["T", "FA", "I", "G", "N", "A", "L"]
    sections = st.session_state.get("signal_extra_sections", {})
    return [sections[k] for k in order if k in sections]


def _set_site(site):
    st.session_state["signal_site"] = site
    st.session_state["signal_dd"] = None
    st.session_state["signal_exports"] = None
    st.session_state["signal_extra_sections"] = {}
    # Keep the older keys other tabs already read.
    st.session_state["sel_lat"], st.session_state["sel_lon"] = site["centroid"]
    st.session_state["site_data"] = None
    _remember_site(site)


def render_active_site_banner(tab_label=""):
    site = get_active_site()
    if not site:
        st.info("No site selected yet. Go to **S** to draw or select a site; this tab then analyses that site.")
        return None
    dd = get_due_diligence()
    loc = (dd or {}).get("location") or {}
    where = f"{loc.get('county')}, {loc.get('state')}" if loc.get("county") else f"{site['centroid'][0]:.4f}, {site['centroid'][1]:.4f}"
    score = ((dd or {}).get("score") or {}).get("score")
    st.markdown(
        f'<div style="border:1px solid #E7E0DB;border-left:4px solid #E8392D;border-radius:10px;'
        f'padding:10px 14px;background:#FFFDFA;margin:4px 0 14px;color:#171923;">'
        f'<span style="font-size:11px;font-weight:800;letter-spacing:1.2px;color:#E8392D;">ACTIVE SITE</span><br>'
        f'<b>{escape(site["name"])}</b> · {site["acres"]:,.1f} acres · {escape(str(where))}'
        f'{" · screening score " + str(score) + "/100" if score is not None else " · due diligence not run yet"}</div>',
        unsafe_allow_html=True,
    )
    return site


# ============================================================
# BOUNDARY INPUT HELPERS
# ============================================================

def _geocode(query):
    query = str(query or "").strip()
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", query)
    if m:
        return float(m.group(1)), float(m.group(2)), f"{m.group(1)}, {m.group(2)}"
    try:
        r = requests.get("https://geocoding.geo.census.gov/geocoder/locations/onelineaddress",
                         params={"address": query, "benchmark": "Public_AR_Current", "format": "json"},
                         headers=sg.HEADERS, timeout=12)
        matches = r.json().get("result", {}).get("addressMatches", [])
        if matches:
            c = matches[0]["coordinates"]
            return float(c["y"]), float(c["x"]), matches[0].get("matchedAddress", query)
    except Exception:
        pass
    try:
        r = requests.get("https://nominatim.openstreetmap.org/search",
                         params={"q": query, "format": "json", "limit": 1, "countrycodes": "us"},
                         headers=sg.HEADERS, timeout=10)
        data = r.json()
        if data:
            return float(data[0]["lat"]), float(data[0]["lon"]), data[0].get("display_name", query)
    except Exception:
        pass
    return None


def _local(tag):
    return tag.rsplit("}", 1)[-1].lower()


def _kml_polygons(xml_bytes):
    root = ET.fromstring(xml_bytes)
    # A Sunstripe KML also carries wetland and flood polygons; use only its site folder.
    for folder in (el for el in root.iter() if _local(el.tag) == "folder"):
        title = next((c.text or "" for c in folder if _local(c.tag) == "name"), "")
        if "site boundary" in title.lower():
            root = folder
            break
    polys = []
    for poly in (el for el in root.iter() if _local(el.tag) == "polygon"):
        rings = []
        for boundary in poly:
            name = _local(boundary.tag)
            if name not in ("outerboundaryis", "innerboundaryis"):
                continue
            coords_el = next((c for c in boundary.iter() if _local(c.tag) == "coordinates"), None)
            if coords_el is None or not coords_el.text:
                continue
            pts = []
            for token in coords_el.text.split():
                parts = token.split(",")
                if len(parts) >= 2:
                    pts.append([float(parts[0]), float(parts[1])])
            if len(pts) >= 4:
                (rings.insert(0, pts) if name == "outerboundaryis" else rings.append(pts))
        if rings:
            polys.append(rings)
    return polys


def parse_boundary_upload(upload):
    name = upload.name.lower()
    data = upload.getvalue()
    if name.endswith(".kmz"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            kml = next((n for n in z.namelist() if n.lower().endswith(".kml")), None)
            if not kml:
                raise ValueError("No KML document inside the KMZ.")
            polys = _kml_polygons(z.read(kml))
    elif name.endswith(".kml"):
        polys = _kml_polygons(data)
    else:
        doc = json.loads(data.decode("utf-8-sig"))
        geoms = []
        if doc.get("type") == "FeatureCollection":
            geoms = [f.get("geometry") for f in doc.get("features", [])]
        elif doc.get("type") == "Feature":
            geoms = [doc.get("geometry")]
        else:
            geoms = [doc]
        polys = []
        for g in geoms:
            if not g:
                continue
            if g.get("type") == "Polygon":
                polys.append(g["coordinates"])
            elif g.get("type") == "MultiPolygon":
                polys.extend(g["coordinates"])
    if not polys:
        raise ValueError("No polygon was found in the file. Use a KML, KMZ or GeoJSON with a polygon boundary.")
    if len(polys) == 1:
        return {"type": "Polygon", "coordinates": polys[0]}
    return {"type": "MultiPolygon", "coordinates": polys}


# ============================================================
# DUE DILIGENCE (cached per boundary)
# ============================================================

@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _cached_dd(geometry_json, name, source, technology):
    site = sg.make_site(json.loads(geometry_json), name, source)
    return sg.run_due_diligence(site, technology)


def _run_dd(site, technology):
    bar = st.progress(0.0, text="Starting due diligence…")
    try:
        bar.progress(0.15, text="Querying county, transmission, substations, wetlands, streams, FEMA and USFWS…")
        dd = _cached_dd(json.dumps(site["geometry"], sort_keys=True), site["name"], site["source"], technology)
        dd = dict(dd)
        dd["site"] = site
        bar.progress(1.0, text="Due diligence complete")
    finally:
        bar.empty()
    st.session_state["signal_dd"] = dd
    st.session_state["signal_exports"] = None
    st.session_state["site_data"] = sg.compat_site_data(dd)
    # The Technology dropdown (key "signal_site_tech") already holds this value; setting a widget's
    # key after it is drawn raises StreamlitWidgetAlreadyInstantiatedError.
    _remember_site(site, technology)
    return dd


# ============================================================
# MAPS
# ============================================================

def _base_map(center, zoom):
    m = folium.Map(location=center, zoom_start=zoom, tiles=None, control_scale=True, prefer_canvas=True)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                     attr="Esri World Imagery", name="Satellite").add_to(m)
    folium.TileLayer("OpenStreetMap", name="Street map").add_to(m)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}",
                     attr="Esri World Topo", name="Topographic").add_to(m)
    Fullscreen(position="topright").add_to(m)
    MousePosition(position="bottomleft", separator=" | ", prefix="Lat/Lon:", num_digits=5).add_to(m)
    return m


def _site_layer(site, name="Selected site"):
    return folium.GeoJson(
        {"type": "Feature", "geometry": site["geometry"], "properties": {"name": site["name"]}},
        name=name,
        style_function=lambda _: {"color": "#E8392D", "weight": 3, "fillColor": "#E8392D", "fillOpacity": 0.18},
        tooltip=f"{site['name']} · {site['acres']:,.1f} acres",
    )


def _kv_color(kv):
    kv = kv or 0
    return "#C1121F" if kv >= 345 else "#F28C28" if kv >= 100 else "#8E44AD" if kv > 0 else "#888888"


def results_map(dd):
    site = dd["site"]
    m = _base_map(list(site["centroid"]), 13)
    flood = folium.FeatureGroup(name="FEMA flood zone (SFHA) on site")
    for f in (dd.get("flood") or {}).get("items", []):
        if f["sfha"]:
            for r in f["rings"]:
                folium.Polygon([(y, x) for x, y in r], color="#2F80ED", weight=1, fill=True, fill_opacity=0.35,
                               tooltip=f"FEMA zone {f['zone']} (SFHA)").add_to(flood)
    wet = folium.FeatureGroup(name="NWI wetlands")
    for w in (dd.get("wetlands") or {}).get("items", []):
        for r in w["rings"]:
            folium.Polygon([(y, x) for x, y in r], color="#4F8A3C", weight=1, fill=True, fill_opacity=0.45,
                           tooltip=f"{w['type']} ({w['code']})").add_to(wet)
    water = folium.FeatureGroup(name="Streams and rivers")
    for w in (dd.get("waterways") or {}).get("items", []):
        for p in w["paths"]:
            folium.PolyLine([(y, x) for x, y in p], color="#1E6FD9", weight=2,
                            tooltip=f"{w['name']} · {w['flow']}").add_to(water)
    hab = folium.FeatureGroup(name="Critical habitat (5 mi)")
    for h in (dd.get("habitat") or {}).get("items", []):
        for p in h.get("parts", []):
            pts = [(y, x) for x, y in p]
            if h["kind"] == "polygon" and len(pts) >= 3:
                folium.Polygon(pts, color="#9C27B0", weight=1, fill=True, fill_opacity=0.2, tooltip=f"{h['common']} ({h['status']})").add_to(hab)
            elif len(pts) >= 2:
                folium.PolyLine(pts, color="#9C27B0", weight=2, tooltip=f"{h['common']} ({h['status']})").add_to(hab)
    tx = folium.FeatureGroup(name="Transmission lines (10 mi)")
    for t in (dd.get("transmission") or {}).get("items", []):
        tip = f"{sx._fmt(t['voltage_kv'], 'kV', 0)} · {t['owner']} · {t['distance_mi']} mi"
        popup = (f"<b>{escape(sx._fmt(t['voltage_kv'], 'kV', 0))}</b><br>Owner: {escape(str(t['owner']))}<br>"
                 f"Status: {escape(str(t['status']))}<br>From: {escape(str(t['sub_1']))}<br>To: {escape(str(t['sub_2']))}<br>"
                 f"Distance: {t['distance_mi']} mi")
        for p in t["paths"]:
            folium.PolyLine([(y, x) for x, y in p], color=_kv_color(t["voltage_kv"]), weight=3, opacity=0.9,
                            tooltip=tip, popup=folium.Popup(popup, max_width=280)).add_to(tx)
    subs = folium.FeatureGroup(name="Substations (15 mi)")
    for s in (dd.get("substations") or {}).get("items", []):
        folium.CircleMarker(
            (s["lat"], s["lon"]), radius=7, color="#FFFFFF", weight=1.5, fill=True, fill_color="#050714", fill_opacity=0.95,
            tooltip=f"{s['name']} · {sx._fmt(s['max_kv'], 'kV', 0)} · {s['distance_mi']} mi",
            popup=folium.Popup(f"<b>{escape(str(s['name']))}</b><br>Max kV: {s['max_kv']}<br>Min kV: {s['min_kv']}<br>"
                               f"Lines: {escape(str(s['lines']))}<br>Status: {escape(str(s['status']))}<br>Distance: {s['distance_mi']} mi",
                               max_width=260)).add_to(subs)
    for layer in (flood, wet, water, hab, tx, subs):
        layer.add_to(m)
    _site_layer(site).add_to(m)
    MeasureControl(position="topleft", primary_length_unit="miles").add_to(m)
    try:
        import signal_parcel_files as pf
        pf.add_regrid_tiles(m, show=False)   # nationwide parcel lines, switch on in the layer list
    except Exception:
        pass
    folium.LayerControl(collapsed=False).add_to(m)
    minx, miny, maxx, maxy = site["bbox"]
    pad = 0.03
    m.fit_bounds([[miny - pad, minx - pad], [maxy + pad, maxx + pad]])
    legend = ('<div style="position:fixed;bottom:28px;right:12px;z-index:9999;background:#fffdfb;border:1px solid #ddd;'
              'border-radius:8px;padding:8px 10px;font-size:11px;color:#171923;line-height:1.6">'
              '<b>Legend</b><br><span style="color:#E8392D">■</span> Site &nbsp; <span style="color:#050714">●</span> Substation<br>'
              '<span style="color:#C1121F">━</span> 345 kV+ &nbsp; <span style="color:#F28C28">━</span> 100–344 kV &nbsp; '
              '<span style="color:#8E44AD">━</span> &lt;100 kV<br><span style="color:#4F8A3C">■</span> Wetland &nbsp; '
              '<span style="color:#1E6FD9">━</span> Stream &nbsp; <span style="color:#2F80ED">■</span> SFHA &nbsp; '
              '<span style="color:#9C27B0">■</span> Critical habitat</div>')
    m.get_root().html.add_child(folium.Element(legend))
    return m


# ============================================================
# RESULT PANELS
# ============================================================

def _status_note(result, label):
    if result.get("status") == "error":
        st.warning(f"{label}: the public service did not respond ({result.get('error')}). Nothing was estimated in its place; re-run later.")
    elif result.get("status") == "not_mapped":
        st.info(f"{label}: {result.get('error')}")


def _df(rows, columns):
    return pd.DataFrame(rows, columns=columns) if rows else pd.DataFrame(columns=columns)


def render_results(dd):
    site = dd["site"]
    loc = dd.get("location") or {}
    tx = dd.get("transmission") or {}
    sub = dd.get("substations") or {}
    wet = dd.get("wetlands") or {}
    fl = dd.get("flood") or {}
    score = dd.get("score") or {}

    hv = [t for t in tx.get("items", []) if (t["voltage_kv"] or 0) >= 69]
    c = st.columns(6)
    c[0].metric("Screening score", f"{score.get('score')}/100" if score.get("score") is not None else "n/a",
                help=f"Built from {score.get('coverage_pct', 0)}% of the scoring weights; missing data is excluded, not guessed.")
    c[1].metric("Site area", f"{site['acres']:,.1f} ac")
    c[2].metric("Nearest 69 kV+ line", f"{hv[0]['distance_mi']} mi" if hv else ("None ≤10 mi" if tx.get("status") == "ok" else "n/a"))
    c[3].metric("Nearest substation", f"{sub['items'][0]['distance_mi']} mi" if sub.get("items") else ("None ≤15 mi" if sub.get("status") == "ok" else "n/a"))
    c[4].metric("Wetlands on site", f"{wet.get('pct_of_site', 0)}%" if wet.get("status") == "ok" else "n/a")
    c[5].metric("FEMA SFHA on site", f"{fl.get('pct_sfha', 0)}%" if fl.get("status") == "ok" else ("Not mapped" if fl.get("status") == "not_mapped" else "n/a"))
    st.caption(f"{loc.get('county') or 'County not identified'}, {loc.get('state') or ''} · elevation "
               f"{sx._fmt(loc.get('elevation_ft'), 'ft', 0)} · market: {dd.get('market')} · run {dd.get('run_utc')}")

    st.markdown("#### Site constraints map")
    st_folium(results_map(dd), width=None, height=620, key="signal_s_results_map", returned_objects=[])

    st.markdown('<div style="font-size:11px;font-weight:800;letter-spacing:1.6px;color:#E8392D;margin:18px 0 0 2px">'
                'SITE DETAILS · CLICK A TAB</div>', unsafe_allow_html=True)
    t_find, t_grid, t_env, t_permit, t_zone, t_src = st.tabs(
        [":material/insights: Key findings", ":material/bolt: Grid access", ":material/eco: Environmental",
         ":material/assignment: Permits", ":material/map: Zoning", ":material/link: Sources"])
    with t_find:
        for f in sx.key_findings(dd):
            st.markdown(f"- {f}")
        st.dataframe(_df([[f["factor"], f["weight"], f["score"], f["basis"]] for f in score.get("factors", [])],
                         ["Factor", "Weight", "Score", "Basis"]), hide_index=True, use_container_width=True)
    with t_grid:
        _status_note(tx, "Transmission")
        st.markdown("**Transmission lines within 10 miles**")
        st.dataframe(_df([[t["distance_mi"], t["voltage_kv"], t["owner"], t["status"], t["sub_1"], t["sub_2"]] for t in tx.get("items", [])],
                         ["Distance (mi)", "Voltage (kV)", "Owner", "Status", "From", "To"]),
                     hide_index=True, use_container_width=True, height=260)
        _status_note(sub, "Substations")
        st.markdown("**Substations within 15 miles**")
        st.dataframe(_df([[s["distance_mi"], s["name"], s["max_kv"], s["min_kv"], s["lines"], s["status"]] for s in sub.get("items", [])],
                         ["Distance (mi)", "Name", "Max kV", "Min kV", "Lines", "Status"]),
                     hide_index=True, use_container_width=True, height=260)
        st.caption("HIFLD-derived records. They do not show available capacity; see I and G for interconnection and nodal analysis.")
    with t_env:
        _status_note(wet, "Wetlands")
        st.markdown(f"**Wetlands (NWI):** about {wet.get('acres_in_site', 0):,.1f} acres on site." if wet.get("status") == "ok" else "**Wetlands (NWI)**")
        st.dataframe(_df([[w["type"], w["code"], w["acres_in_site"], w["distance_mi"]] for w in wet.get("items", [])],
                         ["Type", "NWI code", "Acres in site", "Distance (mi)"]), hide_index=True, use_container_width=True, height=200)
        wat = dd.get("waterways") or {}
        _status_note(wat, "Streams")
        st.markdown("**Streams and rivers (NHD)**" + (": a mapped stream crosses the site." if wat.get("crosses_site") else ""))
        st.dataframe(_df([[w["name"], w["flow"], w["distance_mi"]] for w in wat.get("items", [])],
                         ["Name", "Type", "Distance (mi)"]), hide_index=True, use_container_width=True, height=200)
        _status_note(fl, "FEMA flood")
        st.markdown("**FEMA flood zones on site**")
        st.dataframe(_df([[z["zone"], z["subtype"], "Yes" if z["sfha"] else "No", z["acres_in_site"]] for z in fl.get("zones", [])],
                         ["Zone", "Subtype", "SFHA", "Acres in site"]), hide_index=True, use_container_width=True)
        hab = dd.get("habitat") or {}
        _status_note(hab, "Critical habitat")
        st.markdown("**Endangered species: designated critical habitat within 5 miles**")
        st.dataframe(_df([[h["common"], h["scientific"], h["status"], h["distance_mi"]] for h in hab.get("items", [])],
                         ["Common name", "Scientific name", "Status", "Distance (mi)"]), hide_index=True, use_container_width=True)
        st.markdown("Critical habitat is not the full species list. Get the official list for this boundary from "
                    "[USFWS IPaC](https://ipac.ecosphere.fws.gov/location/index) (upload the KML export).")
    with t_permit:
        st.caption("Indicative register driven by what the screening found and the state's rules. Not legal advice.")
        permits = dd.get("permits", [])
        level = st.radio("Level", ["All", "Federal", "State", "County / local"], horizontal=True, key="signal_permit_level")
        rows = [p for p in permits if level == "All" or p["level"] == level]
        st.dataframe(_df([[p["level"], p["permit"], p["agency"], p["trigger"], p["status"], p["link"]] for p in rows],
                         ["Level", "Permit / approval", "Agency", "Trigger", "Status", "Link"]),
                     hide_index=True, use_container_width=True, height=420,
                     column_config={"Link": st.column_config.LinkColumn("Link")})
    with t_zone:
        z = dd.get("zoning") or {}
        parcel_zone = st.session_state.get("signal_parcel_zoning")
        st.markdown(f"**Jurisdiction:** {z.get('county') or 'Not identified'}, {z.get('state') or ''}")
        st.markdown(f"**Parcel zoning code:** {parcel_zone or 'Not available yet (look up the parcel in L; shown here when Parceled returns it)'}")
        st.markdown(f"**State context:** {z.get('state_note')}")
        for link in z.get("links", []):
            st.markdown(f"- [{link['label']}]({link['url']})")
        st.caption("There is no national zoning dataset; confirm the use table, setbacks and approval path with the county.")
    with t_src:
        st.dataframe(_df(sx._source_rows(dd), ["Dataset", "Status", "Service", "Note"]), hide_index=True, use_container_width=True)


def render_exports(dd):
    st.markdown('<div class="section-title">Site package: report and GIS files</div>', unsafe_allow_html=True)
    sections = extra_sections()
    st.caption("Sunstripe PDF report, Excel workbook of every result, KMZ/KML for Google Earth, shapefiles (WGS84) and a DXF "
               f"(UTM metres) for CAD. Includes S plus {len(sections)} other SIGNAL module(s) completed for this site.")
    if st.button("Build report and files", type="primary", key="signal_build_exports"):
        with st.spinner("Building report, workbook and GIS files…"):
            try:
                files = sx.build_bundle(dd, sections)
                kmz = st.session_state.get("signal_kmz")
                if kmz and kmz.get("geom") == dd["site"]["geometry"]:
                    name = sx.safe_name(dd["site"]["name"])
                    files[f"{name}_SELECT_Complete.kmz"] = kmz["data"]
                    pkg = next((f for f in files if f.endswith("_SIGNAL_Package.zip")), None)
                    if pkg:
                        import io as _io
                        import zipfile as _zf
                        buf = _io.BytesIO(files[pkg])
                        with _zf.ZipFile(buf, "a", _zf.ZIP_DEFLATED) as z:
                            z.writestr(f"{name}_SELECT_Complete.kmz", kmz["data"])
                        files[pkg] = buf.getvalue()
                st.session_state["signal_exports"] = files
            except Exception as exc:
                st.error(f"Could not build the files: {exc}")
    files = st.session_state.get("signal_exports")
    if files:
        mimes = {".pdf": "application/pdf", ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                 ".kmz": "application/vnd.google-earth.kmz", ".kml": "application/vnd.google-earth.kml+xml",
                 ".zip": "application/zip", ".dxf": "application/dxf"}
        labels = [("_SIGNAL_Package.zip", "Everything (zip)"), ("_Sunstripe_Report.pdf", "PDF report"),
                  ("_Site_Analysis.xlsx", "Excel workbook"), ("_SELECT_Complete.kmz", "Complete KMZ"), ("_Site.kmz", "Basic KMZ"),
                  ("_Site.kml", "KML"),
                  ("_Shapefiles.zip", "Shapefiles"), ("_Site.dxf", "DXF")]
        cols = st.columns(len(labels))
        for col, (suffix, label) in zip(cols, labels):
            fname = next((f for f in files if f.endswith(suffix)), None)
            if fname:
                col.download_button(label, data=files[fname], file_name=fname,
                                    mime=mimes.get("." + fname.rsplit(".", 1)[-1], "application/octet-stream"),
                                    key=f"signal_dl_{suffix}", use_container_width=True)


# ============================================================
# S TAB
# ============================================================

def render_signal_s():
    st.markdown('<div class="section-title">S — Site Intelligence</div>', unsafe_allow_html=True)
    st.markdown("Draw or select a site, run the due diligence, then use the same site in I, G, N, A and L.")

    site = get_active_site()
    left, right = st.columns([1, 2.6], gap="medium")
    with left:
        st.markdown("**1. Define the site**")
        method = st.radio("Method", ["Draw on map", "Click a point + acreage", "Upload boundary"],
                          key="signal_site_method", label_visibility="collapsed")
        name = st.text_input("Site name", value=(site or {}).get("name", "Candidate site"), key="signal_site_name")
        technology = st.selectbox("Technology", TECHNOLOGIES, key="signal_site_tech")
        search = st.text_input("Find a place", placeholder="Address, county or lat, lon", key="signal_site_search")
        if st.button("Go to place", use_container_width=True, key="signal_site_go"):
            hit = _geocode(search)
            if hit:
                st.session_state["signal_map_center"] = [hit[0], hit[1]]
                st.session_state["signal_map_zoom"] = 15
            else:
                st.error("Place not found. Try a fuller address or enter coordinates.")
        acres = None
        if method == "Click a point + acreage":
            acres = st.number_input("Acreage", min_value=5.0, max_value=20000.0, value=500.0, step=25.0, key="signal_site_acres")
            st.caption("Click the map; a square of this acreage is placed on the point.")
        elif method == "Draw on map":
            st.caption("Use the polygon or rectangle tool on the map's left edge, then press **Use drawn boundary**.")
        else:
            upload = st.file_uploader("KML, KMZ or GeoJSON boundary", type=["kml", "kmz", "geojson", "json"], key="signal_site_upload")
            if upload is not None and st.button("Use uploaded boundary", type="primary", use_container_width=True, key="signal_use_upload"):
                try:
                    _set_site(sg.make_site(parse_boundary_upload(upload), name, f"upload: {upload.name}"))
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

    with right:
        if site:
            center, zoom = list(site["centroid"]), 14
        else:
            center = st.session_state.get("signal_map_center", [33.0, -84.4])
            zoom = st.session_state.get("signal_map_zoom", 7)
        if st.session_state.get("signal_map_center") and not site:
            center = st.session_state["signal_map_center"]
        m = _base_map(center, zoom)
        if method == "Draw on map":
            Draw(export=False, position="topleft",
                 draw_options={"polyline": False, "circle": False, "circlemarker": False, "marker": False,
                               "polygon": {"allowIntersection": False, "showArea": True}, "rectangle": True},
                 edit_options={"edit": True, "remove": True}).add_to(m)
        if site:
            _site_layer(site, "Current site").add_to(m)
        folium.LayerControl(collapsed=True).add_to(m)
        out = st_folium(m, width=None, height=520, key=f"signal_s_define_map_{method}",
                        returned_objects=["last_active_drawing", "all_drawings", "last_clicked"])

    if method == "Draw on map":
        drawing = (out or {}).get("last_active_drawing")
        geom = (drawing or {}).get("geometry") if drawing else None
        if geom and geom.get("type") in ("Polygon", "MultiPolygon"):
            try:
                preview = sg.make_site(geom, name, "drawn on map")
                st.caption(f"Drawn boundary: {preview['acres']:,.1f} acres.")
                if st.button("Use drawn boundary", type="primary", key="signal_use_drawn"):
                    _set_site(preview)
                    st.rerun()
            except Exception as exc:
                st.error(str(exc))
    elif method == "Click a point + acreage":
        click = (out or {}).get("last_clicked")
        if click:
            st.caption(f"Clicked {click['lat']:.5f}, {click['lng']:.5f}.")
            if st.button("Use this point", type="primary", key="signal_use_point"):
                _set_site(sg.make_site(sg.square_site(click["lat"], click["lng"], acres), name, f"point + {acres:,.0f} ac square"))
                st.rerun()

    site = get_active_site()
    if not site:
        st.info("Define a site to start. Every other SIGNAL tab uses the site you set here.")
        return

    if site["name"] != name and name.strip():
        site["name"] = name.strip()
    render_active_site_banner()
    c1, c2 = st.columns([1, 3])
    with c1:
        run = st.button("Run site due diligence", type="primary", use_container_width=True, key="signal_run_dd")
    with c2:
        st.caption("Queries HIFLD transmission and substations, USFWS wetlands and critical habitat, USGS streams, "
                   "FEMA flood zones, county and elevation, then builds the permit and zoning register.")
    if run:
        _run_dd(site, technology)

    dd = get_due_diligence()
    if dd:
        dd["site"]["name"] = site["name"]
        render_results(dd)
        try:
            from signal_topo import render_topography
            render_topography(dd["site"], dd)
        except Exception as exc:
            st.warning(f"Topography could not be shown: {exc}")
        try:
            from signal_kmz import render_aviation_telecom
            render_aviation_telecom(dd["site"], dd)
        except Exception as exc:
            st.warning(f"FAA / FCC screening could not be shown: {exc}")
        try:
            from signal_kmz import render_kmz_builder
            render_kmz_builder(dd["site"], dd)
        except Exception as exc:
            st.warning(f"The KMZ builder could not be shown: {exc}")
        render_exports(dd)
