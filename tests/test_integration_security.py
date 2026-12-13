"""Integration tests for database permissions and friendly errors, against a real SQL Server test database.

They are skipped unless a test database is configured (same settings as test_integration_stock.py):
    TEST_DB_USER, TEST_DB_PASSWORD  an admin-level SQL Server login on the test database
    DB_NAME                         the test database (its name must contain "Test")
The cashier test also needs Windows rights to create and drop SQL Server logins (trusted connection).
Run them with:  python -m pytest -m integration
"""
import uuid
from contextlib import closing
from datetime import date
from decimal import Decimal

import pyodbc
import pytest

from backend.database.connection import get_admin_connection, get_connection
from backend.models.sale import Sale
from backend.models.sale_line import SaleLine
from backend.models.user import User
from backend.services.auth_service import AuthService
from backend.services.receipt_service import ReceiptService
from backend.services.sale_service import SaleService
from backend.utils.db_errors import convert_db_error
from backend.utils.exceptions import DuplicateRecordError, RecordInUseError
from test_integration_stock import World, run

pytestmark = pytest.mark.integration

PERMISSION_DENIED = 229


@pytest.fixture
def world():
    from test_integration_stock import DB_PASSWORD, DB_USER

    connection = get_connection(DB_USER, DB_PASSWORD)
    data = World(connection)
    yield data
    data.clean_up()
    connection.close()


@pytest.fixture
def cashier(world):
    """A temporary cashier SQL login. It is dropped again after the test."""
    name = f"it_cash_{uuid.uuid4().hex[:8]}"
    password = "Cash#" + uuid.uuid4().hex[:10]
    AuthService().create_sql_login(User(name, "x", "cashier"), password)
    connection = get_connection(name, password)
    yield connection
    connection.rollback()
    connection.close()
    admin = get_admin_connection()
    try:
        run(admin, f"DROP USER [{name}]")
        run(admin, f"DROP LOGIN [{name}]")
        admin.commit()
    finally:
        admin.close()


def test_role_permissions_on_every_table(cashier, world):
    tables = {"categories", "medicines", "suppliers", "supplier_payments", "purchases",
              "purchase_items", "inventory_batches", "sales", "sale_items", "customers",
              "sales_returns", "return_items", "users"}
    assert {r[0] for r in run(world.connection, "SELECT name FROM sys.tables")} == tables
    cashier_access = {
        "users": {"SELECT"}, "medicines": {"SELECT"}, "inventory_batches": {"SELECT"},
        "sales": {"SELECT", "INSERT"}, "sale_items": {"SELECT", "INSERT"},
        "customers": {"SELECT", "INSERT"},
    }
    actions = {"SELECT", "INSERT", "UPDATE", "DELETE"}
    for connection, role in ((world.connection, "admin"), (cashier, "cashier")):
        assert run(connection, "SELECT IS_ROLEMEMBER(?)", (role + "_role",)).fetchval() == 1
        for table in tables:
            expected = actions if table != "users" else {"SELECT"}
            if role == "cashier":
                expected = cashier_access.get(table, set())
            for action in actions:
                # SQL Server reports column grants separately from table-level UPDATE.
                allowed = run(connection, "SELECT HAS_PERMS_BY_NAME(?, 'OBJECT', ?)",
                              ("dbo." + table, action)).fetchval()
                assert (allowed == 1) == (action in expected), (role, table, action)
    columns = run(cashier, """
        SELECT name, HAS_PERMS_BY_NAME('dbo.inventory_batches', 'OBJECT', 'UPDATE', name, 'COLUMN')
        FROM sys.columns WHERE object_id = OBJECT_ID('dbo.inventory_batches')
    """).fetchall()
    assert {name for name, allowed in columns if allowed} == {"total_base_quantity", "updated_at"}


def test_cashier_can_only_execute_stock_routines(cashier):
    run(cashier, "EXEC dbo.StoreStockSummary").fetchall()
    run(cashier, "EXEC dbo.StoreAvailableBatches ?", (1,)).fetchall()
    for procedure in ("StoreAddSupplierPayment", "StoreAddReturnItem"):
        with pytest.raises(pyodbc.Error, match=r"\(229\)"):
            run(cashier, f"EXEC dbo.{procedure}")
        cashier.rollback()


def test_cashier_denied_restricted_queries(cashier):
    for table in ("suppliers", "purchases", "purchase_items", "supplier_payments",
                  "categories", "sales_returns", "return_items"):
        with pytest.raises(pyodbc.Error, match=rf"\({PERMISSION_DENIED}\)"):
            run(cashier, f"SELECT COUNT(*) FROM dbo.{table}")
        cashier.rollback()
    with pytest.raises(pyodbc.Error, match=r"\((229|230)\)"):
        run(cashier, "UPDATE inventory_batches SET quarantined_quantity=0 WHERE 1=0")
    cashier.rollback()


def test_neither_app_role_can_directly_write_accounts(world, cashier):
    for connection in (world.connection, cashier):
        for statement in ("UPDATE dbo.users SET role='admin' WHERE 1=0",
                          "DELETE FROM dbo.users WHERE 1=0",
                          "INSERT INTO dbo.users(username,password_hash,role) SELECT 'x','x','admin' WHERE 1=0"):
            with pytest.raises(pyodbc.Error, match=r"\((229|230)\)"):
                run(connection, statement)
            connection.rollback()


def test_cashier_can_sell_deduct_stock_and_build_receipt(cashier, world, tmp_path):
    name = run(cashier, "SELECT USER_NAME()").fetchval()
    with closing(get_admin_connection()) as db, db:
        run(db, "UPDATE dbo.users SET username=?, role='cashier' WHERE user_id=?", (name, world.user_id))
    medicine = world.new_medicine("Role test")
    world.buy(medicine, 10)
    sale = Sale(world.user_id, Decimal(0), Decimal(0), "Cash")
    sale_id = SaleService(cashier).record_sale(sale, [SaleLine(medicine, quantity_units=3)])
    service = ReceiptService(cashier)
    receipt = service.build(sale_id)
    assert receipt.sale.user_id == world.user_id
    assert receipt.items[0].item.total_base_quantity == 3
    assert receipt.sale.total_amount == Decimal("3.00")
    path = tmp_path / "cashier-receipt.pdf"
    service.to_pdf(receipt, str(path))
    assert path.read_bytes().rstrip().endswith(b"%%EOF")
    assert world.stock(medicine) == 7


def test_duplicate_invoice_gives_friendly_error(world):
    invoice = run(world.connection, "SELECT invoice_number FROM purchases WHERE purchase_id = ?",
                  (world.purchase_id,)).fetchone()[0]
    with pytest.raises(pyodbc.Error) as caught:
        run(world.connection,
            "INSERT INTO purchases (supplier_id, user_id, invoice_number, purchase_date, total_amount, "
            "payment_status) VALUES (?, ?, ?, ?, 0, 'Unpaid')",
            (world.supplier_id, world.user_id, invoice, date.today()))
    world.connection.rollback()
    friendly = convert_db_error(caught.value)
    assert isinstance(friendly, DuplicateRecordError)
    assert "invoice number" in str(friendly)


def test_foreign_key_violation_gives_friendly_error(world):
    with pytest.raises(pyodbc.Error) as caught:
        run(world.connection, "DELETE FROM suppliers WHERE supplier_id = ?", (world.supplier_id,))
    world.connection.rollback()
    assert isinstance(convert_db_error(caught.value), RecordInUseError)
