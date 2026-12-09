"""Shared Streamlit helpers: DB connection, session, top bar, styling, small widgets."""

from __future__ import annotations

import html
import sqlite3
import uuid
from urllib.parse import quote

import streamlit as st
from streamlit import config as st_config

from budget import config
from budget.auth import User
from budget.db import connect
from budget.i18n import DEFAULT_LANGUAGE, LANGUAGES, AppError, translate
from budget.money import (
    CURRENCIES,
    DEFAULT_CURRENCY,
    currency_decimals,
    currency_symbol,
    currency_unit,
    format_money,
    number_separators,
)

PAGE_OVERVIEW = "views/overview.py"
PAGE_CATEGORIES = "views/categories.py"
PAGE_REPORTS = "views/reports.py"
PAGE_TREND = "views/trend.py"
PAGE_HISTORY = "views/history.py"
PAGE_LOGIN = "views/login.py"
PAGE_SIGNUP = "views/signup.py"

NAV_LINKS = (
    (PAGE_OVERVIEW, "nav_overview"),
    (PAGE_CATEGORIES, "nav_categories"),
    (PAGE_REPORTS, "nav_reports"),
    (PAGE_TREND, "nav_trend"),
    (PAGE_HISTORY, "nav_history"),
)

LANG_KEY = "lang_select"
CURRENCY_KEY = "currency_select"
MODE_KEY = "_mode"
MODES = ("day", "night")
DEFAULT_MODE = "day"


# ------------------------------------------------------------------ language & currency


def init_locale() -> None:
    """Pick language/currency and mirror the choice into the URL (?lang=..&cur=..).

    Order: the selector widget, then a plain session copy (widget state can be dropped by
    Streamlit when the page changes, e.g. on log-out), then the URL (after a refresh).
    """
    for widget_key, copy_key, param, options, default in (
        (LANG_KEY, "_lang", "lang", LANGUAGES, DEFAULT_LANGUAGE),
        (CURRENCY_KEY, "_currency", "cur", CURRENCIES, DEFAULT_CURRENCY),
    ):
        value = st.session_state.get(widget_key)
        if value not in options:
            value = st.session_state.get(copy_key)
        if value not in options:
            wanted = str(st.query_params.get(param, default))
            wanted = wanted.upper() if param == "cur" else wanted
            value = wanted if wanted in options else default
        if st.session_state.get(widget_key) != value:
            st.session_state[widget_key] = value
        st.session_state[copy_key] = value
        if st.query_params.get(param) != value:
            st.query_params[param] = value
    init_mode()


def init_mode() -> None:
    """Day/night mode: session value first, else the URL (?mode=night), else day."""
    mode = st.session_state.get(MODE_KEY)
    if mode not in MODES:
        wanted = str(st.query_params.get("mode", DEFAULT_MODE)).lower()
        mode = wanted if wanted in MODES else DEFAULT_MODE
    st.session_state[MODE_KEY] = mode
    if st.query_params.get("mode") != mode:
        st.query_params["mode"] = mode


def mode() -> str:
    value = st.session_state.get(MODE_KEY, DEFAULT_MODE)
    return value if value in MODES else DEFAULT_MODE


def is_night() -> bool:
    return mode() == "night"


def toggle_mode() -> None:
    """Button callback: switch between day and night (runs before the page is drawn)."""
    new_mode = "day" if is_night() else "night"
    st.session_state[MODE_KEY] = new_mode
    st.query_params["mode"] = new_mode


# Streamlit's own theme for each mode. Tables (st.dataframe / st.data_editor) are drawn on a
# canvas and take their colours only from this theme, never from CSS, so night mode switches it.
# DAY_THEME must stay equal to [theme] in .streamlit/config.toml (checked by tests/test_tables.py).
DAY_THEME = {
    "base": "light",
    "primaryColor": "#3b5a7f",
    "backgroundColor": "#f4f8fc",
    "secondaryBackgroundColor": "#ffffff",
    "textColor": "#141b2d",
    "linkColor": "#3b5a7f",
    "borderColor": "#d8e0ea",
    "dataframeBorderColor": "#e3e9f1",
    "dataframeHeaderBackgroundColor": "#e9f0f7",
}
NIGHT_THEME = {
    "base": "dark",
    "primaryColor": "#7fa7d6",  # selected cell / keyboard focus ring, clearly visible on navy
    "backgroundColor": "#182333",  # table body: one tone lighter than the page (#111a28)
    "secondaryBackgroundColor": "#22324a",  # the hovered row is mixed from this colour
    "textColor": "#e6edf6",
    "linkColor": "#a9c6e8",
    "borderColor": "#2a3a52",
    "dataframeBorderColor": "#26354b",  # thin, low-contrast lines between cells
    "dataframeHeaderBackgroundColor": "#23344c",  # column headers: a lighter blue-grey
}
_THEME_RERUN_KEY = "_theme_rerun"


