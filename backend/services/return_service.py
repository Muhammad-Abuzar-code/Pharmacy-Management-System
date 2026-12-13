import logging
from datetime import datetime
from decimal import Decimal
from typing import Optional

import pyodbc

from backend.models.detail import NamedItem, Returnable
from backend.models.return_item import ReturnItem
from backend.models.sale_item import SaleItem
from backend.models.sales_return import SalesReturn
from backend.repositories.inventory_repository import InventoryRepository
from backend.repositories.return_repository import ReturnRepository
from backend.repositories.sale_repository import SaleRepository
from backend.utils.helpers import money_share
from backend.utils.quantity import to_base
from backend.utils.db_errors import raise_friendly

log = logging.getLogger("medicalstore.return")


class ReturnService:
    """Accepting a sales return must restore quantity to the originating inventory_batches row."""

    def __init__(
        self,
        connection: pyodbc.Connection,
        return_repository: Optional[ReturnRepository] = None,
        inventory_repository: Optional[InventoryRepository] = None,
        sale_repository: Optional[SaleRepository] = None,
    ):
        self.connection = connection
        self.return_repository = return_repository or ReturnRepository(connection)
        self.inventory_repository = inventory_repository or InventoryRepository(connection)
        self.sale_repository = sale_repository or SaleRepository(connection)

    def record_return(self, sales_return: SalesReturn, items: list[ReturnItem]) -> int:
        """Save a return and put the stock back into the batch each item was sold from.

        For every item the caller gives sale_item_id and the quantity (boxes, strips, units).
        This method works out total_base_quantity and refund_amount, sets return_id,
        and sets sales_return.total_amount. The whole return is one transaction.
        """
        if len(items) == 0:
            raise ValueError("A return needs at least one item.")
        if self.sale_repository.get_by_id(sales_return.sale_id) is None:
            raise ValueError("The sale for this return was not found.")
        try:
            sale_items = self.check_items(sales_return.sale_id, items)
            sales_return.total_amount = self.sum_refunds(items)
            if sales_return.return_date is None:
                sales_return.return_date = datetime.now()
            return_id = self.return_repository.create(sales_return)
            for item in items:
                item.return_id = return_id
                self.return_repository.add_item(item)
                sale_item = sale_items[item.sale_item_id]
                self.restock(sale_item, item)
            self.connection.commit()
        except Exception as error:
            self.connection.rollback()
            raise_friendly(error)
        sales_return.return_id = return_id
        log.info("return %s saved for sale %s: refund %s, user %s", return_id, sales_return.sale_id, sales_return.total_amount, sales_return.user_id)
        return return_id

    def restock(self, sale_item: SaleItem, item: ReturnItem) -> None:
        """Resellable stock goes back to sellable; the rest goes into the batch's quarantine."""
        batch_id = sale_item.inventory_batch_id
        if item.resellable:
            self.inventory_repository.add_quantity(batch_id, item.total_base_quantity)
        else:
            self.inventory_repository.add_quarantined_quantity(batch_id, item.total_base_quantity)

    def list_returns(self) -> list[SalesReturn]:
        return self.return_repository.get_all()

    def get_returns_for_sale(self, sale_id: int) -> list[SalesReturn]:
        return self.return_repository.get_by_sale(sale_id)

    def get_items(self, return_id: int) -> list[ReturnItem]:
        return self.return_repository.get_items(return_id)

    def get_named_items(self, return_id: int) -> list[NamedItem]:
        """Return items with medicine name and batch."""
        return self.return_repository.get_named_items(return_id)

    def get_returnable(self, sale_id: int) -> list[Returnable]:
        """For each item of a sale: sold, already returned and still returnable quantity."""
        return self.return_repository.get_returnable(sale_id)

    def check_items(self, sale_id: int, items: list[ReturnItem]) -> dict[int, SaleItem]:
        """Check every item, fill its base quantity and refund, and return the sale items by id."""
        sale_items = {}
        asked = {}
        for item in items:
            sale_item = self.sale_repository.get_item(item.sale_item_id)
            if sale_item is None or sale_item.sale_id != sale_id:
                raise ValueError(f"Sale item {item.sale_item_id} is not part of sale {sale_id}.")
            sale_items[item.sale_item_id] = sale_item
            item.total_base_quantity = self.base_quantity(item, sale_item)
            if item.total_base_quantity <= 0:
                raise ValueError("Return quantity must be more than 0.")
            total_asked = asked.get(item.sale_item_id, 0) + item.total_base_quantity
            asked[item.sale_item_id] = total_asked
            already = self.check_not_too_many(sale_item, total_asked)
            if item.resellable and self.inventory_repository.is_batch_expired(sale_item.inventory_batch_id):
                item.resellable = False
            prior = already + total_asked - item.total_base_quantity
            item.refund_amount = self.refund_for(sale_item, item.total_base_quantity, prior)
        return sale_items

    def base_quantity(self, item: ReturnItem, sale_item: SaleItem) -> int:
        """Quantity from boxes/strips/units; if none were given, keep the base quantity as sent."""
        base = to_base(
            item.quantity_boxes,
            item.quantity_strips,
            item.quantity_units,
            sale_item.units_per_strip_snapshot,
            sale_item.strips_per_box_snapshot,
        )
        if base > 0:
            return base
        return item.total_base_quantity

    def check_not_too_many(self, sale_item: SaleItem, total_asked: int) -> int:
        already = self.return_repository.get_returned_quantity(sale_item.sale_item_id)
        left = sale_item.total_base_quantity - already
        if total_asked > left:
            raise ValueError(f"Only {left} unit(s) of sale item {sale_item.sale_item_id} can still be returned.")
        return already

    @staticmethod
    def refund_for(sale_item: SaleItem, base: int, previous: int = 0) -> Decimal:
        """Refund the price actually paid (after discount, with tax) for the returned part."""
        paid = sale_item.line_total - sale_item.discount_amount + sale_item.tax_amount
        return money_share(paid, base, sale_item.total_base_quantity, previous)

    def sum_refunds(self, items: list[ReturnItem]) -> Decimal:
        total = Decimal("0.00")
        for item in items:
            total = total + item.refund_amount
        return total
