from decimal import Decimal

import pytest

from backend.utils.validators import money, positive_int, required_text, valid_id, valid_phone


def test_required_text_trims_and_returns():
    assert required_text("  Panadol  ", "Name", 20) == "Panadol"


@pytest.mark.parametrize("value", ["", "   ", None])
def test_required_text_rejects_empty(value):
    with pytest.raises(ValueError):
        required_text(value, "Name", 20)


def test_required_text_rejects_too_long():
    with pytest.raises(ValueError):
        required_text("x" * 21, "Name", 20)


def test_positive_int():
    assert positive_int(3, "Quantity") == 3
    for bad in (0, -1, 2.5, "3", True):
        with pytest.raises(ValueError):
            positive_int(bad, "Quantity")


def test_valid_id():
    assert valid_id(1, "medicine ID") == 1
    for bad in (0, -5, None, "1"):
        with pytest.raises(ValueError):
            valid_id(bad, "medicine ID")


@pytest.mark.parametrize("value, expected", [("12.5", "12.5"), (10, "10"), (Decimal("0"), "0"), ("3.00", "3.00")])
def test_money_accepts_two_decimals_or_less(value, expected):
    assert money(value, "Price") == Decimal(expected)


@pytest.mark.parametrize("value", ["abc", "-1", "1.234", "NaN", "Infinity"])
def test_money_rejects_bad_values(value):
    with pytest.raises(ValueError):
        money(value, "Price")


@pytest.mark.parametrize("value", ["0300-1234567", "+92 300 1234567", "(042) 111 2222"])
def test_phone_accepts_normal_numbers(value):
    assert valid_phone(value) == value


@pytest.mark.parametrize("value", ["", "abc1234567", "12345", "1" * 25])
def test_phone_rejects_bad_numbers(value):
    with pytest.raises(ValueError):
        valid_phone(value)