def apply_theme() -> None:
    """Give Streamlit the theme of the current mode (day or night).

    The theme is a process-wide setting that the browser receives when a run starts, so a change
    shows after one extra rerun. The flag allows only one such rerun in a row, so two browser
    tabs in different modes cannot keep rerunning each other.
    """
    wanted = NIGHT_THEME if is_night() else DAY_THEME
    changed = False
    for name, value in wanted.items():
        key = f"theme.{name}"
        if st_config.get_option(key) != value:
            st_config.set_option(key, value)
            changed = True
    if changed and not st.session_state.get(_THEME_RERUN_KEY):
        st.session_state[_THEME_RERUN_KEY] = True
        st.rerun()
    st.session_state.pop(_THEME_RERUN_KEY, None)


def lang() -> str:
    value = st.session_state.get(LANG_KEY, DEFAULT_LANGUAGE)
    return value if value in LANGUAGES else DEFAULT_LANGUAGE


def currency() -> str:
    value = st.session_state.get(CURRENCY_KEY, DEFAULT_CURRENCY)
    return value if value in CURRENCIES else DEFAULT_CURRENCY


def t(key: str, **params) -> str:
    """Text for ``key`` in the selected language."""
    return translate(lang(), key, **params)


def money(minor: int) -> str:
    """Amount formatted with the selected currency (display only, no conversion)."""
    return format_money(minor, currency(), lang())


def symbol() -> str:
    return currency_symbol(currency())


def unit() -> str:
    return currency_unit(currency())


def decimals() -> int:
    return currency_decimals(currency())


def err(exc: Exception) -> str:
    """User-facing text for a validation error, in the selected language and currency."""
    if isinstance(exc, AppError):
        return translate(lang(), exc.key, zero=money(0), **exc.params)
    return str(exc)


def category_name(category: str) -> str:
    return t(f"cat_{category}")


def month_label(day) -> str:
    return t("month_year", month=t(f"month_{day.month}"), year=day.year)


def get_conn() -> sqlite3.Connection:
    """One SQLite connection per browser session, so sessions never share a transaction."""
    path = str(config.db_path())
    cached = st.session_state.get("_db")
    if cached is None or cached[0] != path:
        st.session_state["_db"] = (path, connect(path))
    return st.session_state["_db"][1]


# ------------------------------------------------------------------ session


def current_user() -> User | None:
    return st.session_state.get("user")


def log_in(user: User) -> None:
    st.session_state["user"] = user


def log_out() -> None:
    """Forget everything in the session except the language and currency choice."""
    for key in list(st.session_state.keys()):
        if key not in (LANG_KEY, CURRENCY_KEY, "_lang", "_currency", MODE_KEY):
            del st.session_state[key]


_MD_SPECIAL = set(r"\`*_{}[]()<>#+-.!|~$:")


def md(text: str) -> str:
    """Escape user text so Streamlit renders it literally instead of as Markdown."""
    return "".join("\\" + ch if ch in _MD_SPECIAL else ch for ch in str(text))


def form_token(name: str) -> str:
    """Idempotency token for one logical form submission; also used to namespace widget keys."""
    key = f"_token_{name}"
    if key not in st.session_state:
        st.session_state[key] = uuid.uuid4().hex
    return st.session_state[key]


def rotate_token(name: str) -> None:
    st.session_state[f"_token_{name}"] = uuid.uuid4().hex


def flash(message: str, kind: str = "success") -> None:
    """Queue a message to show after the next rerun."""
    st.session_state["_flash"] = (kind, message)


def show_flash() -> None:
    item = st.session_state.pop("_flash", None)
    if item:
        kind, message = item
        getattr(st, kind)(message, icon="✅" if kind == "success" else None)


# ------------------------------------------------------------------ layout

_ICON_PATHS = {
    # simple line icons (24x24, stroke = currentColor)
    "wallet": '<path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H18v3"/><rect x="3" y="7.5" width="18" height="12" rx="2.5"/>'
              '<path d="M21 11.5h-4a2 2 0 0 0 0 4h4"/>',
    "coins": '<ellipse cx="12" cy="6" rx="6.5" ry="2.5"/><path d="M5.5 6v4c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5V6"/>'
             '<path d="M5.5 10v4c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5v-4"/>'
             '<path d="M5.5 14v4c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5v-4"/>',
    "arrow": '<path d="M7 17 17 7"/><path d="M9 7h8v8"/>',
    "receipt": '<path d="M6 3h12v18l-2-1.5L14 21l-2-1.5L10 21l-2-1.5L6 21z"/><path d="M9 8h6M9 12h6M9 16h4"/>',
    "sun": '<path d="M5 18a7 7 0 0 1 14 0"/><path d="M12 4v3M4.9 8.4l2.1 2.1M19.1 8.4 17 10.5M2 18h2.5M19.5 18H22"/>',
}


