from __future__ import annotations

import html
import time
from decimal import Decimal, ROUND_HALF_UP
import sqlite3
import uuid
from urllib.parse import quote

import streamlit as st

from budget import config, rates, reports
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

# Uygulamadaki sayfaların dosya yolları; gezinme ve yönlendirmede bunlar kullanılıyor.
PAGE_OVERVIEW = "views/overview.py"
PAGE_CATEGORIES = "views/categories.py"
PAGE_REPORTS = "views/reports.py"
PAGE_TREND = "views/trend.py"
PAGE_HISTORY = "views/history.py"
PAGE_LOGIN = "views/login.py"
PAGE_SIGNUP = "views/signup.py"

NAV_LINKS = (  # Üst menüde görünecek sayfalar ve başlıklarının çeviri anahtarları.
    (PAGE_OVERVIEW, "nav_overview"),
    (PAGE_CATEGORIES, "nav_categories"),
    (PAGE_REPORTS, "nav_reports"),
    (PAGE_TREND, "nav_trend"),
    (PAGE_HISTORY, "nav_history"),
)

LANG_KEY = "lang_select"  # Dil, para birimi ve gündüz/gece seçimlerinin oturumda saklandığı anahtarlar.
CURRENCY_KEY = "currency_select"
MODE_KEY = "_mode"
MODES = ("day", "night")  # Gündüz ve gece olmak üzere iki görünüm modu var; varsayılan gündüz.
DEFAULT_MODE = "day"


def init_locale() -> None:  # Dil ve para birimini belirliyor, seçimi adres çubuğuna da yazıyor.
    for widget_key, copy_key, param, options, default in (  # Aynı adımlar önce dil, sonra para birimi için uygulanıyor.
        (LANG_KEY, "_lang", "lang", LANGUAGES, DEFAULT_LANGUAGE),
        (CURRENCY_KEY, "_currency", "cur", CURRENCIES, DEFAULT_CURRENCY),
    ):
        value = st.session_state.get(widget_key)
        if value not in options:
            value = st.session_state.get(copy_key)
        if value not in options:  # Seçim bulunamazsa adresteki değere, o da yoksa varsayılana bakılıyor.
            wanted = str(st.query_params.get(param, default))
            wanted = wanted.upper() if param == "cur" else wanted
            value = wanted if wanted in options else default
        if st.session_state.get(widget_key) != value:
            st.session_state[widget_key] = value
        st.session_state[copy_key] = value
        # Adres güncelleniyor ki sayfa yenilenince ya da bağlantı paylaşılınca seçim kaybolmasın.
        if st.query_params.get(param) != value:
            st.query_params[param] = value
    init_mode()


def init_mode() -> None:  # Gündüz/gece modunu oturumdan ya da adresten okuyor.
    mode = st.session_state.get(MODE_KEY)
    if mode not in MODES:
        wanted = str(st.query_params.get("mode", DEFAULT_MODE)).lower()
        mode = wanted if wanted in MODES else DEFAULT_MODE
    st.session_state[MODE_KEY] = mode
    if st.query_params.get("mode") != mode:
        st.query_params["mode"] = mode


def mode() -> str:  # Şu anki modu döndürüyor; geçersiz bir değer varsa gündüze dönüyor.
    value = st.session_state.get(MODE_KEY, DEFAULT_MODE)
    return value if value in MODES else DEFAULT_MODE


def is_night() -> bool:  # Gece modunun açık olup olmadığını söylüyor.
    return mode() == "night"


def toggle_mode() -> None:  # Göz simgeli düğmeye basınca gündüz ile gece arasında geçiş yapıyor.
    new_mode = "day" if is_night() else "night"
    st.session_state[MODE_KEY] = new_mode
    st.query_params["mode"] = new_mode


def lang() -> str:  # Seçili dili döndürüyor.
    value = st.session_state.get(LANG_KEY, DEFAULT_LANGUAGE)
    return value if value in LANGUAGES else DEFAULT_LANGUAGE


def currency() -> str:  # Seçili para birimini döndürüyor.
    value = st.session_state.get(CURRENCY_KEY, DEFAULT_CURRENCY)
    return value if value in CURRENCIES else DEFAULT_CURRENCY


