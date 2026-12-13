import logging
from datetime import datetime
from decimal import Decimal
from typing import Optional

import pyodbc

from backend.models.detail import NamedItem
from backend.models.inventory_batch import InventoryBatch
from backend.models.medicine import Medicine
from backend.models.sale import Sale
from backend.models.sale_item import SaleItem
from backend.models.sale_line import SaleLine
from backend.repositories.inventory_repository import InventoryRepository
from backend.repositories.medicine_repository import MedicineRepository
from backend.repositories.sale_repository import SaleRepository
from backend.utils.exceptions import InsufficientStockError
from backend.utils.helpers import is_expired, round_money
from backend.utils.quantity import split_base, to_base
from backend.utils.db_errors import raise_friendly

PAYMENT_METHODS = ("Cash", "Card", "Online")


log = logging.getLogger("medicalstore.sale")

def selling_total(medicine: Medicine, quantity: int) -> Decimal:
    boxes, strips, units = split_base(quantity, medicine.units_per_strip, medicine.strips_per_box)
    return round_money(boxes * medicine.selling_price_per_box
                       + strips * medicine.selling_price_per_strip
                       + units * medicine.selling_price_per_unit)


class SaleService:
    """Recording a sale must deduct quantity from inventory_batches using FEFO."""

    def __init__(
        self,
        connection: pyodbc.Connection,
        sale_repository: Optional[SaleRepository] = None,
        inventory_repository: Optional[InventoryRepository] = None,
        medicine_repository: Optional[MedicineRepository] = None,
    ):
        self.connection = connection
        self.sale_repository = sale_repository or SaleRepository(connection)
        self.inventory_repository = inventory_repository or InventoryRepository(connection)
        self.medicine_repository = medicine_repository or MedicineRepository(connection)

    def record_sale(self, sale: Sale, lines: list[SaleLine]) -> int:
        """Save a sale and take the stock out of the batches, earliest expiry first.

        The caller fills user_id, customer_id and payment_method, and puts the
        discount PERCENT in sale.discount. This method works out the prices and
        then overwrites subtotal, discount (as an amount), tax_amount and total_amount.
        The whole sale is one transaction: if anything fails, nothing is saved.
        """
        self.check_sale(sale, lines)
        discount_percent = Decimal(str(sale.discount))
        try:
            items = self.build_items(lines, discount_percent)
            self.fill_totals(sale, items)
            if sale.sale_date is None:
                sale.sale_date = datetime.now()
            sale_id = self.sale_repository.create(sale)
            for item in items:
                item.sale_id = sale_id
                self.sale_repository.add_item(item)
            self.connection.commit()
        except Exception as error:
            self.connection.rollback()
            raise_friendly(error)
        sale.sale_id = sale_id
        log.info("sale %s saved: total %s, user %s", sale_id, sale.total_amount, sale.user_id)
        return sale_id

    def list_sales(self) -> list[Sale]:
        return self.sale_repository.get_all()

    def get_sale(self, sale_id: int) -> Optional[Sale]:
        return self.sale_repository.get_by_id(sale_id)

    def get_items(self, sale_id: int) -> list[SaleItem]:
        return self.sale_repository.get_items(sale_id)

    def get_named_items(self, sale_id: int) -> list[NamedItem]:
        """Sale items with medicine name and batch."""
        return self.sale_repository.get_named_items(sale_id)

    def check_sale(self, sale: Sale, lines: list[SaleLine]) -> None:
        if len(lines) == 0:
            raise ValueError("A sale needs at least one medicine.")
        if sale.payment_method not in PAYMENT_METHODS:
            raise ValueError("Payment method must be Cash, Card or Online.")
        percent = Decimal(str(sale.discount))
        if not percent.is_finite() or not 0 <= percent <= 100:
            raise ValueError("Discount must be between 0 and 100 percent.")

    def build_items(self, lines: list[SaleLine], discount_percent: Decimal) -> list[SaleItem]:
        items = []
        for line in lines:
            line_items = self.take_stock(line, discount_percent)
            items.extend(line_items)
        return items

    def take_stock(self, line: SaleLine, discount_percent: Decimal) -> list[SaleItem]:
        """Deduct one line from the batches (FEFO) and return one sale item per batch used."""
        medicine = self.get_medicine(line.medicine_id)
        needed = to_base(
            line.quantity_boxes,
            line.quantity_strips,
            line.quantity_units,
            medicine.units_per_strip,
            medicine.strips_per_box,
        )
        if needed <= 0:
            raise ValueError(f"Quantity for {medicine.name} must be more than 0.")
        # Price the cart line once. Allocate cumulative amounts so splitting
        # a pack across FEFO batches cannot change the discount, tax or bill.
        quantity = needed
        price = selling_total(medicine, quantity)
        subtotal = discount = tax = Decimal(0)
        items = []
        batches = self.usable_batches(line.medicine_id)
        for batch in batches:
            if needed == 0:
                break
            free = batch.total_base_quantity - batch.quarantined_quantity
            taken = min(free, needed)
            allocated = quantity - needed + taken
            next_subtotal = round_money(price * allocated / quantity)
            next_discount = round_money(next_subtotal * discount_percent / 100)
            next_tax = round_money((next_subtotal - next_discount) * medicine.tax_percent / 100)
            item = self.make_item(medicine, batch, taken, next_subtotal - subtotal,
                                  next_discount - discount, next_tax - tax)
            subtotal, discount, tax = next_subtotal, next_discount, next_tax
            self.inventory_repository.deduct_quantity(batch.inventory_batch_id, taken)
            items.append(item)
            needed = needed - taken
        if needed > 0:
            raise InsufficientStockError(f"Not enough stock for {medicine.name}. Short by {needed} unit(s).")
        return items

    def get_medicine(self, medicine_id: int) -> Medicine:
        medicine = self.medicine_repository.get_by_id(medicine_id)
        if medicine is None or not medicine.is_active:
            raise ValueError(f"Medicine {medicine_id} was not found.")
        return medicine

    def usable_batches(self, medicine_id: int) -> list[InventoryBatch]:
        """Batches that are not expired and have free stock, earliest expiry first."""
        all_batches = self.inventory_repository.get_by_medicine_fefo(medicine_id)
        usable = []
        for batch in all_batches:
            free = batch.total_base_quantity - batch.quarantined_quantity
            if free > 0 and not is_expired(batch.expiry_date):
                usable.append(batch)
        return usable

    def make_item(self, medicine: Medicine, batch: InventoryBatch, base: int,
                  line_total: Decimal, discount: Decimal, tax: Decimal) -> SaleItem:
        boxes, strips, units = split_base(base, medicine.units_per_strip, medicine.strips_per_box)
        return SaleItem(
            sale_id=0,
            inventory_batch_id=batch.inventory_batch_id,
            units_per_strip_snapshot=medicine.units_per_strip,
            strips_per_box_snapshot=medicine.strips_per_box,
            total_base_quantity=base,
            price_per_box=medicine.selling_price_per_box,
            price_per_strip=medicine.selling_price_per_strip,
            price_per_unit=medicine.selling_price_per_unit,
            line_total=line_total,
            tax_percent=medicine.tax_percent,
            quantity_boxes=boxes,
            quantity_strips=strips,
            quantity_units=units,
            discount_amount=discount,
            tax_amount=tax,
        )

    def fill_totals(self, sale: Sale, items: list[SaleItem]) -> None:
        subtotal = Decimal("0.00")
        discount = Decimal("0.00")
        tax = Decimal("0.00")
        for item in items:
            subtotal = subtotal + item.line_total
            discount = discount + item.discount_amount
            tax = tax + item.tax_amount
        sale.subtotal = subtotal
        sale.discount = discount
        sale.tax_amount = tax
        sale.total_amount = subtotal - discount + tax
