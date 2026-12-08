"""SIGNAL I: interconnection queue analysis for the active site from S.

Queue sources, in order of preference:
  1. Live ISO/RTO queues through the open-source `gridstatus` library
     (ERCOT, CAISO, MISO, PJM, SPP, NYISO, ISO-NE). PJM may need PJM_API_KEY.
  2. A queue workbook kept in the repository, e.g. Berkeley Lab's "Queued Up"
     dataset (covers non-RTO utilities such as Southern Company and Duke).
  3. A queue file the user uploads (utility OASIS export, cluster list, etc.).

Every source is normalised to one schema, then filtered to counties within a
chosen radius of the site and to points of interconnection whose names match
substations found near the site in S. Nothing is inferred when a field is missing.

Keep this file beside app.py.
"""

import io
import json
import math
import os
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

import signal_geo as sg

TIGER_COUNTIES = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1"

STATE_FIPS = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO", "09": "CT", "10": "DE", "11": "DC",
    "12": "FL", "13": "GA", "15": "HI", "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
    "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN", "28": "MS", "29": "MO", "30": "MT",
    "31": "NE", "32": "NV", "33": "NH", "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
    "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD", "47": "TN", "48": "TX", "49": "UT",
    "50": "VT", "51": "VA", "53": "WA", "54": "WV", "55": "WI", "56": "WY",
}

# Which live ISO queues can cover a state (first entry is the default).
ISO_FOR_STATE = {
    "TX": ["ERCOT", "SPP", "MISO"], "CA": ["CAISO"], "NY": ["NYISO"],
    "ME": ["ISO-NE"], "NH": ["ISO-NE"], "VT": ["ISO-NE"], "MA": ["ISO-NE"], "RI": ["ISO-NE"], "CT": ["ISO-NE"],
    "PA": ["PJM"], "NJ": ["PJM"], "MD": ["PJM"], "DE": ["PJM"], "DC": ["PJM"], "VA": ["PJM"], "WV": ["PJM"],
    "OH": ["PJM"], "IL": ["PJM", "MISO"], "IN": ["MISO", "PJM"], "MI": ["MISO", "PJM"], "KY": ["PJM", "MISO"],
    "NC": ["PJM"], "MN": ["MISO"], "WI": ["MISO"], "IA": ["MISO"], "MO": ["MISO", "SPP"], "AR": ["MISO", "SPP"],
    "LA": ["MISO"], "MS": ["MISO"], "ND": ["MISO", "SPP"], "SD": ["SPP", "MISO"], "MT": ["MISO"],
    "KS": ["SPP"], "OK": ["SPP"], "NE": ["SPP"], "NM": ["SPP"],
}
NON_RTO_NOTE = {
    "GA": "Georgia is served by Southern Company (no RTO). Its queue is published on Southern Company's OASIS; "
          "use Berkeley Lab's Queued Up file or upload the OASIS queue export.",
    "AL": "Alabama is served by Southern Company and TVA (no RTO). Use Berkeley Lab's Queued Up file or upload the "
          "Southern Company OASIS queue export.",
    "NC": "Most of North Carolina is Duke Energy (no RTO); only the northeast corner is PJM. For Duke, use the DEC / DEP "
          "tools further down this tab or Berkeley Lab's Queued Up file.",
    "SC": "South Carolina utilities (Duke, Dominion SC, Santee Cooper) are not in an RTO. Use the DEC / DEP tools further "
          "down this tab, Berkeley Lab's Queued Up file, or upload a utility queue export.",
    "FL": "Florida utilities are not in an RTO. Use Berkeley Lab's Queued Up file or upload a utility queue export.",
    "TN": "Tennessee is served by TVA (no RTO). Use Berkeley Lab's Queued Up file or upload TVA's queue export.",
}
GRIDSTATUS_CLASS = {"ERCOT": "Ercot", "CAISO": "CAISO", "MISO": "MISO", "PJM": "PJM",
                    "SPP": "SPP", "NYISO": "NYISO", "ISO-NE": "ISONE"}

ALIASES = {
    "queue_id": ["queue id", "q_id", "queue number", "queue position", "project id", "inr", "request id", "gen int id",
                 "generation interconnection number"],
    "project": ["project name", "project_name", "facility name", "name"],
    "developer": ["interconnecting entity", "developer", "entity", "customer", "applicant"],
    "county": ["county", "counties", "county_state_pairs", "nearest town or county"],
    "state": ["state", "states"],
    "poi": ["interconnection location", "poi_name", "poi", "point of interconnection", "poi name",
            "interconnection point", "substation", "proposed poi", "substation or line"],
    "utility": ["transmission owner", "utility", "to", "transmission provider", "to at poi"],
    "technology": ["generation type", "type_clean", "fuel", "technology", "project type", "type1", "fuel type"],
    "mw": ["capacity (mw)", "summer capacity (mw)", "mw1", "requested mw", "capacity mw", "mw", "net mw",
           "max output (mw)", "nameplate (mw)", "max summer mw", "capacity"],
    "status": ["status", "q_status", "queue status", "project status"],
    "queue_date": ["queue date", "q_date", "date of request", "request date", "application date", "request received"],
    "cod": ["proposed completion date", "prop_date", "proposed cod", "projected cod", "in-service date", "commercial operation date"],
    "ia_status": ["ia status", "ia_status_clean", "ia status", "interconnection agreement status", "ia signed", "study phase", "study status"],
}


def _key(text):
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def _pick(df, names):
    keys = {_key(c): c for c in df.columns}
    for name in names:
        if _key(name) in keys:
            return keys[_key(name)]
    return None


def _find_header(raw):
    for i in range(min(30, len(raw))):
        vals = {_key(v) for v in raw.iloc[i].tolist() if pd.notna(v)}
        if vals & {"qid", "queueid", "queuenumber", "projectname", "inr"} and vals & {"state", "county", "qstatus", "status"}:
            return i
    return None


def read_queue_file(name, content):
    """Read a CSV or Excel queue (any sheet) into a raw DataFrame."""
    lower = name.lower()
    if lower.endswith(".csv"):
        return pd.read_csv(io.BytesIO(content))
    sheets = pd.read_excel(io.BytesIO(content), sheet_name=None, header=None)
    best = None
    for sheet, raw in sheets.items():
        row = _find_header(raw)
        if row is None:
            continue
        df = raw.iloc[row + 1:].copy()
        df.columns = [str(c).strip() for c in raw.iloc[row].tolist()]
        df = df.dropna(how="all")
        if best is None or len(df) > len(best):
            best = df
    if best is None:
        first = next(iter(sheets.values()))
        best = pd.read_excel(io.BytesIO(content), header=0)
    return best


def _status(text):
    t = str(text or "").lower()
    if not t or t in ("nan", "none"):
        return "Unknown"
    if "withdraw" in t:
        return "Withdrawn"
    if any(k in t for k in ("operat", "complete", "in service", "commercial", "done")):
        return "Operational"
    if "suspend" in t:
        return "Suspended"
    return "Active"


def _tech(text):
    t = str(text or "").lower()
    has_solar = "solar" in t or "photovolt" in t or re.search(r"\bpv\b", t)
    has_store = "batter" in t or "storage" in t or "bess" in t
    if has_solar and has_store:
        return "Solar + Storage"
    if has_solar:
        return "Solar"
    if "wind" in t and has_store:
        return "Wind + Storage"
    if "wind" in t:
        return "Wind"
    if has_store:
        return "Storage"
    if any(k in t for k in ("gas", "combustion", "combined cycle", " ct", "cc", "methane")):
        return "Gas"
    if "nuclear" in t:
        return "Nuclear"
    if "hydro" in t:
        return "Hydro"
    if "load" in t:
        return "Load"
    return "Other" if t and t != "nan" else "Unknown"


