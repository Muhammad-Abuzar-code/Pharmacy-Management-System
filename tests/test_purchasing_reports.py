import sqlite3
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from backend.repositories.report_repository import ReportRepository
from backend.services.purchasing_report_service import PurchasingReportService, bucket_name
from tests.fakes import FakeConnection, FakeSession, FakeSqlConnection

TODAY = date(2026, 6, 30)


class FakeReports:
    def purchases_by_supplier(self, start, end):
        return [{"supplier_id": 1, "supplier_name": "Acme", "purchase_count": 2,
                 "total": Decimal("150.5"), "paid": Decimal("70.5")}]

    def stock_value_by_medicine(self, today):
        self.valuation_day = today
        return [
            {"medicine_id": 1, "medicine_name": "A", "sellable_qty": 90, "sellable_value": Decimal("27"),
             "expired_qty": 20, "expired_value": Decimal("6"),
             "quarantined_qty": 10, "quarantined_value": Decimal("3")},
            {"medicine_id": 2, "medicine_name": "B", "sellable_qty": 5, "sellable_value": Decimal("2.5"),
             "expired_qty": 0, "expired_value": None,
             "quarantined_qty": 0, "quarantined_value": None},
        ]


class FakePayments:
    def __init__(self, outstanding):
        self.outstanding = outstanding

    def list_outstanding_purchases(self, supplier_id=None):
        return self.outstanding


def outstanding(supplier_id, name, days_old, amount):
    return {"supplier_id": supplier_id, "supplier_name": name, "purchase_date": date.fromordinal(TODAY.toordinal() - days_old),
            "outstanding_amount": Decimal(amount)}


def make_service(rows=()):
    return PurchasingReportService(FakeConnection(), FakeReports(), FakePayments(list(rows)))


@pytest.mark.parametrize("age, name", [(0, "0-30"), (30, "0-30"), (31, "31-60"), (60, "31-60"),
                                       (61, "61-90"), (90, "61-90"), (91, "over 90"), (400, "over 90")])
def test_bucket_edges(age, name):
    assert bucket_name(age) == name


def test_purchases_by_supplier_rounds_money_and_checks_range():
    service = make_service()
    rows = service.purchases_by_supplier(FakeSession(), date(2026, 1, 1), date(2026, 1, 31))
    assert rows[0]["total"] == Decimal("150.50")
    assert rows[0]["paid"] == Decimal("70.50")
    with pytest.raises(ValueError, match="must not be after"):
        service.purchases_by_supplier(FakeSession(), date(2026, 2, 1), date(2026, 1, 1))


def test_multiple_payments_do_not_duplicate_invoices():
    db = sqlite3.connect(":memory:")
    db.row_factory = lambda cursor, row: SimpleNamespace(**dict(zip([c[0] for c in cursor.description], row)))
    db.executescript("""
        CREATE TABLE suppliers (supplier_id, name);
        CREATE TABLE purchases (purchase_id, supplier_id, total_amount, purchase_date);
        CREATE TABLE supplier_payments (purchase_id, amount);
        INSERT INTO suppliers VALUES (1, 'Acme');
        INSERT INTO purchases VALUES (1, 1, 100, '2026-01-01'), (2, 1, 80, '2026-01-31'),
                                     (3, 1, 50, '2026-02-01');
        INSERT INTO supplier_payments VALUES (1, 30), (1, 20), (3, 50);
    """)
    try:
        rows = ReportRepository(db).purchases_by_supplier("2026-01-01", "2026-01-31")
        assert rows == [{"supplier_id": 1, "supplier_name": "Acme", "purchase_count": 2,
                         "total": 180, "paid": 50}]
    finally:
        db.close()


def test_stock_valuation_keeps_expired_and_quarantined_apart():
    service = make_service()
    report = service.stock_valuation(FakeSession(), TODAY)
    assert service.report_repository.valuation_day == TODAY
    assert report["sellable_total"] == Decimal("29.50")
    assert report["expired_total"] == Decimal("6.00")
    assert report["quarantined_total"] == Decimal("3.00")
    assert report["rows"][1]["expired_value"] == Decimal("0.00")
    assert report["rows"][1]["quarantined_value"] == Decimal("0.00")


def test_stock_valuation_rounds_half_cents_like_sales_and_purchases():
    service = make_service()
    service.report_repository.stock_value_by_medicine = lambda day: [
        {"sellable_value": Decimal("0.505"), "expired_value": None, "quarantined_value": None}]
    assert service.stock_valuation(FakeSession())["sellable_total"] == Decimal("0.51")


def test_stock_valuation_defaults_to_today():
    service = make_service()
    service.stock_valuation(FakeSession())
    assert service.report_repository.valuation_day == date.today()


def test_supplier_dues_sum_per_supplier_biggest_first():
    service = make_service([outstanding(1, "Acme", 10, "20"), outstanding(2, "Zed", 10, "50"),
                            outstanding(1, "Acme", 40, "25")])
    dues = service.supplier_dues(FakeSession())
    assert [(d["supplier_name"], d["purchase_count"], d["outstanding"]) for d in dues] == [
        ("Zed", 1, Decimal("50.00")), ("Acme", 2, Decimal("45.00"))]


def test_supplier_aging_puts_each_purchase_in_its_bucket():
    service = make_service([outstanding(1, "Acme", 5, "10"), outstanding(1, "Acme", 45, "20"),
                            outstanding(1, "Acme", 75, "30"), outstanding(1, "Acme", 120, "40"),
                            outstanding(2, "Beta", 31, "5")])
    rows = service.supplier_aging(FakeSession(), TODAY)
    acme, beta = rows
    assert (acme["0-30"], acme["31-60"], acme["61-90"], acme["over 90"], acme["total"]) == (
        Decimal("10"), Decimal("20"), Decimal("30"), Decimal("40"), Decimal("100"))
    assert beta["31-60"] == Decimal("5")
    assert beta["total"] == Decimal("5")


def test_reports_are_admin_only():
    cashier = FakeSession(role="cashier")
    service = make_service()
    with pytest.raises(PermissionError):
        service.purchases_by_supplier(cashier, TODAY, TODAY)
    with pytest.raises(PermissionError):
        service.stock_valuation(cashier)
    with pytest.raises(PermissionError):
        service.supplier_dues(cashier)
    with pytest.raises(PermissionError):
        service.supplier_aging(cashier)


def test_report_repository_sql_is_parameterised_and_joins_the_purchase_price():
    row = SimpleNamespace(supplier_id=1, name="Acme", purchase_count=2, total=Decimal("5"), paid=Decimal("3"))
    connection = FakeSqlConnection(rows=[row])
    result = ReportRepository(connection).purchases_by_supplier(date(2026, 1, 1), date(2026, 1, 31))
    assert connection.calls[0][1] == (date(2026, 1, 1), date(2026, 1, 31))
    assert result[0]["supplier_name"] == "Acme"

    stock = SimpleNamespace(medicine_id=1, name="A", sellable_qty=1, sellable_value=Decimal("1"),
                            expired_qty=2, expired_value=Decimal("2"),
                            quarantined_qty=0, quarantined_value=Decimal("0"))
    connection = FakeSqlConnection(rows=[stock])
    result = ReportRepository(connection).stock_value_by_medicine(TODAY)
    sql, params = connection.calls[0]
    assert "purchase_price_per_base_unit" in sql
    assert "total_base_quantity - b.quarantined_quantity" in sql
    assert "b.expiry_date >= ?" in sql
    assert "b.expiry_date < ?" in sql
    assert params == (TODAY, TODAY, TODAY, TODAY)
    assert result[0]["expired_value"] == Decimal("2")
