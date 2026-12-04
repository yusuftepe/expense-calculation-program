# Smart Expense Analyzer

A budget tracking web app that runs entirely on your own computer, built with Python and Streamlit.
You can record incomes and expenses, scan receipts with your camera (or upload a photo), read
them with the team's local OCR pipeline (RapidOCR, with Tesseract as a fallback), set monthly
budget limits, see today's TCMB exchange rates, and see categories, reports, a spending trend
and past days.

- **Language:** English · **Currency:** Turkish lira (₺) · **Dates:** DD.MM.YYYY · **Time zone:** Europe/Istanbul
- **Storage:** SQLite in the data directory (see the [root README](../README.md)), previously saved receipt photos in `data/receipts/<user_id>/`
- **Privacy:** your data never leaves the app. OCR runs locally and Streamlit usage statistics are turned off.
  The only outgoing request is for exchange rates (`https://www.tcmb.gov.tr/kurlar/today.xml`, at most
  once an hour); it carries no personal data.

## Features

| Page | What it does |
|---|---|
| **Overview** | Greeting by Istanbul time, **Scan receipt** (camera → upload fallback → OCR → review → save), **Add income**, **Add expense manually**, today's spending, this month's total income / expenses / remaining balance, a warning for every category whose monthly budget is exceeded, recent records with delete, today's TCMB exchange rates |
| **Categories** | The 13 categories (see below). Expenses are listed newest first |
| **Reports** | Pie chart of this month's spending by category, top 5 products, stores ranked by spending, and the **Monthly budget limits** table |
| **Spending Trend** | Horizontal bar chart (x = money spent in TL, y = date), grouped by **Day** or **Month** |
| **Past Months** | Expenses of a single chosen day (pick it or type it as DD.MM.YYYY) |
| **Sign Up / Log In** | Accounts with bcrypt-hashed passwords. Each account sees only its own data. After 5 wrong passwords for a username, logging in is paused for 60 seconds |

Notes:
- Logging in lasts until you close or refresh the browser tab. A refresh logs you out.
- You can delete records but not edit them. Deleting an expense also deletes its receipt photo.
- If the total is left at `0.00`, the sum of the item lines is used.

## Categories

Expenses use the team's 13 categories (names are translated into all 7 languages):

| Stored as | Turkish | | Stored as | Turkish |
|---|---|---|---|---|
| Food | Gıda | | Clothing | Giyim |
| Beverages | İçecek | | Electronics | Elektronik |
| Cleaning | Temizlik | | Home & Living | Ev & Yaşam |
| Personal Care | Kişisel Bakım | | Pets | Evcil Hayvan |
| Health | Sağlık | | Tobacco | Tütün |
| Transportation | Ulaşım | | Stationery | Kırtasiye |
| Restaurant & Cafe | Restoran & Kafe | | | |

A database created with the earlier 7 categories is converted automatically the first time the
app opens it: Food → Food, Cosmetics → Personal Care, Transportation → Transportation,
Clothing → Clothing, Technology → Electronics, Bills and Other → Home & Living. Item lines and
receipts are kept.

## Receipt scanning and OCR

Receipt reading uses the team's OCR/ML modules in `budget/ocr_ml/` (from the
expense-calculation-program project). Everything runs on this computer:

1. **Image processing** (OpenCV): the receipt is found and cropped, straightened, and cleaned
   (shadow, noise); several variants are tried and the reading whose item lines add up to the
   total is chosen.
2. **OCR**: RapidOCR (its models ship inside the Python package, nothing is downloaded). If
   RapidOCR is not installed, Tesseract with Turkish language data is used instead.
3. **Personal data masking**: card numbers, IBANs, Turkish ID numbers, phone numbers, e-mail
   addresses and customer names are masked in the recognised text. New scans use the receipt image in memory while the form is open. Saving the form stores the confirmed expense and items.
4. **Parsing and checking**: store name, date, total and item lines (quantity lines and
   discounts included) are read from Turkish receipt layouts and checked for consistency.
5. **Category suggestion**: the category of the products the most money went on is pre-selected
   in the form. If no product matches a category, the box is left empty for you to choose.

You can correct every field before saving. If OCR is not available, you can type the details by hand and save the expense.

## Monthly budget limits

At the bottom of **Reports**, enter a limit for any of the 13 categories for the current month
and press **Save limits**. The table shows the money spent, what remains and how much of the
limit is used; enter `0` to remove a limit. When a category goes over its limit, the
**Overview** page shows a warning such as *Budget exceeded for Food: ₺605.50 spent of ₺500.00*.
Limits are stored per account and per month.

## Exchange rates

The bottom of **Overview** shows today's USD, EUR and GBP rates against the lira, using the team's
TCMB scraper (`budget/scraper.py`, from the expense-calculation-program project):

