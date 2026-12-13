
from datetime import date
from typing import Optional

from backend.database.base import BaseRepository
from backend.models.detail import StockRow
from backend.models.inventory_batch import InventoryBatch


class InventoryRepository(BaseRepository):
    """Handles inventory batches and their available stock."""

    @staticmethod
    def _map_batch(row) -> InventoryBatch:
        """Convert a SQL Server row into an InventoryBatch object."""
        return InventoryBatch(
            inventory_batch_id=row.inventory_batch_id,
            medicine_id=row.medicine_id,
            purchase_item_id=row.purchase_item_id,
            batch_number=row.batch_number,
            expiry_date=row.expiry_date,
            total_base_quantity=row.total_base_quantity,
            quarantined_quantity=row.quarantined_quantity,
            created_at=row.created_at,
            updated_at=row.updated_at
        )

    def get_by_medicine(self, medicine_id: int) -> list[InventoryBatch]:
        if medicine_id <= 0:
            raise ValueError("A valid medicine ID is required.")

        query = """
            SELECT
                inventory_batch_id,
                medicine_id,
                purchase_item_id,
                batch_number,
                expiry_date,
                total_base_quantity,
                quarantined_quantity,
                created_at,
                updated_at
            FROM inventory_batches
            WHERE medicine_id = ?
            ORDER BY expiry_date ASC, inventory_batch_id ASC
        """

        cursor = self._execute(query, (medicine_id,))
        return [self._map_batch(row) for row in cursor.fetchall()]

    def get_by_medicine_fefo(self, medicine_id: int) -> list[InventoryBatch]:
        """
        Get usable batches in FEFO order.

        FEFO = First Expiry, First Out.
        Expired batches and batches without available stock are excluded.
        """
        if medicine_id <= 0:
            raise ValueError("A valid medicine ID is required.")

        query = "EXEC dbo.StoreAvailableBatches ?"

        cursor = self._execute(query, (medicine_id,))
        return [self._map_batch(row) for row in cursor.fetchall()]

    def get_low_stock(self, threshold: Optional[int] = None) -> list[InventoryBatch]:
        """
        Return batches belonging to medicines whose total available
        stock is at or below the specified threshold.

        If threshold is None, each medicine's minimum_stock is used.
        """
        if threshold is not None and threshold < 0:
            raise ValueError("Stock threshold cannot be negative.")

        query = """
            WITH medicine_stock AS (
                SELECT
                    medicine_id,
                    SUM(CASE WHEN expiry_date >= CAST(GETDATE() AS DATE)
                             THEN total_base_quantity - quarantined_quantity ELSE 0 END)
                        AS available_stock
                FROM inventory_batches
                GROUP BY medicine_id
            )
            SELECT
                ib.inventory_batch_id,
                ib.medicine_id,
                ib.purchase_item_id,
                ib.batch_number,
                ib.expiry_date,
                ib.total_base_quantity,
                ib.quarantined_quantity,
                ib.created_at,
                ib.updated_at
            FROM inventory_batches AS ib
            INNER JOIN medicines AS m
                ON ib.medicine_id = m.medicine_id
            INNER JOIN medicine_stock AS ms
                ON ib.medicine_id = ms.medicine_id
            WHERE m.is_active = 1 AND ms.available_stock <= COALESCE(?, m.minimum_stock)
            ORDER BY ib.medicine_id, ib.expiry_date ASC
        """

        cursor = self._execute(query, (threshold,))
        return [self._map_batch(row) for row in cursor.fetchall()]

    def get_near_expiry(self, within_days: int) -> list[InventoryBatch]:
        """
        Return batches expiring within the given number of days.
        Already expired batches are listed separately by get_expired.
        """
        if within_days < 0:
            raise ValueError("Number of days cannot be negative.")

        query = """
            SELECT
                inventory_batch_id,
                medicine_id,
                purchase_item_id,
                batch_number,
                expiry_date,
                total_base_quantity,
                quarantined_quantity,
                created_at,
                updated_at
            FROM inventory_batches
            WHERE expiry_date >= CAST(GETDATE() AS DATE)
              AND expiry_date <= DATEADD(
                DAY, ?, CAST(GETDATE() AS DATE)
            )
              AND total_base_quantity > quarantined_quantity
            ORDER BY expiry_date ASC
        """

        cursor = self._execute(query, (within_days,))
        return [self._map_batch(row) for row in cursor.fetchall()]

    def create_or_top_up(self, batch: InventoryBatch) -> int:
        """
        Create a batch or add stock to an existing batch linked
        to the same purchase item.

        The SQL schema allows only one inventory batch per purchase_item_id.
        """
        if batch.medicine_id <= 0:
            raise ValueError("A valid medicine ID is required.")

        if batch.purchase_item_id <= 0:
            raise ValueError("A valid purchase item ID is required.")

        if not batch.batch_number or not batch.batch_number.strip():
            raise ValueError("Batch number is required.")

        if not isinstance(batch.expiry_date, date):
            raise ValueError("A valid expiry date is required.")

        if batch.total_base_quantity <= 0:
            raise ValueError("Quantity must be greater than zero.")

        if batch.quarantined_quantity < 0:
            raise ValueError("Quarantined quantity cannot be negative.")

        if batch.quarantined_quantity > batch.total_base_quantity:
            raise ValueError(
                "Quarantined quantity cannot exceed total quantity."
            )

        try:
            cursor = self.connection.cursor()

            # Lock the purchase-item batch record to prevent
            # concurrent creation or top-up for the same purchase item.
            cursor.execute(
                """
                SELECT
                    inventory_batch_id,
                    medicine_id,
                    batch_number,
                    expiry_date
                FROM inventory_batches WITH (UPDLOCK, HOLDLOCK)
                WHERE purchase_item_id = ?
                """,
                (batch.purchase_item_id,)
            )

            existing = cursor.fetchone()

            if existing is not None:
                # Do not allow a purchase item to be linked to
                # a different medicine or batch.
                if (
                    existing.medicine_id != batch.medicine_id
                    or existing.batch_number != batch.batch_number.strip()
                    or existing.expiry_date != batch.expiry_date
                ):
                    raise ValueError(
                        "This purchase item is already linked to "
                        "a different inventory batch."
                    )

                cursor.execute(
                    """
                    UPDATE inventory_batches
                    SET
                        total_base_quantity = total_base_quantity + ?,
                        quarantined_quantity = quarantined_quantity + ?,
                        updated_at = SYSUTCDATETIME()
                    WHERE inventory_batch_id = ?
                    """,
                    (
                        batch.total_base_quantity,
                        batch.quarantined_quantity,
                        existing.inventory_batch_id
                    )
                )

                inventory_batch_id = existing.inventory_batch_id

            else:
                cursor.execute(
                    """
                    INSERT INTO inventory_batches (
                        medicine_id,
                        purchase_item_id,
                        batch_number,
                        expiry_date,
                        total_base_quantity,
                        quarantined_quantity
                    )
                    OUTPUT INSERTED.inventory_batch_id
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        batch.medicine_id,
                        batch.purchase_item_id,
                        batch.batch_number.strip(),
                        batch.expiry_date,
                        batch.total_base_quantity,
                        batch.quarantined_quantity
                    )
                )

                inventory_batch_id = cursor.fetchone()[0]

            self.connection.commit()
            return inventory_batch_id

        except Exception:
            self.connection.rollback()
            raise

    def deduct_quantity(
        self,
        inventory_batch_id: int,
        quantity: int
    ) -> None:
        """Deduct available stock from an inventory batch. Does not commit: the service does."""

        if inventory_batch_id <= 0:
            raise ValueError("A valid inventory batch ID is required.")

        if quantity <= 0:
            raise ValueError("Deduction quantity must be greater than zero.")

        cursor = self.connection.cursor()

        cursor.execute(
            """
            UPDATE inventory_batches
            SET
                total_base_quantity = total_base_quantity - ?,
                updated_at = SYSUTCDATETIME()
            WHERE inventory_batch_id = ?
              AND expiry_date >= CAST(GETDATE() AS DATE)
              AND total_base_quantity - quarantined_quantity >= ?
            """,
            (quantity, inventory_batch_id, quantity)
        )

        if cursor.rowcount == 0:
            cursor.execute(
                """
                SELECT inventory_batch_id
                FROM inventory_batches
                WHERE inventory_batch_id = ?
                """,
                (inventory_batch_id,)
            )

            if cursor.fetchone() is None:
                raise LookupError("Inventory batch was not found.")

            raise ValueError("Insufficient available stock or expired batch.")

    def add_quantity(
        self,
        inventory_batch_id: int,
        quantity: int
    ) -> None:
        """Restore stock to a batch after an accepted sales return. Does not commit: the service does."""

        if inventory_batch_id <= 0:
            raise ValueError("A valid inventory batch ID is required.")

        if quantity <= 0:
            raise ValueError("Addition quantity must be greater than zero.")

        cursor = self._execute(
            """
            UPDATE inventory_batches
            SET
                total_base_quantity = total_base_quantity + ?,
                updated_at = SYSUTCDATETIME()
            WHERE inventory_batch_id = ?
            """,
            (quantity, inventory_batch_id)
        )

        if cursor.rowcount == 0:
            raise LookupError("Inventory batch was not found.")

    def check_updated(self, cursor, inventory_batch_id: int, message: str) -> None:
        """After a guarded UPDATE: if no row changed, say why (missing batch or failed guard)."""
        if cursor.rowcount > 0:
            return
        found = self._execute(
            "SELECT inventory_batch_id FROM inventory_batches WHERE inventory_batch_id = ?",
            (inventory_batch_id,)
        )
        if found.fetchone() is None:
            raise LookupError("Inventory batch was not found.")
        raise ValueError(message)

    def check_batch_and_quantity(self, inventory_batch_id: int, quantity: int) -> None:
        if inventory_batch_id <= 0:
            raise ValueError("A valid inventory batch ID is required.")
        if quantity <= 0:
            raise ValueError("Quantity must be greater than zero.")

    # The methods below never commit. The service commits or rolls back.

    def quarantine(self, inventory_batch_id: int, quantity: int) -> None:
        """Move sellable stock into quarantine."""
        self.check_batch_and_quantity(inventory_batch_id, quantity)
        cursor = self._execute(
            """
            UPDATE inventory_batches
            SET
                quarantined_quantity = quarantined_quantity + ?,
                updated_at = SYSUTCDATETIME()
            WHERE inventory_batch_id = ?
              AND total_base_quantity - quarantined_quantity >= ?
            """,
            (quantity, inventory_batch_id, quantity)
        )
        self.check_updated(cursor, inventory_batch_id, "Not enough sellable stock to quarantine.")

    def release(self, inventory_batch_id: int, quantity: int) -> None:
        """Move quarantined stock back to sellable. The total does not change."""
        self.check_batch_and_quantity(inventory_batch_id, quantity)
        cursor = self._execute(
            """
            UPDATE inventory_batches
            SET
                quarantined_quantity = quarantined_quantity - ?,
                updated_at = SYSUTCDATETIME()
            WHERE inventory_batch_id = ?
              AND quarantined_quantity >= ?
            """,
            (quantity, inventory_batch_id, quantity)
        )
        self.check_updated(cursor, inventory_batch_id, "Not enough quarantined stock to release.")

    def dispose(self, inventory_batch_id: int, quantity: int) -> None:
        """Remove quarantined stock for good (damaged or expired)."""
        self.check_batch_and_quantity(inventory_batch_id, quantity)
        cursor = self._execute(
            """
            UPDATE inventory_batches
            SET
                total_base_quantity = total_base_quantity - ?,
                quarantined_quantity = quarantined_quantity - ?,
                updated_at = SYSUTCDATETIME()
            WHERE inventory_batch_id = ?
              AND quarantined_quantity >= ?
            """,
            (quantity, quantity, inventory_batch_id, quantity)
        )
        self.check_updated(cursor, inventory_batch_id, "Not enough quarantined stock to dispose.")

    def adjust(self, inventory_batch_id: int, new_total: int) -> None:
        """Set the batch total (for example after a stock count)."""
        if inventory_batch_id <= 0:
            raise ValueError("A valid inventory batch ID is required.")
        if new_total < 0:
            raise ValueError("Total quantity cannot be negative.")
        cursor = self._execute(
            """
            UPDATE inventory_batches
            SET
                total_base_quantity = ?,
                updated_at = SYSUTCDATETIME()
            WHERE inventory_batch_id = ?
              AND quarantined_quantity <= ?
            """,
            (new_total, inventory_batch_id, new_total)
        )
        self.check_updated(cursor, inventory_batch_id, "The new total cannot be less than the quarantined quantity.")

    def is_batch_expired(self, inventory_batch_id: int) -> bool:
        row = self._execute(
            "SELECT CASE WHEN expiry_date < CAST(GETDATE() AS DATE) THEN 1 ELSE 0 END "
            "FROM inventory_batches WHERE inventory_batch_id = ?", (inventory_batch_id,)
        ).fetchone()
        if row is None:
            raise LookupError("Inventory batch was not found.")
        return bool(row[0])

    def add_quarantined_quantity(self, inventory_batch_id: int, quantity: int) -> None:
        """Put returned stock back into the batch, but straight into quarantine (not resellable)."""
        self.check_batch_and_quantity(inventory_batch_id, quantity)
        cursor = self._execute(
            """
            UPDATE inventory_batches
            SET
                total_base_quantity = total_base_quantity + ?,
                quarantined_quantity = quarantined_quantity + ?,
                updated_at = SYSUTCDATETIME()
            WHERE inventory_batch_id = ?
            """,
            (quantity, quantity, inventory_batch_id)
        )
        self.check_updated(cursor, inventory_batch_id, "Could not add the quantity.")

    def get_expired(self) -> list[InventoryBatch]:
        """Batches that expired before today and still have sellable stock."""
        query = """
            SELECT
                inventory_batch_id,
                medicine_id,
                purchase_item_id,
                batch_number,
                expiry_date,
                total_base_quantity,
                quarantined_quantity,
                created_at,
                updated_at
            FROM inventory_batches
            WHERE expiry_date < CAST(GETDATE() AS DATE)
              AND total_base_quantity - quarantined_quantity > 0
            ORDER BY expiry_date ASC, inventory_batch_id ASC
        """
        cursor = self._execute(query)
        return [self._map_batch(row) for row in cursor.fetchall()]

    def get_stock_summary(self) -> list[StockRow]:
        """Sellable and quarantined base units for each active medicine (zero if it has no batches)."""
        query = "EXEC dbo.StoreStockSummary"
        cursor = self._execute(query)
        rows = []
        for row in cursor.fetchall():
            rows.append(StockRow(
                medicine_id=row.medicine_id,
                medicine_name=row.name,
                sellable=int(row.sellable),
                quarantined=int(row.quarantined),
                units_per_strip=row.units_per_strip,
                strips_per_box=row.strips_per_box
            ))
        return rows