def icon(name: str, size: int = 24, stroke: float = 1.8) -> str:
    """Inline SVG icon (decorative)."""
    return (
        f'<svg class="bt-icon" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="currentColor" stroke-width="{stroke}" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true">{_ICON_PATHS[name]}</svg>'
    )


# Soft mountain silhouette shown at the top right of every page (decorative, drawn in SVG).
_MOUNTAINS_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 900 200'>"
    "<defs><linearGradient id='g' x1='0' y1='0' x2='0' y2='1'>"
    "<stop offset='0' stop-color='#c9dbef'/><stop offset='1' stop-color='#eef4fb'/></linearGradient>"
    "<linearGradient id='h' x1='0' y1='0' x2='0' y2='1'>"
    "<stop offset='0' stop-color='#b4cbe5'/><stop offset='1' stop-color='#e6eef8'/></linearGradient></defs>"
    "<path fill='url(#g)' opacity='.7' d='M0 200 L150 130 L250 150 L380 70 L470 120 L560 60 "
    "L680 125 L780 95 L900 140 L900 200 Z'/>"
    "<path fill='url(#h)' opacity='.75' d='M120 200 L300 120 L400 150 L520 40 L610 110 L700 85 "
    "L820 150 L900 130 L900 200 Z'/>"
    "<path fill='#ffffff' opacity='.55' d='M520 40 L560 75 L540 72 L520 90 L505 70 L490 78 Z'/>"
    "</svg>"
)
_MOUNTAINS_URI = "data:image/svg+xml;utf8," + quote(_MOUNTAINS_SVG)

