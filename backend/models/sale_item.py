from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional


@dataclass
class SaleItem:
    """Represents a row in the sale_items table."""

    sale_id: int
    inventory_batch_id: int
    units_per_strip_snapshot: int
    strips_per_box_snapshot: int
    total_base_quantity: int
    price_per_box: Decimal
    price_per_strip: Decimal
    price_per_unit: Decimal
    line_total: Decimal
    tax_percent: Decimal
    quantity_boxes: int = 0
    quantity_strips: int = 0
    quantity_units: int = 0
    discount_amount: Decimal = Decimal("0.00")
    tax_amount: Decimal = Decimal("0.00")
    sale_item_id: Optional[int] = None
    created_at: Optional[datetime] = None
