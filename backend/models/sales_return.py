from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional


@dataclass
class SalesReturn:
    """Represents a row in the sales_returns table."""

    sale_id: int
    user_id: int
    reason: Optional[str] = None
    total_amount: Decimal = Decimal("0.00")
    return_id: Optional[int] = None
    return_date: Optional[datetime] = None
    created_at: Optional[datetime] = None