def t(key: str, **params) -> str:  # Ekrandaki tüm metinler bu fonksiyonla seçili dile çevriliyor.
    return translate(lang(), key, **params)


def display_amount(kurus: int) -> Decimal:
    code = currency()
    rate = 1 if code == "TRY" else rates.exchange_rates()["rates"].get(code)
    if not rate:
        raise AppError("missing_rate")
    unit = Decimal(1).scaleb(-currency_decimals(code))
    return (Decimal(kurus) / 100 / Decimal(str(rate))).quantize(unit, rounding=ROUND_HALF_UP)


def money(minor: int) -> str:
    return format_money(int(display_amount(minor) * 100), currency(), lang())


def check_session():
    now = time.monotonic()
    if current_user() and now - st.session_state.get("_active", now) >= 1800:
        log_out()
        st.warning(t("expired"))
    st.session_state["_active"] = now


def report_month(conn, user_id, today, key, *, allow_all=False):
    current = today.replace(day=1)
    months = [current] + [m for m in reports.transaction_months(conn, user_id) if m < current]
    if allow_all:
        months.insert(0, "all")
    selected = st.session_state.get("report_period", months[0])
    if selected not in months:
        selected = months[0]
    if len(months) > 1:
        selected = st.selectbox(
            t("month"), months, index=months.index(selected),
            format_func=lambda m: t("all_periods") if m == "all" else month_label(m), key=key,
        )
    else:
        st.caption(month_label(current))
    st.session_state["report_period"] = selected
    return None if selected == "all" else selected


def symbol() -> str:  # Seçili para biriminin sembolünü döndürüyor (₺, $, €...).
    return currency_symbol(currency())


def unit() -> str:  # Grafik eksenlerinde yazan para birimi adını döndürüyor.
    return currency_unit(currency())


def decimals() -> int:  # Seçili para biriminin kaç ondalıkla gösterileceğini döndürüyor.
    return currency_decimals(currency())


def err(exc: Exception) -> str:  # Hata mesajlarını kullanıcının seçtiği dilde gösteriyor.
    if isinstance(exc, AppError):
        return translate(lang(), exc.key, zero=money(0), **exc.params)
    return str(exc)


def category_name(category: str) -> str:  # Kategori adını seçili dile çeviriyor.
    return t(f"cat_{category}")


def month_label(day) -> str:  # Ayı "Aralık 2026" gibi seçili dilde yazıyor.
    return t("month_year", month=t(f"month_{day.month}"), year=day.year)


def get_conn() -> sqlite3.Connection:
    path = str(config.db_path())
    cached = st.session_state.get("_db")
    if cached is None or cached[0] != path:
        st.session_state["_db"] = (path, connect(path))
    return st.session_state["_db"][1]


def current_user() -> User | None:  # Giriş yapmış kullanıcıyı döndürüyor; giriş yoksa None.
    return st.session_state.get("user")


def log_in(user: User) -> None:  # Giriş yapan kullanıcıyı oturuma kaydediyor.
    st.session_state["user"] = user


def log_out() -> None:
    for key in list(st.session_state.keys()):
        if key not in (LANG_KEY, CURRENCY_KEY, "_lang", "_currency", MODE_KEY):
            del st.session_state[key]


_MD_SPECIAL = set(r"\`*_{}[]()<>#+-.!|~$:")  # Markdown'da özel anlamı olan karakterler.


def md(text: str) -> str:  # Kullanıcının yazdığı metin (ör. market adı) ekranda biçim bozmadan görünsün diye.
    return "".join("\\" + ch if ch in _MD_SPECIAL else ch for ch in str(text))


def form_token(name: str) -> str:  # Her forma bir kimlik veriyor; böylece aynı form iki kez kaydedilmiyor.
    key = f"_token_{name}"
    if key not in st.session_state:
        st.session_state[key] = uuid.uuid4().hex
    return st.session_state[key]


def rotate_token(name: str) -> None:  # Kayıttan sonra forma yeni bir kimlik veriyor.
    st.session_state[f"_token_{name}"] = uuid.uuid4().hex


