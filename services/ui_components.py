"""
Diaas Leave Management - Modern UI & Interactive Design System
Provides centralized CSS injection, custom branded component renderers,
Microsoft Entra ID (Azure AD) SSO components, and executive SaaS styling.
"""

import base64
import textwrap
from pathlib import Path
from typing import Optional, List, Dict, Any
import streamlit as st
from config import BASE_DIR

ASSETS_DIR = BASE_DIR / "assets"

# Cache base64 logos for instant zero-latency loading
_LOGO_CACHE = {}


def render_html(html: str):
    """Safely render HTML in Streamlit using native st.html when available, stripping leading indentation to prevent markdown code block triggers."""
    clean_lines = [line.strip() for line in html.strip().splitlines() if line.strip()]
    clean_html = "\n".join(clean_lines)
    if hasattr(st, "html"):
        st.html(clean_html)
    else:
        st.markdown(clean_html, unsafe_allow_html=True)


def get_logo_base64(variant: str = "dark") -> str:
    """Retrieve base64 encoded Diaas logo."""
    if variant in _LOGO_CACHE:
        return _LOGO_CACHE[variant]

    filename = "diaas_logo_dark.png" if variant == "dark" else "diaas_logo_white.png"
    logo_path = ASSETS_DIR / filename
    if not logo_path.exists():
        logo_path = ASSETS_DIR / "diaas_logo.png"

    if logo_path.exists():
        with open(logo_path, "rb") as f:
            encoded = base64.b64encode(f.read()).decode("utf-8")
            _LOGO_CACHE[variant] = encoded
            return encoded
    return ""


