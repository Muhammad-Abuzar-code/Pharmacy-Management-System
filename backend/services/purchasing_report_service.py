from datetime import date
from decimal import Decimal
from typing import Optional

import pyodbc

from backend.repositories.report_repository import ReportRepository
from backend.services.auth_service import AuthService, Session
from backend.services.supplier_payment_service import SupplierPaymentService
from backend.utils.helpers import round_money

ZERO = Decimal("0.00")
BUCKETS = ("0-30", "31-60", "61-90", "over 90")


def bucket_name(age_days: int) -> str:
    """Name of the aging bucket for an outstanding purchase of this age."""
    if age_days <= 30:
        return "0-30"
    if age_days <= 60:
        return "31-60"
    if age_days <= 90:
        return "61-90"
    return "over 90"


def money(value) -> Decimal:
    if value is None:
        return ZERO
    return round_money(Decimal(value))


class PurchasingReportService:
    """Admin-only reports about purchases, stock value and what we owe suppliers."""

    def __init__(
        self,
        connection: pyodbc.Connection,
        report_repository: Optional[ReportRepository] = None,
        payment_service: Optional[SupplierPaymentService] = None,
    ):
        self.report_repository = report_repository or ReportRepository(connection)
        self.payment_service = payment_service or SupplierPaymentService(connection)

    def purchases_by_supplier(self, session: Session, start: date, end: date) -> list[dict]:
        AuthService().require_admin(session)
        if start > end:
            raise ValueError("From date must not be after To date.")
        rows = self.report_repository.purchases_by_supplier(start, end)
        for row in rows:
            row["total"] = money(row["total"])
            row["paid"] = money(row["paid"])
        return rows

    def stock_valuation(self, session: Session, today: Optional[date] = None) -> dict:
        """Per-medicine rows plus totals; sellable, expired and quarantined values are kept apart."""
        AuthService().require_admin(session)
        if today is None:
            today = date.today()
        rows = self.report_repository.stock_value_by_medicine(today)
        totals = {"sellable": ZERO, "expired": ZERO, "quarantined": ZERO}
        for row in rows:
            for kind in totals:
                row[kind + "_value"] = money(row[kind + "_value"])
                totals[kind] += row[kind + "_value"]
        return {
            "rows": rows,
            "sellable_total": totals["sellable"],
            "expired_total": totals["expired"],
            "quarantined_total": totals["quarantined"],
        }

    def supplier_dues(self, session: Session) -> list[dict]:
        """What is still owed, per supplier, biggest debt first."""
        AuthService().require_admin(session)
        dues = {}
        for purchase in self.payment_service.list_outstanding_purchases():
            supplier_id = purchase["supplier_id"]
            if supplier_id not in dues:
                dues[supplier_id] = {
                    "supplier_id": supplier_id,
                    "supplier_name": purchase["supplier_name"],
                    "purchase_count": 0,
                    "outstanding": ZERO,
                }
            dues[supplier_id]["purchase_count"] += 1
            dues[supplier_id]["outstanding"] += money(purchase["outstanding_amount"])
        rows = list(dues.values())
        rows.sort(key=lambda row: row["outstanding"], reverse=True)
        return rows

    def supplier_aging(self, session: Session, as_of: Optional[date] = None) -> list[dict]:
        """Outstanding amount per supplier in the buckets 0-30, 31-60, 61-90 and over 90 days old."""
        AuthService().require_admin(session)
        if as_of is None:
            as_of = date.today()
        aging = {}
        for purchase in self.payment_service.list_outstanding_purchases():
            supplier_id = purchase["supplier_id"]
            if supplier_id not in aging:
                row = {"supplier_id": supplier_id, "supplier_name": purchase["supplier_name"], "total": ZERO}
                for name in BUCKETS:
                    row[name] = ZERO
                aging[supplier_id] = row
            age_days = (as_of - purchase["purchase_date"]).days
            amount = money(purchase["outstanding_amount"])
            aging[supplier_id][bucket_name(age_days)] += amount
            aging[supplier_id]["total"] += amount
        rows = list(aging.values())
        rows.sort(key=lambda row: row["supplier_name"])
        return rows