def normalize_queue(raw, source):
    df = pd.DataFrame(index=raw.index)
    for field, names in ALIASES.items():
        col = _pick(raw, names)
        df[field] = raw[col] if col is not None else None
    df["mw"] = pd.to_numeric(df["mw"].astype(str).str.replace(r"[^\d.\-]", "", regex=True), errors="coerce")
    df["status_raw"] = df["status"].astype(str)
    df["status"] = df["status"].map(_status)
    df["technology"] = df["technology"].map(_tech)
    for c in ("queue_date", "cod"):
        df[c] = pd.to_datetime(df[c], errors="coerce")
    df["state"] = df["state"].map(_state_code)
    df["county_keys"] = df["county"].map(_county_keys)
    df["source"] = source
    for c in ("queue_id", "project", "developer", "county", "poi", "utility", "ia_status"):
        df[c] = df[c].fillna("").astype(str).str.strip().replace({"nan": "", "None": ""})
    return df.reset_index(drop=True)


def _state_code(value):
    text = str(value or "").strip()
    if not text or text.lower() == "nan":
        return ""
    first = re.split(r"[/,;&]", text)[0].strip()
    if len(first) == 2:
        return first.upper()
    return sg.STATE_CODES.get(first.lower(), first.upper()[:2])


def _county_name_key(text):
    t = str(text or "").lower()
    t = re.sub(r"\b(county|parish|borough|census area|municipality)\b", "", t)
    return re.sub(r"[^a-z]", "", t)


def _county_keys(value):
    text = str(value or "")
    if not text or text.lower() == "nan":
        return []
    # LBNL writes "county_state" pairs like "pike_ga, lamar_ga"; others use "/" or ",".
    parts = re.split(r"[/,;&]|\band\b", text)
    keys = []
    for p in parts:
        p = re.sub(r"_[a-z]{2}$", "", p.strip().lower())
        k = _county_name_key(p)
        if k:
            keys.append(k)
    return keys


# ============================================================
# QUEUE SOURCES
# ============================================================

def gridstatus_problem():
    """Why gridstatus cannot be used here, or None when it imports fine.

    The package can be listed in requirements.txt and still fail to import (a dependency
    version clash during the Streamlit Cloud build), so report the real error, not a guess."""
    try:
        import gridstatus  # noqa: F401
        return None
    except ModuleNotFoundError as exc:
        if getattr(exc, "name", "") == "gridstatus":
            return ("gridstatus is not installed on this deployment. Check that requirements.txt in the GitHub repo "
                    "lists 'gridstatus', then use Manage app → Reboot app in Streamlit Cloud.")
        return f"gridstatus is installed but a package it needs is missing: {exc}"
    except Exception as exc:
        return f"gridstatus is installed but failed to import: {type(exc).__name__}: {str(exc)[:200]}"


def load_gridstatus_queue(iso):
    """Live queue from gridstatus; raises with a readable message on failure."""
    problem = gridstatus_problem()
    if problem:
        raise RuntimeError(problem)
    import gridstatus
    cls = getattr(gridstatus, GRIDSTATUS_CLASS[iso], None)
    if cls is None:
        raise RuntimeError(f"gridstatus has no {iso} class in this version.")
    raw = cls().get_interconnection_queue()
    return normalize_queue(raw, f"{iso} interconnection queue (live, via gridstatus)")


# SPP publishes its active generator-interconnection requests as a CSV (the same file
# gridstatus reads), so SPP works without gridstatus.
SPP_ACTIVE_CSV = "https://opsportal.spp.org/Studies/GenerateActiveCSV"
SPP_QUEUE_PAGE = "https://opsportal.spp.org/Studies/GIRequests"


def load_spp_direct():
    import requests

    r = requests.get(SPP_ACTIVE_CSV, headers=sg.HEADERS, timeout=90)
    r.raise_for_status()
    text = r.content.decode("utf-8-sig", errors="replace")
    lines = text.splitlines()
    header = next((i for i, ln in enumerate(lines[:15])
                   if "interconnection" in ln.lower() and ("state" in ln.lower() or "capacity" in ln.lower())), None)
    if header is None:
        raise RuntimeError("SPP's queue file did not have the expected columns (SPP may have changed its format).")
    raw = pd.read_csv(io.StringIO("\n".join(lines[header:])), dtype=str)
    raw.columns = [str(c).strip() for c in raw.columns]
    raw = raw.dropna(how="all")
    if raw.empty:
        raise RuntimeError("SPP's queue file was empty.")
    src = f"SPP active interconnection requests (live from opsportal.spp.org, {datetime.now():%Y-%m-%d})"
    q = normalize_queue(raw, src)
    q.attrs["source"] = src
    return q


def load_live_queue(iso):
    """Best live source for each ISO, with a fallback where one exists."""
    if iso == "ERCOT":
        return load_ercot_gis_queue()
    if iso == "SPP":
        try:
            return load_spp_direct()
        except Exception as direct_exc:
            try:
                return load_gridstatus_queue("SPP")
            except Exception as gs_exc:
                raise RuntimeError(f"SPP's queue file could not be read ({str(direct_exc)[:150]}), and the gridstatus "
                                   f"fallback failed too ({str(gs_exc)[:200]}). Open {SPP_QUEUE_PAGE}, export the "
                                   "list and choose 'Upload a queue file'.") from gs_exc
    return load_gridstatus_queue(iso)


ERCOT_GIS_RTID = 15933
ERCOT_DOC_LIST = "https://www.ercot.com/misapp/servlets/IceDocListJsonWS"
ERCOT_DOWNLOAD = "https://www.ercot.com/misdownload/servlets/mirDownload"
ERCOT_FUEL = {"SOL": "Solar", "WIN": "Wind", "GAS": "Gas", "NUC": "Nuclear", "COA": "Coal", "HYD": "Hydro",
              "BIO": "Biomass", "GEO": "Geothermal", "OTH": "Other", "PET": "Petroleum"}
ERCOT_TECH = {"PV": "Photovoltaic", "WT": "Wind turbine", "BA": "Battery storage", "CC": "Combined cycle",
              "GT": "Combustion turbine", "CE": "Internal combustion engine", "ST": "Steam turbine",
              "HY": "Hydro", "OT": "Other"}


def ercot_gis_documents():
    import time
    import requests
    r = requests.get(ERCOT_DOC_LIST, params={"reportTypeId": ERCOT_GIS_RTID, "_": int(time.time() * 1000)},
                     headers=sg.HEADERS, timeout=30)
    r.raise_for_status()
    docs = ((r.json().get("ListDocsByRptTypeRes") or {}).get("DocumentList")) or []
    out = []
    for d in docs:
        doc = d.get("Document", d)
        name = str(doc.get("ConstructedName", ""))
        if "gis_report" in name.lower() or "gis" in name.lower():
            out.append({"id": doc.get("DocID"), "name": name, "published": str(doc.get("PublishDate", ""))})
    if not out:
        raise RuntimeError("ERCOT did not list any GIS report documents.")
    return sorted(out, key=lambda d: d["published"], reverse=True)


