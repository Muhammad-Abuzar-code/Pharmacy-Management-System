"""Integration tests for stock, sales and returns against a real SQL Server test database.

They are skipped unless these are set:
    TEST_DB_USER, TEST_DB_PASSWORD  an admin-level SQL Server login on the test database
    DB_NAME                         the test database (its name must contain "Test", so the real data is safe)
Run them with:  python -m pytest -m integration
Each test creates its own medicine, supplier and user and deletes them again at the end.
"""
import os
import uuid
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal

import pyodbc
import pytest

from backend.config.settings import Settings
from backend.database.connection import get_admin_connection, get_connection
from backend.models.inventory_batch import InventoryBatch
from backend.models.return_item import ReturnItem
from backend.models.sale import Sale
from backend.models.sale_line import SaleLine
from backend.models.sales_return import SalesReturn
from backend.repositories.inventory_repository import InventoryRepository
from backend.repositories.sale_repository import SaleRepository
from backend.services.return_service import ReturnService
from backend.services.sale_service import SaleService
from backend.utils.exceptions import InsufficientStockError

pytestmark = pytest.mark.integration

# Pooled connections stay logged in after close(), which stops a test from dropping its temporary login.
pyodbc.pooling = False

DB_USER = os.environ.get("TEST_DB_USER")
DB_PASSWORD = os.environ.get("TEST_DB_PASSWORD")

if not DB_USER or not DB_PASSWORD:
    pytest.skip("no test database configured (TEST_DB_USER / TEST_DB_PASSWORD)", allow_module_level=True)
if "test" not in Settings.DB_NAME.lower():
    pytest.skip("DB_NAME must be a test database (its name must contain 'Test')", allow_module_level=True)


def run(connection, sql, params=()):
    cursor = connection.cursor()
    cursor.execute(sql, params)
    return cursor


def add_fixture_user(tag):
    # Application logins cannot write users. Only fixture setup uses local Windows rights.
    with closing(get_admin_connection()) as db, db:
        return run(db, "INSERT INTO users (username, password_hash, role) OUTPUT INSERTED.user_id "
                       "VALUES (?, 'x', 'admin')", (f"it_{tag}",)).fetchone()[0]


def remove_fixture_user(user_id):
    with closing(get_admin_connection()) as db, db:
        run(db, "DELETE FROM users WHERE user_id = ?", (user_id,))


def add_medicine(connection, name):
    cursor = run(
        connection,
        "INSERT INTO medicines (name, units_per_strip, strips_per_box, selling_price_per_unit, "
        "selling_price_per_strip, selling_price_per_box) OUTPUT INSERTED.medicine_id "
        "VALUES (?, 10, 10, 1.00, 10.00, 100.00)",
        (name,),
    )
    return cursor.fetchone()[0]


