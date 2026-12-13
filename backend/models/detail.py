from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any


@dataclass
class NamedItem:
    """A sale item or return item together with its medicine name and batch."""

    item: Any
    medicine_name: str
    batch_number: str
    expiry_date: date


@dataclass
class Returnable:
    """How much of one sale item was sold, already returned, and can still be returned (base units)."""

    sale_item_id: int
    medicine_name: str
    sold: int
    returned: int

    @property
    def left(self) -> int:
        return self.sold - self.returned


@dataclass
class StockRow:
    """Sellable and quarantined stock of one medicine; sellable is also split into boxes, strips and units."""

    medicine_id: int
    medicine_name: str
    sellable: int
    quarantined: int
    units_per_strip: int = 1
    strips_per_box: int = 1
    boxes: int = 0
    strips: int = 0
    units: int = 0


@dataclass
class SalesRow:
    """One line of a sales report: gross sold, returned (refunds) and net."""

    name: str
    gross: Decimal
    returned: Decimal

    @property
    def net(self) -> Decimal:
        return self.gross - self.returned