- Rates are read from the Central Bank of the Republic of Türkiye's daily XML
  (`ForexSelling`) and cached for one hour, so all visitors share one request per hour.
- If TCMB cannot be reached, the scraper's built-in fallback rates are shown and the page says so.
- As in the team's project, the rates are shown for information only: amounts in the app are not
  converted (see *Language and currency*).
- TCMB answers in about 3.5 seconds, so the app uses the scraper with a 10-second timeout instead
  of its 3-second default (`budget/rates.py`). The section is drawn last, so a slow answer does not
  hold up the rest of the page.

## Language and currency

The two drop-downs on the right of the top bar choose the interface **language** (English,
Français, Deutsch, 日本語, Italiano, Español, Türkçe) and the **currency** (₺ TRY, € EUR, $ USD,
£ GBP, ¥ JPY). English and ₺ TRY are the defaults.

- The currency setting only changes the symbol and number format. **Amounts are never converted**:
  ₺150.00 becomes €150.00, and in yen it shows as ¥150 because yen has no decimals.
- Dates stay in DD.MM.YYYY and Istanbul time in every language. Category names are translated,
  but store and product names you typed are shown as entered.
- The choice is kept in the address bar (for example `http://localhost:8501/?lang=tr&cur=EUR`),
  so it survives page changes, logging out and browser refreshes. You can bookmark such a link.

## Setup on a clean Windows machine (PowerShell)

### 1. Install Python 3.11 (skip if already installed)

```powershell
winget install -e --id Python.Python.3.11
```

Close and reopen PowerShell afterwards. Check the installed version:

```powershell
py -3.11 --version
```

### 2. Create the virtual environment and install dependencies

Run these from the project folder:

```powershell
py -3.11 -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`requirements.txt` already contains the default OCR engine (RapidOCR with its bundled models)
and OpenCV, so receipts can be read after this step.

### 3. Install the Tesseract fallback (Turkish/English language data)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_ocr.ps1
```

The script installs Tesseract with `winget` into `C:\Program Files\Tesseract-OCR` and downloads
the standard `eng`, `tur` and `osd` language files (from `tesseract-ocr/tessdata`) into
`.\tessdata`. Tesseract is only used when RapidOCR is not available, and the team's Tesseract
tests need it. If Tesseract lives somewhere else, set its path before starting the app:

```powershell
$env:TESSERACT_CMD = "D:\Tools\Tesseract-OCR\tesseract.exe"
```

The app still works without OCR. You can type the receipt details by hand and save the expense.

## Run the app

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Then open **http://localhost:8501** in your browser. The server listens on `localhost` only
(see `.streamlit/config.toml`). Stop it with `Ctrl+C`.

Camera capture works on `localhost` once the browser is allowed to use the camera. If there is
no camera, or access is blocked, choose **Upload photo** in the Scan receipt panel.

## Run the tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The tests always use a temporary data folder, so they never touch your real `data/` database.
They include the team's own OCR, receipt-parser, personal-data and exchange-rate tests
(`tests/test_team_*.py`). No test goes online: the TCMB request is replaced by a fake answer or
fails as if offline.
Tests that need Tesseract with Turkish data are skipped automatically if it is not installed.

## Configuration (optional environment variables)

| Variable | Purpose | Default |
|---|---|---|
| `BUDGET_DATA_DIR` | Folder for the database and receipt photos | `.\data` |
| `BUDGET_TESSDATA_DIR` | Folder with `*.traineddata` files | `.\tessdata` |
| `TESSERACT_CMD` | Full path to `tesseract.exe` | auto-detected |
| `OCR_ENGINE` | `auto`, `rapidocr` or `tesseract` | `auto` (RapidOCR if installed) |
| `BUDGET_NOW` | Fake "now" (ISO datetime), **for testing only** | real time |

## Project structure

```
app.py               entry point: navigation + top bar
budget/              domain logic (no UI): config, money, timeutil, db, auth,
                     repository, reports, entry, ocr, ui (shared Streamlit helpers)
budget/ocr_ml/       the team's OCR/ML modules: image_processor, receipt_reader,
                     receipt_ocr, pii_redactor, receipt_parser, receipt_validator,
                     categorizer_ml, text_utils
budget/scraper.py    the team's TCMB exchange-rate scraper (rates.py uses it for Overview)
views/               one file per page
tests/               pytest unit tests + Streamlit AppTest end-to-end tests
scripts/setup_ocr.ps1
docs/plan.md         design and implementation plan
```

`data/`, `*.sqlite3`, `.env`, `.streamlit/secrets.toml`, `.venv/` and the downloaded
`tessdata/*.traineddata` are listed in `.gitignore`, so user data, receipt photos and local
secrets will not be committed by accident.