class World:
    """Test data for one test: a user, a supplier, a purchase, and helpers."""

    def __init__(self, connection):
        self.connection = connection
        tag = uuid.uuid4().hex[:8]
        self.user_id = add_fixture_user(tag)
        self.supplier_id = run(
            connection,
            "INSERT INTO suppliers (name) OUTPUT INSERTED.supplier_id VALUES (?)",
            (f"Supplier {tag}",),
        ).fetchone()[0]
        self.purchase_id = run(
            connection,
            "INSERT INTO purchases (supplier_id, user_id, invoice_number, purchase_date, total_amount, "
            "payment_status) OUTPUT INSERTED.purchase_id VALUES (?, ?, ?, ?, 0, 'Unpaid')",
            (self.supplier_id, self.user_id, f"INV-{tag}", date.today()),
        ).fetchone()[0]
        self.medicine_ids = []
        self.purchase_items = {}
        connection.commit()
        self.tag = tag

    def new_medicine(self, label):
        medicine_id = add_medicine(self.connection, f"{label} {self.tag}")
        self.medicine_ids.append(medicine_id)
        item_id = run(
            self.connection,
            "INSERT INTO purchase_items (purchase_id, medicine_id, units_per_strip_snapshot, "
            "strips_per_box_snapshot, total_base_quantity, purchase_price_per_base_unit, line_total) "
            "OUTPUT INSERTED.purchase_item_id VALUES (?, ?, 10, 10, 1, 0.5, 0.5)",
            (self.purchase_id, medicine_id),
        ).fetchone()[0]
        self.purchase_items[medicine_id] = item_id
        self.connection.commit()
        return medicine_id

    def buy(self, medicine_id, quantity):
        """Add stock the way a purchase does: create the batch, or top it up."""
        batch = InventoryBatch(medicine_id, self.purchase_items[medicine_id], "B1",
                               date.today() + timedelta(days=365), quantity)
        InventoryRepository(self.connection).create_or_top_up(batch)
        self.connection.commit()

    def stock(self, medicine_id):
        cursor = run(
            self.connection,
            "SELECT COALESCE(SUM(total_base_quantity), 0) FROM inventory_batches WHERE medicine_id = ?",
            (medicine_id,),
        )
        return cursor.fetchone()[0]

    def sell(self, lines):
        sale = Sale(self.user_id, Decimal("0"), Decimal("0"), "Cash")
        return SaleService(self.connection).record_sale(sale, lines)

    def clean_up(self):
        connection = self.connection
        connection.rollback()
        ids = ",".join(str(i) for i in self.medicine_ids) or "0"
        batches = f"SELECT inventory_batch_id FROM inventory_batches WHERE medicine_id IN ({ids})"
        items = f"SELECT sale_item_id FROM sale_items WHERE inventory_batch_id IN ({batches})"
        run(connection, f"DELETE FROM return_items WHERE sale_item_id IN ({items})")
        run(connection, "DELETE FROM sales_returns WHERE user_id = ?", (self.user_id,))
        run(connection, f"DELETE FROM sale_items WHERE inventory_batch_id IN ({batches})")
        run(connection, "DELETE FROM sales WHERE user_id = ?", (self.user_id,))
        run(connection, f"DELETE FROM inventory_batches WHERE medicine_id IN ({ids})")
        invoices = "SELECT purchase_id FROM purchases WHERE supplier_id = ?"
        run(connection, f"DELETE FROM supplier_payments WHERE purchase_id IN ({invoices})", (self.supplier_id,))
        run(connection, f"DELETE FROM purchase_items WHERE purchase_id IN ({invoices})", (self.supplier_id,))
        run(connection, "DELETE FROM purchases WHERE supplier_id = ?", (self.supplier_id,))
        run(connection, "DELETE FROM suppliers WHERE supplier_id = ?", (self.supplier_id,))
        run(connection, f"DELETE FROM medicines WHERE medicine_id IN ({ids})")
        connection.commit()
        remove_fixture_user(self.user_id)


@pytest.fixture
def world():
    connection = get_connection(DB_USER, DB_PASSWORD)
    data = World(connection)
    yield data
    data.clean_up()
    connection.close()


def test_buy_sell_return_stock_numbers(world):
    medicine_id = world.new_medicine("Panadol")
    world.buy(medicine_id, 100)
    assert world.stock(medicine_id) == 100
    world.buy(medicine_id, 50)
    assert world.stock(medicine_id) == 150

    sale_id = world.sell([SaleLine(medicine_id, quantity_units=20)])
    assert world.stock(medicine_id) == 130

    sale_item = SaleRepository(world.connection).get_items(sale_id)[0]
    item = ReturnItem(0, sale_item.sale_item_id, 0, Decimal("0"), quantity_units=5)
    ReturnService(world.connection).record_return(SalesReturn(sale_id, world.user_id), [item])
    assert world.stock(medicine_id) == 135


def test_selling_more_than_the_stock_is_rejected(world):
    medicine_id = world.new_medicine("Panadol")
    world.buy(medicine_id, 100)
    with pytest.raises(InsufficientStockError):
        world.sell([SaleLine(medicine_id, quantity_units=101)])
    assert world.stock(medicine_id) == 100


def test_non_resellable_return_raises_total_and_quarantined_together(world):
    medicine_id = world.new_medicine("Panadol")
    world.buy(medicine_id, 100)
    sale_id = world.sell([SaleLine(medicine_id, quantity_units=20)])
    sale_item = SaleRepository(world.connection).get_items(sale_id)[0]
    item = ReturnItem(0, sale_item.sale_item_id, 0, Decimal("0"), quantity_units=5, resellable=False)
    ReturnService(world.connection).record_return(SalesReturn(sale_id, world.user_id), [item])
    cursor = run(world.connection,
                 "SELECT total_base_quantity, quarantined_quantity FROM inventory_batches WHERE medicine_id = ?",
                 (medicine_id,))
    row = cursor.fetchone()
    assert (row[0], row[1]) == (85, 5)


def test_failure_in_the_middle_of_a_sale_leaves_stock_unchanged(world):
    stocked = world.new_medicine("Stocked")
    empty = world.new_medicine("Empty")
    world.buy(stocked, 100)
    lines = [SaleLine(stocked, quantity_units=10), SaleLine(empty, quantity_units=5)]
    with pytest.raises(InsufficientStockError):
        world.sell(lines)
    assert world.stock(stocked) == 100


