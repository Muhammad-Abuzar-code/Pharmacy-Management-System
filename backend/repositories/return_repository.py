from datetime import datetime
from decimal import Decimal
from typing import Optional

from backend.database.base import BaseRepository
from backend.repositories.sale_repository import prefixed
from backend.repositories.sales_groups import get_group
from backend.models.detail import NamedItem, Returnable
from backend.models.return_item import ReturnItem
from backend.models.sales_return import SalesReturn

RETURN_COLUMNS = "return_id, sale_id, user_id, return_date, reason, total_amount, created_at"

ITEM_COLUMNS = (
    "return_item_id, return_id, sale_item_id, quantity_boxes, quantity_strips, "
    "quantity_units, total_base_quantity, refund_amount, resellable, created_at"
)


def make_return(row) -> SalesReturn:
    return SalesReturn(
        return_id=row.return_id,
        sale_id=row.sale_id,
        user_id=row.user_id,
        return_date=row.return_date,
        reason=row.reason,
        total_amount=row.total_amount,
        created_at=row.created_at,
    )


def make_item(row) -> ReturnItem:
    return ReturnItem(
        return_item_id=row.return_item_id,
        return_id=row.return_id,
        sale_item_id=row.sale_item_id,
        quantity_boxes=row.quantity_boxes,
        quantity_strips=row.quantity_strips,
        quantity_units=row.quantity_units,
        total_base_quantity=row.total_base_quantity,
        refund_amount=row.refund_amount,
        resellable=getattr(row, "resellable", None) != 0,
        created_at=row.created_at,
    )


