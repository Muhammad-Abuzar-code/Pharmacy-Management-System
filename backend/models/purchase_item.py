from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional


@dataclass
class PurchaseItem:
    """Represents a row in the purchase_items table."""

    purchase_id: int
    medicine_id: int
    units_per_strip_snapshot: int
    strips_per_box_snapshot: int
    total_base_quantity: int
    purchase_price_per_base_unit: Decimal
    line_total: Decimal
    quantity_boxes: int = 0
    quantity_strips: int = 0
    quantity_units: int = 0
    purchase_item_id: Optional[int] = None
    created_at: Optional[datetime] = None
    purchase_price_per_unit: Optional[Decimal] = None
    purchase_price_per_strip: Optional[Decimal] = None
    purchase_price_per_box: Optional[Decimal] = None

    def prices(self):
        """Old invoices have only the base unit cost and the original pack sizes."""
        unit = self.purchase_price_per_unit or self.purchase_price_per_base_unit
        strip = self.purchase_price_per_strip or unit * self.units_per_strip_snapshot
        box = self.purchase_price_per_box or strip * self.strips_per_box_snapshot
        return unit, strip, box