def inject_custom_css():
    """Inject ultra-modern, executive CSS design system into Streamlit."""
    css = """
<style>
/* Google Fonts */
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap');

html, body, [class*="css"], .stApp {
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
    color: #0F172A;
    background-color: #F8FAFC !important;
    -webkit-font-smoothing: antialiased;
}

/* Streamlit Main Container Spacing */
.block-container {
    padding-top: 2.25rem !important;
    padding-bottom: 3.5rem !important;
    max-width: 1400px !important;
    position: relative !important;
}

/* Header cleanup: pass through pointer events so transparent header never intercepts content clicks,
   while keeping sidebar expand/collapse and toolbar buttons fully interactive and on top */
header[data-testid="stHeader"] {
    background: transparent !important;
    pointer-events: none !important;
    z-index: 1000 !important;
}

header[data-testid="stHeader"] button,
header[data-testid="stHeader"] a,
header[data-testid="stHeader"] [data-testid="stToolbar"],
header[data-testid="stHeader"] [data-testid="stExpandSidebarButton"],
[data-testid="stExpandSidebarButton"],
button[data-testid="stExpandSidebarButton"],
button[aria-label="Expand sidebar"],
[data-testid="stSidebarCollapseButton"],
button[data-testid="stSidebarCollapseButton"],
button[aria-label="Collapse sidebar"] {
    pointer-events: auto !important;
    cursor: pointer !important;
    z-index: 10001 !important;
    position: relative !important;
}

/* Sleek Sidebar Styling */
section[data-testid="stSidebar"] {
    background: #FFFFFF !important;
    border-right: 1px solid #E2E8F0 !important;
    box-shadow: 2px 0 16px rgba(15, 23, 42, 0.03) !important;
}

section[data-testid="stSidebar"] .block-container {
    padding-top: 1.2rem !important;
    padding-left: 1rem !important;
    padding-right: 1rem !important;
}

/* Hide radio circle & bullet in ALL Streamlit / BaseWeb versions */
div[data-testid="stRadio"] > label {
    font-size: 0.72rem !important;
    font-weight: 700 !important;
    letter-spacing: 0.08em !important;
    text-transform: uppercase !important;
    color: #94A3B8 !important;
    margin-bottom: 0.5rem !important;
}

/* Ensure radio containers fill full 100% constant width of sidebar */
section[data-testid="stSidebar"] div[data-testid="stRadio"],
section[data-testid="stSidebar"] div[data-testid="stRadio"] > div,
section[data-testid="stSidebar"] div[role="radiogroup"] {
    width: 100% !important;
    max-width: 100% !important;
    display: flex !important;
    flex-direction: column !important;
    align-items: stretch !important;
    gap: 0.3rem !important;
    box-sizing: border-box !important;
}

/* Constant width & height for every sidebar nav item (selected & unselected) */
section[data-testid="stSidebar"] div[role="radiogroup"] label,
section[data-testid="stSidebar"] label[data-baseweb="radio"],
[data-testid="stSidebar"] div[role="radiogroup"] label,
[data-testid="stSidebar"] label[data-baseweb="radio"] {
    position: relative !important;
    background: transparent !important;
    border-radius: 10px !important;
    height: 42px !important;
    min-height: 42px !important;
    max-height: 42px !important;
    width: 100% !important;
    min-width: 100% !important;
    max-width: 100% !important;
    align-self: stretch !important;
    flex: 1 1 100% !important;
    padding: 0 0.85rem !important;
    margin: 0 !important;
    cursor: pointer !important;
    pointer-events: auto !important;
    transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1) !important;
    display: flex !important;
    align-items: center !important;
    border: 1px solid transparent !important;
    box-sizing: border-box !important;
    overflow: hidden !important;
}

/* Hide radio circle bullet visual elements in sidebar */
section[data-testid="stSidebar"] div[data-testid="stRadio"] div[role="radiogroup"] label div:first-child:not([data-testid="stMarkdownContainer"]),
section[data-testid="stSidebar"] div[data-testid="stRadio"] label[data-baseweb="radio"] div:first-child:not([data-testid="stMarkdownContainer"]),
section[data-testid="stSidebar"] div[data-testid="stRadio"] [data-baseweb="radio"] div[aria-hidden="true"],
section[data-testid="stSidebar"] div[data-testid="stRadio"] span[data-baseweb="radio"] {
    display: none !important;
    width: 0 !important;
    height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
}

/* Keep input in DOM and rendered for W3C/React change events, but visually hidden */
section[data-testid="stSidebar"] div[data-testid="stRadio"] input[type="radio"] {
    position: absolute !important;
    opacity: 0 !important;
    width: 1px !important;
    height: 1px !important;
    margin: -1px !important;
    clip: rect(0,0,0,0) !important;
    pointer-events: none !important;
}

/* Nav Item Typography Container */
section[data-testid="stSidebar"] div[role="radiogroup"] label div[data-testid="stMarkdownContainer"],
section[data-testid="stSidebar"] label[data-baseweb="radio"] div[data-testid="stMarkdownContainer"] {
    width: 100% !important;
    display: flex !important;
    align-items: center !important;
    height: 100% !important;
    min-height: 100% !important;
    max-height: 100% !important;
    margin: 0 !important;
    padding: 0 !important;
    overflow: hidden !important;
    box-sizing: border-box !important;
    pointer-events: none !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label div[data-testid="stMarkdownContainer"] p,
section[data-testid="stSidebar"] label[data-baseweb="radio"] div[data-testid="stMarkdownContainer"] p {
    font-size: 0.88rem !important;
    font-weight: 500 !important;
    color: #475569 !important;
    margin: 0 !important;
    padding: 0 !important;
    line-height: 1 !important;
    white-space: nowrap !important;
    overflow: hidden !important;
    text-overflow: ellipsis !important;
    transition: color 0.15s ease !important;
    pointer-events: none !important;
}

/* Nav Item Hover State (No height jumping, constant full width) */
section[data-testid="stSidebar"] div[role="radiogroup"] label:not(:has(input:checked)):hover,
section[data-testid="stSidebar"] label[data-baseweb="radio"]:not(:has(input:checked)):hover {
    background: #F1F5F9 !important;
    border-color: #E2E8F0 !important;
    height: 42px !important;
    min-height: 42px !important;
    max-height: 42px !important;
    width: 100% !important;
    min-width: 100% !important;
    max-width: 100% !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label:hover div[data-testid="stMarkdownContainer"] p {
    color: #0F172A !important;
    font-weight: 600 !important;
}

/* Nav Item Active / Selected State: Constant 100% Width & Constant 42px Height */
section[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked),
section[data-testid="stSidebar"] div[role="radiogroup"] label[data-checked="true"],
section[data-testid="stSidebar"] label[data-baseweb="radio"]:has(input:checked) {
    background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 100%) !important;
    box-shadow: 0 4px 14px rgba(15, 23, 42, 0.18) !important;
    border: 1px solid #1E3A8A !important;
    height: 42px !important;
    min-height: 42px !important;
    max-height: 42px !important;
    width: 100% !important;
    min-width: 100% !important;
    max-width: 100% !important;
    box-sizing: border-box !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) div[data-testid="stMarkdownContainer"] p,
section[data-testid="stSidebar"] div[role="radiogroup"] label[data-checked="true"] div[data-testid="stMarkdownContainer"] p,
section[data-testid="stSidebar"] label[data-baseweb="radio"]:has(input:checked) div[data-testid="stMarkdownContainer"] p {
    color: #FFFFFF !important;
    font-weight: 700 !important;
}

/* Modern High-Elevation KPI Cards */
.diaas-kpi-card {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
    padding: 1.15rem 1.25rem;
    position: relative;
    overflow: hidden;
    transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04), 0 6px 16px rgba(15, 23, 42, 0.02);
    margin-bottom: 0.5rem;
}

.diaas-kpi-card:hover {
    transform: translateY(-3px);
    box-shadow: 0 12px 24px -4px rgba(15, 23, 42, 0.08), 0 4px 8px -2px rgba(15, 23, 42, 0.03);
    border-color: #CBD5E1;
}

.diaas-kpi-card::before {
    content: '';
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    height: 4px;
    background: linear-gradient(90deg, #0F172A, #2563EB);
    border-radius: 14px 14px 0 0;
}

.diaas-kpi-card.kpi-orange::before {
    background: linear-gradient(90deg, #F97316, #EA580C);
}
.diaas-kpi-card.kpi-blue::before {
    background: linear-gradient(90deg, #2563EB, #38BDF8);
}
.diaas-kpi-card.kpi-green::before {
    background: linear-gradient(90deg, #10B981, #059669);
}
.diaas-kpi-card.kpi-purple::before {
    background: linear-gradient(90deg, #7C3AED, #A78BFA);
}
.diaas-kpi-card.kpi-rose::before {
    background: linear-gradient(90deg, #E11D48, #FB7185);
}

.diaas-kpi-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 0.45rem;
}

.diaas-kpi-title {
    font-size: 0.74rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #64748B;
}

.diaas-kpi-icon {
    width: 34px;
    height: 34px;
    border-radius: 8px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1.1rem;
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
}

.diaas-kpi-val {
    font-size: 1.85rem;
    font-weight: 800;
    color: #0F172A;
    line-height: 1.15;
    margin-bottom: 0.3rem;
    letter-spacing: -0.02em;
}

.diaas-kpi-sub {
    font-size: 0.78rem;
    color: #64748B;
    display: flex;
    align-items: center;
    gap: 0.35rem;
}

/* Badges */
.diaas-badge {
    display: inline-flex;
    align-items: center;
    padding: 0.22rem 0.6rem;
    border-radius: 9999px;
    font-size: 0.72rem;
    font-weight: 700;
    line-height: 1;
    letter-spacing: 0.03em;
}

.badge-approved { background-color: #DCFCE7; color: #15803D; border: 1px solid #BBF7D0; }
.badge-pending { background-color: #FEF3C7; color: #B45309; border: 1px solid #FDE68A; }
.badge-rejected { background-color: #FEE2E2; color: #B91C1C; border: 1px solid #FECACA; }
.badge-cancel { background-color: #F1F5F9; color: #475569; border: 1px solid #E2E8F0; }
.badge-role-admin { background-color: #FEE2E2; color: #991B1B; border: 1px solid #FECACA; }
.badge-role-mgr { background-color: #DBEAFE; color: #1E40AF; border: 1px solid #BFDBFE; }
.badge-role-emp { background-color: #DCFCE7; color: #166534; border: 1px solid #BBF7D0; }
.badge-entra { background-color: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; }

/* Modern Card Containers */
.diaas-panel {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 16px;
    padding: 1.5rem;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.03);
    margin-bottom: 1.25rem;
}

/* Microsoft Entra SSO Button */
.diaas-btn-entra {
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    gap: 12px !important;
    background: #FFFFFF !important;
    color: #0F172A !important;
    border: 1.5px solid #CBD5E1 !important;
    border-radius: 12px !important;
    padding: 0.75rem 1.25rem !important;
    font-size: 0.96rem !important;
    font-weight: 600 !important;
    cursor: pointer !important;
    transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1) !important;
    box-shadow: 0 2px 4px rgba(15, 23, 42, 0.05) !important;
    text-decoration: none !important;
    width: 100% !important;
    box-sizing: border-box !important;
}

.diaas-btn-entra:hover {
    background: #F8FAFC !important;
    border-color: #0078D4 !important;
    box-shadow: 0 6px 16px rgba(0, 120, 212, 0.15) !important;
    transform: translateY(-1px) !important;
    color: #0078D4 !important;
}

/* SSO Divider */
.diaas-divider-text {
    display: flex;
    align-items: center;
    text-align: center;
    margin: 1.35rem 0;
    color: #94A3B8;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
}

.diaas-divider-text::before, .diaas-divider-text::after {
    content: '';
    flex: 1;
    border-bottom: 1px solid #E2E8F0;
}

.diaas-divider-text::before {
    margin-right: 0.85em;
}

.diaas-divider-text::after {
    margin-left: 0.85em;
}

/* Modern Form Controls */
.stTextInput input, .stSelectbox [data-baseweb="select"], .stDateInput input, .stNumberInput input {
    border-radius: 10px !important;
    border: 1px solid #CBD5E1 !important;
    transition: all 0.2s ease !important;
    font-size: 0.92rem !important;
}

.stTextInput input:focus, .stDateInput input:focus, .stNumberInput input:focus {
    border-color: #2563EB !important;
    box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.15) !important;
}

/* Buttons */
.stButton button[kind="primary"] {
    background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 100%) !important;
    color: #FFFFFF !important;
    border: none !important;
    border-radius: 10px !important;
    padding: 0.58rem 1.4rem !important;
    font-weight: 600 !important;
    letter-spacing: 0.01em !important;
    box-shadow: 0 4px 12px rgba(15, 23, 42, 0.15) !important;
    transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1) !important;
}

.stButton button[kind="primary"]:hover {
    transform: translateY(-2px) !important;
    box-shadow: 0 6px 18px rgba(15, 23, 42, 0.22) !important;
    background: linear-gradient(135deg, #1E293B 0%, #2563EB 100%) !important;
}

.stButton button[kind="secondary"] {
    border-radius: 10px !important;
    border: 1px solid #CBD5E1 !important;
    background: #FFFFFF !important;
    color: #334155 !important;
    font-weight: 500 !important;
    transition: all 0.2s ease !important;
}

.stButton button[kind="secondary"]:hover {
    border-color: #0F172A !important;
    background: #F8FAFC !important;
    color: #0F172A !important;
    transform: translateY(-1px) !important;
}

/* Tabs Styling */
.stTabs [data-baseweb="tab-list"] {
    gap: 0.4rem;
    background: #F1F5F9;
    padding: 0.35rem;
    border-radius: 14px;
    border-bottom: none;
}

.stTabs [data-baseweb="tab"] {
    border-radius: 10px;
    padding: 0.5rem 1.15rem;
    font-weight: 600;
    font-size: 0.88rem;
    color: #475569;
    border: none !important;
    background: transparent;
    transition: all 0.2s ease;
}

.stTabs [aria-selected="true"] {
    background: #FFFFFF !important;
    color: #0F172A !important;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.08);
}

/* Dataframe Table Container */
[data-testid="stDataFrame"] {
    border-radius: 14px;
    overflow: hidden;
    border: 1px solid #E2E8F0;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.02);
}

/* Modern Popover Trigger Base Buttons */
div[data-testid="stPopover"] button,
button[data-testid="stPopoverButton"],
div[data-testid="stPopover"] div[data-testid="stPopoverButton"] {
    border-radius: 10px !important;
    font-weight: 600 !important;
    font-size: 0.86rem !important;
    border: 1px solid #CBD5E1 !important;
    background: #FFFFFF !important;
    color: #1E293B !important;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05) !important;
    transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1) !important;
    padding: 0.45rem 0.85rem !important;
    pointer-events: auto !important;
    cursor: pointer !important;
    position: relative !important;
    z-index: 20 !important;
}

div[data-testid="stPopover"] button:hover,
button[data-testid="stPopoverButton"]:hover {
    border-color: #2563EB !important;
    background: #F8FAFC !important;
    color: #2563EB !important;
    box-shadow: 0 3px 8px rgba(37, 99, 235, 0.12) !important;
    transform: translateY(-1px) !important;
}

/* Popover Floating Body Card Styling */
div[data-testid="stPopoverBody"],
div[data-testid="stPopoverContent"] {
    border-radius: 14px !important;
    border: 1px solid #E2E8F0 !important;
    box-shadow: 0 12px 32px rgba(15, 23, 42, 0.15), 0 2px 6px rgba(15, 23, 42, 0.06) !important;
    background: #FFFFFF !important;
    padding: 1rem !important;
    z-index: 9999 !important;
}

/* Markers: zero-out height so they don't shift columns */
.diaas-notif-col,
.diaas-profile-col,
.notif-popover-marker,
.profile-popover-marker {
    display: none !important;
    width: 0 !important;
    height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
}

/* -------------------------------------------------------------
   Notification Popover Button: Sleek Pill Style
   ------------------------------------------------------------- */
div[data-testid="stColumn"]:has(.diaas-notif-col) div[data-testid="stPopover"] button,
.stColumn:has(.diaas-notif-col) div[data-testid="stPopover"] button,
div[data-testid="stColumn"]:has(.notif-popover-marker) div[data-testid="stPopover"] button,
.stColumn:has(.notif-popover-marker) div[data-testid="stPopover"] button {
    border-radius: 9999px !important;
    background: #EFF6FF !important;
    color: #1D4ED8 !important;
    border: 1.5px solid #93C5FD !important;
    font-weight: 700 !important;
    font-size: 0.86rem !important;
    padding: 0 0.95rem !important;
    height: 38px !important;
    min-height: 38px !important;
    max-height: 38px !important;
    width: auto !important;
    min-width: 65px !important;
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    box-shadow: 0 1px 3px rgba(37, 99, 235, 0.12) !important;
    white-space: nowrap !important;
    cursor: pointer !important;
}

div[data-testid="stColumn"]:has(.diaas-notif-col) div[data-testid="stPopover"] button *,
.stColumn:has(.diaas-notif-col) div[data-testid="stPopover"] button * {
    color: #1D4ED8 !important;
    font-weight: 700 !important;
    font-size: 0.86rem !important;
}

div[data-testid="stColumn"]:has(.diaas-notif-col) div[data-testid="stPopover"] button:hover,
.stColumn:has(.diaas-notif-col) div[data-testid="stPopover"] button:hover {
    border-color: #2563EB !important;
    background: #DBEAFE !important;
    transform: translateY(-1px) !important;
    box-shadow: 0 3px 10px rgba(37, 99, 235, 0.2) !important;
}

/* Hide ONLY SVG chevron on notification button */
div[data-testid="stColumn"]:has(.diaas-notif-col) div[data-testid="stPopover"] button svg,
.stColumn:has(.diaas-notif-col) div[data-testid="stPopover"] button svg,
div[data-testid="stColumn"]:has(.notif-popover-marker) div[data-testid="stPopover"] button svg,
.stColumn:has(.notif-popover-marker) div[data-testid="stPopover"] button svg {
    display: none !important;
}

/* -------------------------------------------------------------
   Profile Popover Button: True 40px Circular Avatar Icon
   ------------------------------------------------------------- */
div[data-testid="stColumn"]:has(.diaas-profile-col) div[data-testid="stPopover"] button,
.stColumn:has(.diaas-profile-col) div[data-testid="stPopover"] button,
div[data-testid="stColumn"]:has(.profile-popover-marker) div[data-testid="stPopover"] button,
.stColumn:has(.profile-popover-marker) div[data-testid="stPopover"] button {
    width: 40px !important;
    height: 40px !important;
    min-width: 40px !important;
    max-width: 40px !important;
    min-height: 40px !important;
    max-height: 40px !important;
    border-radius: 50% !important;
    background: linear-gradient(135deg, #1E3A8A 0%, #2563EB 55%, #3B82F6 100%) !important;
    color: #FFFFFF !important;
    font-weight: 800 !important;
    font-size: 0.92rem !important;
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    text-align: center !important;
    padding: 0 !important;
    margin: 0 auto !important;
    border: 2px solid #FFFFFF !important;
    box-shadow: 0 2px 10px rgba(37, 99, 235, 0.35) !important;
    transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1) !important;
    cursor: pointer !important;
}

div[data-testid="stColumn"]:has(.diaas-profile-col) div[data-testid="stPopover"] button *,
.stColumn:has(.diaas-profile-col) div[data-testid="stPopover"] button * {
    color: #FFFFFF !important;
    font-weight: 800 !important;
    font-size: 0.92rem !important;
    line-height: 1 !important;
}

div[data-testid="stColumn"]:has(.diaas-profile-col) div[data-testid="stPopover"] button:hover,
.stColumn:has(.diaas-profile-col) div[data-testid="stPopover"] button:hover {
    transform: scale(1.08) !important;
    border-color: #BFDBFE !important;
    box-shadow: 0 4px 16px rgba(37, 99, 235, 0.5), 0 0 0 2px #60A5FA !important;
}

/* Hide ONLY SVG chevron on profile button */
div[data-testid="stColumn"]:has(.diaas-profile-col) div[data-testid="stPopover"] button svg,
.stColumn:has(.diaas-profile-col) div[data-testid="stPopover"] button svg,
div[data-testid="stColumn"]:has(.profile-popover-marker) div[data-testid="stPopover"] button svg,
.stColumn:has(.profile-popover-marker) div[data-testid="stPopover"] button svg {
    display: none !important;
}

/* Align buttons cleanly in top navigation */
div[data-testid="stColumn"]:has(.diaas-notif-col),
.stColumn:has(.diaas-notif-col),
div[data-testid="stColumn"]:has(.diaas-profile-col),
.stColumn:has(.diaas-profile-col) {
    display: flex !important;
    align-items: center !important;
    justify-content: flex-end !important;
}
</style>
"""
    if hasattr(st, "html"):
        st.html(css)
    else:
        st.markdown(css, unsafe_allow_html=True)