def _read_gis_workbook(content):
    import zipfile
    try:
        xls = pd.ExcelFile(io.BytesIO(content))
    except Exception:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            inner = next(n for n in z.namelist() if n.lower().endswith((".xlsx", ".xls")))
            xls = pd.ExcelFile(io.BytesIO(z.read(inner)))
    sheet = next((s for s in xls.sheet_names if "large gen" in s.lower()), None) or \
        next(s for s in xls.sheet_names if "project details" in s.lower())
    raw = pd.read_excel(xls, sheet_name=sheet, header=None)
    hdr = next(i for i in range(min(80, len(raw)))
               if {"inr", "projectname"} <= {_key(v) for v in raw.iloc[i].tolist() if pd.notna(v)})
    df = raw.iloc[hdr + 1:].copy()
    df.columns = [str(c).strip() for c in raw.iloc[hdr].tolist()]
    df = df[df["INR"].astype(str).str.match(r"^\d{2}INR\d{3,5}", na=False)]
    return df, sheet


def load_ercot_gis_queue():
    """ERCOT Generator Interconnection Status report, straight from ERCOT's public MIS (no API key)."""
    import requests
    doc = ercot_gis_documents()[0]
    r = requests.get(ERCOT_DOWNLOAD, params={"doclookupId": doc["id"]}, headers=sg.HEADERS, timeout=60)
    r.raise_for_status()
    df, sheet = _read_gis_workbook(r.content)
    col = lambda *names: _pick(df, names)
    fuel = df[col("Fuel")].astype(str).str.strip().str.upper() if col("Fuel") else pd.Series("", index=df.index)
    tech = df[col("Technology")].astype(str).str.strip().str.upper() if col("Technology") else pd.Series("", index=df.index)
    gen_type = [("Storage" if t == "BA" else ERCOT_FUEL.get(f, f)) + " - " + ERCOT_TECH.get(t, t) for f, t in zip(fuel, tech)]
    sync = pd.to_datetime(df[col("Approved for Synchronization")], errors="coerce") if col("Approved for Synchronization") else None
    ia = pd.to_datetime(df[col("IA Signed")], errors="coerce") if col("IA Signed") else None
    phase = df[col("GIM Study Phase")].astype(str) if col("GIM Study Phase") else pd.Series("", index=df.index)
    status = ["Operational" if (sync is not None and pd.notna(x)) else "Active" for x in (sync if sync is not None else [None] * len(df))]
    ia_txt = [("IA signed " + x.strftime("%Y-%m-%d")) if (ia is not None and pd.notna(x)) else p
              for x, p in zip(ia if ia is not None else [None] * len(df), phase)]
    shaped = pd.DataFrame({
        "Queue ID": df["INR"], "Project Name": df[col("Project Name")],
        "Interconnecting Entity": df[col("Interconnecting Entity")] if col("Interconnecting Entity") else "",
        "County": df[col("County")] if col("County") else "", "State": "TX",
        "Interconnection Location": df[col("POI Location")] if col("POI Location") else "",
        "Generation Type": gen_type,
        "Capacity (MW)": df[col("Capacity (MW)", "Capacity MW")] if col("Capacity (MW)", "Capacity MW") else None,
        "Status": status,
        "Queue Date": df[col("Screening Study Started")] if col("Screening Study Started") else None,
        "Proposed Completion Date": df[col("Projected COD")] if col("Projected COD") else None,
        "IA Status": ia_txt,
        "CDR Zone": df[col("CDR Reporting Zone")] if col("CDR Reporting Zone") else "",
    })
    q = normalize_queue(shaped, f"ERCOT GIS report ({doc['name']}, published {doc['published'][:10]})")
    q["cdr_zone"] = shaped["CDR Zone"].astype(str).values
    q.attrs["source"] = f"ERCOT Generator Interconnection Status report, published {doc['published'][:10]}"
    return q


def texas_counties():
    """All 254 Texas county outlines (simplified) from Census TIGERweb, as GeoJSON."""
    import requests
    r = requests.get(TIGER_COUNTIES + "/query", params={
        "where": "STATE='48'", "outFields": "NAME,BASENAME,GEOID", "returnGeometry": "true",
        "outSR": 4326, "maxAllowableOffset": 0.01, "f": "geojson"}, headers=sg.HEADERS, timeout=60)
    r.raise_for_status()
    gj = r.json()
    for f in gj.get("features", []):
        props = f.get("properties") or {}
        props["key"] = _county_name_key(props.get("BASENAME") or props.get("NAME"))
        f["id"] = props.get("GEOID")
    return gj


def repository_queue_files(root=None):
    root = Path(root or Path(__file__).resolve().parent)
    pattern = re.compile(r"(queued.?up|interconnection.?queue|queue)", re.I)
    found = []
    for path in root.glob("*"):
        if path.is_file() and path.suffix.lower() in (".xlsx", ".xls", ".csv") and pattern.search(path.stem):
            found.append(path)
    return sorted(found)


# ============================================================
# NEARBY COUNTIES AND ANALYSIS
# ============================================================

def nearby_counties(site, radius_mi):
    feats, _ = sg.query_layer(TIGER_COUNTIES, site["bbox"], radius_mi,
                              out_fields="NAME,BASENAME,STATE,GEOID", max_records=400,
                              extra={"maxAllowableOffset": 0.003})
    out = []
    for f in feats:
        a = f["attributes"]
        rings = f["geometry"]["parts"]
        d = sg.distance_to_site_mi(site, rings)
        if d is None or d > radius_mi:
            continue
        name = a.get("BASENAME") or a.get("NAME") or ""
        out.append({
            "county": a.get("NAME") or name, "key": _county_name_key(name),
            "state": STATE_FIPS.get(str(a.get("STATE")).zfill(2), ""), "geoid": a.get("GEOID"),
            "distance_mi": round(d, 1), "rings": rings,
        })
    return sorted(out, key=lambda c: c["distance_mi"])


def _sub_tokens(name):
    t = str(name or "").upper()
    t = re.sub(r"\b\d+(\.\d+)?\s*KV\b", " ", t)
    t = re.sub(r"\b(SUBSTATION|SUB|SWITCHING|SWITCHYARD|STATION|SS|TAP|SW|POI|KV|THE)\b", " ", t)
    return re.findall(r"[A-Z]{3,}|\d+", t)


def match_poi(queue, substations):
    """Map each nearby substation to queue rows whose POI text contains all its name tokens."""
    poi_norm = queue["poi"].str.upper().fillna("")
    matches = {}
    for s in substations:
        tokens = _sub_tokens(s["name"])
        if not any(len(tok) >= 4 and tok.isalpha() for tok in tokens) or "UNKNOWN" in tokens:
            continue
        hit = pd.Series(True, index=queue.index)
        for tok in tokens:
            hit &= poi_norm.str.contains(r"\b" + re.escape(tok) + r"\b", regex=True, na=False)
        if hit.any():
            matches[s["name"]] = {"substation": s, "index": list(queue.index[hit])}
    return matches


