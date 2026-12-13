from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class Supplier:
    """Represents a row in the suppliers table."""

    name: str
    phone: Optional[str] = None
    address: Optional[str] = None
    company: Optional[str] = None
    contact_person: Optional[str] = None
    is_active: bool = True
    supplier_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
