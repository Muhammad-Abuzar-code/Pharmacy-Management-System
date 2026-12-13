from datetime import date
from decimal import Decimal

import pytest

from frontend import helpers


@pytest.fixture(autouse=True)
def dollar_symbol():
    helpers.set_currency_symbol("$")


def test_format_money_groups_thousands_and_keeps_two_decimals():
    assert helpers.format_money(Decimal("1234.5")) == "$1,234.50"


def test_format_money_puts_sign_before_symbol():
    assert helpers.format_money(Decimal("-5140")) == "-$5,140.00"


def test_format_money_can_drop_decimals():
    assert helpers.format_money(Decimal("15420.00"), decimals=0) == "$15,420"


def test_format_money_uses_configured_symbol():
    helpers.set_currency_symbol("Rs ")
    assert helpers.format_money(Decimal("10")) == "Rs 10.00"


@pytest.mark.parametrize("value, expected", [(Decimal("5.00"), "5%"), (Decimal("0.00"), "0%"), (Decimal("10"), "10%"),
                                             (Decimal("2.50"), "2.5%")])
def test_format_percent_trims_trailing_zeros(value, expected):
    assert helpers.format_percent(value) == expected


def test_parse_date_reads_day_first():
    assert helpers.parse_date("31/05/2025") == date(2025, 5, 31)


@pytest.mark.parametrize("raw", ["2025-05-31", "31/13/2025", "abc", ""])
def test_parse_date_rejects_other_formats(raw):
    with pytest.raises(ValueError):
        helpers.parse_date(raw)


def test_format_dates_handle_missing_value():
    assert helpers.format_date(None) == "—"
    assert helpers.format_date_long(date(2025, 5, 18)) == "May 18, 2025"


def test_pluralize():
    assert helpers.pluralize(1, "item") == "1 item"
    assert helpers.pluralize(3, "item") == "3 items"


@pytest.mark.parametrize("quantity, minimum, expected", [(0, 30, "Out of Stock"), (-2, 30, "Out of Stock"),
                                                          (29, 30, "Low Stock"), (30, 30, "In Stock"),
                                                          (100, 0, "In Stock")])
def test_stock_level(quantity, minimum, expected):
    assert helpers.stock_level(quantity, minimum) == expected


def test_matches_is_case_insensitive_across_fields():
    assert helpers.matches("NOVA", ["Amoxicillin", "Novartis"])
    assert not helpers.matches("pfizer", ["Amoxicillin", "Novartis"])


def test_matches_empty_query_matches_everything():
    assert helpers.matches("   ", ["anything"])


def test_export_csv_writes_headers_and_rows(tmp_path):
    target = tmp_path / "out.csv"
    helpers.export_csv(str(target), ["Name", "Price"], [["Paracetamol", "$7.49"]])
    assert target.read_text(encoding="utf-8").splitlines() == ["Name,Price", "Paracetamol,$7.49"]
