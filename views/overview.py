from __future__ import annotations

import hashlib
import html
from datetime import date

import pandas as pd
import streamlit as st

from budget import ocr, rates, reports, ui
from budget import repository as repo
from budget.config import CATEGORIES, MAX_UPLOAD_BYTES
from budget.entry import (
    ITEM_AMOUNT_COL,
    ITEM_NAME_COL,
    clamp_date,
    inspect_image,
    items_from_rows,
    resolve_total,
)
from budget.i18n import AppError
from budget.money import format_money, to_kurus, to_lira
from budget.timeutil import month_bounds, format_date, greeting_key, now_istanbul

MIN_DATE = date(2000, 1, 1)  # Formlarda seçilebilecek en eski tarih.
RECENT_LIMIT = 10  # Son kayıtlarda en fazla kaç kayıt gösterileceği.


def number_settings() -> tuple[float, str]:  # Tutar alanları kuruşlu: 0,01 adım ve iki ondalık.
    return 0.01, "%.2f"


# Hangi kayıt panelinin açık olduğunu ayarlıyor (fiş, gelir, elle gider ya da hiçbiri).
def set_mode(mode: str | None) -> None:
    st.session_state["entry_mode"] = mode
    st.session_state.pop("editing", None)
    st.session_state.pop("confirm_total", None)
    if mode != "scan":  # Fiş taramadan çıkılırsa önceki fişin okuma sonucu siliniyor.
        st.session_state.pop("scan_ocr", None)


def finish_entry(message: str, token_name: str, day: date) -> None:
    st.session_state["report_period"] = day.replace(day=1)
    st.session_state.pop("overview_month", None)
    ui.rotate_token(token_name)
    set_mode(None)
    ui.flash(message)
    st.rerun()


