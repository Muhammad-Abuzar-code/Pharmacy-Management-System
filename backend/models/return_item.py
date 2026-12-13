from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional


@dataclass
class ReturnItem:
    """Represents a row in the return_items table."""

    return_id: int
    sale_item_id: int
    total_base_quantity: int
    refund_amount: Decimal
    quantity_boxes: int = 0
    quantity_strips: int = 0
    quantity_units: int = 0
    return_item_id: Optional[int] = None
    created_at: Optional[datetime] = None
    resellable: bool = True
