import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

import pyodbc

from backend.models.supplier_payment import SupplierPayment
from backend.repositories.purchase_repository import PurchaseRepository
from backend.repositories.supplier_payment_repository import SupplierPaymentRepository
from backend.utils.db_errors import raise_friendly
from backend.utils.validators import valid_id

log = logging.getLogger(__name__)


_CENT = Decimal("0.01")
_MAX_MONEY = Decimal("9999999999.99")  # SQL Server DECIMAL(12, 2)
_PAYMENT_METHODS = {
    "cash": "Cash",
    "bank transfer": "Bank Transfer",
    "cheque": "Cheque",
    "online": "Online",
}


class SupplierPaymentService:
    """Business rules for recording and reviewing supplier payments.

    Payments are recorded against a purchase because the current database
    schema has ``supplier_payments.purchase_id`` rather than a direct
    ``supplier_id``. Supplier-level history and balances are calculated by
    joining payments to their purchases.
    """

    def __init__(
        self,
        connection: pyodbc.Connection,
        supplier_payment_repository: Optional[SupplierPaymentRepository] = None,
        purchase_repository: Optional[PurchaseRepository] = None,
    ):
        self.connection = connection
        self.supplier_payment_repository = (
            supplier_payment_repository
            or SupplierPaymentRepository(connection)
        )
        self.purchase_repository = purchase_repository or PurchaseRepository(connection)

    def list_payments(self) -> list[SupplierPayment]:
        """Return all supplier payments, newest first."""
        return self.supplier_payment_repository.get_all()

    def get_payment(self, payment_id: int) -> Optional[SupplierPayment]:
        """Return a payment by ID, or ``None`` if it does not exist."""
        self._require_valid_id(payment_id, "Payment")
        return self.supplier_payment_repository.get_by_id(payment_id)

    def get_payments_for_purchase(self, purchase_id: int) -> list[SupplierPayment]:
        """Return payment history for a purchase."""
        self._require_valid_id(purchase_id, "Purchase")
        return self.supplier_payment_repository.get_by_purchase_id(purchase_id)

    def get_payments_for_supplier(self, supplier_id: int) -> list[SupplierPayment]:
        """Return payment history for all purchases from a supplier."""
        self._require_valid_id(supplier_id, "Supplier")
        return self.supplier_payment_repository.get_by_supplier_id(supplier_id)

    def record_payment(self, payment: SupplierPayment) -> int:
        """Record a payment and update its purchase status atomically.

        A payment cannot exceed the purchase's current outstanding balance.
        The purchase row is locked while the balance is checked and the
        payment is inserted, preventing concurrent payments from overpaying
        the same purchase when all payments are written through this service.
        """
        self._validate_payment(payment)

        try:
            summary = self.supplier_payment_repository.get_purchase_payment_summary(
                payment.purchase_id,
                lock_for_update=True,
            )
            if summary is None:
                raise ValueError("Purchase not found.")

            outstanding = self._as_decimal(
                summary["outstanding_amount"], "Outstanding balance"
            ).quantize(_CENT)
            amount = self._as_decimal(payment.amount, "Payment amount").quantize(_CENT)

            if outstanding <= 0:
                raise ValueError("This purchase has no outstanding balance.")
            if amount > outstanding:
                raise ValueError(
                    f"Payment amount ({amount}) cannot exceed the outstanding balance ({outstanding})."
                )

            payment_id = self.supplier_payment_repository.create(payment)
            if not isinstance(payment_id, int) or payment_id <= 0:
                raise RuntimeError("The database did not return a valid payment ID.")

            new_paid_amount = self._as_decimal(
                summary["paid_amount"], "Paid amount"
            ) + amount
            total_amount = self._as_decimal(
                summary["total_amount"], "Purchase total"
            )
            new_status = self._payment_status(total_amount, new_paid_amount)

            self.purchase_repository.update_payment_status(
                payment.purchase_id,
                new_status,
            )
            self.connection.commit()
        except Exception as error:
            self.connection.rollback()
            log.warning("Payment for purchase %s was not saved: %s", payment.purchase_id, error)
            raise_friendly(error)

        payment.payment_id = payment_id
        log.info("Payment %s of %s saved for purchase %s (%s), purchase is now %s",
                 payment_id, amount, payment.purchase_id, payment.payment_method, new_status)
        return payment_id

    def get_purchase_balance(self, purchase_id: int) -> Optional[dict[str, object]]:
        """Return total, paid, outstanding, and derived status for a purchase."""
        self._require_valid_id(purchase_id, "Purchase")
        return self.supplier_payment_repository.get_purchase_payment_summary(
            purchase_id
        )

    def get_supplier_balance(self, supplier_id: int) -> dict[str, Decimal | int]:
        """Return aggregate purchase, paid, and outstanding amounts for a supplier."""
        self._require_valid_id(supplier_id, "Supplier")
        return self.supplier_payment_repository.get_supplier_balance(supplier_id)

    def list_outstanding_purchases(
        self,
        supplier_id: Optional[int] = None,
    ) -> list[dict[str, object]]:
        """List purchases that still have an unpaid balance."""
        if supplier_id is not None:
            self._require_valid_id(supplier_id, "Supplier")
        return self.supplier_payment_repository.list_outstanding_purchases(supplier_id)

    def refresh_purchase_payment_status(self, purchase_id: int) -> str:
        """Recalculate and persist status from the purchase's payment history.

        This is useful for correcting statuses on older records. It does not
        add or remove payments. Returns ``Unpaid``, ``Partial``, or ``Paid``.
        """
        self._require_valid_id(purchase_id, "Purchase")
        try:
            summary = self.supplier_payment_repository.get_purchase_payment_summary(
                purchase_id,
                lock_for_update=True,
            )
            if summary is None:
                raise ValueError("Purchase not found.")

            status = self._payment_status(
                self._as_decimal(summary["total_amount"], "Purchase total"),
                self._as_decimal(summary["paid_amount"], "Paid amount"),
            )
            self.purchase_repository.update_payment_status(purchase_id, status)
            self.connection.commit()
        except Exception as error:
            self.connection.rollback()
            raise_friendly(error)
        return status

    # ------------------------------------------------------------------
    # Validation helpers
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

    @classmethod
    def _normalize_payment_method(cls, method: str) -> str:
        if not isinstance(method, str):
            raise ValueError(
                "Payment method must be Cash, Bank Transfer, Cheque, or Online."
            )
        normalized = _PAYMENT_METHODS.get(method.strip().casefold())
        if normalized is None:
            raise ValueError(
                "Payment method must be Cash, Bank Transfer, Cheque, or Online."
            )
        return normalized

    def _validate_payment(self, payment: SupplierPayment) -> None:
        if payment is None:
            raise ValueError("Supplier payment information is required.")
        if not isinstance(payment, SupplierPayment):
            raise ValueError("A SupplierPayment object is required.")

        self._require_valid_id(payment.purchase_id, "Purchase")
        self._require_valid_id(payment.user_id, "User")
        if payment.payment_id is not None:
            raise ValueError("A new payment must not already have a payment ID.")

        amount = self._as_decimal(payment.amount, "Payment amount")
        if amount <= 0:
            raise ValueError("Payment amount must be greater than zero.")
        if amount > _MAX_MONEY:
            raise ValueError("Payment amount exceeds the database limit.")
        if amount != amount.quantize(_CENT):
            raise ValueError("Payment amount can have at most two decimal places.")
        payment.amount = amount

        if not isinstance(payment.payment_date, date) or isinstance(
            payment.payment_date, datetime
        ):
            raise ValueError("A valid payment date is required.")
        if payment.payment_date > date.today():
            raise ValueError("Payment date cannot be in the future.")

        payment.payment_method = self._normalize_payment_method(
            payment.payment_method
        )

        if payment.reference_note is not None:
            if not isinstance(payment.reference_note, str):
                raise ValueError("Payment reference must be text.")
            payment.reference_note = payment.reference_note.strip() or None
            if payment.reference_note and len(payment.reference_note) > 255:
                raise ValueError("Payment reference cannot exceed 255 characters.")

    @staticmethod
    def _payment_status(total_amount: Decimal, paid_amount: Decimal) -> str:
        if paid_amount <= 0:
            return "Unpaid"
        if paid_amount >= total_amount:
            return "Paid"
        return "Partial"
