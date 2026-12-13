import csv
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Optional

# Placeholder parent id for line items; the service assigns the real id when saving.
UNSAVED_ID = 0

DATE_INPUT_FORMAT = "%d/%m/%Y"

_currency_symbol = "$"


def set_currency_symbol(symbol: str) -> None:
    global _currency_symbol
    _currency_symbol = symbol


def format_money(amount: Decimal, decimals: int = 2) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}{_currency_symbol}{abs(amount):,.{decimals}f}"


def format_percent(value: Decimal) -> str:
    return f"{format(value.normalize(), 'f')}%"


def format_date(value: Optional[date]) -> str:
    return value.strftime("%Y-%m-%d") if value else "—"


def format_date_long(value: Optional[date]) -> str:
    return value.strftime("%b %d, %Y") if value else "—"


def parse_date(raw: str) -> date:
    try:
        return datetime.strptime(raw.strip(), DATE_INPUT_FORMAT).date()
    except ValueError as exc:
        raise ValueError("Enter the date as DD/MM/YYYY.") from exc


def pluralize(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def stock_level(quantity: int, minimum_stock: int) -> str:
    if quantity <= 0:
        return "Out of Stock"
    return "Low Stock" if quantity < minimum_stock else "In Stock"


def matches(query: str, values: Iterable[str]) -> bool:
    """True when the query appears (case-insensitively) in any of the values."""
    needle = query.strip().lower()
    return not needle or any(needle in value.lower() for value in values)


def export_csv(path: str, headers: list[str], rows: list[list[str]]) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        writer.writerows(rows)
