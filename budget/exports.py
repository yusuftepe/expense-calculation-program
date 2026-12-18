"""Generate a user's monthly transaction files in memory."""
import csv
from io import BytesIO, StringIO

from openpyxl import Workbook

from budget import repository
from budget.money import to_lira


def monthly_files(conn, user_id, start, end, headers, income_label, expense_label, category_name):
    rows = []
    for income in repository.list_incomes(conn, user_id, start, end):
        rows.append((income.income_date, income_label, income.description, "", to_lira(income.amount_kurus)))
    for expense in repository.list_expenses(conn, user_id, start, end):
        rows.append((expense.expense_date, expense_label, expense.merchant,
                     category_name(expense.category), to_lira(expense.amount_kurus)))
    csv_buffer = StringIO(newline="")
    writer = csv.writer(csv_buffer)
    writer.writerow(headers)
    book = Workbook()
    sheet = book.active
    sheet.append(headers)
    for row in sorted(rows, key=lambda r: r[0]):
        writer.writerow([safe_csv(value) for value in row])
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    output = BytesIO()
    book.save(output)
    return csv_buffer.getvalue().encode("utf-8-sig"), output.getvalue()


def safe_csv(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value
