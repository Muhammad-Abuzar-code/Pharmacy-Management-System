
from typing import Optional

from backend.database.base import BaseRepository
from backend.models.detail import NamedItem
from backend.models.purchase import Purchase
from backend.models.purchase_item import PurchaseItem


def escape_like(text: str) -> str:
    """Make %, _ and [ match themselves in LIKE ... ESCAPE backslash (the backslash is escaped first)."""
    text = text.replace("\\", "\\\\")
    text = text.replace("%", "\\%")
    text = text.replace("_", "\\_")
    text = text.replace("[", "\\[")
    return text


class PurchaseRepository(BaseRepository):
    """Handles database operations for purchases and purchase items."""

    @staticmethod
    def _map_purchase(row) -> Purchase:
        """Convert a database row into a Purchase object."""
        return Purchase(
            supplier_id=row.supplier_id,
            user_id=row.user_id,
            invoice_number=row.invoice_number,
            purchase_date=row.purchase_date,
            total_amount=row.total_amount,
            payment_status=row.payment_status,
            purchase_id=row.purchase_id,
            created_at=row.created_at,
            updated_at=row.updated_at
        )

    @staticmethod
    def _map_purchase_item(row) -> PurchaseItem:
        """Convert a database row into a PurchaseItem object."""
        return PurchaseItem(
            purchase_id=row.purchase_id,
            medicine_id=row.medicine_id,
            quantity_boxes=row.quantity_boxes,
            quantity_strips=row.quantity_strips,
            quantity_units=row.quantity_units,
            units_per_strip_snapshot=row.units_per_strip_snapshot,
            strips_per_box_snapshot=row.strips_per_box_snapshot,
            total_base_quantity=row.total_base_quantity,
            purchase_price_per_base_unit=row.purchase_price_per_base_unit,
            purchase_price_per_unit=getattr(row, "purchase_price_per_unit", None),
            purchase_price_per_strip=getattr(row, "purchase_price_per_strip", None),
            purchase_price_per_box=getattr(row, "purchase_price_per_box", None),
            line_total=row.line_total,
            purchase_item_id=row.purchase_item_id,
            created_at=row.created_at
        )

    def get_all(self) -> list[Purchase]:
        """Retrieve all purchases, newest first."""

        query = """
            SELECT
                purchase_id,
                supplier_id,
                user_id,
                invoice_number,
                purchase_date,
                total_amount,
                payment_status,
                created_at,
                updated_at
            FROM purchases
            ORDER BY purchase_date DESC, purchase_id DESC
        """

        cursor = self._execute(query)

        return [
            self._map_purchase(row)
            for row in cursor.fetchall()
        ]

    def get_by_supplier(self, supplier_id: int) -> list[Purchase]:
        """Retrieve one supplier's purchases, newest first."""
        return self.search(supplier_id=supplier_id)

    def search(
        self,
        supplier_id: Optional[int] = None,
        start=None,
        end=None,
        invoice: Optional[str] = None,
    ) -> list[Purchase]:
        """Filter purchases by supplier, date range (inclusive) and invoice text.

        Only the fixed conditions below go into the SQL text; every value is a ? parameter.
        """
        conditions = []
        params = []
        if supplier_id is not None:
            conditions.append("supplier_id = ?")
            params.append(supplier_id)
        if start is not None:
            conditions.append("purchase_date >= ?")
            params.append(start)
        if end is not None:
            conditions.append("purchase_date <= ?")
            params.append(end)
        if invoice:
            conditions.append("invoice_number LIKE ? ESCAPE '\\'")
            params.append(f"%{escape_like(invoice)}%")

        where = ""
        if conditions:
            where = "WHERE " + " AND ".join(conditions)

        query = f"""
            SELECT
                purchase_id,
                supplier_id,
                user_id,
                invoice_number,
                purchase_date,
                total_amount,
                payment_status,
                created_at,
                updated_at
            FROM purchases
            {where}
            ORDER BY purchase_date DESC, purchase_id DESC
        """
        cursor = self._execute(query, tuple(params))
        purchases = []
        for row in cursor.fetchall():
            purchases.append(self._map_purchase(row))
        return purchases

    def get_by_id(self, purchase_id: int) -> Optional[Purchase]:
        """Retrieve a purchase using its ID."""

        query = """
            SELECT
                purchase_id,
                supplier_id,
                user_id,
                invoice_number,
                purchase_date,
                total_amount,
                payment_status,
                created_at,
                updated_at
            FROM purchases
            WHERE purchase_id = ?
        """

        cursor = self._execute(query, (purchase_id,))
        row = cursor.fetchone()

        if row is None:
            return None

        return self._map_purchase(row)

    def create(self, purchase: Purchase) -> int:
        """Insert a purchase record and return its generated ID."""

        query = """
            INSERT INTO purchases (
                supplier_id,
                user_id,
                invoice_number,
                purchase_date,
                total_amount,
                payment_status
            )
            OUTPUT INSERTED.purchase_id
            VALUES (?, ?, ?, ?, ?, ?)
        """

        cursor = self._execute(
            query,
            (
                purchase.supplier_id,
                purchase.user_id,
                purchase.invoice_number,
                purchase.purchase_date,
                purchase.total_amount,
                purchase.payment_status
            )
        )

        return cursor.fetchone()[0]

    def update_payment_status(
        self,
        purchase_id: int,
        payment_status: str
    ) -> None:
        """Repair a stale status without rewriting a row already synced by the payment trigger."""

        allowed_statuses = ("Unpaid", "Partial", "Paid")

        if payment_status not in allowed_statuses:
            raise ValueError(
                "Payment status must be Unpaid, Partial, or Paid."
            )

        query = """
            UPDATE purchases
            SET
                payment_status = ?,
                updated_at = SYSUTCDATETIME()
            WHERE purchase_id = ? AND payment_status <> ?
        """

        cursor = self._execute(
            query,
            (payment_status, purchase_id, payment_status)
        )

        if cursor.rowcount == 0 and self.get_by_id(purchase_id) is None:
            raise LookupError(
                f"Purchase with ID {purchase_id} was not found."
            )

    def get_items(self, purchase_id: int) -> list[PurchaseItem]:
        """Retrieve all items belonging to a purchase."""

        query = """
            SELECT
                purchase_item_id,
                purchase_id,
                medicine_id,
                quantity_boxes,
                quantity_strips,
                quantity_units,
                units_per_strip_snapshot,
                strips_per_box_snapshot,
                total_base_quantity,
                purchase_price_per_base_unit,
                purchase_price_per_unit, purchase_price_per_strip, purchase_price_per_box,
                line_total,
                created_at
            FROM purchase_items
            WHERE purchase_id = ?
            ORDER BY purchase_item_id ASC
        """

        cursor = self._execute(query, (purchase_id,))

        return [
            self._map_purchase_item(row)
            for row in cursor.fetchall()
        ]

    def add_item(self, purchase_item: PurchaseItem) -> int:
        """Insert a purchase item and return its generated ID."""

        query = """
            INSERT INTO purchase_items (
                purchase_id,
                medicine_id,
                quantity_boxes,
                quantity_strips,
                quantity_units,
                units_per_strip_snapshot,
                strips_per_box_snapshot,
                total_base_quantity,
                purchase_price_per_base_unit,
                purchase_price_per_unit, purchase_price_per_strip, purchase_price_per_box,
                line_total
            )
            OUTPUT INSERTED.purchase_item_id
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """

        cursor = self._execute(
            query,
            (
                purchase_item.purchase_id,
                purchase_item.medicine_id,
                purchase_item.quantity_boxes,
                purchase_item.quantity_strips,
                purchase_item.quantity_units,
                purchase_item.units_per_strip_snapshot,
                purchase_item.strips_per_box_snapshot,
                purchase_item.total_base_quantity,
                purchase_item.purchase_price_per_base_unit,
                purchase_item.purchase_price_per_unit,
                purchase_item.purchase_price_per_strip,
                purchase_item.purchase_price_per_box,
                purchase_item.line_total
            )
        )

        return cursor.fetchone()[0]

    def get_named_items(self, purchase_id: int) -> list[NamedItem]:
        """Items of a purchase with the medicine name and the batch they created."""
        query = """
            SELECT
                pi.purchase_item_id,
                pi.purchase_id,
                pi.medicine_id,
                pi.quantity_boxes,
                pi.quantity_strips,
                pi.quantity_units,
                pi.units_per_strip_snapshot,
                pi.strips_per_box_snapshot,
                pi.total_base_quantity,
                pi.purchase_price_per_base_unit,
                pi.purchase_price_per_unit, pi.purchase_price_per_strip, pi.purchase_price_per_box,
                pi.line_total,
                pi.created_at,
                m.name AS medicine_name,
                b.batch_number,
                b.expiry_date
            FROM purchase_items AS pi
            INNER JOIN medicines AS m ON m.medicine_id = pi.medicine_id
            LEFT JOIN inventory_batches AS b ON b.purchase_item_id = pi.purchase_item_id
            WHERE pi.purchase_id = ?
            ORDER BY pi.purchase_item_id ASC
        """
        cursor = self._execute(query, (purchase_id,))
        named = []
        for row in cursor.fetchall():
            item = self._map_purchase_item(row)
            named.append(NamedItem(item, row.medicine_name, row.batch_number, row.expiry_date))
        return named