class ReturnRepository(BaseRepository):
    """Repositories never commit. The service commits or rolls back."""

    def get_all(self) -> list[SalesReturn]:
        sql = f"SELECT {RETURN_COLUMNS} FROM sales_returns ORDER BY return_date DESC"
        cursor = self._execute(sql)
        rows = cursor.fetchall()
        returns = []
        for row in rows:
            returns.append(make_return(row))
        return returns

    def get_by_id(self, sales_return_id: int) -> Optional[SalesReturn]:
        sql = f"SELECT {RETURN_COLUMNS} FROM sales_returns WHERE return_id = ?"
        cursor = self._execute(sql, (sales_return_id,))
        row = cursor.fetchone()
        if row is None:
            return None
        return make_return(row)

    def get_by_sale(self, sale_id: int) -> list[SalesReturn]:
        sql = f"SELECT {RETURN_COLUMNS} FROM sales_returns WHERE sale_id = ? ORDER BY return_date"
        cursor = self._execute(sql, (sale_id,))
        rows = cursor.fetchall()
        returns = []
        for row in rows:
            returns.append(make_return(row))
        return returns

    def get_by_date_range(self, start: datetime, end: datetime) -> list[SalesReturn]:
        """Returns from start (included) up to end (not included)."""
        sql = (
            f"SELECT {RETURN_COLUMNS} FROM sales_returns "
            "WHERE return_date >= ? AND return_date < ? ORDER BY return_date"
        )
        cursor = self._execute(sql, (start, end))
        rows = cursor.fetchall()
        returns = []
        for row in rows:
            returns.append(make_return(row))
        return returns

    def create(self, sales_return: SalesReturn) -> int:
        sql = (
            "INSERT INTO sales_returns (sale_id, user_id, return_date, reason, total_amount) "
            "OUTPUT INSERTED.return_id "
            "VALUES (?, ?, ?, ?, ?)"
        )
        params = (
            sales_return.sale_id,
            sales_return.user_id,
            sales_return.return_date,
            sales_return.reason,
            sales_return.total_amount,
        )
        cursor = self._execute(sql, params)
        row = cursor.fetchone()
        return int(row.return_id)

    def get_items(self, sales_return_id: int) -> list[ReturnItem]:
        sql = f"SELECT {ITEM_COLUMNS} FROM return_items WHERE return_id = ? ORDER BY return_item_id"
        cursor = self._execute(sql, (sales_return_id,))
        rows = cursor.fetchall()
        items = []
        for row in rows:
            items.append(make_item(row))
        return items

    def add_item(self, return_item: ReturnItem) -> int:
        sql = "EXEC dbo.StoreAddReturnItem ?, ?, ?, ?, ?, ?, ?, ?"
        params = (
            return_item.return_id,
            return_item.sale_item_id,
            return_item.quantity_boxes,
            return_item.quantity_strips,
            return_item.quantity_units,
            return_item.total_base_quantity,
            return_item.refund_amount,
            return_item.resellable,
        )
        cursor = self._execute(sql, params)
        row = cursor.fetchone()
        return int(row.return_item_id)

    def get_returned_quantity(self, sale_item_id: int) -> int:
        """Lock the sale line's return range until commit, including its first return."""
        sql = ("SELECT COALESCE(SUM(total_base_quantity), 0) AS returned "
               "FROM return_items WITH (UPDLOCK, HOLDLOCK) WHERE sale_item_id = ?")
        cursor = self._execute(sql, (sale_item_id,))
        row = cursor.fetchone()
        return int(row.returned)

    def get_named_items(self, sales_return_id: int) -> list[NamedItem]:
        """Return items with the medicine name and batch the stock went back to."""
        sql = (
            f"SELECT {prefixed(ITEM_COLUMNS, 'ri')}, m.name AS medicine_name, ib.batch_number, ib.expiry_date "
            "FROM return_items AS ri "
            "INNER JOIN sale_items AS si ON si.sale_item_id = ri.sale_item_id "
            "INNER JOIN inventory_batches AS ib ON ib.inventory_batch_id = si.inventory_batch_id "
            "INNER JOIN medicines AS m ON m.medicine_id = ib.medicine_id "
            "WHERE ri.return_id = ? ORDER BY ri.return_item_id"
        )
        cursor = self._execute(sql, (sales_return_id,))
        rows = cursor.fetchall()
        named = []
        for row in rows:
            named.append(NamedItem(make_item(row), row.medicine_name, row.batch_number, row.expiry_date))
        return named

    def get_returnable(self, sale_id: int) -> list[Returnable]:
        """Per sale item: sold quantity and the sum of earlier returns (both in base units)."""
        sql = (
            "SELECT si.sale_item_id, m.name AS medicine_name, si.total_base_quantity AS sold, "
            "COALESCE(SUM(ri.total_base_quantity), 0) AS returned "
            "FROM sale_items AS si "
            "INNER JOIN inventory_batches AS ib ON ib.inventory_batch_id = si.inventory_batch_id "
            "INNER JOIN medicines AS m ON m.medicine_id = ib.medicine_id "
            "LEFT JOIN return_items AS ri ON ri.sale_item_id = si.sale_item_id "
            "WHERE si.sale_id = ? "
            "GROUP BY si.sale_item_id, m.name, si.total_base_quantity "
            "ORDER BY si.sale_item_id"
        )
        cursor = self._execute(sql, (sale_id,))
        rows = cursor.fetchall()
        result = []
        for row in rows:
            result.append(Returnable(row.sale_item_id, row.medicine_name, int(row.sold), int(row.returned)))
        return result

    def get_refunds_by(self, group: str, start: datetime, end: datetime) -> list[tuple[str, Decimal]]:
        """Refunds per medicine, category or cashier for returns from start up to end (not included).

        The cashier is the one who made the original sale.
        """
        key, extra_join = get_group(group)
        sql = (
            f"SELECT {key} AS group_name, SUM(ri.refund_amount) AS amount "
            "FROM return_items AS ri "
            "INNER JOIN sales_returns AS sr ON sr.return_id = ri.return_id "
            "INNER JOIN sale_items AS si ON si.sale_item_id = ri.sale_item_id "
            "INNER JOIN sales AS s ON s.sale_id = si.sale_id "
            "INNER JOIN inventory_batches AS ib ON ib.inventory_batch_id = si.inventory_batch_id "
            "INNER JOIN medicines AS m ON m.medicine_id = ib.medicine_id "
            f"{extra_join} "
            "WHERE sr.return_date >= ? AND sr.return_date < ? "
            f"GROUP BY {key} ORDER BY {key}"
        )
        cursor = self._execute(sql, (start, end))
        rows = cursor.fetchall()
        result = []
        for row in rows:
            result.append((row.group_name, row.amount))
        return result

    def get_totals(self, start: datetime, end: datetime) -> tuple[int, int, Decimal]:
        """(number of returns, base units returned, refund total) from start up to end (not included)."""
        sql = (
            "SELECT COUNT(DISTINCT sr.return_id) AS returns_count, "
            "COALESCE(SUM(ri.total_base_quantity), 0) AS units, "
            "COALESCE(SUM(ri.refund_amount), 0) AS refunds "
            "FROM sales_returns AS sr "
            "LEFT JOIN return_items AS ri ON ri.return_id = sr.return_id "
            "WHERE sr.return_date >= ? AND sr.return_date < ?"
        )
        cursor = self._execute(sql, (start, end))
        row = cursor.fetchone()
        return int(row.returns_count), int(row.units), Decimal(row.refunds)
