"""Seçilen ayın hareketlerini CSV ve Excel olarak hazırlar."""

import csv
from io import BytesIO, StringIO

from openpyxl import Workbook

from budget import repository
from budget.money import to_lira


def monthly_files(conn, user_id, start, end, headers, income_label, expense_label, category_name):
    rows = []
    for income in repository.list_incomes(conn, user_id, start, end):
        amount = to_lira(income.amount_kurus)
        rows.append((income.income_date, income_label, income.description, "", amount))

    for expense in repository.list_expenses(conn, user_id, start, end):
        amount = to_lira(expense.amount_kurus)
        category = category_name(expense.category)
        rows.append((expense.expense_date, expense_label, expense.merchant, category, amount))

    def transaction_date(row):
        return row[0]

    rows.sort(key=transaction_date)
    csv_buffer = StringIO(newline="")
    writer = csv.writer(csv_buffer)
    writer.writerow(headers)
    book = Workbook()
    sheet = book.active
    sheet.append(headers)

    # Mağaza adları ve açıklamalar formül olarak çalıştırılmamalı.
    for row in rows:
        csv_row = []
        for value in row:
            csv_row.append(safe_csv(value))
        writer.writerow(csv_row)
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"

    output = BytesIO()
    book.save(output)
    csv_data = csv_buffer.getvalue().encode("utf-8-sig")
    excel_data = output.getvalue()
    return csv_data, excel_data


def safe_csv(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value