# Başarı mesajını saklıyor, sayfa yenilendikten sonra gösteriliyor.
def flash(message: str, kind: str = "success") -> None:
    st.session_state["_flash"] = (kind, message)


def show_flash() -> None:  # Saklanan mesajı bir kez gösterip siliyor.
    item = st.session_state.pop("_flash", None)
    if item:
        kind, message = item
        getattr(st, kind)(message, icon="✅" if kind == "success" else None)


_ICON_PATHS = {  # Uygulamada kullanılan küçük çizgi simgeleri (cüzdan, para, ok, fiş, güneş).
    "wallet": '<path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H18v3"/><rect x="3" y="7.5" width="18" height="12" rx="2.5"/>'
              '<path d="M21 11.5h-4a2 2 0 0 0 0 4h4"/>',
    "coins": '<ellipse cx="12" cy="6" rx="6.5" ry="2.5"/><path d="M5.5 6v4c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5V6"/>'
             '<path d="M5.5 10v4c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5v-4"/>'
             '<path d="M5.5 14v4c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5v-4"/>',
    "arrow": '<path d="M7 17 17 7"/><path d="M9 7h8v8"/>',
    "receipt": '<path d="M6 3h12v18l-2-1.5L14 21l-2-1.5L10 21l-2-1.5L6 21z"/><path d="M9 8h6M9 12h6M9 16h4"/>',
    "sun": '<path d="M5 18a7 7 0 0 1 14 0"/><path d="M12 4v3M4.9 8.4l2.1 2.1M19.1 8.4 17 10.5M2 18h2.5M19.5 18H22"/>',
}


def icon(name: str, size: int = 24, stroke: float = 1.8) -> str:  # Simgeyi istenen boyutta SVG olarak döndürüyor.
    return (
        f'<svg class="bt-icon" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="currentColor" stroke-width="{stroke}" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true">{_ICON_PATHS[name]}</svg>'
    )


