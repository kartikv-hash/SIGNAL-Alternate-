"""SIGNAL project definition and capacity feasibility (shared by the I and G tabs).

The user enters the project they want to build (technology, MW, BESS hours). This module:
  * keeps that definition in st.session_state["signal_project"] so I and G use the same numbers;
  * scores whether the entered capacity is feasible on the active site (land, voltage, gen-tie,
    POI headroom after the queue, site constraints);
  * estimates injection / withdrawal headroom at a substation or line tap from public data.

All grid numbers are screening estimates from voltage class, line count, nearby generation and
the interconnection queue. They are not hosting-capacity or power-flow results.

Keep this file beside app.py.
"""

import html
import math

import pandas as pd

try:
    import streamlit as st
except Exception:
    st = None

TECHS = ["Solar", "BESS", "Solar + BESS", "Wind"]
RED = "#E8392D"

# Typical practical transfer per circuit (MW) by voltage class - screening rule of thumb.
KV_MW = [(700, 2500), (450, 1500), (300, 900), (200, 400), (150, 250), (100, 180), (60, 75), (40, 35), (20, 20), (0, 10)]
# Indicative gen-tie cost ($ per mile) by voltage, and point-of-interconnection cost.
GENTIE_PER_MI = [(300, 3_500_000), (200, 2_500_000), (100, 1_800_000), (60, 1_200_000), (0, 600_000)]
POI_COST = {"Substation": 6_000_000, "Line": 12_000_000}
INJECTION_SHARE = 0.35    # share of outlet capacity assumed free for new injection before queue / existing gen
WITHDRAWAL_SHARE = 0.25   # share assumed free for charging (withdrawal)


# ============================================================
# PROJECT DEFINITION
# ============================================================

def default_project(dd=None):
    tech = ((dd or {}).get("technology") or "Solar")
    tech = {"Standalone BESS": "BESS", "Solar + BESS": "Solar + BESS", "Wind": "Wind"}.get(tech, "Solar")
    return {"tech": tech, "mw": 100.0, "bess_mw": 50.0 if tech == "Solar + BESS" else 100.0, "hours": 4,
            "acres_per_mw_solar": 6.0, "acres_per_mw_wind": 40.0}


def get_project(dd=None):
    if st is None:
        return default_project(dd)
    p = st.session_state.get("signal_project")
    if not p:
        p = default_project(dd)
        st.session_state["signal_project"] = p
    return p


def bess_mw(p):
    return p["mw"] if p["tech"] == "BESS" else p.get("bess_mw", 0) if p["tech"] == "Solar + BESS" else 0


def render_project_inputs(dd=None, compact=False):
    """Project inputs. Values live in signal_project so they carry between tabs."""
    p = dict(get_project(dd))
    cols = st.columns([1.2, 1, 1, 1] if not compact else [1, 1, 1, 1])
    with cols[0]:
        p["tech"] = st.selectbox("Project type", TECHS, index=TECHS.index(p["tech"]) if p["tech"] in TECHS else 0,
                                 key="signal_proj_tech")
    with cols[1]:
        p["mw"] = st.number_input("Capacity at POI (MW AC)", min_value=1.0, max_value=5000.0, value=float(p["mw"]),
                                  step=5.0, key="signal_proj_mw")
    with cols[2]:
        if p["tech"] == "Solar + BESS":
            p["bess_mw"] = st.number_input("BESS power (MW)", min_value=1.0, max_value=5000.0,
                                           value=float(p.get("bess_mw") or p["mw"] / 2), step=5.0, key="signal_proj_bess_mw")
        elif p["tech"] == "Solar":
            p["acres_per_mw_solar"] = st.number_input("Solar land use (acres / MWac)", 3.0, 12.0,
                                                      float(p.get("acres_per_mw_solar", 6.0)), 0.5, key="signal_proj_apm")
        elif p["tech"] == "Wind":
            p["acres_per_mw_wind"] = st.number_input("Wind project area (acres / MW)", 10.0, 100.0,
                                                     float(p.get("acres_per_mw_wind", 40.0)), 5.0, key="signal_proj_wapm")
        else:
            st.caption("BESS power = capacity at POI")
    with cols[3]:
        if p["tech"] in ("BESS", "Solar + BESS"):
            p["hours"] = st.selectbox("BESS duration", [1, 2, 4, 6, 8], index=[1, 2, 4, 6, 8].index(p.get("hours", 4))
                                      if p.get("hours", 4) in [1, 2, 4, 6, 8] else 2,
                                      format_func=lambda h: f"{h} hours", key="signal_proj_hours")
        else:
            st.caption(" ")
    st.session_state["signal_project"] = p
    return p


