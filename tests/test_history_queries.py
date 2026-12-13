from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest

from backend.repositories.customer_repository import CustomerRepository
from backend.repositories.medicine_repository import MedicineRepository
from backend.repositories.purchase_repository import PurchaseRepository
from backend.services.customer_service import CustomerService
from backend.services.medicine_service import MedicineService
from tests.fakes import FakeSqlConnection

NOW = datetime(2026, 1, 1)


def purchase_row(purchase_id=1):
    return SimpleNamespace(purchase_id=purchase_id, supplier_id=2, user_id=1, invoice_number="INV-1",
                           purchase_date=date(2026, 1, 1), total_amount=Decimal("30.00"),
                           payment_status="Unpaid", created_at=NOW, updated_at=NOW)


def item_row():
    return SimpleNamespace(purchase_item_id=4, purchase_id=1, medicine_id=3, quantity_boxes=0, quantity_strips=0,
                           quantity_units=100, units_per_strip_snapshot=10, strips_per_box_snapshot=10,
                           total_base_quantity=100, purchase_price_per_base_unit=Decimal("0.30"),
                           line_total=Decimal("30.00"), created_at=NOW, medicine_name="Panadol",
                           batch_number="B1", expiry_date=date(2027, 1, 1))


def medicine_row(active=True):
    return SimpleNamespace(medicine_id=1, category_id=2, name="Panadol", manufacturer="X", units_per_strip=10,
                           strips_per_box=10, selling_price_per_unit=Decimal("1"),
                           selling_price_per_strip=Decimal("10"), selling_price_per_box=Decimal("100"),
                           tax_percent=Decimal("0"), minimum_stock=5, prescription_required=0,
                           is_active=int(active), created_at=NOW, updated_at=NOW)


# ---- purchases -----------------------------------------------------------

def test_get_by_supplier_filters_on_the_supplier_with_a_parameter():
    connection = FakeSqlConnection(rows=[purchase_row()])
    purchases = PurchaseRepository(connection).get_by_supplier(2)
    sql, params = connection.calls[0]
    assert "WHERE supplier_id = ?" in sql
    assert params == (2,)
    assert purchases[0].invoice_number == "INV-1"


def test_search_without_filters_has_no_where_clause():
    connection = FakeSqlConnection()
    PurchaseRepository(connection).search()
    sql, params = connection.calls[0]
    assert "WHERE" not in sql
    assert params == ()


def test_search_builds_every_filter_as_a_parameter():
    connection = FakeSqlConnection()
    start, end = date(2026, 1, 1), date(2026, 1, 31)
    # An injection attempt must end up in the parameters, never in the SQL text.
    PurchaseRepository(connection).search(2, start, end, "x'; DROP TABLE purchases;--")
    sql, params = connection.calls[0]
    assert "DROP TABLE" not in sql
    assert sql.count("?") == 4
    assert params == (2, start, end, "%x'; DROP TABLE purchases;--%")


def test_invoice_search_escapes_like_wildcards():
    connection = FakeSqlConnection()
    PurchaseRepository(connection).search(invoice="50%_off[1]\\x")
    sql, params = connection.calls[0]
    assert "invoice_number LIKE ? ESCAPE '\\'" in sql
    assert params == ("%50\\%\\_off\\[1]\\\\x%",)


def test_get_named_items_returns_medicine_name_batch_and_expiry():
    connection = FakeSqlConnection(rows=[item_row()])
    named = PurchaseRepository(connection).get_named_items(1)
    sql, params = connection.calls[0]
    assert "JOIN inventory_batches" in sql
    assert params == (1,)
    assert named[0].medicine_name == "Panadol"
    assert named[0].batch_number == "B1"
    assert named[0].expiry_date == date(2027, 1, 1)
    assert named[0].item.total_base_quantity == 100


# ---- customers -----------------------------------------------------------

def sale_row():
    return SimpleNamespace(sale_id=1, user_id=1, customer_id=5, sale_date=NOW, subtotal=Decimal("10"),
                           discount=Decimal("0"), tax_amount=Decimal("0"), total_amount=Decimal("10"),
                           payment_method="Cash", created_at=NOW, updated_at=NOW)


def test_customer_sales_query_uses_the_customer_id_parameter():
    connection = FakeSqlConnection(rows=[sale_row()])
    sales = CustomerRepository(connection).get_sales(5)
    sql, params = connection.calls[0]
    assert "WHERE customer_id = ?" in sql
    assert params == (5,)
    assert sales[0].customer_id == 5


def test_customer_service_get_sales_validates_id():
    connection = FakeSqlConnection(rows=[sale_row()])
    service = CustomerService(connection, CustomerRepository(connection))
    assert len(service.get_sales(5)) == 1
    with pytest.raises(ValueError):
        service.get_sales(0)


# ---- medicines -----------------------------------------------------------

def test_medicines_by_category_only_lists_active_ones():
    connection = FakeSqlConnection(rows=[medicine_row()])
    medicines = MedicineRepository(connection).get_by_category(2)
    sql, params = connection.calls[0]
    assert "is_active = 1" in sql
    assert params == (2,)
    assert medicines[0].name == "Panadol"


def test_inactive_medicines_query():
    connection = FakeSqlConnection(rows=[medicine_row(active=False)])
    medicines = MedicineRepository(connection).get_inactive()
    assert "is_active = 0" in connection.calls[0][0]
    assert medicines[0].is_active is False


def test_reactivate_commits_when_a_row_changed():
    connection = FakeSqlConnection(answers=[(1, None)])
    service = MedicineService(connection, MedicineRepository(connection))
    service.reactivate_medicine(1)
    sql, params = connection.calls[0]
    assert "is_active = 1" in sql and "is_active = 0" in sql
    assert params == (1,)
    assert (connection.commits, connection.rollbacks) == (1, 0)


def test_reactivate_active_or_unknown_medicine_is_an_error():
    connection = FakeSqlConnection(answers=[(0, None)])
    service = MedicineService(connection, MedicineRepository(connection))
    with pytest.raises(ValueError, match="not inactive"):
        service.reactivate_medicine(1)
    with pytest.raises(ValueError, match="valid medicine id"):
        service.reactivate_medicine(0)


def test_medicine_service_lists_by_category_and_inactive():
    connection = FakeSqlConnection(rows=[medicine_row()])
    service = MedicineService(connection, MedicineRepository(connection))
    assert len(service.list_by_category(2)) == 1
    assert len(service.list_inactive()) == 1
    with pytest.raises(ValueError):
        service.list_by_category(0)