CSS = """
<style>
:root {
  --bt-primary: #3b5a7f;
  --bt-primary-dark: #2f4a6a;
  --bt-primary-soft: #dfe8f2;
  --bt-ink: #141b2d;
  --bt-muted: #5b6676;
  --bt-border: #d8e0ea;
  --bt-line: #e6ecf3;
  --bt-income: #1f9d55;
  --bt-expense: #d64545;
  --bt-card-shadow: 0 1px 2px rgba(20, 35, 60, 0.04), 0 4px 14px rgba(20, 35, 60, 0.05);
}
[data-testid="stAppViewContainer"] {
  background: url("__MOUNTAINS__") no-repeat right 0 top 3.6rem / min(62vw, 900px) auto,
              linear-gradient(180deg, #f7fafd 0%, #f2f6fb 100%);
}
.block-container { padding-top: 0; max-width: 1420px; }
header[data-testid="stHeader"] { height: 0; background: transparent; }
[data-testid="stSidebarCollapsedControl"] { display: none; }
h1, h2, h3 { color: var(--bt-ink); letter-spacing: -0.01em; }
[data-testid="stCaptionContainer"] { color: var(--bt-muted); }

/* ---- top bar: white strip across the full width */
.st-key-topbar {
  background: #ffffff;
  padding: 0.55rem 0;
  margin-bottom: 1.6rem;
  box-shadow: 0 0 0 100vmax #ffffff, 0 1px 0 100vmax #e6ecf3;
  clip-path: inset(-100vmax -100vmax -1px -100vmax);
}
.st-key-topbar [data-testid="stPageLink"] a {
  border-radius: 0.6rem; padding: 0.3rem 0.7rem; color: var(--bt-ink);
}
.st-key-topbar [data-testid="stPageLink"] a:hover { background: #eef3f8; }
.st-key-navlinks [data-testid="stPageLink"] a[aria-current="page"],
.st-key-navlinks [data-testid="stPageLink"] a:has([aria-current="page"]) {
  background: var(--bt-primary-soft);
}
.st-key-topbar [data-testid="stPageLink"] p { white-space: nowrap; font-size: 1rem; }
.bt-brand { display: flex; align-items: center; gap: 0.5rem; font-weight: 800; font-size: 1.3rem;
            color: var(--bt-ink); white-space: nowrap; margin-right: 0.6rem; }
.bt-brand .bt-icon { color: var(--bt-primary); }
.bt-user { display: flex; align-items: center; gap: 0.35rem; color: var(--bt-ink);
           white-space: nowrap; max-width: 16rem; overflow: hidden; text-overflow: ellipsis; }
.st-key-signup_link a { border: 1.5px solid var(--bt-primary); background: #ffffff; }
.st-key-signup_link a p, .st-key-signup_link a span { color: var(--bt-primary) !important;
                                                     font-weight: 700; }
.st-key-login_link a { background: var(--bt-primary); border: 1.5px solid var(--bt-primary); }
.st-key-login_link a:hover { background: var(--bt-primary-dark) !important; }
.st-key-login_link a p, .st-key-login_link a span { color: #ffffff !important; font-weight: 700; }
[data-testid="stLayoutWrapper"]:has(> .st-key-authbox) { margin-left: auto; }
[data-testid="stLayoutWrapper"]:has(> .st-key-localebox) { margin-left: auto; }
.st-key-topbar [data-testid="stMarkdownContainer"] p,
.st-key-topbar [data-testid="stMarkdownContainer"] div { margin-bottom: 0; }

/* ---- greeting */
.bt-hero { display: flex; align-items: center; gap: 1rem; margin: 0.4rem 0 0.2rem; }
.bt-hero .bt-icon { color: var(--bt-primary); flex: none; }
.bt-hero h1 { margin: 0; padding: 0; font-size: 2.6rem; font-weight: 800; }
.bt-hero p { color: var(--bt-muted); margin: 0.15rem 0 0; }

/* ---- white cards: bordered containers, forms, the record and today boxes */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]),
.st-key-addcard, .st-key-recentcard, [data-testid="stForm"] {
  background: #ffffff;
  border: 1px solid var(--bt-line) !important;
  border-radius: 1rem;
  box-shadow: var(--bt-card-shadow);
}
.st-key-addcard, .st-key-recentcard { padding: 1.2rem 1.4rem; }
.st-key-todaycard {
  background: linear-gradient(135deg, #e7eff8 0%, #dde8f4 100%);
  border-radius: 1rem; padding: 1.2rem 1.4rem; box-shadow: var(--bt-card-shadow);
  position: relative; min-height: 100%;
}
.st-key-todaycard .bt-today-icon { position: absolute; right: 1.4rem; top: 1.1rem;
                                   color: #5b7ca3; opacity: 0.9; }
.st-key-todaycard .bt-today-value { font-size: 2.9rem; font-weight: 800; color: var(--bt-ink);
                                    line-height: 1.1; font-variant-numeric: tabular-nums; }
.st-key-todaycard .bt-today-label { color: var(--bt-muted); font-size: 0.95rem; }
.st-key-addcard h3, .st-key-todaycard h3, .st-key-recentcard h3 { padding-top: 0; }

/* ---- buttons */
.stButton button, .stFormSubmitButton button { font-weight: 700; }
.st-key-btn_scan button { padding: 0.65rem 1.4rem; font-size: 1.05rem; }

/* ---- summary cards */
.bt-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 1rem;
            margin: 0.4rem 0 1.2rem; }
.bt-card { display: flex; align-items: center; gap: 1rem; border-radius: 1rem;
           padding: 1.1rem 1.3rem; box-shadow: var(--bt-card-shadow); background: #ffffff; }
.bt-card .bt-card-icon { flex: none; width: 3.3rem; height: 3.3rem; border-radius: 50%;
                         display: flex; align-items: center; justify-content: center; }
.bt-card .label { color: var(--bt-ink); font-size: 1rem; }
.bt-card .value { font-size: 2rem; font-weight: 800; color: var(--bt-ink); line-height: 1.15;
                  font-variant-numeric: tabular-nums; }
.bt-card.income { background: #e6f0fa; }
.bt-card.income .bt-card-icon { background: #d3e3f4; color: var(--bt-primary); }
.bt-card.expense { background: #fbeaea; }
.bt-card.expense .bt-card-icon { background: #f6d6d6; color: var(--bt-expense); }
.bt-card.balance { background: #e5f4ec; }
.bt-card.balance .bt-card-icon { background: #cdeadb; color: var(--bt-income); }
.bt-card .value.negative { color: var(--bt-expense); }
.bt-card.today { background: transparent; box-shadow: none; padding: 0; }

/* ---- recent records */
.bt-pill { display: inline-block; padding: 0.12rem 0.7rem; border-radius: 999px;
           background: #e4eef9; color: var(--bt-primary); font-size: 0.9rem; font-weight: 600; }
.bt-amount-out { color: var(--bt-expense); font-weight: 800; }
.bt-amount-in { color: var(--bt-income); font-weight: 800; }
.st-key-recentcard [data-testid="stHorizontalBlock"] {
  border-bottom: 1px solid var(--bt-line); padding: 0.25rem 0;
}

/* ---- tables (st.dataframe / st.data_editor): one shared frame. The cells take their colours
   from Streamlit's theme (DAY_THEME / NIGHT_THEME), the frame from these rules. */
[data-testid="stDataFrame"] {
  background: #ffffff; border: 1px solid var(--bt-line); border-radius: 0.8rem;
  box-shadow: var(--bt-card-shadow);
  transition: border-color 0.18s ease, box-shadow 0.18s ease;
}
[data-testid="stDataFrame"]:hover { border-color: var(--bt-border); }
[data-testid="stDataFrame"]:has(:focus-visible) {
  border-color: var(--bt-primary);
  box-shadow: 0 0 0 2px var(--bt-primary-soft), var(--bt-card-shadow);
}
/* recent records: rows light up softly under the mouse or keyboard focus */
.st-key-recentcard [data-testid="stHorizontalBlock"] {
  border-radius: 0.5rem; transition: background-color 0.18s ease;
}
.st-key-recentcard [data-testid="stHorizontalBlock"]:hover,
.st-key-recentcard [data-testid="stHorizontalBlock"]:focus-within { background: #f3f7fb; }

/* ---- charts */
[data-testid="stPlotlyChart"] { background: #ffffff; border-radius: 1rem;
                                box-shadow: var(--bt-card-shadow); padding: 0.6rem; }
</style>
""".replace("__MOUNTAINS__", _MOUNTAINS_URI)