def analyse_queue(queue, site, dd, counties):
    loc = dd.get("location") or {}
    site_state = loc.get("state_code") or ""
    states = {c["state"] for c in counties} | {site_state}
    county_lookup = {(c["state"], c["key"]): c for c in counties}

    def in_area(row):
        if row["state"] and row["state"] not in states:
            return None
        for k in row["county_keys"]:
            c = county_lookup.get((row["state"] or site_state, k))
            if c is None and not row["state"]:
                c = next((cc for cc in counties if cc["key"] == k), None)
            if c:
                return c
        return None

    area = queue.apply(in_area, axis=1)
    queue = queue.assign(county_match=area.map(lambda c: c["county"] if c else ""),
                         county_dist=area.map(lambda c: c["distance_mi"] if c else None))
    subs = (dd.get("substations") or {}).get("items", [])
    poi = match_poi(queue, subs)
    poi_hits = {i: name for name, m in poi.items() for i in m["index"]}
    queue["poi_match"] = queue.index.map(lambda i: poi_hits.get(i, ""))
    nearby = queue[(queue["county_match"] != "") | (queue["poi_match"] != "")].copy()

    def mw(frame, status=None):
        f = frame if status is None else frame[frame["status"] == status]
        return float(f["mw"].sum(skipna=True))

    active = nearby[nearby["status"] == "Active"]
    resolved = nearby[nearby["status"].isin(["Withdrawn", "Operational"])]
    state_q = queue[queue["state"] == site_state] if site_state else queue
    state_resolved = state_q[state_q["status"].isin(["Withdrawn", "Operational"])]

    def wd_rate(frame):
        return round(float(100 * (frame["status"] == "Withdrawn").sum() / len(frame)), 1) if len(frame) else None

    now = pd.Timestamp(datetime.now())
    ages = (now - active["queue_date"]).dt.days / 365.25
    by_county = []
    for c in counties:
        sub = nearby[nearby["county_match"] == c["county"]]
        by_county.append({
            "county": c["county"], "state": c["state"], "distance_mi": c["distance_mi"],
            "active_n": int((sub["status"] == "Active").sum()), "active_mw": round(mw(sub, "Active"), 1),
            "withdrawn_n": int((sub["status"] == "Withdrawn").sum()),
            "operational_n": int((sub["status"] == "Operational").sum()),
            "operational_mw": round(mw(sub, "Operational"), 1),
        })
    by_poi = []
    for name, m in poi.items():
        sub = queue.loc[m["index"]]
        s = m["substation"]
        by_poi.append({
            "substation": name, "distance_mi": s["distance_mi"], "max_kv": s.get("max_kv"),
            "active_n": int((sub["status"] == "Active").sum()), "active_mw": round(mw(sub, "Active"), 1),
            "withdrawn_n": int((sub["status"] == "Withdrawn").sum()),
            "operational_n": int((sub["status"] == "Operational").sum()),
            "lat": s["lat"], "lon": s["lon"],
        })
    by_poi.sort(key=lambda r: r["distance_mi"])
    tech = (active.groupby("technology")["mw"].agg(["count", "sum"]).reset_index()
            .rename(columns={"count": "projects", "sum": "mw"}).sort_values("mw", ascending=False))
    return {
        "queue_rows": len(queue), "nearby": nearby, "active": active,
        "metrics": {
            "active_n": len(active), "active_mw": round(mw(active), 1),
            "active_storage_mw": round(float(active[active["technology"].str.contains("Storage")]["mw"].sum()), 1),
            "operational_mw": round(mw(nearby, "Operational"), 1),
            "withdrawn_n": int((nearby["status"] == "Withdrawn").sum()),
            "withdrawal_rate_area": wd_rate(resolved),
            "withdrawal_rate_state": wd_rate(state_resolved),
            "median_age_yr": round(float(ages.median()), 1) if ages.notna().any() else None,
            "poi_matched_n": int((nearby["poi_match"] != "").sum()),
            "state_active_mw": round(mw(state_q, "Active"), 1),
        },
        "by_county": sorted(by_county, key=lambda r: r["distance_mi"]),
        "by_poi": by_poi,
        "tech": tech,
    }


def findings(analysis, radius_mi, source):
    m = analysis["metrics"]
    out = [f"Queue source: {source}. {analysis['queue_rows']:,} records were screened."]
    out.append(f"Within {radius_mi} miles (by county) or at nearby substations: {m['active_n']} active requests "
               f"totalling {m['active_mw']:,.0f} MW, of which {m['active_storage_mw']:,.0f} MW includes storage.")
    if m["withdrawal_rate_area"] is not None:
        line = f"Withdrawal rate among resolved nearby requests: {m['withdrawal_rate_area']}%"
        if m["withdrawal_rate_state"] is not None:
            line += f" (state-wide {m['withdrawal_rate_state']}%)."
        out.append(line)
    if m["median_age_yr"] is not None:
        out.append(f"Median age of active nearby requests: {m['median_age_yr']} years since queue entry.")
    if analysis["by_poi"]:
        top = max(analysis["by_poi"], key=lambda r: r["active_mw"])
        out.append(f"{len(analysis['by_poi'])} nearby substations appear as a POI in the queue. Most contested: "
                   f"{top['substation']} ({top['distance_mi']} mi) with {top['active_mw']:,.0f} MW active.")
    else:
        out.append("No queue POI names matched substations near the site (names often differ between datasets).")
    out.append("Queued MW shows competition for grid capacity; it is not available capacity and many requests withdraw.")
    return out


def report_section(analysis, radius_mi, source):
    act = analysis["active"].sort_values(["county_dist", "mw"], ascending=[True, False]).head(40)
    return {
        "title": "I - Interconnection queue near the site",
        "paragraphs": findings(analysis, radius_mi, source),
        "tables": [
            {"title": "Queue activity by county", "sheet": "I - Queue by County",
             "columns": ["County", "State", "Dist (mi)", "Active", "Active MW", "Withdrawn", "Operational", "Operational MW"],
             "rows": [[r["county"], r["state"], r["distance_mi"], r["active_n"], r["active_mw"], r["withdrawn_n"],
                       r["operational_n"], r["operational_mw"]] for r in analysis["by_county"]]},
            {"title": "Nearby substations named as a POI in the queue", "sheet": "I - POI Competition",
             "columns": ["Substation", "Dist (mi)", "Max kV", "Active", "Active MW", "Withdrawn", "Operational"],
             "rows": [[r["substation"], r["distance_mi"], r["max_kv"], r["active_n"], r["active_mw"], r["withdrawn_n"],
                       r["operational_n"]] for r in analysis["by_poi"]]},
            {"title": "Active requests nearby (closest counties first)", "sheet": "I - Active Queue Nearby",
             "columns": ["Queue ID", "Project", "Technology", "MW", "County", "POI", "Queue date", "Proposed COD", "IA / study status"],
             "rows": [[r["queue_id"], r["project"], r["technology"], r["mw"], r["county"], r["poi"],
                       r["queue_date"].strftime("%Y-%m-%d") if pd.notna(r["queue_date"]) else "",
                       r["cod"].strftime("%Y-%m-%d") if pd.notna(r["cod"]) else "", r["ia_status"]]
                      for _, r in act.iterrows()]},
        ],
    }


# ============================================================
# STREAMLIT UI
# ============================================================

STATUS_BADGE = {"Active": "🟢 Active", "Withdrawn": "⚪ Withdrawn", "Operational": "🔵 Operational",
                "Suspended": "🟠 Suspended", "Unknown": "◽ Unknown"}
TECH_COLORS = {"Solar": "#F2A900", "Storage": "#8E44AD", "Solar + Storage": "#E8392D", "Wind": "#2F80ED",
               "Wind + Storage": "#16A085", "Gas": "#5D6D7E", "Nuclear": "#34495E", "Hydro": "#1ABC9C",
               "Other": "#95A5A6", "Unknown": "#BDC3C7", "Load": "#7F8C8D"}


def _write_i_section(site=None):
    """Report section I = capacity feasibility (if computed) + queue analysis (if loaded)."""
    import streamlit as st
    import signal_site_ui as ui
    import signal_project as sp
    f = st.session_state.get("signal_capacity_feasibility")
    res = st.session_state.get("signal_i_result")
    site = site or ui.get_active_site()
    paras, tables = [], []
    if f:
        paras += sp.report_lines(f)
        tables.append(sp.report_table(f))
    if res and site and res.get("site_geom") == site["geometry"]:
        q = report_section(res["analysis"], res["radius"], res["source"])
        paras += q["paragraphs"]
        tables += q["tables"]
    if paras:
        ui.set_extra_section("I", {"title": "I - Interconnection: capacity feasibility & queue", "paragraphs": paras,
                                   "tables": tables})