def render_logo(variant: str = "dark", width: int = 160, align: str = "center"):
    """Render the official Diaas logo using cached base64 representation."""
    b64 = get_logo_base64(variant)
    if b64:
        align_css = "text-align: center;" if align == "center" else ("text-align: left;" if align == "left" else "text-align: right;")
        render_html(f"""
<div style="{align_css} margin-bottom: 0.75rem;">
<img src="data:image/png;base64,{b64}" width="{width}" style="max-width: 100%; height: auto;" alt="Diaas Logo" />
</div>
""")
    else:
        st.image(str(ASSETS_DIR / "diaas_logo.png"), width=width)


def render_microsoft_svg_icon(size: int = 20) -> str:
    """Return inline SVG representation of official Microsoft 4-square logo."""
    return f"""<svg width="{size}" height="{size}" viewBox="0 0 21 21" style="vertical-align: middle; display: inline-block;"><rect x="1" y="1" width="9" height="9" fill="#F25022"/><rect x="11" y="1" width="9" height="9" fill="#7FBA00"/><rect x="1" y="11" width="9" height="9" fill="#00A4EF"/><rect x="11" y="11" width="9" height="9" fill="#FFB900"/></svg>"""


def render_sso_divider(text: str = "OR SIGN IN WITH PASSWORD"):
    """Render professional divider between SSO and password sign-in."""
    render_html(f"""<div class="diaas-divider-text">{text}</div>""")