# Night version of the mountain silhouette.
_MOUNTAINS_NIGHT_SVG = (
    _MOUNTAINS_SVG.replace("#c9dbef", "#22324a").replace("#eef4fb", "#101826")
    .replace("#b4cbe5", "#2b3f5c").replace("#e6eef8", "#121b2a")
    .replace("fill='#ffffff' opacity='.55'", "fill='#9fb6d3' opacity='.25'")
)
_MOUNTAINS_NIGHT_URI = "data:image/svg+xml;utf8," + quote(_MOUNTAINS_NIGHT_SVG)

# Night mode: same layout and texts, darker palette. Injected after CSS when the mode is night.
# Table cells are coloured by NIGHT_THEME (see apply_theme); only their frame is styled here.
NIGHT_CSS = """
<style>
/* bt-night */
:root {
  --bt-primary: #7fa7d6;
  --bt-primary-dark: #a9c6e8;
  --bt-primary-soft: #22324a;
  --bt-ink: #e6edf6;
  --bt-muted: #9aa8bb;
  --bt-border: #2a3a52;
  --bt-line: #26344a;
  --bt-income: #4cc38a;
  --bt-expense: #f07b7b;
  --bt-card-shadow: 0 1px 2px rgba(0, 0, 0, 0.35), 0 6px 18px rgba(0, 0, 0, 0.25);
  --bt-night-card: #182333;
  --bt-night-field: #131d2b;
  --bt-night-button: #1c2a3d;
}
.stApp, [data-testid="stAppViewContainer"] { color: var(--bt-ink); }
[data-testid="stAppViewContainer"] {
  background: url("__MOUNTAINS_NIGHT__") no-repeat right 0 top 3.6rem / min(62vw, 900px) auto,
              linear-gradient(180deg, #111a28 0%, #0d141f 100%) !important;
}
h1, h2, h3, h4, h5, h6, [data-testid="stMarkdownContainer"], [data-testid="stWidgetLabel"],
[data-testid="stWidgetLabel"] p, label, .stMarkdown p, .stMarkdown li { color: var(--bt-ink); }
[data-testid="stCaptionContainer"], [data-testid="stImageCaption"] { color: var(--bt-muted) !important; }

/* top bar */
.st-key-topbar { background: #121b29;
  box-shadow: 0 0 0 100vmax #121b29, 0 1px 0 100vmax #223045; }
.st-key-topbar [data-testid="stPageLink"] a { color: var(--bt-ink); }
.st-key-topbar [data-testid="stPageLink"] a:hover { background: var(--bt-night-button); }
.st-key-signup_link a { background: transparent; border-color: var(--bt-primary); }
.st-key-login_link a { background: #3f6491; border-color: #3f6491; }
.st-key-login_link a:hover { background: #4b75a8 !important; }
.bt-brand { color: var(--bt-ink); }

/* cards and containers */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]),
.st-key-addcard, .st-key-recentcard, [data-testid="stForm"] {
  background: var(--bt-night-card) !important;
}
.st-key-todaycard { background: linear-gradient(135deg, #1c2a3d 0%, #192638 100%); }
.st-key-todaycard .bt-today-icon { color: var(--bt-primary); }
.bt-card { background: var(--bt-night-card); }
.bt-card.income { background: #1a2b40; }
.bt-card.income .bt-card-icon { background: #23395a; color: #8fb4e0; }
.bt-card.expense { background: #34212a; }
.bt-card.expense .bt-card-icon { background: #4a2a34; color: var(--bt-expense); }
.bt-card.balance { background: #17322a; }
.bt-card.balance .bt-card-icon { background: #1f4436; color: var(--bt-income); }
.bt-card.today { background: transparent; }
.bt-pill { background: #22324a; color: #a9c6e8; }
[data-testid="stPlotlyChart"] { background: var(--bt-night-card); }
[data-testid="stDataFrame"] { background: var(--bt-night-card); }
.st-key-recentcard [data-testid="stHorizontalBlock"]:hover,
.st-key-recentcard [data-testid="stHorizontalBlock"]:focus-within { background: #1c2a3d; }
[data-testid="stPopoverBody"], div[data-baseweb="popover"] > div {
  background: var(--bt-night-card) !important; color: var(--bt-ink);
}

/* text fields, selects, number inputs, date inputs */
[data-baseweb="input"], [data-baseweb="base-input"], [data-baseweb="textarea"],
[data-baseweb="select"] > div, [data-testid="stNumberInputContainer"],
[data-testid="stDateInput"] [data-baseweb="input"] {
  background-color: var(--bt-night-field) !important; border-color: var(--bt-border) !important;
  color: var(--bt-ink) !important;
}
[data-testid="stSelectbox"] div:has(> input), [data-testid="stTextInput"] div:has(> input),
[data-testid="stNumberInput"] div:has(> input), [data-testid="stDateInput"] div:has(> input),
[data-testid="stTextArea"] div:has(> textarea) {
  background-color: var(--bt-night-field) !important; border-color: var(--bt-border) !important;
}
[data-testid="stDateInputField"] {
  background-color: var(--bt-night-field) !important; border-color: var(--bt-border) !important;
}
[data-testid="stDateInputField"] *, [data-testid="stDateInputField"] svg { color: var(--bt-ink) !important; }
[data-testid="stTooltipContent"] { background: #22324a !important; color: var(--bt-ink) !important; }
[data-testid="stTooltipContent"] * { color: var(--bt-ink) !important; }
input, textarea, [data-baseweb="select"] div, [data-baseweb="select"] span {
  color: var(--bt-ink) !important; -webkit-text-fill-color: var(--bt-ink);
  background-color: transparent;
}
input::placeholder, textarea::placeholder { color: #7d8ba0 !important;
                                            -webkit-text-fill-color: #7d8ba0; }
[data-baseweb="select"] svg, [data-baseweb="input"] svg { color: var(--bt-muted); fill: currentColor; }
[data-testid="stNumberInputStepDown"], [data-testid="stNumberInputStepUp"] {
  background: var(--bt-night-button) !important; color: var(--bt-ink) !important;
}

/* drop-down lists and the calendar */
body { background: #0d141f; }
[data-testid="stDateInputCalendar"] { background: var(--bt-night-card) !important;
                                      color: var(--bt-ink) !important;
                                      border: 1px solid var(--bt-border); }
[data-testid="stDateInputCalendar"] table, [data-testid="stDateInputCalendar"] button,
[data-testid="stDateInputCalendar"] select { color: var(--bt-ink); background-color: transparent; }
[data-testid="stDateInputCalendar"] td:hover { background: #22324a; }
[data-testid="stSelectboxVirtualDropdown"], div[role="listbox"],
[data-baseweb="menu"], ul[role="listbox"], [data-baseweb="calendar"],
[data-baseweb="calendar"] > div, [data-baseweb="datepicker"] {
  background: var(--bt-night-card) !important; color: var(--bt-ink) !important;
}
[role="option"], [data-baseweb="calendar"] div, [data-baseweb="calendar"] button {
  color: var(--bt-ink) !important; background-color: transparent;
}
[role="option"]:hover, [role="option"][aria-selected="true"] { background: #22324a !important; }
[data-baseweb="calendar"] [aria-selected="true"] div,
[data-baseweb="calendar"] [aria-selected="true"]::after { background: #3f6491 !important; }
[data-baseweb="calendar"] select, [data-baseweb="calendar"] [data-baseweb="select"] > div {
  background: var(--bt-night-field) !important;
}

/* buttons */
[data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-secondaryFormSubmit"],
[data-testid="stPopover"] button, [data-testid="stBaseButton-tertiary"] {
  background: var(--bt-night-button) !important; color: var(--bt-ink) !important;
  border-color: #2f4060 !important;
}
[data-testid="stBaseButton-secondary"]:hover, [data-testid="stPopover"] button:hover {
  border-color: var(--bt-primary) !important; color: var(--bt-primary-dark) !important;
}
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {
  background: #3f6491 !important; border-color: #3f6491 !important; color: #ffffff !important;
}
[data-testid="stBaseButton-primary"]:hover, [data-testid="stBaseButton-primaryFormSubmit"]:hover {
  background: #4b75a8 !important; border-color: #4b75a8 !important;
}

/* segmented controls (category, Day/Month, photo source) */
[data-testid="stButtonGroup"] button {
  background: var(--bt-night-field) !important; color: var(--bt-ink) !important;
  border-color: var(--bt-border) !important;
}
[data-testid="stButtonGroup"] button * { color: inherit !important; }
[data-testid="stButtonGroup"] button[aria-checked="true"] {
  background: #22324a !important; color: #a9c6e8 !important; border-color: var(--bt-primary) !important;
}
[data-testid="stBaseButton-segmented_control"] {
  background: var(--bt-night-field) !important; color: var(--bt-ink) !important;
  border-color: var(--bt-border) !important;
}
[data-testid="stBaseButton-segmented_controlActive"] {
  background: #22324a !important; color: #a9c6e8 !important; border-color: var(--bt-primary) !important;
}

/* tabs */
[data-baseweb="tab-list"] button, [data-baseweb="tab"] { color: var(--bt-muted) !important;
                                                         background: transparent !important; }
[data-baseweb="tab"][aria-selected="true"] { color: var(--bt-primary) !important; }
[data-baseweb="tab-border"] { background: var(--bt-line) !important; }
[data-baseweb="tab-highlight"] { background: var(--bt-primary) !important; }

/* page links inside content (log in / sign up prompts) */
[data-testid="stPageLink"] a p, [data-testid="stPageLink"] a span { color: var(--bt-ink); }
[data-testid="stPageLink"] a:hover { background: var(--bt-night-button); }

/* messages */
[data-testid="stAlertContainer"] { color: var(--bt-ink) !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) { background: #1a2b40 !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) { background: #17322a !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) { background: #3a3020 !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) { background: #3a2128 !important; }
[data-testid="stAlertContainer"] p, [data-testid="stAlertContainer"] div { color: var(--bt-ink) !important; }

/* receipt upload & camera */
[data-testid="stFileUploaderDropzone"], [data-testid="stCameraInput"] > div {
  background: var(--bt-night-field) !important; border-color: var(--bt-border) !important;
  color: var(--bt-ink) !important;
}
[data-testid="stFileUploaderDropzoneInstructions"] span,
[data-testid="stFileUploaderDropzoneInstructions"] small,
[data-testid="stFileUploaderFile"] div { color: var(--bt-muted) !important; }
[data-testid="stSpinner"], [data-testid="stSpinner"] * { color: var(--bt-ink); }
</style>
""".replace("__MOUNTAINS_NIGHT__", _MOUNTAINS_NIGHT_URI)


