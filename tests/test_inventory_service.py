from datetime import date, timedelta
from types import SimpleNamespace as NS

import pytest

from backend.models.detail import StockRow
from backend.models.inventory_batch import InventoryBatch
from backend.repositories.inventory_repository import InventoryRepository
from backend.services.inventory_service import InventoryService
from fakes import FakeConnection, FakeSession, FakeSqlConnection


class FakeRepo:
    """Records the calls the service makes."""

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail
        self.summary = []
        self.expired = []

    def record(self, name, *args):
        self.calls.append((name, *args))
        if self.fail:
            raise ValueError("guard failed")

    def quarantine(self, batch_id, quantity):
        self.record("quarantine", batch_id, quantity)

    def release(self, batch_id, quantity):
        self.record("release", batch_id, quantity)

    def dispose(self, batch_id, quantity):
        self.record("dispose", batch_id, quantity)

    def adjust(self, batch_id, new_total):
        self.record("adjust", batch_id, new_total)

    def get_stock_summary(self):
        return self.summary

    def get_expired(self):
        return self.expired


def make_service(fail=False):
    connection = FakeConnection()
    repo = FakeRepo(fail)
    return InventoryService(connection, repo), connection, repo


# ---- service: stock operations

@pytest.mark.parametrize("name, args", [
    ("quarantine", (5, 10)),
    ("release", (5, 10)),
    ("dispose", (5, 10)),
    ("adjust", (5, 80)),
])
def test_operation_calls_repository_and_commits(name, args):
    service, connection, repo = make_service()
    getattr(service, name)(FakeSession(), *args, "stock count")
    assert repo.calls == [(name, *args)]
    assert connection.commits == 1
    assert connection.rollbacks == 0


@pytest.mark.parametrize("name", ["quarantine", "release", "dispose", "adjust"])
def test_cashier_is_refused(name):
    service, connection, repo = make_service()
    with pytest.raises(PermissionError):
        getattr(service, name)(FakeSession("cashier"), 5, 10, "reason")
    assert repo.calls == []
    assert connection.commits == 0


@pytest.mark.parametrize("name", ["quarantine", "release", "dispose"])
@pytest.mark.parametrize("quantity", [0, -3, 2.5, "7"])
def test_bad_quantity_raises_value_error(name, quantity):
    service, connection, repo = make_service()
    with pytest.raises(ValueError):
        getattr(service, name)(FakeSession(), 5, quantity, "reason")
    assert repo.calls == []


def test_adjust_allows_zero_but_not_negative():
    service, connection, repo = make_service()
    service.adjust(FakeSession(), 5, 0, "all lost")
    assert repo.calls == [("adjust", 5, 0)]
    with pytest.raises(ValueError):
        service.adjust(FakeSession(), 5, -1, "oops")


@pytest.mark.parametrize("reason", ["", "   ", None])
def test_reason_is_required(reason):
    service, connection, repo = make_service()
    with pytest.raises(ValueError):
        service.quarantine(FakeSession(), 5, 10, reason)
    assert repo.calls == []


def test_failure_rolls_back_and_does_not_commit():
    service, connection, repo = make_service(fail=True)
    with pytest.raises(ValueError):
        service.dispose(FakeSession(), 5, 10, "expired")
    assert connection.rollbacks == 1
    assert connection.commits == 0


def test_reason_is_logged(caplog):
    service, connection, repo = make_service()
    with caplog.at_level("INFO", logger="medicalstore.stock"):
        service.release(FakeSession(), 5, 10, "checked and fine")
    assert "checked and fine" in caplog.text


# ---- service: queries

def test_stock_summary_splits_sellable_into_boxes_strips_units():
    service, connection, repo = make_service()
    repo.summary = [
        StockRow(1, "Panadol", sellable=123, quarantined=7, units_per_strip=10, strips_per_box=10),
        StockRow(2, "No batches", sellable=0, quarantined=0, units_per_strip=10, strips_per_box=10),
    ]
    rows = service.get_stock_summary()
    assert (rows[0].boxes, rows[0].strips, rows[0].units) == (1, 2, 3)
    assert rows[0].quarantined == 7
    assert (rows[1].boxes, rows[1].strips, rows[1].units) == (0, 0, 0)


def test_expired_stock_comes_from_repository():
    service, connection, repo = make_service()
    batch = InventoryBatch(1, 1, "B1", date.today() - timedelta(days=1), 10)
    repo.expired = [batch]
    assert service.get_expired_stock() == [batch]