def render_microsoft_sso_button(auth_url: str, button_label: str = "Sign in with Microsoft Entra ID"):
    """Render standard Microsoft Entra ID OIDC SSO button with official styling."""
    ms_icon = render_microsoft_svg_icon(20)
    render_html(f"""
<a href="{auth_url}" target="_self" class="diaas-btn-entra">
{ms_icon}
<span>{button_label}</span>
</a>
""")


def render_kpi_card(
    title: str,
    value: str,
    subtitle: str = "",
    icon: str = "",
    variant: str = "blue",
    delta: str = "",
    delta_positive: bool = True
):
    """Render an interactive, high-elevation KPI metric card."""
    delta_html = ""
    if delta:
        delta_bg = "#DCFCE7" if delta_positive else "#FEE2E2"
        delta_color = "#15803D" if delta_positive else "#B91C1C"
        delta_icon = "↑" if delta_positive else "↓"
        delta_html = f"""<span style="background:{delta_bg}; color:{delta_color}; font-weight:600; padding:2px 7px; border-radius:9999px; font-size:0.7rem;">{delta_icon} {delta}</span>"""

    sub_html = f"""<div class="diaas-kpi-sub">{delta_html}<span>{subtitle}</span></div>""" if (subtitle or delta) else ""
    icon_html = f"""<div class="diaas-kpi-icon">{icon}</div>""" if icon else ""

    render_html(f"""
<div class="diaas-kpi-card kpi-{variant}">
<div class="diaas-kpi-header">
<span class="diaas-kpi-title">{title}</span>
{icon_html}
</div>
<div class="diaas-kpi-val">{value}</div>
{sub_html}
</div>
""")


