# Budget Tracker – Design & Implementation Plan

**Goal:** A fully local, English-language Streamlit budget tracker with accounts, income/expense
entry, receipt scanning (camera/upload + local Tesseract OCR), categories, reports, a spending
trend chart and a past-day lookup.

**Architecture:** `app.py` builds a hidden `st.navigation` and renders a custom top bar
(page links left, auth controls right). Pure-Python domain modules in `budget/` (SQLite
repository scoped by `user_id`, money in integer kuruş, Istanbul-time helpers, report
aggregations, OCR parsing) are unit-tested independently of the UI; pages live in `views/`
and are covered by Streamlit `AppTest`.

**Tech stack:** Python 3.11, Streamlit 1.68, SQLite (stdlib), bcrypt, Plotly, pandas, Pillow,
pytesseract + Tesseract 5.4 (`eng` + `tur` traineddata in `./tessdata`), pytest.

## Decisions (from the user)
- Everything in English (UI, code, README); currency TRY (₺), dates DD.MM.YYYY, TZ Europe/Istanbul.
- Login lives in Streamlit session state only: a browser refresh logs the user out.
- Users may delete their own incomes/expenses (deleting an expense deletes its receipt photo). No edit.
- Fully local: no remote repo, push, deploy or tunnel.

## Decisions (mine)
- Nav pages: Overview, Categories, Reports, Spending Trend, Past Months (+ hidden Log In / Sign Up).
- Categories: Food, Cosmetics, Transportation, Bills, Clothing, Technology, Other.
- Income: date, amount, description. Expense: date, merchant, category, total, optional item lines (name, amount).
- "Today"/"this month" use the expense/income **date**, evaluated in Istanbul time.
- Double-submit protection: every form carries an idempotency key (UUID in session state); the DB
  has a UNIQUE column, so a replayed submit returns the existing row instead of inserting.
- Data dir defaults to `./data` (DB + `receipts/<user_id>/`); override with `BUDGET_DATA_DIR`
  (tests use a temp dir). `BUDGET_NOW` (ISO datetime) overrides "now" for testing only.
- Money format in UI: `₺1,234.56`. OCR amount parser accepts `1.234,56`, `12,50`, `12.50`.

## Files
| Path | Responsibility |
|---|---|
| `budget/config.py` | paths, categories, timezone, env overrides |
| `budget/timeutil.py` | `now_istanbul()`, `greeting(dt)`, `format_date`, `parse_date`, `month_bounds` |
| `budget/money.py` | `to_kurus`, `format_try`, `parse_amount_text` |
| `budget/db.py` | `connect(path)`, schema |
| `budget/auth.py` | `register_user`, `authenticate` (bcrypt) |
| `budget/repository.py` | user-scoped CRUD for incomes, expenses, items, receipts |
| `budget/reports.py` | totals, category breakdown, top items, top merchants, trend series, day list |
| `budget/ocr.py` | `ocr_available()`, `run_ocr(image) -> str`, `parse_receipt(text) -> ParsedReceipt` |
| `budget/receipts.py` | save/load/delete receipt images on disk |
| `budget/ui.py` | session helpers, top bar, CSS, login-required notice |
| `views/*.py` | one module per page |
| `tests/` | unit + AppTest suites, sample receipt generator |

## Stages (each ends with its tests green before moving on)
1. **Skeleton:** config, top bar, five pages with placeholders, AppTest smoke test.
2. **Data & auth:** schema, register/login/logout, repository scoped by `user_id`;
   tests: isolation between two users, persistence across reconnect, password hashing.
3. **Entry & receipts:** income form, manual expense form with item lines, Scan receipt
   (camera + upload fallback), preview, OCR prefill, editable confirm, image stored and linked,
   idempotent submit; tests: OCR parser, upload→confirm flow, double submit, delete cascade.
   *(OCR module + parser tests + sample receipt generator delegated to a Sonnet subagent.)*
4. **Analytics pages:** greeting, today/month cards, categories tables, pie + top-5 items +
   merchants, Day/Month trend (x = TL, y = date), Past Months day filter; tests: month and
   Istanbul-midnight boundaries, aggregations, empty states, invalid dates.
5. **Polish & delivery:** styling, full test run, live localhost walk-through, README, .gitignore.

## Review focus
- Expense entered at 23:30 Istanbul time on the last day of the month must count for that day/month.
- Amounts like `0,1` + `0,2` must sum to exactly ₺0.30 (integer kuruş).
- A user ID guessed in a receipt/expense lookup must not return another user's data.
- Clicking Save twice (rerun with same form) must create one expense.
- Pages must render with zero data and for logged-out visitors without exceptions.
