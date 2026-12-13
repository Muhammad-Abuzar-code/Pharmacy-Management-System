from datetime import date
from decimal import Decimal, InvalidOperation


def is_positive_decimal(value: Decimal) -> bool:
    return value > Decimal("0")


def is_non_negative_int(value: int) -> bool:
    return isinstance(value, int) and value >= 0


def is_future_or_today(d: date) -> bool:
    return d >= date.today()


def parse_decimal(raw: str) -> Decimal:
    try:
        return Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid monetary/quantity value: {raw!r}") from exc


def required_text(value, name: str, max_length: int) -> str:
    """Return the text without spaces around it. It must not be empty or longer than max_length."""
    if value is None or not str(value).strip():
        raise ValueError(f"{name} is required.")
    text = str(value).strip()
    if len(text) > max_length:
        raise ValueError(f"{name} cannot exceed {max_length} characters.")
    return text


def positive_int(value, name: str) -> int:
    """Return a whole number above zero."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a whole number greater than zero.")
    return value


def valid_id(value, name: str) -> int:
    """Return a database id (a whole number above zero)."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"A valid {name} is required.")
    return value


def money(value, name: str) -> Decimal:
    """Return an amount of 0 or more with at most two decimals."""
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"{name} must be a number.") from exc
    if not amount.is_finite() or amount < Decimal("0"):
        raise ValueError(f"{name} must be 0 or more.")
    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError(f"{name} can have at most two decimals.")
    return amount


def valid_phone(value, name: str = "Phone") -> str:
    """Return a phone number: 7-20 digits, optionally with +, spaces, dashes or brackets."""
    text = required_text(value, name, 30)
    digits = 0
    for char in text:
        if char.isdigit():
            digits += 1
        elif char not in "+-() ":
            raise ValueError(f"{name} can only have digits, +, -, spaces and brackets.")
    if digits < 7 or digits > 20:
        raise ValueError(f"{name} must have between 7 and 20 digits.")
    return text