def describe(p):
    if p["tech"] == "BESS":
        return f"{p['mw']:,.0f} MW / {p['mw'] * p['hours']:,.0f} MWh BESS ({p['hours']}-hour)"
    if p["tech"] == "Solar + BESS":
        return f"{p['mw']:,.0f} MWac solar + {p['bess_mw']:,.0f} MW / {p['bess_mw'] * p['hours']:,.0f} MWh BESS"
    return f"{p['mw']:,.0f} MWac {p['tech'].lower()}"


# ============================================================
# GRID RULES OF THUMB
# ============================================================

def kv_rating(kv):
    kv = kv or 0
    return next(mw for lim, mw in KV_MW if kv >= lim)


def min_kv_for(mw):
    """Lowest voltage class that normally takes this injection."""
    if mw <= 20:
        return 23
    if mw <= 80:
        return 69
    if mw <= 250:
        return 115
    if mw <= 500:
        return 230
    return 345


def gentie_cost(kv, miles, kind="Substation"):
    per_mi = next(c for lim, c in GENTIE_PER_MI if (kv or 0) >= lim)
    return per_mi * max(miles, 0.25) + POI_COST.get(kind, POI_COST["Substation"])


def estimate_headroom(kv, lines=None, kind="Substation", existing_gen_mw=0.0, queued_mw=0.0, queued_storage_mw=0.0):
    """Screening injection / withdrawal headroom (MW) at a substation or a line tap."""
    try:
        n = int(float(lines)) if lines not in (None, "", "NOT AVAILABLE") else 2
    except (TypeError, ValueError):
        n = 2
    n = max(2, min(n, 8))
    outlets = (n - 1) if kind == "Substation" else 1
    gross_in = kv_rating(kv) * outlets * INJECTION_SHARE * (1.0 if kind == "Substation" else 1.4)
    gross_out = kv_rating(kv) * outlets * WITHDRAWAL_SHARE * (1.0 if kind == "Substation" else 1.4)
    inj = gross_in - (existing_gen_mw or 0) * 0.5 - (queued_mw or 0) * 0.5
    wdr = gross_out - (queued_storage_mw or 0) * 0.5
    return {"gross_injection": round(gross_in), "injection": round(max(inj, 0)),
            "gross_withdrawal": round(gross_out), "withdrawal": round(max(wdr, 0))}


# ============================================================
# CAPACITY FEASIBILITY
# ============================================================

def required_acres(p):
    if p["tech"] == "Solar":
        return p["mw"] * p.get("acres_per_mw_solar", 6.0)
    if p["tech"] == "Wind":
        return p["mw"] * p.get("acres_per_mw_wind", 40.0)
    b = bess_mw(p)
    bess = b * (0.03 * p.get("hours", 4) + 0.02) + 3  # containers, aisles, project substation, setbacks
    if p["tech"] == "BESS":
        return bess
    return p["mw"] * p.get("acres_per_mw_solar", 6.0) + bess


def buildable_acres(dd):
    site = dd["site"]
    wet = (dd.get("wetlands") or {}).get("acres_in_site") or 0
    flood = (dd.get("flood") or {}).get("sfha_acres") or 0
    lost = min(site["acres"], wet + flood * 0.6)  # flood zones are often usable with elevation / setbacks
    return max(0.0, site["acres"] * 0.90 - lost)    # 10% for roads, setbacks and irregular shape


def queued_at(sub_name, i_result):
    """Active queued MW (and storage MW) whose POI matched this substation in the I tab."""
    if not i_result:
        return 0.0, 0.0, 0
    nb = i_result["analysis"]["nearby"]
    hit = nb[(nb["poi_match"] == sub_name) & (nb["status"] == "Active")]
    st_mw = float(hit[hit["technology"].str.contains("Storage", na=False)]["mw"].sum())
    return float(hit["mw"].sum()), st_mw, int(len(hit))


