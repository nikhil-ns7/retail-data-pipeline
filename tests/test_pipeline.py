import csv
from decimal import Decimal
import io
from pathlib import Path

from pipeline import parse_row, read_sales


SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample.csv"


def test_sample_reconciles_with_fractional_unit_prices():
    rejected = io.StringIO()
    rows, counts, revenue = read_sales(SAMPLE, rejected)
    assert len(rows) == 4
    assert counts == {"source": 7, "duplicates": 1, "rejected": 2}
    assert revenue == Decimal("22.8750")
    rejected.seek(0)
    assert [row["reason"] for row in csv.DictReader(rejected)] == [
        "canceled invoice", "missing customer"
    ]


def test_explicit_date_format_controls_ambiguous_dates():
    with SAMPLE.open(newline="") as file:
        row = next(csv.DictReader(file))
    assert parse_row(row, "%d/%m/%y %H:%M")[5].month == 12
    assert parse_row(row, "%m/%d/%y %H:%M")[5].month == 1
