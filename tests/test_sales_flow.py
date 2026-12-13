from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from backend.models.inventory_batch import InventoryBatch
from backend.models.medicine import Medicine
from backend.models.return_item import ReturnItem
from backend.models.sale import Sale
from backend.models.sale_line import SaleLine
from backend.models.sales_return import SalesReturn
from backend.services.report_service import ReportService
from backend.services.return_service import ReturnService
from backend.services.sale_service import SaleService
from backend.utils.exceptions import InsufficientStockError
from backend.utils.quantity import split_base, to_base


class FakeConnection:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakeMedicines:
    def __init__(self, medicine):
        self.medicine = medicine

    def get_by_id(self, medicine_id):
        return self.medicine


class FakeInventory:
    def __init__(self, batches):
        self.batches = batches

    def get_by_medicine_fefo(self, medicine_id):
        return sorted(self.batches, key=lambda b: b.expiry_date)

    def deduct_quantity(self, batch_id, quantity):
        self.find(batch_id).total_base_quantity -= quantity

    def add_quantity(self, batch_id, quantity):
        self.find(batch_id).total_base_quantity += quantity

    def find(self, batch_id):
        return [b for b in self.batches if b.inventory_batch_id == batch_id][0]

    def is_batch_expired(self, batch_id):
        return self.find(batch_id).expiry_date < date.today()


class FakeSales:
    def __init__(self):
        self.sales = {}
        self.items = {}

    def create(self, sale):
        sale_id = len(self.sales) + 1
        self.sales[sale_id] = sale
        return sale_id

    def add_item(self, item):
        item_id = len(self.items) + 1
        item.sale_item_id = item_id
        self.items[item_id] = item
        return item_id

    def get_by_id(self, sale_id):
        return self.sales.get(sale_id)

    def get_item(self, sale_item_id):
        return self.items.get(sale_item_id)


class FakeReturns:
    def __init__(self):
        self.returns = []
        self.items = []

    def create(self, sales_return):
        self.returns.append(sales_return)
        return len(self.returns)

    def add_item(self, item):
        self.items.append(item)
        return len(self.items)

    def get_returned_quantity(self, sale_item_id):
        total = 0
        for item in self.items:
            if item.sale_item_id == sale_item_id:
                total += item.total_base_quantity
        return total


def make_medicine(tax="0"):
    return Medicine(
        medicine_id=1,
        name="Panadol",
        units_per_strip=10,
        strips_per_box=10,
        selling_price_per_unit=Decimal("1.00"),
        selling_price_per_strip=Decimal("10.00"),
        selling_price_per_box=Decimal("100.00"),
        tax_percent=Decimal(tax),
    )


def make_batch(batch_id, days, quantity, quarantined=0):
    return InventoryBatch(
        inventory_batch_id=batch_id,
        medicine_id=1,
        purchase_item_id=batch_id,
        batch_number=f"B{batch_id}",
        expiry_date=date.today() + timedelta(days=days),
        total_base_quantity=quantity,
        quarantined_quantity=quarantined,
    )


def make_sale(discount="0"):
    return Sale(user_id=1, subtotal=Decimal("0"), total_amount=Decimal("0"),
                payment_method="Cash", discount=Decimal(discount))


def make_sale_service(batches, tax="0"):
    connection = FakeConnection()
    inventory = FakeInventory(batches)
    sales = FakeSales()
    service = SaleService(connection, sales, inventory, FakeMedicines(make_medicine(tax)))
    return service, connection, inventory, sales


def test_quantity_helpers_round_trip():
    base = to_base(1, 2, 3, 10, 10)
    assert base == 123
    assert split_base(base, 10, 10) == (1, 2, 3)


def test_sale_takes_earliest_expiry_batch_first():
    late = make_batch(1, 300, 50)
    early = make_batch(2, 60, 50)
    service, connection, inventory, sales = make_sale_service([late, early])
    service.record_sale(make_sale(), [SaleLine(1, quantity_units=70)])
    assert early.total_base_quantity == 0
    assert late.total_base_quantity == 30
    assert len(sales.items) == 2
    assert connection.commits == 1


def test_sale_skips_expired_and_quarantined_stock():
    expired = make_batch(1, -5, 100)
    held = make_batch(2, 60, 40, quarantined=30)
    service, connection, inventory, sales = make_sale_service([expired, held])
    with pytest.raises(InsufficientStockError):
        service.record_sale(make_sale(), [SaleLine(1, quantity_units=11)])
    assert connection.rollbacks == 1
    assert connection.commits == 0


def test_sale_totals_include_discount_and_tax():
    batch = make_batch(1, 60, 500)
    service, connection, inventory, sales = make_sale_service([batch], tax="10")
    sale = make_sale(discount="10")
    service.record_sale(sale, [SaleLine(1, quantity_boxes=1)])
    assert sale.subtotal == Decimal("100.00")
    assert sale.discount == Decimal("10.00")
    assert sale.tax_amount == Decimal("9.00")
    assert sale.total_amount == Decimal("99.00")
    assert sales.items[1].inventory_batch_id == 1