# ---- repository: each operation is one guarded UPDATE

def test_quarantine_sql_guards_sellable_stock():
    connection = FakeSqlConnection(answers=[(1, None)])
    InventoryRepository(connection).quarantine(5, 10)
    sql, params = connection.calls[0]
    assert "quarantined_quantity = quarantined_quantity + ?" in sql
    assert "total_base_quantity - quarantined_quantity >= ?" in sql
    assert params == (10, 5, 10)
    assert connection.commits == 0


def test_release_only_lowers_quarantined():
    connection = FakeSqlConnection(answers=[(1, None)])
    InventoryRepository(connection).release(5, 4)
    sql, params = connection.calls[0]
    assert "total_base_quantity" not in sql
    assert "quarantined_quantity - ?" in sql
    assert params == (4, 5, 4)


def test_dispose_lowers_both_columns_with_quarantine_guard():
    connection = FakeSqlConnection(answers=[(1, None)])
    InventoryRepository(connection).dispose(5, 4)
    sql, params = connection.calls[0]
    assert "total_base_quantity = total_base_quantity - ?" in sql
    assert "quarantined_quantity = quarantined_quantity - ?" in sql
    assert "AND quarantined_quantity >= ?" in sql
    assert params == (4, 4, 5, 4)


def test_adjust_guard_keeps_quarantined_within_total():
    connection = FakeSqlConnection(answers=[(1, None)])
    InventoryRepository(connection).adjust(5, 90)
    sql, params = connection.calls[0]
    assert "AND quarantined_quantity <= ?" in sql
    assert params == (90, 5, 90)


def test_add_quarantined_raises_both_columns_in_one_update():
    connection = FakeSqlConnection(answers=[(1, None)])
    InventoryRepository(connection).add_quarantined_quantity(5, 3)
    assert len(connection.calls) == 1
    sql, params = connection.calls[0]
    assert "total_base_quantity = total_base_quantity + ?" in sql
    assert "quarantined_quantity = quarantined_quantity + ?" in sql
    assert params == (3, 3, 5)


@pytest.mark.parametrize("name", ["quarantine", "release", "dispose", "add_quarantined_quantity"])
@pytest.mark.parametrize("batch_id, quantity", [(0, 5), (5, 0), (5, -1)])
def test_repository_rejects_bad_numbers_before_any_sql(name, batch_id, quantity):
    connection = FakeSqlConnection()
    with pytest.raises(ValueError):
        getattr(InventoryRepository(connection), name)(batch_id, quantity)
    assert connection.calls == []


def test_adjust_rejects_negative_total():
    connection = FakeSqlConnection()
    with pytest.raises(ValueError):
        InventoryRepository(connection).adjust(5, -1)
    assert connection.calls == []


def test_failed_guard_raises_value_error_when_batch_exists():
    connection = FakeSqlConnection(answers=[(0, None), (1, NS(inventory_batch_id=5))])
    with pytest.raises(ValueError):
        InventoryRepository(connection).quarantine(5, 10)


def test_failed_guard_raises_lookup_error_when_batch_is_missing():
    connection = FakeSqlConnection(answers=[(0, None), (0, None)])
    with pytest.raises(LookupError):
        InventoryRepository(connection).release(5, 10)


def test_deduct_and_add_quantity_leave_the_commit_to_the_service():
    # A sale takes stock from several batches; if the repository committed each one,
    # a failure on a later line could not undo the earlier deductions.
    from backend.repositories.inventory_repository import InventoryRepository
    from fakes import FakeSqlConnection

    connection = FakeSqlConnection(answers=[(1, None), (1, None)])
    repository = InventoryRepository(connection)
    repository.deduct_quantity(5, 10)
    repository.add_quantity(5, 3)
    assert (connection.commits, connection.rollbacks) == (0, 0)


def test_deduct_quantity_failure_does_not_roll_back_by_itself():
    import pytest as _pytest
    from backend.repositories.inventory_repository import InventoryRepository
    from fakes import FakeSqlConnection

    connection = FakeSqlConnection(answers=[(0, None), (0, (5,))])  # no row updated, but the batch exists
    with _pytest.raises(ValueError, match="Insufficient"):
        InventoryRepository(connection).deduct_quantity(5, 10)
    assert connection.rollbacks == 0
