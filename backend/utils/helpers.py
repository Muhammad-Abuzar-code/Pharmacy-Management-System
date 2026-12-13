from datetime import date
from decimal import Decimal, ROUND_HALF_UP


def days_until(target: date) -> int:
    return (target - date.today()).days


def is_expired(expiry_date: date) -> bool:
    return expiry_date < date.today()


def is_near_expiry(expiry_date: date, within_days: int) -> bool:
    return 0 <= days_until(expiry_date) <= within_days


def round_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def money_share(amount: Decimal, quantity: int, total: int, previous: int = 0) -> Decimal:
    """Allocate the difference between rounded cumulative amounts, preserving every cent."""
    return round_money(amount * (previous + quantity) / total) - round_money(amount * previous / total)
