import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Optional

import pyodbc

from backend.models.detail import NamedItem
from backend.models.purchase import Purchase
from backend.models.purchase_item import PurchaseItem
from backend.models.supplier_payment import SupplierPayment
from backend.repositories.inventory_repository import InventoryRepository
from backend.repositories.purchase_repository import PurchaseRepository
from backend.services.supplier_payment_service import SupplierPaymentService
from backend.utils.db_errors import raise_friendly
from backend.utils.helpers import round_money
from backend.utils.validators import parse_decimal, required_text, valid_id

log = logging.getLogger(__name__)


_CENT = Decimal("0.01")
_FOUR_PLACES = Decimal("0.0001")
_MAX_MONEY = Decimal("9999999999.99")  # SQL Server DECIMAL(12, 2)
_MAX_UNIT_PRICE = Decimal("99999999.9999")  # SQL Server DECIMAL(12, 4)


def priced_item(medicine, quantity, pack, unit, strip, box):
    """Use the price for the pack actually purchased. Calculate any missing prices."""
    if pack not in ("Unit", "Strip", "Box") or quantity <= 0:
        raise ValueError("Choose a pack and enter a positive quantity.")
    prices = [parse_decimal(raw.strip()) if raw.strip() else None for raw in (unit, strip, box)]
    if all(price is None for price in prices):
        raise ValueError("Enter a purchase price per unit, strip or box.")
    for price in prices:
        if price is not None and (not price.is_finite() or not 0 < price <= _MAX_MONEY
                                  or price != price.quantize(_FOUR_PLACES)):
            raise ValueError("Purchase prices must be positive with up to four decimal places.")
    unit, strip, box = prices
    size, count = medicine.units_per_strip, medicine.strips_per_box
    if strip is None:
        strip = unit * size if unit else box / count
    unit = unit or strip / size
    box = box or strip * count
    unit, strip, box = [p.quantize(_FOUR_PLACES, ROUND_HALF_UP) for p in (unit, strip, box)]
    if min(unit, strip, box) <= 0 or max(unit, strip, box) > _MAX_MONEY:
        raise ValueError("Calculated purchase prices are outside the supported range.")
    factor, price = {"Unit": (1, unit), "Strip": (size, strip), "Box": (size * count, box)}[pack]
    total = round_money(price * quantity)
    units = quantity * factor
    if total <= 0 or total > _MAX_MONEY or units > 2147483647:
        raise ValueError("Check the purchase quantity and total.")
    cost = (total / units).quantize(_FOUR_PLACES, ROUND_HALF_UP)
    return PurchaseItem(0, medicine.medicine_id, size, count, units, cost, total,
                        quantity_boxes=quantity if pack == "Box" else 0,
                        quantity_strips=quantity if pack == "Strip" else 0,
                        quantity_units=quantity if pack == "Unit" else 0,
                        purchase_price_per_unit=unit, purchase_price_per_strip=strip, purchase_price_per_box=box)


