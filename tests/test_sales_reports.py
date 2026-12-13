from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from backend.repositories.return_repository import ReturnRepository
from backend.repositories.sale_repository import SaleRepository
from backend.services.report_service import ReportService
from fakes import FakeConnection, FakeSqlConnection

START = date(2026, 1, 1)
END = date(2026, 1, 31)


def test_custom_profit_allocates_fractional_costs_across_active_days():
    def lines(start, stop):
        assert start == datetime(2026, 1, 1) and stop == datetime(2026, 2, 1)
        for day in (31, 1, 15):
            yield datetime(2026, 1, day), Decimal(2), 0, 1, Decimal(1), 3, None, 0, True, 0

    result = ReportService(FakeConnection(), NS(profit_lines=lines)).profit_for_range(START, END)
    assert result.gross == 5
    assert result.daily[date(2026, 1, 15)].cost == Decimal("0.34")
    assert sum(item.gross for item in result.daily.values()) == result.gross


class FakeSales:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def get_gross_by(self, group, start, end):
        self.calls.append((group, start, end))
        return self.rows


class FakeReturns:
    def __init__(self, rows, totals=(0, 0, Decimal("0"))):
        self.rows = rows
        self.totals = totals
        self.calls = []

    def get_refunds_by(self, group, start, end):
        self.calls.append((group, start, end))
        return self.rows

    def get_totals(self, start, end):
        self.calls.append(("totals", start, end))
        return self.totals


def make_service(sales_rows, return_rows, totals=(0, 0, Decimal("0"))):
    sales = FakeSales(sales_rows)
    returns = FakeReturns(return_rows, totals)
    service = ReportService(FakeConnection(), sale_repository=sales, return_repository=returns)
    return service, sales, returns


def test_gross_returned_and_net_per_medicine():
    service, sales, returns = make_service(
        [("Aspirin", Decimal("100.00")), ("Panadol", Decimal("50.00"))],
        [("Panadol", Decimal("20.00"))],
    )
    rows = service.sales_by_medicine(START, END)
    assert [row.name for row in rows] == ["Aspirin", "Panadol"]
    assert rows[0].net == Decimal("100.00")
    assert rows[1].gross == Decimal("50.00")
    assert rows[1].returned == Decimal("20.00")
    assert rows[1].net == Decimal("30.00")


def test_a_group_with_only_returns_is_still_listed():
    service, sales, returns = make_service([], [("Old stock", Decimal("8.00"))])
    rows = service.sales_by_category(START, END)
    assert rows[0].gross == Decimal("0.00")
    assert rows[0].net == Decimal("-8.00")


def test_end_date_is_included_in_the_range():
    service, sales, returns = make_service([], [])
    service.sales_by_cashier(START, END)
    group, first, last = sales.calls[0]
    assert group == "cashier"
    assert first == datetime(2026, 1, 1)
    assert last == datetime(2026, 2, 1)
    assert returns.calls[0] == ("cashier", first, last)


def test_returns_summary():
    service, sales, returns = make_service([], [], totals=(3, 12, Decimal("45.50")))
    summary = service.returns_summary(START, END)
    assert summary == {"returns_count": 3, "units_returned": 12, "refund_total": Decimal("45.50")}


# ---- the SQL itself

def test_category_sql_uses_left_join_and_uncategorized():
    connection = FakeSqlConnection(rows=[NS(group_name="Uncategorized", amount=Decimal("5.00"))])
    result = SaleRepository(connection).get_gross_by("category", datetime(2026, 1, 1), datetime(2026, 2, 1))
    sql, params = connection.calls[0]
    assert "LEFT JOIN categories" in sql
    assert "'Uncategorized'" in sql
    assert "GROUP BY" in sql
    assert params == (datetime(2026, 1, 1), datetime(2026, 2, 1))
    assert result == [("Uncategorized", Decimal("5.00"))]


def test_refund_sql_groups_by_cashier_of_the_original_sale():
    connection = FakeSqlConnection(rows=[NS(group_name="Ali", amount=Decimal("9.00"))])
    result = ReturnRepository(connection).get_refunds_by("cashier", datetime(2026, 1, 1), datetime(2026, 2, 1))
    sql, params = connection.calls[0]
    assert "JOIN sales AS s ON s.sale_id = si.sale_id" in sql
    assert "JOIN users AS u ON u.user_id = s.user_id" in sql
    assert "sr.return_date >= ? AND sr.return_date < ?" in sql
    assert result == [("Ali", Decimal("9.00"))]


def test_unknown_group_is_refused_before_any_sql():
    connection = FakeSqlConnection()
    with pytest.raises(ValueError):
        SaleRepository(connection).get_gross_by("name; DROP TABLE sales", datetime.now(), datetime.now())
    assert connection.calls == []