def _kpi_cards(items):
    import streamlit as st
    cells = "".join(
        f'<div style="background:#FFFFFF;border:1px solid #E7E0DB;border-radius:12px;padding:10px 14px">'
        f'<div style="font-size:11px;font-weight:700;letter-spacing:.6px;color:#6B6F76;text-transform:uppercase">{lab}</div>'
        f'<div style="font-size:22px;font-weight:800;color:#171923;margin-top:2px">{val}</div>'
        f'<div style="font-size:11.5px;color:#6B6F76">{sub}</div></div>' for lab, val, sub in items)
    st.markdown(f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:8px 0 14px">'
                f'{cells}</div>', unsafe_allow_html=True)


def queue_table(frame):
    """Display-ready queue table."""
    now = pd.Timestamp(datetime.now())
    t = pd.DataFrame({
        "Status": frame["status"].map(lambda s: STATUS_BADGE.get(s, s)),
        "Queue ID": frame["queue_id"], "Project": frame["project"], "Developer": frame["developer"],
        "Technology": frame["technology"], "MW": frame["mw"],
        "County": frame["county"].str.title(), "Distance (mi)": frame["county_dist"],
        "POI (as filed)": frame["poi"], "Matches nearby substation": frame["poi_match"].replace("", None),
        "Queue date": frame["queue_date"], "Proposed COD": frame["cod"],
        "Years in queue": ((now - frame["queue_date"]).dt.days / 365.25).round(1).where(frame["status"] == "Active"),
        "Study / IA status": frame["ia_status"], "Utility / TO": frame["utility"],
    })
    order = {"Active": 0, "Suspended": 1, "Operational": 2, "Withdrawn": 3, "Unknown": 4}
    t["_o"] = frame["status"].map(order).fillna(9).values
    t = t.sort_values(["_o", "Distance (mi)", "MW"], ascending=[True, True, False], na_position="last").drop(columns="_o")
    t = t.replace({"": None, "nan": None, "Nan": None})
    return t.dropna(axis=1, how="all")


