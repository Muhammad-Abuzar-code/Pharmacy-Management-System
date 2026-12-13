from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional


SupplierPaymentMethod = Literal["Cash", "Bank Transfer", "Cheque", "Online"]


@dataclass
class SupplierPayment:
    """Represents a row in the supplier_payments table."""

    purchase_id: int
    user_id: int
    amount: Decimal
    payment_date: date
    payment_method: SupplierPaymentMethod
    reference_note: Optional[str] = None
    payment_id: Optional[int] = None
    created_at: Optional[datetime] = None
