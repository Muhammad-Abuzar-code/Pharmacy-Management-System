"""Integration test: two connections race to sell the last 10 units, and exactly one succeeds.

Skipped unless these are set (same rules as test_integration_stock.py):
    TEST_DB_USER, TEST_DB_PASSWORD  an admin-level SQL Server login on the test database
    DB_NAME                         the test database (its name must contain "Test")
Run with:  python -m pytest -m integration
"""
import os
import threading
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

from backend.config.settings import Settings
from backend.database.connection import get_connection
from backend.models.inventory_batch import InventoryBatch
from backend.models.sale import Sale
from backend.models.sale_line import SaleLine
from backend.repositories.inventory_repository import InventoryRepository
from backend.services.sale_service import SaleService
from test_integration_stock import add_fixture_user, remove_fixture_user

pytestmark = pytest.mark.integration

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


def make_data(connection, tag):
    """Create a user, supplier, purchase, medicine and a batch holding exactly 10 units."""
    ids = {}
    ids["user"] = add_fixture_user(tag)
    ids["supplier"] = run(connection, "INSERT INTO suppliers (name) OUTPUT INSERTED.supplier_id VALUES (?)",
                          (f"Race supplier {tag}",)).fetchone()[0]
    ids["purchase"] = run(connection, "INSERT INTO purchases (supplier_id, user_id, invoice_number, purchase_date, "
                          "total_amount, payment_status) OUTPUT INSERTED.purchase_id VALUES (?, ?, ?, ?, 0, 'Unpaid')",
                          (ids["supplier"], ids["user"], f"RACE-{tag}", date.today())).fetchone()[0]
    ids["medicine"] = run(connection, "INSERT INTO medicines (name, units_per_strip, strips_per_box, "
                          "selling_price_per_unit, selling_price_per_strip, selling_price_per_box) "
                          "OUTPUT INSERTED.medicine_id VALUES (?, 10, 10, 1.00, 10.00, 100.00)",
                          (f"Race medicine {tag}",)).fetchone()[0]
    ids["item"] = run(connection, "INSERT INTO purchase_items (purchase_id, medicine_id, units_per_strip_snapshot, "
                      "strips_per_box_snapshot, total_base_quantity, purchase_price_per_base_unit, line_total) "
                      "OUTPUT INSERTED.purchase_item_id VALUES (?, ?, 10, 10, 10, 0.5, 5)",
                      (ids["purchase"], ids["medicine"])).fetchone()[0]
    connection.commit()
    batch = InventoryBatch(ids["medicine"], ids["item"], "RACE", date.today() + timedelta(days=365), 10)
    InventoryRepository(connection).create_or_top_up(batch)
    return ids


def clean_up(connection, ids):
    connection.rollback()
    batches = "SELECT inventory_batch_id FROM inventory_batches WHERE medicine_id = ?"
    run(connection, f"DELETE FROM sale_items WHERE inventory_batch_id IN ({batches})", (ids["medicine"],))
    run(connection, "DELETE FROM sales WHERE user_id = ?", (ids["user"],))
    run(connection, "DELETE FROM inventory_batches WHERE medicine_id = ?", (ids["medicine"],))
    run(connection, "DELETE FROM purchase_items WHERE purchase_id = ?", (ids["purchase"],))
    run(connection, "DELETE FROM purchases WHERE purchase_id = ?", (ids["purchase"],))
    run(connection, "DELETE FROM suppliers WHERE supplier_id = ?", (ids["supplier"],))
    run(connection, "DELETE FROM medicines WHERE medicine_id = ?", (ids["medicine"],))
    connection.commit()
    remove_fixture_user(ids["user"])


def sell_ten(connection, ids, start, results):
    sale = Sale(ids["user"], Decimal("0"), Decimal("0"), "Cash")
    lines = [SaleLine(ids["medicine"], quantity_units=10)]
    start.wait()
    try:
        SaleService(connection).record_sale(sale, lines)
        results.append("sold")
    except Exception as error:
        results.append(error)


def test_two_sales_race_for_the_last_ten_units():
    setup = get_connection(DB_USER, DB_PASSWORD)
    first = get_connection(DB_USER, DB_PASSWORD)
    second = get_connection(DB_USER, DB_PASSWORD)
    ids = make_data(setup, uuid.uuid4().hex[:8])
    try:
        start = threading.Event()
        results = []
        threads = []
        for connection in (first, second):
            thread = threading.Thread(target=sell_ten, args=(connection, ids, start, results))
            threads.append(thread)
            thread.start()
        start.set()
        for thread in threads:
            thread.join(timeout=60)

        winners = [result for result in results if result == "sold"]
        assert len(results) == 2
        assert len(winners) == 1

        remaining = run(setup, "SELECT total_base_quantity FROM inventory_batches WHERE medicine_id = ?",
                        (ids["medicine"],)).fetchone()[0]
        assert remaining == 0
    finally:
        clean_up(setup, ids)
        for connection in (first, second, setup):
            connection.close()