def expense_form(  # Gider formu; elle ekleme ve fiş taraması aynı formu kullanıyor.
    user,
    today: date,
    prefix: str,
    token_name: str,
    default_date: date,
    default_merchant: str = "",
    default_total_kurus: int = 0,
    default_items: list[tuple[str, int]] | None = None,
    default_category: str | None = None,
    original: repo.Expense | None = None,
) -> None:
    items_df = pd.DataFrame(  # Ürün satırları tablosunun başlangıç verisi (fişten geldiyse dolu, değilse boş).
        {
            ITEM_NAME_COL: pd.Series([n for n, _ in default_items or []], dtype="string"),
            ITEM_AMOUNT_COL: pd.Series(
                [float(to_lira(a)) for _, a in default_items or []], dtype="float"
            ),
        }
    )
    step, number_format = number_settings()
    # Form içinde alanlar değiştikçe sayfa yenilenmiyor, sadece kaydet düğmesinde işleniyor.
    with st.form(f"{prefix}_form", border=False):
        c1, c2 = st.columns(2)  # Tarih ve kategori yan yana iki sütunda.
        expense_date = c1.date_input(  # Harcama tarihi; gelecek bir tarih seçilemiyor.
            ui.t("expense_date"),
            value=default_date,
            min_value=MIN_DATE,
            max_value=today,
            format="DD.MM.YYYY",
            key=f"{prefix}_date",
        )
        category = c2.selectbox(  # Kategori listesi; fişten bir öneri geldiyse o seçili başlıyor.
            ui.t("category"),
            CATEGORIES,
            index=CATEGORIES.index(default_category) if default_category in CATEGORIES else None,
            format_func=ui.category_name,
            placeholder=ui.t("choose_category"),
            key=f"{prefix}_category",
        )
        merchant = st.text_input(  # Market veya işletme adı.
            ui.t("store_name"), value=default_merchant, max_chars=100, key=f"{prefix}_merchant"
        )
        total = st.number_input(  # Toplam tutar alanı.
            ui.t("total_amount", symbol="₺"),
            min_value=0.0,
            max_value=100_000_000.0,
            value=float(to_lira(default_total_kurus)),
            step=step,
            format=number_format,
            help=ui.t("total_help"),
            key=f"{prefix}_total",
        )
        st.markdown(ui.t("item_lines"))  # İsteğe bağlı ürün satırları başlığı.
        edited = st.data_editor(  # Ürün satırları için düzenlenebilir tablo; satır eklenip silinebiliyor.
            items_df,
            num_rows="dynamic",
            hide_index=True,
            width="stretch",
            column_config={
                ITEM_NAME_COL: st.column_config.TextColumn(ui.t("col_product"), max_chars=200),
                ITEM_AMOUNT_COL: st.column_config.NumberColumn(
                    ui.t("item_amount_col", symbol="₺"),
                    min_value=0.0,
                    step=step,
                    format=number_format,
                ),
            },
            key=f"{prefix}_items",
        )
        # Harcamayı kaydet düğmesi.
        submitted = st.form_submit_button(ui.t("save_expense"), type="primary", icon=":material/save:")
    if not submitted:  # Düğmeye basılmadıysa bir şey yapılmıyor.
        return
    try:  # Eksik ya da hatalı bilgi varsa aşağıdaki kontroller hata veriyor.
        if category is None:
            raise AppError("err_category_required")
        if expense_date is None:
            raise AppError("err_expense_date")
        if not merchant.strip():
            raise AppError("err_store_required")
        items = items_from_rows(edited.to_dict("records"))  # Ürün satırları kontrol edilip listeye çevriliyor.
        total_kurus = resolve_total(total, items)  # Toplam girilmediyse ürünlerin toplamı kullanılıyor.
        item_total = sum(item.amount_kurus for item in items)
        if items and total_kurus != item_total:
            signature = (prefix, total_kurus, tuple(items), merchant, category, expense_date)
            if st.session_state.get("confirm_total") != signature:
                st.session_state["confirm_total"] = signature
                st.warning(ui.t("confirm_total", total=format_money(total_kurus),
                                items=format_money(item_total)))
                return
        st.session_state.pop("confirm_total", None)
        if original:
            repo.update_expense(ui.get_conn(), user.id, original, expense_date, merchant,
                                category, total_kurus, items, st.session_state["editing"][1])
            finish_entry(ui.t("updated"), token_name, expense_date)
        _, created = repo.add_expense(
            ui.get_conn(), user.id, expense_date, merchant, category, total_kurus, items,
            idempotency_key=ui.form_token(token_name),
        )
    except ValueError as exc:  # Hata olursa mesaj formun altında gösteriliyor, girilen bilgiler silinmiyor.
        st.error(ui.err(exc))
        return
    message = (  # Kayıt yeniyse "kaydedildi", aynı form tekrar gönderildiyse "zaten kaydedildi" mesajı.
        ui.t("expense_saved", merchant=ui.md(merchant.strip()), amount=ui.money(total_kurus))
        if created
        else ui.t("expense_already_saved")
    )
    finish_entry(message, token_name, expense_date)


def income_panel(user, today: date, original=None) -> None:
    token = ui.form_token("income")  # Gelir ekleme paneli: tarih, tutar ve açıklama.
    st.subheader(ui.t("edit") if original else ui.t("btn_income"))
    step, number_format = number_settings()
    with st.form(f"income_{token}_form", border=False):  # Gelir formu.
        c1, c2 = st.columns(2)
        income_date = c1.date_input(  # Gelir tarihi; gelecek bir tarih seçilemiyor.
            ui.t("income_date"),
            value=original.income_date if original else today,
            min_value=MIN_DATE,
            max_value=today,
            format="DD.MM.YYYY",
            key=f"income_{token}_date",
        )
        amount = c2.number_input(  # Gelir tutarı.
            ui.t("amount", symbol="₺"),
            min_value=0.0,
            max_value=100_000_000.0,
            value=float(to_lira(original.amount_kurus)) if original else 0.0,
            step=step,
            format=number_format,
            key=f"income_{token}_amount",
        )
        description = st.text_input(  # Açıklama alanı (ör. Maaş).
            ui.t("description"), placeholder=ui.t("description_placeholder"),
            value=original.description if original else "", max_chars=200, key=f"income_{token}_desc",
        )
        # Geliri kaydet düğmesi.
        submitted = st.form_submit_button(ui.t("save_income"), type="primary", icon=":material/save:")
    if not submitted:
        return
    try:
        if income_date is None:
            raise AppError("err_income_date")  # Tarih boşsa hata veriliyor.
        kurus = to_kurus(amount)
        if original:
            repo.update_income(ui.get_conn(), user.id, original, income_date, kurus, description)
            finish_entry(ui.t("updated"), "income", income_date)
        _, created = repo.add_income(
            ui.get_conn(), user.id, income_date, kurus, description, idempotency_key=token
        )
    except ValueError as exc:  # Hata olursa mesaj gösteriliyor.
        st.error(ui.err(exc))
        return
    finish_entry(
        ui.t("income_saved", amount=ui.money(kurus)) if created else ui.t("income_already_saved"),
        "income", income_date,
    )


