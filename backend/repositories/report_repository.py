from datetime import date

from backend.database.base import BaseRepository


class ReportRepository(BaseRepository):
    """Read-only queries for the purchasing reports."""

    def purchases_by_supplier(self, start: date, end: date) -> list[dict]:
        """Invoices in the range with all recorded payments, counted once per invoice."""
        sql = (
            "SELECT s.supplier_id, s.name, COUNT(*) AS purchase_count, SUM(p.total_amount) AS total, "
            "SUM(COALESCE(payments.paid, 0)) AS paid "
            "FROM purchases AS p "
            "INNER JOIN suppliers AS s ON s.supplier_id = p.supplier_id "
            "LEFT JOIN (SELECT purchase_id, SUM(amount) AS paid FROM supplier_payments "
            "GROUP BY purchase_id) AS payments ON payments.purchase_id = p.purchase_id "
            "WHERE p.purchase_date >= ? AND p.purchase_date <= ? "
            "GROUP BY s.supplier_id, s.name "
            "ORDER BY total DESC, s.name"
        )
        cursor = self._execute(sql, (start, end))
        rows = cursor.fetchall()
        result = []
        for row in rows:
            result.append({
                "supplier_id": row.supplier_id,
                "supplier_name": row.name,
                "purchase_count": row.purchase_count,
                "total": row.total,
                "paid": row.paid,
            })
        return result

    def stock_value_by_medicine(self, today: date) -> list[dict]:
        """Stock per medicine at the purchase price of each batch, in three separate parts.

        Quarantined = the quarantined units of any batch.
        Expired = the not-quarantined units of batches whose expiry_date is before today.
        Sellable = the not-quarantined units of the other batches.
        """
        free_qty = "(b.total_base_quantity - b.quarantined_quantity)"
        price = "(CASE WHEN pi.purchase_price_per_unit IS NULL THEN pi.purchase_price_per_base_unit " \
                "ELSE pi.line_total / pi.total_base_quantity END)"
        sql = (
            "SELECT m.medicine_id, m.name, "
            f"SUM(CASE WHEN b.expiry_date >= ? THEN {free_qty} ELSE 0 END) AS sellable_qty, "
            f"SUM(CASE WHEN b.expiry_date >= ? THEN {free_qty} * {price} ELSE 0 END) AS sellable_value, "
            f"SUM(CASE WHEN b.expiry_date < ? THEN {free_qty} ELSE 0 END) AS expired_qty, "
            f"SUM(CASE WHEN b.expiry_date < ? THEN {free_qty} * {price} ELSE 0 END) AS expired_value, "
            "SUM(b.quarantined_quantity) AS quarantined_qty, "
            f"SUM(b.quarantined_quantity * {price}) AS quarantined_value "
            "FROM inventory_batches AS b "
            "INNER JOIN purchase_items AS pi ON pi.purchase_item_id = b.purchase_item_id "
            "INNER JOIN medicines AS m ON m.medicine_id = b.medicine_id "
            "GROUP BY m.medicine_id, m.name "
            "ORDER BY m.name"
        )
        cursor = self._execute(sql, (today, today, today, today))
        rows = cursor.fetchall()
        result = []
        for row in rows:
            result.append({
                "medicine_id": row.medicine_id,
                "medicine_name": row.name,
                "sellable_qty": row.sellable_qty,
                "sellable_value": row.sellable_value,
                "expired_qty": row.expired_qty,
                "expired_value": row.expired_value,
                "quarantined_qty": row.quarantined_qty,
                "quarantined_value": row.quarantined_value,
            })
        return result