class PurchaseService:
    """Validate and record supplier purchases.

    A purchase is saved as one database transaction: the purchase header, its
    purchase-item rows, and the matching inventory batches either all succeed
    or all roll back. Inventory batch number and expiry date are supplied on
    each purchase item as ``batch_number`` and ``expiry_date`` because those
    values belong to ``inventory_batches`` in the current database schema.
    """

    def __init__(
        self,
        connection: pyodbc.Connection,
        purchase_repository: Optional[PurchaseRepository] = None,
        inventory_repository: Optional[InventoryRepository] = None,
        payment_service: Optional[SupplierPaymentService] = None,
    ):
        self.connection = connection
        self.payment_service = payment_service or SupplierPaymentService(connection)
        self.purchase_repository = purchase_repository or PurchaseRepository(connection)
        # Kept as an injected dependency for compatibility with the service
        # constructor. record_purchase inserts batches using the same connection
        # directly because InventoryRepository.create_or_top_up commits each
        # call, which would break the purchase-wide transaction.
        self.inventory_repository = inventory_repository or InventoryRepository(connection)

    def record_purchase(self, purchase: Purchase, items: list[PurchaseItem]) -> int:
        """Record a purchase, its lines, and one inventory batch per line.

        Each item must expose ``batch_number`` and ``expiry_date`` in addition
        to the fields declared by PurchaseItem. Those two values are required
        by the inventory_batches table and are not columns in purchase_items.
        A new purchase is always saved as Unpaid; the status only changes when
        payments are recorded (see SupplierPaymentService).
        """
        self._validate_purchase(purchase)
        validated_items = self._validate_items(items)

        calculated_total = sum(
            (self._as_decimal(item.line_total, "Line total") for item, _, _ in validated_items),
            Decimal("0.00"),
        ).quantize(_CENT)
        purchase_total = self._as_decimal(purchase.total_amount, "Purchase total").quantize(_CENT)
        if purchase_total != calculated_total:
            raise ValueError(
                f"Purchase total ({purchase_total}) must equal the sum of item totals ({calculated_total})."
            )

        try:
            purchase_id = self.purchase_repository.create(purchase)
            if not purchase_id or purchase_id <= 0:
                raise RuntimeError("The database did not return a valid purchase ID.")

            for item, batch_number, expiry_date in validated_items:
                # The purchase item is created first because inventory_batches
                # references its generated purchase_item_id.
                item.purchase_id = purchase_id
                purchase_item_id = self.purchase_repository.add_item(item)
                if not purchase_item_id or purchase_item_id <= 0:
                    raise RuntimeError("The database did not return a valid purchase-item ID.")
                item.purchase_item_id = purchase_item_id

                self._insert_inventory_batch(
                    medicine_id=item.medicine_id,
                    purchase_item_id=purchase_item_id,
                    batch_number=batch_number,
                    expiry_date=expiry_date,
                    total_base_quantity=item.total_base_quantity,
                )

            self.connection.commit()
        except Exception as error:
            self.connection.rollback()
            log.warning("Purchase %s was not saved: %s", purchase.invoice_number, error)
            raise_friendly(error)
        log.info("Purchase %s saved: invoice %s, total %s", purchase_id, purchase.invoice_number, purchase_total)
        return purchase_id

    def pay_in_full(self, purchase_id: int, user_id: int, payment_date: date) -> int:
        """Record one cash payment for the whole outstanding amount of a purchase."""
        self._require_valid_id(purchase_id, "Purchase")
        balance = self.payment_service.get_purchase_balance(purchase_id)
        if balance is None:
            raise ValueError("Purchase not found.")
        payment = SupplierPayment(
            purchase_id=purchase_id,
            user_id=user_id,
            amount=balance["outstanding_amount"],
            payment_date=payment_date,
            payment_method="Cash",
            reference_note="Paid when the purchase was entered",
        )
        return self.payment_service.record_payment(payment)

    def list_purchases(self) -> list[Purchase]:
        """Return all purchases, newest first."""
        return self.purchase_repository.get_all()

    def get_purchase(self, purchase_id: int) -> Optional[Purchase]:
        """Return a purchase by ID, or None when it does not exist."""
        self._require_valid_id(purchase_id, "Purchase")
        return self.purchase_repository.get_by_id(purchase_id)

    def get_items(self, purchase_id: int) -> list[PurchaseItem]:
        """Return all line items for a purchase."""
        self._require_valid_id(purchase_id, "Purchase")
        return self.purchase_repository.get_items(purchase_id)

    def list_by_supplier(self, supplier_id: int) -> list[Purchase]:
        """Return one supplier's purchases, newest first."""
        self._require_valid_id(supplier_id, "Supplier")
        return self.purchase_repository.get_by_supplier(supplier_id)

    def search_purchases(
        self,
        supplier_id: Optional[int] = None,
        start: Optional[date] = None,
        end: Optional[date] = None,
        invoice: str = "",
    ) -> list[Purchase]:
        """Filter purchases by supplier, inclusive date range and invoice text."""
        if supplier_id is not None:
            self._require_valid_id(supplier_id, "Supplier")
        if start is not None and end is not None and start > end:
            raise ValueError("From date must not be after To date.")
        text = (invoice or "").strip()
        return self.purchase_repository.search(supplier_id, start, end, text)

    def get_named_items(self, purchase_id: int) -> list[NamedItem]:
        """Return a purchase's items with medicine name, batch number and expiry date."""
        self._require_valid_id(purchase_id, "Purchase")
        return self.purchase_repository.get_named_items(purchase_id)

    # ------------------------------------------------------------------
    # Validation and database helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _require_valid_id(value: Optional[int], label: str) -> None:
        valid_id(value, f"{label.lower()} ID")

    @staticmethod
    def _as_decimal(value, label: str) -> Decimal:
        try:
            result = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError(f"{label} must be a valid number.") from None

        if not result.is_finite():
            raise ValueError(f"{label} must be a finite number.")
        return result

    def _validate_purchase(self, purchase: Purchase) -> None:
        if purchase is None:
            raise ValueError("Purchase information is required.")

        self._require_valid_id(purchase.supplier_id, "Supplier")
        self._require_valid_id(purchase.user_id, "User")

        if purchase.purchase_id is not None:
            raise ValueError("A new purchase must not already have a purchase ID.")

        purchase.invoice_number = required_text(purchase.invoice_number, "Invoice number", 50)

        if not isinstance(purchase.purchase_date, date) or isinstance(purchase.purchase_date, datetime):
            raise ValueError("A valid purchase date is required.")
        if purchase.purchase_date > date.today():
            raise ValueError("Purchase date cannot be in the future.")

        total = self._as_decimal(purchase.total_amount, "Purchase total")
        if total < 0:
            raise ValueError("Purchase total cannot be negative.")
        if total > _MAX_MONEY:
            raise ValueError("Purchase total exceeds the database limit.")
        if total != total.quantize(_CENT):
            raise ValueError("Purchase total can have at most two decimal places.")

        purchase.payment_status = "Unpaid"

    def _validate_items(
        self,
        items: list[PurchaseItem],
    ) -> list[tuple[PurchaseItem, str, date]]:
        if not isinstance(items, list) or not items:
            raise ValueError("At least one purchase item is required.")

        validated: list[tuple[PurchaseItem, str, date]] = []
        for position, item in enumerate(items, start=1):
            prefix = f"Purchase item {position}: "
            if item is None:
                raise ValueError(prefix + "item information is required.")

            self._require_valid_id(item.medicine_id, "Medicine")

            quantity_boxes = self._require_non_negative_int(item.quantity_boxes, "Quantity in boxes", prefix)
            quantity_strips = self._require_non_negative_int(item.quantity_strips, "Quantity in strips", prefix)
            quantity_units = self._require_non_negative_int(item.quantity_units, "Quantity in units", prefix)
            units_per_strip = self._require_positive_int(
                item.units_per_strip_snapshot, "Units per strip", prefix
            )
            strips_per_box = self._require_positive_int(
                item.strips_per_box_snapshot, "Strips per box", prefix
            )
            total_base_quantity = self._require_positive_int(
                item.total_base_quantity, "Total base quantity", prefix
            )

            expected_quantity = (
                quantity_boxes * strips_per_box * units_per_strip
                + quantity_strips * units_per_strip
                + quantity_units
            )
            if expected_quantity <= 0:
                raise ValueError(prefix + "at least one unit must be purchased.")
            if total_base_quantity != expected_quantity:
                raise ValueError(
                    prefix
                    + f"total_base_quantity must be {expected_quantity} based on boxes, strips, and units."
                )

            unit_price = self._as_decimal(
                item.purchase_price_per_base_unit, prefix + "Purchase price per base unit"
            )
            if unit_price < 0:
                raise ValueError(prefix + "purchase price cannot be negative.")
            if unit_price > _MAX_UNIT_PRICE:
                raise ValueError(prefix + "purchase price exceeds the database limit.")
            if unit_price != unit_price.quantize(_FOUR_PLACES):
                raise ValueError(prefix + "purchase price can have at most four decimal places.")

            line_total = self._as_decimal(item.line_total, prefix + "Line total")
            if line_total < 0 or line_total != line_total.quantize(_CENT):
                raise ValueError(prefix + "line total must be non-negative with at most two decimal places.")
            if line_total > _MAX_MONEY:
                raise ValueError(prefix + "line total exceeds the database limit.")
            if item.purchase_price_per_unit is None:
                expected_line_total = round_money(unit_price * total_base_quantity)
            else:
                unit, strip, box = item.prices()
                expected_line_total = round_money(unit * quantity_units + strip * quantity_strips + box * quantity_boxes)
                if unit_price != (line_total / total_base_quantity).quantize(_FOUR_PLACES, ROUND_HALF_UP):
                    raise ValueError(prefix + "The unit cost does not match this batch.")
            if line_total != expected_line_total:
                raise ValueError(
                    prefix
                    + f"line total must equal purchase price × quantity ({expected_line_total})."
                )

            batch_number = getattr(item, "batch_number", None)
            if not isinstance(batch_number, str) or not batch_number.strip():
                raise ValueError(prefix + "batch number is required.")
            batch_number = batch_number.strip()
            if len(batch_number) > 50:
                raise ValueError(prefix + "batch number cannot exceed 50 characters.")

            expiry_date = getattr(item, "expiry_date", None)
            if isinstance(expiry_date, datetime):
                expiry_date = expiry_date.date()
            if not isinstance(expiry_date, date):
                raise ValueError(prefix + "a valid batch expiry date is required.")
            if expiry_date < date.today():
                raise ValueError(prefix + "batch expiry date cannot be in the past.")

            validated.append((item, batch_number, expiry_date))

        return validated

    @staticmethod
    def _require_non_negative_int(value, label: str, prefix: str) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(prefix + f"{label} must be a non-negative whole number.")
        return value

    @staticmethod
    def _require_positive_int(value, label: str, prefix: str) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(prefix + f"{label} must be a positive whole number.")
        return value

    def _insert_inventory_batch(
        self,
        medicine_id: int,
        purchase_item_id: int,
        batch_number: str,
        expiry_date: date,
        total_base_quantity: int,
    ) -> int:
        """Insert the inventory batch without committing the outer transaction.

        Each purchase item receives a new ID and the schema enforces one batch
        per purchase_item_id, so a fresh row is inserted for every item.
        """
        cursor = self.connection.cursor()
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
            VALUES (?, ?, ?, ?, ?, 0)
            """,
            (
                medicine_id,
                purchase_item_id,
                batch_number,
                expiry_date,
                total_base_quantity,
            ),
        )
        row = cursor.fetchone()
        if row is None:
            raise RuntimeError("The database did not return an inventory-batch ID.")
        return row[0]
