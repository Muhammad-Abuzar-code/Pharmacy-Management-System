from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional


PaymentMethod = Literal["Cash", "Card", "Online"]


@dataclass
class Sale:
    """Represents a row in the sales table."""

    user_id: int
    subtotal: Decimal
    total_amount: Decimal
    payment_method: PaymentMethod
    customer_id: Optional[int] = None
    sale_date: Optional[datetime] = None
    discount: Decimal = Decimal("0.00")
    tax_amount: Decimal = Decimal("0.00")
    sale_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