@pytest.mark.parametrize("resellable, expected", [(True, "1.50"), (False, "-1.50")])
def test_profit_uses_discounted_pack_cost_and_return_condition(world, resellable, expected):
    from backend.repositories.medicine_repository import MedicineRepository
    from backend.repositories.purchase_repository import PurchaseRepository
    from backend.services.purchase_service import priced_item
    from backend.services.report_service import ReportService

    today = date.today()
    reports = ReportService(world.connection)
    before = reports.gross_profit(today, today)
    medicine_id = world.new_medicine("Pack")
    medicine = MedicineRepository(world.connection).get_by_id(medicine_id)
    item = priced_item(medicine, 1, "Box", "0.90", "8.00", "75")
    item.purchase_id = world.purchase_id
    repo = PurchaseRepository(world.connection)
    world.purchase_items[medicine_id] = repo.add_item(item)
    world.buy(medicine_id, 100)
    assert item.prices() in [row.item.prices() for row in repo.get_named_items(world.purchase_id)]
    assert reports.gross_profit(today, today) == before
    sale_id = world.sell([SaleLine(medicine_id, quantity_units=10)])
    assert reports.gross_profit(today, today) - before == Decimal("2.50")
    sale_item = SaleRepository(world.connection).get_items(sale_id)[0]
    returned = ReturnItem(0, sale_item.sale_item_id, 0, Decimal(0), quantity_units=4, resellable=resellable)
    ReturnService(world.connection).record_return(SalesReturn(sale_id, world.user_id), [returned])
    assert reports.profit_periods(today, today)["Daily"].gross - before == Decimal(expected)


def add_batch(world, medicine, days, units, held=0):
    item_id = run(world.connection, """
        INSERT INTO purchase_items (purchase_id, medicine_id, units_per_strip_snapshot,
            strips_per_box_snapshot, total_base_quantity, purchase_price_per_base_unit, line_total)
        OUTPUT INSERTED.purchase_item_id VALUES (?, ?, 10, 10, ?, 1, ?)
    """, (world.purchase_id, medicine, units, units)).fetchval()
    batch = InventoryBatch(medicine, item_id, f"B{item_id}", date.today() + timedelta(days=days), units, held)
    return InventoryRepository(world.connection).create_or_top_up(batch)


def quantities(world, medicine):
    return {b.inventory_batch_id: (b.total_base_quantity, b.quarantined_quantity)
            for b in InventoryRepository(world.connection).get_by_medicine(medicine)}


def test_expiry_boundaries_and_sellable_stock(world):
    stock = InventoryRepository(world.connection)
    med = world.new_medicine("Expiry")
    expired = add_batch(world, med, -1, 100)
    today = add_batch(world, med, 0, 5, 2)
    soon = add_batch(world, med, 7, 10, 9)
    held = add_batch(world, med, 8, 25, 25)

    def ids(rows):
        return [b.inventory_batch_id for b in rows if b.medicine_id == med]

    assert ids(stock.get_expired()) == [expired]
    assert ids(stock.get_by_medicine_fefo(med)) == [today, soon]
    summary = next(r for r in stock.get_stock_summary() if r.medicine_id == med)
    assert (summary.sellable, summary.quarantined) == (4, 36)
    assert ids(stock.get_low_stock(4)) and not ids(stock.get_low_stock(3))
    assert ids(stock.get_near_expiry(0)) == [today]
    assert ids(stock.get_near_expiry(7)) == [today, soon]
    with pytest.raises(ValueError):
        stock.deduct_quantity(expired, 1)
    with pytest.raises(InsufficientStockError):
        world.sell([SaleLine(med, quantity_units=5)])
    assert quantities(world, med) == {expired: (100, 0), today: (5, 2), soon: (10, 9), held: (25, 25)}


