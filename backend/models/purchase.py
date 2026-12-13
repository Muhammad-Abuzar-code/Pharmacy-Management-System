from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional


PaymentStatus = Literal["Unpaid", "Partial", "Paid"]


@dataclass
class Purchase:
    """Represents a row in the purchases table."""

    supplier_id: int
    user_id: int
    invoice_number: str
    purchase_date: date
    total_amount: Decimal
    payment_status: PaymentStatus
    purchase_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