def poi_options(dd, i_result=None, max_mi=15):
    """Every substation and line near the site as a POI option with headroom estimates."""
    out = []
    for s in (dd.get("substations") or {}).get("items", []):
        if s["distance_mi"] > max_mi or (s.get("max_kv") and s["max_kv"] < 20):
            continue
        q, qs, qn = queued_at(s["name"], i_result)
        h = estimate_headroom(s.get("max_kv"), s.get("lines"), "Substation", 0, q, qs)
        out.append({"kind": "Substation", "name": s["name"], "kv": s.get("max_kv"), "lines": s.get("lines"),
                    "distance_mi": s["distance_mi"], "queued_mw": q, "queued_n": qn, **h})
    seen = set()
    for t in (dd.get("transmission") or {}).get("items", []):
        kv = t.get("voltage_kv")
        if not kv or t["distance_mi"] > max_mi:
            continue
        key = (round(kv), t.get("sub_1"), t.get("sub_2"))
        if key in seen:
            continue
        seen.add(key)
        h = estimate_headroom(kv, None, "Line")
        ends = " - ".join(x for x in [t.get("sub_1"), t.get("sub_2")] if x and x != "NOT AVAILABLE")
        out.append({"kind": "Line", "name": f"{kv:.0f} kV line" + (f" ({ends})" if ends else ""), "kv": kv, "lines": None,
                    "distance_mi": t["distance_mi"], "queued_mw": 0.0, "queued_n": 0, **h})
    return out


def capacity_feasibility(dd, p, i_result=None):
    """0-100 score for building `p` on the active site, with the reasoning behind each part."""
    mw = p["mw"]
    need_kv = min_kv_for(mw)
    parts = []
    # 1. Land (25)
    need_ac = required_acres(p)
    have_ac = buildable_acres(dd)
    ratio = have_ac / need_ac if need_ac else 9
    land = 25 if ratio >= 1.3 else 20 if ratio >= 1.0 else 10 if ratio >= 0.8 else 0
    land_mw = mw * min(ratio, 1.0) if ratio < 1 else None
    parts.append(("Land", land, 25, f"Needs about {need_ac:,.0f} acres; about {have_ac:,.0f} buildable acres on the site "
                                    f"({dd['site']['acres']:,.0f} acres less wetlands, flood zones and a 10% layout allowance)"))
    # 2-4. Best POI for this size
    opts = poi_options(dd, i_result)
    for o in opts:
        o["fits_kv"] = (o["kv"] or 0) >= need_kv
        o["cost"] = gentie_cost(o["kv"], o["distance_mi"], o["kind"])
        o["cost_per_kw"] = o["cost"] / (mw * 1000)
        o["fits_mw"] = o["injection"] >= mw and (bess_mw(p) == 0 or o["withdrawal"] >= bess_mw(p))
        o["rank"] = (0 if o["fits_kv"] else 1, 0 if o["fits_mw"] else 1, o["cost_per_kw"])
    opts.sort(key=lambda o: o["rank"])
    best = opts[0] if opts else None
    if best and best["fits_kv"]:
        d = best["distance_mi"]
        volt = 25 if d <= 2 else 20 if d <= 5 else 12 if d <= 10 else 6
        vtxt = f"{best['name']} ({best['kv']:.0f} kV) is {d} mi away; {mw:,.0f} MW normally needs {need_kv} kV or higher"
    elif best:
        volt = 5
        vtxt = (f"No line or substation of {need_kv} kV+ within 15 mi; best option {best['name']} "
                f"({(best['kv'] or 0):.0f} kV) is undersized for {mw:,.0f} MW")
    else:
        volt, vtxt = 0, "No mapped transmission or substations within 15 mi (run due diligence in S)"
    parts.append(("Voltage & distance", volt, 25, vtxt))
    if best:
        c = best["cost_per_kw"]
        cost = 15 if c <= 50 else 10 if c <= 100 else 5 if c <= 200 else 0
        parts.append(("Interconnection cost", cost, 15,
                      f"Indicative gen-tie + POI cost ${best['cost'] / 1e6:,.1f}M (${c:,.0f}/kW) to {best['name']}"))
        need_w = bess_mw(p)
        r_in = best["injection"] / mw if mw else 0
        head = 20 if r_in >= 1.5 else 14 if r_in >= 1.0 else 6 if r_in >= 0.5 else 0
        if need_w and best["withdrawal"] < need_w:
            head = max(0, head - 6)
        htxt = (f"Estimated injection headroom about {best['injection']:,.0f} MW"
                + (f", withdrawal about {best['withdrawal']:,.0f} MW" if need_w else "")
                + (f" after {best['queued_mw']:,.0f} MW queued at this POI ({best['queued_n']} requests)" if best["queued_mw"] else
                   ("" if i_result else " (queue not loaded yet)")))
        parts.append(("POI headroom vs queue", head, 20, htxt))
    else:
        parts += [("Interconnection cost", 0, 15, "No POI found"), ("POI headroom vs queue", 0, 20, "No POI found")]
    # 5. Site constraints (15) from the S screening score
    sc = (dd.get("score") or {}).get("score")
    site_pts = round(15 * (sc or 50) / 100)
    parts.append(("Site constraints", site_pts, 15, f"S screening score {sc}/100" if sc is not None else "S score not available"))

    score = int(round(sum(x[1] for x in parts)))
    hard_fail = ratio < 0.8 or not (best and best["fits_kv"])
    if hard_fail:
        score = min(score, 44)  # a size the land or the voltage class cannot take is not feasible as entered
    label = "Feasible" if score >= 70 else "Feasible with conditions" if score >= 45 else "Not feasible as sized"
    # Largest size the site and best POI support
    limits = []
    if ratio < 1:
        limits.append(("land", mw * ratio))
    if best:
        limits.append(("POI headroom", best["injection"]))
        kv_cap = [m for lim, m in KV_MW if (best["kv"] or 0) >= lim][0] * 1.2
        limits.append(("voltage class", kv_cap if not best["fits_kv"] else 1e9))
    max_mw = min([v for _, v in limits] + [1e9])
    tips = []
    if ratio < 1:
        tips.append(f"Land limits the site to about {mw * ratio:,.0f} MW; add adjacent parcels or reduce the size.")
    if best and not best["fits_kv"]:
        tips.append(f"Size down to about {kv_cap / 1.2:,.0f} MW for {best['kv']:.0f} kV, or find a {need_kv} kV+ POI.")
    if best and best["injection"] < mw:
        alt = next((o for o in opts if o["fits_kv"] and o["injection"] >= mw), None)
        tips.append(f"Estimated headroom at {best['name']} is below {mw:,.0f} MW"
                    + (f"; {alt['name']} ({alt['distance_mi']} mi, ~{alt['injection']:,.0f} MW) looks better." if alt else "."))
    return {"score": score, "label": label, "parts": parts, "best": best, "options": opts[:8],
            "need_kv": need_kv, "need_acres": need_ac, "have_acres": have_ac,
            "max_mw": None if max_mw >= 1e8 else round(max_mw), "tips": tips, "project": dict(p)}