def render_signal_i(site, dd):
    import folium
    import plotly.express as px
    import plotly.graph_objects as go
    import streamlit as st
    from streamlit_folium import st_folium

    import signal_project as sp
    import signal_site_ui as ui

    if not site:
        return
    if not dd:
        st.info("Run **site due diligence** in S first; this tab uses the site's county and nearby substations.")
        return
    res_now = st.session_state.get("signal_i_result")
    i_res = res_now if res_now and res_now.get("site_geom") == site["geometry"] else None

    # ---------- 1. Project capacity feasibility ----------
    sp.render_capacity_feasibility(site, dd, i_res)
    _write_i_section(site)

    # ---------- 2. Queue ----------
    st.markdown('<div class="section-title">2 · Interconnection queue around this site</div>', unsafe_allow_html=True)
    loc = dd.get("location") or {}
    st_code = loc.get("state_code") or ""
    isos = ISO_FOR_STATE.get(st_code, [])
    repo_files = repository_queue_files()
    sources = ([f"Live {iso} queue" for iso in isos] + [f"Repository file: {p.name}" for p in repo_files] + ["Upload a queue file"])
    c1, c2, c3 = st.columns([1.5, 1.2, 0.8])
    with c1:
        source_choice = st.selectbox("Queue source", sources, key="signal_i_source")
    with c2:
        radius = st.select_slider("Counties within", [10, 25, 50, 75], value=25, key="signal_i_radius",
                                  format_func=lambda v: f"{v} miles")
    with c3:
        st.write("")
        run = st.button("Reload queue", key="signal_i_run", use_container_width=True)
    if st_code in NON_RTO_NOTE and not any(s.startswith("Repository") for s in sources):
        st.info(NON_RTO_NOTE[st_code] + " Place Berkeley Lab's Queued Up workbook beside app.py (name containing "
                "'queued_up') to load it automatically.")
    upload = None
    if source_choice == "Upload a queue file":
        upload = st.file_uploader("Queue file (CSV or Excel)", type=["csv", "xlsx", "xls"], key="signal_i_upload",
                                  help="Any queue export with project, county, state, POI, MW and status columns.")

    changed = bool(i_res) and (i_res.get("radius") != radius or i_res.get("source_choice") != source_choice)
    sig = (source_choice, radius, json.dumps(site["geometry"])[:500])
    auto = (source_choice.startswith("Live ") or source_choice.startswith("Repository")) and (not i_res or changed) \
        and st.session_state.get("signal_i_failed") != sig
    loaded = False
    if run or auto or (upload is not None and (not i_res or changed)):
        try:
            with st.spinner("Loading the queue and nearby counties…"):
                if source_choice.startswith("Live "):
                    iso = source_choice.replace("Live ", "").replace(" queue", "")
                    if iso == "PJM":
                        try:
                            key = str(st.secrets.get("PJM_API_KEY", "")).strip()
                            if key:
                                os.environ["PJM_API_KEY"] = key
                        except Exception:
                            pass
                    queue = _cached_live(iso)
                    source = queue.attrs.get("source") or f"{iso} interconnection queue (live, {datetime.now():%Y-%m-%d})"
                elif source_choice.startswith("Repository file: "):
                    path = next(p for p in repo_files if p.name == source_choice.split(": ", 1)[1])
                    queue = normalize_queue(read_queue_file(path.name, path.read_bytes()), path.name)
                    source = f"{path.name} (repository file)"
                else:
                    if upload is None:
                        st.warning("Choose a queue file first.")
                        return
                    queue = normalize_queue(read_queue_file(upload.name, upload.getvalue()), upload.name)
                    source = f"{upload.name} (uploaded)"
                counties = _cached_counties(json.dumps(site["geometry"], sort_keys=True), radius)
                analysis = analyse_queue(queue, site, dd, counties)
            st.session_state["signal_i_result"] = {"site_geom": site["geometry"], "analysis": analysis, "counties": counties,
                                                   "radius": radius, "source": source, "source_choice": source_choice,
                                                   "loaded": datetime.now().strftime("%Y-%m-%d %H:%M")}
            _write_i_section(site)
            st.session_state.pop("signal_i_failed", None)
            loaded = True
        except Exception as exc:
            st.session_state["signal_i_failed"] = sig
            st.error(f"Could not load the queue: {exc}")
            if source_choice.startswith("Live "):
                st.caption("Live queues come from ISO websites and occasionally fail or change format. "
                           "Retry later, or use a repository or uploaded file.")
    if loaded:
        st.rerun()  # refresh the feasibility score above with the queue
    if not i_res:
        return
    a, counties = i_res["analysis"], i_res["counties"]
    m = a["metrics"]
    nearby = a["nearby"]
    st.caption(f"Source: {i_res['source']} · loaded {i_res.get('loaded', '')} · {a['queue_rows']:,} requests screened · "
               f"counties within {i_res['radius']} mi plus any request whose POI names a substation near the site")

    stor = m["active_storage_mw"]
    _kpi_cards([
        ("Active requests", f"{m['active_n']:,}", "in nearby counties / POIs"),
        ("Active capacity", f"{m['active_mw']:,.0f} MW", f"{stor:,.0f} MW include storage"),
        ("Already operating", f"{m['operational_mw']:,.0f} MW", "from this queue, nearby"),
        ("Withdrawal rate", f"{m['withdrawal_rate_area']}%" if m["withdrawal_rate_area"] is not None else "n/a",
         f"state-wide {m['withdrawal_rate_state']}%" if m["withdrawal_rate_state"] is not None else "of resolved requests"),
        ("Median time in queue", f"{m['median_age_yr']} yrs" if m["median_age_yr"] is not None else "n/a", "active requests"),
        ("Nearby POIs in queue", f"{len(a['by_poi'])}", f"{m['poi_matched_n']} requests matched by name"),
    ])

    t1, t2, t3, t4, t5 = st.tabs(["📋 Queue", "🗺️ Map", "📊 Trends", "🔌 POI competition", "🧭 By county"])
    with t1:
        f1, f2, f3, f4 = st.columns([1.2, 1.4, 1.2, 1.2])
        with f1:
            stats = st.multiselect("Status", list(STATUS_BADGE), default=["Active"], key="signal_i_f_status")
        with f2:
            techs = st.multiselect("Technology", sorted(nearby["technology"].unique()), key="signal_i_f_tech",
                                   placeholder="All technologies")
        with f3:
            ctys = st.multiselect("County", sorted(c for c in nearby["county_match"].unique() if c), key="signal_i_f_county",
                                  placeholder="All nearby counties")
        with f4:
            q = st.text_input("Search", key="signal_i_f_q", placeholder="Project, developer, POI, queue ID")
        g1, g2 = st.columns([2, 1])
        with g1:
            only_poi = st.toggle("Only requests at substations near the site", key="signal_i_f_poi")
        with g2:
            mw_min = st.number_input("Minimum MW", min_value=0.0, value=0.0, step=10.0, key="signal_i_f_mw")
        v = nearby
        if stats:
            v = v[v["status"].isin(stats)]
        if techs:
            v = v[v["technology"].isin(techs)]
        if ctys:
            v = v[v["county_match"].isin(ctys)]
        if only_poi:
            v = v[v["poi_match"] != ""]
        if mw_min:
            v = v[v["mw"].fillna(0) >= mw_min]
        if q.strip():
            text = (v["project"] + " " + v["developer"] + " " + v["poi"] + " " + v["queue_id"]).str.lower()
            v = v[text.str.contains(re.escape(q.strip().lower()), na=False)]
        tbl = queue_table(v)
        st.markdown(f"**{len(tbl):,} requests · {v['mw'].sum():,.0f} MW**")
        cc = st.column_config
        st.dataframe(tbl, hide_index=True, use_container_width=True, height=min(640, 42 + 35 * max(len(tbl), 3)),
                     column_config={
                         "Status": cc.TextColumn(width="small"),
                         "Project": cc.TextColumn(width="medium"),
                         "MW": cc.ProgressColumn("MW", format="%.0f", min_value=0,
                                                 max_value=float(max(nearby["mw"].max() or 1, 1))),
                         "Distance (mi)": cc.NumberColumn(format="%.0f", help="Distance from the site to the request's county"),
                         "Queue date": cc.DateColumn(format="MMM YYYY"),
                         "Proposed COD": cc.DateColumn(format="MMM YYYY"),
                         "Years in queue": cc.NumberColumn(format="%.1f"),
                         "POI (as filed)": cc.TextColumn(width="medium"),
                     })
        st.download_button("Download this view (CSV)", tbl.to_csv(index=False).encode("utf-8"),
                           file_name="signal_I_queue_view.csv", mime="text/csv", key="signal_i_dl")
        st.caption("Queued MW is competition for grid capacity, not available capacity; many requests withdraw.")
    with t2:
        fmap = folium.Map(location=list(site["centroid"]), zoom_start=9, tiles=sg.LIGHT_TILES, attr=sg.LIGHT_ATTR, control_scale=True)
        max_mw = max([r["active_mw"] for r in a["by_county"]] + [1])
        cstats = {r["county"]: r for r in a["by_county"]}
        cg = folium.FeatureGroup(name="Counties: active queue MW")
        for c in counties:
            r = cstats.get(c["county"], {})
            share = (r.get("active_mw", 0) or 0) / max_mw
            color = "#FDECEA" if share == 0 else "#F7B3AB" if share < 0.33 else "#EE6F61" if share < 0.66 else "#C1121F"
            folium.Polygon([(y, x) for ring in c["rings"][:1] for x, y in ring], color="#8a7f78", weight=1, fill=True,
                           fill_color=color, fill_opacity=0.45,
                           tooltip=f"{c['county']}, {c['state']} · {r.get('active_n', 0)} active · {r.get('active_mw', 0):,.0f} MW").add_to(cg)
        cg.add_to(fmap)
        lg = folium.FeatureGroup(name="Transmission 69 kV+")
        for t in (dd.get("transmission") or {}).get("items", []):
            if (t["voltage_kv"] or 0) >= 69:
                for pth in t["paths"]:
                    folium.PolyLine([(y, x) for x, y in pth], color=ui._kv_color(t["voltage_kv"]), weight=2.5,
                                    tooltip=f"{t['voltage_kv']:.0f} kV · {t['owner']}").add_to(lg)
        lg.add_to(fmap)
        pg = folium.FeatureGroup(name="Substations named as a POI in the queue")
        for r in a["by_poi"]:
            folium.CircleMarker((r["lat"], r["lon"]), radius=6 + min(r["active_mw"], 2000) / 120, color="#050714", weight=1.5,
                                fill=True, fill_color="#E8392D", fill_opacity=0.8,
                                tooltip=f"{r['substation']} · {r['active_n']} active · {r['active_mw']:,.0f} MW · {r['distance_mi']} mi").add_to(pg)
        pg.add_to(fmap)
        ui._site_layer(site).add_to(fmap)
        folium.LayerControl(collapsed=False).add_to(fmap)
        st_folium(fmap, width=None, height=540, key="signal_i_map", returned_objects=[])
        st.caption("Counties shaded by active queue MW; red circles are nearby substations named as a POI, sized by MW. "
                   "ISOs do not publish project coordinates.")
    with t3:
        act = a["active"]
        ch1, ch2 = st.columns(2)
        with ch1:
            if not a["tech"].empty:
                fig = go.Figure(go.Pie(labels=a["tech"]["technology"], values=a["tech"]["mw"], hole=0.55,
                                       marker=dict(colors=[TECH_COLORS.get(t, "#999") for t in a["tech"]["technology"]]),
                                       textinfo="label+percent", hovertemplate="%{label}: %{value:,.0f} MW<extra></extra>"))
                fig.update_layout(title="Active capacity by technology", height=360, showlegend=False,
                                  margin=dict(t=50, b=10, l=10, r=10), paper_bgcolor="#FFFFFF")
                st.plotly_chart(fig, use_container_width=True)
        with ch2:
            cod = act.dropna(subset=["cod"])
            if not cod.empty:
                cod = cod.assign(year=cod["cod"].dt.year.astype(int)).groupby(["year", "technology"])["mw"].sum().reset_index()
                fig = px.bar(cod, x="year", y="mw", color="technology", color_discrete_map=TECH_COLORS,
                             title="Active capacity by proposed COD year", labels={"year": "", "mw": "MW", "technology": ""})
                fig.update_layout(height=360, margin=dict(t=50, b=10, l=10, r=10), paper_bgcolor="#FFFFFF",
                                  plot_bgcolor="#FBF9F7", legend=dict(orientation="h", y=-0.15))
                st.plotly_chart(fig, use_container_width=True)
        qd = nearby.dropna(subset=["queue_date"])
        if not qd.empty:
            qd = qd.assign(year=qd["queue_date"].dt.year.astype(int)).groupby(["year", "status"])["mw"].sum().reset_index()
            fig = px.bar(qd, x="year", y="mw", color="status", title="Requests entering the queue each year, by today's status",
                         color_discrete_map={"Active": "#1A7F4B", "Withdrawn": "#B9B2AC", "Operational": "#2F80ED",
                                             "Suspended": "#E0A100", "Unknown": "#DDD"},
                         labels={"year": "Queue entry year", "mw": "MW", "status": ""})
            fig.update_layout(height=340, margin=dict(t=50, b=10, l=10, r=10), paper_bgcolor="#FFFFFF", plot_bgcolor="#FBF9F7")
            st.plotly_chart(fig, use_container_width=True)
    with t4:
        if a["by_poi"]:
            pdf = pd.DataFrame(a["by_poi"])
            pdf = pd.DataFrame({"Substation": pdf["substation"], "Distance (mi)": pdf["distance_mi"], "kV": pdf["max_kv"],
                                "Active requests": pdf["active_n"], "Active MW": pdf["active_mw"],
                                "Withdrawn": pdf["withdrawn_n"], "Operational": pdf["operational_n"]})
            st.dataframe(pdf, hide_index=True, use_container_width=True, column_config={
                "Active MW": st.column_config.ProgressColumn(format="%.0f MW", min_value=0,
                                                             max_value=float(max(pdf["Active MW"].max(), 1))),
                "kV": st.column_config.NumberColumn(format="%.0f"),
                "Distance (mi)": st.column_config.NumberColumn(format="%.1f")})
            st.caption("Substations near the site whose name appears in a request's POI. More active MW at a POI means more "
                       "projects sharing the same upgrades and study results.")
        else:
            st.info("No queue POI names matched substations near the site (names often differ between datasets).")
    with t5:
        cdf = pd.DataFrame(a["by_county"])
        if not cdf.empty:
            cdf = pd.DataFrame({"County": cdf["county"], "State": cdf["state"], "Distance (mi)": cdf["distance_mi"],
                                "Active": cdf["active_n"], "Active MW": cdf["active_mw"], "Withdrawn": cdf["withdrawn_n"],
                                "Operational": cdf["operational_n"], "Operational MW": cdf["operational_mw"]})
            st.dataframe(cdf, hide_index=True, use_container_width=True, column_config={
                "Active MW": st.column_config.ProgressColumn(format="%.0f MW", min_value=0,
                                                             max_value=float(max(cdf["Active MW"].max(), 1)))})
    st.caption("Capacity feasibility and the queue are added to the site report (rebuild the exports in **S**).")


