from decimal import Decimal
from typing import Optional

from backend.database.base import BaseRepository
from backend.models.supplier_payment import SupplierPayment


_ZERO = Decimal("0.00")


class SupplierPaymentRepository(BaseRepository):
    """Database operations for supplier payments.

    The ``supplier_payments`` table is linked to ``purchases`` by
    ``purchase_id``; it has no ``supplier_id`` column. Supplier-specific
    history and balances are therefore retrieved by joining through
    ``purchases``.

    This repository deliberately does not commit transactions. The service
    layer coordinates payment insertion and purchase-status updates in one
    transaction so either both changes succeed or neither does.
    """

    _PAYMENT_COLUMNS = """
        sp.payment_id,
        sp.purchase_id,
        sp.user_id,
        sp.amount,
        sp.payment_date,
        sp.payment_method,
        sp.reference_note,
        sp.created_at
    """

    @staticmethod
    def _to_model(row) -> SupplierPayment:
        """Convert a supplier_payments row into its dataclass model."""
        return SupplierPayment(
            purchase_id=row.purchase_id,
            user_id=row.user_id,
            amount=row.amount,
            payment_date=row.payment_date,
            payment_method=row.payment_method,
            reference_note=row.reference_note,
            payment_id=row.payment_id,
            created_at=row.created_at,
        )

    def get_all(self) -> list[SupplierPayment]:
        """Return all supplier payments, newest first."""
        query = f"""
            SELECT
                {self._PAYMENT_COLUMNS}
            FROM supplier_payments AS sp
            ORDER BY sp.payment_date DESC, sp.payment_id DESC
        """
        rows = self._execute(query).fetchall()
        return [self._to_model(row) for row in rows]

    def get_by_id(self, payment_id: int) -> Optional[SupplierPayment]:
        """Return one payment by ID, or ``None`` if it does not exist."""
        query = f"""
            SELECT
                {self._PAYMENT_COLUMNS}
            FROM supplier_payments AS sp
            WHERE sp.payment_id = ?
        """
        row = self._execute(query, (payment_id,)).fetchone()
        return self._to_model(row) if row else None

    def get_by_purchase_id(self, purchase_id: int) -> list[SupplierPayment]:
        """Return the payment history for one purchase."""
        query = f"""
            SELECT
                {self._PAYMENT_COLUMNS}
            FROM supplier_payments AS sp
            WHERE sp.purchase_id = ?
            ORDER BY sp.payment_date DESC, sp.payment_id DESC
        """
        rows = self._execute(query, (purchase_id,)).fetchall()
        return [self._to_model(row) for row in rows]

    def get_by_supplier_id(self, supplier_id: int) -> list[SupplierPayment]:
        """Return all payments for purchases belonging to a supplier."""
        query = f"""
            SELECT
                {self._PAYMENT_COLUMNS}
            FROM supplier_payments AS sp
            INNER JOIN purchases AS p
                ON p.purchase_id = sp.purchase_id
            WHERE p.supplier_id = ?
            ORDER BY sp.payment_date DESC, sp.payment_id DESC
        """
        rows = self._execute(query, (supplier_id,)).fetchall()
        return [self._to_model(row) for row in rows]

    def create(self, payment: SupplierPayment) -> int:
        """Insert a payment and return its generated ID.

        No commit is issued here; ``SupplierPaymentService`` owns the
        transaction that also updates the purchase's payment status.
        """
        query = "EXEC dbo.StoreAddSupplierPayment ?, ?, ?, ?, ?, ?"
        row = self._execute(
            query,
            (
                payment.purchase_id,
                payment.user_id,
                payment.amount,
                payment.payment_date,
                payment.payment_method,
                payment.reference_note,
            ),
        ).fetchone()

        if row is None:
            raise RuntimeError("The database did not return a supplier-payment ID.")
        return row[0]

    def get_purchase_payment_summary(
        self,
        purchase_id: int,
        *,
        lock_for_update: bool = False,
    ) -> Optional[dict[str, object]]:
        """Return a purchase's total, paid amount, balance, and supplier ID.

        When ``lock_for_update`` is true, SQL Server holds an update lock on
        the purchase row until the caller commits or rolls back. The payment
        service uses this to serialize concurrent payments against the same
        purchase and prevent two cashiers from both paying the same balance.
        """
        purchase_table_hint = " WITH (UPDLOCK, HOLDLOCK)" if lock_for_update else ""
        query = f"""
            SELECT
                p.purchase_id,
                p.supplier_id,
                p.total_amount,
                COALESCE((
                    SELECT SUM(sp.amount)
                    FROM supplier_payments AS sp
                    WHERE sp.purchase_id = p.purchase_id
                ), CAST(0 AS DECIMAL(12, 2))) AS paid_amount
            FROM purchases AS p{purchase_table_hint}
            WHERE p.purchase_id = ?
        """
        row = self._execute(query, (purchase_id,)).fetchone()
        if row is None:
            return None

        total_amount = row.total_amount or _ZERO
        paid_amount = row.paid_amount or _ZERO
        outstanding_amount = total_amount - paid_amount

        return {
            "purchase_id": row.purchase_id,
            "supplier_id": row.supplier_id,
            "total_amount": total_amount,
            "paid_amount": paid_amount,
            "outstanding_amount": outstanding_amount,
            "payment_status": self._status_for(total_amount, paid_amount),
        }

    def get_supplier_balance(self, supplier_id: int) -> dict[str, Decimal | int]:
        """Return aggregate purchase, paid, and outstanding totals for a supplier."""
        query = """
            SELECT
                COUNT_BIG(*) AS purchase_count,
                COALESCE(SUM(p.total_amount), CAST(0 AS DECIMAL(38, 2)))
                    AS total_purchase_amount,
                COALESCE(SUM(COALESCE(payment_totals.paid_amount, 0)),
                    CAST(0 AS DECIMAL(38, 2))) AS total_paid_amount
            FROM purchases AS p
            OUTER APPLY (
                SELECT SUM(sp.amount) AS paid_amount
                FROM supplier_payments AS sp
                WHERE sp.purchase_id = p.purchase_id
            ) AS payment_totals
            WHERE p.supplier_id = ?
        """
        row = self._execute(query, (supplier_id,)).fetchone()
        if row is None:
            return {
                "purchase_count": 0,
                "total_purchase_amount": _ZERO,
                "total_paid_amount": _ZERO,
                "outstanding_amount": _ZERO,
            }

        total_purchases = row.total_purchase_amount or _ZERO
        total_paid = row.total_paid_amount or _ZERO
        return {
            "purchase_count": int(row.purchase_count or 0),
            "total_purchase_amount": total_purchases,
            "total_paid_amount": total_paid,
            "outstanding_amount": total_purchases - total_paid,
        }

    def get_total_paid_for_purchase(self, purchase_id: int) -> Decimal:
        """Return the sum of payments recorded against one purchase."""
        query = """
            SELECT COALESCE(SUM(amount), CAST(0 AS DECIMAL(12, 2))) AS total_paid
            FROM supplier_payments
            WHERE purchase_id = ?
        """
        row = self._execute(query, (purchase_id,)).fetchone()
        return row.total_paid if row and row.total_paid is not None else _ZERO

    def list_outstanding_purchases(
        self,
        supplier_id: Optional[int] = None,
    ) -> list[dict[str, object]]:
        """Return purchases with a positive outstanding balance.

        If ``supplier_id`` is provided, results are limited to that supplier.
        Each result includes purchase identifiers, invoice/date, total, paid,
        outstanding, and the status calculated from actual payment records.
        """
        supplier_filter = "AND p.supplier_id = ?" if supplier_id is not None else ""
        params = (supplier_id,) if supplier_id is not None else ()
        query = f"""
            SELECT
                p.purchase_id,
                p.supplier_id,
                s.name AS supplier_name,
                p.invoice_number,
                p.purchase_date,
                p.total_amount,
                COALESCE(payment_totals.paid_amount, 0) AS paid_amount
            FROM purchases AS p
            INNER JOIN suppliers AS s
                ON s.supplier_id = p.supplier_id
            OUTER APPLY (
                SELECT SUM(sp.amount) AS paid_amount
                FROM supplier_payments AS sp
                WHERE sp.purchase_id = p.purchase_id
            ) AS payment_totals
            WHERE p.total_amount > COALESCE(payment_totals.paid_amount, 0)
              {supplier_filter}
            ORDER BY p.purchase_date ASC, p.purchase_id ASC
        """
        rows = self._execute(query, params).fetchall()
        results: list[dict[str, object]] = []
        for row in rows:
            total_amount = row.total_amount or _ZERO
            paid_amount = row.paid_amount or _ZERO
            results.append(
                {
                    "purchase_id": row.purchase_id,
                    "supplier_id": row.supplier_id,
                    "supplier_name": row.supplier_name,
                    "invoice_number": row.invoice_number,
                    "purchase_date": row.purchase_date,
                    "total_amount": total_amount,
                    "paid_amount": paid_amount,
                    "outstanding_amount": total_amount - paid_amount,
                    "payment_status": self._status_for(total_amount, paid_amount),
                }
            )
        return results

    @staticmethod
    def _status_for(total_amount: Decimal, paid_amount: Decimal) -> str:
        if paid_amount <= 0:
            return "Unpaid"
        if paid_amount >= total_amount:
            return "Paid"
        return "Partial"