def report_lines(f):
    p = f["project"]
    lines = [f"Project tested: {describe(p)}. Capacity feasibility score {f['score']}/100 ({f['label']})."]
    lines += [f"{name}: {pts}/{mx} - {why}." for name, pts, mx, why in f["parts"]]
    if f["max_mw"] is not None and f["max_mw"] < p["mw"]:
        lines.append(f"Largest size the site and best POI appear to support: about {f['max_mw']:,.0f} MW.")
    lines += f["tips"]
    lines.append("Headroom and costs are screening estimates from voltage class, line count and the queue; "
                 "confirm with a utility / ISO feasibility study.")
    return lines


def report_table(f):
    return {"title": "Capacity feasibility - POI options", "sheet": "I - Capacity Feasibility",
            "columns": ["POI", "Type", "kV", "Distance (mi)", "Est. injection MW", "Est. withdrawal MW", "Queued MW",
                        "Gen-tie + POI $M", "$/kW", "Voltage OK"],
            "rows": [[o["name"], o["kind"], o["kv"], o["distance_mi"], o["injection"], o["withdrawal"], round(o["queued_mw"]),
                      round(o["cost"] / 1e6, 1), round(o["cost_per_kw"]), "Yes" if o["fits_kv"] else "No"]
                     for o in f["options"]]}


# ============================================================
# UI
# ============================================================

def _color(label):
    return "#1A7F4B" if label == "Feasible" else "#E0A100" if label.startswith("Feasible with") else RED