def manual_panel(user, today: date) -> None:  # Elle gider ekleme paneli: boş gider formunu bugünün tarihiyle açıyor.
    st.markdown(f"#### {ui.t('btn_manual')}")
    token = ui.form_token("manual")
    expense_form(user, today, prefix=f"manual_{token}", token_name="manual", default_date=today)


def scan_panel(user, today: date) -> None:  # Fiş tarama paneli: fotoğrafı alıyor, okuyor ve bilgileri forma aktarıyor.
    st.markdown(f"#### {ui.t('btn_scan')}")
    token = ui.form_token("scan")
    # Fotoğraf kameradan çekilebiliyor ya da dosyadan yüklenebiliyor.
    source_labels = {"Camera": ui.t("source_camera"), "Upload photo": ui.t("source_upload")}
    source = st.segmented_control(
        ui.t("photo_source"),
        list(source_labels),
        format_func=source_labels.get,
        default="Camera",
        required=True,
        key=f"scan_{token}_source",
    )
    # Kamera çalışmazsa yükleme seçeneğini öneren kısa ipucu.
    st.caption(ui.t("camera_hint", upload=source_labels["Upload photo"]))
    if source == "Upload photo":  # Yükleme seçildiyse dosya seçme alanı, sadece görsel dosyaları kabul ediliyor.
        file = st.file_uploader(
            ui.t("upload_label"),
            type=["jpg", "jpeg", "png", "webp"],
            key=f"scan_{token}_upload",
        )
    else:  # Kamera seçildiyse kamera alanı açılıyor.
        file = st.camera_input(ui.t("camera_label"), key=f"scan_{token}_camera")
    if file is None:  # Henüz fotoğraf yoksa panel burada bitiyor.
        return

    data = file.getvalue()
    if len(data) > MAX_UPLOAD_BYTES:  # Dosya çok büyükse hata veriliyor.
        st.error(ui.t("err_photo_too_large"))
        return
    try:  # Dosyanın gerçekten bir görsel olup olmadığı kontrol ediliyor.
        inspect_image(data)
    except ValueError as exc:
        st.error(ui.err(exc))
        return

    digest = hashlib.sha256(data).hexdigest()  # Aynı fotoğraf tekrar okunmasın diye fotoğrafın parmak izi çıkarılıyor.
    state = st.session_state.get("scan_ocr")
    # Yeni bir fotoğrafsa fiş okunuyor, okunurken dönen bir gösterge çıkıyor.
    if not state or state["digest"] != digest:
        parsed, error = ocr.ParsedReceipt(), None
        with st.spinner(ui.t("reading_receipt")):
            try:
                parsed = ocr.read_receipt(data)
            except ocr.OcrUnavailableError:
                error = "ocr_missing"
            except ocr.OcrError:
                error = "ocr_failed"
        state = {"digest": digest, "parsed": parsed, "error": error}  # Okuma sonucu oturuma kaydediliyor.
        st.session_state["scan_ocr"] = state

    parsed: ocr.ParsedReceipt = state["parsed"]
    left, right = st.columns([1, 1.5], gap="large")  # Solda fotoğraf önizlemesi, sağda form.
    left.image(data, caption=ui.t("receipt_preview"), width="stretch")
    with right:
        found = [  # Fişte nelerin bulunduğu (tarih, market, toplam, ürünler) listeleniyor.
            ui.t(label_key)
            for label_key, ok in (
                ("found_date", parsed.date),
                ("found_store", parsed.merchant),
                ("found_total", parsed.total_kurus),
                ("found_items", parsed.items),
            )
            if ok
        ]
        if state["error"]:  # Okuma başarısızsa formu elle doldurması isteniyor.
            st.warning(ui.t("ocr_fill_by_hand", error=ui.t(state["error"])))
        elif found:  # Bir şeyler bulunduysa yeşil mesajla yazılıyor.
            st.success(ui.t("ocr_found", found=", ".join(found)))
        else:  # Hiçbir şey bulunamadıysa bilgi mesajı gösteriliyor.
            st.info(ui.t("ocr_nothing"))
        # Fişteki tarih geçersizse bugüne çekiliyor ve bunun için not düşülüyor.
        default_date, adjusted = clamp_date(parsed.date, today)
        if adjusted:
            st.caption(ui.t("ocr_bad_date", date=format_date(parsed.date)))
        expense_form(  # Gider formu fişten okunan bilgilerle dolu olarak açılıyor.
            user,
            today,
            prefix=f"scan_{token}_{digest[:10]}",
            token_name="scan",
            default_date=default_date,
            default_merchant=parsed.merchant or "",
            default_total_kurus=parsed.total_kurus or 0,
            default_items=[(i.name, i.amount_kurus) for i in parsed.items],
            default_category=parsed.suggested_category,
        )


