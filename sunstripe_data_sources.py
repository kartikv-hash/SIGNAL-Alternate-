"""Verified public-data lookups and data-provenance tracking for SiteIQ.

SiteIQ's generate_site_data() models most of its values. This module:
  1. replaces elevation and flood zone with real public data where available
     (USGS 3DEP point elevation and the FEMA National Flood Hazard Layer), and
  2. records, field by field, which values are verified and which are
     illustrative placeholders, so the UI and PDF never present modeled
     numbers as measured data.

Keep this file beside app.py.
"""

import pandas as pd
import requests
import streamlit as st

ILLUSTRATIVE = "Illustrative estimate (modeled placeholder, not measured)"
_HEADERS = {"User-Agent": "SunstripeSelect/1.0"}

# Fields that generate_site_data() still models rather than measures.
_MODELED_FIELDS = {
    "Solar irradiance": ILLUSTRATIVE + "; latitude-based approximation",
    "Wind speed": ILLUSTRATIVE + "; coarse regional approximation",
    "Precipitation and temperature": ILLUSTRATIVE,
    "Elevation": ILLUSTRATIVE,
    "Slope": ILLUSTRATIVE,
    "Soils": ILLUSTRATIVE + "; regional template, not NRCS SSURGO",
    "Protected species": ILLUSTRATIVE + "; coarse range box, concern level randomized",
    "Wetlands": ILLUSTRATIVE + "; not USFWS NWI",
    "Flood zone": ILLUSTRATIVE,
    "Transmission and substation distance": ILLUSTRATIVE,
    "Land value and lease rates": ILLUSTRATIVE,
    "Community sentiment": ILLUSTRATIVE,
    "Permit count": ILLUSTRATIVE,
    "Value and risk indexes": ILLUSTRATIVE,
    "LMP history and revenue": ILLUSTRATIVE + "; synthetic price series",
}


@st.cache_data(ttl=24 * 60 * 60, show_spinner=False)
def fetch_usgs_elevation_ft(lat, lon):
    """USGS Elevation Point Query Service. Returns feet, or None if unavailable."""
    try:
        response = requests.get(
            "https://epqs.nationalmap.gov/v1/json",
            params={"x": lon, "y": lat, "wkid": 4326, "units": "Feet", "includeDate": "false"},
            headers=_HEADERS,
            timeout=10,
        )
        response.raise_for_status()
        value = float(response.json().get("value"))
        # EPQS returns a large negative sentinel when there is no data.
        return value if value > -1000 else None
    except Exception:
        return None


@st.cache_data(ttl=24 * 60 * 60, show_spinner=False)
def fetch_fema_flood_zone(lat, lon):
    """FEMA NFHL flood hazard zone at a point.

    Returns a dict, {"zone": None} when the point has no digitized NFHL
    coverage, or None when the service could not be reached.
    """
    try:
        response = requests.get(
            "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query",
            params={
                "geometry": f"{lon},{lat}",
                "geometryType": "esriGeometryPoint",
                "inSR": 4326,
                "spatialRel": "esriSpatialRelIntersects",
                "outFields": "FLD_ZONE,ZONE_SUBTY,SFHA_TF",
                "returnGeometry": "false",
                "f": "json",
            },
            headers=_HEADERS,
            timeout=12,
        )
        response.raise_for_status()
        body = response.json()
        if "error" in body:
            return None
        features = body.get("features") or []
        if not features:
            return {"zone": None, "subtype": "", "sfha": None}
        attrs = features[0].get("attributes") or {}
        return {
            "zone": str(attrs.get("FLD_ZONE") or "").strip() or None,
            "subtype": str(attrs.get("ZONE_SUBTY") or "").strip(),
            "sfha": str(attrs.get("SFHA_TF") or "").upper() == "T",
        }
    except Exception:
        return None


def _flood_score(flood):
    """Translate a FEMA zone into the 0-100 risk scale SiteIQ uses."""
    zone = (flood.get("zone") or "").upper()
    subtype = (flood.get("subtype") or "").upper()
    if zone == "OPEN WATER":
        return 95
    if flood.get("sfha") or zone.startswith(("A", "V")):
        return 85
    if zone == "X" and "0.2" in subtype:
        return 40
    if zone == "X":
        return 10
    if zone == "D":
        return 50  # possible but undetermined hazard
    return 50


def apply_verified_site_data(d):
    """Overwrite modeled fields with verified public data and attach provenance."""
    provenance = dict(_MODELED_FIELDS)
    lat, lon = round(float(d["lat"]), 5), round(float(d["lon"]), 5)

    elevation = fetch_usgs_elevation_ft(lat, lon)
    if elevation is not None:
        below = d["avg_elevation_ft"] - d["min_elevation_ft"]
        above = d["max_elevation_ft"] - d["avg_elevation_ft"]
        d["avg_elevation_ft"] = int(round(elevation))
        d["min_elevation_ft"] = d["avg_elevation_ft"] - below
        d["max_elevation_ft"] = d["avg_elevation_ft"] + above
        provenance["Elevation"] = (
            "USGS 3DEP point elevation at the site point; min/max range is still estimated"
        )

    flood = fetch_fema_flood_zone(lat, lon)
    if flood is not None:
        if flood["zone"]:
            label = flood["zone"] + (f" ({flood['subtype'].title()})" if flood["subtype"] else "")
            score = _flood_score(flood)
            provenance["Flood zone"] = "FEMA National Flood Hazard Layer at the site point"
        else:
            label = "Not mapped (no digitized FEMA NFHL data)"
            score = 50
            provenance["Flood zone"] = (
                "FEMA NFHL queried; no digitized coverage at this point, so the score is neutral (50)"
            )
        d["flood_zone"] = label
        d["flood_risk_score"] = score
        d.setdefault("risk_index", {})["Flood"] = score

    d["provenance"] = provenance
    return d


def render_provenance_notice(d):
    """Show which SiteIQ values are verified and which are placeholders."""
    provenance = d.get("provenance") or {}
    if not provenance:
        st.warning(
            "Screening prototype: SiteIQ values are modeled placeholders, not measured data."
        )
        return
    modeled = [k for k, v in provenance.items() if v.startswith("Illustrative")]
    verified = [k for k in provenance if k not in modeled]
    message = "**Screening prototype.** "
    if verified:
        message += f"Verified from public sources: {', '.join(verified)}. "
    message += (
        f"Modeled placeholders (not measured data): {', '.join(modeled)}. "
        "Do not rely on placeholder values for siting or investment decisions."
    )
    st.warning(message)
    with st.expander("Data provenance by field"):
        st.dataframe(
            pd.DataFrame([{"Field": k, "Source": v} for k, v in provenance.items()]),
            hide_index=True,
            use_container_width=True,
        )
