
import logging
from typing import Optional

import pyodbc

from backend.models.detail import StockRow
from backend.models.inventory_batch import InventoryBatch
from backend.repositories.inventory_repository import InventoryRepository
from backend.services.auth_service import AuthService, Session
from backend.utils.quantity import split_base
from backend.utils.db_errors import raise_friendly

log = logging.getLogger("medicalstore.stock")


class InventoryService:
    """Handles inventory-related operations and validation."""

    def __init__(
        self,
        connection: pyodbc.Connection,
        inventory_repository: Optional[InventoryRepository] = None
    ):
        self.connection = connection
        self.inventory_repository = (
            inventory_repository or InventoryRepository(connection)
        )

    def get_stock(self, medicine_id: int) -> list[InventoryBatch]:
        """Get all inventory batches belonging to a medicine."""

        if medicine_id <= 0:
            raise ValueError("A valid medicine ID is required.")

        return self.inventory_repository.get_by_medicine(medicine_id)

    def get_low_stock_alerts(
        self,
        threshold: Optional[int] = None
    ) -> list[InventoryBatch]:
        """
        Get inventory batches for medicines with low available stock.

        If threshold is provided, it is used as the stock limit.
        Otherwise, each medicine's minimum_stock value is used.
        """

        if threshold is not None and threshold < 0:
            raise ValueError("Stock threshold cannot be negative.")

        return self.inventory_repository.get_low_stock(threshold)

    def get_near_expiry_alerts(
        self,
        within_days: int
    ) -> list[InventoryBatch]:
        """Get batches expiring within the specified number of days."""

        if within_days < 0:
            raise ValueError("Number of days cannot be negative.")

        return self.inventory_repository.get_near_expiry(within_days)

    def get_expired_stock(self) -> list[InventoryBatch]:
        """Batches that expired before today and still have sellable stock."""
        return self.inventory_repository.get_expired()

    def get_stock_summary(self) -> list[StockRow]:
        """Sellable and quarantined stock per active medicine, with sellable split into boxes, strips and units."""
        rows = self.inventory_repository.get_stock_summary()
        for row in rows:
            boxes, strips, units = split_base(row.sellable, row.units_per_strip, row.strips_per_box)
            row.boxes = boxes
            row.strips = strips
            row.units = units
        return rows

    def quarantine(self, session: Session, batch_id: int, quantity: int, reason: str) -> None:
        """Admin-only: hold sellable stock back from sales."""
        self.change(session, "quarantine", batch_id, quantity, reason,
                    lambda: self.inventory_repository.quarantine(batch_id, quantity))

    def release(self, session: Session, batch_id: int, quantity: int, reason: str) -> None:
        """Admin-only: make quarantined stock sellable again."""
        self.change(session, "release", batch_id, quantity, reason,
                    lambda: self.inventory_repository.release(batch_id, quantity))

    def dispose(self, session: Session, batch_id: int, quantity: int, reason: str) -> None:
        """Admin-only: throw away quarantined stock."""
        self.change(session, "dispose", batch_id, quantity, reason,
                    lambda: self.inventory_repository.dispose(batch_id, quantity))

    def adjust(self, session: Session, batch_id: int, new_total: int, reason: str) -> None:
        """Admin-only: set a batch's total quantity (stock count correction)."""
        self.change(session, "adjust", batch_id, new_total, reason,
                    lambda: self.inventory_repository.adjust(batch_id, new_total),
                    allow_zero=True)

    def change(self, session: Session, name: str, batch_id: int, quantity: int, reason: str, action,
               allow_zero: bool = False) -> None:
        """Check admin, quantity and reason, run the repository call, then commit (or roll back)."""
        AuthService().require_admin(session)
        if not isinstance(quantity, int) or quantity < 0 or (quantity == 0 and not allow_zero):
            raise ValueError("Quantity must be a whole number greater than zero.")
        if reason is None or not reason.strip():
            raise ValueError("A reason is required.")
        try:
            action()
            self.connection.commit()
        except Exception as error:
            self.connection.rollback()
            raise_friendly(error)
        # There is no stock ledger table, so the reason is only written to the log.
        log.info("stock %s: batch %s, quantity %s, by user %s, reason: %s",
                 name, batch_id, quantity, session.user.user_id, reason.strip())