def begin_edit(record, items=None):
    set_mode("edit")
    ui.rotate_token("income" if isinstance(record, repo.Income) else "edit")
    st.session_state["editing"] = (record, items)


def edit_panel(user, today):
    record, items = st.session_state["editing"]
    if isinstance(record, repo.Income):
        income_panel(user, today, record)
    else:
        expense_form(user, today, "edit_" + ui.form_token("edit"), "edit",
                     record.expense_date, record.merchant, record.amount_kurus,
                     [(item.name, item.amount_kurus) for item in items], record.category, record)


def recent_records(user, month) -> None:
    start, end = month_bounds(month)
    conn = ui.get_conn()
    with st.container(key="recentcard"):  # Son kayıtlar kartı; CSS'te stil verilen beyaz bir kutunun içinde.
        st.subheader(ui.t("recent_records"))
        limit = None if st.session_state.get("show_all_records") else RECENT_LIMIT
        tab_exp, tab_inc = st.tabs([ui.t("tab_expenses"), ui.t("tab_incomes")])  # Giderler ve Gelirler sekmeleri.
        with tab_exp:
            expenses = repo.list_expenses(conn, user.id, start, end, limit=limit)
            if not expenses:  # Hiç gider yoksa kısa bir not gösteriliyor.
                st.caption(ui.t("no_expenses_yet"))
            grouped = repo.items_by_expense(conn, user.id, expenses)
            for e in expenses:  # Her gider bir satırda: tarih, market, kategori etiketi ve kırmızı tutar.
                cols = st.columns([1.1, 2.2, 1.3, 1.2, 0.6, 0.6, 0.6], vertical_alignment="center")
                cols[0].write(format_date(e.expense_date))
                cols[1].write(ui.md(e.merchant))
                cols[2].markdown(ui.pill(ui.category_name(e.category)), unsafe_allow_html=True)
                cols[3].markdown(ui.amount_html(ui.money(e.amount_kurus), incoming=False),
                                 unsafe_allow_html=True)
                items = grouped[e.id]
                if e.has_receipt or items:  # Fişi ya da ürünleri olan giderlerde ayrıntı düğmesi çıkıyor.
                    icon = ":material/receipt_long:" if e.has_receipt else ":material/list:"
                    # Düğmeye basınca ürünler ve fiş fotoğrafı küçük bir pencerede açılıyor.
                    with cols[4].popover("", icon=icon, help=ui.t("details")):
                        for item in items:
                            st.write(f"{ui.md(item.name)} — {ui.money(item.amount_kurus)}")
                        if e.has_receipt:
                            receipt = repo.get_receipt(conn, user.id, e.id)
                            if receipt and receipt.path.exists():
                                st.image(str(receipt.path), width="stretch")
                            else:
                                st.caption(ui.t("receipt_not_found"))
                cols[5].button("", icon=":material/edit:", help=ui.t("edit"), key=f"edit_exp_{e.id}",
                               on_click=begin_edit, args=(e, items))
                with cols[6].popover("", icon=":material/delete:", help=ui.t("delete")):
                    # Silmeden önce market adı ve tutarla onay soruluyor.
                    st.write(ui.t("confirm_delete_expense", merchant=ui.md(e.merchant),
                                  amount=ui.money(e.amount_kurus)))
                    # Onaylanırsa gider siliniyor ve sayfa yenileniyor.
                    if st.button(ui.t("yes_delete"), key=f"del_exp_{e.id}", type="primary"):
                        repo.delete_expense(conn, user.id, e.id)
                        ui.flash(ui.t("expense_deleted"))
                        st.rerun()
        with tab_inc:
            incomes = repo.list_incomes(conn, user.id, start, end, limit=limit)
            if not incomes:  # Hiç gelir yoksa kısa bir not gösteriliyor.
                st.caption(ui.t("no_incomes_yet"))
            for i in incomes:  # Her gelir bir satırda: tarih, açıklama ve yeşil tutar.
                cols = st.columns([1.1, 3.5, 1.2, 0.6, 0.6], vertical_alignment="center")
                cols[0].write(format_date(i.income_date))
                cols[1].write(ui.md(i.description) if i.description else "—")
                cols[2].markdown(ui.amount_html(ui.money(i.amount_kurus), incoming=True),
                                 unsafe_allow_html=True)
                cols[3].button("", icon=":material/edit:", help=ui.t("edit"), key=f"edit_inc_{i.id}",
                               on_click=begin_edit, args=(i,))
                with cols[4].popover("", icon=":material/delete:", help=ui.t("delete")):
                    # Silmeden önce tutarla onay soruluyor.
                    st.write(ui.t("confirm_delete_income", amount=ui.money(i.amount_kurus)))
                    # Onaylanırsa gelir siliniyor ve sayfa yenileniyor.
                    if st.button(ui.t("yes_delete"), key=f"del_inc_{i.id}", type="primary"):
                        repo.delete_income(conn, user.id, i.id)
                        ui.flash(ui.t("income_deleted"))
                        st.rerun()


        if limit is None or max(len(expenses), len(incomes)) >= RECENT_LIMIT:
            st.checkbox(ui.t("all_records"), key="show_all_records")