def _cached_live(iso):
    import streamlit as st

    @st.cache_data(ttl=12 * 3600, show_spinner=False)
    def _load(i):
        # ERCOT and SPP come straight from the ISO's own files; other ISOs use gridstatus.
        return load_live_queue(i)
    return _load(iso)


def _cached_texas_counties():
    import streamlit as st

    @st.cache_data(ttl=30 * 24 * 3600, show_spinner=False)
    def _load():
        return texas_counties()
    return _load()


def _cached_counties(geometry_json, radius):
    import streamlit as st

    @st.cache_data(ttl=24 * 3600, show_spinner=False)
    def _load(g, r):
        site = sg.make_site(json.loads(g))
        return nearby_counties(site, r)
    return _load(geometry_json, radius)


# ============================================================
# ERCOTQueue.com map (Texas)
# ============================================================

ERCOTQUEUE_URL = "https://www.ercotqueue.com/"


def ercotqueue_embeddable(url=ERCOTQUEUE_URL):
    """True if the site's headers allow it inside an iframe, False if blocked, None if unknown."""
    try:
        import requests
        r = requests.get(url, headers=sg.HEADERS, timeout=10, allow_redirects=True)
        xfo = r.headers.get("X-Frame-Options", "").lower()
        csp = r.headers.get("Content-Security-Policy", "").lower()
        if xfo in ("deny", "sameorigin"):
            return False
        if "frame-ancestors" in csp:
            fa = csp.split("frame-ancestors", 1)[1].split(";", 1)[0]
            if "*" not in fa and "streamlit" not in fa:
                return False
        return True
    except Exception:
        return None


def render_ercotqueue_map(site=None):
    """ERCOTQueue.com blocks embedding, so show a branded link card instead of an iframe."""
    import streamlit as st
    where = ""
    if site:
        lat, lon = site["centroid"]
        where = (f'<div style="font-size:12px;color:#6b6570;margin-top:6px;">Your site: {lat:.5f}, {lon:.5f}. '
                 'Search or pan to it on their map.</div>')
    st.markdown(
        f'''<div style="display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;
        border:1px solid #E7E0DB;border-left:4px solid #E8392D;border-radius:14px;padding:16px 18px;
        background:#FFFFFF;margin:6px 0 18px;box-shadow:0 4px 14px rgba(25,20,35,.04);">
          <div style="min-width:240px;flex:1;">
            <div style="font-size:11px;font-weight:800;letter-spacing:1.3px;color:#E8392D;">EXTERNAL MAP</div>
            <div style="font-size:17px;font-weight:750;color:#111526;margin-top:3px;">ERCOT queue map on ERCOTQueue.com</div>
            <div style="font-size:13px;color:#55515A;margin-top:4px;line-height:1.5;">Independent research site tracking every
            ERCOT interconnection request from application to operation, with project pages and developer track records.
            It opens in a new tab because the site does not allow embedding.</div>{where}
          </div>
          <a href="{ERCOTQUEUE_URL}" target="_blank" rel="noopener"
             style="display:inline-block;padding:10px 18px;border-radius:22px;background:#E8392D;color:#FFFFFF !important;
             font-weight:700;font-size:13px;text-decoration:none;white-space:nowrap;">Open ERCOTQueue.com ↗</a>
        </div>''',
        unsafe_allow_html=True,
    )


