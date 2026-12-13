from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional


@dataclass
class Medicine:
    """Represents a row in the medicines table."""

    name: str
    units_per_strip: int
    strips_per_box: int
    selling_price_per_unit: Decimal
    selling_price_per_strip: Decimal
    selling_price_per_box: Decimal
    category_id: Optional[int] = None
    manufacturer: Optional[str] = None
    tax_percent: Decimal = Decimal("0.00")
    minimum_stock: int = 0
    prescription_required: bool = False
    is_active: bool = True
    medicine_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
