import io
import json
import os
import hashlib
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st
import numpy as np
import folium
import pydeck as pdk
from folium.plugins import Draw, MousePosition
from streamlit_folium import st_folium
from datetime import datetime, timedelta
from fpdf import FPDF

# Companion modules (keep beside app.py):
# - sunstripe_data_sources.py: real FEMA flood / USGS elevation lookups + provenance labels
# - parceled_client.py: Parceled lookup with full-field discovery
from sunstripe_data_sources import apply_verified_site_data, render_provenance_notice
from parceled_client import lookup_parcel


# ============================================================
# SUNSTRIPE SELECT
# Solar | Wind | Battery Energy Storage Systems
# ============================================================

st.set_page_config(
    page_title="Sunstripe SELECT",
    page_icon="S",
    layout="wide",
    initial_sidebar_state="expanded",
)

BG = "#FBF9F7"
NAVY = "#050714"
RED = "#E8392D"
BLACK = "#000000"
WHITE = "#FFFFFF"
LINE = "#E7E0DB"
FONT = "Inter, 'DM Sans', Arial, sans-serif"

TECH_COLORS = {
    "Solar": "#D9A72E",
    "Wind": "#41986A",
    "BESS": "#3979CC",
    "Other": "#89817B",
}

# Transmission-line colors by nominal voltage (kV).
# Requested examples: 138 kV = orange; 240 kV = green.
VOLTAGE_COLORS = {
    34.5: "#17A2B8",  # Teal
    46:   "#5B8E7D",  # Sage
    69:   "#8E44AD",  # Purple
    115:  "#2F80ED",  # Blue
    138:  "#F28C28",  # Orange
    161:  "#D94841",  # Vermilion
    230:  "#6C5CE7",  # Violet
    240:  "#2E8B57",  # Green
    345:  "#C49A00",  # Gold
    500:  "#C1121F",  # Deep red
    765:  "#343A40",  # Charcoal
}
UNKNOWN_VOLTAGE_COLOR = "#777777"
CUSTOM_VOLTAGE_PALETTE = [
    "#008C95", "#AA3377", "#4477AA", "#CC6677", "#228833",
    "#66CCEE", "#AA4499", "#999933", "#332288", "#DDCC77",
]

EIA_PAGE = "https://www.eia.gov/electricity/data/eia860m/index.php"
MAX_UPLOAD_MB = 50

# Plotly renamed the Mapbox Express API to MapLibre in newer releases.
# Select the available API at runtime so the app works across Streamlit Cloud
# environments instead of crashing on px.scatter_mapbox in newer Plotly.
USE_MAPLIBRE_API = hasattr(px, "scatter_map") and hasattr(go, "Scattermap")
MAP_TRACE_CLASS = go.Scattermap if USE_MAPLIBRE_API else go.Scattermapbox
MAP_LAYOUT_KEY = "map" if USE_MAPLIBRE_API else "mapbox"


# ============================================================
# THEME: SUNSTRIPE BLACK, IVORY AND RED
# ============================================================

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=DM+Sans:wght@400;500;600;700&display=swap');

/* One consistent, modern type system across Streamlit widgets and page content. */
html, body, button, input, textarea, select,
[data-testid="stAppViewContainer"] *,
[data-testid="stSidebar"] * {
    font-family: 'Inter', 'DM Sans', Arial, sans-serif !important;
    -webkit-font-smoothing: antialiased;
    text-rendering: optimizeLegibility;
}

/* Keep Streamlit's icon glyphs on their own icon font. */
.material-icons, .material-symbols-rounded, [data-testid="stIconMaterial"] {
    font-family: 'Material Symbols Rounded', 'Material Icons' !important;
}

.stApp {
    background: #FBF9F7;
    color: #000000 !important;
}

.block-container {
    max-width: 1500px;
    padding-top: 1rem;
    padding-bottom: 2rem;
}

#MainMenu, footer {
    visibility: hidden;
}

header[data-testid="stHeader"] {
    background: transparent;
}

/* Main-page typography */
[data-testid="stAppViewContainer"] .main p,
[data-testid="stAppViewContainer"] .main label,
[data-testid="stAppViewContainer"] .main li,
[data-testid="stAppViewContainer"] .main small,
[data-testid="stAppViewContainer"] .main strong {
    color: #000000;
}

/* Sunstripe SELECT header branding */
.topbar {
    background: transparent;
    color: #FFFFFF;
    margin: 0;
    padding: 0;
    border: 0;
}

.brand {
    font-family: 'Inter', 'DM Sans', Arial, sans-serif !important;
    text-align: center;
    font-size: 25px;
    font-weight: 800;
    letter-spacing: -0.7px;
    color: #FFFFFF !important;
    line-height: 1.18;
}

.brand .accent {
    color: #E8392D !important;
}

.brand-tagline {
    text-align: center;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.8px;
    color: #FFFFFF !important;
    text-transform: uppercase;
    margin-top: 6px;
}

/* SIGNAL sits directly under the tagline, centered inside the same navy band. */
.st-key-signal_header {
    width: calc(100% + 2rem) !important;
    max-width: none !important;
    box-sizing: border-box !important;
    margin: -1rem -1rem 1.35rem -1rem !important;
    padding: 22px 24px 10px !important;
    background: #050714 !important;
    border-bottom: 2px solid #E8392D !important;
}

.st-key-signal_header [data-testid="stMarkdownContainer"] {
    background: transparent !important;
}

.st-key-signal_header div[data-testid="stRadio"] {
    display: block !important;
    width: 100% !important;
    max-width: none !important;
    box-sizing: border-box !important;
    margin: 10px 0 0 !important;
    padding: 0 !important;
    background: transparent !important;
    border: 0 !important;
}

.st-key-signal_header div[data-testid="stRadio"] > label {
    display: none !important;
}

.st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] {
    display: flex !important;
    width: 100% !important;
    justify-content: center !important;
    align-items: center !important;
    flex-direction: row !important;
    flex-wrap: nowrap !important;
    gap: clamp(12px, 2vw, 24px) !important;
    padding: 0 !important;
}

.st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] label {
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    min-width: 30px !important;
    margin: 0 !important;
    padding: 7px 10px !important;
    border-radius: 9px !important;
    cursor: pointer !important;
    color: #FFFFFF !important;
    font-size: 16px !important;
    font-weight: 800 !important;
    line-height: 1.2 !important;
    background: transparent !important;
    box-shadow: none;
    transition: background .2s ease, color .2s ease, transform .2s ease !important;
}

/* Remove every visual part of Streamlit's radio control; keep the clickable labels. */
.st-key-signal_header div[data-testid="stRadio"] input[type="radio"],
.st-key-signal_header div[data-testid="stRadio"] label [data-baseweb="radio"],
.st-key-signal_header div[data-testid="stRadio"] label > div:first-child,
.st-key-signal_header div[data-testid="stRadio"] label svg {
    display: none !important;
}

.st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] label p,
.st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] label span,
.st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] label [data-testid="stMarkdownContainer"] {
    color: #FFFFFF !important;
    font-size: 16px !important;
    font-weight: 800 !important;
    margin: 0 !important;
    line-height: 1.2 !important;
}

.st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] label:has(input:checked) {
    color: #FF3B35 !important;
    background: rgba(255, 59, 53, .13) !important;
    box-shadow: inset 0 -3px 0 #FF3B35 !important;
}

.st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] label:has(input:checked) p,
.st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] label:has(input:checked) span {
    color: #FF3B35 !important;
}

.st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] label:hover {
    background: rgba(255,255,255,.10) !important;
    transform: translateY(-1px);
}

/* Main heading */
.eyebrow {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1.5px;
    text-transform: uppercase;
    color: #E8392D !important;
    margin: 5px 0 12px;
}

.hero {
    font-family: 'Inter', 'DM Sans', Arial, sans-serif !important;
    font-size: clamp(32px, 3.4vw, 43px);
    font-weight: 700;
    font-style: normal;
    line-height: 1.18;
    letter-spacing: -1.2px;
    color: #E8392D !important;
    margin: 10px 0 14px;
}

.subtitle {
    font-size: 15px;
    font-weight: 400;
    line-height: 1.7;
    color: #000000 !important;
    max-width: 900px;
    margin-bottom: 24px;
}

/* KPI cards */
.kpi-card {
    background: rgba(255,255,255,0.75);
    border: 1px solid #E7E0DB;
    padding: 17px 18px;
    min-height: 100px;
    border-radius: 2px;
}

.kpi-value {
    font-size: 28px;
    font-weight: 700;
    line-height: 1.25;
    color: #E8392D !important;
    overflow-wrap: anywhere;
}

.kpi-label {
    font-size: 12px;
    font-weight: 500;
    color: #000000 !important;
    margin-top: 8px;
    line-height: 1.5;
}

.section-title {
    font-size: 16px;
    font-weight: 700;
    color: #000000 !important;
    border-top: 1px solid #E7E0DB;
    padding-top: 18px;
    margin-top: 22px;
    margin-bottom: 12px;
}

.pill-row {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    margin: 14px 0 20px;
}

.pill {
    border: 1px solid #E7E0DB;
    border-radius: 20px;
    padding: 7px 12px;
    background: #FFFDFA;
    color: #000000 !important;
    font-size: 12px;
    font-weight: 500;
}

/* Visible tabs */
.stTabs [data-baseweb="tab-list"] {
    gap: 22px;
    border-bottom: 1px solid #E7E0DB;
}

.stTabs [data-baseweb="tab"] {
    font-family: 'Inter', 'DM Sans', Arial, sans-serif !important;
    font-size: 13px;
    font-weight: 600;
    background: transparent;
    border-radius: 0;
    padding: 12px 0;
    color: #000000 !important;
}

.stTabs [data-baseweb="tab"] p,
.stTabs [data-baseweb="tab"] span {
    color: #000000 !important;
    font-size: 13px !important;
}

.stTabs [aria-selected="true"],
.stTabs [aria-selected="true"] p,
.stTabs [aria-selected="true"] span {
    color: #E8392D !important;
}

/* Metrics */
div[data-testid="stMetric"] {
    background: rgba(255,255,255,0.75);
    border: 1px solid #E7E0DB;
    border-radius: 2px;
    padding: 14px;
}

div[data-testid="stMetricLabel"],
div[data-testid="stMetricLabel"] * {
    color: #000000 !important;
}

div[data-testid="stMetricValue"] {
    font-family: 'Inter', 'DM Sans', Arial, sans-serif !important;
    font-size: 26px;
    font-weight: 700;
    color: #E8392D !important;
}

/* Buttons */
.stButton button,
.stDownloadButton button {
    font-family: 'Inter', 'DM Sans', Arial, sans-serif !important;
    font-size: 13px;
    font-weight: 600;
    border-radius: 22px;
    border: 1px solid #E8392D;
    color: #E8392D !important;
    background: transparent;
}

.stButton button:hover,
.stDownloadButton button:hover {
    background: #E8392D !important;
    color: #FFFFFF !important;
}

/* Captions, dataframes and labels */
div[data-testid="stCaptionContainer"],
div[data-testid="stCaptionContainer"] *,
div[data-testid="stWidgetLabel"],
div[data-testid="stWidgetLabel"] *,
div[data-testid="stMarkdownContainer"] p,
div[data-testid="stMarkdownContainer"] li {
    color: #000000 !important;
}

div[data-testid="stDataFrame"] {
    border: 1px solid #E7E0DB;
}

.stApp input, .stApp textarea {
    font-family: 'Inter', 'DM Sans', Arial, sans-serif !important;
    color: #000000 !important;
}

.stApp input::placeholder,
.stApp textarea::placeholder {
    color: #000000 !important;
    opacity: 0.7;
}

/* Sunstripe AI chat: readable input, soft borders and warm, friendly message cards. */
div[data-testid="stChatInput"] {
    background: #FFFFFF !important;
    border: 1px solid #E7DCD5 !important;
    border-radius: 18px !important;
    box-shadow: 0 10px 28px rgba(25, 20, 35, 0.09) !important;
    padding: 5px 8px !important;
    transition: border-color .18s ease, box-shadow .18s ease;
}
div[data-testid="stChatInput"]:focus-within {
    border-color: #E8392D !important;
    box-shadow: 0 0 0 3px rgba(232, 57, 45, 0.12), 0 10px 28px rgba(25, 20, 35, 0.08) !important;
}
div[data-testid="stChatInput"] > div,
div[data-testid="stChatInput"] [data-baseweb="textarea"] {
    background: transparent !important;
    border: 0 !important;
    box-shadow: none !important;
}
div[data-testid="stChatInput"] textarea {
    background: transparent !important;
    color: #171923 !important;
    caret-color: #E8392D !important;
    font-family: 'Inter', 'DM Sans', Arial, sans-serif !important;
    font-size: 14px !important;
    line-height: 1.5 !important;
}
div[data-testid="stChatInput"] textarea::placeholder {
    color: #777681 !important;
    opacity: 1 !important;
}
div[data-testid="stChatInput"] button {
    background: #E8392D !important;
    color: #FFFFFF !important;
    border: 0 !important;
    border-radius: 12px !important;
    min-width: 38px !important;
    min-height: 38px !important;
    transition: transform .16s ease, background .16s ease;
}
div[data-testid="stChatInput"] button:hover {
    background: #C92C24 !important;
    transform: translateY(-1px);
}
div[data-testid="stChatMessage"] {
    border: 1px solid #EEE4DE;
    border-radius: 18px;
    background: #FFFFFF;
    padding: 14px 17px;
    margin: 10px 0;
    box-shadow: 0 4px 14px rgba(25, 20, 35, 0.035);
}
/* Keep all AI response content readable on the white chat card, especially tables. */
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"],
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] p,
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] li,
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] span,
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] strong,
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] em,
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] h1,
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] h2,
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] h3,
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] h4,
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] td,
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] th {
    color: #171923 !important;
}
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] table {
    color: #171923 !important;
    border-collapse: collapse !important;
}
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] th {
    background: #F3F4F6 !important;
    color: #111827 !important;
    font-weight: 700 !important;
}
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] td,
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] th {
    border-bottom: 1px solid #E5E7EB !important;
    padding: 8px 10px !important;
}
div[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] a {
    color: #B42318 !important;
}
div[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-assistant"]) {
    background: linear-gradient(135deg, #FFFFFF 0%, #FFF9F5 100%);
    border-color: #F0E4DD;
}
div[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) {
    background: #FFF1EB;
    border-color: #F2D4C9;
}
.stButton button {
    transition: transform .16s ease, box-shadow .16s ease, background .16s ease;
}
.stButton button:hover {
    transform: translateY(-1px);
    box-shadow: 0 5px 13px rgba(232, 57, 45, 0.12);
}

hr {
    border-color: #E7E0DB;
}

/* Dark sidebar */
section[data-testid="stSidebar"] {
    background: #050714;
    border-right: 1px solid #272936;
}

section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3,
section[data-testid="stSidebar"] p,
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] span,
section[data-testid="stSidebar"] small,
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"],
section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] {
    color: #FFFFFF !important;
}

section[data-testid="stSidebar"] hr {
    border-color: #343542;
}

section[data-testid="stSidebar"] input {
    background: #FFFFFF !important;
    color: #000000 !important;
}

.footer {
    text-align: center;
    color: #000000 !important;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 1px;
    padding: 10px 0;
}

/* Sunstripe AI welcome card and starter prompts. */
.ss-ai-hero {
    display: flex;
    align-items: flex-start;
    gap: 18px;
    position: relative;
    overflow: hidden;
    background: linear-gradient(115deg, #FFF1E9 0%, #FFFAF6 56%, #F6F4FB 100%);
    border: 1px solid #F0DED5;
    border-top: 3px solid #E8392D;
    border-radius: 22px;
    padding: 22px 24px 20px;
    margin: 6px 0 14px;
    box-shadow: 0 10px 30px rgba(42, 28, 34, 0.045);
}
.ss-ai-hero::after {
    content: "";
    position: absolute;
    width: 170px;
    height: 170px;
    border-radius: 50%;
    right: -50px;
    top: -82px;
    background: rgba(232, 57, 45, 0.065);
    pointer-events: none;
}
.ss-ai-orb {
    display: flex;
    align-items: center;
    justify-content: center;
    flex: 0 0 48px;
    width: 48px;
    height: 48px;
    border-radius: 16px;
    color: #FFFFFF !important;
    font-size: 25px;
    background: linear-gradient(145deg, #F54C3F 0%, #D52D25 100%);
    box-shadow: 0 7px 17px rgba(232, 57, 45, 0.22);
}
.ss-ai-copy { min-width: 0; flex: 1; }
.ss-ai-eyebrow {
    font-size: 10px;
    font-weight: 800;
    line-height: 1.4;
    letter-spacing: 1.55px;
    color: #D93429 !important;
    margin: 1px 0 6px;
}
.ss-ai-eyebrow span { color: #B9A39A !important; padding: 0 4px; }
.ss-ai-title {
    font-size: clamp(21px, 2.2vw, 27px);
    font-weight: 750;
    line-height: 1.24;
    letter-spacing: -0.75px;
    color: #111526 !important;
    margin: 0 0 7px;
}
.ss-ai-description {
    max-width: 800px;
    color: #55515A !important;
    font-size: 13px;
    line-height: 1.65;
}
.ss-ai-tags { display: flex; gap: 7px; flex-wrap: wrap; margin-top: 13px; }
.ss-ai-tags span {
    padding: 5px 10px;
    border: 1px solid rgba(221, 205, 197, .88);
    border-radius: 999px;
    background: rgba(255,255,255,.72);
    color: #39343A !important;
    font-size: 11px;
    font-weight: 600;
    white-space: nowrap;
}
.ss-ai-live {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    flex: 0 0 auto;
    margin: 2px 0 0 auto;
    padding: 7px 10px;
    border: 1px solid #D8E9D9;
    border-radius: 999px;
    background: rgba(255,255,255,.75);
    color: #386846 !important;
    font-size: 10px;
    font-weight: 700;
    white-space: nowrap;
}
.ss-ai-live-dot {
    display: inline-block;
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: #38A169;
    box-shadow: 0 0 0 3px rgba(56,161,105,.12);
}

/* SIGNAL navigation styles are scoped to .st-key-signal_header above so other radio widgets remain unchanged. */

@media (max-width: 768px) {
    .brand { font-size: 22px; }
    .st-key-signal_header { padding: 20px 12px 9px !important; }
    .st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] { gap: 7px !important; }
    .st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] label { min-width: 26px !important; padding: 7px 8px !important; }
    .st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] label p,
    .st-key-signal_header div[data-testid="stRadio"] div[role="radiogroup"] label span { font-size: 14px !important; }
    .hero { font-size: 32px; letter-spacing: -0.7px; }
    .subtitle { font-size: 14px; }
    .ss-ai-hero { padding: 17px 15px; gap: 12px; border-radius: 18px; }
    .ss-ai-orb { flex-basis: 40px; width: 40px; height: 40px; border-radius: 13px; }
    .ss-ai-live { display: none; }
    .ss-ai-title { font-size: 21px; }
    .ss-ai-description { font-size: 12px; }
    .ss-ai-tags { gap: 5px; }
    .ss-ai-tags span { font-size: 10px; padding: 4px 8px; }
}
</style>
""", unsafe_allow_html=True)


# ============================================================
# PLOTLY THEME
# ============================================================

def style_chart(fig):
    fig.update_layout(
        template="plotly_white",
        font=dict(family=FONT, size=13, color=BLACK),
        title=dict(
            font=dict(family=FONT, size=16, color=BLACK),
            x=0,
            xanchor="left",
        ),
        legend=dict(
            font=dict(family=FONT, size=12, color=BLACK),
            title=dict(font=dict(family=FONT, size=12, color=BLACK)),
            bgcolor="rgba(251,249,247,0)",
        ),
        paper_bgcolor=BG,
        plot_bgcolor=BG,
        margin=dict(t=65, b=40, l=45, r=25),
        hoverlabel=dict(
            bgcolor=WHITE,
            font=dict(family=FONT, size=12, color=BLACK),
            bordercolor=LINE,
        ),
    )

    fig.update_xaxes(
        title_font=dict(family=FONT, size=12, color=BLACK),
        tickfont=dict(family=FONT, size=12, color=BLACK),
        automargin=True,
        showline=True,
        linecolor=LINE,
        showgrid=False,
        zeroline=False,
    )

    fig.update_yaxes(
        title_font=dict(family=FONT, size=12, color=BLACK),
        tickfont=dict(family=FONT, size=12, color=BLACK),
        automargin=True,
        showgrid=True,
        gridcolor=LINE,
        zeroline=False,
    )

    return fig


# ============================================================
# COLUMN NORMALIZATION
# ============================================================

def column_key(value):
    return re.sub(r"[^a-z0-9]+", "", str(value).lower())


def check_upload_size(upload):
    if upload is not None and upload.size > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"Upload must be smaller than {MAX_UPLOAD_MB} MB.")


# ============================================================
# STANDARDIZE ASSET DATA
# This function is used by ALL data sources.
# It always creates technology_display.
# ============================================================

def standardize_assets(
    data,
    source_name="User dataset",
    source_url="",
):
    df = data.copy()

    # Preserve input field names while cleaning whitespace.
    df.columns = [
        str(c).strip().replace("\n", " ")
        for c in df.columns
    ]

    lookup = {}
    for col in df.columns:
        lookup.setdefault(column_key(col), col)

    def find_column(candidates):
        for candidate in candidates:
            found = lookup.get(column_key(candidate))
            if found is not None:
                return found
        return None

    aliases = {
        "plant_name": [
            "plant name", "plant_name", "project name",
            "project_name", "facility name", "facility_name", "name",
        ],
        "state": [
            "plant state", "state", "state name",
            "plant state abbreviation",
        ],
        "county": ["county", "plant county", "county name"],
        "plant_code": ["plant code", "plant id", "plant_id"],
        "generator_id": ["generator id", "generator"],
        "entity_name": [
            "entity name", "utility name", "operator", "owner",
        ],
        "entity_id": ["entity id", "utility id"],
        "producer_type": ["plant producer type", "producer type"],
        "technology_group": [
            "technology group", "technology_group", "technology",
            "technology type", "energy type", "fuel type",
        ],
        "technology_display": ["technology_display", "technology display"],
        "energy_source_code": ["energy source code", "energy source"],
        "prime_mover_code": ["prime mover code", "prime mover"],
        "nameplate_capacity_mw": [
            "nameplate capacity (mw)", "nameplate capacity mw",
            "nameplate_capacity_mw", "capacity (mw)", "capacity_mw",
            "nameplate mw", "mw",
        ],
        "net_summer_capacity_mw": [
            "net summer capacity (mw)", "net summer capacity mw",
        ],
        "energy_capacity_mwh": [
            "energy capacity mwh", "energy_capacity_mwh",
            "storage capacity mwh", "nameplate energy capacity mwh",
            "nameplate_energy_capacity_mwh",
        ],
        "status": [
            "status", "operating status", "lifecycle status",
            "lifecycle group", "lifecycle_group", "project status",
        ],
        "operating_year": ["operating year"],
        "operating_month": ["operating month"],
        "planned_operating_year": ["planned operating year", "planned year"],
        "planned_operating_month": ["planned operating month", "planned month"],
        "latitude": [
            "plant latitude", "latitude", "plant_latitude", "lat",
        ],
        "longitude": [
            "plant longitude", "longitude", "plant_longitude", "lon", "lng",
        ],
    }

    # Save a supplied preclassified technology field before rebuilding it.
    supplied_technology_display = None
    display_col = find_column(["technology_display", "technology display"])

    if display_col is not None:
        supplied_technology_display = df[display_col].copy()

    # Build the standard fields. Never rely on a column already being present.
    for standard, candidates in aliases.items():
        if standard == "technology_display":
            continue

        original = find_column(candidates)

        if standard not in df.columns and original is not None:
            df[standard] = df[original]

    defaults = {
        "plant_name": "Unnamed asset",
        "state": "Unknown",
        "county": "Unknown",
        "plant_code": None,
        "generator_id": None,
        "entity_name": "Not reported",
        "entity_id": None,
        "producer_type": "Not reported",
        "technology_group": "Unknown",
        "energy_source_code": "",
        "prime_mover_code": "",
        "nameplate_capacity_mw": None,
        "net_summer_capacity_mw": None,
        "energy_capacity_mwh": None,
        "status": "Not reported",
        "operating_year": None,
        "operating_month": None,
        "planned_operating_year": None,
        "planned_operating_month": None,
        "latitude": None,
        "longitude": None,
    }

    for col, default in defaults.items():
        if col not in df.columns:
            df[col] = default

    numeric_columns = [
        "nameplate_capacity_mw",
        "net_summer_capacity_mw",
        "energy_capacity_mwh",
        "latitude",
        "longitude",
        "operating_year",
        "operating_month",
        "planned_operating_year",
        "planned_operating_month",
    ]

    for col in numeric_columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    for col in [
        "plant_name",
        "state",
        "county",
        "entity_name",
        "technology_group",
        "status",
    ]:
        df[col] = df[col].fillna("Unknown").astype(str).str.strip()

    # Technology classification using the reported technology, fuel code,
    # prime mover and any supplied preclassified technology.
    technology = df["technology_group"].fillna("").astype(str).str.lower()
    energy = df["energy_source_code"].fillna("").astype(str).str.lower()
    mover = df["prime_mover_code"].fillna("").astype(str).str.lower()

    is_bess = (
        technology.str.contains(r"battery|storage|bess", regex=True)
        | mover.str.fullmatch("ba", na=False)
        | energy.str.fullmatch("mwh", na=False)
    )

    is_wind = (
        technology.str.contains("wind", na=False)
        | energy.str.fullmatch("wnd", na=False)
        | energy.str.fullmatch("wds", na=False)
    )

    is_solar = (
        technology.str.contains(
            r"solar|photovoltaic|concentrat|solar pv",
            regex=True,
        )
        | energy.str.fullmatch("sun", na=False)
        | mover.str.fullmatch("pv", na=False)
    )

    # IMPORTANT: technology_display is ALWAYS explicitly created here.
    df["technology_display"] = "Other"
    df.loc[is_solar, "technology_display"] = "Solar"
    df.loc[is_wind, "technology_display"] = "Wind"
    df.loc[is_bess, "technology_display"] = "BESS"

    # Preserve recognized labels supplied by the source.
    if supplied_technology_display is not None:
        supplied = (
            supplied_technology_display
            .reindex(df.index)
            .fillna("")
            .astype(str)
            .str.strip()
            .str.lower()
        )

        supplied_mapping = {
            "solar": "Solar",
            "pv": "Solar",
            "wind": "Wind",
            "bess": "BESS",
            "battery": "BESS",
            "battery storage": "BESS",
            "storage": "BESS",
            "other": "Other",
        }

        mapped = supplied.map(supplied_mapping)
        valid = mapped.notna()
        df.loc[valid, "technology_display"] = mapped[valid]

    # Assign provenance.
    df["source_dataset"] = source_name
    df["source_url"] = source_url or ""

    df = df.reset_index(drop=True)

    # Stable within this loaded dataset; unique even for repeated plant IDs.
    plant = df["plant_code"].fillna("").astype(str)
    generator = df["generator_id"].fillna("").astype(str)

    df["record_id"] = [
        f"{plant.iloc[i]}-{generator.iloc[i]}-{i}"
        for i in range(len(df))
    ]

    return df


# ============================================================
# CSV / EXCEL INPUT
# ============================================================

@st.cache_data
def load_repository_csv():
    raw = pd.read_csv("renewable_asset_register.csv")

    # FIX: repository CSV must go through the same standardizer
    # as uploads and the EIA data before filtering.
    return standardize_assets(
        raw,
        source_name="Repository CSV",
    )


def load_uploaded_file(upload):
    check_upload_size(upload)
    filename = upload.name.lower()

    if filename.endswith(".csv"):
        raw = pd.read_csv(upload)
    elif filename.endswith(".xlsx"):
        raw = pd.read_excel(upload, engine="openpyxl")
    elif filename.endswith(".xls"):
        raw = pd.read_excel(upload, engine="xlrd")
    else:
        raise ValueError("Please upload a CSV, XLSX or XLS file.")

    return standardize_assets(
        raw,
        source_name=f"Uploaded: {upload.name}",
    )


# ============================================================
# OPTIONAL EIA DOWNLOAD
# Only runs when the user explicitly selects EIA live inventory.
# ============================================================

def detect_workbook_engine(content):
    if content.startswith(b"PK"):
        return "openpyxl"

    if content.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
        return "xlrd"

    return None


@st.cache_data(ttl=24 * 60 * 60, show_spinner=False)
def download_eia_inventory():
    headers = {
        "User-Agent": "Mozilla/5.0 SunstripeLocationIntelligence/1.0",
        "Accept": "*/*",
        "Referer": EIA_PAGE,
    }

    page_response = requests.get(
        EIA_PAGE,
        headers=headers,
        timeout=20,
    )
    page_response.raise_for_status()

    hrefs = re.findall(
        r"""href\s*=\s*["']([^"']+\.(?:xlsx|xls|zip)(?:\?[^"']*)?)["']""",
        page_response.text,
        flags=re.IGNORECASE,
    )

    candidates = []

    for href in hrefs:
        url = urljoin(EIA_PAGE, href)

        if (
            any(ext in url.lower() for ext in [".xlsx", ".xls", ".zip"])
            and url not in candidates
        ):
            candidates.append(url)

    if not candidates:
        raise RuntimeError(
            "No Excel or ZIP workbook links were detected on the EIA page."
        )

    errors = []

    for url in candidates[:8]:
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=45,
            )
            response.raise_for_status()
            content = response.content

            if not content:
                raise ValueError("Download is empty.")

            # If EIA links to a ZIP archive, locate an Excel workbook within it.
            if zipfile.is_zipfile(io.BytesIO(content)):
                with zipfile.ZipFile(io.BytesIO(content)) as archive:
                    excel_files = [
                        name for name in archive.namelist()
                        if name.lower().endswith((".xlsx", ".xls"))
                        and not name.startswith("__MACOSX/")
                    ]

                    if not excel_files:
                        raise ValueError(
                            "ZIP archive contains no Excel workbook."
                        )

                    # Prefer generator-related workbook names.
                    excel_files.sort(
                        key=lambda name: (
                            "generator" not in name.lower(),
                            name.lower(),
                        )
                    )

                    content = archive.read(excel_files[0])

            engine = detect_workbook_engine(content)

            if engine is None:
                content_type = response.headers.get(
                    "Content-Type", "unknown"
                )
                preview = content[:100].decode(
                    "utf-8", errors="replace"
                ).replace("\n", " ")

                raise ValueError(
                    "Response is not a recognized Excel file. "
                    f"Content-Type={content_type}; preview={preview[:80]}"
                )

            # Verify format before returning the bytes.
            pd.ExcelFile(io.BytesIO(content), engine=engine)

            return content, url, engine

        except Exception as exc:
            errors.append(
                f"{url}: {type(exc).__name__}: {exc}"
            )

    raise RuntimeError(
        "Could not download a readable EIA workbook.\n"
        + "\n".join(errors)
    )


def find_header_row(df):
    for i in range(min(40, len(df))):
        values = [
            column_key(value)
            for value in df.iloc[i].tolist()
            if pd.notna(value)
        ]

        has_plant = any("plantname" in value for value in values)
        has_generator = any("generatorid" in value for value in values)
        has_technology = any("technology" in value for value in values)
        has_capacity = any("capacity" in value for value in values)

        if has_plant and (
            has_generator or has_technology or has_capacity
        ):
            return i

    return None


def parse_eia_workbook(content, engine):
    excel = pd.ExcelFile(
        io.BytesIO(content),
        engine=engine,
    )

    frames = []

    for sheet in excel.sheet_names:
        raw = pd.read_excel(
            io.BytesIO(content),
            sheet_name=sheet,
            header=None,
            engine=engine,
        )

        if raw.empty:
            continue

        header_row = find_header_row(raw)

        if header_row is None:
            continue

        headers = [
            str(value).strip() if pd.notna(value)
            else f"unnamed_{i}"
            for i, value in enumerate(raw.iloc[header_row].tolist())
        ]

        table = raw.iloc[header_row + 1:].copy()
        table.columns = headers
        table = table.dropna(how="all")

        table = table[
            [
                col for col in table.columns
                if not str(col).lower().startswith("unnamed")
            ]
        ].copy()

        if not table.empty:
            table["EIA Workbook Sheet"] = sheet
            frames.append(table)

    if not frames:
        raise RuntimeError(
            "The workbook opened, but no recognizable generator table "
            "was found. The workbook layout may have changed."
        )

    return pd.concat(frames, ignore_index=True, sort=False)


@st.cache_data(ttl=24 * 60 * 60, show_spinner=False)
def load_eia_assets():
    content, workbook_url, engine = download_eia_inventory()

    raw = parse_eia_workbook(content, engine)

    normalized = standardize_assets(
        raw,
        source_name="EIA-860M monthly inventory",
        source_url=workbook_url,
    )

    normalized = normalized[
        normalized["technology_display"].isin(["Solar", "Wind", "BESS"])
    ].copy()

    if normalized.empty:
        raise RuntimeError(
            "No Solar, Wind or BESS records were recognized in the workbook."
        )

    return normalized, workbook_url


# ============================================================
# TRANSMISSION GRID LINE INGESTION AND VOLTAGE STYLING
# Supports GeoJSON LineString/MultiLineString and CSV lines with
# a GeoJSON/WKT geometry field or from/to endpoint coordinates.
# ============================================================

def normalize_voltage_kv(raw_value):
    """Return a display label such as '138 kV' from kV or volt values."""
    if raw_value is None or pd.isna(raw_value):
        return "Unknown kV"

    text = str(raw_value).strip()
    if not text or text.lower() in {"nan", "none", "null", "unknown", "n/a"}:
        return "Unknown kV"

    # Handle multiple voltage values by using the first reported value.
    # Example: '138000;230000' -> 138 kV. Review multi-voltage assets at source.
    match = re.search(r"[-+]?\d+(?:\.\d+)?", text.replace(",", " "))
    if not match:
        return "Unknown kV"

    try:
        value = float(match.group(0))
    except ValueError:
        return "Unknown kV"

    # Most GIS datasets store voltage in volts (e.g. 138000 V); others store kV.
    if abs(value) >= 1000:
        value /= 1000.0

    if value <= 0 or value > 1500:
        return "Unknown kV"

    if abs(value - round(value)) < 0.15:
        value = int(round(value))
        return f"{value} kV"

    return f"{value:g} kV"


def voltage_value_from_label(label):
    match = re.search(r"\d+(?:\.\d+)?", str(label))
    return float(match.group(0)) if match else float("inf")


def build_voltage_color_map(labels):
    """Provide a distinct, stable color for each voltage level in the upload."""
    labels = set(labels)
    color_map = {}
    if "Unknown kV" in labels:
        color_map["Unknown kV"] = UNKNOWN_VOLTAGE_COLOR
    custom_labels = []

    for label in labels:
        value = voltage_value_from_label(label)
        if value == float("inf"):
            continue

        matched_key = next(
            (key for key in VOLTAGE_COLORS if abs(float(key) - value) < 0.15),
            None,
        )
        if matched_key is not None:
            color_map[label] = VOLTAGE_COLORS[matched_key]
        else:
            custom_labels.append(label)

    custom_labels.sort(key=lambda x: (voltage_value_from_label(x), x))
    for i, label in enumerate(custom_labels):
        color_map[label] = CUSTOM_VOLTAGE_PALETTE[i % len(CUSTOM_VOLTAGE_PALETTE)]

    return color_map


def iter_line_segments(geometry):
    """Yield coordinate sequences from GeoJSON line geometries."""
    if not isinstance(geometry, dict):
        return

    geom_type = geometry.get("type", "")
    coordinates = geometry.get("coordinates")

    if geom_type == "LineString" and isinstance(coordinates, list):
        yield coordinates
    elif geom_type == "MultiLineString" and isinstance(coordinates, list):
        for segment in coordinates:
            yield segment
    elif geom_type == "GeometryCollection":
        for child in geometry.get("geometries", []):
            yield from iter_line_segments(child)
    elif geom_type == "Feature":
        yield from iter_line_segments(geometry.get("geometry", {}))


def clean_coordinate_segment(coordinates):
    """Validate GeoJSON coordinate tuples [longitude, latitude, ...]."""
    if not isinstance(coordinates, (list, tuple)):
        return None

    clean = []
    for point in coordinates:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            continue
        try:
            lon, lat = float(point[0]), float(point[1])
        except (TypeError, ValueError):
            continue
        if -180 <= lon <= 180 and -90 <= lat <= 90:
            clean.append((lon, lat))

    return clean if len(clean) >= 2 else None


def parse_wkt_linestring(value):
    """Parse WKT LINESTRING and MULTILINESTRING values from grid CSVs."""
    if not isinstance(value, str):
        return []
    text = value.strip()
    upper = text.upper()
    if not (upper.startswith("LINESTRING") or upper.startswith("MULTILINESTRING")):
        return []

    # Split a MULTILINESTRING into its component coordinate groups without
    # breaking on commas inside each group. This intentionally supports the
    # common 2D GIS form used by transmission datasets.
    body_start = text.find("(")
    body_end = text.rfind(")")
    if body_start < 0 or body_end <= body_start:
        return []
    body = text[body_start + 1:body_end].strip()
    groups = []
    if upper.startswith("LINESTRING"):
        groups = [body.strip().strip("()").strip()]
    else:
        depth = 0
        start = None
        for i, char in enumerate(body):
            if char == "(":
                if depth == 0:
                    start = i + 1
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0 and start is not None:
                    groups.append(body[start:i])
                    start = None
        if not groups:
            groups = [body.replace("(", "").replace(")", "")]

    output = []
    for group in groups:
        points = []
        for pair in group.split(","):
            numbers = re.findall(r"[-+]?\d+(?:\.\d+)?", pair)
            if len(numbers) >= 2:
                # WKT GIS convention: x=longitude, y=latitude.
                points.append((float(numbers[0]), float(numbers[1])))
        if len(points) >= 2:
            output.append(points)
    return output


def find_voltage_column(columns):
    # Prefer explicit kV / voltage fields over unrelated fields.
    normalized = [(column_key(c), c) for c in columns]
    priorities = ["voltagekv", "nominalvoltage", "operatingvoltage", "voltage", "kv", "volts"]
    for wanted in priorities:
        for key, original in normalized:
            if key == wanted or (wanted == "voltage" and key.startswith("voltage")):
                return original
    for key, original in normalized:
        if "voltage" in key or key.endswith("kv"):
            return original
    return None


def _read_grid_source(source, filename=None):
    """Read a path, Streamlit upload, or bytes into (filename, content)."""
    if isinstance(source, (str, Path)):
        path = Path(source)
        return filename or path.name, path.read_bytes()
    if isinstance(source, (bytes, bytearray)):
        return filename or "grid_data.bin", bytes(source)
    name = filename or getattr(source, "name", "grid_data.csv")
    if hasattr(source, "seek"):
        source.seek(0)
    content = source.read()
    if hasattr(source, "seek"):
        source.seek(0)
    return name, content


def _voltage_from_properties(properties, fallback_text=""):
    """Read voltage from a property field, with a label/name fallback."""
    properties = properties or {}
    col = find_voltage_column(properties.keys())
    if col is not None and properties.get(col) not in (None, ""):
        candidate = properties.get(col)
        if pd.notna(candidate) and str(candidate).strip():
            return candidate

    for key, value in properties.items():
        key_norm = column_key(key)
        if ("voltage" in key_norm or key_norm.endswith("kv") or key_norm == "volts") and value not in (None, ""):
            if pd.notna(value) and str(value).strip():
                return value

    text = str(fallback_text or "")
    match = re.search(r"(?i)(\d+(?:\.\d+)?)\s*k\s*v\b", text)
    if match:
        return match.group(1) + " kV"
    # KML layer names occasionally encode voltage in volts, e.g. 138000.
    match = re.search(r"(?<!\d)(\d{4,6})(?!\d)", text)
    if match:
        value = int(match.group(1))
        if 10000 <= value <= 800000:
            return value
    return None


def _parse_kml_coordinates(text):
    """Parse KML coordinates: lon,lat[,alt] whitespace separated."""
    points = []
    if not text:
        return points
    for token in text.strip().split():
        parts = token.split(",")
        if len(parts) < 2:
            continue
        try:
            points.append((float(parts[0]), float(parts[1])))
        except (TypeError, ValueError):
            continue
    return points


def _local_xml_name(tag):
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()


def _parse_kml_or_kmz(content, filename):
    """Parse KML/KMZ line geometries and point features with voltage metadata."""
    grouped = {}
    points = []
    segment_count = 0

    def add_line(coords, voltage_raw):
        nonlocal segment_count
        clean = clean_coordinate_segment(coords)
        if not clean:
            return
        label = normalize_voltage_kv(voltage_raw)
        grouped.setdefault(label, []).append(
            ([point[0] for point in clean], [point[1] for point in clean])
        )
        segment_count += 1

    if filename.lower().endswith(".kmz"):
        try:
            archive = zipfile.ZipFile(io.BytesIO(content))
        except zipfile.BadZipFile as exc:
            raise ValueError("The KMZ file is not a valid ZIP/KMZ archive.") from exc
        with archive:
            kml_names = [n for n in archive.namelist() if n.lower().endswith(".kml")]
            if not kml_names:
                raise ValueError("No KML document was found inside the KMZ archive.")
            documents = [(n, archive.read(n)) for n in kml_names]
    else:
        documents = [(filename, content)]

    for document_name, xml_content in documents:
        try:
            root = ET.fromstring(xml_content)
        except ET.ParseError as exc:
            raise ValueError(f"Could not parse KML document {document_name}: {exc}") from exc

        placemarks = [el for el in root.iter() if _local_xml_name(el.tag) == "placemark"]
        for placemark in placemarks:
            name = ""
            description = ""
            properties = {}

            for child in placemark.iter():
                tag = _local_xml_name(child.tag)
                if tag == "name" and not name:
                    name = (child.text or "").strip()
                elif tag == "description" and not description:
                    description = (child.text or "").strip()
                elif tag == "data":
                    prop_name = child.attrib.get("name")
                    if prop_name:
                        for sub in child:
                            if _local_xml_name(sub.tag) == "value":
                                properties[prop_name] = (sub.text or "").strip()
                elif tag == "simpledata":
                    prop_name = child.attrib.get("name")
                    if prop_name:
                        properties[prop_name] = (child.text or "").strip()

            voltage_raw = _voltage_from_properties(
                properties, f"{name} {description} {document_name}"
            )

            for element in placemark.iter():
                tag = _local_xml_name(element.tag)
                if tag not in {"linestring", "point"}:
                    continue
                coord_text = ""
                for child in element.iter():
                    if _local_xml_name(child.tag) == "coordinates":
                        coord_text = child.text or ""
                        break
                coords = _parse_kml_coordinates(coord_text)

                if tag == "linestring":
                    add_line(coords, voltage_raw)
                elif tag == "point" and coords:
                    lon, lat = coords[0]
                    if -180 <= lon <= 180 and -90 <= lat <= 90:
                        points.append({
                            "name": name or "Grid / substation",
                            "longitude": lon,
                            "latitude": lat,
                            "voltage_label": normalize_voltage_kv(voltage_raw),
                            "source_file": filename,
                        })

    return grouped, segment_count, points


def load_transmission_lines(source, filename=None):
    """Load CSV, GeoJSON, KML or KMZ; return lines, count and grid points."""
    if source is None:
        return {}, 0, []

    name, content = _read_grid_source(source, filename)
    if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"Grid file exceeds the {MAX_UPLOAD_MB} MB limit.")

    lower_name = name.lower()
    grouped = {}
    points = []
    segment_count = 0

    def add_segment(coords, voltage_raw):
        nonlocal segment_count
        cleaned = clean_coordinate_segment(coords)
        if not cleaned:
            return
        label = normalize_voltage_kv(voltage_raw)
        grouped.setdefault(label, []).append(
            ([point[0] for point in cleaned], [point[1] for point in cleaned])
        )
        segment_count += 1

    def add_point(lon, lat, point_name, voltage_raw=None):
        try:
            lon, lat = float(lon), float(lat)
        except (TypeError, ValueError):
            return
        if -180 <= lon <= 180 and -90 <= lat <= 90:
            points.append({
                "name": str(point_name or "Grid / substation"),
                "longitude": lon,
                "latitude": lat,
                "voltage_label": normalize_voltage_kv(voltage_raw),
                "source_file": name,
            })

    def add_geometry(geometry, properties=None, label_text=""):
        if not isinstance(geometry, dict):
            return
        properties = properties or {}
        voltage_raw = _voltage_from_properties(properties, label_text)
        geom_type = geometry.get("type", "")
        coords = geometry.get("coordinates")

        if geom_type == "Feature":
            props = geometry.get("properties") or properties
            add_geometry(geometry.get("geometry") or {}, props, label_text)
        elif geom_type == "GeometryCollection":
            for child in geometry.get("geometries", []):
                add_geometry(child, properties, label_text)
        elif geom_type == "LineString":
            add_segment(coords, voltage_raw)
        elif geom_type == "MultiLineString":
            for segment in coords or []:
                add_segment(segment, voltage_raw)
        elif geom_type == "Point" and isinstance(coords, (list, tuple)) and len(coords) >= 2:
            add_point(coords[0], coords[1], label_text, voltage_raw)
        elif geom_type == "MultiPoint":
            for pt in coords or []:
                if len(pt) >= 2:
                    add_point(pt[0], pt[1], label_text, voltage_raw)

    if lower_name.endswith((".kmz", ".kml")):
        grouped, segment_count, points = _parse_kml_or_kmz(content, name)

    elif lower_name.endswith((".geojson", ".json")):
        try:
            document = json.loads(content.decode("utf-8-sig"))
        except Exception as exc:
            raise ValueError(f"Cannot read GeoJSON/JSON file: {exc}") from exc

        if document.get("type") == "FeatureCollection":
            features = document.get("features", [])
        elif document.get("type") == "Feature":
            features = [document]
        else:
            features = [{"type": "Feature", "geometry": document, "properties": {}}]

        for feature in features:
            properties = feature.get("properties") or {}
            feature_name = (
                properties.get("name") or properties.get("Name")
                or properties.get("substation") or properties.get("id") or name
            )
            add_geometry(feature.get("geometry") or {}, properties, str(feature_name))

    elif lower_name.endswith(".csv"):
        try:
            df = pd.read_csv(io.BytesIO(content))
        except Exception as exc:
            raise ValueError(f"Cannot read grid CSV: {exc}") from exc

        norm_cols = {column_key(c): c for c in df.columns}
        voltage_col = find_voltage_column(df.columns)
        geometry_col = next(
            (norm_cols[k] for k in ["geometry", "geojson", "linegeometry", "coordinates", "wkt"] if k in norm_cols),
            None,
        )

        endpoint_aliases = {
            "from_lon": ["fromlon", "fromlongitude", "startlon", "startlongitude", "lon1", "longitude1", "x1"],
            "from_lat": ["fromlat", "fromlatitude", "startlat", "startlatitude", "lat1", "latitude1", "y1"],
            "to_lon": ["tolon", "tolongitude", "endlon", "endlongitude", "lon2", "longitude2", "x2"],
            "to_lat": ["tolat", "tolatitude", "endlat", "endlatitude", "lat2", "latitude2", "y2"],
        }
        endpoint_cols = {
            standard: next((norm_cols[a] for a in aliases if a in norm_cols), None)
            for standard, aliases in endpoint_aliases.items()
        }

        lat_col = next((norm_cols[k] for k in ["latitude", "lat", "y"] if k in norm_cols), None)
        lon_col = next((norm_cols[k] for k in ["longitude", "lon", "long", "lng", "x"] if k in norm_cols), None)
        name_col = next((norm_cols[k] for k in ["name", "label", "substation", "substationname", "gridname", "facilityname", "plantname", "id"] if k in norm_cols), None)

        for _, row in df.iterrows():
            voltage_raw = row.get(voltage_col) if voltage_col else None
            feature_name = row.get(name_col) if name_col else name
            handled_line = False

            if geometry_col is not None and pd.notna(row.get(geometry_col)):
                raw_geometry = row.get(geometry_col)
                parsed = None
                if isinstance(raw_geometry, dict):
                    parsed = raw_geometry
                elif isinstance(raw_geometry, str):
                    text = raw_geometry.strip()
                    try:
                        parsed = json.loads(text)
                    except (json.JSONDecodeError, TypeError):
                        for segment in parse_wkt_linestring(text):
                            add_segment(segment, voltage_raw)
                            handled_line = True

                if isinstance(parsed, dict):
                    add_geometry(parsed, {voltage_col: voltage_raw} if voltage_col else {}, str(feature_name))
                    handled_line = True
                elif isinstance(parsed, list) and parsed:
                    if isinstance(parsed[0], (list, tuple)) and len(parsed[0]) >= 2 and isinstance(parsed[0][0], (int, float)):
                        add_segment(parsed, voltage_raw)
                    else:
                        for segment in parsed:
                            add_segment(segment, voltage_raw)
                    handled_line = True

            if not handled_line and all(endpoint_cols.values()):
                try:
                    add_segment([
                        [float(row[endpoint_cols["from_lon"]]), float(row[endpoint_cols["from_lat"]])],
                        [float(row[endpoint_cols["to_lon"]]), float(row[endpoint_cols["to_lat"]])],
                    ], voltage_raw)
                    handled_line = True
                except (TypeError, ValueError, KeyError):
                    pass

            # Point-like grid/substation CSVs can be shown at the same time.
            if lat_col is not None and lon_col is not None:
                add_point(row.get(lon_col), row.get(lat_col), feature_name, voltage_raw)

    else:
        raise ValueError("Supported grid files: CSV, GeoJSON, JSON, KML and KMZ.")

    if segment_count == 0 and not points:
        raise ValueError(
            "No valid grid geometries or points were found. Use a KMZ/KML with "
            "LineString or Point features, GeoJSON with line/point geometry, or "
            "CSV with WKT/GeoJSON geometry, endpoint coordinates, or latitude/longitude."
        )

    return grouped, segment_count, points


@st.cache_data(ttl=300, show_spinner=False)
def discover_repository_grid_files():
    """Find transmission files in the repository, including generically named CSVs.

    Cached for five minutes so the repository is not rescanned on every rerun.
    """
    root = Path(__file__).resolve().parent
    excluded_dirs = {".git", ".venv", "venv", "__pycache__", ".streamlit", "node_modules"}
    grid_name_pattern = re.compile(
        r"(transmission|trans.?line|power.?line|grid|substation|electric.?line|network|pylons|electricity.?infrastructure)",
        re.IGNORECASE,
    )
    candidates = []
    asset_csv_names = {"renewable_asset_register.csv"}
    # These are known non-grid data families; don't accidentally treat them as line files.
    unrelated_name_pattern = re.compile(r"(lmp|price|pricing|settlement|eia.?860|asset.?register|renewable.?asset|generation|demand|weather)", re.I)

    for path in root.rglob("*"):
        if not path.is_file() or any(part in excluded_dirs for part in path.parts):
            continue
        suffix = path.suffix.lower()
        if suffix not in {".csv", ".geojson", ".json", ".kml", ".kmz"}:
            continue
        if path.name.lower() in asset_csv_names:
            continue

        # Spatial formats are considered grid inputs. For CSV/JSON, accept a
        # grid-oriented filename OR inspect headers so a file named data.csv
        # is still detected when it contains line geometry/coordinates/voltage.
        if suffix in {".kmz", ".kml", ".geojson"} or grid_name_pattern.search(path.stem):
            candidates.append(path)
            continue
        if suffix == ".json" and grid_name_pattern.search(path.name):
            candidates.append(path)
            continue
        if suffix == ".csv" and not unrelated_name_pattern.search(path.stem):
            try:
                headers = pd.read_csv(path, nrows=0).columns
                normalized = {column_key(c) for c in headers}
                has_geometry = bool(normalized & {"geometry", "geojson", "linegeometry", "wkt", "coordinates", "shape", "geom", "thegeom"})
                has_endpoints = bool(normalized & {"fromlon", "fromlongitude", "startlon", "lon1", "x1"}) and bool(normalized & {"tolon", "tolongitude", "endlon", "lon2", "x2"})
                has_spatial_points = bool(normalized & {"latitude", "lat", "y"}) and bool(normalized & {"longitude", "lon", "long", "lng", "x"})
                has_line_attributes = bool(normalized & {"lineid", "transmissionlineid", "circuitid", "assetid", "featureid"}) and bool(normalized & {"voltage", "voltagekv", "nominalvoltage", "kv", "volts"})
                if has_geometry or has_endpoints or has_spatial_points or has_line_attributes:
                    candidates.append(path)
            except Exception:
                # A grid-named CSV is included above; unreadable generic CSVs are ignored.
                pass

    # Keep KMZ/KML geometry sources first, then CSVs/attributes; stable ordering.
    return sorted(set(candidates), key=lambda p: (p.suffix.lower() == ".csv", str(p).lower()))

def transmission_line_traces(grouped_lines):
    """Create map line traces plus the exact colors used for the legend."""
    labels = list(grouped_lines.keys())
    colors = build_voltage_color_map(labels)
    traces = []

    def sort_key(label):
        return (voltage_value_from_label(label), label)

    for label in sorted(labels, key=sort_key):
        all_lon, all_lat = [], []
        for lons, lats in grouped_lines[label]:
            all_lon.extend(lons)
            all_lat.extend(lats)
            all_lon.append(None)
            all_lat.append(None)

        traces.append(
            MAP_TRACE_CLASS(
                lon=all_lon,
                lat=all_lat,
                mode="lines",
                line=dict(color=colors[label], width=4),
                name=f"{label} transmission",
                legendgroup=f"transmission-{label}",
                showlegend=True,
                hovertemplate=f"<b>{label}</b><br>Transmission line<extra></extra>",
            )
        )

    return traces, colors


def transmission_legend_html(color_map):
    """HTML legend that stays readable on the Sunstripe ivory background."""
    if not color_map:
        return ""

    labels = sorted(
        color_map.keys(),
        key=lambda label: (voltage_value_from_label(label), label),
    )

    items = []
    for label in labels:
        color = color_map[label]
        items.append(
            '<span style="display:inline-flex;align-items:center;gap:7px;'
            'border:1px solid #E7E0DB;border-radius:16px;padding:6px 10px;'
            'margin:3px 5px 3px 0;background:#FFFDFA;color:#000000;'
            'font:12px DM Sans,Arial,sans-serif;">'
            f'<span style="display:inline-block;width:24px;height:4px;'
            f'border-radius:2px;background:{color};"></span>{label}</span>'
        )

    return (
        '<div style="margin:10px 0 14px;color:#000000;">'
        '<div style="font-weight:700;font-size:13px;margin-bottom:5px;">'
        'Transmission voltage legend</div>'
        + ''.join(items)
        + '</div>'
    )


# ============================================================
# HEADER
# ============================================================

# One real Streamlit navigation control inside the same full-width navy header.
# Clicking a letter reruns the app and displays that SIGNAL section below.
with st.container(key="signal_header", width="stretch"):
    st.markdown("""
    <div class="brand">Sunstripe <span class="accent">SELECT</span></div>
    <div class="brand-tagline">Know Where To Build</div>
    """, unsafe_allow_html=True)

    selected_signal = st.radio(
        "SIGNAL navigation",
        options=["S", "I", "G", "N", "A", "L"],
        horizontal=True,
        label_visibility="collapsed",
        key="signal_nav",
        width="stretch",
    )

st.markdown("""
<div class="eyebrow">● LOCATION INTELLIGENCE / UNITED STATES</div>
<div class="hero">Find the right place to build.</div>
<div class="subtitle">Location and Site Intelligence for Renewable Energy and Large Loads</div>
""", unsafe_allow_html=True)


# ============================================================
# SUNSTRIPE AI — ANALYST CHATBOX
# Uses Groq chat completions (no live web search).
# Configure GROQ_API_KEY in Streamlit Secrets.
# ============================================================

def _sunstripe_ai_answer(chat_messages):
    """Fast Groq response; avoid slow browser-search retries in the chat path."""
    api_key = ""
    model = "openai/gpt-oss-20b"
    try:
        api_key = str(st.secrets.get("GROQ_API_KEY", "")).strip().strip("\"'")
        model = str(st.secrets.get("GROQ_MODEL", model)).strip() or model
    except Exception:
        pass
    if not api_key:
        api_key = os.getenv("GROQ_API_KEY", "").strip().strip("\"'")
    if not api_key:
        raise RuntimeError(
            "Sunstripe AI needs GROQ_API_KEY in Streamlit Secrets. Add it in Streamlit Cloud → Settings → Secrets."
        )

    instructions = """You are Sunstripe SELECT AI, a concise analyst copilot for utility-scale solar, wind, BESS, large loads and US power markets. Help with site screening, land, permitting, transmission, interconnection, nodal/LMP analysis, competitors and market/regulatory research. Do not invent live prices, grid capacity, parcel facts or project status. Clearly label assumptions and explain when live data is not connected. Keep answers practical and concise. For site evaluations, use the supplied coordinates and clearly separate preliminary screening from verified due diligence."""
    messages = [{"role": "system", "content": instructions}]
    for item in chat_messages[-8:]:
        role = item.get("role", "user")
        if role not in ("user", "assistant"):
            continue
        content = str(item.get("content", "")).strip()
        if content:
            messages.append({"role": role, "content": content})

    endpoint = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    body = {
        "model": model,
        "messages": messages,
        "temperature": 0.2,
        "max_completion_tokens": 1200,
    }
    try:
        response = requests.post(endpoint, headers=headers, json=body, timeout=(5, 25))
    except requests.Timeout as exc:
        raise RuntimeError("Sunstripe AI timed out after 25 seconds. Please try again; no repeated retries were made.") from exc
    except requests.RequestException as exc:
        raise RuntimeError("Could not connect to Groq. Please try again shortly.") from exc

    if response.status_code >= 400:
        try:
            payload = response.json()
            detail = payload.get("error", {}).get("message", response.text[:300])
        except (ValueError, AttributeError):
            detail = response.text[:300]
        if response.status_code == 401:
            raise RuntimeError("Groq rejected the API key. Check GROQ_API_KEY in Streamlit Secrets.")
        if response.status_code == 429:
            raise RuntimeError("Groq rate limit or quota reached. Wait for the limit to reset and try again.")
        if response.status_code >= 500:
            raise RuntimeError("Groq is temporarily returning a server error. Please retry shortly.")
        raise RuntimeError(f"Groq API error ({response.status_code}): {str(detail)[:300]}")

    payload = response.json()
    choices = payload.get("choices", [])
    answer = str(choices[0].get("message", {}).get("content") or "").strip() if choices else ""
    if not answer:
        raise RuntimeError("Groq returned no text. Please try again.")

    # Do not imply that a live web search was performed. Preserve any URLs the model provides.
    urls = re.findall(r"https?://[^\s)\]}>]+", answer)
    sources = []
    for url in urls:
        clean_url = url.rstrip(".,;:")
        if not any(source.get("url") == clean_url for source in sources):
            sources.append({"title": clean_url, "url": clean_url})
    return answer, sources[:8]


st.markdown(
    """
    <section class="ss-ai-hero">
      <div class="ss-ai-orb" aria-hidden="true">✦</div>
      <div class="ss-ai-copy">
        <div class="ss-ai-eyebrow">SUNSTRIPE AI <span>•</span> GROQ AI ANALYST</div>
        <div class="ss-ai-title">Your energy intelligence copilot</div>
        <div class="ss-ai-description">Tell me what you’re working on. I’ll help you explore sites, grid access, power markets and renewable opportunities.</div>
        <div class="ss-ai-tags"><span>☀️ Solar</span><span>🌬️ Wind</span><span>🔋 BESS</span><span>⚡ Grid &amp; nodal</span></div>
      </div>
      <div class="ss-ai-live"><span class="ss-ai-live-dot"></span> AI assistant ready</div>
    </section>
    """,
    unsafe_allow_html=True,
)

if "sunstripe_ai_messages" not in st.session_state:
    st.session_state.sunstripe_ai_messages = [
        {"role": "assistant", "content": "Hi! I’m Sunstripe AI 👋\n\nI can help you evaluate a site, unpack an interconnection issue, research a market, or compare solar, wind and BESS opportunities. What are we exploring today?", "sources": []}
    ]

# Clickable starter prompts feed directly into the same chat pipeline.
_sunstripe_starters = [
    ("☀️  Screen a solar site", "Help me screen a potential utility-scale solar site. What inputs and constraints should I evaluate first?"),
    ("🔋  Explore BESS revenue", "Help me evaluate a utility-scale BESS opportunity, including duration, revenue streams, and the market data required."),
    ("⚡  Check grid & nodal", "Explain how to assess interconnection and nodal price risk for a renewable or BESS project in the US."),
    ("🌬️  Compare technologies", "Compare solar, wind, and BESS development opportunities for a US project, and tell me what project details you need."),
]
_starter_cols = st.columns(4, gap="small")
for _starter_index, (_starter_label, _starter_prompt) in enumerate(_sunstripe_starters):
    with _starter_cols[_starter_index]:
        if st.button(_starter_label, key=f"sunstripe_ai_starter_{_starter_index}", use_container_width=True):
            st.session_state["sunstripe_ai_pending_prompt"] = _starter_prompt
            st.rerun()

with st.container(border=True):
    for _msg in st.session_state.sunstripe_ai_messages:
        with st.chat_message(_msg["role"]):
            st.markdown(_msg["content"])
            if _msg.get("sources"):
                with st.expander(f"🔎 Sources ({len(_msg['sources'])})"):
                    for _source in _msg["sources"]:
                        st.markdown(f"- [{_source['title']}]({_source['url']})")

    _ai_prompt = st.chat_input(
        "Ask about a site, grid node, BESS opportunity or power market…",
        key="sunstripe_ai_prompt",
    )
    _pending_ai_prompt = st.session_state.pop("sunstripe_ai_pending_prompt", None)
    if _pending_ai_prompt:
        _ai_prompt = _pending_ai_prompt

    if _ai_prompt:
        st.session_state.sunstripe_ai_messages.append({"role": "user", "content": _ai_prompt, "sources": []})
        with st.chat_message("user"):
            st.markdown(_ai_prompt)
        with st.chat_message("assistant"):
            with st.spinner("Sunstripe AI is thinking…"):
                try:
                    _ai_answer, _ai_sources = _sunstripe_ai_answer(st.session_state.sunstripe_ai_messages)
                    st.markdown(_ai_answer)
                    if _ai_sources:
                        with st.expander(f"🔎 Sources ({len(_ai_sources)})"):
                            for _source in _ai_sources:
                                st.markdown(f"- [{_source['title']}]({_source['url']})")
                    st.session_state.sunstripe_ai_messages.append({"role": "assistant", "content": _ai_answer, "sources": _ai_sources})
                except Exception as _ai_error:
                    st.error(str(_ai_error))
                    st.session_state.sunstripe_ai_messages.append({"role": "assistant", "content": f"I couldn’t complete that request: {_ai_error}", "sources": []})
        st.rerun()


# ============================================================
# DATA SOURCE SELECTOR
# REPOSITORY CSV IS THE DEFAULT
# ============================================================

with st.sidebar:
    st.markdown("## Sunstripe")
    st.caption("LOCATION INTELLIGENCE PLATFORM")
    st.divider()

    data_mode = st.radio(
        "Project data source",
        [
            "Repository CSV",
            "Upload a file",
            "EIA live inventory",
        ],
        index=0,
        key="data_mode",
    )

    uploaded_file = None

    if data_mode == "Upload a file":
        uploaded_file = st.file_uploader(
            "Upload project data",
            type=["csv", "xls", "xlsx"],
        )

    st.divider()
    st.markdown("### Transmission & grid")
    repository_grid_files = discover_repository_grid_files()
    if repository_grid_files:
        st.caption("Auto-detected repository grid files:")
        for grid_path in repository_grid_files:
            st.caption(f"• {grid_path.relative_to(Path(__file__).resolve().parent)}")
    else:
        st.caption("No grid files found in the repository yet.")
    st.caption("Repository grid files load automatically. Upload additional files only if needed.")
    transmission_files = st.file_uploader(
        "Additional transmission / grid files",
        type=["geojson", "json", "csv", "kml", "kmz"],
        accept_multiple_files=True,
        key="transmission_grid_upload",
        help=(
            "Supported: CSV line/point data, GeoJSON, KML and KMZ. Files already "
            "committed to GitHub are detected automatically by filename or spatial format."
        ),
    )


# ============================================================
# LOAD DATA
# ============================================================

source_label = ""
source_url = ""

try:
    if data_mode == "Repository CSV":
        assets = load_repository_csv()
        source_label = "Repository CSV: renewable_asset_register.csv"

    elif data_mode == "Upload a file":
        if uploaded_file is None:
            st.info(
                "Select 'Upload a file' and upload your CSV or Excel workbook "
                "using the sidebar."
            )
            st.stop()

        assets = load_uploaded_file(uploaded_file)
        source_label = f"User-uploaded dataset: {uploaded_file.name}"

    else:
        with st.spinner("Downloading and validating EIA data..."):
            assets, source_url = load_eia_assets()

        source_label = "EIA-860M monthly generator inventory"

except FileNotFoundError:
    st.error(
        "renewable_asset_register.csv was not found in the repository root. "
        "Add it to GitHub or choose Upload a file in the sidebar."
    )
    st.stop()

except Exception as exc:
    st.error("The selected dataset could not be loaded.")
    st.code(f"{type(exc).__name__}: {exc}")

    st.markdown(f"[Open the official EIA data page]({EIA_PAGE})")

    st.info(
        "Use Repository CSV or Upload a file to continue without the live "
        "EIA download."
    )
    st.stop()


# Load repository transmission/grid files automatically. Uploads are additive.
# repository_grid_files was already discovered (and cached) in the sidebar above.
transmission_groups = {}
transmission_segment_count = 0
grid_point_records = []
transmission_source_names = []
transmission_load_errors = []

sources_to_load = [(path, path.name) for path in repository_grid_files]
for uploaded_grid_file in (transmission_files or []):
    sources_to_load.append((uploaded_grid_file, uploaded_grid_file.name))

for grid_source, grid_filename in sources_to_load:
    try:
        if hasattr(grid_source, "seek"):
            grid_source.seek(0)
        groups, count, points = load_transmission_lines(
            grid_source,
            filename=grid_filename,
        )
        for voltage_label, segments in groups.items():
            transmission_groups.setdefault(voltage_label, []).extend(segments)
        transmission_segment_count += count
        grid_point_records.extend(points)
        transmission_source_names.append(grid_filename)
    except Exception as exc:
        transmission_load_errors.append(f"{grid_filename}: {exc}")

if transmission_load_errors:
    with st.sidebar.expander("Grid file warnings", expanded=False):
        for message in transmission_load_errors:
            st.warning(message)

grid_points = pd.DataFrame(grid_point_records)
if not grid_points.empty:
    grid_points = grid_points.drop_duplicates(
        subset=["name", "longitude", "latitude", "source_file"]
    ).reset_index(drop=True)


# ============================================================
# DEFENSIVE VALIDATION
# This prevents the original technology_display KeyError.
# ============================================================

if "technology_display" not in assets.columns:
    assets = standardize_assets(
        assets,
        source_name=source_label or "Loaded dataset",
        source_url=source_url,
    )

if "technology_display" not in assets.columns:
    st.error(
        "Technology classification could not be created. "
        "Check the technology, fuel type or energy source column in your CSV."
    )
    st.stop()


# ============================================================
# TECHNOLOGY SELECTION
# ============================================================

st.markdown(
    '<div class="section-title">Select technology</div>',
    unsafe_allow_html=True,
)

technology_choice = st.radio(
    "Show projects",
    ["All technologies", "Solar", "Wind", "BESS"],
    horizontal=True,
    key="technology_choice",
)

if technology_choice == "All technologies":
    working = assets[
        assets["technology_display"].isin(["Solar", "Wind", "BESS"])
    ].copy()
else:
    working = assets[
        assets["technology_display"] == technology_choice
    ].copy()


# ============================================================
# SIDEBAR FILTERS
# ============================================================

with st.sidebar:
    st.divider()
    st.markdown("### Asset filters")

    state_options = sorted(
        working["state"].fillna("Unknown").astype(str).unique().tolist()
    )

    selected_states = st.multiselect(
        "State",
        state_options,
        default=[],
        help="Leave empty to include all states.",
    )

    status_options = sorted(
        working["status"].fillna("Unknown").astype(str).unique().tolist()
    )

    selected_statuses = st.multiselect(
        "Project / generator status",
        status_options,
        default=status_options,
    )

    working["nameplate_capacity_mw"] = pd.to_numeric(
        working["nameplate_capacity_mw"],
        errors="coerce",
    )

    max_mw = working["nameplate_capacity_mw"].max()
    max_mw = max(1.0, float(max_mw)) if pd.notna(max_mw) else 1.0

    capacity_range = st.slider(
        "Nameplate capacity (MW)",
        min_value=0.0,
        max_value=max_mw,
        value=(0.0, max_mw),
    )


# ============================================================
# APPLY FILTERS
# ============================================================

filtered = working[
    working["status"].fillna("Unknown").astype(str).isin(selected_statuses)
].copy()

if selected_states:
    filtered = filtered[
        filtered["state"].fillna("Unknown").astype(str).isin(selected_states)
    ].copy()

filtered["nameplate_capacity_mw"] = pd.to_numeric(
    filtered["nameplate_capacity_mw"],
    errors="coerce",
)

filtered = filtered[
    filtered["nameplate_capacity_mw"].between(*capacity_range)
].copy()


# ============================================================
# KPI SUMMARY
# ============================================================

records_count = len(filtered)
capacity_total = filtered["nameplate_capacity_mw"].sum()
state_count = filtered["state"].nunique()

plant_count = (
    filtered["plant_code"].nunique()
    if "plant_code" in filtered
    else records_count
)

technology_counts = filtered["technology_display"].value_counts()

solar_count = int(technology_counts.get("Solar", 0))
wind_count = int(technology_counts.get("Wind", 0))
bess_count = int(technology_counts.get("BESS", 0))

k1, k2, k3, k4 = st.columns(4)

with k1:
    st.markdown(
        f'<div class="kpi-card"><div class="kpi-value">'
        f'{records_count:,}</div><div class="kpi-label">'
        'Generator records in view</div></div>',
        unsafe_allow_html=True,
    )

with k2:
    st.markdown(
        f'<div class="kpi-card"><div class="kpi-value">'
        f'{capacity_total:,.1f} MW</div><div class="kpi-label">'
        'Represented nameplate capacity</div></div>',
        unsafe_allow_html=True,
    )

with k3:
    st.markdown(
        f'<div class="kpi-card"><div class="kpi-value">'
        f'{plant_count:,}</div><div class="kpi-label">'
        'Distinct plant codes</div></div>',
        unsafe_allow_html=True,
    )

with k4:
    st.markdown(
        f'<div class="kpi-card"><div class="kpi-value">'
        f'{state_count:,}</div><div class="kpi-label">'
        'States represented</div></div>',
        unsafe_allow_html=True,
    )

st.markdown(
    f'<div class="pill-row">'
    f'<span class="pill">Solar · {solar_count:,}</span>'
    f'<span class="pill">Wind · {wind_count:,}</span>'
    f'<span class="pill">BESS · {bess_count:,}</span>'
    f'</div>',
    unsafe_allow_html=True,
)

st.caption(f"Data source: {source_label}")

if source_url:
    st.markdown(f"[Open source workbook]({source_url})")

if data_mode == "EIA live inventory":
    st.info(
        "EIA monthly information is preliminary and may be revised."
    )



# ============================================================
# SITEIQ MODULE (integrated as a workspace tab)
# NOTE: most SiteIQ values are modeled placeholders. Elevation and
# flood zone are replaced with USGS / FEMA data where available by
# apply_verified_site_data(); every field's source is tracked in
# d["provenance"] and shown in the UI and PDF.
# ============================================================

# ════════════════════════════════════════════════════════════════
# GEOCODING — free Nominatim
# ════════════════════════════════════════════════════════════════
@st.cache_data(ttl=3600)
def geocode(query):
    try:
        r = requests.get("https://nominatim.openstreetmap.org/search",
                         params={"q": query, "format": "json", "limit": 1, "countrycodes": "us"},
                         headers={"User-Agent": "SiteIQ/1.0"}, timeout=8)
        data = r.json()
        if data:
            return float(data[0]["lat"]), float(data[0]["lon"]), data[0].get("display_name", "")
    except Exception:
        pass
    return None, None, None

@st.cache_data(ttl=3600)
def reverse_geocode(lat, lon):
    try:
        r = requests.get("https://nominatim.openstreetmap.org/reverse",
                         params={"lat": lat, "lon": lon, "format": "json"},
                         headers={"User-Agent": "SiteIQ/1.0"}, timeout=8)
        data = r.json()
        addr = data.get("address", {})
        county = addr.get("county", "Unknown")
        state = addr.get("state", "Unknown")
        return county, state, data.get("display_name", "")
    except Exception:
        return "Unknown", "Unknown", ""

# ════════════════════════════════════════════════════════════════
# DATA GENERATION ENGINE (modeled placeholders)
# ════════════════════════════════════════════════════════════════
def estimate_solar_irradiance(lat):
    return int(np.clip(280 - (lat - 25) * 3.2, 140, 270))

def estimate_wind_speed(lat, lon):
    base = 5.0
    if -104 < lon < -95 and 30 < lat < 48: base = 8.5
    elif -100 < lon < -90 and 35 < lat < 45: base = 7.0
    elif lon > -80: base = 5.5
    elif lon < -115: base = 6.0
    return round(base + np.random.uniform(-0.8, 0.8), 1)

def estimate_precip(lat, lon):
    if lon < -110: return round(np.random.uniform(8, 18), 1)
    if lon < -95: return round(np.random.uniform(18, 35), 1)
    return round(np.random.uniform(30, 55), 1)

def estimate_elevation(lat, lon):
    if lon < -110: return int(np.random.uniform(3000, 7000))
    if lon < -100: return int(np.random.uniform(1500, 4000))
    if lon < -90: return int(np.random.uniform(600, 1500))
    return int(np.random.uniform(100, 1200))

def get_wholesale_market(lat, lon):
    if -108 < lon < -93 and 26 < lat < 37: return "ERCOT"
    if lon > -80 and lat > 40: return "NYISO"
    if lon > -85 and lat > 38: return "PJM"
    if -105 < lon < -85 and lat > 36: return "MISO"
    if lon < -115: return "CAISO"
    if -105 < lon < -93 and lat < 37: return "SPP"
    return "MISO"

def generate_soil_data(lat, lon):
    np.random.seed(int(abs(lat * 100 + lon * 100)) % 100000)
    soil_templates = {
        "arid": [
            {"type": "Sandy loam", "group": "A", "suitability": 75, "drainage": "Well drained", "bedrock_ft": 5.0, "hydric": 0, "farmland": "Not Prime"},
            {"type": "Clay loam", "group": "C", "suitability": 55, "drainage": "Moderately drained", "bedrock_ft": 3.5, "hydric": 0, "farmland": "Conditionally Prime"},
            {"type": "Silty clay", "group": "D", "suitability": 40, "drainage": "Poorly drained", "bedrock_ft": 1.8, "hydric": 0, "farmland": "Not Prime"},
        ],
        "plains": [
            {"type": "Silt loam", "group": "B", "suitability": 85, "drainage": "Well drained", "bedrock_ft": 6.0, "hydric": 0, "farmland": "Prime"},
            {"type": "Silty clay loam", "group": "C", "suitability": 65, "drainage": "Moderately drained", "bedrock_ft": 4.0, "hydric": 0, "farmland": "Conditionally Prime"},
            {"type": "Clay", "group": "D", "suitability": 35, "drainage": "Poorly drained", "bedrock_ft": 2.0, "hydric": 1, "farmland": "Not Prime"},
        ],
        "east": [
            {"type": "Loam", "group": "B", "suitability": 80, "drainage": "Well drained", "bedrock_ft": 6.0, "hydric": 0, "farmland": "Prime"},
            {"type": "Sandy clay loam", "group": "C", "suitability": 60, "drainage": "Moderately drained", "bedrock_ft": 3.0, "hydric": 0, "farmland": "Not Prime"},
            {"type": "Muck/Peat", "group": "A/D", "suitability": 15, "drainage": "Very poorly drained", "bedrock_ft": 6.0, "hydric": 1, "farmland": "Not Prime"},
        ],
    }
    region = "arid" if lon < -105 else "plains" if lon < -90 else "east"
    soils = []
    templates = soil_templates[region]
    remaining = 100.0
    for i, t in enumerate(templates):
        pct = round(np.random.uniform(20, 50), 1) if i < len(templates) - 1 else remaining
        pct = min(pct, remaining)
        remaining -= pct
        soils.append({**t, "quality": np.random.randint(2, 6), "pct": pct})
    return soils

def generate_species(lat, lon):
    np.random.seed(int(abs(lat * 100 + lon * 100)) % 99999)
    all_species = [
        {"name": "Northern Long-Eared Bat", "scientific": "Myotis septentrionalis", "status": "Endangered", "range_lat": (30, 48), "range_lon": (-105, -70)},
        {"name": "Monarch Butterfly", "scientific": "Danaus plexippus", "status": "Proposed Threatened", "range_lat": (25, 48), "range_lon": (-110, -70)},
        {"name": "Bald Eagle", "scientific": "Haliaeetus leucocephalus", "status": "Recovery", "range_lat": (25, 50), "range_lon": (-130, -65)},
        {"name": "Indiana Bat", "scientific": "Myotis sodalis", "status": "Endangered", "range_lat": (33, 46), "range_lon": (-100, -75)},
        {"name": "Lesser Prairie-Chicken", "scientific": "Tympanuchus pallidicinctus", "status": "Threatened", "range_lat": (31, 39), "range_lon": (-104, -96)},
        {"name": "Desert Tortoise", "scientific": "Gopherus agassizii", "status": "Threatened", "range_lat": (32, 38), "range_lon": (-118, -110)},
        {"name": "Red-cockaded Woodpecker", "scientific": "Leuconotopicus borealis", "status": "Endangered", "range_lat": (28, 37), "range_lon": (-96, -76)},
        {"name": "Rusty Patched Bumble Bee", "scientific": "Bombus affinis", "status": "Endangered", "range_lat": (38, 48), "range_lon": (-95, -72)},
    ]
    found = []
    for sp in all_species:
        if sp["range_lat"][0] <= lat <= sp["range_lat"][1] and sp["range_lon"][0] <= lon <= sp["range_lon"][1]:
            concern = "Species of Concern" if np.random.random() < 0.4 else "May Occur"
            found.append({"name": sp["name"], "scientific": sp["scientific"], "status": sp["status"], "concern": concern})
    return found

def generate_site_data(lat, lon, acres, county, state):
    np.random.seed(int(abs(lat * 1000 + lon * 1000)) % 99999)
    irr = estimate_solar_irradiance(lat)
    wind = estimate_wind_speed(lat, lon)
    precip = estimate_precip(lat, lon)
    elev = estimate_elevation(lat, lon)
    market = get_wholesale_market(lat, lon)
    soils = generate_soil_data(lat, lon)
    species = generate_species(lat, lon)

    wetland_pct = np.clip(np.random.exponential(3), 0, 35)
    wetland_acres = round(acres * wetland_pct / 100, 1)
    flood_score = int(np.clip(np.random.normal(40, 20), 0, 100))
    flood_zones = ["X (Minimal)", "X (Moderate)", "AE", "A"]
    flood_zone = flood_zones[min(3, flood_score // 30)]

    trans_dist = round(np.random.exponential(3) + 0.2, 2)
    sub_dist = round(trans_dist + np.random.uniform(0.5, 8), 2)
    trans_cap = int(np.random.choice([138, 230, 345, 500]) * np.random.uniform(2, 8))

    solar_panels = int(acres * 650 * 0.95)
    solar_mw = round(acres * 0.29, 1)
    solar_mwh = int(solar_mw * irr / 245 * 1157)
    solar_lease = int(np.clip(irr * 1.1 - 5 + np.random.uniform(-20, 20), 80, 350))

    wind_turbines = round(acres / 80, 1)
    wind_mw = round(wind_turbines * 3.3, 1)
    wind_mwh = int(wind_mw * wind / 7.5 * 3100)
    wind_lease = int(np.clip(wind * 5 - 2 + np.random.uniform(-5, 10), 15, 80))

    land_val = int(np.random.lognormal(7.5, 0.8))
    sentiment_opts = ["Positive", "Positive", "Mixed", "Mixed", "Unsure"]
    sentiment = np.random.choice(sentiment_opts)

    soc = len([sp for sp in species if sp["concern"] == "Species of Concern"])
    species_level = "High" if soc >= 2 else "Moderate" if soc == 1 else "Low"

    permits_fed = np.random.randint(2, 7)
    permits_state = np.random.randint(2, 8)

    avg_high = round(80 - (lat - 30) * 1.5 + np.random.uniform(-3, 3), 1)
    avg_low = round(avg_high - 25 + np.random.uniform(-3, 3), 1)

    value_index = {
        "Land": int(np.clip(np.random.normal(40, 15), 1, 99)),
        "Solar Energy": int(np.clip((irr - 140) / 1.3 + np.random.normal(0, 5), 1, 99)),
        "Wind Energy": int(np.clip((wind - 4) * 15 + np.random.normal(0, 5), 1, 99)),
        "Available Power": int(np.clip(100 - trans_dist * 8, 5, 95)),
        "Energy Storage": int(np.random.uniform(15, 50)),
        "Green Power": int(np.clip((irr - 150) / 1.5 + wind * 3, 10, 90)),
        "Carbon Credits": int(np.random.uniform(5, 30)),
        "Water": int(np.clip(precip * 2 + np.random.normal(0, 8), 10, 95)),
        "Building Suitability": int(np.mean([s["suitability"] for s in soils])),
    }
    risk_index = {
        "Electricity Blackout": int(np.random.uniform(20, 90)),
        "Cost Of Electricity": int(np.random.uniform(40, 95)),
        "Electrical Connection": int(np.clip(100 - trans_dist * 6, 10, 95)),
        "Drought": int(np.clip(100 - precip * 1.8, 5, 95)),
        "Wildfire": int(np.clip(95 - precip * 1.5 + np.random.normal(0, 10), 5, 99)),
        "Natural Earthquakes": int(np.random.uniform(0, 40)),
        "Tornado": int(np.clip(50 + (lon + 95) * 2, 10, 99)) if -105 < lon < -80 else int(np.random.uniform(5, 40)),
        "Straight Line Wind": int(np.random.uniform(30, 99)),
        "Hail": int(np.random.uniform(15, 85)),
        "Flood": flood_score,
    }

    land_covers = [
        {"type": "Cropland", "pct": np.random.uniform(20, 60)},
        {"type": "Shrubland/Grassland", "pct": np.random.uniform(10, 40)},
        {"type": "Forest", "pct": np.random.uniform(2, 25)},
        {"type": "Developed", "pct": np.random.uniform(1, 8)},
        {"type": "Wetland", "pct": wetland_pct},
    ]
    total_pct = sum(lc["pct"] for lc in land_covers)
    land_cover = [{"type": lc["type"], "acres": round(lc["pct"] / total_pct * acres, 1)} for lc in land_covers]

    return {
        "lat": lat, "lon": lon, "county": county, "state": state,
        "total_acres": acres, "buildable_acres": round(acres - wetland_acres - acres * 0.02, 0),
        "land_value_per_acre": land_val, "total_land_value": land_val * int(acres),
        "value_index": value_index, "risk_index": risk_index,
        "solar_irradiance_wm2": irr, "direct_irradiance_wm2": irr - int(np.random.uniform(15, 30)),
        "corrected_irradiance_wm2": irr,
        "avg_wind_speed_ms": wind, "avg_wind_speed_mph": round(wind * 2.237, 0),
        "annual_precip_in": precip,
        "avg_elevation_ft": elev, "min_elevation_ft": elev - int(np.random.uniform(20, 80)),
        "max_elevation_ft": elev + int(np.random.uniform(20, 80)),
        "avg_slope_deg": round(np.random.uniform(0.3, 5), 1),
        "max_slope_deg": round(np.random.uniform(3, 18), 1),
        "avg_high_temp_f": avg_high, "avg_low_temp_f": avg_low,
        "soils": soils, "land_cover": land_cover,
        "solar_lease_per_acre": solar_lease, "solar_panels_possible": solar_panels,
        "solar_max_capacity_mw": solar_mw, "solar_max_annual_mwh": solar_mwh,
        "wind_lease_per_acre": wind_lease, "wind_turbines_possible": wind_turbines,
        "wind_max_capacity_mw": wind_mw, "wind_max_annual_mwh": wind_mwh,
        "nearest_trans_dist_mi": trans_dist, "nearest_trans_capacity_mw": trans_cap,
        "nearest_sub_dist_mi": sub_dist, "wholesale_market": market,
        "federal_wetland_acres": wetland_acres,
        "flood_risk_score": flood_score, "flood_zone": flood_zone,
        "species_list": species, "species_concerns": species_level,
        "permits_needed": permits_fed + permits_state,
        "federal_permits": permits_fed, "state_permits": permits_state,
        "community_sentiment": sentiment,
        "trans_owner": "Regional Utility",
        "sub_name": f"{county[:10]} Sub",
    }

# ════════════════════════════════════════════════════════════════
# PDF
# ════════════════════════════════════════════════════════════════
def _siteiq_pdf_text(value):
    """Helvetica in FPDF only supports Latin-1; replace anything else."""
    return str(value).encode("latin-1", "replace").decode("latin-1")


def build_pdf(d, score, bd):
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=20)
    def sec(t):
        pdf.set_font("Helvetica","B",12); pdf.set_fill_color(30,41,59); pdf.set_text_color(255,255,255)
        pdf.cell(0,8,f"  {t}",fill=True,ln=True); pdf.set_text_color(0,0,0); pdf.ln(2)
    def kv(k,v):
        pdf.set_font("Helvetica","",10); pdf.cell(85,6,_siteiq_pdf_text(k)); pdf.set_font("Helvetica","B",10); pdf.cell(0,6,_siteiq_pdf_text(v),ln=True)
    def th(cols,ws):
        pdf.set_font("Helvetica","B",8); pdf.set_fill_color(226,232,240)
        for i,c in enumerate(cols): pdf.cell(ws[i],6,c,1,fill=True,align="C")
        pdf.ln()
    def tr(vals,ws):
        pdf.set_font("Helvetica","",7)
        for i,v in enumerate(vals): pdf.cell(ws[i],5,_siteiq_pdf_text(v)[:30],1,align="C")
        pdf.ln()

    pdf.add_page()
    pdf.set_font("Helvetica","B",22); pdf.cell(0,15,"SiteIQ Feasibility Report",ln=True,align="C")
    pdf.set_font("Helvetica","",12)
    pdf.cell(0,8,_siteiq_pdf_text(f"{d['county']}, {d['state']}"),ln=True,align="C")
    pdf.cell(0,8,f"Coordinates: {d['lat']:.4f}, {d['lon']:.4f}",ln=True,align="C")
    pdf.cell(0,8,f"Date: {datetime.now().strftime('%B %d, %Y')}",ln=True,align="C")
    pdf.set_font("Helvetica","I",9); pdf.set_text_color(160,35,30)
    pdf.multi_cell(0,5,"Screening prototype. Most values in this report are modeled placeholders; "
                       "see Data provenance on the final page.",new_x="LMARGIN",new_y="NEXT",align="C")
    pdf.set_text_color(0,0,0)
    pdf.ln(6)
    sec("Key Details")
    kv("Site Score",f"{score}/100"); kv("Total Acreage",f"{d['total_acres']:,.1f}")
    kv("Buildable Acreage",f"{d['buildable_acres']:,.0f}"); kv("Land Value",f"${d['land_value_per_acre']:,}/ac")
    kv("Wholesale Market",d["wholesale_market"]); kv("Trans. Distance",f"{d['nearest_trans_dist_mi']} mi")
    kv("Substation Distance",f"{d['nearest_sub_dist_mi']} mi"); kv("Permits Needed",str(d["permits_needed"]))
    kv("Species Concern",d["species_concerns"]); kv("Community Sentiment",d["community_sentiment"])
    kv("Flood Zone",d["flood_zone"])
    pdf.ln(3); sec("Score Breakdown")
    for k,v in bd.items(): kv(k,f"{v}/100")
    pdf.add_page(); sec("Value Index")
    cw=[100,50]; th(["Category","Score"],cw)
    for k,v in d["value_index"].items(): tr([k,str(v)],cw)
    pdf.ln(3); sec("Risk Index"); th(["Category","Score"],cw)
    for k,v in d["risk_index"].items(): tr([k,str(v)],cw)
    pdf.add_page(); sec("Land & Topography")
    kv("Elevation",f"{d['avg_elevation_ft']:,} ft (min {d['min_elevation_ft']:,}, max {d['max_elevation_ft']:,})")
    kv("Slope",f"{d['avg_slope_deg']} deg avg, {d['max_slope_deg']} deg max")
    kv("Precipitation",f"{d['annual_precip_in']} in/yr"); kv("Solar Irradiance",f"{d['solar_irradiance_wm2']} W/m2")
    kv("Wind Speed",f"{d['avg_wind_speed_ms']} m/s"); kv("Temp",f"{d['avg_high_temp_f']}F / {d['avg_low_temp_f']}F")
    pdf.ln(3); sec("Soil Analysis")
    sw=[30,18,14,16,32,22]; th(["Type","Suit.","Grp","Hydric","Drainage","Bedrock"],sw)
    for s in d["soils"]: tr([s["type"],str(s["suitability"]),s["group"],"Yes" if s["hydric"] else "No",s["drainage"][:14],f"{s['bedrock_ft']}ft"],sw)
    pdf.ln(3); sec("Solar"); kv("Lease",f"${d['solar_lease_per_acre']}/ac/yr"); kv("Capacity",f"{d['solar_max_capacity_mw']} MW"); kv("Output",f"{d['solar_max_annual_mwh']:,} MWh/yr")
    sec("Wind"); kv("Lease",f"${d['wind_lease_per_acre']}/ac/yr"); kv("Capacity",f"{d['wind_max_capacity_mw']} MW"); kv("Output",f"{d['wind_max_annual_mwh']:,} MWh/yr")
    if d["species_list"]:
        pdf.add_page(); sec("Protected Species")
        spw=[60,45,45]; th(["Name","Status","Concern"],spw)
        for sp in d["species_list"]: tr([sp["name"],sp["status"],sp["concern"]],spw)

    # Data provenance: replaces the former blanket source attribution, which
    # wrongly implied every value came from USGS, USFWS, FEMA, NRCS, ISOs and EPA.
    pdf.add_page(); sec("Data Provenance")
    for field, source in d.get("provenance", {}).items():
        pdf.set_font("Helvetica","B",9)
        pdf.multi_cell(0,5,_siteiq_pdf_text(field),new_x="LMARGIN",new_y="NEXT")
        pdf.set_font("Helvetica","",8)
        pdf.multi_cell(0,4.5,_siteiq_pdf_text(source),new_x="LMARGIN",new_y="NEXT")
        pdf.ln(1)
    pdf.ln(3)
    pdf.set_font("Helvetica","B",9); pdf.set_text_color(160,35,30)
    pdf.multi_cell(0,5,"Values marked 'Illustrative estimate' are modeled placeholders and must not be "
                       "used for siting, permitting or investment decisions.",new_x="LMARGIN",new_y="NEXT")
    pdf.set_text_color(0,0,0)
    pdf.ln(8); pdf.set_font("Helvetica","B",12)
    pdf.cell(0,10,"Generated by Sunstripe SELECT - SiteIQ",ln=True,align="C")
    return bytes(pdf.output())


def compute_score(d, w):
    solar_s = min(100, d["value_index"].get("Solar Energy",50))
    trans_s = max(0, 100 - d["nearest_trans_dist_mi"]*10)
    wet_s = max(0, 100 - (d["federal_wetland_acres"]/max(d["total_acres"],1))*500)
    flood_s = max(0, 100 - d["flood_risk_score"])
    soil_s = np.mean([s["suitability"] for s in d["soils"]]) if d["soils"] else 50
    sent_s = {"Positive":90,"Mixed":55,"Unsure":40,"Negative":15}.get(d["community_sentiment"],50)
    cost_s = max(0, 100-(d["land_value_per_acre"]/100))
    t = (trans_s*w["Transmission"]/100 + solar_s*w["Solar"]/100 + wet_s*w["Wetlands"]/100
         + flood_s*w["Flood"]/100 + soil_s*w["Soil"]/100 + sent_s*w["Sentiment"]/100 + cost_s*w["Cost"]/100)
    bd = {"Transmission":round(trans_s),"Solar":round(solar_s),"Wetlands":round(wet_s),
          "Flood":round(flood_s),"Soil":round(soil_s),"Sentiment":round(sent_s),"Cost":round(cost_s)}
    return round(t), bd


def idx_chart(data, title, cs):
    df = pd.DataFrame({"Cat":list(data.keys()),"Score":list(data.values())}).sort_values("Score",ascending=True)
    fig = px.bar(df,x="Score",y="Cat",orientation="h",color="Score",color_continuous_scale=cs,range_color=[0,100])
    fig.update_layout(height=max(260,len(data)*28),showlegend=False,margin=dict(l=10,r=10,t=30,b=10),
        paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",font=dict(color=BLACK,size=11),
        xaxis=dict(range=[0,100],gridcolor=LINE),yaxis=dict(gridcolor=LINE),coloraxis_showscale=False,title=title)
    return fig




def generate_lmp_history(base, days=365):
    dates = [datetime(2024,1,1)+timedelta(days=i) for i in range(days)]
    prices = base + np.cumsum(np.random.randn(days)*1.2)
    prices = np.clip(prices + 8*np.sin(np.linspace(0,2*np.pi,days)),5,120)
    return pd.DataFrame({"Date":dates,"LMP ($/MWh)":np.round(prices,2)})


def render_siteiq():
    st.markdown("""<style>\n.concern-high{background:#fee2e2;border-left:4px solid #ef4444;padding:12px;border-radius:6px;margin:6px 0;color:#111}\n.concern-mod{background:#fef3c7;border-left:4px solid #f59e0b;padding:12px;border-radius:6px;margin:6px 0;color:#111}\n.concern-low{background:#dcfce7;border-left:4px solid #22c55e;padding:12px;border-radius:6px;margin:6px 0;color:#111}\n</style>""", unsafe_allow_html=True)
    with st.expander("SiteIQ controls", expanded=True):
        st.markdown("## ⚡ SiteIQ")
        st.caption("Renewable Energy Site Screening & Fatal Flaw Analysis")

        # ── Back-link to ERCOT BESS Dashboard ──────────────────
        st.markdown(
            '<a href="https://ercot-bess-dashboard-nhh9eztsqeuqxxuz97kacu.streamlit.app/" target="_blank">'
            '<button style="width:100%;padding:8px;margin-top:6px;background:#0f172a;color:#5de0a5;'
            'border:1px solid #1e3a2a;border-radius:8px;cursor:pointer;font-size:13px;">'
            '⚡ Open ERCOT BESS Dashboard</button></a>',
            unsafe_allow_html=True
        )
        # ───────────────────────────────────────────────────────

        st.divider()
        st.markdown("### 1. Find Your Site")
        search_q = st.text_input("Search address or place", placeholder="e.g. Runnels County, TX")
        search_btn = st.button("Search", use_container_width=True)
        st.caption("— or click directly on the map —")
        st.divider()
        st.markdown("### 2. Set Acreage")
        acres = st.number_input("Project Acreage", 10, 10000, 500, step=50)
        st.divider()
        st.markdown("### 3. Scoring Weights")
        w = {}
        w["Transmission"] = st.slider("Transmission",0,40,20)
        w["Solar"] = st.slider("Solar Resource",0,40,20)
        w["Wetlands"] = st.slider("Wetland Risk",0,40,15)
        w["Flood"] = st.slider("Flood Risk",0,40,10)
        w["Soil"] = st.slider("Soil Suitability",0,40,15)
        w["Sentiment"] = st.slider("Community",0,40,10)
        w["Cost"] = st.slider("Land Cost",0,40,10)
        tw = sum(w.values())
        if tw != 100: st.warning(f"Total: {tw}% (need 100%)")
        else: st.success("Weights: 100%")

    # ── State ──
    if "sel_lat" not in st.session_state: st.session_state.sel_lat = None
    if "sel_lon" not in st.session_state: st.session_state.sel_lon = None
    if "site_data" not in st.session_state: st.session_state.site_data = None

    if search_btn and search_q:
        lat, lon, name = geocode(search_q)
        if lat:
            st.session_state.sel_lat = lat
            st.session_state.sel_lon = lon
            st.session_state.site_data = None
        else:
            st.error("Location not found. Try a different search.")

    # ── Header ──
    st.markdown("# ⚡ SiteIQ — Renewable Energy Siting Intelligence")
    st.markdown("> **Click anywhere on the map** or **search an address** to analyze any land parcel in the US.")

    # ── Map ──
    center = [st.session_state.sel_lat or 39.0, st.session_state.sel_lon or -98.0]
    zoom = 13 if st.session_state.sel_lat else 5
    m = folium.Map(location=center, zoom_start=zoom, tiles=None)
    folium.TileLayer(tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                     attr="Esri",name="Satellite").add_to(m)
    folium.TileLayer(tiles="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
                     attr="CartoDB",name="Dark").add_to(m)
    folium.TileLayer(tiles="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
                     attr="OSM",name="Street").add_to(m)
    MousePosition(position="bottomleft",separator=" | ",prefix="Coords:").add_to(m)
    if st.session_state.sel_lat:
        folium.Marker([st.session_state.sel_lat, st.session_state.sel_lon],
                      icon=folium.Icon(color="purple",icon="bolt",prefix="fa"),
                      tooltip="Selected Site").add_to(m)
        d_box = (acres ** 0.5) * 0.00135
        folium.Rectangle(
            bounds=[[st.session_state.sel_lat - d_box/2, st.session_state.sel_lon - d_box/2],
                    [st.session_state.sel_lat + d_box/2, st.session_state.sel_lon + d_box/2]],
            color="#6366f1", weight=2, fill=True, fill_color="#6366f1", fill_opacity=0.15,
            tooltip=f"~{acres} acres AOI",
        ).add_to(m)
    folium.LayerControl().add_to(m)

    map_out = st_folium(m, width=None, height=500, returned_objects=["last_clicked"])

    if map_out and map_out.get("last_clicked"):
        clat = map_out["last_clicked"]["lat"]
        clng = map_out["last_clicked"]["lng"]
        if 24 < clat < 50 and -130 < clng < -65:
            st.session_state.sel_lat = clat
            st.session_state.sel_lon = clng
            st.session_state.site_data = None
            st.rerun()

    if not st.session_state.sel_lat:
        st.info("Click on the map or search an address in the sidebar to begin analysis.")
        return

    lat = st.session_state.sel_lat
    lon = st.session_state.sel_lon
    county, state, display_name = reverse_geocode(lat, lon)

    if st.session_state.site_data is None or st.session_state.site_data.get("total_acres") != acres:
        with st.spinner("Checking FEMA flood and USGS elevation data…"):
            st.session_state.site_data = apply_verified_site_data(
                generate_site_data(lat, lon, acres, county, state)
            )

    d = st.session_state.site_data
    score, bd = compute_score(d, w)

    color = "#22c55e" if score >= 75 else "#f59e0b" if score >= 50 else "#ef4444"
    st.markdown(f"""<div style='display:flex;align-items:center;gap:24px;margin:16px 0'>
        <div style='font-size:3.5rem;font-weight:900;color:{color}'>{score}</div>
        <div><div style='font-size:1.3rem;font-weight:700'>{county}, {state}</div>
        <div style='color:#111827'>{lat:.4f}, {lon:.4f} | {acres:,} acres | {d['buildable_acres']:,.0f} buildable | {d['wholesale_market']} Market</div></div>
    </div>""", unsafe_allow_html=True)

    # Make clear which values are verified and which are modeled placeholders.
    render_provenance_notice(d)

    tab_summary, tab_env, tab_infra, tab_market, tab_export = st.tabs([
        "Summary", "Environmental", "Infrastructure", "Market", "Export",
    ])

    # ━━━ SUMMARY ━━━
    with tab_summary:
        c1,c2,c3 = st.columns(3)
        with c1:
            cls = {"High":"concern-high","Moderate":"concern-mod","Low":"concern-low"}.get(d["species_concerns"],"concern-low")
            st.markdown(f"<div class='{cls}'><b>Protected Species</b><br>{d['species_concerns']} Concern<br>{len(d['species_list'])} species in range</div>",unsafe_allow_html=True)
        with c2:
            wcls = "concern-high" if d["federal_wetland_acres"]>30 else "concern-mod" if d["federal_wetland_acres"]>10 else "concern-low"
            st.markdown(f"<div class='{wcls}'><b>Wetlands / Flood</b><br>{d['federal_wetland_acres']:.1f} ac wetlands<br>Flood Zone: {d['flood_zone']}</div>",unsafe_allow_html=True)
        with c3:
            pcls = "concern-high" if d["permits_needed"]>10 else "concern-mod" if d["permits_needed"]>5 else "concern-low"
            st.markdown(f"<div class='{pcls}'><b>Permits</b><br>{d['permits_needed']} total<br>{d['federal_permits']} Fed / {d['state_permits']} State</div>",unsafe_allow_html=True)

        st.markdown("### Key Metrics")
        m1,m2,m3,m4,m5,m6 = st.columns(6)
        with m1: st.metric("Solar",f"{d['solar_max_capacity_mw']} MW")
        with m2: st.metric("Wind",f"{d['wind_max_capacity_mw']} MW")
        with m3: st.metric("Irradiance",f"{d['solar_irradiance_wm2']} W/m2")
        with m4: st.metric("Wind Speed",f"{d['avg_wind_speed_ms']} m/s")
        with m5: st.metric("Trans. Dist",f"{d['nearest_trans_dist_mi']} mi")
        with m6: st.metric("Land Value",f"${d['land_value_per_acre']:,}/ac")

        st.markdown("### Value & Risk Indexes")
        vi_c, ri_c = st.columns(2)
        with vi_c: st.plotly_chart(idx_chart(d["value_index"],"Value Index",["#ef4444","#f59e0b","#22c55e"]),use_container_width=True)
        with ri_c: st.plotly_chart(idx_chart(d["risk_index"],"Risk Index",["#22c55e","#f59e0b","#ef4444"]),use_container_width=True)

        st.markdown("### Score Breakdown")
        cats = list(bd.keys()); vals = list(bd.values())
        fig_r = go.Figure(go.Scatterpolar(r=vals+[vals[0]],theta=cats+[cats[0]],fill="toself",fillcolor="rgba(99,102,241,0.2)",line=dict(color="#6366f1",width=2)))
        fig_r.update_layout(polar=dict(bgcolor="rgba(0,0,0,0)",radialaxis=dict(visible=True,range=[0,100])),showlegend=False,height=350,margin=dict(l=60,r=60,t=30,b=30),paper_bgcolor="rgba(0,0,0,0)",font=dict(color=BLACK))
        st.plotly_chart(fig_r,use_container_width=True)

    # ━━━ ENVIRONMENTAL ━━━
    with tab_env:
        st.markdown("### Soil Analysis")
        soil_df = pd.DataFrame(d["soils"])
        disp_cols = {"type":"Type","quality":"Quality","group":"Group","pct":"Coverage %","suitability":"Suitability","hydric":"Hydric","drainage":"Drainage","bedrock_ft":"Bedrock (ft)","farmland":"Farmland Status"}
        soil_df = soil_df.rename(columns=disp_cols)
        soil_df["Hydric"] = soil_df["Hydric"].map({0:"No",1:"Yes"})
        st.dataframe(soil_df[list(disp_cols.values())],use_container_width=True,hide_index=True)

        s1,s2 = st.columns(2)
        with s1:
            fig = px.bar(soil_df,x="Type",y="Suitability",color="Suitability",color_continuous_scale=["#ef4444","#f59e0b","#22c55e"],range_color=[0,100],title="Soil Suitability")
            fig.update_layout(height=280,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",font=dict(color=BLACK),coloraxis_showscale=False)
            st.plotly_chart(fig,use_container_width=True)
        with s2:
            fig2 = px.bar(soil_df,x="Type",y="Bedrock (ft)",title="Bedrock Depth",color="Bedrock (ft)",color_continuous_scale=["#fbbf24","#22c55e"])
            fig2.update_layout(height=280,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",font=dict(color=BLACK),coloraxis_showscale=False)
            st.plotly_chart(fig2,use_container_width=True)

        st.markdown("### Protected Species")
        if d["species_list"]:
            for sp in d["species_list"]:
                ccls = "concern-high" if sp["concern"]=="Species of Concern" else "concern-mod"
                st.markdown(f"<div class='{ccls}'><b>{sp['name']}</b> (<i>{sp['scientific']}</i>)<br>Status: <b>{sp['status']}</b> | Assessment: <b>{sp['concern']}</b></div>",unsafe_allow_html=True)
        else:
            st.success("No protected species of concern identified in this area.")

        st.markdown("### Wetlands & Flood")
        wc1,wc2,wc3 = st.columns(3)
        with wc1: st.metric("Wetland Acres",f"{d['federal_wetland_acres']:.1f}")
        with wc2: st.metric("Flood Zone",d["flood_zone"])
        with wc3: st.metric("Flood Score",f"{d['flood_risk_score']}/100")

        st.markdown("### Land Cover")
        lc_df = pd.DataFrame(d["land_cover"])
        fig_lc = px.pie(lc_df,values="acres",names="type",hole=0.4,color_discrete_sequence=px.colors.qualitative.Set3)
        fig_lc.update_layout(height=320,paper_bgcolor="rgba(0,0,0,0)",font=dict(color=BLACK))
        st.plotly_chart(fig_lc,use_container_width=True)

        st.markdown("### Topography")
        t1,t2,t3,t4 = st.columns(4)
        with t1: st.metric("Elevation",f"{d['avg_elevation_ft']:,} ft")
        with t2: st.metric("Slope (avg)",f"{d['avg_slope_deg']}°")
        with t3: st.metric("Precipitation",f"{d['annual_precip_in']} in/yr")
        with t4: st.metric("Temp (H/L)",f"{d['avg_high_temp_f']}° / {d['avg_low_temp_f']}°F")

    # ━━━ INFRASTRUCTURE ━━━
    with tab_infra:
        st.markdown("### Grid Access")
        g1,g2,g3 = st.columns(3)
        with g1: st.metric("Trans. Distance",f"{d['nearest_trans_dist_mi']} mi"); st.metric("Capacity",f"{d['nearest_trans_capacity_mw']} MW")
        with g2: st.metric("Substation",f"{d['sub_name']}"); st.metric("Distance",f"{d['nearest_sub_dist_mi']} mi")
        with g3: st.metric("Market",d["wholesale_market"]); st.metric("Sentiment",d["community_sentiment"])

        st.markdown("### Solar Potential")
        so1,so2,so3,so4 = st.columns(4)
        with so1: st.metric("Lease",f"${d['solar_lease_per_acre']}/ac/yr")
        with so2: st.metric("Capacity",f"{d['solar_max_capacity_mw']} MW")
        with so3: st.metric("Output",f"{d['solar_max_annual_mwh']:,} MWh/yr")
        with so4: st.metric("Panels",f"{d['solar_panels_possible']:,}")

        st.markdown("### Wind Potential")
        wi1,wi2,wi3,wi4 = st.columns(4)
        with wi1: st.metric("Lease",f"${d['wind_lease_per_acre']}/ac/yr")
        with wi2: st.metric("Capacity",f"{d['wind_max_capacity_mw']} MW")
        with wi3: st.metric("Output",f"{d['wind_max_annual_mwh']:,} MWh/yr")
        with wi4: st.metric("Turbines",f"{d['wind_turbines_possible']}")

    # ━━━ MARKET ━━━
    with tab_market:
        st.markdown(f"### {d['wholesale_market']} Market Pricing")
        st.caption("The price series below is synthetic. Upload real nodal LMP data in G | Grid & Nodal for actual price analysis.")
        np.random.seed(42)
        base = {"ERCOT":38,"MISO":30,"PJM":42,"CAISO":52,"SPP":28,"NYISO":48}.get(d["wholesale_market"],35)
        lmp = generate_lmp_history(base)
        fig_l = px.area(lmp,x="Date",y="LMP ($/MWh)",title="Illustrative LMP pattern (synthetic, not market data)")
        fig_l.update_traces(fillcolor="rgba(99,102,241,0.2)",line_color="#6366f1")
        fig_l.update_layout(height=320,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",font=dict(color=BLACK),xaxis=dict(gridcolor=LINE),yaxis=dict(gridcolor=LINE))
        st.plotly_chart(fig_l,use_container_width=True)

        mc1,mc2,mc3,mc4 = st.columns(4)
        with mc1: st.metric("Avg LMP",f"${lmp['LMP ($/MWh)'].mean():.1f}/MWh")
        with mc2: st.metric("Peak LMP",f"${lmp['LMP ($/MWh)'].max():.1f}/MWh")
        with mc3: st.metric("Min LMP",f"${lmp['LMP ($/MWh)'].min():.1f}/MWh")
        with mc4: st.metric("Volatility",f"{lmp['LMP ($/MWh)'].std():.1f}")

        st.markdown("### Revenue Estimate")
        st.caption("Illustrative only: modeled output × synthetic prices. Not a revenue forecast.")
        solar_rev = d["solar_max_annual_mwh"] * lmp["LMP ($/MWh)"].mean() / 1000
        wind_rev = d["wind_max_annual_mwh"] * lmp["LMP ($/MWh)"].mean() / 1000
        r1,r2,r3 = st.columns(3)
        with r1: st.metric("Solar Revenue",f"${solar_rev:,.0f}k/yr")
        with r2: st.metric("Wind Revenue",f"${wind_rev:,.0f}k/yr")
        with r3: st.metric("Solar Lease Income",f"${d['solar_lease_per_acre']*acres:,}/yr")

    # ━━━ EXPORT ━━━
    with tab_export:
        st.markdown("### Download Report")
        pdf_bytes = build_pdf(d, score, bd)
        fname = f"SiteIQ_{county.replace(' ','_')}_{state}_{datetime.now().strftime('%Y%m%d')}.pdf"
        st.download_button("Download PDF Report", data=pdf_bytes, file_name=fname, mime="application/pdf", type="primary")

        st.divider()
        e1,e2 = st.columns(2)
        with e1:
            csv = pd.DataFrame([{"lat":lat,"lon":lon,"county":county,"state":state,"acres":acres,
                "score":score,"solar_mw":d["solar_max_capacity_mw"],"wind_mw":d["wind_max_capacity_mw"],
                "trans_dist":d["nearest_trans_dist_mi"],"wetland_ac":d["federal_wetland_acres"],
                "flood":d["flood_zone"],"species":d["species_concerns"],"sentiment":d["community_sentiment"],
                "market":d["wholesale_market"],"land_value":d["land_value_per_acre"]}])
            st.download_button("Download CSV",csv.to_csv(index=False),file_name="SiteIQ_analysis.csv",mime="text/csv")
        with e2:
            geo = {"type":"FeatureCollection","features":[{"type":"Feature",
                "geometry":{"type":"Point","coordinates":[lon,lat]},
                "properties":{"score":score,"acres":acres,"county":county,"state":state}}]}
            st.download_button("Download GeoJSON",json.dumps(geo,indent=2),file_name="SiteIQ_site.geojson",mime="application/json")


# ============================================================
# LOCATION EXPLORER: SEPARATE RENEWABLE AND TRANSMISSION MAPS
# ============================================================

# Main workspace tabs follow the SIGNAL flow as closely as the existing
# feature set permits. SiteIQ includes the site/community screening tools;
# Transmission network covers interconnection/grid visibility; asset and
# project views support alternatives/competitor review. Land & Real Estate is last.
# The selected SIGNAL letter controls which main section is displayed.
if selected_signal == "S":
    render_siteiq()


def _read_signal_table(upload):
    """Read an uploaded CSV/Excel evidence file without forcing asset-register columns onto it."""
    check_upload_size(upload)
    filename = str(getattr(upload, "name", "")).lower()
    content = upload.getvalue() if hasattr(upload, "getvalue") else upload.read()
    if filename.endswith(".csv"):
        return pd.read_csv(io.BytesIO(content))
    if filename.endswith(".xlsx"):
        return pd.read_excel(io.BytesIO(content), engine="openpyxl")
    if filename.endswith(".xls"):
        return pd.read_excel(io.BytesIO(content), engine="xlrd")
    raise ValueError("Use a CSV, XLSX or XLS file.")


def fit_map_view(latitudes, longitudes, width=1350, height=700, zoom_padding=0.45):
    """Calculate a map center/zoom that fits the supplied geographic extent."""
    import math

    clean_pairs = []
    for lat, lon in zip(latitudes, longitudes):
        try:
            lat = float(lat)
            lon = float(lon)
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(lat) and math.isfinite(lon)):
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            clean_pairs.append((lat, lon))

    if not clean_pairs:
        return {"lat": 39.0, "lon": -98.0}, 3.0

    lats = [p[0] for p in clean_pairs]
    lons = [p[1] for p in clean_pairs]
    lat_min, lat_max = min(lats), max(lats)
    lon_min, lon_max = min(lons), max(lons)
    center = {"lat": (lat_min + lat_max) / 2, "lon": (lon_min + lon_max) / 2}

    # Use projected Mercator span for vertical fitting and geographic span for
    # horizontal fitting. The margin ensures endpoints are not clipped.
    lon_span = max(lon_max - lon_min, 0.02)
    zoom_x = math.log2((width * 360.0) / (512.0 * lon_span))

    def mercator_y(latitude):
        latitude = max(-85.0, min(85.0, latitude))
        radians = math.radians(latitude)
        return math.log(math.tan(math.pi / 4.0 + radians / 2.0))

    mercator_span = max(mercator_y(lat_max) - mercator_y(lat_min), 0.0001)
    zoom_y = math.log2((height * 2.0 * math.pi) / (512.0 * mercator_span))
    zoom = max(0.0, min(15.0, min(zoom_x, zoom_y) - zoom_padding))
    return center, zoom


if selected_signal == "A":
    st.markdown(
        '<div class="section-title">A — Alternatives & Competitor Landscape</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        "Compare mapped existing and proposed renewable assets around a candidate site, "
        "and review alternative assets by technology, location and reported capacity."
    )
    st.caption(
        f"Current technology selection: {technology_choice}. Counts below represent source records; "
        "one development project can have multiple generator records."
    )

    alt_count = len(filtered)
    alt_capacity = pd.to_numeric(filtered["nameplate_capacity_mw"], errors="coerce").sum(min_count=1)
    alt_bess_energy = pd.to_numeric(filtered["energy_capacity_mwh"], errors="coerce").sum(min_count=1)
    alt_k1, alt_k2, alt_k3 = st.columns(3)
    alt_k1.metric("Matching asset records", f"{alt_count:,}")
    alt_k2.metric(
        "Reported nameplate capacity",
        f"{alt_capacity:,.0f} MW" if pd.notna(alt_capacity) else "Not reported",
    )
    alt_k3.metric(
        "Reported BESS energy capacity",
        f"{alt_bess_energy:,.0f} MWh" if pd.notna(alt_bess_energy) else "Not reported",
    )

    st.markdown("### Renewable asset map")
    st.caption(
        "Use the technology selector above the workspace to view all technologies or focus on Solar, Wind or BESS. "
        "The transmission network is available in G — Grid & Nodal Positioning Insights."
    )

    if transmission_load_errors:
        with st.expander("Transmission / grid file loading errors", expanded=False):
            for message in transmission_load_errors:
                st.warning(message)

    # Sanitize asset coordinates and keep this map independent of grid features.
    map_data = filtered.dropna(subset=["latitude", "longitude"]).copy()
    map_data["latitude"] = pd.to_numeric(map_data["latitude"], errors="coerce")
    map_data["longitude"] = pd.to_numeric(map_data["longitude"], errors="coerce")
    map_data = map_data[
        map_data["latitude"].between(-90, 90)
        & map_data["longitude"].between(-180, 180)
    ]

    selected_site_lat = st.session_state.get("sel_lat")
    selected_site_lon = st.session_state.get("sel_lon")
    if selected_site_lat is not None and selected_site_lon is not None and not map_data.empty:
        # Great-circle distance is appropriate for shortlist screening, not surveying.
        lat1 = np.radians(float(selected_site_lat))
        lon1 = np.radians(float(selected_site_lon))
        lat2 = np.radians(map_data["latitude"].astype(float).to_numpy())
        lon2 = np.radians(map_data["longitude"].astype(float).to_numpy())
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        haversine = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
        map_data["Distance from selected site (mi)"] = 3958.8 * 2 * np.arcsin(np.sqrt(np.clip(haversine, 0, 1)))
        radius_mi = st.select_slider(
            "Nearby asset search radius",
            options=[10, 25, 50, 100, 200],
            value=50,
            format_func=lambda value: f"{value} miles",
            key="signal_alternatives_radius",
        )
        nearby_assets = map_data[map_data["Distance from selected site (mi)"] <= radius_mi].copy()
        nearby_assets = nearby_assets.sort_values("Distance from selected site (mi)").head(100)
        st.markdown("### Nearby assets for comparison")
        st.caption(
            f"Selected SiteIQ point: {float(selected_site_lat):.5f}, {float(selected_site_lon):.5f}. "
            "Distances are straight-line estimates and do not represent electrical distance or interconnection feasibility."
        )
        if nearby_assets.empty:
            st.info(f"No matching asset records with valid coordinates were found within {radius_mi} miles.")
        else:
            nearby_cols = [
                col for col in [
                    "plant_name", "technology_display", "state", "county", "entity_name",
                    "nameplate_capacity_mw", "energy_capacity_mwh", "status",
                    "Distance from selected site (mi)",
                ] if col in nearby_assets.columns
            ]
            nearby_display = nearby_assets[nearby_cols].rename(columns={
                "plant_name": "Asset", "technology_display": "Technology", "state": "State",
                "county": "County", "entity_name": "Owner / entity",
                "nameplate_capacity_mw": "Capacity (MW)", "energy_capacity_mwh": "Energy (MWh)",
                "status": "Status",
            })
            st.dataframe(nearby_display, use_container_width=True, hide_index=True, height=300)
    else:
        st.info("Select a candidate point in S | Site Intelligence to see nearby alternative and competing asset records.")

    if not map_data.empty:
        asset_center, asset_zoom = fit_map_view(
            map_data["latitude"].tolist(), map_data["longitude"].tolist(),
            height=560, zoom_padding=0.55,
        )
        map_kwargs = dict(
            data_frame=map_data,
            lat="latitude",
            lon="longitude",
            color="technology_display",
            color_discrete_map=TECH_COLORS,
            hover_name="plant_name",
            hover_data={
                "state": True,
                "county": True,
                "plant_code": True,
                "generator_id": True,
                "nameplate_capacity_mw": ":,.2f",
                "status": True,
                "latitude": False,
                "longitude": False,
            },
            center=asset_center,
            zoom=asset_zoom,
            height=560,
            labels={
                "technology_display": "Technology",
                "plant_code": "Plant code",
                "generator_id": "Generator ID",
                "nameplate_capacity_mw": "Capacity (MW)",
                "status": "Status",
            },
        )
        if USE_MAPLIBRE_API:
            fig_assets = px.scatter_map(map_style="open-street-map", **map_kwargs)
        else:
            fig_assets = px.scatter_mapbox(mapbox_style="open-street-map", **map_kwargs)

        fig_assets.update_layout(
            **{MAP_LAYOUT_KEY: dict(
                style="open-street-map", center=asset_center, zoom=asset_zoom,
            )},
            font=dict(family=FONT, size=13, color=BLACK),
            paper_bgcolor=BG,
            margin=dict(t=10, b=10, l=10, r=10),
            legend=dict(
                title=dict(text="Technology"),
                font=dict(family=FONT, size=12, color=BLACK),
                bgcolor="rgba(251,249,247,0.94)",
                x=0.015, y=0.985, xanchor="left", yanchor="top",
            ),
        )
        st.plotly_chart(fig_assets, use_container_width=True, key="renewable_assets_map")
    else:
        st.info("No renewable assets with valid coordinates match the current technology filter.")


# ============================================================
# DEDICATED TRANSMISSION NETWORK MAP
# ============================================================

if selected_signal == "G":
    st.markdown(
        '<div class="section-title">G — Grid & Nodal Positioning Insights</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        "Explore transmission infrastructure and analyze historical nodal prices. "
        "Local transmission files are colored by their reported voltage; uploaded LMP data is analyzed as supplied."
    )

    # Render grid geometry supplied in the repository or uploaded in the sidebar.
    if transmission_groups or not grid_points.empty:
        grid_fig = go.Figure()
        grid_traces, _grid_color_map = transmission_line_traces(transmission_groups)
        for _trace in grid_traces:
            grid_fig.add_trace(_trace)

        if not grid_points.empty:
            _valid_grid_points = grid_points.copy()
            _valid_grid_points["latitude"] = pd.to_numeric(_valid_grid_points["latitude"], errors="coerce")
            _valid_grid_points["longitude"] = pd.to_numeric(_valid_grid_points["longitude"], errors="coerce")
            _valid_grid_points = _valid_grid_points.dropna(subset=["latitude", "longitude"])
            if not _valid_grid_points.empty:
                grid_fig.add_trace(
                    MAP_TRACE_CLASS(
                        lon=_valid_grid_points["longitude"],
                        lat=_valid_grid_points["latitude"],
                        mode="markers",
                        marker=dict(size=8, color=RED, opacity=0.9),
                        text=_valid_grid_points["name"].astype(str),
                        name="Grid points / substations",
                        hovertemplate="<b>%{text}</b><br>Grid point<extra></extra>",
                    )
                )

        _grid_lats = []
        _grid_lons = []
        for _segments in transmission_groups.values():
            for _lons, _lats in _segments:
                _grid_lons.extend(_lons)
                _grid_lats.extend(_lats)
        if not grid_points.empty:
            _grid_lats.extend(pd.to_numeric(grid_points["latitude"], errors="coerce").dropna().tolist())
            _grid_lons.extend(pd.to_numeric(grid_points["longitude"], errors="coerce").dropna().tolist())
        _grid_center, _grid_zoom = fit_map_view(_grid_lats, _grid_lons, height=560, zoom_padding=0.6)
        grid_fig.update_layout(
            **{MAP_LAYOUT_KEY: dict(style="open-street-map", center=_grid_center, zoom=_grid_zoom)},
            height=560,
            margin=dict(t=15, b=10, l=10, r=10),
            paper_bgcolor=BG,
            plot_bgcolor=BG,
            font=dict(family=FONT, size=12, color=BLACK),
            legend=dict(bgcolor="rgba(251,249,247,0.92)", title="Voltage / layer"),
        )
        st.plotly_chart(grid_fig, use_container_width=True, key="signal_transmission_grid_map")
        st.caption(
            f"Loaded {transmission_segment_count:,} line segment(s) and {len(grid_points):,} point record(s) "
            f"from: {', '.join(transmission_source_names) if transmission_source_names else 'uploaded/repository grid files'}. "
            "Displayed geometries and voltage labels reflect the supplied dataset; they do not establish available transfer capacity."
        )
    else:
        st.caption("No local transmission geometry is loaded. You can add CSV, GeoJSON, KML or KMZ files using the sidebar; the standalone transmission line map below remains available.")

    st.markdown("### U.S. substation map")
    # Standalone map component: no MapScaping article, banner, sidebar, or page content.
    # The live HIFLD-derived ArcGIS feature layer is rendered directly in Leaflet.
    st.components.v1.html(
        r"""
        <!doctype html>
        <html lang="en">
        <head>
          <meta charset="utf-8">
          <meta name="viewport" content="width=device-width, initial-scale=1">
          <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
          <link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css">
          <link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css">
          <style>
            html, body { margin:0; padding:0; width:100%; height:100%; overflow:hidden; font-family:Arial,sans-serif; }
            #map { width:100%; height:650px; background:#e9eff2; border:1px solid #d6dce2; border-radius:10px; }
            .leaflet-container { font:12px Arial,sans-serif; }
            .map-toolbar { display:flex; flex-wrap:wrap; gap:8px; align-items:center; padding:10px 12px; background:rgba(255,255,255,.97); border:1px solid #d8dee6; border-radius:9px; box-shadow:0 2px 12px rgba(16,30,54,.16); max-width:min(680px, calc(100vw - 72px)); }
            .map-toolbar .map-title { font-size:13px; font-weight:700; letter-spacing:.04em; color:#17263f; margin-right:4px; white-space:nowrap; }
            .map-toolbar input, .map-toolbar select { height:34px; border:1px solid #cbd3dd; border-radius:6px; padding:0 9px; color:#18263d; background:#fff; font-size:12px; min-width:120px; }
            .map-toolbar input { width:235px; min-width:150px; }
            .map-toolbar button { height:34px; border:0; border-radius:6px; padding:0 12px; background:#c8102e; color:#fff; font-weight:700; cursor:pointer; }
            .map-toolbar button.secondary { background:#263c60; }
            .map-toolbar button:hover { filter:brightness(.94); }
            .map-legend { background:rgba(255,255,255,.96); padding:10px 12px; border:1px solid #d8dee6; border-radius:8px; color:#263448; box-shadow:0 2px 10px rgba(16,30,54,.12); line-height:1.65; }
            .map-legend .legend-title { font-weight:700; font-size:11px; letter-spacing:.04em; margin-bottom:4px; }
            .legend-dot { display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:7px; border:1px solid rgba(0,0,0,.2); }
            .map-status { color:#43536a; font-size:11px; padding:4px 7px; background:rgba(255,255,255,.9); border-radius:5px; }
            .leaflet-popup-content { line-height:1.55; min-width:190px; }
            .popup-title { font-weight:700; color:#17263f; font-size:13px; margin-bottom:5px; }
            .popup-grid { display:grid; grid-template-columns:100px 1fr; gap:3px 8px; }
            .popup-key { color:#66758a; }
            .popup-val { color:#1f2c40; font-weight:600; overflow-wrap:anywhere; }
            @media (max-width:700px) {
              #map { height:590px; }
              .map-toolbar { max-width:calc(100vw - 58px); }
              .map-toolbar .map-title { width:100%; }
              .map-toolbar input { width:100%; flex:1 1 100%; }
              .map-toolbar select { flex:1 1 140px; }
            }
          </style>
        </head>
        <body>
          <div id="map"></div>
          <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
          <script src="https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js"></script>
          <script src="https://unpkg.com/esri-leaflet@3.0.19/dist/esri-leaflet.js"></script>
          <script src="https://unpkg.com/esri-leaflet-cluster@3.0.1/dist/esri-leaflet-cluster.js"></script>
          <script>
            (function () {
              const layerUrl = 'https://services.arcgis.com/HQ0xoN0EzDPBOEci/ArcGIS/rest/services/Substations/FeatureServer/0';
              const map = L.map('map', { zoomControl:true, preferCanvas:true }).setView([33.3787, -98.2178], 9);
              L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
                maxZoom:19,
                attribution:'&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a> contributors | Substation data: HIFLD-derived ArcGIS feature layer'
              }).addTo(map);
              L.control.scale({ imperial:true, metric:true, position:'bottomleft' }).addTo(map);

              const toolbar = L.control({ position:'topright' });
              toolbar.onAdd = function () {
                const div = L.DomUtil.create('div', 'map-toolbar');
                div.innerHTML = `
                  <span class="map-title">SUBSTATION EXPLORER</span>
                  <input id="placeSearch" type="search" placeholder="Search address, city, ZIP or place" aria-label="Search location">
                  <button id="searchButton" type="button">Search</button>
                  <select id="voltageFilter" aria-label="Filter by voltage">
                    <option value="1=1">All voltage classes</option>
                    <option value="MAX_VOLT >= 345">345 kV and above</option>
                    <option value="MAX_VOLT >= 100 AND MAX_VOLT < 345">100 to 344 kV</option>
                    <option value="MAX_VOLT < 100">Below 100 kV</option>
                    <option value="MAX_VOLT IS NULL">Voltage not recorded</option>
                  </select>
                  <button id="locateButton" type="button" class="secondary">My location</button>
                  <span id="mapStatus" class="map-status">Loading substation layer…</span>
                `;
                L.DomEvent.disableClickPropagation(div);
                L.DomEvent.disableScrollPropagation(div);
                return div;
              };
              toolbar.addTo(map);

              const legend = L.control({ position:'bottomright' });
              legend.onAdd = function () {
                const div = L.DomUtil.create('div', 'map-legend');
                div.innerHTML = `
                  <div class="legend-title">MAXIMUM OPERATING VOLTAGE</div>
                  <div><span class="legend-dot" style="background:#c8102e"></span>345 kV and above</div>
                  <div><span class="legend-dot" style="background:#f28c28"></span>100 to 344 kV</div>
                  <div><span class="legend-dot" style="background:#2876d2"></span>Below 100 kV</div>
                  <div><span class="legend-dot" style="background:#9aa3af"></span>Voltage not recorded</div>
                `;
                return div;
              };
              legend.addTo(map);

              const fields = ['FID','NAME','CITY','STATE','ZIP','TYPE','STATUS','COUNTY','LINES','MAX_VOLT','MIN_VOLT','MAX_INFER','MIN_INFER'];
              function voltageColor(props) {
                if (props.MAX_VOLT === null || props.MAX_VOLT === undefined || props.MAX_VOLT === '') return '#9aa3af';
                const v = Number(props.MAX_VOLT);
                if (!Number.isFinite(v)) return '#9aa3af';
                if (v >= 345) return '#c8102e';
                if (v >= 100) return '#f28c28';
                return '#2876d2';
              }
              function safe(value) {
                return String(value === null || value === undefined || value === '' ? 'Not recorded' : value)
                  .replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
              }
              function popup(feature) {
                const p = feature.properties || {};
                const name = p.NAME || 'Unnamed substation';
                const rows = [
                  ['City / State', [p.CITY, p.STATE].filter(Boolean).join(', ') || 'Not recorded'],
                  ['County', p.COUNTY],
                  ['ZIP', p.ZIP],
                  ['Max voltage', p.MAX_VOLT === null || p.MAX_VOLT === undefined ? 'Not recorded' : `${p.MAX_VOLT} kV`],
                  ['Min voltage', p.MIN_VOLT === null || p.MIN_VOLT === undefined ? 'Not recorded' : `${p.MIN_VOLT} kV`],
                  ['Connected lines', p.LINES],
                  ['Status', p.STATUS],
                  ['Facility type', p.TYPE]
                ];
                return `<div class="popup-title">${safe(name)}</div><div class="popup-grid">${rows.map(r => `<span class="popup-key">${safe(r[0])}</span><span class="popup-val">${safe(r[1])}</span>`).join('')}</div>`;
              }

              const substationLayer = L.esri.Cluster.featureLayer({
                url: layerUrl,
                where: "TYPE = 'SUBSTATION'",
                fields: fields,
                pointToLayer: function (feature, latlng) {
                  return L.circleMarker(latlng, {
                    radius:5,
                    color:'#ffffff',
                    weight:1.1,
                    fillColor:voltageColor(feature.properties || {}),
                    fillOpacity:0.9
                  });
                },
                onEachFeature: function (feature, layer) {
                  layer.bindPopup(popup(feature));
                },
                spiderfyOnMaxZoom:true,
                showCoverageOnHover:false,
                removeOutsideVisibleBounds:true,
                maxClusterRadius:45,
                chunkedLoading:true
              });
              substationLayer.on('loading', function () {
                const el = document.getElementById('mapStatus');
                if (el) el.textContent = 'Loading substations in this view…';
              });
              substationLayer.on('load', function () {
                const el = document.getElementById('mapStatus');
                if (el) {
                  let n = 0;
                  substationLayer.eachFeature(function () { n += 1; });
                  el.textContent = `${n.toLocaleString()} features loaded in view`;
                }
              });
              substationLayer.on('requesterror', function () {
                const el = document.getElementById('mapStatus');
                if (el) el.textContent = 'Substation service could not be reached';
              });
              substationLayer.addTo(map);

              function searchLocation() {
                const input = document.getElementById('placeSearch');
                const query = input.value.trim();
                const status = document.getElementById('mapStatus');
                if (!query) { status.textContent = 'Enter an address, city or ZIP'; return; }
                status.textContent = 'Searching location…';
                const url = 'https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&countrycodes=us&q=' + encodeURIComponent(query);
                fetch(url, { headers: { 'Accept':'application/json' } })
                  .then(response => { if (!response.ok) throw new Error('Search service unavailable'); return response.json(); })
                  .then(results => {
                    if (!results.length) { status.textContent = 'No matching U.S. location found'; return; }
                    const item = results[0];
                    map.setView([Number(item.lat), Number(item.lon)], 12);
                    status.textContent = 'Centered on ' + (item.name || query);
                  })
                  .catch(() => { status.textContent = 'Location search unavailable; try a city or ZIP'; });
              }
              document.getElementById('searchButton').addEventListener('click', searchLocation);
              document.getElementById('placeSearch').addEventListener('keydown', function (event) {
                if (event.key === 'Enter') searchLocation();
              });
              document.getElementById('voltageFilter').addEventListener('change', function (event) {
                substationLayer.setWhere("TYPE = 'SUBSTATION' AND (" + event.target.value + ")");
              });
              document.getElementById('locateButton').addEventListener('click', function () {
                const status = document.getElementById('mapStatus');
                if (!navigator.geolocation) { status.textContent = 'Location is not supported in this browser'; return; }
                status.textContent = 'Finding your location…';
                navigator.geolocation.getCurrentPosition(
                  pos => { map.setView([pos.coords.latitude, pos.coords.longitude], 12); status.textContent = 'Centered on your location'; },
                  () => { status.textContent = 'Location permission was not available'; },
                  { enableHighAccuracy:false, timeout:10000, maximumAge:60000 }
                );
              });
              setTimeout(() => map.invalidateSize(), 250);
              window.addEventListener('resize', () => map.invalidateSize());
            })();
          </script>
        </body>
        </html>
        """,
        height=665,
        scrolling=False,
    )
    st.caption(
        "Standalone HIFLD-derived substation feature layer. The underlying ArcGIS layer primarily represents transmission substations at 69 kV and above; lower-voltage coverage may be incomplete. "
        "Facility locations and attributes are for screening only and do not indicate available interconnection capacity."
    )

    st.markdown("### U.S. transmission line map")
    # Standalone transmission map in the same Leaflet style as the substation map.
    # The MapScaping article describes its interactive map as using the HIFLD
    # electric power transmission dataset; this component renders the public
    # ArcGIS line feature layer directly, without embedding the MapScaping page.
    st.components.v1.html(
        r"""
        <!doctype html>
        <html lang="en">
        <head>
          <meta charset="utf-8">
          <meta name="viewport" content="width=device-width, initial-scale=1">
          <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
          <style>
            html, body { margin:0; padding:0; width:100%; height:100%; overflow:hidden; font-family:Arial,sans-serif; }
            #map { width:100%; height:650px; background:#e9eff2; border:1px solid #d6dce2; border-radius:10px; }
            .leaflet-container { font:12px Arial,sans-serif; }
            .map-toolbar { display:flex; flex-wrap:wrap; gap:8px; align-items:center; padding:10px 12px; background:rgba(255,255,255,.97); border:1px solid #d8dee6; border-radius:9px; box-shadow:0 2px 12px rgba(16,30,54,.16); max-width:min(760px, calc(100vw - 72px)); }
            .map-toolbar .map-title { font-size:13px; font-weight:700; letter-spacing:.04em; color:#17263f; margin-right:4px; white-space:nowrap; }
            .map-toolbar input, .map-toolbar select { height:34px; border:1px solid #cbd3dd; border-radius:6px; padding:0 9px; color:#18263d; background:#fff; font-size:12px; min-width:120px; }
            .map-toolbar input { width:220px; min-width:150px; }
            .map-toolbar button { height:34px; border:0; border-radius:6px; padding:0 12px; background:#c8102e; color:#fff; font-weight:700; cursor:pointer; }
            .map-toolbar button.secondary { background:#263c60; }
            .map-toolbar button:hover { filter:brightness(.94); }
            .map-legend { background:rgba(255,255,255,.96); padding:10px 12px; border:1px solid #d8dee6; border-radius:8px; color:#263448; box-shadow:0 2px 10px rgba(16,30,54,.12); line-height:1.65; }
            .map-legend .legend-title { font-weight:700; font-size:11px; letter-spacing:.04em; margin-bottom:4px; }
            .legend-line { display:inline-block; width:19px; height:0; border-top:4px solid; margin-right:7px; vertical-align:middle; }
            .map-status { color:#43536a; font-size:11px; padding:4px 7px; background:rgba(255,255,255,.9); border-radius:5px; }
            .leaflet-popup-content { line-height:1.55; min-width:210px; }
            .popup-title { font-weight:700; color:#17263f; font-size:13px; margin-bottom:5px; }
            .popup-grid { display:grid; grid-template-columns:112px 1fr; gap:3px 8px; }
            .popup-key { color:#66758a; }
            .popup-val { color:#1f2c40; font-weight:600; overflow-wrap:anywhere; }
            @media (max-width:700px) {
              #map { height:590px; }
              .map-toolbar { max-width:calc(100vw - 58px); }
              .map-toolbar .map-title { width:100%; }
              .map-toolbar input { width:100%; flex:1 1 100%; }
              .map-toolbar select { flex:1 1 170px; }
            }
          </style>
        </head>
        <body>
          <div id="map"></div>
          <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
          <script src="https://unpkg.com/esri-leaflet@3.0.19/dist/esri-leaflet.js"></script>
          <script>
            (function () {
              const layerUrl = 'https://services2.arcgis.com/FiaPA4ga0iQKduv3/arcgis/rest/services/US_Electric_Power_Transmission_Lines/FeatureServer/0';
              const map = L.map('map', { zoomControl:true, preferCanvas:true }).setView([39.0, -98.0], 4);

              const osm = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
                maxZoom:19,
                attribution:'&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a> contributors | Transmission data: HIFLD-derived ArcGIS feature layer'
              });
              // Use OpenStreetMap as the default basemap. CARTO raster tiles now
              // require an API key, so this standalone map intentionally does not
              // request CARTO tiles or display a CARTO basemap option.
              const satellite = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
                maxZoom:19,
                attribution:'Tiles &copy; Esri'
              });
              const topo = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}', {
                maxZoom:19,
                attribution:'Tiles &copy; Esri'
              });
              osm.addTo(map);
              L.control.layers({ 'OpenStreetMap':osm, 'Satellite':satellite, 'Topographic':topo }, null, {collapsed:true, position:'topleft'}).addTo(map);
              L.control.scale({ imperial:true, metric:true, position:'bottomleft' }).addTo(map);

              const toolbar = L.control({ position:'topright' });
              toolbar.onAdd = function () {
                const div = L.DomUtil.create('div', 'map-toolbar');
                div.innerHTML = `
                  <span class="map-title">TRANSMISSION LINE EXPLORER</span>
                  <input id="placeSearch" type="search" placeholder="Search address, city, ZIP or place" aria-label="Search location">
                  <button id="searchButton" type="button">Search</button>
                  <select id="voltageFilter" aria-label="Filter by voltage class">
                    <option value="1=1">All voltage classes</option>
                    <option value="VOLTAGE > 100">High voltage (&gt;100 kV)</option>
                    <option value="VOLTAGE >= 35 AND VOLTAGE <= 100">Sub-transmission (35–100 kV)</option>
                    <option value="VOLTAGE < 35">Distribution (&lt;35 kV)</option>
                    <option value="VOLTAGE IS NULL">Unknown / other</option>
                  </select>
                  <button id="locateButton" type="button" class="secondary">My location</button>
                  <span id="mapStatus" class="map-status">Loading transmission lines…</span>
                `;
                L.DomEvent.disableClickPropagation(div);
                L.DomEvent.disableScrollPropagation(div);
                return div;
              };
              toolbar.addTo(map);

              const legend = L.control({ position:'bottomright' });
              legend.onAdd = function () {
                const div = L.DomUtil.create('div', 'map-legend');
                div.innerHTML = `
                  <div class="legend-title">VOLTAGE CLASS</div>
                  <div><span class="legend-line" style="border-color:#c8102e"></span>High voltage (&gt;100 kV)</div>
                  <div><span class="legend-line" style="border-color:#f28c28"></span>Sub-transmission (35–100 kV)</div>
                  <div><span class="legend-line" style="border-color:#24a36b"></span>Distribution (&lt;35 kV)</div>
                  <div><span class="legend-line" style="border-color:#9aa3af"></span>Unknown / other</div>
                `;
                return div;
              };
              legend.addTo(map);

              const fields = ['OBJECTID_1','ID','TYPE','STATUS','SOURCE','SOURCEDATE','VAL_METHOD','VAL_DATE','OWNER','VOLTAGE','VOLT_CLASS','INFERRED','SUB_1','SUB_2'];
              function voltageColor(props) {
                const value = props.VOLTAGE;
                if (value === null || value === undefined || value === '') return '#9aa3af';
                const v = Number(value);
                if (!Number.isFinite(v)) return '#9aa3af';
                if (v > 100) return '#c8102e';
                if (v >= 35) return '#f28c28';
                return '#24a36b';
              }
              function safe(value) {
                return String(value === null || value === undefined || value === '' ? 'Not recorded' : value)
                  .replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
              }
              function popup(feature) {
                const p = feature.properties || {};
                const name = p.ID ? `Transmission line ${p.ID}` : 'Transmission line';
                const rows = [
                  ['Voltage', p.VOLTAGE === null || p.VOLTAGE === undefined ? 'Not recorded' : `${p.VOLTAGE} kV`],
                  ['Voltage class', p.VOLT_CLASS],
                  ['From substation', p.SUB_1],
                  ['To substation', p.SUB_2],
                  ['Owner / operator', p.OWNER],
                  ['Line type', p.TYPE],
                  ['Operational status', p.STATUS],
                  ['Data source', p.SOURCE],
                  ['Validation method', p.VAL_METHOD],
                  ['Validation date', p.VAL_DATE],
                  ['Source date', p.SOURCEDATE],
                  ['Inferred attribute', p.INFERRED]
                ];
                return `<div class="popup-title">${safe(name)}</div><div class="popup-grid">${rows.map(r => `<span class="popup-key">${safe(r[0])}</span><span class="popup-val">${safe(r[1])}</span>`).join('')}</div>`;
              }

              const lineLayer = L.esri.featureLayer({
                url: layerUrl,
                where: '1=1',
                fields: fields,
                simplifyFactor: 0.5,
                precision: 5,
                style: function (feature) {
                  const color = voltageColor(feature.properties || {});
                  return { color:color, weight:1.5, opacity:0.86, lineCap:'round', lineJoin:'round' };
                },
                onEachFeature: function (feature, layer) {
                  layer.bindPopup(popup(feature), { maxWidth:340 });
                }
              });
              lineLayer.on('loading', function () {
                const el = document.getElementById('mapStatus');
                if (el) el.textContent = 'Loading transmission lines in this view…';
              });
              lineLayer.on('load', function () {
                const el = document.getElementById('mapStatus');
                if (el) {
                  let n = 0;
                  lineLayer.eachFeature(function () { n += 1; });
                  el.textContent = `${n.toLocaleString()} line features loaded in view`;
                }
              });
              lineLayer.on('requesterror', function () {
                const el = document.getElementById('mapStatus');
                if (el) el.textContent = 'Transmission line service could not be reached';
              });
              lineLayer.addTo(map);

              function searchLocation() {
                const input = document.getElementById('placeSearch');
                const query = input.value.trim();
                const status = document.getElementById('mapStatus');
                if (!query) { status.textContent = 'Enter an address, city or ZIP'; return; }
                status.textContent = 'Searching location…';
                const url = 'https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&countrycodes=us&q=' + encodeURIComponent(query);
                fetch(url, { headers: { 'Accept':'application/json' } })
                  .then(response => { if (!response.ok) throw new Error('Search service unavailable'); return response.json(); })
                  .then(results => {
                    if (!results.length) { status.textContent = 'No matching U.S. location found'; return; }
                    const item = results[0];
                    map.setView([Number(item.lat), Number(item.lon)], 10);
                    status.textContent = 'Centered on ' + (item.name || query);
                  })
                  .catch(() => { status.textContent = 'Location search unavailable; try a city or ZIP'; });
              }
              document.getElementById('searchButton').addEventListener('click', searchLocation);
              document.getElementById('placeSearch').addEventListener('keydown', function (event) {
                if (event.key === 'Enter') searchLocation();
              });
              document.getElementById('voltageFilter').addEventListener('change', function (event) {
                const status = document.getElementById('mapStatus');
                status.textContent = 'Applying voltage filter…';
                lineLayer.setWhere(event.target.value);
              });
              document.getElementById('locateButton').addEventListener('click', function () {
                const status = document.getElementById('mapStatus');
                if (!navigator.geolocation) { status.textContent = 'Location is not supported in this browser'; return; }
                status.textContent = 'Finding your location…';
                navigator.geolocation.getCurrentPosition(
                  pos => { map.setView([pos.coords.latitude, pos.coords.longitude], 10); status.textContent = 'Centered on your location'; },
                  () => { status.textContent = 'Location permission was not available'; },
                  { enableHighAccuracy:false, timeout:10000, maximumAge:60000 }
                );
              });
              setTimeout(() => map.invalidateSize(), 250);
              window.addEventListener('resize', () => map.invalidateSize());
            })();
          </script>
        </body>
        </html>
        """,
        height=665,
        scrolling=False,
    )
    st.caption(
        "Standalone transmission-line map using the HIFLD-derived ArcGIS feature layer referenced by MapScaping. "
        "It displays reported line geometry and attributes; voltage labels and source records may be incomplete or outdated. "
        "This is a screening reference and does not establish available transfer capacity or interconnection rights."
    )

    # ERCOT nodal workspace is an isolated companion module. It is rendered only
    # inside SIGNAL G, so the other SIGNAL sections and existing G features remain
    # unchanged. Keep the module file beside app.py in the GitHub repository.
    st.markdown('<div class="section-title">ERCOT Bus, Substation & Nodal Intelligence</div>', unsafe_allow_html=True)
    st.caption(
        "Search the ERCOT settlement-point registry, resolve bus and substation names, "
        "review voltage, load zone, hubs and resource nodes, then connect selected buses "
        "to uploaded LMP history or the available ERCOT DAM retrieval path."
    )
    try:
        from ercot_nodal_module import render_ercot_nodal_workspace
        with st.container(key="ercot_nodal_workspace"):
            render_ercot_nodal_workspace()
    except Exception as _ercot_nodal_error:
        st.error(f"ERCOT nodal workspace could not be loaded: {_ercot_nodal_error}")
        st.caption(
            "Check that ercot_nodal_module.py is uploaded beside app.py and that the "
            "existing requirements are installed. The rest of Sunstripe SELECT remains available."
        )

    st.markdown('<div class="section-title">Historical nodal price intelligence</div>', unsafe_allow_html=True)
    st.caption(
        "Upload actual day-ahead or real-time LMP data from an ISO/RTO or another authorized source. "
        "This workspace does not invent prices or claim a live market connection."
    )
    lmp_upload = st.file_uploader(
        "Upload nodal / LMP history (CSV or Excel)",
        type=["csv", "xlsx", "xls"],
        key="signal_lmp_history_upload",
        help="Include a timestamp/interval column and a numeric LMP or price column. A node column is optional.",
    )
    if lmp_upload is not None:
        try:
            lmp_data = _read_signal_table(lmp_upload)
            if lmp_data.empty:
                st.warning("The uploaded market-price file is empty.")
            else:
                _lmp_date_candidates = [c for c in lmp_data.columns if any(k in column_key(c) for k in ["datetime", "timestamp", "intervalending", "settlementdate", "date", "time"])]
                _lmp_price_candidates = [c for c in lmp_data.columns if any(k in column_key(c) for k in ["lmp", "price", "smp", "settlementpointprice"])]
                _lmp_date_default = _lmp_date_candidates[0] if _lmp_date_candidates else lmp_data.columns[0]
                _lmp_date_col = st.selectbox("Timestamp / date column", list(lmp_data.columns), index=list(lmp_data.columns).index(_lmp_date_default), key="signal_lmp_date_col")
                _lmp_price_default = _lmp_price_candidates[0] if _lmp_price_candidates else (lmp_data.columns[1] if len(lmp_data.columns) > 1 else lmp_data.columns[0])
                _lmp_price_col = st.selectbox("LMP / price column", list(lmp_data.columns), index=list(lmp_data.columns).index(_lmp_price_default), key="signal_lmp_price_col")
                _lmp_node_candidates = [c for c in lmp_data.columns if any(k in column_key(c) for k in ["settlementpoint", "pricingnode", "pnode", "node", "location", "hub", "bus"])]
                _lmp_work = lmp_data.copy()
                _lmp_work["_timestamp"] = pd.to_datetime(_lmp_work[_lmp_date_col], errors="coerce", utc=True)
                _lmp_work["_price"] = pd.to_numeric(_lmp_work[_lmp_price_col].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")
                _lmp_work = _lmp_work.dropna(subset=["_timestamp", "_price"]).sort_values("_timestamp")
                if _lmp_work.empty:
                    st.warning("No valid timestamp and numeric price records were found. Check your selected columns and file format.")
                else:
                    if _lmp_node_candidates:
                        _lmp_node_col = st.selectbox("Node / location filter (optional)", ["All nodes"] + _lmp_node_candidates, key="signal_lmp_node_col")
                        if _lmp_node_col != "All nodes":
                            _lmp_node_values = sorted(_lmp_work[_lmp_node_col].dropna().astype(str).unique().tolist())
                            if _lmp_node_values:
                                _selected_lmp_node = st.selectbox("Select node", _lmp_node_values[:2000], key="signal_lmp_node_value")
                                _lmp_work = _lmp_work[_lmp_work[_lmp_node_col].astype(str) == _selected_lmp_node]
                    if not _lmp_work.empty:
                        _lm1, _lm2, _lm3, _lm4, _lm5, _lm6 = st.columns(6)
                        _lm1.metric("Price intervals", f"{len(_lmp_work):,}")
                        _lm2.metric("Average LMP", f"${_lmp_work['_price'].mean():,.2f}/MWh")
                        _lm3.metric("Maximum LMP", f"${_lmp_work['_price'].max():,.2f}/MWh")
                        _lm4.metric("Minimum LMP", f"${_lmp_work['_price'].min():,.2f}/MWh")
                        _lm5.metric("Negative-price intervals", f"{(_lmp_work['_price'] < 0).sum():,}")
                        _lm6.metric("Price volatility (σ)", f"${_lmp_work['_price'].std():,.2f}/MWh" if len(_lmp_work) > 1 else "Not enough data")
                        _lmp_fig = px.line(_lmp_work, x="_timestamp", y="_price", title="Uploaded historical LMP", labels={"_timestamp": "Timestamp (UTC)", "_price": "LMP ($/MWh)"})
                        _lmp_fig = style_chart(_lmp_fig)
                        st.plotly_chart(_lmp_fig, use_container_width=True, key="signal_lmp_uploaded_chart")
                        st.caption("Statistics describe only the uploaded records and selected node. They are historical observations, not a forecast or a BESS revenue guarantee.")
                        st.download_button("Download cleaned LMP records", data=_lmp_work[['_timestamp', '_price']].rename(columns={'_timestamp': 'timestamp_utc', '_price': 'lmp_usd_per_mwh'}).to_csv(index=False).encode('utf-8'), file_name="sunstripe_cleaned_lmp.csv", mime="text/csv", key="signal_lmp_download")

                        _component_cols = [c for c in lmp_data.columns if c not in {_lmp_date_col, _lmp_price_col} and any(k in column_key(c) for k in ["congestion", "losscomponent", "congestioncomponent", "mcc", "mcl"])]
                        if _component_cols:
                            _component_data = _lmp_work[["_timestamp"] + _component_cols].copy()
                            for _component_col in _component_cols:
                                _component_data[_component_col] = pd.to_numeric(_component_data[_component_col].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")
                            _component_long = _component_data.melt(id_vars=["_timestamp"], value_vars=_component_cols, var_name="Component", value_name="$/MWh").dropna(subset=["$/MWh"])
                            if not _component_long.empty:
                                st.markdown("### Congestion and loss components")
                                _component_fig = px.line(_component_long, x="_timestamp", y="$/MWh", color="Component", title="Uploaded congestion / loss components")
                                _component_fig = style_chart(_component_fig)
                                st.plotly_chart(_component_fig, use_container_width=True, key="signal_lmp_components_chart")
                        else:
                            st.caption("Separate congestion/loss analysis will appear when the uploaded source includes component columns such as congestion or loss components / MCC / MCL.")

                        st.markdown("### BESS arbitrage spread benchmark")
                        st.caption("A simple daily price-spread screen using the uploaded prices. It is not optimized dispatch and excludes degradation, fees, charging constraints, outages, ancillary services and network limits.")
                        _bess_c1, _bess_c2, _bess_c3 = st.columns(3)
                        _bess_power_mw = _bess_c1.number_input("BESS power (MW)", min_value=1.0, max_value=2000.0, value=100.0, step=10.0, key="signal_bess_power_mw")
                        _bess_duration_h = _bess_c2.selectbox("Storage duration", [2, 4], index=1, format_func=lambda value: f"{value}-hour", key="signal_bess_duration_hours")
                        _bess_rte_pct = _bess_c3.slider("Round-trip efficiency (%)", min_value=60, max_value=100, value=88, step=1, key="signal_bess_rte_pct")
                        _unique_times = _lmp_work["_timestamp"].drop_duplicates().sort_values()
                        _interval_hours_series = _unique_times.diff().dt.total_seconds().div(3600)
                        _valid_intervals = _interval_hours_series[(_interval_hours_series > 0) & (_interval_hours_series <= 2)]
                        _interval_hours = float(_valid_intervals.median()) if not _valid_intervals.empty else 1.0
                        _intervals_per_leg = max(1, int(np.ceil(float(_bess_duration_h) / _interval_hours)))
                        _daily_spread_results = []
                        for _day, _day_prices in _lmp_work.groupby(_lmp_work["_timestamp"].dt.date):
                            _day_prices = _day_prices[["_timestamp", "_price"]].drop_duplicates(subset=["_timestamp"]).sort_values("_timestamp")
                            if len(_day_prices) < 2 * _intervals_per_leg:
                                continue
                            _ordered_prices = _day_prices.sort_values("_price")
                            _charge_prices = _ordered_prices.head(_intervals_per_leg)["_price"]
                            _discharge_prices = _ordered_prices.tail(_intervals_per_leg)["_price"]
                            _margin = float(_bess_power_mw * _interval_hours * ((_bess_rte_pct / 100.0) * _discharge_prices.sum() - _charge_prices.sum()))
                            _daily_spread_results.append({"Date": pd.Timestamp(_day), "Gross spread margin ($)": _margin})
                        if _daily_spread_results:
                            _spread_df = pd.DataFrame(_daily_spread_results)
                            _bs1, _bs2, _bs3 = st.columns(3)
                            _bs1.metric("Days analyzed", f"{len(_spread_df):,}")
                            _bs2.metric("Mean daily spread margin", f"${_spread_df['Gross spread margin ($)'].mean():,.0f}")
                            _bs3.metric("Total observed-period spread margin", f"${_spread_df['Gross spread margin ($)'].sum():,.0f}")
                            _spread_fig = px.bar(_spread_df, x="Date", y="Gross spread margin ($)", title=f"Daily spread margin benchmark · {int(_bess_duration_h)}h / {_bess_power_mw:g} MW")
                            _spread_fig = style_chart(_spread_fig)
                            st.plotly_chart(_spread_fig, use_container_width=True, key="signal_bess_spread_benchmark_chart")
                            st.caption("The calculation selects the lowest and highest price intervals within each day, so it is an indicative spread screen rather than a feasible dispatch schedule or forecast revenue. Check the source's time interval and price units before using the output.")
                        else:
                            st.info("There are not enough distinct price intervals per day to evaluate the selected storage duration.")
        except Exception as exc:
            st.error(f"Could not read the uploaded LMP file: {exc}")

    st.markdown('<div class="section-title">Renewable curtailment intelligence</div>', unsafe_allow_html=True)
    st.caption("Upload historical wind/solar generation and curtailment records to quantify curtailed output and identify periods worth further BESS assessment. This does not infer curtailment when it is absent from the source.")
    curtailment_upload = st.file_uploader(
        "Upload curtailment / generation history (CSV or Excel)",
        type=["csv", "xlsx", "xls"],
        key="signal_curtailment_upload",
        help="Include timestamp plus a curtailment MW or MWh column. Actual and potential generation columns are useful for context.",
    )
    if curtailment_upload is not None:
        try:
            curtailment_data = _read_signal_table(curtailment_upload)
            if curtailment_data.empty:
                st.warning("The uploaded curtailment file is empty.")
            else:
                _curt_date_candidates = [c for c in curtailment_data.columns if any(k in column_key(c) for k in ["datetime", "timestamp", "intervalending", "date", "time", "period"])]
                _curt_date_default = _curt_date_candidates[0] if _curt_date_candidates else curtailment_data.columns[0]
                _curt_date_col = st.selectbox("Curtailment timestamp / date column", list(curtailment_data.columns), index=list(curtailment_data.columns).index(_curt_date_default), key="signal_curtailment_date_col")
                _curt_numeric_candidates = []
                for _curt_col in curtailment_data.columns:
                    if _curt_col == _curt_date_col:
                        continue
                    _curt_numeric_values = pd.to_numeric(curtailment_data[_curt_col].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")
                    if _curt_numeric_values.notna().any():
                        _curt_numeric_candidates.append(_curt_col)
                _curt_named_candidates = [c for c in _curt_numeric_candidates if any(k in column_key(c) for k in ["curtail", "spill", "constrainedenergy", "lostgeneration"])]
                if not _curt_numeric_candidates:
                    st.warning("No numeric curtailment or generation column was detected in the uploaded file.")
                else:
                    _curt_value_default = _curt_named_candidates[0] if _curt_named_candidates else _curt_numeric_candidates[0]
                    _curt_value_col = st.selectbox("Curtailment value column", _curt_numeric_candidates, index=_curt_numeric_candidates.index(_curt_value_default), key="signal_curtailment_value_col")
                    _curt_work = curtailment_data.copy()
                    _curt_work["_timestamp"] = pd.to_datetime(_curt_work[_curt_date_col], errors="coerce", utc=True)
                    _curt_work["_curtailed_value"] = pd.to_numeric(_curt_work[_curt_value_col].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")
                    _curt_work = _curt_work.dropna(subset=["_timestamp", "_curtailed_value"]).sort_values("_timestamp")
                    if _curt_work.empty:
                        st.warning("No valid dated curtailment values were found. Check the selected columns.")
                    else:
                        _cu1, _cu2, _cu3 = st.columns(3)
                        _cu1.metric("Valid records", f"{len(_curt_work):,}")
                        _cu2.metric("Sum of reported values", f"{_curt_work['_curtailed_value'].sum():,.2f}")
                        _cu3.metric("Intervals with positive values", f"{(_curt_work['_curtailed_value'] > 0).sum():,}")
                        _curt_fig = px.line(_curt_work, x="_timestamp", y="_curtailed_value", title=f"Uploaded curtailment series · {_curt_value_col}", labels={"_timestamp": "Timestamp (UTC)", "_curtailed_value": str(_curt_value_col)})
                        _curt_fig = style_chart(_curt_fig)
                        st.plotly_chart(_curt_fig, use_container_width=True, key="signal_curtailment_history_chart")
                        st.caption("The sum retains the unit of the selected source column. Confirm whether it represents MW, MWh or another measure and whether values are actual curtailment before using it for storage sizing.")
                        st.download_button("Download cleaned curtailment records", data=_curt_work[["_timestamp", "_curtailed_value"]].rename(columns={"_timestamp": "timestamp_utc", "_curtailed_value": "curtailment_value"}).to_csv(index=False).encode("utf-8"), file_name="sunstripe_cleaned_curtailment.csv", mime="text/csv", key="signal_curtailment_download")
        except Exception as exc:
            st.error(f"Could not read the uploaded curtailment file: {exc}")


# ============================================================
# SIGNAL I — INTERCONNECTION OPPORTUNITIES
# ============================================================
if selected_signal == "I":
    st.markdown('<div class="section-title">I | Interconnection Opportunities</div>', unsafe_allow_html=True)
    st.markdown(
        "Explore interconnection queue activity and points of interconnection across major U.S. ISO/RTO markets. "
        "Select a market below to open its available map and review queue records."
    )

    _site_for_interconnection = st.session_state.get("site_data")
    if _site_for_interconnection:
        _ic1, _ic2, _ic3 = st.columns(3)
        _ic1.metric("Screened transmission distance", f"{_site_for_interconnection.get('nearest_trans_dist_mi', 'Not available')} mi")
        _ic2.metric("Screened substation distance", f"{_site_for_interconnection.get('nearest_sub_dist_mi', 'Not available')} mi")
        _ic3.metric("SiteIQ market label", str(_site_for_interconnection.get('wholesale_market', 'Not available')))
        st.caption("Transmission and substation distances are illustrative SiteIQ placeholders, not measured distances. They are not a utility confirmed POI, a queue position, or a statement of available capacity.")
    else:
        st.info("Select a location in S | Site Intelligence to display its current screening context here.")

    _iso_rto_options = [
        "ERCOT", "MISO", "PJM", "SPP", "CAISO", "NYISO", "ISO New England",
        "DEC | Duke Energy Carolinas", "DEP | Duke Energy Progress",
    ]
    if st.session_state.get("signal_selected_iso") == "ISO-NE":
        st.session_state["signal_selected_iso"] = "ISO New England"

    selected_iso = st.selectbox(
        "Select market / utility",
        _iso_rto_options,
        index=_iso_rto_options.index(st.session_state.get("signal_selected_iso", "MISO"))
        if st.session_state.get("signal_selected_iso", "MISO") in _iso_rto_options else 1,
        key="signal_selected_iso",
        help="Choose an ISO/RTO, or select DEC / DEP to open Duke Energy's utility specific POI heatmap.",
    )
    _iso_key = re.sub(r"[^a-z0-9]+", "_", selected_iso.lower()).strip("_")
    st.markdown(f"### {selected_iso} interconnection overview")

    if selected_iso == "MISO":
        st.markdown("#### MISO POI capacity heatmap")
        st.markdown(
            "Explore the POI map to screen candidate connection points. The map includes a requested MW input, "
            "voltage and POI filters, capacity shading, and an analysis summary for monitored facilities."
        )
        _poi_map_url = "https://cloud.cartovista.com/miso/ferc/poi-analysis-map"
        try:
            st.components.v1.iframe(_poi_map_url, height=720, scrolling=True)
        except Exception:
            st.warning("The POI map could not be embedded in this session. Open it directly using the link below.")
        st.markdown(f"[Open the MISO POI analysis map in a new tab]({_poi_map_url})")

        with st.expander("How to read the POI heatmap", expanded=True):
            _poi_col1, _poi_col2, _poi_col3 = st.columns(3)
            with _poi_col1:
                st.markdown("**1. Set the project scenario**")
                st.write("Enter a proposed MW request and select the voltage level where applicable. Use the POI filter to focus the analysis on a candidate connection point.")
            with _poi_col2:
                st.markdown("**2. Review capacity and impacts**")
                st.write("Check the displayed capacity scale, then inspect monitored facility results such as MW available, DFAX, MW impact, percentage impact, and before/after loading.")
            with _poi_col3:
                st.markdown("**3. Treat results as screening**")
                st.write("Areas showing limited or negative modeled capacity deserve deeper review. The result is not an interconnection offer and may not include every system, voltage, or stability constraint.")

        st.markdown("#### MISO active projects in the interconnection queue")
        st.markdown(
            "Use the active project map to see how queued projects are distributed across the MISO footprint. "
            "Project type, fuel type, and study cycle patterns can help identify locations where several proposed resources may share study exposure."
        )
        _active_queue_map_url = "https://cloud.cartovista.com/miso/ferc/current-queue-map"
        try:
            st.components.v1.iframe(_active_queue_map_url, height=680, scrolling=True)
        except Exception:
            st.warning("The active project map could not be embedded in this session. Open it directly using the link below.")
        st.markdown(f"[Open the MISO active projects map in a new tab]({_active_queue_map_url})")
        st.markdown(
            "Official MISO resources: [Interactive queue and project status](https://www.misoenergy.org/planning/resource-utilization/GI_Queue/gi-interactive-queue/) · "
            "[Generator Interconnection Queue landing page](https://www.misoenergy.org/planning/resource-utilization/GI_Queue/)"
        )

        st.markdown("#### What to look for in the MISO maps")
        st.markdown("\n".join([
            "- **Project clusters:** multiple active projects near the same POI or transmission area can signal shared study exposure; it does not by itself prove congestion.",
            "- **Compare queue and POI results:** use the active project map for queue context, then test the proposed MW request in the POI map and review modeled facility impacts.",
            "- **Queue MW is not grid headroom:** requested capacity is not available transmission capacity, and not every queued project will reach commercial operation.",
            "- **Check the data vintage:** confirm the map/model and study-cycle dates and validate findings against formal MISO studies and the relevant transmission owner."
        ]))
        st.caption("MISO's POI map is a screening aid. Results are informational and do not replace formal interconnection studies or utility confirmation.")
    elif selected_iso == "ERCOT":
        st.markdown("#### ERCOT planned capacity additions by fuel type")
        st.markdown(
            "Explore planned commercial operation dates and capacity by fuel type using the September 2026 workbook. "
            "Use the filters to compare years, fuel groups and financial security status."
        )

        _ercot_default_workbook = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "ercot_capacity_changes_september_2026.xlsx",
        )
        _ercot_uploaded_workbook = st.file_uploader(
            "Replace or refresh the ERCOT capacity workbook (optional)",
            type=["xlsx", "xls"],
            key="signal_ercot_capacity_analysis_workbook",
            help="The bundled September 2026 workbook loads automatically when it is in the same folder as app.py.",
        )

        _ercot_workbook_bytes = None
        if _ercot_uploaded_workbook is not None:
            _ercot_workbook_bytes = _ercot_uploaded_workbook.getvalue()
        elif os.path.isfile(_ercot_default_workbook):
            try:
                with open(_ercot_default_workbook, "rb") as _ercot_file:
                    _ercot_workbook_bytes = _ercot_file.read()
            except OSError as _ercot_file_error:
                st.error(f"Could not read the bundled ERCOT workbook: {_ercot_file_error}")

        if _ercot_workbook_bytes is None:
            st.warning(
                "The ERCOT workbook is not present beside app.py. Upload the supplied Excel workbook above, "
                "or add ercot_capacity_changes_september_2026.xlsx to the same GitHub folder as app.py."
            )
        else:
            try:
                _ercot_excel = pd.ExcelFile(io.BytesIO(_ercot_workbook_bytes), engine="openpyxl")
                _ercot_sheet_map = {
                    "Wind Chart": "Wind",
                    "Solar Chart": "Solar",
                    "Battery Chart": "Battery",
                    "Gas-Combined Cycle Chart": "Gas",
                    "Gas-Other Chart": "Gas",
                }
                _ercot_parts = []
                for _ercot_sheet, _ercot_fuel_label in _ercot_sheet_map.items():
                    _ercot_part = pd.read_excel(
                        _ercot_excel,
                        sheet_name=_ercot_sheet,
                        usecols="I:R",
                    )
                    _ercot_part.columns = [str(_c).strip() for _c in _ercot_part.columns]
                    _ercot_part = _ercot_part.loc[
                        _ercot_part["INR"].notna()
                        & _ercot_part["Project Name"].notna()
                        & (_ercot_part["INR"].astype(str).str.strip().str.upper() != "INR")
                    ].copy()
                    _ercot_part["Fuel"] = _ercot_fuel_label
                    _ercot_part["Source Sheet"] = _ercot_sheet
                    _ercot_parts.append(_ercot_part)

                _ercot_all = pd.concat(_ercot_parts, ignore_index=True)
                _ercot_all["INR"] = _ercot_all["INR"].astype(str).str.strip()
                _ercot_all["Project Name"] = _ercot_all["Project Name"].astype(str).str.strip()
                _ercot_all["County"] = _ercot_all["County"].fillna("Not reported").astype(str).str.strip()
                _ercot_all["Technology"] = _ercot_all["Technology"].fillna("Not reported").astype(str).str.strip()
                _ercot_all["Capacity (MW)"] = pd.to_numeric(_ercot_all["Capacity (MW)"], errors="coerce")
                _ercot_all["Year"] = pd.to_numeric(_ercot_all["Year"], errors="coerce")

                def _ercot_parse_excel_date(_series):
                    _numeric_dates = pd.to_numeric(_series, errors="coerce")
                    _parsed_dates = pd.to_datetime(_series, errors="coerce")
                    _serial_mask = _numeric_dates.between(20000, 80000)
                    if _serial_mask.any():
                        _parsed_dates.loc[_serial_mask] = pd.to_datetime(
                            _numeric_dates.loc[_serial_mask],
                            unit="D",
                            origin="1899-12-30",
                            errors="coerce",
                        )
                    return _parsed_dates

                _ercot_all["Projected COD"] = _ercot_parse_excel_date(_ercot_all["Projected COD"])
                _ercot_all["IA Signed"] = _ercot_parse_excel_date(_ercot_all["IA Signed"])
                _ercot_all["Capacity (MW)"] = _ercot_all["Capacity (MW)"].fillna(0.0)
                _ercot_all["Financial Security"] = (
                    _ercot_all["Financial Security"].fillna("Not reported").astype(str).str.strip()
                )
                _ercot_all.loc[_ercot_all["Financial Security"].isin(["", "nan", "None"]), "Financial Security"] = "Not reported"
                _ercot_all["COD Year"] = _ercot_all["Projected COD"].dt.year
                _ercot_all["COD Month"] = _ercot_all["Projected COD"].dt.strftime("%Y-%m")
                _ercot_all["Capacity (GW)"] = _ercot_all["Capacity (MW)"] / 1000.0

                _ercot_fuels = sorted(_ercot_all["Fuel"].dropna().unique().tolist())
                _ercot_years = sorted(_ercot_all["COD Year"].dropna().astype(int).unique().tolist())
                _ercot_security_options = sorted(_ercot_all["Financial Security"].dropna().unique().tolist())
                _ef1, _ef2, _ef3 = st.columns([1.2, 1, 1.2])
                with _ef1:
                    _ercot_selected_fuels = st.multiselect(
                        "Fuel type",
                        _ercot_fuels,
                        default=_ercot_fuels,
                        key="signal_ercot_capacity_fuel_filter",
                    )
                with _ef2:
                    _ercot_selected_years = st.multiselect(
                        "Projected COD year",
                        _ercot_years,
                        default=_ercot_years,
                        key="signal_ercot_capacity_year_filter",
                    )
                with _ef3:
                    _ercot_selected_security = st.multiselect(
                        "Financial security",
                        _ercot_security_options,
                        default=_ercot_security_options,
                        key="signal_ercot_capacity_security_filter",
                    )

                _ercot_filtered = _ercot_all[
                    _ercot_all["Fuel"].isin(_ercot_selected_fuels)
                    & _ercot_all["COD Year"].isin(_ercot_selected_years)
                    & _ercot_all["Financial Security"].isin(_ercot_selected_security)
                ].copy()

                if _ercot_filtered.empty:
                    st.info("No records match the current filters. Select at least one fuel type, year and security status.")
                else:
                    _ercot_total_mw = float(_ercot_filtered["Capacity (MW)"].sum())
                    _ercot_total_projects = int(len(_ercot_filtered))
                    _ercot_fuel_totals = _ercot_filtered.groupby("Fuel", dropna=False)["Capacity (MW)"].sum().sort_values(ascending=False)
                    _ercot_top_fuel = str(_ercot_fuel_totals.index[0]) if len(_ercot_fuel_totals) else "Not available"
                    _ercot_security_yes = int((_ercot_filtered["Financial Security"].str.casefold() == "yes").sum())
                    _ercot_security_yes_pct = _ercot_security_yes / _ercot_total_projects if _ercot_total_projects else 0

                    _ek1, _ek2, _ek3, _ek4 = st.columns(4)
                    _ek1.metric("Projects in current view", f"{_ercot_total_projects:,}")
                    _ek2.metric("Planned capacity in view", f"{_ercot_total_mw / 1000:,.2f} GW")
                    _ek3.metric("Largest fuel by capacity", _ercot_top_fuel, f"{_ercot_fuel_totals.iloc[0] / 1000:,.2f} GW")
                    _ek4.metric("Financial security = Yes", f"{_ercot_security_yes:,}", f"{_ercot_security_yes_pct:.1%} of visible projects")

                    st.markdown("##### Capacity mix and projected COD pipeline")
                    _ec1, _ec2 = st.columns(2)
                    with _ec1:
                        _ercot_mix = (
                            _ercot_filtered.groupby("Fuel", as_index=False)
                            .agg(**{"Capacity (MW)": ("Capacity (MW)", "sum"), "Projects": ("INR", "count")})
                            .sort_values("Capacity (MW)", ascending=False)
                        )
                        _fig_ercot_mix = px.bar(
                            _ercot_mix,
                            x="Fuel",
                            y="Capacity (MW)",
                            text="Capacity (MW)",
                            title="Planned capacity by fuel type",
                            color="Fuel",
                            color_discrete_sequence=["#E8392D", "#142B49", "#D99A2B", "#428A91"],
                            hover_data={"Projects": True, "Capacity (MW)": ":,.2f"},
                            template="plotly_white",
                        )
                        _fig_ercot_mix.update_traces(texttemplate="%{y:,.0f} MW", textposition="outside", cliponaxis=False)
                        _fig_ercot_mix.update_layout(showlegend=False, yaxis_title="Planned capacity (MW)", xaxis_title="Fuel type", margin=dict(l=10, r=10, t=55, b=10))
                        st.plotly_chart(_fig_ercot_mix, use_container_width=True)

                    with _ec2:
                        _ercot_annual = (
                            _ercot_filtered.dropna(subset=["COD Year"])
                            .groupby(["COD Year", "Fuel"], as_index=False)
                            .agg(**{"Capacity (MW)": ("Capacity (MW)", "sum"), "Projects": ("INR", "count")})
                        )
                        _ercot_annual["COD Year"] = _ercot_annual["COD Year"].astype(int).astype(str)
                        _fig_ercot_annual = px.bar(
                            _ercot_annual,
                            x="COD Year",
                            y="Capacity (MW)",
                            color="Fuel",
                            barmode="stack",
                            title="Capacity by projected COD year",
                            color_discrete_sequence=["#E8392D", "#142B49", "#D99A2B", "#428A91"],
                            hover_data={"Projects": True, "Capacity (MW)": ":,.2f"},
                            template="plotly_white",
                        )
                        _fig_ercot_annual.update_layout(yaxis_title="Planned capacity (MW)", xaxis_title="Projected COD year", legend_title_text="Fuel", margin=dict(l=10, r=10, t=55, b=10))
                        st.plotly_chart(_fig_ercot_annual, use_container_width=True)

                    _ercot_monthly = (
                        _ercot_filtered.dropna(subset=["COD Month"])
                        .groupby(["COD Month", "Fuel"], as_index=False)
                        .agg(**{"Capacity (MW)": ("Capacity (MW)", "sum"), "Projects": ("INR", "count")})
                        .sort_values("COD Month")
                    )
                    if not _ercot_monthly.empty:
                        _fig_ercot_monthly = px.bar(
                            _ercot_monthly,
                            x="COD Month",
                            y="Capacity (MW)",
                            color="Fuel",
                            barmode="stack",
                            title="Monthly planned COD capacity",
                            color_discrete_sequence=["#E8392D", "#142B49", "#D99A2B", "#428A91"],
                            hover_data={"Projects": True, "Capacity (MW)": ":,.2f"},
                            template="plotly_white",
                        )
                        _fig_ercot_monthly.update_layout(yaxis_title="Planned capacity (MW)", xaxis_title="Projected COD month", legend_title_text="Fuel", xaxis_tickangle=-45, margin=dict(l=10, r=10, t=55, b=10))
                        st.plotly_chart(_fig_ercot_monthly, use_container_width=True)

                    _ec3, _ec4 = st.columns(2)
                    with _ec3:
                        _ercot_security = (
                            _ercot_filtered.groupby("Financial Security", as_index=False)
                            .agg(**{"Projects": ("INR", "count"), "Capacity (MW)": ("Capacity (MW)", "sum")})
                        )
                        _fig_ercot_security = px.bar(
                            _ercot_security,
                            x="Financial Security",
                            y="Projects",
                            color="Financial Security",
                            text="Projects",
                            title="Project count by financial security status",
                            color_discrete_map={"Yes": "#142B49", "No": "#E8392D", "Not reported": "#D99A2B"},
                            hover_data={"Capacity (MW)": ":,.2f"},
                            template="plotly_white",
                        )
                        _fig_ercot_security.update_layout(showlegend=False, xaxis_title="Financial security recorded", yaxis_title="Projects", margin=dict(l=10, r=10, t=55, b=10))
                        st.plotly_chart(_fig_ercot_security, use_container_width=True)

                    with _ec4:
                        _ercot_counties = (
                            _ercot_filtered.groupby("County", as_index=False)
                            .agg(**{"Projects": ("INR", "count"), "Capacity (MW)": ("Capacity (MW)", "sum")})
                            .nlargest(10, "Capacity (MW)")
                            .sort_values("Capacity (MW)", ascending=True)
                        )
                        _fig_ercot_counties = px.bar(
                            _ercot_counties,
                            x="Capacity (MW)",
                            y="County",
                            orientation="h",
                            text="Capacity (MW)",
                            title="Top 10 counties by planned capacity",
                            color_discrete_sequence=["#E8392D"],
                            hover_data={"Projects": True, "Capacity (MW)": ":,.2f"},
                            template="plotly_white",
                        )
                        _fig_ercot_counties.update_traces(texttemplate="%{x:,.0f} MW", textposition="outside", cliponaxis=False)
                        _fig_ercot_counties.update_layout(showlegend=False, xaxis_title="Planned capacity (MW)", yaxis_title="County", margin=dict(l=10, r=60, t=55, b=10))
                        st.plotly_chart(_fig_ercot_counties, use_container_width=True)

                    st.markdown("##### Key findings from the current selection")
                    _ercot_insights = []
                    if _ercot_total_mw > 0 and len(_ercot_fuel_totals):
                        _ercot_share = float(_ercot_fuel_totals.iloc[0]) / _ercot_total_mw
                        _ercot_insights.append(
                            f"**Capacity leader:** {_ercot_top_fuel} represents {_ercot_share:.1%} of planned capacity in the filtered view."
                        )
                    _ercot_annual_totals = _ercot_filtered.dropna(subset=["COD Year"]).groupby("COD Year")["Capacity (MW)"].sum()
                    if len(_ercot_annual_totals):
                        _ercot_peak_year = int(_ercot_annual_totals.idxmax())
                        _ercot_insights.append(
                            f"**Largest projected COD year:** {_ercot_peak_year}, with {_ercot_annual_totals.max() / 1000:,.2f} GW currently listed."
                        )
                    _ercot_month_totals = _ercot_filtered.dropna(subset=["COD Month"]).groupby("COD Month")["Capacity (MW)"].sum()
                    if len(_ercot_month_totals):
                        _ercot_peak_month = str(_ercot_month_totals.idxmax())
                        _ercot_insights.append(
                            f"**Largest projected COD month:** {_ercot_peak_month}, with {_ercot_month_totals.max() / 1000:,.2f} GW currently listed."
                        )
                    _ercot_security_no = int((_ercot_filtered["Financial Security"].str.casefold() == "no").sum())
                    _ercot_insights.append(
                        f"**Financial security field:** {_ercot_security_yes:,} projects are marked Yes and {_ercot_security_no:,} are marked No in this view; these fields do not establish queue readiness or project viability."
                    )
                    st.markdown("\n".join([f"- {item}" for item in _ercot_insights]))

                    _ercot_table_columns = [
                        "INR", "Project Name", "County", "Fuel", "Technology", "Capacity (MW)",
                        "Projected COD", "IA Signed", "Financial Security",
                    ]
                    _ercot_detail = _ercot_filtered[_ercot_table_columns].sort_values("Capacity (MW)", ascending=False).copy()
                    for _date_col in ["Projected COD", "IA Signed"]:
                        _ercot_detail[_date_col] = _ercot_detail[_date_col].dt.strftime("%Y-%m-%d")
                    st.markdown("##### Project records")
                    st.caption("Records are sorted by listed capacity. Projected COD is the date in the workbook, not confirmation that a project reached commercial operation.")
                    st.dataframe(_ercot_detail, use_container_width=True, hide_index=True, height=370)
                    st.download_button(
                        "Download filtered ERCOT capacity records (CSV)",
                        data=_ercot_detail.to_csv(index=False).encode("utf-8"),
                        file_name="ercot_planned_capacity_filtered.csv",
                        mime="text/csv",
                        key="signal_ercot_capacity_download",
                    )

                st.warning(
                    "Interpretation note: this is a September 2026 snapshot of planned capacity. Projected COD dates are projections and may be revised; "
                    "dates earlier than the current date do not confirm actual operation. Listed project MW is not a measure of available grid headroom, "
                    "deliverable interconnection capacity or approved transmission service."
                )
                st.caption(
                    "Data source: uploaded workbook, sheets Wind Chart, Solar Chart, Battery Chart, Gas Combined Cycle Chart and Gas Other Chart; "
                    "project fields begin in columns I:R. Four listed records have 0 MW in the source and are retained in project counts."
                )
            except Exception as _ercot_analysis_error:
                st.error(f"Could not analyze the ERCOT capacity workbook: {_ercot_analysis_error}")
                st.caption("Check that the workbook contains the expected five sheets and the project data columns in I:R.")
    elif selected_iso.startswith("DEC") or selected_iso.startswith("DEP"):
        # Native DEC / DEP POI workspace. Real capacity values are only shown
        # when an authorized study dataset is loaded; no synthetic values are used.
        from html import escape as _duke_escape
        from folium.plugins import Fullscreen, MeasureControl

        _duke_code = "DEC" if selected_iso.startswith("DEC") else "DEP"
        _duke_name = "Duke Energy Carolinas" if _duke_code == "DEC" else "Duke Energy Progress"
        _duke_default_center = [35.45, -80.85] if _duke_code == "DEC" else [35.72, -78.75]
        _duke_poi_upload_key = f"signal_duke_poi_upload_{_duke_code}"
        _duke_constraint_upload_key = f"signal_duke_constraint_upload_{_duke_code}"
        _duke_coordinate_upload_key = f"signal_duke_coordinate_upload_{_duke_code}"

        # Keep input styling local to this workspace so other SIGNAL sections are unchanged.
        st.markdown(f"""
        <style>
        .st-key-duke_poi_workspace_{_duke_code.lower()} [data-testid="stSelectbox"] div[data-baseweb="select"] > div,
        .st-key-duke_poi_workspace_{_duke_code.lower()} [data-testid="stNumberInput"] input,
        .st-key-duke_poi_workspace_{_duke_code.lower()} [data-testid="stTextInput"] input {{
            background:#fffdfb !important; color:#151515 !important; border-color:#d8d0c9 !important;
        }}
        .st-key-duke_poi_workspace_{_duke_code.lower()} [data-testid="stSelectbox"] div[data-baseweb="select"] span {{color:#151515 !important;}}
        .st-key-duke_poi_workspace_{_duke_code.lower()} [data-testid="stFileUploader"] section {{background:#fffdfb !important;border:1px dashed #cfc5bd !important;}}
        .st-key-duke_poi_workspace_{_duke_code.lower()} [data-testid="stFileUploader"] section, 
        .st-key-duke_poi_workspace_{_duke_code.lower()} [data-testid="stFileUploader"] section * {{color:#343039 !important;}}
        .duke-help-card {{border:1px solid #e7e0db;border-radius:14px;padding:14px 16px;background:#fffdfb;height:100%;}}
        .duke-help-step {{font-size:11px;letter-spacing:1px;font-weight:800;color:#e8392d;text-transform:uppercase;}}
        .duke-help-title {{font-size:15px;font-weight:750;color:#111827;margin:5px 0 4px;}}
        .duke-help-copy {{font-size:13px;line-height:1.5;color:#5e5861;}}
        .duke-status {{border:1px solid #e7e0db;border-radius:12px;padding:12px 14px;background:#fffdfb;color:#26222a;margin:7px 0 12px;}}
        .duke-status-title {{font-weight:750;font-size:14px;color:#18151a;margin-bottom:3px;}}
        .duke-muted {{font-size:12px;color:#6b6570;line-height:1.55;}}
        </style>
        """, unsafe_allow_html=True)

        with st.container(key=f"duke_poi_workspace_{_duke_code.lower()}"):
            st.markdown(
                f'''<div style="border:1px solid #e7e0db;border-radius:18px;padding:20px 22px;
                background:linear-gradient(125deg,#fffdfb 0%,#f7f3f0 100%);margin:6px 0 15px;
                box-shadow:0 8px 24px rgba(5,7,20,.045);">
                  <div style="font-size:11px;letter-spacing:1.5px;font-weight:800;color:#e8392d;">SUNSTRIPE SELECT · INTERCONNECTION</div>
                  <div style="font-size:27px;line-height:1.2;font-weight:800;color:#111827;margin-top:6px;">{_duke_code} POI Explorer</div>
                  <div style="font-size:14px;color:#514b55;margin-top:4px;">{_duke_name}</div>
                  <div style="font-size:14px;line-height:1.6;color:#5e5861;margin-top:10px;max-width:1000px;">
                    Explore the utility region, inspect study POIs, compare reported capacity fields, and review monitored facility constraints.
                    The base map works without a map key. Real study results appear only when source data is provided.
                  </div>
                </div>''',
                unsafe_allow_html=True,
            )

            _duke_step_cols = st.columns(3, gap="medium")
            _duke_step_specs = [
                ("Step 1", "Choose a project", "Select a resource type and enter the intended injection or charging MW."),
                ("Step 2", "Explore the map", "Zoom into a POI, click a marker, and use the colour legend to compare the selected study metric."),
                ("Step 3", "Verify constraints", "Review the source's scenario, monitored facilities and contingencies before prioritising a site."),
            ]
            for _duke_col, (_duke_step, _duke_title, _duke_copy) in zip(_duke_step_cols, _duke_step_specs):
                with _duke_col:
                    st.markdown(
                        f'<div class="duke-help-card"><div class="duke-help-step">{_duke_step}</div>'
                        f'<div class="duke-help-title">{_duke_title}</div><div class="duke-help-copy">{_duke_copy}</div></div>',
                        unsafe_allow_html=True,
                    )

            def _duke_norm_col(_value):
                return re.sub(r"[^a-z0-9]", "", str(_value).lower())

            def _duke_find_col(_frame, _exact=(), _contains=()):
                if _frame is None or _frame.empty:
                    return None
                _columns = list(_frame.columns)
                _by_norm = {_duke_norm_col(_column): _column for _column in _columns}
                for _alias in _exact:
                    if _duke_norm_col(_alias) in _by_norm:
                        return _by_norm[_duke_norm_col(_alias)]
                for _column in _columns:
                    _normed = _duke_norm_col(_column)
                    if any(_duke_norm_col(_term) in _normed for _term in _contains):
                        return _column
                return None

            def _duke_read_uploaded_table(_upload, _sheet_name=None):
                _suffix = Path(_upload.name).suffix.lower()
                _bytes = _upload.getvalue()
                if _suffix == ".csv":
                    return pd.read_csv(io.BytesIO(_bytes))
                if _suffix in {".xlsx", ".xls"}:
                    _sheets = pd.read_excel(io.BytesIO(_bytes), sheet_name=None)
                    if not _sheets:
                        raise ValueError("The workbook has no readable worksheets.")
                    if _sheet_name in _sheets:
                        return _sheets[_sheet_name].copy()
                    _first = next(iter(_sheets))
                    return _sheets[_first].copy()
                raise ValueError("Use CSV or Excel for tabular data.")

            _duke_df = None
            _duke_constraints_df = None
            _duke_load_error = None
            _duke_poi_geojson = None
            _duke_workbook_sheets = {}
            _duke_coord_lookup_df = None

            _duke_expand_load = bool(st.session_state.get(_duke_poi_upload_key))
            with st.expander("Load or update official POI study data", expanded=_duke_expand_load):
                st.markdown(
                    '<div class="duke-status"><div class="duke-status-title">No map key required</div>'
                    '<div class="duke-muted">This upload is for the study data, not an API key. A base map alone cannot show Duke study capacity. '
                    'Use an authorized POI export containing scenario values and geographic coordinates, or provide a separate coordinate lookup file.</div></div>',
                    unsafe_allow_html=True,
                )
                _duke_poi_upload = st.file_uploader(
                    "POI study data", type=["csv", "xlsx", "xls", "geojson", "json"],
                    key=_duke_poi_upload_key,
                    help="A GeoJSON with point geometries or a table with latitude and longitude is the most direct format.",
                )

                if _duke_poi_upload is not None:
                    try:
                        _duke_suffix = Path(_duke_poi_upload.name).suffix.lower()
                        if _duke_suffix in {".geojson", ".json"}:
                            _duke_poi_geojson = json.loads(_duke_poi_upload.getvalue().decode("utf-8-sig"))
                            _duke_features = _duke_poi_geojson.get("features", []) if isinstance(_duke_poi_geojson, dict) else []
                            _duke_geo_rows = []
                            from shapely.geometry import shape as _duke_shape
                            for _duke_i, _duke_feature in enumerate(_duke_features):
                                _duke_row = dict(_duke_feature.get("properties") or {})
                                _duke_geometry = _duke_feature.get("geometry")
                                if not _duke_geometry:
                                    continue
                                _duke_geom_obj = _duke_shape(_duke_geometry)
                                if _duke_geom_obj.is_empty:
                                    continue
                                _duke_point = _duke_geom_obj if _duke_geom_obj.geom_type == "Point" else _duke_geom_obj.representative_point()
                                _duke_row["_sunstripe_map_lon"] = float(_duke_point.x)
                                _duke_row["_sunstripe_map_lat"] = float(_duke_point.y)
                                _duke_row.setdefault("Feature ID", _duke_feature.get("id", _duke_i + 1))
                                _duke_geo_rows.append(_duke_row)
                            _duke_df = pd.DataFrame(_duke_geo_rows)
                            if _duke_df.empty:
                                raise ValueError("No usable features were found in the GeoJSON.")
                        elif _duke_suffix == ".csv":
                            _duke_df = pd.read_csv(io.BytesIO(_duke_poi_upload.getvalue()))
                        else:
                            _duke_workbook_sheets = pd.read_excel(io.BytesIO(_duke_poi_upload.getvalue()), sheet_name=None)
                            _duke_sheet_names = list(_duke_workbook_sheets.keys())
                            if not _duke_sheet_names:
                                raise ValueError("The workbook contains no readable worksheets.")
                            _duke_sheet_norm = lambda _x: _duke_norm_col(_x)
                            _duke_candidate_sheets = [
                                _sheet for _sheet in _duke_sheet_names
                                if any(_term in _duke_sheet_norm(_sheet) for _term in ("poi", "bus", "capacity", "heatmap"))
                                and "constraint" not in _duke_sheet_norm(_sheet)
                            ]
                            _duke_default_sheet = _duke_candidate_sheets[0] if _duke_candidate_sheets else _duke_sheet_names[0]
                            _duke_poi_sheet = st.selectbox(
                                "Worksheet containing POI records", _duke_sheet_names,
                                index=_duke_sheet_names.index(_duke_default_sheet), key=f"signal_duke_poi_sheet_{_duke_code}",
                            )
                            _duke_df = _duke_workbook_sheets[_duke_poi_sheet].copy()
                            _duke_constraint_sheets = [
                                _sheet for _sheet in _duke_sheet_names
                                if "constraint" in _duke_sheet_norm(_sheet) or "monitoredfacility" in _duke_sheet_norm(_sheet)
                            ]
                            if _duke_constraint_sheets:
                                _duke_constraint_sheet = st.selectbox(
                                    "Worksheet containing constraints (optional)", _duke_constraint_sheets,
                                    key=f"signal_duke_constraint_sheet_{_duke_code}",
                                )
                                _duke_constraints_df = _duke_workbook_sheets[_duke_constraint_sheet].copy()
                    except Exception as _duke_exc:
                        _duke_load_error = str(_duke_exc)

                if _duke_load_error:
                    st.error(f"Could not read the POI data file: {_duke_load_error}")

                # If the POI table is not spatial, allow a join to a coordinate lookup keyed by bus or POI.
                _duke_pre_lat = _duke_find_col(_duke_df, _exact=("latitude", "lat", "_sunstripe_map_lat"), _contains=("latitude", "latitudedegrees"))
                _duke_pre_lon = _duke_find_col(_duke_df, _exact=("longitude", "lon", "lng", "_sunstripe_map_lon"), _contains=("longitude", "longitudedegrees"))
                _duke_has_pre_coords = False
                if _duke_df is not None and not _duke_df.empty and _duke_pre_lat and _duke_pre_lon:
                    _duke_pre_lat_values = pd.to_numeric(_duke_df[_duke_pre_lat], errors="coerce")
                    _duke_pre_lon_values = pd.to_numeric(_duke_df[_duke_pre_lon], errors="coerce")
                    _duke_has_pre_coords = bool((
                        _duke_pre_lat_values.between(-90, 90) & _duke_pre_lon_values.between(-180, 180)
                    ).any())
                if _duke_df is not None and not _duke_df.empty and not _duke_has_pre_coords:
                    st.warning("This POI table has no usable map coordinates. Its study values can still be inspected, but map markers need latitude and longitude or a separate coordinate lookup.")
                    _duke_coord_upload = st.file_uploader(
                        "Optional POI coordinate lookup file", type=["csv", "xlsx", "xls"],
                        key=_duke_coordinate_upload_key,
                        help="Include a shared identifier such as Bus Number or POI Name plus Latitude and Longitude.",
                    )
                    if _duke_coord_upload is not None:
                        try:
                            _duke_coord_lookup_df = _duke_read_uploaded_table(_duke_coord_upload)
                        except Exception as _duke_exc:
                            st.error(f"Could not read the coordinate lookup: {_duke_exc}")

                _duke_constraint_upload = st.file_uploader(
                    "Optional separate monitored facility and contingency table", type=["csv", "xlsx", "xls"],
                    key=_duke_constraint_upload_key,
                )
                if _duke_constraint_upload is not None:
                    try:
                        _duke_constraints_df = _duke_read_uploaded_table(_duke_constraint_upload)
                    except Exception as _duke_exc:
                        st.error(f"Could not read the constraints table: {_duke_exc}")

                _duke_template = pd.DataFrame(columns=[
                    "POI Name", "Bus Number", "Voltage (kV)", "Area", "Scenario",
                    "Available Capacity (MW)", "Minimum Capacity (MW)", "Maximum Capacity (MW)", "Latitude", "Longitude",
                ])
                _duke_constraints_template = pd.DataFrame(columns=[
                    "POI Name", "Bus Number", "Monitored Facility", "Contingency",
                    "Available Capacity (MW)", "DFAX", "Before Loading (%)", "After Loading (%)",
                ])
                _duke_template_cols = st.columns(2)
                _duke_template_cols[0].download_button(
                    "Download POI column template", data=_duke_template.to_csv(index=False).encode("utf-8"),
                    file_name=f"{_duke_code.lower()}_poi_data_template.csv", mime="text/csv",
                    key=f"signal_duke_template_{_duke_code}",
                )
                _duke_template_cols[1].download_button(
                    "Download constraints template", data=_duke_constraints_template.to_csv(index=False).encode("utf-8"),
                    file_name=f"{_duke_code.lower()}_constraints_template.csv", mime="text/csv",
                    key=f"signal_duke_constraints_template_{_duke_code}",
                )

            # Normalise the uploaded tables after the loader UI, keeping raw source fields intact.
            _duke_lat_col = _duke_find_col(_duke_df, _exact=("latitude", "lat", "_sunstripe_map_lat"), _contains=("latitude", "latitudedegrees"))
            _duke_lon_col = _duke_find_col(_duke_df, _exact=("longitude", "lon", "lng", "_sunstripe_map_lon"), _contains=("longitude", "longitudedegrees"))
            _duke_name_col = _duke_find_col(_duke_df, _exact=("POI Name", "POI", "Bus Name", "Bus", "Substation", "Name", "Node", "Point Name", "Feature ID"), _contains=("poiname", "busname", "substationname", "pointofinterconnection"))
            _duke_scenario_col = _duke_find_col(_duke_df, _exact=("Scenario", "Study Scenario", "Case"), _contains=("scenario", "studycase"))
            _duke_voltage_col = _duke_find_col(_duke_df, _exact=("kV", "Voltage", "Voltage kV"), _contains=("voltage", "nomkv"))
            _duke_area_col = _duke_find_col(_duke_df, _exact=("Area", "Zone", "County", "State"), _contains=("area", "zone"))
            _duke_bus_col = _duke_find_col(_duke_df, _exact=("Bus Number", "Bus No", "Bus ID", "Bus"), _contains=("busnumber", "busid"))

            # Join coordinate lookup on Bus Number first, then POI name, if the main table lacks coordinates.
            if _duke_df is not None and not _duke_df.empty and not _duke_has_pre_coords and _duke_coord_lookup_df is not None and not _duke_coord_lookup_df.empty:
                _duke_coord_lat_col = _duke_find_col(_duke_coord_lookup_df, _exact=("Latitude", "Lat"), _contains=("latitude", "latitudedegrees"))
                _duke_coord_lon_col = _duke_find_col(_duke_coord_lookup_df, _exact=("Longitude", "Lon", "Lng"), _contains=("longitude", "longitudedegrees"))
                _duke_main_key = _duke_bus_col or _duke_name_col
                _duke_coord_key = _duke_find_col(_duke_coord_lookup_df, _exact=("Bus Number", "Bus No", "Bus ID", "POI Name", "POI", "Bus", "Name"), _contains=("busnumber", "busid", "poiname", "busname"))
                if _duke_coord_lat_col and _duke_coord_lon_col and _duke_main_key and _duke_coord_key:
                    _duke_lookup = _duke_coord_lookup_df.copy()
                    _duke_lookup["_duke_join_key"] = _duke_lookup[_duke_coord_key].astype(str).str.strip().str.casefold()
                    _duke_lookup = _duke_lookup.drop_duplicates("_duke_join_key").set_index("_duke_join_key")
                    _duke_df = _duke_df.copy()
                    _duke_df["_sunstripe_map_lat"] = _duke_df[_duke_main_key].astype(str).str.strip().str.casefold().map(pd.to_numeric(_duke_lookup[_duke_coord_lat_col], errors="coerce"))
                    _duke_df["_sunstripe_map_lon"] = _duke_df[_duke_main_key].astype(str).str.strip().str.casefold().map(pd.to_numeric(_duke_lookup[_duke_coord_lon_col], errors="coerce"))
                    _duke_lat_col, _duke_lon_col = "_sunstripe_map_lat", "_sunstripe_map_lon"

            _duke_metric_columns = []
            _duke_capacity_candidates = []
            _duke_num_frame = pd.DataFrame()
            if _duke_df is not None and not _duke_df.empty:
                _duke_df = _duke_df.copy().reset_index(drop=True)
                if _duke_lat_col and _duke_lon_col:
                    _duke_df["_sunstripe_map_lat"] = pd.to_numeric(_duke_df[_duke_lat_col], errors="coerce")
                    _duke_df["_sunstripe_map_lon"] = pd.to_numeric(_duke_df[_duke_lon_col], errors="coerce")
                else:
                    _duke_df["_sunstripe_map_lat"] = np.nan
                    _duke_df["_sunstripe_map_lon"] = np.nan

                _duke_valid_coords = _duke_df["_sunstripe_map_lat"].between(-90, 90) & _duke_df["_sunstripe_map_lon"].between(-180, 180)
                # Don't let bus IDs, voltage, or coordinates become misleading heatmap metrics.
                _duke_exclude_metric_tokens = ("latitude", "longitude", "busnumber", "busid", "objectid", "recordid", "zipcode", "postalcode", "voltage", "nomkv", "year", "month")
                _duke_exact_identifier_columns = {"id", "uid", "objectid", "recordid", "facilityid", "projectid", "busid", "busnumber"}
                for _duke_col in _duke_df.columns:
                    _duke_normed = _duke_norm_col(_duke_col)
                    if _duke_normed.startswith("sunstripe") or _duke_normed in _duke_exact_identifier_columns or any(_token in _duke_normed for _token in _duke_exclude_metric_tokens):
                        continue
                    _duke_numeric = pd.to_numeric(_duke_df[_duke_col].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")
                    if _duke_numeric.notna().sum() >= max(1, int(len(_duke_df) * 0.25)):
                        _duke_metric_columns.append(_duke_col)
                        _duke_num_frame[_duke_col] = _duke_numeric
                _duke_capacity_candidates = [
                    _column for _column in _duke_metric_columns
                    if any(_term in _duke_norm_col(_column) for _term in ("availablecapacity", "availablemw", "mwavailable", "capacitymw", "capacity", "maximumcapacity", "maxcapacity"))
                ]

            _duke_metric_default = _duke_capacity_candidates[0] if _duke_capacity_candidates else (_duke_metric_columns[0] if _duke_metric_columns else None)

            with st.container():
                _duke_resource_col, _duke_mw_col = st.columns([1.2, 1], gap="medium")
                with _duke_resource_col:
                    _duke_resource = st.selectbox(
                        "Resource type", ["Solar generation", "Wind generation", "Battery storage"],
                        key=f"signal_duke_resource_{_duke_code}",
                        help="For a battery, compare export and charging study cases separately when both are available in the source data.",
                    )
                with _duke_mw_col:
                    _duke_injection_mw = st.number_input(
                        "Project injection or charging size (MW)", min_value=0.0, max_value=10000.0,
                        value=100.0, step=5.0, key=f"signal_duke_injection_{_duke_code}",
                        help="Used only to compare the project size with a reported numeric field. It does not rerun a grid study.",
                    )

            _duke_resource_note = {
                "Solar generation": "For solar, compare generation study cases and reported POI capacity. High capacity in one case does not guarantee the same result in another case.",
                "Wind generation": "For wind, compare generation study cases and check nearby POIs plus the reported monitored facilities and contingencies.",
                "Battery storage": "For storage, compare generation or export cases with charging or load cases separately. One number does not represent both directions of operation.",
            }[_duke_resource]
            st.caption(_duke_resource_note)

            _duke_selected_scenario = "All scenarios"
            if _duke_df is not None and not _duke_df.empty and _duke_scenario_col:
                _duke_scenario_values = sorted(_duke_df[_duke_scenario_col].dropna().astype(str).unique().tolist())
                _duke_scenario_options = ["All scenarios"] + _duke_scenario_values
                _duke_scenario_signature = hashlib.sha1("|".join(_duke_scenario_options).encode("utf-8")).hexdigest()[:8]
                _duke_default_scenario = next((s for s in _duke_scenario_options if s != "All scenarios" and (("generation" in s.lower()) if _duke_resource != "Battery storage" else any(t in s.lower() for t in ("generation", "charge", "load")))), "All scenarios")
                _duke_filter_col1, _duke_filter_col2 = st.columns([1.2, 1.2], gap="medium")
                with _duke_filter_col1:
                    _duke_selected_scenario = st.selectbox(
                        "Study scenario", _duke_scenario_options,
                        index=_duke_scenario_options.index(_duke_default_scenario),
                        key=f"signal_duke_scenario_v2_{_duke_code}_{_duke_scenario_signature}",
                        help="The options are taken from the uploaded study data. No scenarios are fabricated.",
                    )
                with _duke_filter_col2:
                    _duke_metric_options = ["No colour shading"] + _duke_metric_columns
                    _duke_metric_signature = hashlib.sha1("|".join(_duke_metric_options).encode("utf-8")).hexdigest()[:8]
                    _duke_metric_index = 1 + _duke_metric_columns.index(_duke_metric_default) if _duke_metric_default in _duke_metric_columns else 0
                    _duke_metric_choice = st.selectbox(
                        "Colour POIs by", _duke_metric_options, index=_duke_metric_index,
                        key=f"signal_duke_metric_v2_{_duke_code}_{_duke_metric_signature}",
                        help="Numeric fields come from the source file. Bus identifiers and voltage columns are excluded.",
                    )
                    _duke_metric_col = None if _duke_metric_choice == "No colour shading" else _duke_metric_choice
            elif _duke_df is not None and not _duke_df.empty:
                _duke_filter_col1, _duke_filter_col2 = st.columns([1.2, 1.2], gap="medium")
                with _duke_filter_col1:
                    st.markdown('<div class="duke-status"><div class="duke-status-title">Single scenario file</div><div class="duke-muted">No scenario column was found. The map will display all records in this file.</div></div>', unsafe_allow_html=True)
                with _duke_filter_col2:
                    _duke_metric_options = ["No colour shading"] + _duke_metric_columns
                    _duke_metric_signature = hashlib.sha1("|".join(_duke_metric_options).encode("utf-8")).hexdigest()[:8]
                    _duke_metric_index = 1 + _duke_metric_columns.index(_duke_metric_default) if _duke_metric_default in _duke_metric_columns else 0
                    _duke_metric_choice = st.selectbox(
                        "Colour POIs by", _duke_metric_options, index=_duke_metric_index,
                        key=f"signal_duke_metric_v2_{_duke_code}_{_duke_metric_signature}",
                        help="Numeric fields come from the source file. Bus identifiers and voltage columns are excluded.",
                    )
                    _duke_metric_col = None if _duke_metric_choice == "No colour shading" else _duke_metric_choice
            else:
                _duke_metric_col = None
                st.markdown(
                    '<div class="duke-status"><div class="duke-status-title">Study data not loaded</div>'
                    '<div class="duke-muted">The map below is a regional geography view only. No POI markers or capacity values are shown until an authorized study dataset is loaded. This is not asking for an API key.</div></div>',
                    unsafe_allow_html=True,
                )

            _duke_search = st.text_input(
                "Search POI, bus, or area", placeholder="Type a POI name, bus number, or area",
                key=f"signal_duke_search_{_duke_code}",
            ) if _duke_df is not None and not _duke_df.empty else ""
            _duke_only_meets = False
            if _duke_metric_col and _duke_df is not None and not _duke_df.empty:
                _duke_only_meets = st.checkbox(
                    "Show only records whose selected reported metric is at least my project MW",
                    value=False, key=f"signal_duke_only_meets_{_duke_code}",
                    help="A numeric screen only. It is not a confirmation of interconnection feasibility.",
                )

            _duke_filtered = _duke_df.copy() if _duke_df is not None else pd.DataFrame()
            if not _duke_filtered.empty:
                if _duke_scenario_col and _duke_selected_scenario != "All scenarios":
                    _duke_filtered = _duke_filtered[_duke_filtered[_duke_scenario_col].astype(str) == _duke_selected_scenario].copy()
                if _duke_search.strip():
                    _duke_search_mask = _duke_filtered.astype(str).apply(
                        lambda _column: _column.str.contains(_duke_search.strip(), case=False, na=False, regex=False)
                    ).any(axis=1)
                    _duke_filtered = _duke_filtered[_duke_search_mask].copy()
                if _duke_metric_col:
                    _duke_filtered["_sunstripe_metric_num"] = pd.to_numeric(
                        _duke_filtered[_duke_metric_col].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce"
                    )
                    if _duke_only_meets and _duke_injection_mw > 0:
                        _duke_filtered = _duke_filtered[_duke_filtered["_sunstripe_metric_num"] >= _duke_injection_mw].copy()
                _duke_filtered = _duke_filtered.reset_index(drop=True)
                _duke_filtered["_sunstripe_display_name"] = (
                    _duke_filtered[_duke_name_col].fillna("").astype(str).str.strip() if _duke_name_col else ""
                )
                _duke_filtered.loc[_duke_filtered["_sunstripe_display_name"].eq(""), "_sunstripe_display_name"] = _duke_filtered.apply(
                    lambda _row: f"POI {_row.name + 1}", axis=1
                )

            _duke_map_rows = pd.DataFrame()
            if not _duke_filtered.empty:
                _duke_map_rows = _duke_filtered[
                    _duke_filtered["_sunstripe_map_lat"].between(-90, 90)
                    & _duke_filtered["_sunstripe_map_lon"].between(-180, 180)
                ].copy()
            _duke_has_mappable_rows = not _duke_map_rows.empty

            if not _duke_filtered.empty:
                _duke_map_cols = st.columns(3, gap="small")
                _duke_map_cols[0].metric("POI records", f"{len(_duke_filtered):,}")
                _duke_map_cols[1].metric("POIs mapped", f"{len(_duke_map_rows):,}")
                if _duke_metric_col:
                    _duke_vals = pd.to_numeric(_duke_filtered[_duke_metric_col].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce").dropna()
                    _duke_map_cols[2].metric("Median reported value", f"{_duke_vals.median():,.2f}" if not _duke_vals.empty else "Not reported", help=f"Source field: {_duke_metric_col}")
                else:
                    _duke_map_cols[2].metric("Project size", f"{_duke_injection_mw:,.0f} MW")

                if _duke_has_mappable_rows:
                    _duke_focus_options = [-1] + list(range(len(_duke_map_rows)))
                    _duke_focus_signature = hashlib.sha1(
                        "|".join(
                            f"{row.get('_sunstripe_display_name','')}:{row.get('_sunstripe_map_lat','')}:{row.get('_sunstripe_map_lon','')}"
                            for _, row in _duke_map_rows.iterrows()
                        ).encode("utf-8")
                    ).hexdigest()[:8]
                    _duke_focus_idx = st.selectbox(
                        "Focus map on", _duke_focus_options,
                        format_func=lambda _idx: "All POIs · fit to all locations" if _idx == -1 else str(_duke_map_rows.iloc[_idx]["_sunstripe_display_name"]),
                        key=f"signal_duke_selected_poi_v2_{_duke_code}_{_duke_focus_signature}",
                        help="The default shows all mappable POIs. Choose one record to zoom in and inspect its details.",
                    )
                    _duke_selected_row = _duke_map_rows.iloc[int(_duke_focus_idx)] if _duke_focus_idx >= 0 else None
                else:
                    _duke_selected_row = None
            else:
                _duke_selected_row = None

            _duke_selected_lat = float(_duke_selected_row["_sunstripe_map_lat"]) if _duke_selected_row is not None else None
            _duke_selected_lon = float(_duke_selected_row["_sunstripe_map_lon"]) if _duke_selected_row is not None else None
            if _duke_selected_lat is not None and _duke_selected_lon is not None:
                _duke_map_center, _duke_zoom = [_duke_selected_lat, _duke_selected_lon], 9
            elif _duke_has_mappable_rows:
                _duke_map_center = [float(_duke_map_rows["_sunstripe_map_lat"].mean()), float(_duke_map_rows["_sunstripe_map_lon"].mean())]
                _duke_zoom = 7
            else:
                _duke_map_center, _duke_zoom = _duke_default_center, 7

            _duke_map = folium.Map(
                location=_duke_map_center, zoom_start=_duke_zoom, tiles="OpenStreetMap",
                control_scale=True, prefer_canvas=True, min_zoom=5, max_zoom=14,
            )
            Fullscreen(position="topright", title="Expand map", title_cancel="Exit fullscreen").add_to(_duke_map)
            MeasureControl(position="topleft", primary_length_unit="kilometers", secondary_length_unit="miles").add_to(_duke_map)

            if _duke_has_mappable_rows:
                if len(_duke_map_rows) > 1 and _duke_selected_lat is None:
                    _duke_map.fit_bounds(
                        [[float(_duke_map_rows["_sunstripe_map_lat"].min()), float(_duke_map_rows["_sunstripe_map_lon"].min())],
                         [float(_duke_map_rows["_sunstripe_map_lat"].max()), float(_duke_map_rows["_sunstripe_map_lon"].max())]],
                        padding=(24, 24), max_zoom=9,
                    )

                _duke_metric_values = pd.to_numeric(_duke_map_rows[_duke_metric_col].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce") if _duke_metric_col else pd.Series(dtype=float)
                _duke_metric_norm = _duke_norm_col(_duke_metric_col or "")
                _duke_use_capacity_scale = any(_term in _duke_metric_norm for _term in ("availablecapacity", "availablemw", "mwavailable", "capacitymw", "capacity"))
                _duke_q = _duke_metric_values.quantile([0.2, 0.4, 0.6, 0.8]).tolist() if not _duke_metric_values.dropna().empty else []

                def _duke_color(_value):
                    if pd.isna(_value):
                        return "#8b8790"
                    if _duke_use_capacity_scale:
                        if _value < 25: return "#e97b32"
                        if _value < 50: return "#f3a444"
                        if _value < 75: return "#f2ce4b"
                        if _value < 100: return "#dce49a"
                        if _value < 150: return "#acd49a"
                        if _value < 250: return "#68b978"
                        return "#16864c"
                    if len(_duke_q) < 4: return "#2474b5"
                    if _value <= _duke_q[0]: return "#e87932"
                    if _value <= _duke_q[1]: return "#f3c84b"
                    if _value <= _duke_q[2]: return "#a7d39b"
                    if _value <= _duke_q[3]: return "#58b476"
                    return "#16794a"

                for _duke_i, _duke_row in _duke_map_rows.iterrows():
                    _duke_lat = float(_duke_row["_sunstripe_map_lat"])
                    _duke_lon = float(_duke_row["_sunstripe_map_lon"])
                    _duke_value = _duke_row.get("_sunstripe_metric_num", np.nan) if _duke_metric_col else np.nan
                    _duke_label = str(_duke_row.get("_sunstripe_display_name", f"POI {_duke_i + 1}"))
                    _duke_color_value = _duke_color(_duke_value) if _duke_metric_col else "#1f6eb5"
                    _duke_is_selected = _duke_selected_row is not None and _duke_label == str(_duke_selected_row.get("_sunstripe_display_name", ""))
                    _duke_popup = [f"<div style='min-width:190px'><b>{_duke_escape(_duke_label)}</b>"]
                    for _duke_field in list(_duke_map_rows.columns):
                        if str(_duke_field).startswith("_sunstripe_") or _duke_field == _duke_name_col:
                            continue
                        _duke_cell = _duke_row.get(_duke_field)
                        if _duke_cell is None or (isinstance(_duke_cell, (float, np.floating)) and pd.isna(_duke_cell)) or str(_duke_cell).strip() == "":
                            continue
                        _duke_popup.append(f"<br><b>{_duke_escape(str(_duke_field))}:</b> {_duke_escape(str(_duke_cell))}")
                        if len(_duke_popup) >= 7: break
                    _duke_popup.append("</div>")
                    folium.CircleMarker(
                        location=[_duke_lat, _duke_lon], radius=9 if _duke_is_selected else 6,
                        color="#0b4c8c" if _duke_is_selected else _duke_color_value,
                        weight=3 if _duke_is_selected else 1,
                        fill=True, fill_color="#2f82c8" if _duke_is_selected else _duke_color_value,
                        fill_opacity=0.88,
                        tooltip=_duke_label + (f" · {_duke_value:,.2f}" if pd.notna(_duke_value) else ""),
                        popup=folium.Popup("".join(_duke_popup), max_width=380),
                    ).add_to(_duke_map)

                if _duke_metric_col:
                    if _duke_use_capacity_scale:
                        _duke_legend = '''<div style="position:fixed;bottom:24px;left:24px;z-index:9999;background:#fffdfb;border:1px solid #ded8d2;border-radius:12px;padding:10px 12px;box-shadow:0 3px 12px rgba(0,0,0,.12);font-size:11px;color:#171923;line-height:1.65"><b>Reported capacity (MW)</b><br><span style="color:#e97b32">●</span> &lt;25 &nbsp; <span style="color:#f3a444">●</span> 25 to 50<br><span style="color:#f2ce4b">●</span> 50 to 75 &nbsp; <span style="color:#dce49a">●</span> 75 to 100<br><span style="color:#acd49a">●</span> 100 to 150<br><span style="color:#68b978">●</span> 150 to 250 &nbsp; <span style="color:#16864c">●</span> &gt;250</div>'''
                    else:
                        _duke_legend = '''<div style="position:fixed;bottom:24px;left:24px;z-index:9999;background:#fffdfb;border:1px solid #ded8d2;border-radius:12px;padding:10px 12px;box-shadow:0 3px 12px rgba(0,0,0,.12);font-size:11px;color:#171923;line-height:1.65"><b>Relative value · selected field</b><br><span style="color:#e87932">●</span> Lower &nbsp; <span style="color:#f3c84b">●</span> Low to mid<br><span style="color:#a7d39b">●</span> Mid to high &nbsp; <span style="color:#16794a">●</span> Higher</div>'''
                    _duke_map.get_root().html.add_child(folium.Element(_duke_legend))
            # With no source coordinates, show a clean regional map without invented POI pins
            # or approximate service-territory boundaries.

            st.markdown("#### Interactive POI map")
            if _duke_has_mappable_rows:
                st.caption(f"Showing {len(_duke_filtered):,} filtered source records with coordinates. Select a point to inspect its source fields. Map colours are based on {_duke_metric_col or 'no selected numeric field'}.")
            elif _duke_df is not None and not _duke_df.empty:
                st.warning("Your file loaded, but its records do not have usable coordinates. Open Load or update official POI study data and add a coordinate lookup file to plot these records. The table and numeric fields can still be reviewed below.")
            else:
                st.info("Regional context only. No POI pins or capacity heatmap are displayed because no source study dataset is loaded. Open Load or update official POI study data when you have an authorized export.")

            _duke_map_result = st_folium(
                _duke_map, width=None, height=565,
                key=f"signal_duke_native_map_v3_{_duke_code}",
                returned_objects=["last_clicked", "last_object_clicked"],
            )
            if _duke_map_result and _duke_map_result.get("last_clicked"):
                _duke_clicked = _duke_map_result["last_clicked"]
                st.caption(f"Map coordinate selected: {_duke_clicked.get('lat', 0):.5f}, {_duke_clicked.get('lng', 0):.5f}. Click a POI marker to read its attributes.")

            if _duke_df is not None and not _duke_df.empty:
                st.markdown("#### POI records and screening summary")
                if not _duke_filtered.empty:
                    _duke_show_columns = []
                    for _duke_col in [_duke_name_col, _duke_bus_col, _duke_voltage_col, _duke_area_col, _duke_scenario_col, _duke_metric_col, _duke_lat_col, _duke_lon_col]:
                        if _duke_col and _duke_col in _duke_filtered.columns and _duke_col not in _duke_show_columns:
                            _duke_show_columns.append(_duke_col)
                    for _duke_col in _duke_filtered.columns:
                        if _duke_col.startswith("_sunstripe_") or _duke_col in _duke_show_columns:
                            continue
                        if len(_duke_show_columns) >= 12: break
                        _duke_show_columns.append(_duke_col)
                    st.dataframe(_duke_filtered[_duke_show_columns], use_container_width=True, hide_index=True, height=310)
                    st.download_button(
                        "Download filtered POI records as CSV",
                        data=_duke_filtered[_duke_show_columns].to_csv(index=False).encode("utf-8"),
                        file_name=f"{_duke_code.lower()}_poi_records_filtered.csv", mime="text/csv",
                        key=f"signal_duke_poi_download_v2_{_duke_code}",
                    )
                    if _duke_selected_row is not None:
                        with st.expander("Selected POI details", expanded=True):
                            _duke_detail_cols = st.columns(3)
                            _duke_detail_cols[0].metric("POI or bus", str(_duke_selected_row.get(_duke_name_col, "Not available"))[:70] if _duke_name_col else str(_duke_selected_row.get("_sunstripe_display_name", "Not available")))
                            _duke_detail_cols[1].metric("Latitude", f"{_duke_selected_lat:.5f}" if _duke_selected_lat is not None else "Not available")
                            _duke_detail_cols[2].metric("Longitude", f"{_duke_selected_lon:.5f}" if _duke_selected_lon is not None else "Not available")
                            _duke_detail_pairs = []
                            for _duke_field, _duke_value in _duke_selected_row.items():
                                if str(_duke_field).startswith("_sunstripe_"):
                                    continue
                                if _duke_value is None or (isinstance(_duke_value, (float, np.floating)) and pd.isna(_duke_value)) or str(_duke_value).strip() == "":
                                    continue
                                _duke_detail_pairs.append((_duke_field, _duke_value))
                            if _duke_detail_pairs:
                                st.dataframe(pd.DataFrame(_duke_detail_pairs, columns=["Source field", "Source value"]), use_container_width=True, hide_index=True, height=min(360, 45 + 32 * len(_duke_detail_pairs)))

                if _duke_constraints_df is not None and not _duke_constraints_df.empty:
                    st.markdown("#### Monitored facilities and constraints")
                    st.caption("These fields are presented as supplied. Sunstripe SELECT does not recalculate DFAX, loading, contingency, or post injection values.")
                    _duke_constraint_poi_col = _duke_find_col(_duke_constraints_df, _exact=("POI", "POI Name", "Bus", "Bus Name", "Bus Number"), _contains=("poiname", "busname", "busnumber"))
                    _duke_constraints_view = _duke_constraints_df.copy()
                    if _duke_selected_row is not None and _duke_constraint_poi_col:
                        _duke_target_value = str(_duke_selected_row.get(_duke_bus_col, "")).strip() if _duke_bus_col else ""
                        if not _duke_target_value and _duke_name_col:
                            _duke_target_value = str(_duke_selected_row.get(_duke_name_col, "")).strip()
                        if _duke_target_value:
                            _duke_linked = _duke_constraints_view[_duke_constraints_view[_duke_constraint_poi_col].astype(str).str.contains(_duke_target_value, case=False, na=False, regex=False)]
                            if not _duke_linked.empty:
                                _duke_constraints_view = _duke_linked
                                st.caption(f"Showing constraint rows associated with {_duke_target_value}.")
                    st.dataframe(_duke_constraints_view, use_container_width=True, hide_index=True, height=280)
                    st.download_button(
                        "Download displayed constraints as CSV", data=_duke_constraints_view.to_csv(index=False).encode("utf-8"),
                        file_name=f"{_duke_code.lower()}_constraint_records.csv", mime="text/csv",
                        key=f"signal_duke_constraint_download_v2_{_duke_code}",
                    )

            st.warning(
                "Use this as an early screening aid only. Reported values are scenario specific model results, not reserved capacity or an interconnection approval. "
                "Confirm the study vintage, resource type, injection or charging direction, monitored facilities, contingencies, and upgrade assumptions before making a siting decision."
            )
            st.caption("Basemap: OpenStreetMap contributors. The map itself uses no API key. Actual utility POI and constraint data must come from an authorized source export or approved data connection.")

    else:
        st.info(
            f"The {selected_iso} interconnection heatmap is not connected yet. This market has its own panel ready for its map and queue visualization to be added later. "
            "Selecting another market will not change or remove the MISO map setup."
        )
        st.markdown(
            '<div style="border:1px dashed #D8CFC9;border-radius:14px;padding:30px 20px;text-align:center;background:#FFFDFA;margin:8px 0 18px;">'
            '<div style="font-size:27px;font-weight:800;color:#E8392D;">' + selected_iso + '</div>'
            '<div style="font-size:14px;font-weight:600;color:#171923;margin-top:6px;">Interconnection heatmap placeholder</div>'
            '<div style="font-size:12px;color:#68636B;margin-top:5px;">Map embed and market specific queue view can be configured here later.</div>'
            '</div>',
            unsafe_allow_html=True,
        )

    st.markdown(f"### Upload {selected_iso} queue / interconnection study records")
    st.caption("Upload an official utility cluster participant / project queue export. DEC and DEP uploads are stored separately by their distinct Streamlit widget keys. Queue MW is not available grid headroom.")
    if selected_iso.startswith(("DEC", "DEP")):
        _duke_queue_template = pd.DataFrame(columns=[
            "Project ID", "Project Name", "Technology", "Requested MW",
            "Summer MW", "Winter MW", "Energy MWh", "POI", "Substation",
            "Feeder", "Voltage (kV)", "Study Phase", "Service Type",
            "Status", "County", "State", "Latitude", "Longitude",
            "Source Document", "Report Page",
        ])
        st.download_button(
            f"Download {selected_iso[:3]} project queue template",
            data=_duke_queue_template.to_csv(index=False).encode("utf-8"),
            file_name=f"{selected_iso[:3].lower()}_project_queue_template.csv",
            mime="text/csv",
            key=f"signal_duke_project_queue_template_{selected_iso[:3]}",
        )
        st.info(
            "To display the project queue as a geographic concentration heatmap, include project Latitude and Longitude in the queue file. "
            "The separate POI capacity heatmap above requires an authorized POI study export with coordinates and numeric study values. "
            "No project positions or capacity values are fabricated."
        )
    queue_upload = st.file_uploader(
        f"Upload {selected_iso} queue or interconnection study file (CSV or Excel)",
        type=["csv", "xlsx", "xls"],
        key=f"signal_interconnection_queue_upload_{_iso_key}",
        help=f"Use a queue export for {selected_iso}. Records from other markets should be uploaded under their own market selection.",
    )
    if queue_upload is not None:
        try:
            queue_data = _read_signal_table(queue_upload)
            if queue_data.empty:
                st.warning("The uploaded queue file is empty.")
            else:
                _queue_capacity_col = next((c for c in queue_data.columns if ("capacity" in column_key(c) and ("mw" in column_key(c) or "megawatt" in column_key(c))) or column_key(c) in {"mw", "requestedmw", "projectmw", "interconnectionmw"}), None)
                _queue_status_col = next((c for c in queue_data.columns if any(k in column_key(c) for k in ["queuestatus", "projectstatus", "studyphase", "status"])), None)
                _queue_poi_col = next((c for c in queue_data.columns if any(k in column_key(c) for k in ["poiname", "pointofinterconnection", "substation", "pnode", "interconnectionpoint", "poi"])), None)
                _queue_state_col = next((c for c in queue_data.columns if column_key(c) in {"state", "statename", "projectstate"}), None)
                _q1, _q2, _q3 = st.columns(3)
                _q1.metric("Queue records", f"{len(queue_data):,}")
                if _queue_capacity_col:
                    _qcap = pd.to_numeric(queue_data[_queue_capacity_col].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")
                    _q2.metric("Reported requested capacity", f"{_qcap.sum(min_count=1):,.0f} MW" if _qcap.notna().any() else "Not reported")
                else:
                    _q2.metric("Reported requested capacity", "Column not identified")
                _q3.metric("Distinct statuses", f"{queue_data[_queue_status_col].nunique(dropna=True):,}" if _queue_status_col else "Not identified")
                _queue_filtered = queue_data.copy()
                if _queue_status_col:
                    _queue_status_values = sorted(_queue_filtered[_queue_status_col].dropna().astype(str).unique().tolist())
                    _queue_selected_status = st.selectbox("Filter by queue / study status", ["All statuses"] + _queue_status_values, key=f"signal_queue_status_filter_{_iso_key}")
                    if _queue_selected_status != "All statuses":
                        _queue_filtered = _queue_filtered[_queue_filtered[_queue_status_col].astype(str) == _queue_selected_status]
                if _queue_state_col:
                    _queue_state_values = sorted(_queue_filtered[_queue_state_col].dropna().astype(str).unique().tolist())
                    if len(_queue_state_values) > 1:
                        _queue_selected_state = st.selectbox("Filter by state", ["All states"] + _queue_state_values, key=f"signal_queue_state_filter_{_iso_key}")
                        if _queue_selected_state != "All states":
                            _queue_filtered = _queue_filtered[_queue_filtered[_queue_state_col].astype(str) == _queue_selected_state]
                if _queue_poi_col:
                    st.caption(f"Detected point-of-interconnection / location field: {_queue_poi_col}")

                # DEC / DEP project queue concentration heatmap.
                # Uses only coordinates carried in the official queue export.
                # It never geocodes POI names or invents project locations.
                if selected_iso.startswith(("DEC", "DEP")):
                    st.markdown(f"#### {selected_iso[:3]} project queue concentration heatmap")
                    _queue_lat_col = next((
                        c for c in _queue_filtered.columns
                        if column_key(c) in {"latitude", "lat", "projectlatitude", "poilatitude", "sitelatitude"}
                        or column_key(c).endswith("latitude")
                    ), None)
                    _queue_lon_col = next((
                        c for c in _queue_filtered.columns
                        if column_key(c) in {"longitude", "lon", "lng", "projectlongitude", "poilongitude", "sitelongitude"}
                        or column_key(c).endswith("longitude")
                    ), None)
                    _queue_map_source = _queue_filtered.copy()

                    # If the queue export has no coordinates, try a strict POI-name / bus-key
                    # join to the coordinates in the separately uploaded official POI dataset.
                    if (
                        (not _queue_lat_col or not _queue_lon_col)
                        and _queue_poi_col
                        and isinstance(_duke_df, pd.DataFrame)
                        and not _duke_df.empty
                        and {"_sunstripe_map_lat", "_sunstripe_map_lon"}.issubset(_duke_df.columns)
                    ):
                        _queue_match_candidates = [c for c in (_duke_name_col, _duke_bus_col) if c and c in _duke_df.columns]
                        for _queue_duke_match_col in _queue_match_candidates:
                            _queue_lookup = _duke_df[[
                                _queue_duke_match_col, "_sunstripe_map_lat", "_sunstripe_map_lon"
                            ]].copy()
                            _queue_lookup["_join_key"] = _queue_lookup[_queue_duke_match_col].astype(str).str.strip().str.casefold()
                            _queue_lookup = _queue_lookup[
                                _queue_lookup["_sunstripe_map_lat"].notna()
                                & _queue_lookup["_sunstripe_map_lon"].notna()
                                & _queue_lookup["_join_key"].ne("")
                            ].drop_duplicates("_join_key")
                            _queue_lookup = _queue_lookup.set_index("_join_key")
                            _queue_map_source["_queue_join_key"] = _queue_map_source[_queue_poi_col].astype(str).str.strip().str.casefold()
                            _queue_map_source["_queue_lat_joined"] = _queue_map_source["_queue_join_key"].map(_queue_lookup["_sunstripe_map_lat"])
                            _queue_map_source["_queue_lon_joined"] = _queue_map_source["_queue_join_key"].map(_queue_lookup["_sunstripe_map_lon"])
                            if _queue_map_source["_queue_lat_joined"].notna().any():
                                _queue_lat_col, _queue_lon_col = "_queue_lat_joined", "_queue_lon_joined"
                                break

                    if _queue_lat_col and _queue_lon_col:
                        _queue_map_df = _queue_map_source.copy()
                        _queue_map_df["_queue_lat"] = pd.to_numeric(_queue_map_df[_queue_lat_col], errors="coerce")
                        _queue_map_df["_queue_lon"] = pd.to_numeric(_queue_map_df[_queue_lon_col], errors="coerce")
                        _queue_map_df = _queue_map_df[
                            _queue_map_df["_queue_lat"].between(-90, 90)
                            & _queue_map_df["_queue_lon"].between(-180, 180)
                        ].copy()

                        if not _queue_map_df.empty:
                            from folium.plugins import HeatMap, MarkerCluster
                            from html import escape as _queue_html_escape

                            _queue_weights = (
                                pd.to_numeric(
                                    _queue_map_df[_queue_capacity_col].astype(str).str.replace(r"[$,]", "", regex=True),
                                    errors="coerce",
                                ).fillna(0).clip(lower=0)
                                if _queue_capacity_col else pd.Series(0.0, index=_queue_map_df.index)
                            )
                            _queue_weighted_by_mw = bool(_queue_weights.sum() > 0)
                            if not _queue_weighted_by_mw:
                                _queue_weights = pd.Series(1.0, index=_queue_map_df.index)

                            _queue_heat_points = [
                                [float(_lat), float(_lon), float(_weight)]
                                for _lat, _lon, _weight in zip(
                                    _queue_map_df["_queue_lat"],
                                    _queue_map_df["_queue_lon"],
                                    _queue_weights,
                                )
                            ]
                            _queue_center = [
                                float(_queue_map_df["_queue_lat"].median()),
                                float(_queue_map_df["_queue_lon"].median()),
                            ]
                            _queue_map = folium.Map(
                                location=_queue_center,
                                zoom_start=6,
                                tiles="OpenStreetMap",
                                control_scale=True,
                                prefer_canvas=True,
                            )
                            HeatMap(
                                _queue_heat_points,
                                name="Project queue concentration",
                                radius=22,
                                blur=18,
                                min_opacity=0.25,
                                max_zoom=12,
                            ).add_to(_queue_map)

                            _queue_markers = MarkerCluster(name="Project records").add_to(_queue_map)
                            _queue_project_col = next((c for c in _queue_map_df.columns if column_key(c) in {"projectname", "project", "facilityname", "name"}), None)
                            _queue_id_col = next((c for c in _queue_map_df.columns if column_key(c) in {"projectid", "queueid", "requestid", "interconnectionid"}), None)
                            _queue_technology_col = next((c for c in _queue_map_df.columns if any(k in column_key(c) for k in ("technology", "fuel", "resource"))), None)
                            _queue_count = min(len(_queue_map_df), 2500)
                            for _, _queue_row in _queue_map_df.head(_queue_count).iterrows():
                                _queue_name = str(_queue_row.get(_queue_project_col, "Project record")) if _queue_project_col else "Project record"
                                _queue_popup_lines = [f"<b>{_queue_html_escape(_queue_name)}</b>"]
                                for _field in (_queue_id_col, _queue_technology_col, _queue_capacity_col, _queue_status_col, _queue_poi_col):
                                    if _field and _field in _queue_map_df.columns:
                                        _value = _queue_row.get(_field)
                                        if pd.notna(_value) and str(_value).strip():
                                            _queue_popup_lines.append(
                                                f"<br><b>{_queue_html_escape(str(_field))}:</b> {_queue_html_escape(str(_value))}"
                                            )
                                folium.Marker(
                                    location=[float(_queue_row["_queue_lat"]), float(_queue_row["_queue_lon"])],
                                    tooltip=_queue_html_escape(_queue_name),
                                    popup=folium.Popup("".join(_queue_popup_lines), max_width=360),
                                ).add_to(_queue_markers)

                            folium.LayerControl(collapsed=True).add_to(_queue_map)
                            st_folium(
                                _queue_map,
                                width=None,
                                height=540,
                                key=f"signal_duke_project_queue_heatmap_{selected_iso[:3]}",
                                returned_objects=[],
                            )
                            _queue_weight_note = (
                                "Heat intensity is weighted by the reported project MW field."
                                if _queue_weighted_by_mw
                                else "Heat intensity represents the number of mapped project records because no positive MW values were available."
                            )
                            st.caption(
                                f"Mapped {_queue_count:,} individual project markers (heat layer uses all {len(_queue_map_df):,} valid coordinate records). "
                                f"{_queue_weight_note} This is queue concentration, not available grid capacity."
                            )
                        else:
                            st.warning(
                                "The uploaded queue file has Latitude and Longitude columns, but no valid coordinate pairs were found. "
                                "Check that latitude is between -90 and 90 and longitude is between -180 and 180."
                            )
                    else:
                        st.info(
                            "The queue records are available in the table below, but a map cannot be plotted because the queue export has no Latitude/Longitude fields. "
                            "Add verified project or POI coordinates to the source export to enable this heatmap."
                        )

                st.dataframe(_queue_filtered, use_container_width=True, hide_index=True, height=400)
                st.download_button(
                    "Download filtered interconnection records",
                    data=_queue_filtered.to_csv(index=False).encode("utf-8"),
                    file_name=f"sunstripe_{_iso_key}_interconnection_records.csv",
                    mime="text/csv",
                    key=f"signal_queue_download_{_iso_key}",
                )
                st.caption("The platform does not infer upgrade costs, study outcomes or available capacity when those fields are absent from the uploaded source.")
        except Exception as exc:
            st.error(f"Could not read the interconnection file: {exc}")
    # ============================================================
    # DEC / DEP — ANNUAL CLUSTER STUDY & INTERCONNECTION INTELLIGENCE
    # ============================================================

    _duke_code = (
        "DEC" if selected_iso.startswith("DEC")
        else "DEP" if selected_iso.startswith("DEP")
        else None
    )

    if _duke_code:
        # Light Sunstripe form controls for the DEC/DEP workflow only.
        # This CSS is emitted only while DEC or DEP is selected in SIGNAL I.
        st.markdown("""
        <style>
        [data-testid="stTextInput"] input,
        [data-testid="stNumberInput"] input,
        [data-testid="stTextArea"] textarea,
        [data-testid="stDateInput"] input {
            background: #FFFDFA !important;
            color: #171923 !important;
            -webkit-text-fill-color: #171923 !important;
            caret-color: #E8392D !important;
            border: 1px solid #D8D0C9 !important;
        }
        [data-testid="stTextInput"] input::placeholder,
        [data-testid="stTextArea"] textarea::placeholder {
            color: #77717A !important;
            -webkit-text-fill-color: #77717A !important;
            opacity: 1 !important;
        }
        [data-testid="stSelectbox"] div[data-baseweb="select"] > div {
            background: #FFFDFA !important;
            color: #171923 !important;
            border-color: #D8D0C9 !important;
        }
        [data-testid="stSelectbox"] div[data-baseweb="select"] span,
        [data-testid="stSelectbox"] div[data-baseweb="select"] input,
        [data-baseweb="popover"] [role="option"],
        [data-baseweb="menu"] [role="option"] {
            color: #171923 !important;
            -webkit-text-fill-color: #171923 !important;
        }
        [data-baseweb="popover"] [role="listbox"],
        [data-baseweb="menu"] {
            background: #FFFFFF !important;
        }
        [data-testid="stWidgetLabel"],
        [data-testid="stWidgetLabel"] *,
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] label,
        [data-testid="stCheckbox"] label,
        [data-testid="stCheckbox"] label * {
            color: #171923 !important;
        }
        [data-testid="stFileUploader"] section {
            background: #FFFDFA !important;
            border: 1px dashed #CFC5BD !important;
        }
        [data-testid="stFileUploader"] section,
        [data-testid="stFileUploader"] section * {
            color: #343039 !important;
        }
        [data-testid="stFileUploader"] button {
            background: #FFFFFF !important;
            color: #E8392D !important;
            border: 1px solid #E8392D !important;
        }
        [data-testid="stExpander"] summary,
        [data-testid="stExpander"] summary * {
            color: #171923 !important;
        }
        </style>
        """, unsafe_allow_html=True)

        st.markdown("---")
        st.markdown(
            '<div class="section-title">DEC / DEP — Cluster Study & '
            'Interconnection Intelligence</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            "Upload official annual cluster study reports and generate a "
            "developer-grade electrical, interconnection, financial and "
            "site-specific risk assessment."
        )

        st.caption(
            f"Selected utility: {_duke_code}. DEC and DEP reports are "
            "processed separately. Findings must be traceable to the "
            "uploaded report and its page numbers."
        )

        # --------------------------------------------------------
        # PROJECT INPUTS
        # --------------------------------------------------------
        with st.expander("1. Proposed project details", expanded=True):
            _dc1, _dc2 = st.columns(2)

            with _dc1:
                _duke_site_name = st.text_input(
                    "Project / site name",
                    key=f"duke_site_name_{_duke_code}",
                )
                _duke_project_type = st.selectbox(
                    "Project technology",
                    [
                        "Solar",
                        "Wind",
                        "Standalone BESS",
                        "Hybrid Solar + BESS",
                        "Large Load / Data Center",
                    ],
                    key=f"duke_project_type_{_duke_code}",
                )
                _duke_project_mw = st.number_input(
                    "Proposed project capacity (MW)",
                    min_value=0.0,
                    value=0.0,
                    step=1.0,
                    key=f"duke_project_mw_{_duke_code}",
                )
                _duke_project_mwh = st.number_input(
                    "BESS energy capacity (MWh, if applicable)",
                    min_value=0.0,
                    value=0.0,
                    step=1.0,
                    key=f"duke_project_mwh_{_duke_code}",
                )

            with _dc2:
                _duke_project_location = st.text_input(
                    "State, county and site location",
                    key=f"duke_location_{_duke_code}",
                )
                _duke_poi = st.text_input(
                    "Potential POI / substation / feeder (if known)",
                    key=f"duke_poi_{_duke_code}",
                )
                _duke_bess_charge = st.number_input(
                    "Maximum BESS charging power (MW)",
                    min_value=0.0,
                    value=0.0,
                    step=1.0,
                    key=f"duke_charge_{_duke_code}",
                )
                _duke_bess_discharge = st.number_input(
                    "Maximum BESS discharging power (MW)",
                    min_value=0.0,
                    value=0.0,
                    step=1.0,
                    key=f"duke_discharge_{_duke_code}",
                )

            _duke_site_notes = st.text_area(
                "Additional project assumptions / site information",
                placeholder=(
                    "Enter coordinates, parcel information, proposed "
                    "interconnection voltage, export/import requirements, "
                    "target COD or any other relevant information."
                ),
                height=100,
                key=f"duke_site_notes_{_duke_code}",
            )

        # --------------------------------------------------------
        # REPORT UPLOAD
        # --------------------------------------------------------
        st.markdown("### 2. Upload annual cluster study reports")
        st.caption(
            "You can upload multiple reports for the selected utility, "
            "including transmission, distribution, Phase 1, Phase 2, "
            "appendices and supporting study documents."
        )

        _duke_uploads = st.file_uploader(
            f"Upload {_duke_code} cluster study PDF report(s)",
            type=["pdf"],
            accept_multiple_files=True,
            key=f"duke_cluster_pdf_{_duke_code}",
        )

        # --------------------------------------------------------
        # ANALYSIS ENGINE
        # --------------------------------------------------------
        if _duke_uploads:
            st.write(
                f"**Uploaded documents:** {len(_duke_uploads)}"
            )
            for _duke_file in _duke_uploads:
                st.caption(f"• {_duke_file.name}")

        _duke_run_analysis = st.button(
            f"Run {_duke_code} Cluster Study Analysis",
            type="primary",
            use_container_width=True,
            disabled=not _duke_uploads,
            key=f"duke_run_analysis_{_duke_code}",
        )

        def _duke_extract_pdf_pages(_uploaded_files):
            """Extract searchable PDF text and tables with page references."""
            import pdfplumber

            _all_pages = []
            _image_only_pages = []

            for _file in _uploaded_files:
                _file_bytes = _file.getvalue()

                with pdfplumber.open(io.BytesIO(_file_bytes)) as _pdf:
                    for _page_number, _page in enumerate(_pdf.pages, start=1):
                        _page_text = _page.extract_text(
                            x_tolerance=2,
                            y_tolerance=3,
                        ) or ""

                        _table_blocks = []
                        try:
                            for _table in _page.extract_tables() or []:
                                _rows = []
                                for _row in _table:
                                    _cells = [
                                        str(_cell or "").replace(
                                            "\n", " "
                                        ).strip()
                                        for _cell in (_row or [])
                                    ]
                                    if any(_cells):
                                        _rows.append(" | ".join(_cells))

                                if _rows:
                                    _table_blocks.append(
                                        "\n".join(_rows)
                                    )
                        except Exception:
                            pass

                        _combined = _page_text.strip()

                        if _table_blocks:
                            _combined += (
                                "\n\nEXTRACTED TABLES:\n"
                                + "\n\n".join(_table_blocks)
                            )

                        if not _combined.strip():
                            if getattr(_page, "images", []):
                                _image_only_pages.append(
                                    f"{_file.name} — page {_page_number}"
                                )
                            _combined = (
                                "[No selectable text extracted from this "
                                "page. It may contain scanned tables, "
                                "diagrams or image-based content.]"
                            )

                        _all_pages.append({
                            "source": _file.name,
                            "page": _page_number,
                            "text": _combined,
                        })

            return _all_pages, _image_only_pages

        def _duke_build_chunks(_pages, _max_chars=13000):
            """Build text chunks without losing document and page references."""
            _chunks = []
            _current = ""

            for _page in _pages:
                _header = (
                    f"\n\nSOURCE: {_page['source']} | "
                    f"PDF PAGE: {_page['page']}\n"
                )
                _remaining = _header + _page["text"]

                while _remaining:
                    _space = _max_chars - len(_current)

                    if _space <= len(_header) + 100:
                        if _current.strip():
                            _chunks.append(_current)
                        _current = ""
                        _space = _max_chars

                    _piece = _remaining[:_space]
                    _current += _piece
                    _remaining = _remaining[len(_piece):]

                    if _remaining:
                        _chunks.append(_current)
                        _current = ""

            if _current.strip():
                _chunks.append(_current)

            return _chunks

        def _duke_groq_call(_system_prompt, _user_prompt, _max_tokens=1000):
            """Call the configured Groq model without exposing API credentials."""
            _api_key = ""

            try:
                _api_key = str(
                    st.secrets.get("GROQ_API_KEY", "")
                ).strip().strip("\"'")
                _model = str(
                    st.secrets.get(
                        "GROQ_MODEL",
                        "openai/gpt-oss-20b",
                    )
                ).strip()
            except Exception:
                _model = "openai/gpt-oss-20b"

            if not _api_key:
                _api_key = os.getenv(
                    "GROQ_API_KEY", ""
                ).strip().strip("\"'")

            if not _api_key:
                raise RuntimeError(
                    "GROQ_API_KEY is missing. Configure it in "
                    "Streamlit Cloud → Settings → Secrets."
                )

            _response = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": _model or "openai/gpt-oss-20b",
                    "messages": [
                        {
                            "role": "system",
                            "content": _system_prompt,
                        },
                        {
                            "role": "user",
                            "content": _user_prompt,
                        },
                    ],
                    "temperature": 0.1,
                    "max_completion_tokens": _max_tokens,
                },
                timeout=(10, 120),
            )

            if _response.status_code == 401:
                raise RuntimeError(
                    "Groq rejected the API key. Check GROQ_API_KEY."
                )
            if _response.status_code == 429:
                raise RuntimeError(
                    "Groq rate limit or quota reached. Try again later."
                )

            _response.raise_for_status()
            _payload = _response.json()
            _choices = _payload.get("choices", [])

            if not _choices:
                raise RuntimeError(
                    "The AI service returned no analysis."
                )

            _answer = str(
                _choices[0]["message"].get("content") or ""
            ).strip()

            if not _answer:
                raise RuntimeError(
                    "The AI service returned an empty response."
                )

            return _answer

        # --------------------------------------------------------
        # RUN MULTI-STAGE ANALYSIS
        # --------------------------------------------------------
        if _duke_run_analysis:
            try:
                for _duke_file_to_check in _duke_uploads:
                    check_upload_size(_duke_file_to_check)

                with st.spinner(
                    "Extracting report text, tables and page references..."
                ):
                    _duke_pages, _duke_image_pages = (
                        _duke_extract_pdf_pages(_duke_uploads)
                    )

                _duke_total_chars = sum(
                    len(_p["text"]) for _p in _duke_pages
                )

                if _duke_total_chars < 1000:
                    st.error(
                        "Insufficient searchable text was extracted. "
                        "Please upload a searchable PDF or an OCR-processed "
                        "version of the report."
                    )
                    st.stop()

                _duke_chunks = _duke_build_chunks(_duke_pages)

                if len(_duke_chunks) > 30:
                    st.error(
                        f"This upload generated {len(_duke_chunks)} "
                        "analysis sections. The current processing limit "
                        "is 30 sections. Split the report into smaller "
                        "PDF groups and analyse them separately."
                    )
                    st.stop()

                _duke_project_context = f"""
UTILITY: {_duke_code}

PROJECT NAME: {_duke_site_name or "Not provided"}
PROJECT LOCATION: {_duke_project_location or "Not provided"}
PROJECT TYPE: {_duke_project_type}
PROJECT MW: {_duke_project_mw if _duke_project_mw > 0 else "Not provided"}
PROJECT MWH: {_duke_project_mwh if _duke_project_mwh > 0 else "Not provided"}
POTENTIAL POI: {_duke_poi or "Not provided"}
BESS CHARGING MW: {_duke_bess_charge if _duke_bess_charge > 0 else "Not provided"}
BESS DISCHARGING MW: {_duke_bess_discharge if _duke_bess_discharge > 0 else "Not provided"}
ADDITIONAL ASSUMPTIONS: {_duke_site_notes or "None provided"}
"""

                _duke_extraction_prompt = """
You are a senior US power systems engineer and interconnection
consultant reviewing a DEC or DEP annual cluster study report.

Extract only information supported by this document section.

For every material finding, preserve:
- Exact source document.
- PDF page number.
- Section, table or appendix reference where identifiable.
- Whether the finding is utility-reported, calculated,
  engineering interpretation, screening assumption or unavailable.

Extract and organise:

1. Cluster participants: project ID, technology, requested MW,
   summer/winter MW, MWh, POI, substation, feeder, voltage,
   study phase, service type, status and reported costs.

2. DFAX: facility, line name, voltage, terminal substations,
   contingency, generator, generator MW, DFAX percentage,
   facility rating, MW impact, loading impact, cost allocation
   and assigned upgrade.

3. Transmission: normal/emergency ratings, pre/post-contingency
   loading, N-1 issues, voltage violations, thermal headroom
   where valid, overloaded facilities and operating scenarios.

4. Distribution: substation, transformer, feeder, circuit,
   DER penetration, voltage violations, conductor limitations,
   protection, reverse power flow and upgrades.

5. Network upgrades: assigned and contingent upgrades,
   descriptions, affected facilities, costs, cost class,
   lead times, dependencies and completion dates.

6. NRIS and ERIS: assess separately. Extract deliverability
   conclusions, operating restrictions and upgrade dependencies.

7. Reactive power: power factor, leading/lagging Mvar,
   inverter capability, STATCOM/SVC or capacitor requirements.

8. Short circuit: breaker ratings, fault duty, incremental
   contribution, breaker replacement and report thresholds.

9. Stability: dynamic modelling, inverter models, contingencies,
   voltage recovery and pending analysis.

10. Affected systems: tie lines, DFAX screening thresholds,
    neighbouring utilities, notification and study requirements.

11. POI and station configuration: station arrangement,
    breaker positions, line taps, switching stations,
    multi-breaker requirements, land, access and ROW.

12. Cost and schedule: direct allocations, shared upgrades,
    contingent exposure, customer facilities, estimate class,
    lead time, critical dependencies and restudy exposure.

13. Technology implications: solar, wind, standalone BESS,
    hybrid solar+BESS and large loads, where relevant.

14. Engineering calculations: preserve sign conventions.
    MW impact = generator MW × DFAX expressed as a decimal.
    Loading impact = MW impact / facility MVA rating × 100.
    Cost allocation must follow the utility's documented method.
    Never calculate where inputs or methodology are missing.

Do not invent DFAX, MW impact, ratings, costs, headroom,
available capacity, queue positions or dates.

Do not transfer another generator's DFAX to a candidate POI
merely because the locations are geographically close.

For BESS, distinguish charging from discharging. Do not assume
a generation DFAX is valid for charging.

Keep DEC and DEP data separate.

Return concise, structured evidence notes. Preserve source
page numbers. Identify missing or unreadable information.
"""

                _duke_chunk_findings = []
                _duke_progress = st.progress(0.0)
                _duke_status = st.empty()

                for _chunk_index, _chunk in enumerate(
                    _duke_chunks, start=1
                ):
                    _duke_status.write(
                        f"Analysing report section "
                        f"{_chunk_index} of {len(_duke_chunks)}..."
                    )

                    _chunk_prompt = f"""
UTILITY AND PROJECT CONTEXT:
{_duke_project_context}

DOCUMENT SECTION {_chunk_index}/{len(_duke_chunks)}:

{_chunk}

Extract the findings using the required engineering categories.
Cite the source document and PDF page for every finding.
Do not make conclusions that require information outside
this document section. Identify missing data explicitly.
"""

                    _chunk_result = _duke_groq_call(
                        _duke_extraction_prompt,
                        _chunk_prompt,
                        _max_tokens=900,
                    )

                    _duke_chunk_findings.append(
                        f"\n\nEXTRACTED SECTION {_chunk_index}\n"
                        f"{_chunk_result}"
                    )

                    _duke_progress.progress(
                        _chunk_index / len(_duke_chunks)
                    )

                _duke_status.write(
                    "Combining extracted evidence into the final "
                    "interconnection assessment..."
                )

                _duke_synthesis_prompt = """
You are the lead interconnection engineering analyst for
Sunstripe SELECT.

Prepare a comprehensive developer-grade Cluster Study and
Interconnection Intelligence Assessment for the selected
DEC or DEP utility using only the extracted evidence.

The final report must contain:

A. Executive interconnection intelligence summary.
B. Document identification, study phase, year and assumptions.
C. Cluster participant and generation queue intelligence.
D. Technology mix and project concentration by POI, station
   and feeder, where the data supports it.
E. Consolidated DFAX database and ranking.
F. MW impact and loading impact calculations, with formulas.
G. Critical transmission facilities and thermal constraints.
H. Voltage, contingency and N-1 analysis.
I. Distribution feeder, transformer and DER penetration analysis.
J. Assigned network upgrade register.
K. Contingent upgrade register and dependencies.
L. NRIS versus ERIS assessment.
M. BESS charging-versus-discharging assessment, where relevant.
N. Reactive power and power factor requirements.
O. Short circuit and breaker duty assessment.
P. Stability and dynamic performance assessment.
Q. Affected-system and neighbouring utility exposure.
R. POI and station configuration assessment.
S. Multi-breaker switching station and land requirements,
   where applicable and supported by the report.
T. Financial exposure: assigned, contingent, customer-owned
   and other costs, without double counting.
U. Interconnection critical-path and schedule risk.
V. Technology-specific site analysis.
W. Site-specific risk matrix.
X. Transparent 100-point development attractiveness score,
   using the following weights:
   - POI suitability: 15
   - DFAX exposure: 15
   - Thermal and voltage: 15
   - Upgrade and cost exposure: 20
   - Schedule and dependencies: 15
   - Distribution capacity: 10
   - Protection, reactive power and stability: 5
   - Data confidence: 5
Y. Potential POI ranking, where sufficient evidence exists.
Z. Recommended developer actions and utility questions.
AA. Missing data register.
AB. Final development recommendation:
    PRIORITISE / ADVANCE WITH CONDITIONS /
    HOLD FOR FURTHER STUDY / DEPRIORITISE / REJECT.

Mandatory analytical rules:

- Keep utility-reported data separate from calculations,
  engineering interpretation and screening assumptions.
- Never invent missing values.
- Preserve DFAX sign conventions and utility cost-allocation
  methodology.
- Do not confuse DFAX, MW impact, actual loading, incremental
  loading, thermal headroom and available capacity.
- Do not call queue MW available grid capacity.
- Do not call ERIS unrestricted firm deliverability.
- Do not infer load-serving capacity from generator studies.
- Do not classify missing information as a passed study.
- Do not reject a site simply because information is missing.
- Distinguish assigned from contingent upgrades.
- Distinguish project-attributed cost from total cluster cost.
- Use only applicable report-specific thresholds.
- For every material finding, cite document name and PDF page.
- If a requested analysis cannot be supported, state exactly
  what utility data or network model is required.
- Do not compare DEC and DEP findings as if their study
  assumptions and cost bases are automatically equivalent.

The report should be detailed, technically defensible,
commercially useful and suitable for renewable energy
developers, IPPs, engineering teams and investment teams.
"""

                _duke_evidence_text = "\n".join(
                    _duke_chunk_findings
                )

                _duke_final_prompt = f"""
SELECTED UTILITY:
{_duke_code}

PROJECT SCENARIO:
{_duke_project_context}

UPLOADED SOURCE DOCUMENTS:
{", ".join(_f.name for _f in _duke_uploads)}

EXTRACTED PAGE-REFERENCED EVIDENCE:
{_duke_evidence_text}

Prepare the full final assessment now. Maintain source
traceability. Do not invent missing engineering values.
"""

                _duke_final_report = _duke_groq_call(
                    _duke_synthesis_prompt,
                    _duke_final_prompt,
                    _max_tokens=6000,
                )

                st.session_state[
                    f"duke_cluster_result_{_duke_code}"
                ] = _duke_final_report

                st.session_state[
                    f"duke_cluster_sources_{_duke_code}"
                ] = ", ".join(
                    _f.name for _f in _duke_uploads
                )

                st.session_state[
                    f"duke_cluster_image_pages_{_duke_code}"
                ] = _duke_image_pages

                st.session_state[
                    f"duke_cluster_page_refs_{_duke_code}"
                ] = [
                    {"Source Document": _page["source"], "PDF Page": _page["page"]}
                    for _page in _duke_pages
                ]
                st.session_state[
                    f"duke_cluster_project_details_{_duke_code}"
                ] = {
                    "Utility": _duke_code,
                    "Project / site name": _duke_site_name or "Not provided",
                    "Project technology": _duke_project_type,
                    "Project capacity (MW)": _duke_project_mw,
                    "BESS energy capacity (MWh)": _duke_project_mwh,
                    "Project location": _duke_project_location or "Not provided",
                    "Potential POI": _duke_poi or "Not provided",
                    "BESS charging power (MW)": _duke_bess_charge,
                    "BESS discharging power (MW)": _duke_bess_discharge,
                    "Additional assumptions": _duke_site_notes or "None provided",
                }

                _duke_status.success(
                    "Cluster study analysis completed."
                )

            except ImportError:
                st.error(
                    "PDF extraction package is missing. Add "
                    "'pdfplumber>=0.11.0' to requirements.txt "
                    "and redeploy the app."
                )
            except Exception as _duke_error:
                st.error(
                    f"Could not complete the {_duke_code} analysis: "
                    f"{_duke_error}"
                )

        # --------------------------------------------------------
        # DISPLAY AND DOWNLOAD FINAL REPORT
        # --------------------------------------------------------
        _duke_saved_result = st.session_state.get(
            f"duke_cluster_result_{_duke_code}"
        )

        if _duke_saved_result:
            st.markdown("---")
            st.markdown("### 3. Cluster Study Intelligence Report")

            st.caption(
                "Source documents: "
                + st.session_state.get(
                    f"duke_cluster_sources_{_duke_code}", ""
                )
            )

            _duke_image_pages_saved = st.session_state.get(
                f"duke_cluster_image_pages_{_duke_code}", []
            )

            if _duke_image_pages_saved:
                st.warning(
                    "Some PDF pages contained image-only content "
                    "that could not be extracted as text. Review "
                    "these pages manually before relying on the "
                    "assessment: "
                    + "; ".join(_duke_image_pages_saved)
                )

            st.markdown(_duke_saved_result)

            st.download_button(
                "Download full cluster study assessment",
                data=_duke_saved_result.encode("utf-8"),
                file_name=(
                    f"Sunstripe_SELECT_{_duke_code}_"
                    "Cluster_Study_Analysis.md"
                ),
                mime="text/markdown",
                use_container_width=True,
                key=f"duke_cluster_download_{_duke_code}",
            )

        # --------------------------------------------------------
        # CLIENT DELIVERABLES — PDF, EXCEL DATABASE AND POI MAP
        # This block is intentionally confined to the DEC / DEP workflow.
        # --------------------------------------------------------
        _duke_saved_result = st.session_state.get(
            f"duke_cluster_result_{_duke_code}"
        )

        if _duke_saved_result:
            st.markdown("---")
            st.markdown("### 4. Client deliverables")
            st.caption(
                "Generate the executive engineering report, structured "
                "interconnection workbook and geographic POI / constraint map "
                "from the report and source datasets currently loaded for this utility."
            )

            _deliverable_tab_pdf, _deliverable_tab_excel, _deliverable_tab_map = st.tabs([
                "Executive engineering report (PDF)",
                "Interconnection database (Excel)",
                "POI and constraint map",
            ])

            # Build source tables only from data actually loaded in the existing workflow.
            _deliverable_poi_df = locals().get("_duke_df")
            if not isinstance(_deliverable_poi_df, pd.DataFrame):
                _deliverable_poi_df = pd.DataFrame()
            _deliverable_constraints_df = locals().get("_duke_constraints_df")
            if not isinstance(_deliverable_constraints_df, pd.DataFrame):
                _deliverable_constraints_df = pd.DataFrame()
            _deliverable_queue_df = locals().get("queue_data")
            if not isinstance(_deliverable_queue_df, pd.DataFrame):
                _deliverable_queue_df = pd.DataFrame()

            def _deliverable_export_frame(_frame):
                """Remove UI-only fields and convert complex cells to Excel-safe text."""
                if not isinstance(_frame, pd.DataFrame) or _frame.empty:
                    return pd.DataFrame()
                _clean = _frame.copy()
                _internal_cols = [
                    _c for _c in _clean.columns
                    if str(_c).startswith("_sunstripe_")
                    and str(_c) not in {"_sunstripe_map_lat", "_sunstripe_map_lon"}
                ]
                if _internal_cols:
                    _clean = _clean.drop(columns=_internal_cols, errors="ignore")
                if "_sunstripe_map_lat" in _clean.columns:
                    _clean["Latitude (mapped)"] = _clean["_sunstripe_map_lat"]
                    _clean = _clean.drop(columns=["_sunstripe_map_lat"])
                if "_sunstripe_map_lon" in _clean.columns:
                    _clean["Longitude (mapped)"] = _clean["_sunstripe_map_lon"]
                    _clean = _clean.drop(columns=["_sunstripe_map_lon"])
                for _column in _clean.columns:
                    if _clean[_column].dtype == "object":
                        _clean[_column] = _clean[_column].map(
                            lambda _v: json.dumps(_v, ensure_ascii=False, default=str)
                            if isinstance(_v, (dict, list, tuple, set)) else _v
                        )
                return _clean

            def _deliverable_has_value(_value):
                if _value is None:
                    return False
                try:
                    if pd.isna(_value):
                        return False
                except (TypeError, ValueError):
                    pass
                return str(_value).strip().lower() not in {"", "nan", "none", "null", "n/a"}

            def _deliverable_parse_report_tables(_markdown):
                """Read Markdown tables from the AI assessment without inventing rows."""
                _lines = str(_markdown or "").splitlines()
                _heading = "Assessment findings"
                _found = []
                _index = 0

                def _split_markdown_row(_line):
                    return [
                        _cell.strip().replace("<br>", " ").replace("<br/>", " ")
                        for _cell in _line.strip().strip("|").split("|")
                    ]

                while _index < len(_lines):
                    _line = _lines[_index].strip()
                    _heading_match = re.match(r"^#{1,6}\s*(.+)$", _line)
                    if _heading_match:
                        _heading = re.sub(r"[*_`]", "", _heading_match.group(1)).strip()
                    elif "|" not in _line and len(_line) < 140 and any(
                        _term in _line.lower()
                        for _term in ("dfax", "upgrade", "cost", "financial exposure", "cluster participant", "project queue", "constraint", "contingency")
                    ):
                        _heading = re.sub(r"[*_`]", "", _line).strip().strip(":")
                    if (
                        "|" in _line
                        and _index + 1 < len(_lines)
                        and "|" in _lines[_index + 1]
                    ):
                        _headers = _split_markdown_row(_line)
                        _separator = _split_markdown_row(_lines[_index + 1].strip())
                        _is_separator = (
                            len(_headers) >= 2
                            and len(_separator) == len(_headers)
                            and all(re.fullmatch(r":?-{3,}:?", _cell.replace(" ", "")) for _cell in _separator)
                        )
                        if _is_separator:
                            _rows = []
                            _index += 2
                            while _index < len(_lines) and "|" in _lines[_index]:
                                _cells = _split_markdown_row(_lines[_index].strip())
                                if len(_cells) == len(_headers):
                                    _rows.append(_cells)
                                _index += 1
                            if _rows:
                                _table = pd.DataFrame(_rows, columns=_headers)
                                _table["Assessment Section"] = _heading
                                _found.append((_heading, _table))
                            continue
                    _index += 1
                return _found

            _deliverable_report_tables = _deliverable_parse_report_tables(_duke_saved_result)
            _deliverable_report_constraint_frames = [
                _frame.copy()
                for _heading, _frame in _deliverable_report_tables
                if any(
                    _term in re.sub(r"[^a-z0-9]+", " ", str(_heading) + " " + " ".join(map(str, _frame.columns))).lower()
                    for _term in ("constraint", "contingency", "monitored facility", "facility loading")
                )
            ]
            _deliverable_report_queue_frames = [
                _frame.copy()
                for _heading, _frame in _deliverable_report_tables
                if any(
                    _term in re.sub(r"[^a-z0-9]+", " ", str(_heading) + " " + " ".join(map(str, _frame.columns))).lower()
                    for _term in ("queue", "cluster participant", "project participant")
                )
            ]

            def _deliverable_build_register(_tables, _trigger_terms, _context_terms):
                """Extract rows with source-populated register fields; never synthesize values."""
                _parts = []
                for _table_name, _raw_frame in _tables:
                    if not isinstance(_raw_frame, pd.DataFrame) or _raw_frame.empty:
                        continue
                    _trigger_cols = [
                        _c for _c in _raw_frame.columns
                        if any(_term in re.sub(r"[^a-z0-9]", "", str(_c).lower()) for _term in _trigger_terms)
                    ]
                    if not _trigger_cols:
                        continue
                    _context_cols = [
                        _c for _c in _raw_frame.columns
                        if _c in _trigger_cols or any(
                            _term in re.sub(r"[^a-z0-9]", "", str(_c).lower())
                            for _term in _context_terms
                        )
                    ]
                    _matched = _raw_frame[_raw_frame[_trigger_cols].apply(
                        lambda _row: any(_deliverable_has_value(_value) for _value in _row), axis=1
                    )].copy()
                    if not _matched.empty:
                        _matched.insert(0, "Source Table", _table_name)
                        _parts.append(_matched[_matched.columns[:1].tolist() + _context_cols])
                if _parts:
                    return _deliverable_export_frame(pd.concat(_parts, ignore_index=True, sort=False))
                return pd.DataFrame({"Status": ["No matching populated fields were found in the uploaded source tables."]})

            _deliverable_sources = st.session_state.get(
                f"duke_cluster_sources_{_duke_code}", ""
            )
            _deliverable_project_details = st.session_state.get(
                f"duke_cluster_project_details_{_duke_code}", {}
            )
            if not isinstance(_deliverable_project_details, dict):
                _deliverable_project_details = {}
            _deliverable_source_files = [
                _name.strip() for _name in str(_deliverable_sources).split(",") if _name.strip()
            ]
            _deliverable_page_refs = st.session_state.get(
                f"duke_cluster_page_refs_{_duke_code}", []
            )
            _deliverable_reference_rows = list(_deliverable_page_refs) if _deliverable_page_refs else []
            if not _deliverable_reference_rows:
                _deliverable_reference_rows = [
                    {
                        "Source Document": _name,
                        "PDF Page": "Page citations are embedded in the assessment report",
                    }
                    for _name in _deliverable_source_files
                ]
            if _deliverable_reference_rows:
                _deliverable_reference_rows = [
                    {**_row, "Utility": _duke_code, "Reference Note": "Page-level source traceability is cited in the cluster assessment."}
                    for _row in _deliverable_reference_rows
                ]
            else:
                _deliverable_reference_rows = [{
                    "Utility": _duke_code,
                    "Source Document": "Not available",
                    "PDF Page": "Not available",
                    "Reference Note": "No source-document reference index was saved.",
                }]

            with _deliverable_tab_pdf:
                st.markdown("#### Executive engineering report")
                st.caption(
                    "Includes the project decision summary, technical findings, "
                    "risk and upgrade exposure, source documents and final recommendation."
                )
                st.write(
                    "The PDF reproduces the completed cluster-study assessment and "
                    "the project assumptions entered above."
                )

                _pdf_project_fields = [
                    ("Utility", _duke_code),
                    ("Project / site name", _deliverable_project_details.get("Project / site name", "Not provided")),
                    ("Project technology", _deliverable_project_details.get("Project technology", "Not provided")),
                    ("Project capacity (MW)", _deliverable_project_details.get("Project capacity (MW)", "Not provided")),
                    ("BESS energy capacity (MWh)", _deliverable_project_details.get("BESS energy capacity (MWh)", "Not provided")),
                    ("Project location", _deliverable_project_details.get("Project location", "Not provided")),
                    ("Potential POI", _deliverable_project_details.get("Potential POI", "Not provided")),
                    ("BESS charging power (MW)", _deliverable_project_details.get("BESS charging power (MW)", "Not provided")),
                    ("BESS discharging power (MW)", _deliverable_project_details.get("BESS discharging power (MW)", "Not provided")),
                    ("Additional assumptions", _deliverable_project_details.get("Additional assumptions", "None provided")),
                    ("Source documents", _deliverable_sources or "Not available"),
                ]

                if st.button(
                    "Prepare executive engineering PDF",
                    use_container_width=True,
                    key=f"duke_prepare_client_pdf_{_duke_code}",
                ):
                    try:
                        import unicodedata

                        class _SunstripeClientPDF(FPDF):
                            def footer(self):
                                self.set_y(-12)
                                self.set_font("Helvetica", "", 8)
                                self.set_text_color(105, 105, 112)
                                self.cell(0, 6, f"Sunstripe SELECT | {_duke_code} | Page {self.page_no()}", align="C")

                        def _pdf_safe_text(_value):
                            _normal = unicodedata.normalize("NFKD", str(_value))
                            return _normal.encode("latin-1", "replace").decode("latin-1")

                        _client_pdf = _SunstripeClientPDF()
                        _client_pdf.set_title(f"Sunstripe SELECT {_duke_code} Cluster Study Assessment")
                        _client_pdf.set_author("Sunstripe SELECT")
                        _client_pdf.set_margins(15, 15, 15)
                        _client_pdf.set_auto_page_break(auto=True, margin=17)
                        _client_pdf.add_page()
                        _client_pdf.set_fill_color(5, 7, 20)
                        _client_pdf.set_text_color(255, 255, 255)
                        _client_pdf.set_font("Helvetica", "B", 19)
                        _client_pdf.cell(0, 12, _pdf_safe_text("SUNSTRIPE SELECT"), ln=1)
                        _client_pdf.set_text_color(232, 57, 45)
                        _client_pdf.set_font("Helvetica", "B", 14)
                        _client_pdf.multi_cell(0, 8, _pdf_safe_text(f"{_duke_code} Cluster Study & Interconnection Intelligence Assessment"), new_x="LMARGIN", new_y="NEXT")
                        _client_pdf.set_text_color(70, 70, 78)
                        _client_pdf.set_font("Helvetica", "", 9)
                        _client_pdf.multi_cell(0, 5, _pdf_safe_text(f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')} | Source documents: {_deliverable_sources or 'Not available'}"), new_x="LMARGIN", new_y="NEXT")
                        _client_pdf.ln(3)

                        _client_pdf.set_text_color(5, 7, 20)
                        _client_pdf.set_font("Helvetica", "B", 12)
                        _client_pdf.cell(0, 8, _pdf_safe_text("Project details and assumptions"), ln=1)
                        _client_pdf.set_font("Helvetica", "", 9)
                        for _field, _value in _pdf_project_fields:
                            _client_pdf.set_font("Helvetica", "B", 9)
                            _client_pdf.write(5, _pdf_safe_text(f"{_field}: "))
                            _client_pdf.set_font("Helvetica", "", 9)
                            _client_pdf.multi_cell(0, 5, _pdf_safe_text(_value), new_x="LMARGIN", new_y="NEXT")
                        _client_pdf.ln(3)
                        _client_pdf.set_font("Helvetica", "B", 13)
                        _client_pdf.set_text_color(232, 57, 45)
                        _client_pdf.cell(0, 9, _pdf_safe_text("Cluster study intelligence assessment"), ln=1)

                        for _report_line in str(_duke_saved_result).splitlines():
                            _trimmed = _report_line.strip()
                            if not _trimmed:
                                _client_pdf.ln(2)
                                continue
                            if _trimmed.startswith("```") or re.fullmatch(r"[-|: ]{3,}", _trimmed):
                                continue
                            _heading_match = re.match(r"^(#{1,6})\s*(.*)$", _trimmed)
                            if _heading_match:
                                _client_pdf.ln(2)
                                _client_pdf.set_text_color(5, 7, 20)
                                _client_pdf.set_font("Helvetica", "B", max(10, 14 - len(_heading_match.group(1))))
                                _client_pdf.multi_cell(0, 6, _pdf_safe_text(re.sub(r"[*_`]", "", _heading_match.group(2))), new_x="LMARGIN", new_y="NEXT")
                                _client_pdf.set_font("Helvetica", "", 9)
                                continue
                            _body = re.sub(r"[*_`]", "", _trimmed)
                            _body = _body.replace("|", "  |  ")
                            if _body.startswith(("- ", "* ")):
                                _body = "- " + _body[2:]
                            _client_pdf.set_text_color(35, 35, 42)
                            _client_pdf.set_font("Helvetica", "", 8.5)
                            _client_pdf.multi_cell(0, 4.7, _pdf_safe_text(_body), new_x="LMARGIN", new_y="NEXT")

                        _client_pdf.ln(3)
                        _client_pdf.set_font("Helvetica", "B", 9)
                        _client_pdf.set_text_color(160, 35, 30)
                        _client_pdf.multi_cell(
                            0, 5,
                            _pdf_safe_text(
                                "Engineering reliance note: This assessment is based on uploaded documents and available source tables. "
                                "It is not a substitute for utility-approved studies, validated network models or independent engineering review. "
                                "Missing data is not evidence of available capacity or a passed study."
                            ),
                            new_x="LMARGIN",
                            new_y="NEXT",
                        )
                        _pdf_output = _client_pdf.output(dest="S")
                        _pdf_bytes = _pdf_output.encode("latin-1") if isinstance(_pdf_output, str) else bytes(_pdf_output)
                        st.session_state[f"duke_client_pdf_{_duke_code}"] = _pdf_bytes
                        st.success("Executive engineering PDF prepared.")
                    except Exception as _pdf_error:
                        st.error(f"Could not prepare the PDF: {_pdf_error}")

                _saved_pdf_bytes = st.session_state.get(f"duke_client_pdf_{_duke_code}")
                if _saved_pdf_bytes:
                    st.download_button(
                        "Download executive engineering report (PDF)",
                        data=_saved_pdf_bytes,
                        file_name=f"Sunstripe_SELECT_{_duke_code}_Executive_Engineering_Report.pdf",
                        mime="application/pdf",
                        use_container_width=True,
                        key=f"duke_download_client_pdf_{_duke_code}",
                    )

            with _deliverable_tab_excel:
                st.markdown("#### Interconnection database")
                st.caption(
                    "One workbook with source-backed DFAX, facility, queue, "
                    "upgrade, cost, POI and source-reference registers."
                )
                if st.button(
                    "Prepare interconnection Excel workbook",
                    use_container_width=True,
                    key=f"duke_prepare_client_excel_{_duke_code}",
                ):
                    try:
                        _tables_for_registers = [
                            ("POI Study Data", _deliverable_poi_df),
                            ("Facility Constraints", _deliverable_constraints_df),
                            ("Project Queue", _deliverable_queue_df),
                        ]
                        _report_queue_frames = []
                        _report_constraint_frames = []
                        for _report_heading, _report_table in _deliverable_report_tables:
                            _heading_and_columns = (
                                str(_report_heading) + " " + " ".join(map(str, _report_table.columns))
                            ).lower()
                            _normalised_report_text = re.sub(r"[^a-z0-9]+", " ", _heading_and_columns)
                            _register_table = _report_table.copy()
                            if "dfax" in _normalised_report_text:
                                _register_table["DFAX assessment section"] = _report_heading
                                _tables_for_registers.append((f"AI report: {_report_heading}", _register_table))
                            if any(_term in _normalised_report_text for _term in ("upgrade", "reinforcement", "network modification")):
                                _register_table["Upgrade assessment section"] = _report_heading
                                _tables_for_registers.append((f"AI report: {_report_heading}", _register_table))
                            if any(_term in _normalised_report_text for _term in ("cost", "financial", "allocation", "estimate")):
                                _register_table["Cost assessment section"] = _report_heading
                                _tables_for_registers.append((f"AI report: {_report_heading}", _register_table))
                            if any(_term in _normalised_report_text for _term in ("queue", "cluster participant", "project participant")):
                                _report_queue_frames.append(_report_table.copy())
                            if any(_term in _normalised_report_text for _term in ("constraint", "contingency", "monitored facility", "facility loading")):
                                _report_constraint_frames.append(_report_table.copy())
                        _deliverable_report_constraint_frames = _report_constraint_frames
                        _dfax_register = _deliverable_build_register(
                            _tables_for_registers,
                            ("dfax",),
                            ("facility", "contingency", "generator", "project", "poi", "bus", "voltage", "rating", "loading", "impact", "source", "page"),
                        )
                        _upgrade_register = _deliverable_build_register(
                            _tables_for_registers,
                            ("upgrade", "reinforcement", "networkmodification"),
                            ("facility", "contingency", "project", "poi", "bus", "description", "cost", "mw", "mva", "voltage", "schedule", "leadtime", "source", "page"),
                        )
                        _cost_register = _deliverable_build_register(
                            _tables_for_registers,
                            ("cost", "estimate", "allocation", "amount", "budget", "usd", "dollar"),
                            ("facility", "contingency", "project", "poi", "bus", "upgrade", "description", "category", "class", "share", "source", "page"),
                        )

                        _poi_export = _deliverable_export_frame(_deliverable_poi_df)
                        _constraint_source_frames = [
                            _frame for _frame in [_deliverable_constraints_df] + _report_constraint_frames
                            if isinstance(_frame, pd.DataFrame) and not _frame.empty
                        ]
                        _queue_source_frames = [
                            _frame for _frame in [_deliverable_queue_df] + _report_queue_frames
                            if isinstance(_frame, pd.DataFrame) and not _frame.empty
                        ]
                        _constraint_combined = pd.concat(_constraint_source_frames, ignore_index=True, sort=False) if _constraint_source_frames else pd.DataFrame()
                        _queue_combined = pd.concat(_queue_source_frames, ignore_index=True, sort=False) if _queue_source_frames else pd.DataFrame()
                        _constraint_export = _deliverable_export_frame(_constraint_combined)
                        _queue_export = _deliverable_export_frame(_queue_combined)
                        if _poi_export.empty:
                            _poi_export = pd.DataFrame({"Status": ["No POI study dataset was loaded for this utility."]})
                        if _constraint_export.empty:
                            _constraint_export = pd.DataFrame({"Status": ["No separate monitored-facility / contingency table was loaded."]})
                        if _queue_export.empty:
                            _queue_export = pd.DataFrame({"Status": ["No project queue file was loaded in the interconnection queue uploader."]})
                        _reference_export = _deliverable_export_frame(pd.DataFrame(_deliverable_reference_rows))
                        _overview_export = pd.DataFrame([
                            {"Field": "Utility", "Value": _duke_code},
                            {"Field": "Project / site", "Value": _deliverable_project_details.get("Project / site name", "Not provided")},
                            {"Field": "Technology", "Value": _deliverable_project_details.get("Project technology", "Not provided")},
                            {"Field": "Project capacity (MW)", "Value": _deliverable_project_details.get("Project capacity (MW)", "Not provided")},
                            {"Field": "Project energy capacity (MWh)", "Value": _deliverable_project_details.get("BESS energy capacity (MWh)", "Not provided")},
                            {"Field": "Project location", "Value": _deliverable_project_details.get("Project location", "Not provided")},
                            {"Field": "Potential POI", "Value": _deliverable_project_details.get("Potential POI", "Not provided")},
                            {"Field": "Source documents", "Value": _deliverable_sources or "Not available"},
                            {"Field": "Engineering assessment", "Value": "See PDF / in-app cluster report. Missing source data is not inferred."},
                        ])

                        from openpyxl.styles import Alignment as _XLAlignment, Font as _XLFont, PatternFill as _XLPatternFill

                        _excel_buffer = io.BytesIO()
                        with pd.ExcelWriter(_excel_buffer, engine="openpyxl") as _writer:
                            _overview_export.to_excel(_writer, sheet_name="Project Overview", index=False)
                            _dfax_register.to_excel(_writer, sheet_name="DFAX Register", index=False)
                            _constraint_export.to_excel(_writer, sheet_name="Facility Constraints", index=False)
                            _queue_export.to_excel(_writer, sheet_name="Project Queue", index=False)
                            _upgrade_register.to_excel(_writer, sheet_name="Upgrade Register", index=False)
                            _cost_register.to_excel(_writer, sheet_name="Cost Register", index=False)
                            _poi_export.to_excel(_writer, sheet_name="POI Study Data", index=False)
                            _reference_export.to_excel(_writer, sheet_name="Source References", index=False)
                            for _sheet in _writer.book.worksheets:
                                _sheet.freeze_panes = "A2"
                                _sheet.auto_filter.ref = _sheet.dimensions
                                for _cells in _sheet.columns:
                                    _max_len = max(
                                        (len(str(_cell.value)) if _cell.value is not None else 0 for _cell in _cells),
                                        default=10,
                                    )
                                    _sheet.column_dimensions[_cells[0].column_letter].width = min(max(_max_len + 2, 12), 48)
                                for _cell in _sheet[1]:
                                    _cell.font = _XLFont(name="Inter", size=10, bold=True, color="FFFFFF")
                                    _cell.fill = _XLPatternFill("solid", fgColor="050714")
                                    _cell.alignment = _XLAlignment(wrap_text=True, vertical="center")
                                _sheet.row_dimensions[1].height = 30
                        _excel_buffer.seek(0)
                        st.session_state[f"duke_client_excel_{_duke_code}"] = _excel_buffer.getvalue()
                        st.success("Interconnection database workbook prepared.")
                    except Exception as _excel_error:
                        st.error(f"Could not prepare the Excel workbook: {_excel_error}")

                _saved_excel_bytes = st.session_state.get(f"duke_client_excel_{_duke_code}")
                if _saved_excel_bytes:
                    st.download_button(
                        "Download interconnection database (Excel)",
                        data=_saved_excel_bytes,
                        file_name=f"Sunstripe_SELECT_{_duke_code}_Interconnection_Database.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True,
                        key=f"duke_download_client_excel_{_duke_code}",
                    )
                st.caption(
                    "Registers are populated only from the loaded source tables. "
                    "If a DFAX, upgrade or cost register has no matching source fields, "
                    "the workbook says so rather than creating values."
                )

            with _deliverable_tab_map:
                st.markdown("#### POI and network constraint map")
                st.caption(
                    "Maps candidate project coordinates, POI / substation records, "
                    "monitored constraints and transmission geometry only where "
                    "verified geographic data is available in the uploaded sources."
                )

                def _deliverable_project_coordinates(_text):
                    """Accept only explicitly labelled latitude/longitude coordinates."""
                    _value = str(_text or "")
                    _patterns = [
                        r"lat(?:itude)?\s*[:=]\s*(-?\d+(?:\.\d+)?)\D{1,35}lon(?:gitude)?\s*[:=]\s*(-?\d+(?:\.\d+)?)",
                        r"(?:coordinates?|coords?)\s*[:=]\s*(-?\d+(?:\.\d+)?)\s*[,;/]\s*(-?\d+(?:\.\d+)?)",
                    ]
                    for _pattern in _patterns:
                        _match = re.search(_pattern, _value, flags=re.IGNORECASE)
                        if _match:
                            try:
                                _lat, _lon = float(_match.group(1)), float(_match.group(2))
                            except (TypeError, ValueError):
                                continue
                            if -90 <= _lat <= 90 and -180 <= _lon <= 180:
                                return _lat, _lon
                    return None

                _poi_map_frame = locals().get("_duke_map_rows")
                if not isinstance(_poi_map_frame, pd.DataFrame) or _poi_map_frame.empty:
                    _poi_map_frame = _deliverable_poi_df.copy()
                    if not _poi_map_frame.empty and {"_sunstripe_map_lat", "_sunstripe_map_lon"}.issubset(_poi_map_frame.columns):
                        _poi_map_frame = _poi_map_frame[
                            pd.to_numeric(_poi_map_frame["_sunstripe_map_lat"], errors="coerce").between(-90, 90)
                            & pd.to_numeric(_poi_map_frame["_sunstripe_map_lon"], errors="coerce").between(-180, 180)
                        ].copy()
                    elif not _poi_map_frame.empty:
                        _poi_map_frame = pd.DataFrame()

                # Map queue projects only when coordinates are present or can be
                # joined by an exact POI / bus / substation identifier match.
                _queue_map_frames = [
                    _frame for _frame in [_deliverable_queue_df] + _deliverable_report_queue_frames
                    if isinstance(_frame, pd.DataFrame) and not _frame.empty
                ]
                _queue_map_frame = pd.concat(_queue_map_frames, ignore_index=True, sort=False) if _queue_map_frames else pd.DataFrame()
                _queue_lat_col = next((
                    _c for _c in _queue_map_frame.columns
                    if re.sub(r"[^a-z0-9]", "", str(_c).lower()) in {"latitude", "lat", "projectlatitude", "facilitylatitude", "plantlatitude"}
                    or "latitude" in re.sub(r"[^a-z0-9]", "", str(_c).lower())
                ), None) if not _queue_map_frame.empty else None
                _queue_lon_col = next((
                    _c for _c in _queue_map_frame.columns
                    if re.sub(r"[^a-z0-9]", "", str(_c).lower()) in {"longitude", "lon", "lng", "projectlongitude", "facilitylongitude", "plantlongitude"}
                    or "longitude" in re.sub(r"[^a-z0-9]", "", str(_c).lower())
                ), None) if not _queue_map_frame.empty else None
                if not _queue_map_frame.empty:
                    if _queue_lat_col and _queue_lon_col:
                        _queue_map_frame["_deliverable_lat"] = pd.to_numeric(_queue_map_frame[_queue_lat_col], errors="coerce")
                        _queue_map_frame["_deliverable_lon"] = pd.to_numeric(_queue_map_frame[_queue_lon_col], errors="coerce")
                    elif not _poi_map_frame.empty and {"_sunstripe_map_lat", "_sunstripe_map_lon"}.issubset(_poi_map_frame.columns):
                        _queue_poi_col = next((
                            _c for _c in _queue_map_frame.columns
                            if any(_term in re.sub(r"[^a-z0-9]", "", str(_c).lower()) for _term in ("poiname", "pointofinterconnection", "substation", "interconnectionpoint", "poi", "busnumber", "busid"))
                        ), None)
                        _poi_match_cols = [
                            _c for _c in (locals().get("_duke_name_col"), locals().get("_duke_bus_col"))
                            if _c and _c in _poi_map_frame.columns
                        ]
                        _queue_coordinate_lookup = {}
                        for _poi_match_col in _poi_match_cols:
                            for _, _poi_match_row in _poi_map_frame.iterrows():
                                _join_key = str(_poi_match_row.get(_poi_match_col, "")).strip().casefold()
                                _join_lat = pd.to_numeric(pd.Series([_poi_match_row.get("_sunstripe_map_lat")]), errors="coerce").iloc[0]
                                _join_lon = pd.to_numeric(pd.Series([_poi_match_row.get("_sunstripe_map_lon")]), errors="coerce").iloc[0]
                                if _join_key and pd.notna(_join_lat) and pd.notna(_join_lon):
                                    _queue_coordinate_lookup.setdefault(_join_key, (float(_join_lat), float(_join_lon)))
                        if _queue_poi_col and _queue_coordinate_lookup:
                            _queue_join_values = _queue_map_frame[_queue_poi_col].astype(str).str.strip().str.casefold()
                            _queue_joined = _queue_join_values.map(_queue_coordinate_lookup)
                            _queue_map_frame["_deliverable_lat"] = _queue_joined.map(lambda _v: _v[0] if isinstance(_v, tuple) else np.nan)
                            _queue_map_frame["_deliverable_lon"] = _queue_joined.map(lambda _v: _v[1] if isinstance(_v, tuple) else np.nan)
                    if {"_deliverable_lat", "_deliverable_lon"}.issubset(_queue_map_frame.columns):
                        _queue_map_frame = _queue_map_frame[
                            _queue_map_frame["_deliverable_lat"].between(-90, 90)
                            & _queue_map_frame["_deliverable_lon"].between(-180, 180)
                        ].copy()
                    else:
                        _queue_map_frame = pd.DataFrame()

                _map_default_center = [35.45, -80.85] if _duke_code == "DEC" else [35.72, -78.78]
                _map_locations = []
                if not _queue_map_frame.empty:
                    _map_locations.extend([
                        [float(_lat), float(_lon)]
                        for _lat, _lon in zip(_queue_map_frame["_deliverable_lat"], _queue_map_frame["_deliverable_lon"])
                        if pd.notna(_lat) and pd.notna(_lon)
                    ])
                if not _poi_map_frame.empty and {"_sunstripe_map_lat", "_sunstripe_map_lon"}.issubset(_poi_map_frame.columns):
                    _map_locations.extend([
                        [float(_lat), float(_lon)]
                        for _lat, _lon in zip(
                            pd.to_numeric(_poi_map_frame["_sunstripe_map_lat"], errors="coerce"),
                            pd.to_numeric(_poi_map_frame["_sunstripe_map_lon"], errors="coerce"),
                        )
                        if pd.notna(_lat) and pd.notna(_lon) and -90 <= float(_lat) <= 90 and -180 <= float(_lon) <= 180
                    ])
                _project_coords = _deliverable_project_coordinates(
                    " ".join([
                        str(_deliverable_project_details.get("Additional assumptions", "")),
                        str(_deliverable_project_details.get("Project location", "")),
                    ])
                )
                if _project_coords:
                    _map_locations.append([_project_coords[0], _project_coords[1]])
                _map_center = [
                    float(np.mean([_point[0] for _point in _map_locations])),
                    float(np.mean([_point[1] for _point in _map_locations])),
                ] if _map_locations else _map_default_center

                _client_map = folium.Map(
                    location=_map_center,
                    zoom_start=7 if _map_locations else 6,
                    tiles="OpenStreetMap",
                    control_scale=True,
                    prefer_canvas=True,
                )
                from folium.plugins import Fullscreen, MeasureControl
                from html import escape as _deliverable_html_escape
                Fullscreen(position="topright", title="Expand map", title_cancel="Exit fullscreen").add_to(_client_map)
                MeasureControl(position="topleft", primary_length_unit="kilometers").add_to(_client_map)

                _project_layer = folium.FeatureGroup(name="Candidate project", show=True)
                _queue_project_layer = folium.FeatureGroup(name="Cluster queue projects", show=True)
                _poi_layer = folium.FeatureGroup(name="POI / substations", show=True)
                _constraint_layer = folium.FeatureGroup(name="Monitored constraints", show=True)
                _transmission_layer = folium.FeatureGroup(name="Transmission facilities", show=True)

                if _project_coords:
                    folium.Marker(
                        location=[_project_coords[0], _project_coords[1]],
                        tooltip="Candidate project site",
                        popup=folium.Popup(_deliverable_html_escape(str(_deliverable_project_details.get("Project / site name", "Candidate project"))), max_width=280),
                        icon=folium.Icon(color="red", icon="star"),
                    ).add_to(_project_layer)

                _mapped_queue_count = 0
                if not _queue_map_frame.empty:
                    _queue_project_col = next((
                        _c for _c in _queue_map_frame.columns
                        if re.sub(r"[^a-z0-9]", "", str(_c).lower()) in {"projectname", "project", "facilityname", "name"}
                    ), None)
                    _queue_id_col = next((
                        _c for _c in _queue_map_frame.columns
                        if any(_term in re.sub(r"[^a-z0-9]", "", str(_c).lower()) for _term in ("projectid", "queueid", "requestid", "interconnectionid"))
                    ), None)
                    _queue_tech_col = next((
                        _c for _c in _queue_map_frame.columns
                        if any(_term in re.sub(r"[^a-z0-9]", "", str(_c).lower()) for _term in ("technology", "fuel", "resource"))
                    ), None)
                    _queue_capacity_col_map = next((
                        _c for _c in _queue_map_frame.columns
                        if any(_term in re.sub(r"[^a-z0-9]", "", str(_c).lower()) for _term in ("requestedmw", "capacitymw", "projectmw", "interconnectionmw"))
                    ), None)
                    _queue_status_col_map = next((
                        _c for _c in _queue_map_frame.columns
                        if any(_term in re.sub(r"[^a-z0-9]", "", str(_c).lower()) for _term in ("status", "queuestatus", "studyphase"))
                    ), None)
                    _queue_poi_col_map = next((
                        _c for _c in _queue_map_frame.columns
                        if any(_term in re.sub(r"[^a-z0-9]", "", str(_c).lower()) for _term in ("poiname", "pointofinterconnection", "substation", "poi"))
                    ), None)
                    for _queue_idx, _queue_row in _queue_map_frame.head(3000).iterrows():
                        _queue_name = str(_queue_row.get(_queue_project_col, f"Queue project {_queue_idx + 1}")) if _queue_project_col else f"Queue project {_queue_idx + 1}"
                        _queue_popup = ["<b>" + _deliverable_html_escape(_queue_name) + "</b>"]
                        for _field in (_queue_id_col, _queue_tech_col, _queue_capacity_col_map, _queue_status_col_map, _queue_poi_col_map):
                            if _field and _deliverable_has_value(_queue_row.get(_field)):
                                _queue_popup.append(f"<br><b>{_deliverable_html_escape(str(_field))}:</b> {_deliverable_html_escape(str(_queue_row.get(_field)))}")
                        folium.CircleMarker(
                            location=[float(_queue_row["_deliverable_lat"]), float(_queue_row["_deliverable_lon"])],
                            radius=5, color="#7352A3", fill=True, fill_color="#7352A3", fill_opacity=0.82,
                            tooltip=_deliverable_html_escape(_queue_name),
                            popup=folium.Popup("".join(_queue_popup), max_width=380),
                        ).add_to(_queue_project_layer)
                        _mapped_queue_count += 1

                _mapped_poi_count = 0
                if not _poi_map_frame.empty and {"_sunstripe_map_lat", "_sunstripe_map_lon"}.issubset(_poi_map_frame.columns):
                    _poi_name_field = locals().get("_duke_name_col")
                    _poi_type_field = next((
                        _c for _c in _poi_map_frame.columns
                        if any(_term in re.sub(r"[^a-z0-9]", "", str(_c).lower()) for _term in ("facilitytype", "assettype", "pointtype", "type"))
                    ), None)
                    for _poi_idx, _poi_row in _poi_map_frame.head(3000).iterrows():
                        _lat = pd.to_numeric(pd.Series([_poi_row.get("_sunstripe_map_lat")]), errors="coerce").iloc[0]
                        _lon = pd.to_numeric(pd.Series([_poi_row.get("_sunstripe_map_lon")]), errors="coerce").iloc[0]
                        if pd.isna(_lat) or pd.isna(_lon) or not (-90 <= float(_lat) <= 90 and -180 <= float(_lon) <= 180):
                            continue
                        _poi_name = str(_poi_row.get(_poi_name_field, f"POI record {_poi_idx + 1}")) if _poi_name_field else f"POI record {_poi_idx + 1}"
                        _poi_type = str(_poi_row.get(_poi_type_field, "")) if _poi_type_field else ""
                        _is_substation = "substation" in (_poi_name + " " + _poi_type).lower() or "station" in (_poi_name + " " + _poi_type).lower()
                        _popup_fields = []
                        for _field in list(_poi_map_frame.columns):
                            if str(_field).startswith("_sunstripe_"):
                                continue
                            _value = _poi_row.get(_field)
                            if _deliverable_has_value(_value):
                                _popup_fields.append(f"<br><b>{_deliverable_html_escape(str(_field))}:</b> {_deliverable_html_escape(str(_value))}")
                            if len(_popup_fields) >= 6:
                                break
                        folium.CircleMarker(
                            location=[float(_lat), float(_lon)],
                            radius=6,
                            color="#236B9B" if not _is_substation else "#D28B24",
                            fill=True,
                            fill_color="#236B9B" if not _is_substation else "#D28B24",
                            fill_opacity=0.88,
                            tooltip=_deliverable_html_escape(_poi_name),
                            popup=folium.Popup("<b>" + _deliverable_html_escape(_poi_name) + "</b>" + "".join(_popup_fields), max_width=380),
                        ).add_to(_poi_layer)
                        _mapped_poi_count += 1

                _mapped_constraint_count = 0
                _constraint_map_frames = [
                    _frame for _frame in [_deliverable_constraints_df] + _deliverable_report_constraint_frames
                    if isinstance(_frame, pd.DataFrame) and not _frame.empty
                ]
                _constraint_frame = pd.concat(_constraint_map_frames, ignore_index=True, sort=False) if _constraint_map_frames else pd.DataFrame()
                if not _constraint_frame.empty:
                    _constraint_lat_col = next((
                        _c for _c in _constraint_frame.columns
                        if re.sub(r"[^a-z0-9]", "", str(_c).lower()) in {"latitude", "lat", "facilitylatitude", "poilatitude"}
                    ), None)
                    _constraint_lon_col = next((
                        _c for _c in _constraint_frame.columns
                        if re.sub(r"[^a-z0-9]", "", str(_c).lower()) in {"longitude", "lon", "lng", "facilitylongitude", "poilongitude"}
                    ), None)
                    _constraint_match_col = next((
                        _c for _c in _constraint_frame.columns
                        if any(_term in re.sub(r"[^a-z0-9]", "", str(_c).lower()) for _term in ("poiname", "pointofinterconnection", "busnumber", "busid", "substation", "stationname"))
                    ), None)
                    _poi_join_columns = [
                        _c for _c in (locals().get("_duke_name_col"), locals().get("_duke_bus_col"))
                        if _c and _c in _deliverable_poi_df.columns
                    ]
                    _coordinate_lookup = {}
                    if _poi_join_columns and not _deliverable_poi_df.empty and {"_sunstripe_map_lat", "_sunstripe_map_lon"}.issubset(_deliverable_poi_df.columns):
                        for _, _poi_row in _deliverable_poi_df.iterrows():
                            _lat = pd.to_numeric(pd.Series([_poi_row.get("_sunstripe_map_lat")]), errors="coerce").iloc[0]
                            _lon = pd.to_numeric(pd.Series([_poi_row.get("_sunstripe_map_lon")]), errors="coerce").iloc[0]
                            if pd.notna(_lat) and pd.notna(_lon):
                                for _poi_join_column in _poi_join_columns:
                                    _key = str(_poi_row.get(_poi_join_column, "")).strip().casefold()
                                    if _key:
                                        _coordinate_lookup.setdefault(_key, (float(_lat), float(_lon)))
                    for _constraint_idx, _constraint_row in _constraint_frame.head(3000).iterrows():
                        _lat = pd.to_numeric(pd.Series([_constraint_row.get(_constraint_lat_col)]), errors="coerce").iloc[0] if _constraint_lat_col else np.nan
                        _lon = pd.to_numeric(pd.Series([_constraint_row.get(_constraint_lon_col)]), errors="coerce").iloc[0] if _constraint_lon_col else np.nan
                        if (pd.isna(_lat) or pd.isna(_lon)) and _constraint_match_col and _coordinate_lookup:
                            _joined = _coordinate_lookup.get(str(_constraint_row.get(_constraint_match_col, "")).strip().casefold())
                            if _joined:
                                _lat, _lon = _joined
                        if pd.isna(_lat) or pd.isna(_lon) or not (-90 <= float(_lat) <= 90 and -180 <= float(_lon) <= 180):
                            continue
                        _facility_col = next((
                            _c for _c in _constraint_frame.columns
                            if any(_term in re.sub(r"[^a-z0-9]", "", str(_c).lower()) for _term in ("monitoredfacility", "facilityname", "facility", "line", "transformer", "feeder"))
                        ), None)
                        _facility_name = str(_constraint_row.get(_facility_col, f"Constraint {_constraint_idx + 1}")) if _facility_col else f"Constraint {_constraint_idx + 1}"
                        _constraint_popup = []
                        for _field in _constraint_frame.columns:
                            _value = _constraint_row.get(_field)
                            if _deliverable_has_value(_value):
                                _constraint_popup.append(f"<br><b>{_deliverable_html_escape(str(_field))}:</b> {_deliverable_html_escape(str(_value))}")
                            if len(_constraint_popup) >= 7:
                                break
                        folium.Marker(
                            location=[float(_lat), float(_lon)],
                            tooltip=_deliverable_html_escape(_facility_name),
                            popup=folium.Popup("<b>" + _deliverable_html_escape(_facility_name) + "</b>" + "".join(_constraint_popup), max_width=400),
                            icon=folium.Icon(color="red", icon="flash"),
                        ).add_to(_constraint_layer)
                        _mapped_constraint_count += 1

                _geometry_source_frames = [
                    _frame for _frame in [_deliverable_constraints_df, _deliverable_poi_df] + _deliverable_report_constraint_frames
                    if isinstance(_frame, pd.DataFrame) and not _frame.empty
                ]
                # Revisit source geometry frames including page-referenced report tables.
                # Point-only JSON geometries are intentionally not drawn as transmission lines.
                _mapped_line_count = 0
                for _geometry_frame in _geometry_source_frames:
                    _geometry_col = next((
                        _c for _c in _geometry_frame.columns
                        if any(_term in re.sub(r"[^a-z0-9]", "", str(_c).lower()) for _term in ("geometry", "geom", "wkt", "geojson", "shape"))
                    ), None)
                    if not _geometry_col:
                        continue
                    for _, _geom_row in _geometry_frame.head(2000).iterrows():
                        _geom_value = _geom_row.get(_geometry_col)
                        _segments = []
                        try:
                            _parsed_geom = json.loads(_geom_value) if isinstance(_geom_value, str) else _geom_value
                            if isinstance(_parsed_geom, dict):
                                for _segment in iter_line_segments(_parsed_geom):
                                    _clean_segment = clean_coordinate_segment(_segment)
                                    if _clean_segment:
                                        _segments.append(_clean_segment)
                        except Exception:
                            pass
                        if not _segments and isinstance(_geom_value, str):
                            try:
                                _segments = parse_wkt_linestring(_geom_value)
                            except Exception:
                                _segments = []
                        for _segment in _segments:
                            _latlon = [[float(_point[1]), float(_point[0])] for _point in _segment]
                            if len(_latlon) >= 2:
                                folium.PolyLine(_latlon, color="#596B82", weight=3, opacity=0.82, tooltip="Source transmission facility geometry").add_to(_transmission_layer)
                                _mapped_line_count += 1

                for _layer in (_project_layer, _queue_project_layer, _poi_layer, _constraint_layer, _transmission_layer):
                    _layer.add_to(_client_map)
                folium.LayerControl(collapsed=False).add_to(_client_map)

                _map_has_features = bool(_project_coords or _mapped_queue_count or _mapped_poi_count or _mapped_constraint_count or _mapped_line_count)
                if not _map_has_features:
                    st.warning(
                        "No verified candidate-project, queue-project, POI, monitored-facility or transmission geometry coordinates "
                        "were available in the loaded sources. The map is shown for regional context only; "
                        "no locations or transmission routes have been invented."
                    )
                else:
                    st.info(
                        f"Mapped project site: {1 if _project_coords else 0}; "
                        f"queue projects: {_mapped_queue_count:,}; "
                        f"POI / substation records: {_mapped_poi_count:,}; "
                        f"monitored constraints: {_mapped_constraint_count:,}; "
                        f"transmission geometry segments: {_mapped_line_count:,}. "
                        "Facility rows without coordinates remain available in the Excel workbook."
                    )

                st_folium(
                    _client_map,
                    width=None,
                    height=560,
                    key=f"duke_client_deliverables_map_{_duke_code}",
                    returned_objects=[],
                )
                _map_html = _client_map.get_root().render().encode("utf-8")
                st.download_button(
                    "Download interactive POI and constraint map (HTML)",
                    data=_map_html,
                    file_name=f"Sunstripe_SELECT_{_duke_code}_POI_Constraint_Map.html",
                    mime="text/html",
                    use_container_width=True,
                    key=f"duke_download_client_map_{_duke_code}",
                )

        st.caption(
            "Engineering limitation: this module extracts selectable "
            "PDF text and tables. It does not perform OCR on scanned "
            "pages or independently run power-flow, short-circuit or "
            "stability simulations. AI-generated findings must be "
            "checked against the original utility report and "
            "engineering model results."
        )

# ============================================================
# SIGNAL N — NEIGHBORHOOD & COMMUNITY SENTIMENTS
# ============================================================
if selected_signal == "N":
    st.markdown('<div class="section-title">N — Neighborhood & Community Sentiments</div>', unsafe_allow_html=True)
    st.markdown(
        "Review community and permitting evidence that could affect development risk: zoning, permit status, "
        "public hearings, documented objections, local ordinances and environmental-review records."
    )

    _site_for_community = st.session_state.get("site_data")
    if _site_for_community:
        st.markdown("### Current SiteIQ screening indicators")
        st.warning(
            "These inherited SiteIQ fields are preliminary model outputs and are not verified public records or measured community sentiment. "
            "Use source-backed records below for diligence."
        )
        _n1, _n2, _n3, _n4 = st.columns(4)
        _n1.metric("Community indicator", str(_site_for_community.get("community_sentiment", "Not available")))
        _n2.metric("Estimated permit count", str(_site_for_community.get("permits_needed", "Not available")))
        _n3.metric("Species screening", str(_site_for_community.get("species_concerns", "Not available")))
        _n4.metric("Flood-zone label", str(_site_for_community.get("flood_zone", "Not available")))
        _community_flood_source = (_site_for_community.get("provenance") or {}).get("Flood zone")
        if _community_flood_source:
            st.caption(f"Flood-zone source: {_community_flood_source}")

    st.markdown("### Public permits, zoning and community records")
    st.caption("Upload public records or a maintained diligence tracker. Keep the original source and date fields in the file so findings can be traced.")
    community_upload = st.file_uploader(
        "Upload permit / zoning / hearing / community records (CSV or Excel)",
        type=["csv", "xlsx", "xls"],
        key="signal_community_records_upload",
    )
    if community_upload is not None:
        try:
            community_data = _read_signal_table(community_upload)
            if community_data.empty:
                st.warning("The uploaded community / permit file is empty.")
            else:
                _community_status_col = next((c for c in community_data.columns if any(k in column_key(c) for k in ["permitstatus", "hearingstatus", "reviewstatus", "status", "decision"])), None)
                _community_date_col = next((c for c in community_data.columns if any(k in column_key(c) for k in ["date", "datetime", "hearingdate", "filingdate", "updated"])), None)
                _c1, _c2, _c3 = st.columns(3)
                _c1.metric("Uploaded records", f"{len(community_data):,}")
                _c2.metric("Status values", f"{community_data[_community_status_col].nunique(dropna=True):,}" if _community_status_col else "Not identified")
                _c3.metric("Rows with dates", f"{pd.to_datetime(community_data[_community_date_col], errors='coerce').notna().sum():,}" if _community_date_col else "Date column not identified")
                _community_search = st.text_input("Search records", placeholder="Jurisdiction, project, permit, issue or source", key="signal_community_search")
                _community_filtered = community_data.copy()
                if _community_search.strip():
                    _community_match = _community_filtered.astype(str).apply(lambda col: col.str.contains(_community_search.strip(), case=False, na=False, regex=False)).any(axis=1)
                    _community_filtered = _community_filtered[_community_match]
                st.dataframe(_community_filtered, use_container_width=True, hide_index=True, height=400)
                st.download_button("Download filtered community records", data=_community_filtered.to_csv(index=False).encode("utf-8"), file_name="sunstripe_community_records.csv", mime="text/csv", key="signal_community_download")
        except Exception as exc:
            st.error(f"Could not read the community / permit file: {exc}")
    else:
        st.info("No community or permit dataset is loaded. Upload source-backed records to enable record-level review; this panel will not invent sentiment or permitting outcomes.")

    with st.expander("What to include in a development review"):
        st.markdown(
            "Zoning and land-use compatibility; county and state permits; public hearing dates and outcomes; "
            "documented public comments; local ordinances and moratoria; environmental review; permit appeals; "
            "and links to original agency or meeting records. Record the jurisdiction, publication date and source URL for each item."
        )


# ============================================================
# LAND & REAL ESTATE — SITE AND PARCEL INTELLIGENCE (FINAL SIGNAL TAB)
# Native interactive map + coordinate-based assessor/parcel lookup.
# Parcel lookups go through parceled_client.lookup_parcel, which requests
# every field getParcel exposes (not only parcelId and state).
# ============================================================


def _land_data_api_key():
    """Read the current Parceled key, preferring Streamlit deployment secrets.

    PARCELED_API_KEY is preferred; PARCEL_DATA_API_KEY remains supported.
    Secrets take priority over environment variables so a stale environment key
    cannot override the key configured for the deployed app.
    """
    try:
        for name in ("PARCELED_API_KEY", "PARCEL_DATA_API_KEY"):
            key = str(st.secrets.get(name, "")).strip().strip("\"'")
            if key:
                return key
    except Exception:
        pass
    for name in ("PARCELED_API_KEY", "PARCEL_DATA_API_KEY"):
        key = os.getenv(name, "").strip().strip("\"'")
        if key:
            return key
    return ""


def _land_geocode_address(query):
    """Resolve a US address or a 'latitude, longitude' pair."""
    query = str(query or "").strip()
    if not query:
        raise ValueError("Enter a US address or latitude, longitude.")

    coordinate_match = re.fullmatch(
        r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*",
        query,
    )
    if coordinate_match:
        lat = float(coordinate_match.group(1))
        lon = float(coordinate_match.group(2))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("The coordinates are outside the valid latitude/longitude range.")
        return lat, lon, f"Coordinates: {lat:.6f}, {lon:.6f}"

    response = requests.get(
        "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress",
        params={
            "address": query,
            "benchmark": "Public_AR_Current",
            "format": "json",
        },
        headers={"User-Agent": "SunstripeSelect/1.0"},
        timeout=15,
    )
    response.raise_for_status()
    body = response.json()
    matches = body.get("result", {}).get("addressMatches", [])
    if not matches:
        raise ValueError("No matching US address was found. Try a more complete address or enter coordinates.")
    match = matches[0]
    coordinates = match.get("coordinates", {})
    lon = float(coordinates["x"])
    lat = float(coordinates["y"])
    return lat, lon, match.get("matchedAddress", query)


def _land_find_parcel_record(value):
    """Walk a variable API response and find its parcel record, if present."""
    if isinstance(value, list):
        for item in value:
            found = _land_find_parcel_record(item)
            if found is not None:
                return found
        return None
    if not isinstance(value, dict):
        return None

    for key, child in value.items():
        normalized = re.sub(r"[^a-z0-9]", "", str(key).lower())
        if normalized in {"parcel", "parcelrecord", "property", "propertyrecord"}:
            if isinstance(child, dict) and child:
                return child
            if isinstance(child, list) and child:
                first = next((item for item in child if isinstance(item, dict)), None)
                if first is not None:
                    return first

    record_keys = {
        re.sub(r"[^a-z0-9]", "", str(key).lower())
        for key in value
    }
    if record_keys & {
        "parcelid", "apn", "assessorparcelnumber", "owner", "ownername",
        "situsaddress", "address", "landsize", "acreage", "acres",
    }:
        return value

    for child in value.values():
        found = _land_find_parcel_record(child)
        if found is not None:
            return found
    return None


def _land_flatten_fields(value, parent=""):
    """Flatten nested parcel properties for a clean field/value table."""
    flat = {}
    if isinstance(value, dict):
        for key, child in value.items():
            label = f"{parent} · {key}" if parent else str(key)
            if isinstance(child, dict):
                flat.update(_land_flatten_fields(child, label))
            elif isinstance(child, list):
                if child and all(not isinstance(x, (dict, list)) for x in child):
                    flat[label] = ", ".join(str(x) for x in child)
                elif child:
                    flat[label] = f"{len(child)} record(s)"
            elif child is not None and str(child).strip() not in {"", "None", "null"}:
                flat[label] = child
    elif isinstance(value, list):
        for index, child in enumerate(value, start=1):
            flat.update(_land_flatten_fields(child, f"{parent or 'Record'} {index}"))
    return flat


def _land_get_field(record, aliases):
    if not isinstance(record, dict):
        return None
    lookup = {
        re.sub(r"[^a-z0-9]", "", str(key).lower()): value
        for key, value in record.items()
    }
    for alias in aliases:
        key = re.sub(r"[^a-z0-9]", "", alias.lower())
        value = lookup.get(key)
        if value is not None and str(value).strip() not in {"", "None", "null"}:
            return value
    return None


if selected_signal == "L":
    st.markdown(
        '<div class="section-title">L — Land & Real Estate · Site & Parcel Intelligence</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        "Search a US address or coordinates, or click the map. When parcel records "
        "are connected, the selected parcel's available assessor and land information "
        "will load automatically."
    )

    # ------------------------------------------------------------
    # USER-IMPORTED PARCEL MAP (PyDeck + MapLibre basemap)
    # This is a separate upload-driven map so existing lookup/map
    # behavior remains unchanged. GeoJSON geometry stays client-rendered.
    # ------------------------------------------------------------
    st.markdown('<div class="section-title">Interactive Parcel Map</div>', unsafe_allow_html=True)
    st.caption("Upload licensed parcel polygons as GeoJSON to inspect boundaries in your own map. CSV parcel points are not treated as parcel boundaries.")
    parcel_geojson_upload = st.file_uploader(
        "Upload parcel boundaries (GeoJSON)",
        type=["geojson", "json"],
        key="signal_l_parcel_geojson_upload",
        help="Use a GeoJSON FeatureCollection with polygon or multipolygon geometries. Include parcel attributes such as parcel ID, acreage, and assessed value in feature properties.",
    )
    if parcel_geojson_upload is not None:
        try:
            parcel_geojson_data = json.load(parcel_geojson_upload)
            if parcel_geojson_data.get("type") != "FeatureCollection" or not isinstance(parcel_geojson_data.get("features"), list):
                st.error("Please upload a GeoJSON FeatureCollection.")
            elif not parcel_geojson_data["features"]:
                st.warning("The GeoJSON file contains no features.")
            else:
                # Extract coordinate pairs to center the map without requiring GeoPandas.
                _parcel_lons, _parcel_lats = [], []
                def _collect_parcel_coords(value):
                    if isinstance(value, (list, tuple)) and len(value) >= 2 and all(isinstance(v, (int, float)) for v in value[:2]):
                        lon, lat = float(value[0]), float(value[1])
                        if -180 <= lon <= 180 and -90 <= lat <= 90:
                            _parcel_lons.append(lon); _parcel_lats.append(lat)
                    elif isinstance(value, (list, tuple)):
                        for _child in value:
                            _collect_parcel_coords(_child)
                for _feature in parcel_geojson_data["features"]:
                    _geometry = _feature.get("geometry") or {}
                    _collect_parcel_coords(_geometry.get("coordinates", []))
                if not _parcel_lons:
                    st.error("No valid longitude/latitude coordinates were found in the GeoJSON.")
                else:
                    _props = [f.get("properties") or {} for f in parcel_geojson_data["features"]]
                    _prop_names = sorted({str(k) for prop in _props for k in prop.keys()})
                    _id_aliases = {"parcelid", "parcel_id", "apn", "parcelnumber", "parcel_number"}
                    _area_aliases = {"acreage", "acres", "parcel_acres", "area_acres"}
                    _value_aliases = {"assessedvalue", "assessed_value", "landvalue", "land_value", "marketvalue"}
                    def _find_alias(names, aliases):
                        return next((n for n in names if re.sub(r"[^a-z0-9]", "", n.lower()) in {re.sub(r"[^a-z0-9]", "", a) for a in aliases}), None)
                    _id_field = _find_alias(_prop_names, _id_aliases)
                    _area_field = _find_alias(_prop_names, _area_aliases)
                    _value_field = _find_alias(_prop_names, _value_aliases)
                    _filter_cols = st.columns(3)
                    _min_acres = _filter_cols[0].number_input("Minimum acres", min_value=0.0, value=0.0, step=10.0, key="signal_l_min_acres")
                    _max_acres = _filter_cols[1].number_input("Maximum acres (0 = no limit)", min_value=0.0, value=0.0, step=10.0, key="signal_l_max_acres")
                    _max_price_acre = _filter_cols[2].number_input("Max land value per acre ($, 0 = no limit)", min_value=0.0, value=0.0, step=1000.0, key="signal_l_max_price_acre")
                    _filtered_features = []
                    for _feature in parcel_geojson_data["features"]:
                        _p = _feature.get("properties") or {}
                        try:
                            _acres = float(_p.get(_area_field)) if _area_field and _p.get(_area_field) not in (None, "") else None
                        except (TypeError, ValueError): _acres = None
                        try:
                            _value = float(_p.get(_value_field)) if _value_field and _p.get(_value_field) not in (None, "") else None
                        except (TypeError, ValueError): _value = None
                        _price_acre = (_value / _acres) if _value is not None and _acres and _acres > 0 else None
                        if _area_field and _acres is not None and _acres < _min_acres: continue
                        if _area_field and _max_acres > 0 and _acres is not None and _acres > _max_acres: continue
                        if _max_price_acre > 0 and _price_acre is not None and _price_acre > _max_price_acre: continue
                        _filtered_features.append(_feature)
                    _filtered_geojson = {"type": "FeatureCollection", "features": _filtered_features}
                    _view = pdk.ViewState(longitude=sum(_parcel_lons)/len(_parcel_lons), latitude=sum(_parcel_lats)/len(_parcel_lats), zoom=10, min_zoom=2, max_zoom=19, pitch=0)
                    _layers = [pdk.Layer("GeoJsonLayer", data=_filtered_geojson, id="sunstripe-parcel-polygons", stroked=True, filled=True, extruded=False, pickable=True, auto_highlight=True, get_fill_color=[232, 57, 45, 55], get_line_color=[5, 7, 20, 210], line_width_min_pixels=1, get_line_width=1)]
                    _tooltip = {"html": "<b>Parcel:</b> {" + (_id_field or "") + "}<br/><b>Acres:</b> {" + (_area_field or "") + "}<br/><b>Assessed value:</b> {" + (_value_field or "") + "}", "style": {"backgroundColor": "#050714", "color": "white"}} if (_id_field or _area_field or _value_field) else {"text": "Parcel feature"}
                    st.pydeck_chart(pdk.Deck(layers=_layers, initial_view_state=_view, map_style="https://basemaps.cartocdn.com/gl/positron-gl-style/style.json", tooltip=_tooltip), use_container_width=True)
                    st.caption(f"Showing {len(_filtered_features):,} of {len(parcel_geojson_data['features']):,} uploaded parcel features. Filters apply only when matching acreage/value fields exist in the file.")
                    if _filtered_features:
                        _summary_rows = []
                        for _feature in _filtered_features:
                            _p = _feature.get("properties") or {}
                            _row = dict(_p)
                            if _area_field and _value_field:
                                try:
                                    _a, _v = float(_p.get(_area_field)), float(_p.get(_value_field))
                                    _row["Calculated value per acre ($/acre)"] = round(_v/_a, 2) if _a > 0 else None
                                except (TypeError, ValueError): pass
                            _summary_rows.append(_row)
                        if _summary_rows:
                            st.dataframe(pd.DataFrame(_summary_rows), use_container_width=True, hide_index=True)
                            st.download_button("Download filtered parcel attributes (CSV)", data=pd.DataFrame(_summary_rows).to_csv(index=False).encode("utf-8"), file_name="sunstripe_select_filtered_parcels.csv", mime="text/csv", key="signal_l_download_filtered_parcels")
        except Exception as _parcel_upload_error:
            st.error(f"Could not read the parcel GeoJSON: {_parcel_upload_error}")


    # Use a deployment secret/environment variable for production; the session
    # input is available for quick testing without putting credentials in source code.
    configured_api_key = _land_data_api_key()
    with st.expander(
        "Parcel data connection",
        expanded=not bool(configured_api_key or st.session_state.get("land_parcel_api_key", "")),
    ):
        st.caption(
            "A parcel-data access key is required for real parcel identifiers and "
            "assessor records. The key is used server-side for this session. For a "
            "deployment-wide setup, set PARCELED_API_KEY in Streamlit secrets (PARCEL_DATA_API_KEY is also supported)."
        )
        session_api_key = st.text_input(
            "Parcel data access key",
            type="password",
            key="land_parcel_api_key",
            help="The key is not written into app.py. Configure Streamlit secrets for persistent deployment use.",
        )
        st.markdown(
            '[Parceled API documentation](https://parceled.ai/.well-known/openapi.yaml)'
        )
    parcel_api_key = configured_api_key or st.session_state.get("land_parcel_api_key", "").strip()

    if not parcel_api_key:
        st.info(
            "The interactive map is ready to use. Add the parcel data access key above "
            "to enable one-click property and assessor-record lookup. Without a data "
            "connection, this app cannot reliably show actual parcel ownership, sales, or values."
        )

    with st.form("land_parcel_address_form", clear_on_submit=False):
        address_col, search_col = st.columns([5, 1])
        with address_col:
            land_search_query = st.text_input(
                "Find a site",
                placeholder="Enter a US address or coordinates, e.g. 39.7392, -104.9903",
                key="land_parcel_search_query",
            )
        with search_col:
            st.markdown("<div style='height:27px'></div>", unsafe_allow_html=True)
            land_search_submitted = st.form_submit_button(
                "Find site", type="primary", use_container_width=True
            )

    if "land_selected_lat" not in st.session_state:
        st.session_state.land_selected_lat = None
    if "land_selected_lon" not in st.session_state:
        st.session_state.land_selected_lon = None
    if "land_selected_label" not in st.session_state:
        st.session_state.land_selected_label = ""
    if "land_lookup_result" not in st.session_state:
        st.session_state.land_lookup_result = None
    if "land_lookup_key" not in st.session_state:
        st.session_state.land_lookup_key = None
    if "land_map_click_processed" not in st.session_state:
        st.session_state.land_map_click_processed = None

    if land_search_submitted:
        try:
            found_lat, found_lon, found_label = _land_geocode_address(land_search_query)
            st.session_state.land_selected_lat = found_lat
            st.session_state.land_selected_lon = found_lon
            st.session_state.land_selected_label = found_label
            st.session_state.land_lookup_result = None
            st.session_state.land_lookup_key = None
        except Exception as exc:
            st.error(str(exc))

    has_selected_location = (
        st.session_state.land_selected_lat is not None
        and st.session_state.land_selected_lon is not None
    )
    if has_selected_location:
        map_center = [st.session_state.land_selected_lat, st.session_state.land_selected_lon]
        map_zoom = 15
    else:
        map_center = [40.8, -90.5]
        map_zoom = 4

    parcel_map = folium.Map(
        location=map_center,
        zoom_start=map_zoom,
        tiles=None,
        control_scale=True,
        prefer_canvas=True,
    )
    folium.TileLayer(
        tiles="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        attr="© OpenStreetMap contributors",
        name="Street map",
        show=True,
    ).add_to(parcel_map)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri World Imagery",
        name="Satellite imagery",
        show=False,
    ).add_to(parcel_map)
    # Nationwide parcel-outline tiles render at detailed map zoom levels. They
    # display parcel geometry but do not expose private assessor attributes.
    folium.TileLayer(
        tiles=(
            "https://tiles.arcgis.com/tiles/KzeiCaQsMoeCfoCq/arcgis/rest/services/"
            "Regrid_Nationwide_Parcel_Boundaries_v1/MapServer/tile/{z}/{y}/{x}"
        ),
        attr="Parcel boundaries © Regrid; hosted by Esri",
        name="US parcel boundaries",
        overlay=True,
        control=True,
        show=True,
        min_zoom=15,
        max_zoom=17,
    ).add_to(parcel_map)
    MousePosition(
        position="bottomleft",
        separator=" | ",
        prefix="Coordinates:",
        num_digits=5,
    ).add_to(parcel_map)
    if has_selected_location:
        folium.Marker(
            [st.session_state.land_selected_lat, st.session_state.land_selected_lon],
            tooltip="Selected site",
            popup=st.session_state.land_selected_label or "Selected site",
            icon=folium.Icon(color="red", icon="map-marker", prefix="fa"),
        ).add_to(parcel_map)
    folium.LayerControl(collapsed=True).add_to(parcel_map)

    map_result = st_folium(
        parcel_map,
        width=None,
        height=600,
        key="sunstripe_land_parcel_map",
        returned_objects=["last_clicked"],
    )
    st.caption(
        "The nationwide parcel-outline layer becomes visible when zoomed in to "
        "parcel scale (zoom 15–17). Click a location to select it and load available "
        "property records below when the parcel-data connection is configured."
    )

    if map_result and map_result.get("last_clicked"):
        click_lat = float(map_result["last_clicked"]["lat"])
        click_lon = float(map_result["last_clicked"]["lng"])
        click_key = f"{click_lat:.6f},{click_lon:.6f}"
        if click_key != st.session_state.land_map_click_processed:
            st.session_state.land_map_click_processed = click_key
            st.session_state.land_selected_lat = click_lat
            st.session_state.land_selected_lon = click_lon
            st.session_state.land_selected_label = f"Selected map point: {click_lat:.6f}, {click_lon:.6f}"
            st.session_state.land_lookup_result = None
            st.session_state.land_lookup_key = None
            st.rerun()

    # A location is queried exactly once per selected coordinate when a key is available.
    if (
        parcel_api_key
        and st.session_state.land_selected_lat is not None
        and st.session_state.land_selected_lon is not None
    ):
        selected_lat = float(st.session_state.land_selected_lat)
        selected_lon = float(st.session_state.land_selected_lon)
        key_fingerprint = hashlib.sha256(parcel_api_key.encode("utf-8")).hexdigest()[:12]
        selected_key = f"{selected_lat:.6f},{selected_lon:.6f}:{key_fingerprint}"
        if selected_key != st.session_state.land_lookup_key:
            with st.spinner("Looking up parcel and assessor records…"):
                try:
                    result = lookup_parcel(selected_lat, selected_lon, parcel_api_key)
                    st.session_state.land_lookup_result = {"ok": True, "data": result}
                    st.session_state.land_lookup_key = selected_key
                except Exception as exc:
                    st.session_state.land_lookup_result = {"ok": False, "error": str(exc)}
                    st.session_state.land_lookup_key = selected_key

    if st.session_state.land_selected_lat is not None:
        st.markdown(
            '<div class="section-title">Selected site</div>',
            unsafe_allow_html=True,
        )
        selected_lat_for_context = float(st.session_state.land_selected_lat)
        selected_lon_for_context = float(st.session_state.land_selected_lon)
        st.caption(
            f"{st.session_state.land_selected_label or 'Selected location'} · "
            f"{selected_lat_for_context:.6f}, {selected_lon_for_context:.6f}"
        )
        try:
            site_county, site_state, site_address = reverse_geocode(
                round(selected_lat_for_context, 5), round(selected_lon_for_context, 5)
            )
            site_context_cols = st.columns(3)
            site_context_cols[0].metric(
                "County", site_county if site_county and site_county != "Unknown" else "Not available"
            )
            site_context_cols[1].metric(
                "State", site_state if site_state and site_state != "Unknown" else "Not available"
            )
            site_context_cols[2].metric("Coordinates", f"{selected_lat_for_context:.4f}, {selected_lon_for_context:.4f}")
            if site_address:
                st.caption(f"Mapped location: {site_address}")
        except Exception:
            pass

        lookup_result = st.session_state.land_lookup_result
        if not parcel_api_key:
            st.info("Add the parcel data access key above to retrieve the selected parcel's actual property records.")
        elif lookup_result and not lookup_result.get("ok"):
            st.error(lookup_result.get("error", "Parcel lookup failed."))
        elif lookup_result and lookup_result.get("ok"):
            payload = lookup_result.get("data")
            if isinstance(payload, dict) and payload.get("_sunstripe_note"):
                st.info(payload["_sunstripe_note"])
            # GraphQL returns parcel and assessor records as siblings. Combine them
            # for display while retaining the original response in the JSON expander.
            response_data = payload.get("data", {}) if isinstance(payload, dict) else {}
            get_parcel = response_data.get("getParcel", {}) if isinstance(response_data, dict) else {}
            parcel_record = get_parcel.get("parcel") if isinstance(get_parcel, dict) else None
            tax_assessor_record = get_parcel.get("taxAssessor") if isinstance(get_parcel, dict) else None
            if isinstance(parcel_record, dict) and isinstance(tax_assessor_record, dict):
                parcel_record = {**parcel_record, "taxAssessor": tax_assessor_record}
            if not isinstance(parcel_record, dict) or not parcel_record:
                parcel_record = _land_find_parcel_record(payload)
            if parcel_record:
                address_value = _land_get_field(
                    parcel_record,
                    ["address", "situsAddress", "propertyAddress", "siteAddress", "streetAddress"],
                )
                parcel_id = _land_get_field(
                    parcel_record,
                    ["parcelId", "parcel_id", "apn", "APN", "parcelNumber", "assessorParcelNumber", "parcelNumberFormatted"],
                )
                acreage = _land_get_field(
                    parcel_record,
                    ["acres", "acreage", "landAcres", "lotAcres", "landSizeAcres", "sizeAcres", "landSize"],
                )
                owner = _land_get_field(
                    parcel_record,
                    ["owner", "ownerName", "owner_name", "propertyOwner", "primaryOwner"],
                )
                sale_price = _land_get_field(
                    parcel_record,
                    ["lastSalePrice", "salePrice", "last_sale_price", "lastSaleAmount", "sale_amount"],
                )
                sale_date = _land_get_field(
                    parcel_record,
                    ["lastSaleDate", "saleDate", "last_sale_date", "recordedSaleDate"],
                )
                county = _land_get_field(parcel_record, ["county", "countyName"])
                state = _land_get_field(parcel_record, ["state", "stateName", "stateCode"])

                metric_cols = st.columns(3)
                metric_cols[0].metric("Property address", str(address_value or "Not reported"))
                metric_cols[1].metric("Parcel / APN", str(parcel_id or "Not reported"))
                metric_cols[2].metric("Land area", str(acreage or "Not reported"))

                detail_rows = []
                preferred = [
                    ("Owner", owner),
                    ("County", county),
                    ("State", state),
                    ("Last sale date", sale_date),
                    ("Last sale price", sale_price),
                ]
                for label, value in preferred:
                    if value is not None and str(value).strip():
                        detail_rows.append({"Property field": label, "Available record": value})

                flat_fields = _land_flatten_fields(parcel_record)
                preferred_alias_norms = {
                    "owner", "county", "state", "lastsaledate", "saleprice",
                    "lastsaleprice", "address", "situsaddress", "parcelid", "apn",
                    "acres", "acreage", "landsize", "landsizeacres",
                }
                for field, value in flat_fields.items():
                    normalized_field = re.sub(r"[^a-z0-9]", "", field.lower())
                    if normalized_field not in preferred_alias_norms:
                        detail_rows.append({"Property field": field, "Available record": value})

                if county or state:
                    st.caption("Jurisdiction: " + ", ".join(str(v) for v in [county, state] if v))
                if detail_rows:
                    st.dataframe(
                        pd.DataFrame(detail_rows),
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.info("A parcel record was returned, but it did not include additional displayable fields.")
                with st.expander("View complete parcel record"):
                    st.json(payload)
            else:
                st.warning(
                    "No parcel record was returned for this point. Move the marker to the parcel interior or try a nearby coordinate."
                )
                with st.expander("View lookup response"):
                    st.json(payload)

    st.caption(
        "Property data is sourced from assessor/recorder records where available. "
        "Coverage and field availability vary by jurisdiction; missing fields are not inferred."
    )


# ============================================================
# FOOTER
# ============================================================

st.divider()

st.markdown("""
<div class="footer">
SUNSTRIPE LOCATION INTELLIGENCE · SOLAR / STORAGE / WIND
</div>
""", unsafe_allow_html=True)
