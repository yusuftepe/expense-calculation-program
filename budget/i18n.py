"""User-interface translations.

``EN`` is the reference catalog. Every other language lives in ``budget/locales/<code>.py`` as a
``STRINGS`` dict with exactly the same keys and the same ``{placeholders}``. Missing keys fall
back to English, so a gap never crashes a page.
"""

from __future__ import annotations

import importlib
from functools import lru_cache
from typing import Any, NamedTuple

DEFAULT_LANGUAGE = "en"

# code -> name shown in the language selector (each in its own language)
LANGUAGES: dict[str, str] = {
    "en": "English",
    "fr": "Français",
    "de": "Deutsch",
    "ja": "日本語",
    "it": "Italiano",
    "es": "Español",
    "tr": "Türkçe",
}


class Msg(NamedTuple):
    """A translatable message reference that can be nested as a placeholder value."""

    key: str
    params: dict[str, Any] = {}


EN: dict[str, str] = {
    # --- app & navigation
    "edit": "Edit",
    "updated": "Changes saved.",
    "all_periods": "All months",
    "all_records": "Show all records",
    "export": "Export (TRY)",
    "type_label": "Type",
    "expired": "Session expired. Please log in again.",
    "storage_error": "Storage error. Please retry.",
    "record_changed": "Record changed. Reopen it to edit.",
    "missing_rate": "Rate unavailable. Select TRY.",
    "confirm_total": "Items total {items}, entered total {total}. Save again to confirm.",
    "app_name": "Smart Expense Analyzer",
    "nav_overview": "Overview",
    "nav_categories": "Categories",
    "nav_reports": "Reports",
    "nav_trend": "Spending Trend",
    "nav_history": "Past Months",
    "sign_up": "Sign Up",
    "log_in": "Log In",
    "log_out": "Log Out",
    "language": "Language",
    "currency": "Currency",
    "night_mode": "Night mode",
    "day_mode": "Day mode",
    "login_required_default": "Log in to see your personal data.",
    # --- greetings & dates
    "greeting_morning": "Good morning",
    "greeting_afternoon": "Good afternoon",
    "greeting_evening": "Good evening",
    "greeting_night": "Good night",
    "greeting_with_name": "{greeting}, {name}!",
    "greeting_alone": "{greeting}!",
    "istanbul_time": "{date} · Istanbul time",
    "month_year": "{month} {year}",
    "month_1": "January",
    "month_2": "February",
    "month_3": "March",
    "month_4": "April",
    "month_5": "May",
    "month_6": "June",
    "month_7": "July",
    "month_8": "August",
    "month_9": "September",
    "month_10": "October",
    "month_11": "November",
    "month_12": "December",
    # --- categories
    "cat_Food": "Food",
    "cat_Beverages": "Beverages",
    "cat_Cleaning": "Cleaning",
    "cat_Personal Care": "Personal Care",
    "cat_Health": "Health",
    "cat_Transportation": "Transportation",
    "cat_Restaurant & Cafe": "Restaurant & Cafe",
    "cat_Clothing": "Clothing",
    "cat_Electronics": "Electronics",
    "cat_Home & Living": "Home & Living",
    "cat_Pets": "Pets",
    "cat_Tobacco": "Tobacco",
    "cat_Stationery": "Stationery",
    # --- common table columns
    "col_expense_date": "Expense date",
    "col_store": "Store / business",
    "col_amount": "Amount",
    "col_category": "Category",
    "col_product": "Product",
    "col_total_spent": "Total spent",
    "col_rank": "#",
    "count_total": "{count} expense(s) · total {amount}",
    # --- overview: hero & sections
    "visitor_intro": "Track your incomes, expenses and receipts. Everything is stored locally on this computer.",
    "add_new_record": "Add a new record",
    "btn_scan": "Scan receipt",
    "btn_income": "Add income",
    "btn_manual": "Add expense manually",
    "login_to_add": "Log in or sign up to add records.",
    "close": "Close",
    "today_heading": "Check how much you spent today",
    "login_for_today": "Log in to see today's spending.",
    "spent_today": "Spent today · {date}",
    "month_heading": "Your spending this month",
    "login_for_month": "Log in to see this month's income, expenses and balance.",
    "card_income": "Total income",
    "card_expenses": "Total expenses",
    "card_balance": "Remaining balance",
    # --- overview: expense form
    "expense_date": "Expense date",
    "category": "Category",
    "choose_category": "Choose a category",
    "store_name": "Store / business name",
    "total_amount": "Total amount ({symbol})",
    "total_help": "Leave at 0 to use the sum of the item lines.",
    "item_lines": "**Item lines** · optional — add a row per product",
    "item_amount_col": "Amount ({symbol})",
    "save_expense": "Save expense",
    "expense_saved": "Expense saved: {merchant} · {amount}",
    "expense_already_saved": "This expense was already saved.",
    # --- overview: income form
    "income_date": "Income date",
    "amount": "Amount ({symbol})",
    "description": "Description",
    "description_placeholder": "e.g. Salary, scholarship, freelance work",
    "save_income": "Save income",
    "income_saved": "Income saved: {amount}",
    "income_already_saved": "This income was already saved.",
    # --- overview: receipt scanning
    "photo_source": "Photo source",
    "source_camera": "Camera",
    "source_upload": "Upload photo",
    "camera_hint": "No camera, or camera access blocked? Choose **{upload}** instead.",
    "upload_label": "Upload a photo of your receipt",
    "camera_label": "Take a photo of your receipt",
    "reading_receipt": "Reading the receipt on this computer…",
    "ocr_missing": "Text recognition (Tesseract) is not installed on this computer.",
    "ocr_failed": "The receipt text could not be read automatically.",
    "receipt_preview": "Receipt preview",
    "found_date": "date",
    "found_store": "store name",
    "found_total": "total",
    "found_items": "item lines",
    "ocr_found": "Read from the receipt: {found}. Please check and correct the fields, choose a category, then save.",
    "ocr_fill_by_hand": "{error} You can still fill in the details by hand.",
    "ocr_nothing": "No details could be recognised. Please fill in the fields by hand.",
    "ocr_bad_date": "The date read from the receipt ({date}) looks wrong, so today's date was used. Please check it.",
    # --- overview: recent records
    "recent_records": "Recent records",
    "tab_expenses": "Expenses",
    "tab_incomes": "Incomes",
    "no_expenses_yet": "No expenses yet.",
    "no_incomes_yet": "No incomes yet.",
    "details": "Details",
    "receipt_not_found": "Receipt photo not found.",
    "delete": "Delete",
    "confirm_delete_expense": "Delete **{merchant}** ({amount})?",
    "confirm_delete_income": "Delete income of **{amount}**?",
    "yes_delete": "Yes, delete",
    "expense_deleted": "Expense deleted.",
    "income_deleted": "Income deleted.",
    # --- categories page
    "login_for_categories": "Log in to see the expenses in each category.",
    "no_expenses_in_category": "No expenses in **{category}** yet.",
    # --- reports page
    "reports_breakdown": "Monthly spending breakdown by percentage",
    "login_for_reports": "Log in to see your reports.",
    "no_chart_data": "No expenses recorded this month yet, so there is nothing to chart.",
    "chart_total": "total",
    "top_products": "Top 5 products by spending",
    "no_item_lines": "No item lines recorded this month. Add products to an expense to see this table.",
    "top_stores": "Stores with the highest spending",
    "no_expenses_month": "No expenses recorded this month yet.",
    # --- trend page
    "group_by": "Group by",
    "day": "Day",
    "month": "Month",
    "date": "Date",
    "login_for_trend": "Log in to see how your spending changes over time.",
    "no_trend_data": "No expenses recorded yet. Add an expense to see your spending trend.",
    "money_spent_axis": "Money spent ({unit})",
    "spent": "Spent",
    "trend_caption_day": "{count} day(s) with spending · total {amount}. Hover over a bar for details.",
    "trend_caption_month": "{count} month(s) with spending · total {amount}. Hover over a bar for details.",
    # --- past months page
    "history_intro": "Pick a day to see the expenses recorded on that date.",
    "choose_date": "Choose a date",
    "type_date": "…or type a date (DD.MM.YYYY)",
    "type_date_placeholder": "e.g. 15.11.2026",
    "login_for_history": "Log in to look up your past expenses.",
    "invalid_date": "Invalid date. Please use the DD.MM.YYYY format, e.g. 05.11.2026.",
    "please_choose_date": "Please choose a date.",
    "expenses_on": "Expenses on {date}",
    "no_expenses_on": "No expenses recorded on {date}.",
    # --- log in / sign up
    "already_logged_in": "You are already logged in as **{name}**.",
    "go_to_overview": "Go to Overview",
    "welcome_back": "Welcome back",
    "login_intro": "Log in to see your incomes, expenses and reports.",
    "username": "Username",
    "password": "Password",
    "logged_in_as": "Logged in as {name}.",
    "no_account": "Don't have an account yet?",
    "create_account_link": "Create an account",
    "create_account": "Create your account",
    "signup_intro": "Your data is stored only on this computer.",
    "your_name": "Your name",
    "username_help": "3–30 characters: letters, digits, '.', '_' or '-'.",
    "password_help": "At least {count} characters.",
    "confirm_password": "Confirm password",
    "welcome_new": "Welcome, {name}! Your account is ready.",
    "have_account": "Already have an account?",
    "log_in_link": "Log in",
    "admin_logged_in": "Logged in as Admin (test account).",
    # --- validation errors
    "err_username_rule": "Username must be 3–30 characters: letters, digits, '.', '_' or '-'.",
    "err_name_required": "Please enter your name.",
    "err_name_too_long": "Name must be at most 50 characters.",
    "err_password_short": "Password must be at least {count} characters.",
    "err_password_long": "Password is too long (max 72 bytes).",
    "err_password_mismatch": "Passwords do not match.",
    "err_username_taken": "This username is already taken.",
    "err_bad_login": "Incorrect username or password.",
    "lbl_amount": "Amount",
    "lbl_total_amount": "Total amount",
    "lbl_amount_for": "Amount for '{name}'",
    "err_amount_whole": "{label} must be a whole number of minor units.",
    "err_amount_positive": "{label} must be greater than {zero}.",
    "err_amount_large": "{label} is unrealistically large.",
    "err_date_invalid": "Please enter a valid date.",
    "err_date_range": "Date must be between 2000 and 2100.",
    "err_store_required": "Please enter the store or business name.",
    "err_store_too_long": "Store name must be at most {count} characters.",
    "err_category_invalid": "Please choose a valid category.",
    "err_category_required": "Please choose a category.",
    "err_expense_date": "Please enter a valid expense date.",
    "err_income_date": "Please enter a valid income date.",
    "err_item_name_required": "Every item line needs a product name.",
    "err_receipt_type": "Receipt photo must be JPG, PNG or WEBP.",
    "err_receipt_size": "Receipt photo is too large (max 10 MB).",
    "err_line_name": "Item line {index}: please enter a product name.",
    "err_line_amount": "Item line {index} ('{name}'): please enter an amount.",
    "err_line_invalid": "Item line {index}: invalid amount.",
    "err_line_positive": "Item line {index} ('{name}'): amount must be above {zero}.",
    "err_total_positive": "Please enter a total amount greater than {zero}.",
    "err_not_image": "This file is not a readable image. Please use JPG, PNG or WEBP.",
    "err_image_pixels": "This photo is too large (max 40 megapixels).",
    "err_image_format": "Unsupported image format. Please use JPG, PNG or WEBP.",
    "err_photo_too_large": "This photo is too large (max 10 MB).",
    # --- monthly budgets (team feature) and login attempt limit
    "budget_heading": "Monthly budget limits",
    "budget_hint": "Set a monthly limit for the categories you want to track. Enter 0 to remove a limit.",
    "col_budget_limit": "Limit ({symbol})",
    "col_spent": "Spent",
    "col_remaining": "Remaining",
    "col_usage": "Usage",
    "save_budgets": "Save limits",
    "budgets_saved": "Budget limits saved.",
    "budget_exceeded": "Budget exceeded for {category}: {spent} spent of {limit}.",
    "err_budget_invalid": "Please enter a valid limit (0 or more).",
    "err_too_many_attempts": "Too many failed login attempts. Please try again in {seconds} seconds.",
    # --- exchange rates (team's TCMB scraper)
    "rates_heading": "Exchange rates",
    "rates_source_tcmb": "Source: Central Bank of the Republic of Türkiye (TCMB) · updated {time}",
    "rates_fallback": "Live rates could not be loaded, so the app's built-in fallback rates are shown.",
}