def render_ercot_queue_overview(site=None, dd=None):
    """ERCOT queue map and analysis (ERCOT GIS report), in the spirit of ERCOTQueue.com."""
    import plotly.express as px
    import plotly.graph_objects as go
    import streamlit as st

    st.markdown("#### ERCOT interconnection queue map")
    try:
        with st.spinner("Loading ERCOT's latest Generator Interconnection Status report…"):
            q = _cached_live("ERCOT")
    except Exception as exc:
        st.warning(f"ERCOT's GIS report could not be loaded right now ({str(exc)[:160]}). Retry in a few minutes.")
        return
    st.caption(q.attrs.get("source", "ERCOT GIS report") + ". Projects are mapped by county, as ERCOT does not publish project coordinates.")
    site_county = _county_name_key(((dd or {}).get("location") or {}).get("county") or "")

    f1, f2, f3 = st.columns([1.1, 1.6, 1.1])
    with f1:
        statuses = st.multiselect("Status", ["Active", "Operational"], default=["Active"], key="signal_ercot_live_status",
                                  help="Active = in the queue. Operational = approved for synchronization.")
    with f2:
        tech_opts = sorted(q["technology"].unique())
        techs = st.multiselect("Technology", tech_opts, key="signal_ercot_live_tech", placeholder="All technologies")
    with f3:
        metric = st.selectbox("Shade counties by", ["Capacity (MW)", "Number of requests"], key="signal_ercot_live_metric")
    view = q[q["status"].isin(statuses)] if statuses else q
    if techs:
        view = view[view["technology"].isin(techs)]

    # Explode multi-county projects so each county gets the request.
    ex = view.explode("county_keys").dropna(subset=["county_keys"])
    by_cty = ex.groupby("county_keys").agg(requests=("queue_id", "count"), mw=("mw", "sum")).reset_index()
    tech_split = ex.pivot_table(index="county_keys", columns="technology", values="mw", aggfunc="sum", fill_value=0)

    try:
        gj = _cached_texas_counties()
    except Exception as exc:
        gj = None
        st.warning(f"Texas county outlines could not be loaded ({str(exc)[:120]}); showing charts only.")
    if gj:
        key_to_geoid = {f["properties"]["key"]: f["id"] for f in gj["features"]}
        name_of = {f["properties"]["key"]: f["properties"].get("BASENAME") or f["properties"].get("NAME") for f in gj["features"]}
        mapped = by_cty[by_cty["county_keys"].isin(key_to_geoid)].copy()
        all_keys = pd.DataFrame({"county_keys": list(key_to_geoid)})
        mapped = all_keys.merge(mapped, on="county_keys", how="left").fillna({"requests": 0, "mw": 0})
        mapped["geoid"] = mapped["county_keys"].map(key_to_geoid)
        mapped["county"] = mapped["county_keys"].map(name_of)

        def mix(k):
            if k not in tech_split.index:
                return "No requests in view"
            row = tech_split.loc[k]
            row = row[row > 0].sort_values(ascending=False)
            return "<br>".join(f"{t}: {v:,.0f} MW" for t, v in row.items()) or "No MW reported"
        mapped["mix"] = mapped["county_keys"].map(mix)
        value_col = "mw" if metric.startswith("Capacity") else "requests"
        center = {"lat": 31.0, "lon": -99.3}
        fig = go.Figure(go.Choroplethmap(
            geojson=gj, locations=mapped["geoid"], z=mapped[value_col], featureidkey="id",
            colorscale=[[0, "#FBF3F1"], [0.15, "#F7C3BB"], [0.4, "#EE7B6C"], [0.7, "#D93429"], [1, "#7A0F0A"]],
            marker_line_width=0.4, marker_line_color="#B9AEA8", marker_opacity=0.82,
            colorbar=dict(title="MW" if value_col == "mw" else "Requests", thickness=12),
            customdata=mapped[["county", "requests", "mw", "mix"]].values,
            hovertemplate="<b>%{customdata[0]} County</b><br>%{customdata[1]:.0f} requests · %{customdata[2]:,.0f} MW"
                          "<br>%{customdata[3]}<extra></extra>",
        )) if hasattr(go, "Choroplethmap") else go.Figure(go.Choroplethmapbox(
            geojson=gj, locations=mapped["geoid"], z=mapped[value_col], featureidkey="id",
            colorscale="Reds", marker_line_width=0.4, marker_opacity=0.82,
            customdata=mapped[["county", "requests", "mw", "mix"]].values,
            hovertemplate="<b>%{customdata[0]} County</b><br>%{customdata[1]:.0f} requests · %{customdata[2]:,.0f} MW<extra></extra>"))
        if site:
            lat, lon = site["centroid"]
            marker_cls = go.Scattermap if hasattr(go, "Scattermap") else go.Scattermapbox
            fig.add_trace(marker_cls(lat=[lat], lon=[lon], mode="markers+text", text=[site["name"]],
                                     textposition="top right", marker=dict(size=14, color="#050714"),
                                     name="Your site", hovertemplate=f"<b>{site['name']}</b><extra></extra>"))
            center = {"lat": lat, "lon": lon}
        layout_key = "map" if hasattr(go, "Choroplethmap") else "mapbox"
        fig.update_layout(**{layout_key: dict(style="white-bg", center=center, zoom=6 if site else 4.6,
                                              layers=[{"below": "traces", "sourcetype": "raster", "sourceattribution": sg.LIGHT_ATTR,
                                                       "source": [sg.LIGHT_TILES]}])},
                          height=620, margin=dict(t=0, b=0, l=0, r=0), showlegend=False, paper_bgcolor="#FBF9F7")
        st.plotly_chart(fig, use_container_width=True, key="signal_ercot_queue_map")

    k = st.columns(5)
    k[0].metric("Requests in view", f"{len(view):,}")
    k[1].metric("Capacity in view", f"{view['mw'].sum() / 1000:,.1f} GW")
    k[2].metric("Storage", f"{view[view['technology'].str.contains('Storage', na=False)]['mw'].sum() / 1000:,.1f} GW")
    if site_county:
        row = by_cty[by_cty["county_keys"] == site_county]
        n = int(row["requests"].iloc[0]) if len(row) else 0
        mw = float(row["mw"].iloc[0]) if len(row) else 0.0
        rank = int((by_cty["mw"] > mw).sum() + 1) if len(row) else None
        k[3].metric("Site's county", f"{n} requests", f"{mw:,.0f} MW", delta_color="off")
        k[4].metric("County rank by MW", f"#{rank} of {len(by_cty)}" if rank else "No requests")

    c1, c2 = st.columns(2)
    with c1:
        tech = view.groupby("technology")["mw"].sum().reset_index().sort_values("mw", ascending=False)
        if not tech.empty:
            fig = px.bar(tech, x="technology", y="mw", title="Capacity by technology",
                         labels={"technology": "", "mw": "MW"}, color_discrete_sequence=["#E8392D"])
            fig.update_layout(height=320, margin=dict(t=50, b=10, l=10, r=10), paper_bgcolor="#FBF9F7", plot_bgcolor="#FBF9F7")
            st.plotly_chart(fig, use_container_width=True)
    with c2:
        cod = view.dropna(subset=["cod"])
        if not cod.empty:
            cod = cod.assign(year=cod["cod"].dt.year.astype(int)).groupby(["year", "technology"])["mw"].sum().reset_index()
            fig = px.bar(cod, x="year", y="mw", color="technology", title="Capacity by projected COD year",
                         labels={"year": "", "mw": "MW", "technology": ""})
            fig.update_layout(height=320, margin=dict(t=50, b=10, l=10, r=10), paper_bgcolor="#FBF9F7", plot_bgcolor="#FBF9F7")
            st.plotly_chart(fig, use_container_width=True)
    if "cdr_zone" in view.columns:
        zone = view.groupby("cdr_zone")["mw"].sum().reset_index()
        zone = zone[~zone["cdr_zone"].isin(["", "nan"])].sort_values("mw", ascending=False)
        if not zone.empty:
            fig = px.bar(zone, x="cdr_zone", y="mw", title="Capacity by ERCOT CDR zone",
                         labels={"cdr_zone": "", "mw": "MW"}, color_discrete_sequence=["#142B49"])
            fig.update_layout(height=300, margin=dict(t=50, b=10, l=10, r=10), paper_bgcolor="#FBF9F7", plot_bgcolor="#FBF9F7")
            st.plotly_chart(fig, use_container_width=True)
    with st.expander("Project list", expanded=False):
        only = st.toggle("Only the site's county", value=bool(site_county), key="signal_ercot_live_county", disabled=not site_county)
        table = view[view["county_keys"].map(lambda ks: site_county in ks)] if (only and site_county) else view
        cols = ["queue_id", "project", "developer", "technology", "mw", "status", "county", "poi", "cdr_zone", "queue_date", "cod", "ia_status"]
        cols = [c for c in cols if c in table.columns]
        st.dataframe(table[cols].sort_values("mw", ascending=False), hide_index=True, use_container_width=True, height=360)
        st.download_button("Download ERCOT queue view (CSV)", table[cols].to_csv(index=False).encode("utf-8"),
                           file_name="ercot_queue_view.csv", mime="text/csv", key="signal_ercot_live_dl")