now = now_istanbul()  # İstanbul saatine göre şu anki zaman ve bugünün tarihi.
today = now.date()
user = ui.current_user()  # Giriş yapmış kullanıcı; ziyaretçiyse None.

greeting_text = ui.t(greeting_key(now))  # Saate göre selamlama (Günaydın, İyi akşamlar...).
headline = (  # Giriş yapıldıysa selamlamaya kullanıcının adı ekleniyor.
    ui.t("greeting_with_name", greeting=greeting_text, name=user.display_name)
    if user
    else ui.t("greeting_alone", greeting=greeting_text)
)
st.markdown(  # Güneş simgeli karşılama başlığı ve altında bugünün tarihi.
    f'<div class="bt-hero">{ui.icon("sun", 52, 1.6)}<div><h1>{html.escape(headline)}</h1>'
    f"<p>{html.escape(ui.t('istanbul_time', date=format_date(today)))}</p></div></div>",
    unsafe_allow_html=True,
)
if user is None:  # Ziyaretçiye uygulamayı tanıtan kısa bir açıklama gösteriliyor.
    st.caption(ui.t("visitor_intro"))
ui.show_flash()  # Önceki işlemden kalan mesaj varsa gösteriliyor.

left, right = st.columns([1.65, 1], gap="medium")  # Üst kısım iki sütun: solda kayıt ekleme, sağda bugünkü harcama.
with left:
    with st.container(key="addcard"):  # "Yeni kayıt ekleyin" kartı ve üç düğme.
        st.subheader(ui.t("add_new_record"))
        with st.container(horizontal=True, gap="small", wrap=True):
            # Fiş Tara ana düğme olduğu için daha belirgin renkte.
            if st.button(ui.t("btn_scan"), type="primary", icon=":material/photo_camera:",
                         key="btn_scan"):
                set_mode("scan")
            if st.button(ui.t("btn_income"), icon=":material/add_card:", key="btn_income"):
                set_mode("income")
            if st.button(ui.t("btn_manual"), icon=":material/edit_note:", key="btn_manual"):
                set_mode("manual")