def inject_css() -> None:
    st.markdown(CSS + (NIGHT_CSS if is_night() else ""), unsafe_allow_html=True)


def render_top_bar() -> None:
    user = current_user()
    with st.container(
        key="topbar", horizontal=True, vertical_alignment="center", gap="small", wrap=True
    ):
        st.markdown(
            f'<div class="bt-brand">{icon("wallet", 30)}{html.escape(t("app_name"))}</div>',
            unsafe_allow_html=True,
            width="content",
        )
        with st.container(key="navlinks", horizontal=True, width="content", gap=None, wrap=True,
                          vertical_alignment="center"):
            for page, label_key in NAV_LINKS:
                st.page_link(page, label=t(label_key))
        st.space("stretch")
        with st.container(key="localebox", horizontal=True, width="content", gap="small",
                          vertical_alignment="center"):
            # Eye icon: open in day mode, closed in night mode; the tooltip names what a click does.
            st.button(
                "",
                key="mode_toggle",
                icon=":material/visibility_off:" if is_night() else ":material/visibility:",
                help=t("day_mode") if is_night() else t("night_mode"),
                on_click=toggle_mode,
            )
            st.selectbox(
                t("language"),
                list(LANGUAGES),
                format_func=lambda code: LANGUAGES[code],
                key=LANG_KEY,
                label_visibility="collapsed",
                width=118,
                help=t("language"),
            )
            st.selectbox(
                t("currency"),
                list(CURRENCIES),
                format_func=lambda code: f"{currency_symbol(code)} {code}",
                key=CURRENCY_KEY,
                label_visibility="collapsed",
                width=104,
                help=t("currency"),
            )
        with st.container(key="authbox", horizontal=True, width="content", gap="small",
                          vertical_alignment="center"):
            if user is None:
                with st.container(key="signup_link", width="content"):
                    st.page_link(PAGE_SIGNUP, label=t("sign_up"), icon=":material/person_add:")
                with st.container(key="login_link", width="content"):
                    st.page_link(PAGE_LOGIN, label=t("log_in"), icon=":material/login:")
            else:
                st.markdown(
                    f'<div class="bt-user">👤 <b>{html.escape(user.display_name)}</b></div>',
                    unsafe_allow_html=True,
                    width="content",
                )
                if st.button(t("log_out"), key="logout_btn", icon=":material/logout:"):
                    log_out()
                    st.switch_page(PAGE_OVERVIEW)


