from datetime import datetime
from decimal import Decimal
from typing import Optional

from backend.database.base import BaseRepository
from backend.models.detail import NamedItem
from backend.models.sale import Sale
from backend.models.sale_item import SaleItem
from backend.repositories.sales_groups import get_group

SALE_COLUMNS = (
    "sale_id, user_id, customer_id, sale_date, subtotal, discount, tax_amount, "
    "total_amount, payment_method, created_at, updated_at"
)

ITEM_COLUMNS = (
    "sale_item_id, sale_id, inventory_batch_id, quantity_boxes, quantity_strips, quantity_units, "
    "units_per_strip_snapshot, strips_per_box_snapshot, total_base_quantity, "
    "price_per_box, price_per_strip, price_per_unit, line_total, discount_amount, "
    "tax_percent, tax_amount, created_at"
)


def prefixed(columns: str, prefix: str) -> str:
    """Put a table alias in front of every column in a comma separated list."""
    names = []
    for name in columns.split(","):
        names.append(f"{prefix}.{name.strip()}")
    return ", ".join(names)


def make_sale(row) -> Sale:
    return Sale(
        sale_id=row.sale_id,
        user_id=row.user_id,
        customer_id=row.customer_id,
        sale_date=row.sale_date,
        subtotal=row.subtotal,
        discount=row.discount,
        tax_amount=row.tax_amount,
        total_amount=row.total_amount,
        payment_method=row.payment_method,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def make_item(row) -> SaleItem:
    return SaleItem(
        sale_item_id=row.sale_item_id,
        sale_id=row.sale_id,
        inventory_batch_id=row.inventory_batch_id,
        quantity_boxes=row.quantity_boxes,
        quantity_strips=row.quantity_strips,
        quantity_units=row.quantity_units,
        units_per_strip_snapshot=row.units_per_strip_snapshot,
        strips_per_box_snapshot=row.strips_per_box_snapshot,
        total_base_quantity=row.total_base_quantity,
        price_per_box=row.price_per_box,
        price_per_strip=row.price_per_strip,
        price_per_unit=row.price_per_unit,
        line_total=row.line_total,
        discount_amount=row.discount_amount,
        tax_percent=row.tax_percent,
        tax_amount=row.tax_amount,
        created_at=row.created_at,
    )


class SaleRepository(BaseRepository):
    """Repositories never commit. The service commits or rolls back."""

    def get_all(self) -> list[Sale]:
        sql = f"SELECT {SALE_COLUMNS} FROM sales ORDER BY sale_date DESC"
        cursor = self._execute(sql)
        rows = cursor.fetchall()
        sales = []
        for row in rows:
            sales.append(make_sale(row))
        return sales

    def get_by_id(self, sale_id: int) -> Optional[Sale]:
        sql = f"SELECT {SALE_COLUMNS} FROM sales WHERE sale_id = ?"
        cursor = self._execute(sql, (sale_id,))
        row = cursor.fetchone()
        if row is None:
            return None
        return make_sale(row)

    def get_by_date_range(self, start: datetime, end: datetime) -> list[Sale]:
        """Sales from start (included) up to end (not included)."""
        sql = (
            f"SELECT {SALE_COLUMNS} FROM sales "
            "WHERE sale_date >= ? AND sale_date < ? ORDER BY sale_date"
        )
        cursor = self._execute(sql, (start, end))
        rows = cursor.fetchall()
        sales = []
        for row in rows:
            sales.append(make_sale(row))
        return sales

    def create(self, sale: Sale) -> int:
        sql = (
            "INSERT INTO sales (user_id, customer_id, sale_date, subtotal, discount, "
            "tax_amount, total_amount, payment_method) "
            "OUTPUT INSERTED.sale_id "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
        )
        params = (
            sale.user_id,
            sale.customer_id,
            sale.sale_date,
            sale.subtotal,
            sale.discount,
            sale.tax_amount,
            sale.total_amount,
            sale.payment_method,
        )
        cursor = self._execute(sql, params)
        row = cursor.fetchone()
        return int(row.sale_id)

    def get_items(self, sale_id: int) -> list[SaleItem]:
        sql = f"SELECT {ITEM_COLUMNS} FROM sale_items WHERE sale_id = ? ORDER BY sale_item_id"
        cursor = self._execute(sql, (sale_id,))
        rows = cursor.fetchall()
        items = []
        for row in rows:
            items.append(make_item(row))
        return items

    def get_item(self, sale_item_id: int) -> Optional[SaleItem]:
        sql = f"SELECT {ITEM_COLUMNS} FROM sale_items WHERE sale_item_id = ?"
        cursor = self._execute(sql, (sale_item_id,))
        row = cursor.fetchone()
        if row is None:
            return None
        return make_item(row)

    def add_item(self, sale_item: SaleItem) -> int:
        sql = (
            "INSERT INTO sale_items (sale_id, inventory_batch_id, quantity_boxes, quantity_strips, "
            "quantity_units, units_per_strip_snapshot, strips_per_box_snapshot, total_base_quantity, "
            "price_per_box, price_per_strip, price_per_unit, line_total, discount_amount, "
            "tax_percent, tax_amount) "
            "OUTPUT INSERTED.sale_item_id "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        )
        params = (
            sale_item.sale_id,
            sale_item.inventory_batch_id,
            sale_item.quantity_boxes,
            sale_item.quantity_strips,
            sale_item.quantity_units,
            sale_item.units_per_strip_snapshot,
            sale_item.strips_per_box_snapshot,
            sale_item.total_base_quantity,
            sale_item.price_per_box,
            sale_item.price_per_strip,
            sale_item.price_per_unit,
            sale_item.line_total,
            sale_item.discount_amount,
            sale_item.tax_percent,
            sale_item.tax_amount,
        )
        cursor = self._execute(sql, params)
        row = cursor.fetchone()
        return int(row.sale_item_id)

    def get_named_items(self, sale_id: int) -> list[NamedItem]:
        """Sale items with the medicine name and batch they were sold from."""
        sql = (
            f"SELECT {prefixed(ITEM_COLUMNS, 'si')}, m.name AS medicine_name, ib.batch_number, ib.expiry_date "
            "FROM sale_items AS si "
            "INNER JOIN inventory_batches AS ib ON ib.inventory_batch_id = si.inventory_batch_id "
            "INNER JOIN medicines AS m ON m.medicine_id = ib.medicine_id "
            "WHERE si.sale_id = ? ORDER BY si.sale_item_id"
        )
        cursor = self._execute(sql, (sale_id,))
        rows = cursor.fetchall()
        named = []
        for row in rows:
            named.append(NamedItem(make_item(row), row.medicine_name, row.batch_number, row.expiry_date))
        return named

    def get_gross_by(self, group: str, start: datetime, end: datetime) -> list[tuple[str, Decimal]]:
        """Amount paid per medicine, category or cashier for sales from start up to end (not included)."""
        key, extra_join = get_group(group)
        sql = (
            f"SELECT {key} AS group_name, SUM(si.line_total - si.discount_amount + si.tax_amount) AS amount "
            "FROM sale_items AS si "
            "INNER JOIN sales AS s ON s.sale_id = si.sale_id "
            "INNER JOIN inventory_batches AS ib ON ib.inventory_batch_id = si.inventory_batch_id "
            "INNER JOIN medicines AS m ON m.medicine_id = ib.medicine_id "
            f"{extra_join} "
            "WHERE s.sale_date >= ? AND s.sale_date < ? "
            f"GROUP BY {key} ORDER BY {key}"
        )
        cursor = self._execute(sql, (start, end))
        rows = cursor.fetchall()
        result = []
        for row in rows:
            result.append((row.group_name, row.amount))
        return result

    def profit_lines(self, start: datetime, end: datetime):
        """Match sales and later returns to the invoice for the batch actually sold."""
        sql = """
            WITH movements AS (
                SELECT s.sale_date AS occurred, i.sale_item_id, NULL AS returned,
                       0 AS refund, 1 AS resellable, 0 AS previous_qty
                FROM sales s JOIN sale_items i ON i.sale_id = s.sale_id
                WHERE s.sale_date >= ? AND s.sale_date < ?
                UNION ALL
                SELECT r.return_date, ri.sale_item_id, ri.total_base_quantity,
                       ri.refund_amount, COALESCE(ri.resellable, 1),
                       COALESCE((SELECT SUM(prev.total_base_quantity) FROM return_items prev
                                 WHERE prev.sale_item_id = ri.sale_item_id
                                   AND prev.return_item_id < ri.return_item_id), 0)
                FROM sales_returns r JOIN return_items ri ON ri.return_id = r.return_id
                WHERE r.return_date >= ? AND r.return_date < ?
            )
            SELECT m.occurred, i.line_total - i.discount_amount, i.tax_amount,
                   i.total_base_quantity, p.line_total, p.total_base_quantity,
                   m.returned, m.refund, m.resellable, m.previous_qty
            FROM movements m
            JOIN sale_items i ON i.sale_item_id = m.sale_item_id
            JOIN inventory_batches b ON b.inventory_batch_id = i.inventory_batch_id
            JOIN purchase_items p ON p.purchase_item_id = b.purchase_item_id
        """
        return self._execute(sql, (start, end, start, end)).fetchall()
