# Expense Calculation Program

Python ve Streamlit ile gelir, gider, fiş ve bütçe takibi. Uygulamayı proje kökünden başlatın.

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## Klasörler

- `app.py` sayfaları açar. `views/` ekranları, `static/` ve `.streamlit/` görünüm ayarlarını içerir.
- `budget/` uygulamanın kayıt, hesap ve rapor işlemlerini yürütür.
- `tests/` uygulamanın testlerini içerir. Proje kökünde `python -m pytest` ile çalıştırılır.

## Commit kontrolleri

Bir kez kurun:

```sh
python -m pip install pre-commit
pre-commit install
```

Her commit'te `.gitignore`'daki dosyaların (`.venv`, `__pycache__`, `*.sqlite3`, `data/`…) Git takibine girmediği, 1 MB'tan büyük dosya ve özel anahtar eklenmediği kontrol edilir. GitHub Actions aynı kontrolleri ve testleri her PR'da ve `main`'e her push'ta çalıştırır. Dosyaları GitHub web arayüzünden yüklemeyin; web yüklemesi `.gitignore`'u dikkate almaz.

## Veriler

SQLite dosyası proje kökündeki `data/budget.sqlite3` yolunda, daha önce kaydedilen fiş görselleri `data/receipts/` altında bulunabilir. Yeni taramalarda yalnızca onaylanan harcama ve ürün bilgileri kaydedilir. Veri konumunu değiştirmek için `BUDGET_DATA_DIR` ayarlanabilir.

[Ayrıntılı kullanım kılavuzu](docs/streamlit.md)