def login_required(message: str | None = None) -> None:
    """Friendly prompt shown in place of personal data for visitors."""
    with st.container(border=True):
        st.markdown(f"🔒 {message or t('login_required_default')}")
        with st.container(horizontal=True, gap="small", wrap=True):
            st.page_link(PAGE_LOGIN, label=t("log_in"), icon=":material/login:")
            st.page_link(PAGE_SIGNUP, label=t("sign_up"), icon=":material/person_add:")


_CARD_ICONS = {"income": "coins", "expense": "arrow", "balance": "wallet"}


def cards(items: list[tuple[str, str, str, bool]]) -> None:
    """Render summary cards: (css_class, label, value, is_negative)."""
    parts = []
    for css_class, label, value, negative in items:
        value_class = "value negative" if negative else "value"
        icon_html = (
            f'<div class="bt-card-icon">{icon(_CARD_ICONS[css_class], 28)}</div>'
            if css_class in _CARD_ICONS
            else ""
        )
        parts.append(
            f'<div class="bt-card {css_class}">{icon_html}<div>'
            f'<div class="label">{html.escape(label)}</div>'
            f'<div class="{value_class}">{html.escape(value)}</div></div></div>'
        )
    st.markdown(f'<div class="bt-cards">{"".join(parts)}</div>', unsafe_allow_html=True)