def render_user_profile_hero(user: dict, unread_notifications: int = 0):
    """Render interactive user profile hero in the sidebar with zero HTML leakage."""
    first = user.get("first_name") or ""
    last = user.get("last_name") or ""
    name = f"{first} {last}".strip() or user["username"]
    role = user.get("role", "Employee")
    auth_prov = user.get("auth_provider", "local")

    # Generate initials
    initials = ((first[:1] if first else "") + (last[:1] if last else "")).upper()
    if not initials:
        initials = user["username"][:2].upper()

    role_class = "badge-role-admin" if role == "Admin" else ("badge-role-mgr" if role == "Manager" else "badge-role-emp")
    desig = user.get("designation") or "Team Member"
    dept = user.get("department_name") or ""
    dept_line = f" · {dept}" if dept else ""

    sso_tag = '<span class="diaas-badge badge-entra" style="margin-left: 4px;">Entra ID</span>' if auth_prov == "entra_sso" else ""

    render_html(f"""
<div style="background: linear-gradient(135deg, #0F172A 0%, #1E293B 100%); border-radius: 14px; padding: 1.1rem; color: #FFFFFF; position: relative; overflow: hidden; margin-bottom: 1.2rem; box-shadow: 0 4px 14px rgba(15, 23, 42, 0.14); border: 1px solid rgba(255, 255, 255, 0.08);">
<div style="display: flex; align-items: center; gap: 0.85rem; margin-bottom: 0.65rem;">
<div style="width: 44px; height: 44px; border-radius: 50%; background: linear-gradient(135deg, #2563EB, #0284C7); display: flex; align-items: center; justify-content: center; font-size: 1.1rem; font-weight: 700; color: #FFFFFF; box-shadow: 0 2px 8px rgba(37, 99, 235, 0.35); flex-shrink: 0;">{initials}</div>
<div style="flex: 1; min-width: 0;">
<div style="font-weight: 700; font-size: 0.98rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: #FFFFFF;">{name}</div>
<div style="font-size: 0.76rem; color: #94A3B8; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">{desig}{dept_line}</div>
</div>
</div>
<div style="display: flex; justify-content: space-between; align-items: center; font-size: 0.75rem;">
<div>
<span class="diaas-badge {role_class}">{role.upper()}</span>
{sso_tag}
</div>
<span style="color: #94A3B8; font-size: 0.72rem;">● Active Session</span>
</div>
<div style="position: absolute; bottom: 0; left: 0; right: 0; height: 3px; background: linear-gradient(90deg, #F97316 0%, #38BDF8 100%);"></div>
</div>
""")


