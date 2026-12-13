from datetime import date, timedelta
from decimal import Decimal

import pyodbc
import pytest

from backend.models.purchase import Purchase
from backend.models.purchase_item import PurchaseItem
from backend.services.purchase_service import PurchaseService, priced_item
from backend.utils.exceptions import DuplicateRecordError
from tests.fakes import FakeSqlConnection


class FakePurchases:
    def __init__(self, error=None):
        self.error = error
        self.created = []
        self.items = []
        self.searches = []

    def create(self, purchase):
        if self.error:
            raise self.error
        self.created.append(purchase)
        return 10

    def add_item(self, item):
        self.items.append(item)
        return 20 + len(self.items)

    def get_by_supplier(self, supplier_id):
        return ["by supplier", supplier_id]

    def search(self, supplier_id, start, end, invoice):
        self.searches.append((supplier_id, start, end, invoice))
        return []

    def get_named_items(self, purchase_id):
        return ["named", purchase_id]


class FakePayments:
    def __init__(self, outstanding="30.00"):
        self.outstanding = Decimal(outstanding)
        self.recorded = []

    def get_purchase_balance(self, purchase_id):
        if purchase_id == 99:
            return None
        return {"outstanding_amount": self.outstanding}

    def record_payment(self, payment):
        self.recorded.append(payment)
        return 1


def make_item(**changes):
    values = dict(purchase_id=0, medicine_id=1, units_per_strip_snapshot=10, strips_per_box_snapshot=10,
                  total_base_quantity=100, purchase_price_per_base_unit=Decimal("0.30"),
                  line_total=Decimal("30.00"), quantity_units=100)
    values.update(changes)
    item = PurchaseItem(**values)
    item.batch_number = "B1"
    item.expiry_date = date.today() + timedelta(days=100)
    return item


def make_purchase(**changes):
    values = dict(supplier_id=1, user_id=1, invoice_number=" INV-1 ", purchase_date=date.today(),
                  total_amount=Decimal("30.00"), payment_status="Paid")
    values.update(changes)
    return Purchase(**values)


def make_service(repo_error=None, outstanding="30.00"):
    # one prepared answer per inventory batch insert: (rowcount, fetchone row)
    connection = FakeSqlConnection(answers=[(1, (50,)), (1, (51,))])
    purchases = FakePurchases(repo_error)
    payments = FakePayments(outstanding)
    service = PurchaseService(connection, purchases, object(), payments)
    return service, connection, purchases, payments


def test_record_purchase_saves_header_items_and_batch_then_commits():
    service, connection, purchases, payments = make_service()
    purchase_id = service.record_purchase(make_purchase(), [make_item()])
    assert purchase_id == 10
    assert purchases.created[0].invoice_number == "INV-1"
    assert purchases.items[0].purchase_id == 10
    batch_sql, batch_params = connection.calls[0]
    assert "INSERT INTO inventory_batches" in batch_sql
    assert batch_params[:3] == (1, 21, "B1")
    assert (connection.commits, connection.rollbacks) == (1, 0)


def test_new_purchase_is_always_saved_as_unpaid():
    service, connection, purchases, payments = make_service()
    service.record_purchase(make_purchase(payment_status="Paid"), [make_item()])
    assert purchases.created[0].payment_status == "Unpaid"


def test_set_payment_status_override_is_gone():
    assert not hasattr(PurchaseService, "set_payment_status")


@pytest.mark.parametrize("purchase_changes, message", [
    ({"supplier_id": 0}, "valid supplier ID"),
    ({"user_id": None}, "valid user ID"),
    ({"purchase_id": 4}, "must not already"),
    ({"invoice_number": "  "}, "Invoice number is required"),
    ({"invoice_number": "x" * 51}, "cannot exceed 50"),
    ({"purchase_date": date.today() + timedelta(days=1)}, "future"),
    ({"purchase_date": "today"}, "valid purchase date"),
    ({"total_amount": Decimal("-1")}, "cannot be negative"),
    ({"total_amount": Decimal("30.005")}, "two decimal places"),
    ({"total_amount": Decimal("31.00")}, "must equal the sum"),
])
def test_invalid_purchase_is_rejected_without_touching_database(purchase_changes, message):
    service, connection, purchases, payments = make_service()
    with pytest.raises(ValueError, match=message):
        service.record_purchase(make_purchase(**purchase_changes), [make_item()])
    assert purchases.created == []
    assert (connection.commits, connection.rollbacks) == (0, 0)