@pytest.mark.parametrize("discount, expected", [("0", "3.15"), ("50", "1.58"), ("100", "0.00")])
def test_discount_and_tax_do_not_change_when_one_line_spans_batches(discount, expected):
    service, _, _, _ = make_sale_service([make_batch(n, n, 1) for n in (1, 2, 3)], tax="5")
    sale = make_sale(discount)
    service.record_sale(sale, [SaleLine(1, quantity_units=3)])
    assert sale.total_amount == Decimal(expected)


def test_return_puts_stock_back_in_original_batch_and_refunds_paid_price():
    batch = make_batch(1, 60, 500)
    service, connection, inventory, sales = make_sale_service([batch])
    sale = make_sale(discount="10")
    sale_id = service.record_sale(sale, [SaleLine(1, quantity_boxes=1)])
    assert batch.total_base_quantity == 400

    returns = FakeReturns()
    return_service = ReturnService(FakeConnection(), returns, inventory, sales)
    item = ReturnItem(0, 1, 0, Decimal("0"), quantity_strips=2)
    sales_return = SalesReturn(sale_id, 1)
    return_service.record_return(sales_return, [item])

    assert batch.total_base_quantity == 420
    assert item.refund_amount == Decimal("18.00")
    assert sales_return.total_amount == Decimal("18.00")


def test_return_cannot_exceed_sold_quantity():
    batch = make_batch(1, 60, 500)
    service, connection, inventory, sales = make_sale_service([batch])
    sale_id = service.record_sale(make_sale(), [SaleLine(1, quantity_strips=1)])
    return_service = ReturnService(FakeConnection(), FakeReturns(), inventory, sales)
    item = ReturnItem(0, 1, 0, Decimal("0"), quantity_strips=2)
    with pytest.raises(ValueError):
        return_service.record_return(SalesReturn(sale_id, 1), [item])
    assert batch.total_base_quantity == 490


class FakeSaleReport:
    def profit_lines(self, start, end):
        for sale in self.get_by_date_range(start, end):
            yield sale.sale_date, sale.total_amount, Decimal(0), 10, Decimal(30), 30, None, 0, True, 0
        yield datetime(2026, 1, 4), Decimal(50), Decimal(0), 10, Decimal(30), 30, 1, Decimal(5), True, 0

    def __init__(self, sales):
        self.sales = sales

    def get_by_date_range(self, start, end):
        return [s for s in self.sales if start <= s.sale_date < end]


class FakeReturnReport:
    def get_by_date_range(self, start, end):
        return [SalesReturn(1, 1, total_amount=Decimal("5.00"))]


class FakePurchases:
    def get_all(self):
        class Row:
            purchase_date = date(2026, 1, 2)
            total_amount = Decimal("30.00")
        return [Row()]


def test_gross_profit_and_daily_sales():
    sale_one = Sale(1, Decimal("100"), Decimal("100.00"), "Cash", sale_date=datetime(2026, 1, 2, 10, 0))
    sale_two = Sale(1, Decimal("50"), Decimal("50.00"), "Cash", sale_date=datetime(2026, 1, 4, 9, 0))
    service = ReportService(
        FakeConnection(), FakeSaleReport([sale_one, sale_two]), FakePurchases(),
        FakeReturnReport(), FakeInventory([]),
    )
    start = date(2026, 1, 1)
    end = date(2026, 1, 4)
    assert service.sales_total(start, end) == Decimal("150.00")
    assert service.gross_profit(start, end) == Decimal("126.00")  # 150 sales - 5 refund - 19 sold stock
    daily = service.daily_sales(start, end)
    assert daily[date(2026, 1, 3)] == Decimal("0.00")
    assert daily[date(2026, 1, 4)] == Decimal("50.00")


def test_profit_periods_use_calendar_boundaries_and_exclude_tax():
    from types import SimpleNamespace

    # Wednesday 4 March. February, January and last year's sales belong to different periods.
    end = date(2026, 3, 4)
    days = [datetime(2025, 12, 31), datetime(2026, 2, 28), datetime(2026, 3, 1),
            datetime(2026, 3, 2), datetime(2026, 3, 4, 23, 59), datetime(2026, 3, 5)]

    def lines(start, stop):
        for when in days:
            if start <= when < stop:
                yield when, Decimal(100), Decimal(10), 10, Decimal(800), 100, None, 0, True, 0
        yield days[4], Decimal(100), Decimal(10), 10, Decimal(800), 100, 2, Decimal(22), True, 0

    service = ReportService(FakeConnection(), SimpleNamespace(profit_lines=lines))
    periods = service.profit_periods(date(2025, 12, 31), end)
    assert periods["Daily"].net_sales == 80
    assert periods["Daily"].cost == 64
    assert {name: p.gross for name, p in periods.items()} == {
        "Daily": 16, "Weekly": 36, "Monthly": 56, "Yearly": 76, "Selected": 96,
    }
