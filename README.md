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

## Veriler

SQLite dosyası proje kökündeki `data/budget.sqlite3` yolunda, daha önce kaydedilen fiş görselleri `data/receipts/` altında bulunabilir. Yeni taramalarda yalnızca onaylanan harcama ve ürün bilgileri kaydedilir. Veri konumunu değiştirmek için `BUDGET_DATA_DIR` ayarlanabilir.

[Ayrıntılı kullanım kılavuzu](docs/streamlit.md)