def test_fefo_split_sale_and_mixed_returns_restore_original_batches(world):
    med = world.new_medicine("Split")
    later = add_batch(world, med, 60, 12)
    earlier = add_batch(world, med, 10, 8, 3)
    sale = world.sell([SaleLine(med, quantity_strips=1, quantity_units=2)])
    assert quantities(world, med) == {earlier: (3, 3), later: (5, 0)}
    items = SaleRepository(world.connection).get_items(sale)
    sold = {i.inventory_batch_id: i for i in items}
    returns = ReturnService(world.connection)
    returns.record_return(SalesReturn(sale, world.user_id), [
        ReturnItem(0, sold[earlier].sale_item_id, 2, Decimal(0)),
        ReturnItem(0, sold[later].sale_item_id, 3, Decimal(0), resellable=False),
    ])
    expected = {earlier: (5, 3), later: (8, 3)}
    assert quantities(world, med) == expected
    with pytest.raises(ValueError, match="Only 3"):
        returns.record_return(SalesReturn(sale, world.user_id), [
            ReturnItem(0, sold[earlier].sale_item_id, 2, Decimal(0)),
            ReturnItem(0, sold[earlier].sale_item_id, 2, Decimal(0)),
        ])
    assert quantities(world, med) == expected
    assert len(returns.get_returns_for_sale(sale)) == 1


def test_quarantine_release_disposal_and_count_guards(world):
    med = world.new_medicine("Held")
    batch = add_batch(world, med, 10, 15)
    stock = InventoryRepository(world.connection)
    stock.quarantine(batch, 10)
    world.connection.commit()
    for action, qty in [(stock.release, 11), (stock.dispose, 11), (stock.adjust, 9),
                        (stock.quarantine, 6), (stock.deduct_quantity, 6)]:
        with pytest.raises(ValueError):
            action(batch, qty)
        world.connection.rollback()
        assert quantities(world, med)[batch] == (15, 10)
    stock.release(batch, 2)
    stock.dispose(batch, 3)
    world.connection.commit()
    assert quantities(world, med)[batch] == (12, 5)
    world.sell([SaleLine(med, quantity_units=7)])
    assert quantities(world, med)[batch] == (5, 5)


def test_top_up_preserves_new_and_existing_quarantine(world):
    med = world.new_medicine("Top up")
    stock = InventoryRepository(world.connection)
    original = InventoryBatch(med, world.purchase_items[med], "Mix", date.today(), 10, 4)
    batch_id = stock.create_or_top_up(original)
    assert stock.create_or_top_up(InventoryBatch(med, original.purchase_item_id, "Mix",
                                                original.expiry_date, 5, 3)) == batch_id
    assert quantities(world, med) == {batch_id: (15, 7)}
    world.sell([SaleLine(med, quantity_units=8)])
    assert quantities(world, med) == {batch_id: (7, 7)}


def test_return_after_expiry_cannot_reenter_sellable_stock(world):
    med = world.new_medicine("Late return")
    batch = add_batch(world, med, 1, 5)
    sale = world.sell([SaleLine(med, quantity_units=5)])
    item = SaleRepository(world.connection).get_items(sale)[0]
    run(world.connection, "UPDATE inventory_batches SET expiry_date=DATEADD(day,-1,GETDATE()) "
                          "WHERE inventory_batch_id=?", (batch,))
    world.connection.commit()
    service = ReturnService(world.connection)
    refund = service.record_return(SalesReturn(sale, world.user_id),
                                   [ReturnItem(0, item.sale_item_id, 3, Decimal(0))])
    assert quantities(world, med)[batch] == (3, 3)
    assert not service.get_items(refund)[0].resellable
    with pytest.raises(InsufficientStockError):
        world.sell([SaleLine(med, quantity_units=1)])


def test_simultaneous_returns_cannot_restock_the_same_units_twice(world):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from time import sleep

    med = world.new_medicine("Concurrent return")
    batch = add_batch(world, med, 10, 5)
    sale = world.sell([SaleLine(med, quantity_units=5)])
    item = SaleRepository(world.connection).get_items(sale)[0]
    start = Barrier(2, timeout=10)

    class SlowReturn(ReturnService):
        def check_items(self, sale_id, items):
            result = super().check_items(sale_id, items)
            sleep(0.2)  # Keep the first transaction open while the other checks the same line.
            return result

    def refund():
        with closing(get_connection(DB_USER, DB_PASSWORD)) as db:
            db.execute("SET LOCK_TIMEOUT 5000")
            start.wait()
            try:
                SlowReturn(db).record_return(SalesReturn(sale, world.user_id),
                                             [ReturnItem(0, item.sale_item_id, 5, Decimal(0))])
                return "accepted"
            except ValueError as error:
                assert "Only 0" in str(error)
                return "refused"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(refund) for _ in range(2)]
        assert sorted(job.result() for job in results) == ["accepted", "refused"]
    assert quantities(world, med)[batch] == (5, 0)
    assert len(ReturnService(world.connection).get_returns_for_sale(sale)) == 1
