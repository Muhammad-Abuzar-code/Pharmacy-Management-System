from datetime import date, timedelta
from decimal import Decimal

import pyodbc
import pytest

from backend.models.supplier_payment import SupplierPayment
from backend.services.supplier_payment_service import SupplierPaymentService
from backend.utils.exceptions import RecordInUseError
from tests.fakes import FakeConnection


class FakePayments:
    def __init__(self, total="100.00", paid="0.00", error=None):
        self.total = Decimal(total)
        self.paid = Decimal(paid)
        self.error = error
        self.created = []
        self.locked = []

    def get_purchase_payment_summary(self, purchase_id, lock_for_update=False):
        if purchase_id == 99:
            return None
        self.locked.append(lock_for_update)
        return {
            "purchase_id": purchase_id,
            "total_amount": self.total,
            "paid_amount": self.paid,
            "outstanding_amount": self.total - self.paid,
        }

    def create(self, payment):
        if self.error:
            raise self.error
        self.created.append(payment)
        return 5


class FakePurchases:
    def __init__(self):
        self.statuses = []

    def update_payment_status(self, purchase_id, status):
        self.statuses.append((purchase_id, status))


def make_payment(amount="40.00", **changes):
    values = dict(purchase_id=1, user_id=1, amount=Decimal(amount), payment_date=date.today(),
                  payment_method="cash", reference_note="  ref  ")
    values.update(changes)
    return SupplierPayment(**values)


def make_service(**kwargs):
    connection = FakeConnection()
    payments = FakePayments(**kwargs)
    purchases = FakePurchases()
    return SupplierPaymentService(connection, payments, purchases), connection, payments, purchases


def test_partial_payment_sets_partial_status():
    service, connection, payments, purchases = make_service()
    payment = make_payment("40.00")
    assert service.record_payment(payment) == 5
    assert payment.payment_id == 5
    assert payment.payment_method == "Cash"
    assert payment.reference_note == "ref"
    assert purchases.statuses == [(1, "Partial")]
    assert payments.locked == [True]
    assert (connection.commits, connection.rollbacks) == (1, 0)


def test_full_payment_sets_paid_status():
    service, connection, payments, purchases = make_service(paid="60.00")
    service.record_payment(make_payment("40.00"))
    assert purchases.statuses == [(1, "Paid")]


@pytest.mark.parametrize("changes, message", [
    ({"purchase_id": 0}, "valid purchase ID"),
    ({"user_id": None}, "valid user ID"),
    ({"amount": Decimal("0")}, "greater than zero"),
    ({"amount": Decimal("-1")}, "greater than zero"),
    ({"amount": Decimal("1.234")}, "two decimal places"),
    ({"payment_date": date.today() + timedelta(days=1)}, "future"),
    ({"payment_date": "today"}, "valid payment date"),
    ({"payment_method": "Gold"}, "Payment method"),
    ({"reference_note": "x" * 256}, "255 characters"),
    ({"payment_id": 3}, "must not already"),
])
def test_invalid_payment_is_rejected_before_database(changes, message):
    service, connection, payments, purchases = make_service()
    with pytest.raises(ValueError, match=message):
        service.record_payment(make_payment(**changes))
    assert payments.created == []
    assert (connection.commits, connection.rollbacks) == (0, 0)


def test_overpayment_is_rejected_and_rolled_back():
    service, connection, payments, purchases = make_service(paid="80.00")
    with pytest.raises(ValueError, match="cannot exceed"):
        service.record_payment(make_payment("30.00"))
    assert payments.created == []
    assert (connection.commits, connection.rollbacks) == (0, 1)


def test_payment_on_settled_purchase_is_rejected():
    service, connection, payments, purchases = make_service(paid="100.00")
    with pytest.raises(ValueError, match="no outstanding"):
        service.record_payment(make_payment("1.00"))


def test_unknown_purchase_is_rejected():
    service, connection, payments, purchases = make_service()
    with pytest.raises(ValueError, match="Purchase not found"):
        service.record_payment(make_payment(purchase_id=99))
    assert connection.rollbacks == 1


def test_database_error_rolls_back_with_friendly_message():
    error = pyodbc.IntegrityError("23000", "conflict with FOREIGN KEY constraint (547)")
    service, connection, payments, purchases = make_service(error=error)
    with pytest.raises(RecordInUseError):
        service.record_payment(make_payment())
    assert (connection.commits, connection.rollbacks) == (0, 1)
    assert purchases.statuses == []


def test_get_purchase_balance_needs_valid_id():
    service, connection, payments, purchases = make_service()
    with pytest.raises(ValueError):
        service.get_purchase_balance(0)
    balance = service.get_purchase_balance(1)
    assert balance["outstanding_amount"] == Decimal("100.00")


def test_refresh_status_commits_and_returns_status():
    service, connection, payments, purchases = make_service(paid="100.00")
    assert service.refresh_purchase_payment_status(1) == "Paid"
    assert purchases.statuses == [(1, "Paid")]
    assert connection.commits == 1


def test_refresh_status_unknown_purchase_rolls_back():
    service, connection, payments, purchases = make_service()
    with pytest.raises(ValueError):
        service.refresh_purchase_payment_status(99)
    assert connection.rollbacks == 1