_MOUNTAINS_SVG = (  # Sayfanın sağ üstündeki dağ manzarasının çizimi.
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
# Çizimi CSS arka planında kullanılabilecek bir adrese çeviriyor.
_MOUNTAINS_URI = "data:image/svg+xml;utf8," + quote(_MOUNTAINS_SVG)

# Gündüz modunun tüm CSS stilleri burada.
CSS = """
<style>
/* Renk paleti: tüm sayfalarda kullanılan ortak renkler burada tanımlı. */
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
/* Sayfa arka planı: sağ üstte dağ çizimi, altında açık mavi geçiş. */
[data-testid="stAppViewContainer"] {
  background: url("__MOUNTAINS__") no-repeat right 0 top 3.6rem / min(62vw, 900px) auto,
              linear-gradient(180deg, #f7fafd 0%, #f2f6fb 100%);
}
.block-container { padding-top: 0; max-width: 1420px; }
/* Streamlit'in kendi üst şeridi ve kenar çubuğu düğmesi gizleniyor; yerine kendi menümüz var. */
header[data-testid="stHeader"] { height: 0; background: transparent; }
[data-testid="stSidebarCollapsedControl"] { display: none; }
h1, h2, h3 { color: var(--bt-ink); letter-spacing: -0.01em; }
[data-testid="stCaptionContainer"] { color: var(--bt-muted); }

/* Üst çubuk: sayfa boyunca uzanan beyaz şerit, menü bağlantıları ve düğmeler. */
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
/* Kayıt Ol çerçeveli, Giriş Yap dolu renkli düğme olarak görünüyor. */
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

/* Genel sayfasının üstündeki güneş simgeli karşılama yazısı. */
.bt-hero { display: flex; align-items: center; gap: 1rem; margin: 0.4rem 0 0.2rem; }
.bt-hero .bt-icon { color: var(--bt-primary); flex: none; }
.bt-hero h1 { margin: 0; padding: 0; font-size: 2.6rem; font-weight: 800; }
.bt-hero p { color: var(--bt-muted); margin: 0.15rem 0 0; }

/* Beyaz kartlar: formlar ve kutular yuvarlak köşeli, hafif gölgeli. */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]),
.st-key-addcard, .st-key-recentcard, [data-testid="stForm"] {
  background: #ffffff;
  border: 1px solid var(--bt-line) !important;
  border-radius: 1rem;
  box-shadow: var(--bt-card-shadow);
}
.st-key-addcard, .st-key-recentcard { padding: 1.2rem 1.4rem; }
/* "Bugün ne kadar harcadınız" kartı mavi tonlu ve büyük rakamlı. */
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

/* Düğme yazıları kalın; Fiş Tara düğmesi diğerlerinden büyük. */
.stButton button, .stFormSubmitButton button { font-weight: 700; }
.st-key-btn_scan button { padding: 0.65rem 1.4rem; font-size: 1.05rem; }

/* Özet kartları: gelir mavi, gider kırmızı, bakiye yeşil tonda. */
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

/* Son kayıtlar: kategori etiketi ve renkli tutarlar. */
.bt-pill { display: inline-block; padding: 0.12rem 0.7rem; border-radius: 999px;
           background: #e4eef9; color: var(--bt-primary); font-size: 0.9rem; font-weight: 600; }
.bt-amount-out { color: var(--bt-expense); font-weight: 800; }
.bt-amount-in { color: var(--bt-income); font-weight: 800; }
.st-key-recentcard [data-testid="stHorizontalBlock"] {
  border-bottom: 1px solid var(--bt-line); padding: 0.25rem 0;
}

/* ---- tables & charts */
/* Tablolar ve grafikler beyaz, yuvarlak köşeli kutular içinde. */
[data-testid="stDataFrame"] { background: #ffffff; border-radius: 0.8rem;
                              box-shadow: var(--bt-card-shadow); }
[data-testid="stPlotlyChart"] { background: #ffffff; border-radius: 1rem;
                                box-shadow: var(--bt-card-shadow); padding: 0.6rem; }
</style>
""".replace("__MOUNTAINS__", _MOUNTAINS_URI)  # Dağ çizimi arka plana bu satırda yerleştiriliyor.


_MOUNTAINS_NIGHT_SVG = (  # Gece modu için dağ çiziminin renkleri koyulaştırılıyor.
    _MOUNTAINS_SVG.replace("#c9dbef", "#22324a").replace("#eef4fb", "#101826")
    .replace("#b4cbe5", "#2b3f5c").replace("#e6eef8", "#121b2a")
    .replace("fill='#ffffff' opacity='.55'", "fill='#9fb6d3' opacity='.25'")
)
_MOUNTAINS_NIGHT_URI = "data:image/svg+xml;utf8," + quote(_MOUNTAINS_NIGHT_SVG)

# Tables (st.dataframe / st.data_editor) keep their light look, as agreed.
# Gece modu stilleri; gündüz stillerinin üzerine eklenip renkleri koyulaştırıyor.
NIGHT_CSS = """
<style>
/* bt-night */
/* Gece modu renk paleti: koyu lacivert zemin, açık renk yazılar. */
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

/* Gece modunda üst çubuk. */
.st-key-topbar { background: #121b29;
  box-shadow: 0 0 0 100vmax #121b29, 0 1px 0 100vmax #223045; }
.st-key-topbar [data-testid="stPageLink"] a { color: var(--bt-ink); }
.st-key-topbar [data-testid="stPageLink"] a:hover { background: var(--bt-night-button); }
.st-key-signup_link a { background: transparent; border-color: var(--bt-primary); }
.st-key-login_link a { background: #3f6491; border-color: #3f6491; }
.st-key-login_link a:hover { background: #4b75a8 !important; }
.bt-brand { color: var(--bt-ink); }

/* Gece modunda kartlar ve kutular. */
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
[data-testid="stPopoverBody"], div[data-baseweb="popover"] > div {
  background: var(--bt-night-card) !important; color: var(--bt-ink);
}

/* Gece modunda yazı, seçim, sayı ve tarih alanları. */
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

/* Gece modunda açılır listeler ve takvim. */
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

/* Gece modunda düğmeler. */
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

/* Gece modunda yan yana seçim düğmeleri. */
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

/* Gece modunda sekmeler. */
[data-baseweb="tab-list"] button, [data-baseweb="tab"] { color: var(--bt-muted) !important;
                                                         background: transparent !important; }
[data-baseweb="tab"][aria-selected="true"] { color: var(--bt-primary) !important; }
[data-baseweb="tab-border"] { background: var(--bt-line) !important; }
[data-baseweb="tab-highlight"] { background: var(--bt-primary) !important; }

/* Gece modunda sayfa içindeki giriş/kayıt bağlantıları. */
[data-testid="stPageLink"] a p, [data-testid="stPageLink"] a span { color: var(--bt-ink); }
[data-testid="stPageLink"] a:hover { background: var(--bt-night-button); }

/* Gece modunda bilgi, başarı, uyarı ve hata kutuları. */
[data-testid="stAlertContainer"] { color: var(--bt-ink) !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) { background: #1a2b40 !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) { background: #17322a !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) { background: #3a3020 !important; }
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) { background: #3a2128 !important; }
[data-testid="stAlertContainer"] p, [data-testid="stAlertContainer"] div { color: var(--bt-ink) !important; }

/* Gece modunda fiş yükleme ve kamera alanı. */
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


def inject_css() -> None:  # Stilleri sayfaya ekliyor; gece modundaysa gece stillerini de ekliyor.
    st.markdown(CSS + (NIGHT_CSS if is_night() else ""), unsafe_allow_html=True)


def render_top_bar() -> None:  # Sayfanın üstündeki gezinme çubuğunu çiziyor.
    user = current_user()
    with st.container(
        key="topbar", horizontal=True, vertical_alignment="center", gap="small", wrap=True
    ):
        st.markdown(  # Sol başta cüzdan simgesi ve uygulama adı.
            f'<div class="bt-brand">{icon("wallet", 30)}{html.escape(t("app_name"))}</div>',
            unsafe_allow_html=True,
            width="content",
        )
        # Sayfa bağlantıları; açık olan sayfa vurgulanıyor.
        with st.container(key="navlinks", horizontal=True, width="content", gap=None, wrap=True,
                          vertical_alignment="center"):
            for page, label_key in NAV_LINKS:
                st.page_link(page, label=t(label_key))
        st.space("stretch")  # Bu boşluk sağdaki kontrolleri sağa itiyor.
        # Gündüz/gece düğmesi, dil ve para birimi seçimi yan yana.
        with st.container(key="localebox", horizontal=True, width="content", gap="small",
                          vertical_alignment="center"):
            st.button(
                "",
                key="mode_toggle",
                icon=":material/visibility_off:" if is_night() else ":material/visibility:",
                help=t("day_mode") if is_night() else t("night_mode"),
                on_click=toggle_mode,
            )
            st.selectbox(  # Dil seçimi: diller kendi dillerindeki adlarıyla listeleniyor.
                t("language"),
                list(LANGUAGES),
                format_func=lambda code: LANGUAGES[code],
                key=LANG_KEY,
                label_visibility="collapsed",
                width=118,
                help=t("language"),
            )
            st.selectbox(  # Para birimi seçimi: sembol ve kod birlikte gösteriliyor (₺ TRY).
                t("currency"),
                list(CURRENCIES),
                format_func=lambda code: f"{currency_symbol(code)} {code}",
                key=CURRENCY_KEY,
                label_visibility="collapsed",
                width=104,
                help=t("currency"),
            )
        with st.container(key="authbox", horizontal=True, width="content", gap="small",  # Sağ uçta kullanıcı bölümü.
                          vertical_alignment="center"):
            if user is None:  # Giriş yapılmamışsa Kayıt Ol ve Giriş Yap düğmeleri çıkıyor.
                with st.container(key="signup_link", width="content"):
                    st.page_link(PAGE_SIGNUP, label=t("sign_up"), icon=":material/person_add:")
                with st.container(key="login_link", width="content"):
                    st.page_link(PAGE_LOGIN, label=t("log_in"), icon=":material/login:")
            else:  # Giriş yapılmışsa kullanıcının adı ve Çıkış Yap düğmesi çıkıyor.
                st.markdown(
                    f'<div class="bt-user">👤 <b>{html.escape(user.display_name)}</b></div>',
                    unsafe_allow_html=True,
                    width="content",
                )
                # Çıkış yapınca oturum kapanıyor ve Genel sayfasına dönülüyor.
                if st.button(t("log_out"), key="logout_btn", icon=":material/logout:"):
                    log_out()
                    st.switch_page(PAGE_OVERVIEW)


# Ziyaretçilere kişisel veriler yerine giriş yapmalarını söyleyen kutu.
def login_required(message: str | None = None) -> None:
    with st.container(border=True):
        st.markdown(f"🔒 {message or t('login_required_default')}")
        with st.container(horizontal=True, gap="small", wrap=True):
            st.page_link(PAGE_LOGIN, label=t("log_in"), icon=":material/login:")
            st.page_link(PAGE_SIGNUP, label=t("sign_up"), icon=":material/person_add:")


_CARD_ICONS = {"income": "coins", "expense": "arrow", "balance": "wallet"}  # Özet kartlarının türüne göre simgeleri.


def cards(items: list[tuple[str, str, str, bool]]) -> None:  # Gelir, gider ve bakiye kartlarını yan yana çiziyor.
    parts = []
    for css_class, label, value, negative in items:
        value_class = "value negative" if negative else "value"  # Bakiye eksiye düşerse değer kırmızı yazılıyor.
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
    # Kartlar tek bir HTML bloğu olarak sayfaya yazılıyor.
    st.markdown(f'<div class="bt-cards">{"".join(parts)}</div>', unsafe_allow_html=True)


def today_card(label: str, value: str) -> None:  # Genel sayfasındaki "bugün ne kadar harcadınız" kartının içi.
    st.markdown(
        f'<div class="bt-today-icon">{icon("receipt", 64, 1.5)}</div>'
        f'<div class="bt-card today"><div><div class="bt-today-label label">'
        f'{html.escape(label)}</div><div class="bt-today-value value">{html.escape(value)}</div>'
        f"</div></div>",
        unsafe_allow_html=True,
    )


def pill(text: str) -> str:  # Kategori adını yuvarlak bir etiket içinde gösteriyor.
    return f'<span class="bt-pill">{html.escape(text)}</span>'


def amount_html(value: str, incoming: bool) -> str:  # Gelirleri yeşil, giderleri kırmızı yazdırıyor.
    css = "bt-amount-in" if incoming else "bt-amount-out"
    return f'<span class="{css}">{html.escape(value)}</span>'


def style_chart(fig) -> None:  # Tüm grafiklere aynı yazı tipini ve renkleri uyguluyor.
    night = is_night()
    fig.update_layout(  # Arka plan şeffaf, sayılar seçili dile göre biçimleniyor.
        font=dict(family="Nunito, Segoe UI, sans-serif", color="#e6edf6" if night else "#141b2d",
                  size=14),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        separators=number_separators(lang()),
        hoverlabel=dict(font=dict(family="Nunito, Segoe UI, sans-serif")),
    )
    ink = "#e6edf6" if night else "#141b2d"  # Eksen ve açıklama yazıları gündüz koyu, gece açık renkte.
    fig.update_layout(legend_font_color=ink)
    fig.update_xaxes(tickfont_color=ink, title_font_color=ink)
    fig.update_yaxes(tickfont_color=ink, title_font_color=ink)
    if night:  # Gece modunda ızgara çizgileri ve çubuk renkleri koyu temaya uyduruluyor.
        fig.update_xaxes(gridcolor="#26344a", zerolinecolor="#2a3a52", linecolor="#2a3a52")
        fig.update_yaxes(gridcolor="#26344a", zerolinecolor="#2a3a52", linecolor="#2a3a52")
        fig.update_traces(marker_line_color="#182333", selector=dict(type="pie"))
        fig.update_traces(marker_color="#7fa7d6", insidetextfont_color="#0d141f",
                          outsidetextfont_color=ink, selector=dict(type="bar"))