def render_page_banner(title: str, subtitle: str, icon: str = "", actions: Optional[list] = None):
    """Render modern top page banner with title, description, and optional quick pills."""
    title_display = f"{icon} {title}".strip() if icon else title
    render_html(f"""
<div style="margin-bottom: 1.5rem; display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 1rem; border-bottom: 1px solid #F1F5F9; padding-bottom: 1rem;">
<div>
<h2 style="font-size: 1.7rem; font-weight: 800; color: #0F172A; margin: 0 0 0.25rem 0; letter-spacing: -0.02em;">
{title_display}
</h2>
<div style="font-size: 0.9rem; color: #64748B;">{subtitle}</div>
</div>
</div>
""")


def render_trust_footer():
    """Render enterprise security credentials footer."""
    render_html("""
<div style="margin-top: 1.5rem; padding-top: 1rem; border-top: 1px solid #F1F5F9; display: flex; justify-content: space-between; align-items: center; font-size: 0.72rem; color: #64748B; flex-wrap: wrap; gap: 0.5rem;">
<div style="display: flex; align-items: center; gap: 0.35rem;">
<span style="color: #10B981;">●</span>
<span>Microsoft Entra OIDC SSO</span>
</div>
<div>
<span>256-bit SHA + bcrypt</span>
</div>
<div>
<span>SQLite WAL High-Concurrency</span>
</div>
</div>
""")