def today_card(label: str, value: str) -> None:
    """Large 'spent today' figure for the blue card on the overview page."""
    st.markdown(
        f'<div class="bt-today-icon">{icon("receipt", 64, 1.5)}</div>'
        f'<div class="bt-card today"><div><div class="bt-today-label label">'
        f'{html.escape(label)}</div><div class="bt-today-value value">{html.escape(value)}</div>'
        f"</div></div>",
        unsafe_allow_html=True,
    )


def pill(text: str) -> str:
    return f'<span class="bt-pill">{html.escape(text)}</span>'


def amount_html(value: str, incoming: bool) -> str:
    css = "bt-amount-in" if incoming else "bt-amount-out"
    return f'<span class="{css}">{html.escape(value)}</span>'


# Shared table look: a little more room per row than Streamlit's default (35 px).
TABLE_ROW_HEIGHT = 38


def data_table(frame, right: tuple[str, ...] = ()) -> None:
    """Read-only table in the shared style: text left, the ``right`` columns (amounts, ranks)
    right-aligned. Sorting, search and download keep working as in a plain st.dataframe.
    (Streamlit's grid always draws header text on the left; only the cells follow alignment.)"""
    st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
        row_height=TABLE_ROW_HEIGHT,
        column_config={
            col: st.column_config.Column(alignment="right" if col in right else "left")
            for col in frame.columns
        },
    )


def style_chart(fig) -> None:
    """Common look for Plotly charts: theme font, transparent background, local number style."""
    night = is_night()
    fig.update_layout(
        font=dict(family="Nunito, Segoe UI, sans-serif", color="#e6edf6" if night else "#141b2d",
                  size=14),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        separators=number_separators(lang()),
        hoverlabel=dict(font=dict(family="Nunito, Segoe UI, sans-serif")),
    )
    ink = "#e6edf6" if night else "#141b2d"
    fig.update_layout(legend_font_color=ink)
    fig.update_xaxes(tickfont_color=ink, title_font_color=ink)
    fig.update_yaxes(tickfont_color=ink, title_font_color=ink)
    if night:
        fig.update_xaxes(gridcolor="#26344a", zerolinecolor="#2a3a52", linecolor="#2a3a52")
        fig.update_yaxes(gridcolor="#26344a", zerolinecolor="#2a3a52", linecolor="#2a3a52")
        fig.update_traces(marker_line_color="#182333", selector=dict(type="pie"))
        fig.update_traces(marker_color="#7fa7d6", insidetextfont_color="#0d141f",
                          outsidetextfont_color=ink, selector=dict(type="bar"))
