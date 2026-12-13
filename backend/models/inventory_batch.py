from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional


@dataclass
class InventoryBatch:
    """Represents a row in inventory_batches; stock is stored in base units."""

    medicine_id: int
    purchase_item_id: int
    batch_number: str
    expiry_date: date
    total_base_quantity: int
    quarantined_quantity: int = 0
    inventory_batch_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
