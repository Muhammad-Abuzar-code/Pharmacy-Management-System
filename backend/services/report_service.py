from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Optional

import pyodbc

from backend.utils.helpers import money_share, round_money
from backend.models.detail import SalesRow
from backend.repositories.inventory_repository import InventoryRepository
from backend.repositories.purchase_repository import PurchaseRepository
from backend.repositories.return_repository import ReturnRepository
from backend.repositories.sale_repository import SaleRepository


def day_start(day: date) -> datetime:
    return datetime.combine(day, time.min)


def next_day_start(day: date) -> datetime:
    """Midnight after `day`. Used as the excluded end of a date range."""
    return datetime.combine(day + timedelta(days=1), time.min)


@dataclass
class Profit:
    net_sales: Decimal = Decimal("0")
    cost: Decimal = Decimal("0")
    daily: dict[date, "Profit"] = field(default_factory=dict, compare=False, repr=False)

    @property
    def gross(self):
        return self.net_sales - self.cost


class ReportService:
    """Reports include both the start and end dates."""

    def __init__(
        self,
        connection: pyodbc.Connection,
        sale_repository: Optional[SaleRepository] = None,
        purchase_repository: Optional[PurchaseRepository] = None,
        return_repository: Optional[ReturnRepository] = None,
        inventory_repository: Optional[InventoryRepository] = None,
    ):
        self.sale_repository = sale_repository or SaleRepository(connection)
        self.purchase_repository = purchase_repository or PurchaseRepository(connection)
        self.return_repository = return_repository or ReturnRepository(connection)
        self.inventory_repository = inventory_repository or InventoryRepository(connection)

    def gross_profit(self, start: date, end: date) -> Decimal:
        return self.profit_for_range(start, end).gross

    def profit_for_range(self, start: date, end: date) -> Profit:
        if start > end:
            raise ValueError("From date must not be after To date.")
        total = Profit()
        for day, revenue, cost in self._profit_movements(start, end):
            if day not in total.daily:
                total.daily[day] = Profit()
            total.daily[day].net_sales += revenue
            total.daily[day].cost += cost

        # Allocate fractional cents cumulatively so the displayed days add up to the range.
        running_cost = Decimal(0)
        for day in sorted(total.daily):
            detail = total.daily[day]
            running_cost += detail.cost
            detail.cost = round_money(running_cost) - total.cost
            total.cost += detail.cost
            total.net_sales += detail.net_sales
        return total

    def profit_periods(self, start: date, end: date) -> dict[str, Profit]:
        starts = {
            "Daily": end,
            "Weekly": end - timedelta(days=end.weekday()),
            "Monthly": end.replace(day=1),
            "Yearly": end.replace(month=1, day=1),
            "Selected": start,
        }
        totals = {name: Profit() for name in starts}
        for day, revenue, cost in self._profit_movements(min(starts.values()), end):
            for name, first in starts.items():
                if day >= first:
                    totals[name].net_sales += revenue
                    totals[name].cost += cost
        for total in totals.values():
            total.cost = round_money(total.cost)
        return totals

    def _profit_movements(self, start, end):
        lines = self.sale_repository.profit_lines(day_start(start), next_day_start(end))
        for when, revenue, tax, sold, invoice, units, returned, refund, resellable, previous in lines:
            # Allocate the invoice total before rounding, even for discounted boxes.
            cost = invoice * sold / units
            if returned:
                revenue = money_share(tax, returned, sold, previous) - refund
                cost = -invoice * returned / units if resellable else Decimal("0")
            yield when.date(), revenue, cost

    def sales_total(self, start: date, end: date) -> Decimal:
        sales = self.get_sales(start, end)
        total = Decimal("0.00")
        for sale in sales:
            total = total + sale.total_amount
        return total

    def returns_total(self, start: date, end: date) -> Decimal:
        returns = self.return_repository.get_by_date_range(day_start(start), next_day_start(end))
        total = Decimal("0.00")
        for sales_return in returns:
            total = total + sales_return.total_amount
        return total

    def purchases_total(self, start: date, end: date) -> Decimal:
        # PurchaseRepository has no date filter yet, so filter here.
        purchases = self.purchase_repository.get_all()
        total = Decimal("0.00")
        for purchase in purchases:
            if start <= purchase.purchase_date <= end:
                total = total + purchase.total_amount
        return total

    def daily_sales(self, start: date, end: date) -> dict[date, Decimal]:
        """Sales total per calendar day in [start, end]; days without sales map to 0."""
        totals = {}
        day = start
        while day <= end:
            totals[day] = Decimal("0.00")
            day = day + timedelta(days=1)
        for sale in self.get_sales(start, end):
            sale_day = sale.sale_date.date()
            totals[sale_day] = totals[sale_day] + sale.total_amount
        return totals

    def low_stock_report(self) -> list:
        return self.inventory_repository.get_low_stock()

    def near_expiry_report(self, within_days: int) -> list:
        return self.inventory_repository.get_near_expiry(within_days)

    def sales_summary(self, start: date, end: date) -> dict:
        sales = self.get_sales(start, end)
        discount = Decimal("0.00")
        tax = Decimal("0.00")
        for sale in sales:
            discount = discount + sale.discount
            tax = tax + sale.tax_amount
        gross = sum((sale.total_amount for sale in sales), Decimal("0.00"))
        returns = self.returns_total(start, end)
        return {
            "sales_count": len(sales),
            "sales_total": gross,
            "discount_total": discount,
            "tax_total": tax,
            "returns_total": returns,
            "net_sales": gross - returns,
        }

    def get_sales(self, start: date, end: date) -> list:
        return self.sale_repository.get_by_date_range(day_start(start), next_day_start(end))

    def sales_by_medicine(self, start: date, end: date) -> list[SalesRow]:
        return self.sales_by("medicine", start, end)

    def sales_by_category(self, start: date, end: date) -> list[SalesRow]:
        """Medicines without a category are listed as Uncategorized."""
        return self.sales_by("category", start, end)

    def sales_by_cashier(self, start: date, end: date) -> list[SalesRow]:
        return self.sales_by("cashier", start, end)

    def sales_by(self, group: str, start: date, end: date) -> list[SalesRow]:
        """Gross sold, refunded and net per group. A group with only returns shows gross 0."""
        first = day_start(start)
        last = next_day_start(end)
        rows = {}
        for name, amount in self.sale_repository.get_gross_by(group, first, last):
            rows[name] = SalesRow(name, amount, Decimal("0.00"))
        for name, amount in self.return_repository.get_refunds_by(group, first, last):
            if name not in rows:
                rows[name] = SalesRow(name, Decimal("0.00"), Decimal("0.00"))
            rows[name].returned = amount
        return sorted(rows.values(), key=lambda row: row.name)

    def returns_summary(self, start: date, end: date) -> dict:
        """Number of returns, units returned and refund total in the date range."""
        count, units, refunds = self.return_repository.get_totals(day_start(start), next_day_start(end))
        return {"returns_count": count, "units_returned": units, "refund_total": refunds}
