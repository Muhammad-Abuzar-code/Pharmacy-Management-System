from decimal import Decimal

import pytest

from backend.models.detail import Returnable
from backend.models.return_item import ReturnItem
from backend.models.sale import Sale
from backend.models.sale_item import SaleItem
from backend.models.sales_return import SalesReturn
from backend.services.return_service import ReturnService
from fakes import FakeConnection


class Batch:
    def __init__(self, total, quarantined=0):
        self.total = total
        self.quarantined = quarantined


class FakeInventory:
    def __init__(self, batch):
        self.batch = batch

    def is_batch_expired(self, batch_id):
        return False

    def add_quantity(self, batch_id, quantity):
        self.batch.total += quantity

    def add_quarantined_quantity(self, batch_id, quantity):
        self.batch.total += quantity
        self.batch.quarantined += quantity


class FakeSales:
    def __init__(self):
        self.item = SaleItem(1, 1, 10, 10, 100, Decimal("100"), Decimal("10"), Decimal("1"),
                             Decimal("100.00"), Decimal("0"), quantity_boxes=1, sale_item_id=1)

    def get_by_id(self, sale_id):
        return Sale(1, Decimal("100"), Decimal("100"), "Cash", sale_id=sale_id)

    def get_item(self, sale_item_id):
        return self.item


class FakeReturns:
    def __init__(self):
        self.items = []

    def create(self, sales_return):
        return 1

    def add_item(self, item):
        self.items.append(item)
        return len(self.items)

    def get_returned_quantity(self, sale_item_id):
        return sum(item.total_base_quantity for item in self.items)

    def get_returnable(self, sale_id):
        return [Returnable(1, "Panadol", 100, 30)]

    def get_named_items(self, return_id):
        return ["named"]


def make_service(batch, returns=None):
    connection = FakeConnection()
    service = ReturnService(connection, returns or FakeReturns(), FakeInventory(batch), FakeSales())
    return service, connection


def make_item(units, resellable=True):
    return ReturnItem(0, 1, 0, Decimal("0"), quantity_units=units, resellable=resellable)


def test_item_is_resellable_by_default():
    assert make_item(1).resellable is True


def test_resellable_return_only_raises_total():
    batch = Batch(400)
    service, connection = make_service(batch)
    service.record_return(SalesReturn(1, 1), [make_item(5)])
    assert batch.total == 405
    assert batch.quarantined == 0
    assert connection.commits == 1


def test_non_resellable_return_raises_total_and_quarantined_together():
    batch = Batch(400, quarantined=2)
    service, connection = make_service(batch)
    service.record_return(SalesReturn(1, 1), [make_item(5, resellable=False)])
    assert batch.total == 405
    assert batch.quarantined == 7
    assert connection.commits == 1


def test_mixed_return_restocks_each_item_its_own_way():
    batch = Batch(400)
    service, connection = make_service(batch)
    service.record_return(SalesReturn(1, 1), [make_item(5), make_item(3, resellable=False)])
    assert batch.total == 408
    assert batch.quarantined == 3


def test_too_many_still_rolls_back_without_touching_stock():
    batch = Batch(400)
    service, connection = make_service(batch)
    with pytest.raises(ValueError):
        service.record_return(SalesReturn(1, 1), [make_item(101, resellable=False)])
    assert batch.total == 400
    assert batch.quarantined == 0
    assert connection.rollbacks == 1
    assert connection.commits == 0


def test_history_queries_come_from_the_repository():
    service, connection = make_service(Batch(0))
    returnable = service.get_returnable(1)
    assert returnable[0].left == 70
    assert service.get_named_items(1) == ["named"]
