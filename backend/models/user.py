from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Optional


Role = Literal["admin", "cashier"]


@dataclass
class User:
    """Represents a row in the users table."""

    username: str
    password_hash: str
    role: Role
    full_name: Optional[str] = None
    is_active: bool = True
    license_number: Optional[str] = None
    counter_no: Optional[int] = None
    user_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