def render_capacity_feasibility(site, dd, i_result=None):
    st.markdown('<div class="section-title">1 · Your project and whether it fits this site</div>', unsafe_allow_html=True)
    if not site or not dd:
        st.info("Run **site due diligence** in S first.")
        return None
    p = render_project_inputs(dd)
    f = capacity_feasibility(dd, p, i_result)
    st.session_state["signal_capacity_feasibility"] = f
    color = _color(f["label"])
    bars = "".join(
        f'<div style="margin:6px 0"><div style="display:flex;justify-content:space-between;font-size:12.5px;color:#171923">'
        f'<b>{html.escape(n)}</b><span>{pts}/{mx}</span></div>'
        f'<div style="height:7px;background:#F1ECE8;border-radius:4px;overflow:hidden">'
        f'<div style="width:{100 * pts / mx:.0f}%;height:7px;background:{color}"></div></div>'
        f'<div style="font-size:12px;color:#5A5F66;margin-top:2px">{html.escape(why)}</div></div>'
        for n, pts, mx, why in f["parts"])
    maxline = (f'<div style="font-size:13px;margin-top:6px">Largest size this site and its best POI appear to support: '
               f'<b>~{f["max_mw"]:,.0f} MW</b></div>' if f["max_mw"] is not None and f["max_mw"] < p["mw"] else "")
    tips = "".join(f'<li>{html.escape(t)}</li>' for t in f["tips"])
    st.markdown(
        f'<div style="display:grid;grid-template-columns:minmax(200px,260px) 1fr;gap:18px;border:1px solid #E7E0DB;'
        f'border-radius:14px;padding:16px 18px;background:#FFFFFF;color:#171923;margin:6px 0 14px">'
        f'<div style="border-right:1px solid #F0EAE6;padding-right:14px">'
        f'<div style="font-size:11px;font-weight:800;letter-spacing:1.2px;color:{color}">CAPACITY FEASIBILITY</div>'
        f'<div style="font-size:48px;font-weight:800;color:{color};line-height:1.1">{f["score"]}</div>'
        f'<div style="font-size:15px;font-weight:700;color:{color}">{html.escape(f["label"])}</div>'
        f'<div style="font-size:13px;margin-top:8px">{html.escape(describe(p))}</div>'
        f'<div style="font-size:12px;color:#5A5F66;margin-top:4px">Needs {f["need_kv"]} kV+ · ~{f["need_acres"]:,.0f} acres</div>'
        f'{maxline}</div><div>{bars}'
        + (f'<ul style="margin:8px 0 0 18px;font-size:12.5px;color:#171923">{tips}</ul>' if tips else "")
        + '</div></div>', unsafe_allow_html=True)
    if f["options"]:
        with st.expander("POI options for this size (screening estimates)"):
            df = pd.DataFrame([{"POI": o["name"], "Type": o["kind"], "kV": o["kv"], "Distance (mi)": o["distance_mi"],
                                "Est. injection (MW)": o["injection"], "Est. withdrawal (MW)": o["withdrawal"],
                                "Queued at POI (MW)": round(o["queued_mw"]), "Gen-tie + POI ($M)": round(o["cost"] / 1e6, 1),
                                "$/kW": round(o["cost_per_kw"]), "Voltage OK": o["fits_kv"], "Takes full size": o["fits_mw"]}
                               for o in f["options"]])
            st.dataframe(df, hide_index=True, use_container_width=True, column_config={
                "kV": st.column_config.NumberColumn(format="%.0f"),
                "Distance (mi)": st.column_config.NumberColumn(format="%.1f"),
                "Gen-tie + POI ($M)": st.column_config.NumberColumn(format="$%.1fM"),
                "$/kW": st.column_config.NumberColumn(format="$%d")})
            st.caption(f"Headroom = typical transfer for the voltage class × outlets × {int(INJECTION_SHARE * 100)}% "
                       f"(injection) or {int(WITHDRAWAL_SHARE * 100)}% (withdrawal), less half of the MW queued at that POI. "
                       "Gen-tie $/mile: 1.2M (69 kV), 1.8M (115-161 kV), 2.5M (230 kV), 3.5M (345 kV+); POI $6M at a "
                       "substation or $12M for a new switching station on a line. Screening only.")
    return f