@pytest.mark.parametrize("item_changes, message", [
    ({"medicine_id": 0}, "valid medicine ID"),
    ({"quantity_units": -1}, "non-negative"),
    ({"total_base_quantity": 99}, "total_base_quantity must be"),
    ({"units_per_strip_snapshot": 0}, "positive whole number"),
    ({"purchase_price_per_base_unit": Decimal("-1")}, "cannot be negative"),
    ({"purchase_price_per_base_unit": Decimal("0.30001")}, "four decimal places"),
    ({"line_total": Decimal("29.00")}, "line total must equal"),
])
def test_invalid_item_is_rejected(item_changes, message):
    service, connection, purchases, payments = make_service()
    with pytest.raises(ValueError, match=message):
        service.record_purchase(make_purchase(), [make_item(**item_changes)])
    assert purchases.created == []


def test_item_needs_batch_and_future_expiry():
    service, connection, purchases, payments = make_service()
    no_batch = make_item()
    no_batch.batch_number = " "
    with pytest.raises(ValueError, match="batch number is required"):
        service.record_purchase(make_purchase(), [no_batch])
    expired = make_item()
    expired.expiry_date = date.today() - timedelta(days=1)
    with pytest.raises(ValueError, match="expiry date cannot be in the past"):
        service.record_purchase(make_purchase(), [expired])
    no_expiry = make_item()
    no_expiry.expiry_date = None
    with pytest.raises(ValueError, match="valid batch expiry date"):
        service.record_purchase(make_purchase(), [no_expiry])


def test_at_least_one_item_is_required():
    service, connection, purchases, payments = make_service()
    with pytest.raises(ValueError, match="At least one"):
        service.record_purchase(make_purchase(), [])


def test_failure_while_saving_rolls_back():
    service, connection, purchases, payments = make_service(repo_error=RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        service.record_purchase(make_purchase(), [make_item()])
    assert (connection.commits, connection.rollbacks) == (0, 1)


def test_duplicate_invoice_becomes_friendly_error():
    error = pyodbc.IntegrityError("23000", "Violation of UNIQUE KEY constraint 'UQ_purchases_supplier_invoice' (2627)")
    service, connection, purchases, payments = make_service(repo_error=error)
    with pytest.raises(DuplicateRecordError, match="invoice number was already entered"):
        service.record_purchase(make_purchase(), [make_item()])
    assert connection.rollbacks == 1


def test_pay_in_full_pays_the_outstanding_amount_in_cash():
    service, connection, purchases, payments = make_service(outstanding="30.00")
    service.pay_in_full(10, 3, date.today())
    payment = payments.recorded[0]
    assert (payment.purchase_id, payment.user_id, payment.amount) == (10, 3, Decimal("30.00"))
    assert payment.payment_method == "Cash"


def test_pay_in_full_checks_purchase_exists():
    service, connection, purchases, payments = make_service()
    with pytest.raises(ValueError, match="not found"):
        service.pay_in_full(99, 1, date.today())
    with pytest.raises(ValueError, match="valid purchase ID"):
        service.pay_in_full(0, 1, date.today())
    assert payments.recorded == []


def test_history_queries_validate_and_delegate():
    service, connection, purchases, payments = make_service()
    assert service.list_by_supplier(4) == ["by supplier", 4]
    assert service.get_named_items(7) == ["named", 7]
    with pytest.raises(ValueError):
        service.list_by_supplier(0)
    with pytest.raises(ValueError):
        service.get_named_items(0)


def test_search_purchases_passes_filters_and_trims_invoice():
    service, connection, purchases, payments = make_service()
    start, end = date(2026, 1, 1), date(2026, 1, 31)
    service.search_purchases(2, start, end, "  INV ")
    assert purchases.searches == [(2, start, end, "INV")]


def test_search_purchases_rejects_bad_range_or_supplier():
    service, connection, purchases, payments = make_service()
    with pytest.raises(ValueError, match="must not be after"):
        service.search_purchases(None, date(2026, 2, 1), date(2026, 1, 1))
    with pytest.raises(ValueError, match="valid supplier ID"):
        service.search_purchases(0)


@pytest.mark.parametrize("pack, units, amount", [("Unit", 2, "4"), ("Strip", 6, "10"), ("Box", 18, "22")])
def test_purchase_uses_selected_pack_price(pack, units, amount):
    from backend.models.medicine import Medicine

    medicine = Medicine("Sample", 3, 3, Decimal(3), Decimal(8), Decimal(20), medicine_id=1)
    item = priced_item(medicine, 2, pack, "2", "5", "11")
    item.batch_number = "A"
    item.expiry_date = date.today() + timedelta(days=100)
    service, connection, purchases, payments = make_service()
    service.record_purchase(make_purchase(total_amount=Decimal(amount)), [item])
    assert item.total_base_quantity == units
    assert item.line_total == Decimal(amount)
    assert item.prices() == (Decimal(2), Decimal(5), Decimal(11))
    assert make_item().prices() == (Decimal("0.30"), Decimal("3"), Decimal("30"))
