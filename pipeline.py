"""Refresh the retail warehouse from an Online Retail CSV."""

import argparse
import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
FIELDS = (
    "InvoiceNo", "StockCode", "Description", "Quantity",
    "InvoiceDate", "UnitPrice", "CustomerID", "Country",
)
DATE_FORMATS = ("%d/%m/%y %H:%M", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M", "%m/%d/%Y %H:%M")


def parse_row(row, date_format=None):
    invoice, stock, description, quantity, timestamp, price, customer, country = (
        (row[field] or "").strip() for field in FIELDS
    )
    if row.get(None) or any(value is None for value in row.values()):
        raise ValueError("incorrect number of fields")
    if not invoice or not stock or not country:
        raise ValueError("missing invoice, stock code, or country")
    if invoice.upper().startswith("C"):
        raise ValueError("canceled invoice")
    if len(invoice) > 32 or len(stock) > 32 or len(description) > 255 or len(country) > 100:
        raise ValueError("text exceeds warehouse column limit")
    units = int(quantity)
    if not 0 < units <= 2_147_483_647:
        raise ValueError("quantity outside supported range")
    if not customer:
        raise ValueError("missing customer")
    customer_number = Decimal(customer)
    if (not customer_number.is_finite() or not 0 < customer_number < 2**63
            or customer_number != customer_number.to_integral_value()):
        raise ValueError("invalid customer ID")
    amount = Decimal(price)
    if not amount.is_finite() or not 0 < amount < 10**9:
        raise ValueError("unit price outside supported range")
    normalized = amount.quantize(Decimal("0.0001"))
    if amount != normalized:
        raise ValueError("unit price has more than four decimal places")
    for pattern in (date_format,) if date_format else DATE_FORMATS:
        try:
            invoice_at = datetime.strptime(timestamp, pattern)
            break
        except ValueError:
            continue
    else:
        raise ValueError("invalid invoice date")
    if invoice_at.year < 1000:
        raise ValueError("invoice date outside MySQL range")
    customer_id = int(customer_number)
    identity = (invoice, stock, units, invoice_at.isoformat(), str(normalized), customer_id, country)
    sale_id = hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode("utf-8")).digest()
    return sale_id, invoice, stock, description, units, invoice_at, normalized, customer_id, country


def read_sales(path, rejects, date_format=None, encoding="utf-8-sig"):
    rows = []
    seen = set()
    counts = dict(source=0, duplicates=0, rejected=0)
    revenue = Decimal("0")
    writer = csv.writer(rejects)
    writer.writerow(["source_line", "reason", *FIELDS])
    with localcontext() as context, path.open(encoding=encoding, newline="") as source:
        context.prec = 50
        reader = csv.DictReader(source)
        if any(field not in (reader.fieldnames or []) for field in FIELDS):
            raise ValueError("CSV must contain all Online Retail columns")
        for record in reader:
            counts["source"] += 1
            try:
                sale = parse_row(record, date_format)
            except (ValueError, InvalidOperation) as error:
                counts["rejected"] += 1
                writer.writerow([reader.line_num, str(error), *(record[field] for field in FIELDS)])
                continue
            if sale[0] in seen:
                counts["duplicates"] += 1
                continue
            seen.add(sale[0])
            revenue += sale[4] * sale[6]
            rows.append(sale)
    if not rows:
        raise ValueError("input contains no valid sales")
    return rows, counts, revenue


def connect():
    import pymysql

    return pymysql.connect(
        host=os.getenv("RETAIL_DB_HOST", "127.0.0.1"),
        port=int(os.getenv("RETAIL_DB_PORT", "3306")),
        user=os.getenv("RETAIL_DB_USER", "retail"),
        password=os.environ["RETAIL_DB_PASSWORD"],
        database=os.getenv("RETAIL_DB_NAME", "retail"),
        charset="utf8mb4",
        binary_prefix=True,
    )


def refresh(connection, rows, revenue, directory, output):
    with connection.cursor() as cursor:
        cursor.execute("SELECT GET_LOCK(CONCAT(DATABASE(), ':retail_refresh'), 60)")
        if cursor.fetchone()[0] != 1:
            raise TimeoutError("could not acquire warehouse refresh lock")
        try:
            for statement in (ROOT / "schema.sql").read_text(encoding="utf-8").split(";"):
                if statement.strip():
                    cursor.execute(statement)
            for table in ("fact_sales", "dim_product", "dim_customer", "dim_country", "dim_date"):
                cursor.execute(f"DELETE FROM {table}")
            products = {}
            for row in rows:
                products.setdefault(row[2], row[3])
            dates = sorted({row[5].date() for row in rows})
            cursor.executemany("INSERT INTO dim_product VALUES (%s,%s)", sorted(products.items()))
            cursor.executemany("INSERT INTO dim_customer VALUES (%s)", sorted({row[7] for row in rows}))
            cursor.executemany("INSERT INTO dim_country VALUES (%s)", sorted({row[8] for row in rows}))
            cursor.executemany("INSERT INTO dim_date VALUES (%s,%s,%s)",
                               [(day, day.year, day.month) for day in dates])
            insert = "INSERT INTO fact_sales VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)"
            for start in range(0, len(rows), 5000):
                batch = rows[start:start + 5000]
                cursor.executemany(insert, [
                    (key, invoice, product, qty, timestamp, timestamp.date(), price, customer, country)
                    for key, invoice, product, _, qty, timestamp, price, customer, country in batch
                ])
            cursor.execute("SELECT COUNT(*), SUM(revenue) FROM sales_report")
            if cursor.fetchone() != (len(rows), revenue):
                raise ValueError("warehouse row count or revenue did not reconcile")
            export_reports(connection, directory)
            connection.commit()
            for file in directory.iterdir():
                file.replace(output / file.name)
        except BaseException:
            connection.rollback()
            raise
        finally:
            cursor.execute("SELECT RELEASE_LOCK(CONCAT(DATABASE(), ':retail_refresh'))")


def export_reports(connection, directory):
    import pymysql

    for view, order_by in (("sales_report", "invoice_at, invoice_no, stock_code"),
                           ("customer_rfm", "customer_id")):
        with connection.cursor(pymysql.cursors.SSCursor) as cursor:
            cursor.execute(f"SELECT * FROM {view} ORDER BY {order_by}")
            with (directory / f"{view}.csv").open("w", encoding="utf-8-sig", newline="") as file:
                writer = csv.writer(file)
                writer.writerow([column[0] for column in cursor.description])
                writer.writerows(cursor)


def run(source, output, date_format=None, encoding="utf-8-sig"):
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as temporary:
        directory = Path(temporary)
        with (directory / "rejected.csv").open("w", encoding="utf-8", newline="") as file:
            rows, counts, revenue = read_sales(source, file, date_format, encoding)
        if counts["source"] != len(rows) + counts["duplicates"] + counts["rejected"]:
            raise ValueError("source row counts did not reconcile")
        with connect() as connection:
            refresh(connection, rows, revenue, directory, output)
    return dict(counts, loaded=len(rows), revenue=str(revenue))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    parser.add_argument("--date-format", help="explicit Python strptime pattern for invoice dates")
    parser.add_argument("--encoding", default="utf-8-sig", help="input CSV encoding")
    arguments = parser.parse_args()
    print(json.dumps(run(arguments.source, arguments.output, arguments.date_format, arguments.encoding)))


if __name__ == "__main__":
    main()
