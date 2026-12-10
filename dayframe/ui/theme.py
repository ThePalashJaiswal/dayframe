"""Design system: one stylesheet, a handful of tokens, used by every page."""
import streamlit as st

TOKENS = {
    "bg": "#FAF9F7",
    "surface": "#FFFFFF",
    "ink": "#1F1F1D",
    "muted": "#6B6A66",
    "faint": "#9C9A94",
    "line": "#E8E6E1",
    "accent": "#34508C",
    "accent_soft": "#EEF1F8",
    "critical": "#B42318",
    "high": "#C4610F",
    "medium": "#34508C",
    "low": "#8A8880",
    "ok": "#2F6B4F",
}

PRIORITY_COLOR = {"Critical": TOKENS["critical"], "High": TOKENS["high"],
                  "Medium": TOKENS["medium"], "Low": TOKENS["low"]}

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stApp, button, input, textarea, select {{
  font-family: 'Inter', -apple-system, 'Segoe UI', sans-serif !important;
}}
.stApp {{ background: {TOKENS['bg']}; color: {TOKENS['ink']}; }}
#MainMenu, footer, [data-testid="stDecoration"] {{ visibility: hidden; height: 0; }}
[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1120px; }}

/* sidebar */
[data-testid="stSidebar"] {{ background: #F3F2EE; border-right: 1px solid {TOKENS['line']}; }}
[data-testid="stSidebarNav"] a span {{ font-size: 14px; }}
[data-testid="stSidebarNav"] a[aria-current="page"] {{ background: {TOKENS['surface']}; border-radius: 6px; }}
.df-brand {{ font-weight: 700; letter-spacing: .16em; font-size: 13px; color: {TOKENS['ink']}; padding: 2px 0 0; }}
.df-brand span {{ color: {TOKENS['accent']}; }}
.df-tagline {{ color: {TOKENS['muted']}; font-size: 12px; margin-bottom: 6px; }}

/* typography */
h1, h2, h3 {{ color: {TOKENS['ink']}; letter-spacing: -0.01em; }}
.df-title {{ font-size: 28px !important; font-weight: 650; margin: 0; line-height: 1.2; }}
.df-sub {{ color: {TOKENS['muted']}; font-size: 14px; margin: 4px 0 22px; }}
.df-section {{ font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: .08em;
  color: {TOKENS['muted']}; margin: 26px 0 10px; }}
.df-muted {{ color: {TOKENS['muted']}; font-size: 13px; }}

/* stat strip */
.df-stats {{ display: flex; border: 1px solid {TOKENS['line']}; border-radius: 10px; background: {TOKENS['surface']};
  overflow: hidden; margin-bottom: 8px; }}
.df-stat {{ flex: 1; padding: 14px 18px; border-right: 1px solid {TOKENS['line']}; }}
.df-stat:last-child {{ border-right: none; }}
.df-stat .v {{ font-size: 22px; font-weight: 650; line-height: 1.1; }}
.df-stat .l {{ font-size: 12px; color: {TOKENS['muted']}; margin-top: 4px; }}
.df-stat.warn .v {{ color: {TOKENS['critical']}; }}

/* task rows */
.df-task-title {{ font-size: 14.5px; font-weight: 550; color: {TOKENS['ink']}; line-height: 1.35; }}
.df-task-title.done {{ text-decoration: line-through; color: {TOKENS['faint']}; }}
.df-meta {{ font-size: 12.5px; color: {TOKENS['muted']}; margin-top: 3px; display: flex; flex-wrap: wrap; gap: 4px 14px; }}
.df-meta b {{ color: {TOKENS['ink']}; font-weight: 550; }}
.df-pill {{ display: inline-flex; align-items: center; gap: 6px; font-size: 11.5px; font-weight: 550;
  padding: 1px 8px 1px 7px; border-radius: 999px; border: 1px solid {TOKENS['line']}; background: {TOKENS['surface']}; }}
.df-dot {{ width: 7px; height: 7px; border-radius: 50%; display: inline-block; }}
.df-flag {{ font-size: 12px; color: {TOKENS['high']}; margin-top: 4px; }}
.df-id {{ color: {TOKENS['faint']}; font-size: 12px; font-weight: 500; margin-right: 6px; }}

/* containers */
[data-testid="stVerticalBlockBorderWrapper"] {{ border-color: {TOKENS['line']} !important; border-radius: 10px !important;
  background: {TOKENS['surface']}; }}
.df-day {{ display:flex; justify-content: space-between; align-items: baseline; margin: 18px 0 6px; }}
.df-day .d {{ font-weight: 650; font-size: 15px; }}
.df-day .c {{ font-size: 12.5px; color: {TOKENS['muted']}; }}
.df-bar {{ height: 4px; background: {TOKENS['line']}; border-radius: 4px; overflow: hidden; margin-bottom: 8px; }}
.df-bar > div {{ height: 100%; background: {TOKENS['accent']}; }}
.df-bar.over > div {{ background: {TOKENS['critical']}; }}
.df-slot {{ display: grid; grid-template-columns: 96px 1fr auto; gap: 12px; padding: 9px 2px;
  border-top: 1px solid {TOKENS['line']}; font-size: 13.5px; align-items: baseline; }}
.df-slot .time {{ color: {TOKENS['muted']}; font-variant-numeric: tabular-nums; }}
.df-slot.over .time {{ color: {TOKENS['critical']}; }}
.df-empty {{ color: {TOKENS['faint']}; font-size: 13px; padding: 14px 2px; }}
.df-note {{ border-left: 2px solid {TOKENS['line']}; padding: 2px 0 2px 12px; margin: 6px 0; font-size: 13.5px; }}
.df-badge {{ font-size: 11px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase; color: {TOKENS['accent']};
  background: {TOKENS['accent_soft']}; padding: 2px 8px; border-radius: 4px; }}

/* widgets */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
  border-radius: 7px; border: 1px solid {TOKENS['line']}; font-weight: 500; font-size: 13.5px;
  box-shadow: none; background: {TOKENS['surface']}; color: {TOKENS['ink']}; }}
.stButton > button:hover, .stDownloadButton > button:hover {{ border-color: #CFCCC4; color: {TOKENS['ink']}; background: #F6F5F2; }}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {{
  background: {TOKENS['ink']}; border-color: {TOKENS['ink']}; color: #fff; }}
.stButton > button[kind="primary"]:hover {{ background: #000; color: #fff; }}
.stTextArea textarea, .stTextInput input, .stDateInput input, .stNumberInput input {{
  border-radius: 8px !important; background: {TOKENS['surface']} !important; font-size: 14px; }}
.stTextArea textarea {{ line-height: 1.55; }}
[data-testid="stFileUploaderDropzone"] {{ background: {TOKENS['surface']}; border: 1px dashed #D5D2CA; border-radius: 10px; }}
.stTabs [data-baseweb="tab-list"] {{ gap: 22px; border-bottom: 1px solid {TOKENS['line']}; }}
.stTabs [data-baseweb="tab"] {{ padding: 8px 0; font-size: 14px; }}
.stTabs [aria-selected="true"] {{ color: {TOKENS['ink']} !important; }}
.stTabs [data-baseweb="tab-highlight"] {{ background: {TOKENS['ink']}; height: 2px; }}
[data-testid="stAlert"] {{ border-radius: 8px; }}
hr {{ border-color: {TOKENS['line']}; }}
</style>
"""


def inject() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