@lru_cache(maxsize=None)
def catalog(lang: str) -> dict[str, str]:
    """Strings for ``lang`` (English for unknown codes or missing locale files)."""
    if lang == DEFAULT_LANGUAGE or lang not in LANGUAGES:
        return EN
    module = importlib.import_module(f"budget.locales.{lang}")
    return {**EN, **module.STRINGS}


class _Defaults(dict):
    def __missing__(self, key: str) -> str:  # unknown placeholder -> keep it visible
        return "{" + key + "}"


def translate(lang: str, key: str, **params: Any) -> str:
    """Translated text for ``key``; nested :class:`Msg` values are translated too."""
    template = catalog(lang).get(key, EN.get(key, key))
    plain = {name: value for name, value in params.items() if not isinstance(value, Msg)}
    resolved = {
        name: translate(lang, value.key, **{**plain, **value.params})
        if isinstance(value, Msg)
        else value
        for name, value in params.items()
    }
    return template.format_map(_Defaults(resolved))


class AppError(ValueError):
    """A user-facing validation error that can be shown in any language.

    ``str(error)`` is the English text (with Turkish lira for amounts), which keeps logs and
    existing callers readable; the UI re-translates it with :func:`translate`.
    """

    def __init__(self, key: str, **params: Any) -> None:
        self.key = key
        self.params = params
        from budget.money import format_money  # local import avoids a cycle

        super().__init__(translate(DEFAULT_LANGUAGE, key, zero=format_money(0, "TRY"), **params))