with right:
    with st.container(key="todaycard"):  # "Bugün ne kadar harcadınız" kartı.
        st.subheader(ui.t("today_heading"))
        if user is None:  # Ziyaretçiye giriş yapması gerektiği söyleniyor.
            ui.login_required(ui.t("login_for_today"))
        else:
            # Giriş yapıldıysa bugünkü toplam harcama büyük yazıyla gösteriliyor.
            spent_today = reports.today_total(ui.get_conn(), user.id, today)
            ui.today_card(ui.t("spent_today", date=format_date(today)), ui.money(spent_today))

mode = st.session_state.get("entry_mode")  # Düğmelerden biriyle açılan kayıt paneli.
if mode:
    if user is None:  # Ziyaretçi kayıt ekleyemiyor, giriş yapması isteniyor.
        ui.login_required(ui.t("login_to_add"))
    else:
        with st.container(border=True):  # Panel çerçeveli bir kutu içinde gösteriliyor.
            {"edit": edit_panel, "scan": scan_panel, "income": income_panel, "manual": manual_panel}[mode](user, today)
            # Kapat düğmesi paneli kapatıyor.
            if st.button(ui.t("close"), key="btn_close_entry", icon=":material/close:"):
                set_mode(None)
                st.rerun()

if user is None:  # Ziyaretçiye aylık özet yerine giriş mesajı gösteriliyor.
    st.subheader(ui.t("month_heading"))
    ui.login_required(ui.t("login_for_month"))
else:
    conn = ui.get_conn()
    month = ui.report_month(conn, user.id, today, "overview_month")
    summary = reports.month_summary(conn, user.id, month)  # Seçilen ayın gelir, gider ve bakiye özeti.
    ui.cards(  # Üç özet kartı: gelir, gider ve kalan bakiye (eksiyse kırmızı).
        [
            ("income", ui.t("card_income"), ui.money(summary.income_kurus), False),
            ("expense", ui.t("card_expenses"), ui.money(summary.expense_kurus), False),
            (
                "balance",
                ui.t("card_balance"),
                ui.money(summary.balance_kurus),
                summary.balance_kurus < 0,
            ),
        ]
    )
    # Limiti aşılan kategoriler bulunuyor.
    exceeded = [b for b in reports.budget_status(conn, user.id, month) if b.exceeded]
    if exceeded:  # Aşılan limit varsa her kategori ayrı satırda sarı uyarı olarak gösteriliyor.
        st.warning("  \n".join(
            ui.t("budget_exceeded", category=ui.category_name(b.category),
                 spent=ui.money(b.spent_kurus), limit=ui.money(b.limit_kurus))
            for b in exceeded
        ), icon=":material/warning:")
    recent_records(user, month)

st.subheader(ui.t("rates_heading"))  # Döviz kurları bölümü.
rates_info = rates.exchange_rates()
if rates_info.get("source") == "TCMB":  # Kurların Merkez Bankası'ndan mı yoksa yedek değerlerden mi geldiği yazılıyor.
    st.caption(ui.t("rates_source_tcmb", time=rates.format_updated_at(rates_info.get("updated_at"))))
else:
    st.caption(ui.t("rates_fallback"))
ui.cards(  # Her döviz için "1 USD = ... ₺" gibi bir kart.
    [
        ("rate", f"1 {code}", format_money(int(round(rates_info["rates"][code] * 100)), "TRY", ui.lang()),
         False)
        for code in rates.SHOWN_CURRENCIES
        if code in rates_info.get("rates", {})
    ]
)
