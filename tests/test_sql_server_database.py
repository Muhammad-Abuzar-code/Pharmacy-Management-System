"""End-to-end checks for the disposable database made by scripts.test_sql_server."""
import os
import re
import secrets
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace

import pyodbc
import pytest

from backend.config.settings import Settings
from backend.database.connection import get_admin_connection, get_connection
from backend.models.category import Category
from backend.models.customer import Customer
from backend.models.medicine import Medicine
from backend.models.purchase import Purchase
from backend.models.purchase_item import PurchaseItem
from backend.models.return_item import ReturnItem
from backend.models.sale import Sale
from backend.models.sale_item import SaleItem
from backend.models.sales_return import SalesReturn
from backend.models.supplier import Supplier
from backend.models.supplier_payment import SupplierPayment
from backend.models.user import User
from backend.repositories.category_repository import CategoryRepository
from backend.repositories.customer_repository import CustomerRepository
from backend.repositories.inventory_repository import InventoryRepository
from backend.repositories.medicine_repository import MedicineRepository
from backend.repositories.purchase_repository import PurchaseRepository
from backend.repositories.report_repository import ReportRepository
from backend.repositories.return_repository import ReturnRepository
from backend.repositories.sale_repository import SaleRepository
from backend.repositories.supplier_payment_repository import SupplierPaymentRepository
from backend.repositories.supplier_repository import SupplierRepository
from backend.repositories.user_repository import UserRepository
from backend.services.purchase_service import PurchaseService
from backend.services.auth_service import AuthService, Session
from backend.services.backup_service import BackupService, master_connection
from backend.services.return_service import ReturnService
from backend.services.supplier_payment_service import SupplierPaymentService

pytestmark = pytest.mark.integration
if (not re.fullmatch(r"StoreTest_[0-9a-f]{20}", Settings.DB_NAME)
        or Settings.DB_NAME != os.getenv("STORE_DISPOSABLE_DB")):
    pytest.skip("Run python -m scripts.test_sql_server", allow_module_level=True)


def line(medicine):
    item = PurchaseItem(0, medicine, 10, 10, 10, Decimal(1), Decimal(10), quantity_units=10)
    item.batch_number = "B01"
    item.expiry_date = date.today() + timedelta(days=15)
    return item


@pytest.fixture(scope="module")
def data():
    """One linked row in each table, with writes committed across connections."""
    d = SimpleNamespace(today=date.today(), login=os.environ["TEST_DB_USER"])
    with closing(get_admin_connection()) as db:
        assert db.execute("SELECT DB_NAME()").fetchval() == Settings.DB_NAME
        d.user = UserRepository(db).get_by_username(d.login).user_id
    with closing(get_connection(d.login, os.environ["TEST_DB_PASSWORD"])) as db:
        d.category = CategoryRepository(db).create(Category("Fixture"))
        d.customer = CustomerRepository(db).create(Customer("Customer"))
        d.supplier = SupplierRepository(db).create(Supplier("Supplier"))
        d.med = MedicineRepository(db).create(
            Medicine("Sample", 10, 10, Decimal(2), Decimal(20), Decimal(200),
                     category_id=d.category, minimum_stock=10))
        invoice = Purchase(d.supplier, d.user, "INV01", d.today, Decimal(10), "Unpaid")
        d.purchase = PurchaseService(db).record_purchase(invoice, [line(d.med)])
        d.payment = SupplierPaymentService(db).record_payment(
            SupplierPayment(d.purchase, d.user, Decimal(4), d.today, "Cash"))
        stock = InventoryRepository(db)
        d.batch = stock.get_by_medicine(d.med)[0].inventory_batch_id
        sales = SaleRepository(db)
        d.sale = sales.create(Sale(d.user, Decimal(4), Decimal(4), "Cash", d.customer, datetime.now()))
        d.item = sales.add_item(SaleItem(d.sale, d.batch, 10, 10, 2, Decimal(200),
                                         Decimal(20), Decimal(2), Decimal(4), Decimal(0),
                                         quantity_units=2))
        stock.deduct_quantity(d.batch, 2)
        returns = ReturnRepository(db)
        d.refund = returns.create(SalesReturn(d.sale, d.user, total_amount=Decimal(2), return_date=datetime.now()))
        returns.add_item(ReturnItem(d.refund, d.item, 1, Decimal(2), quantity_units=1))
        stock.add_quantity(d.batch, 1)
        db.commit()
    return d


@pytest.fixture
def db(data):
    with closing(get_admin_connection()) as connection:
        connection.execute("SET LOCK_TIMEOUT 5000")
        yield connection
        connection.rollback()


def test_directory_queries(db, data):
    categories = CategoryRepository(db)
    assert categories.get_all()
    temp = categories.create(Category("Temporary"))
    categories.update(Category("Renamed", category_id=temp))
    assert categories.get_by_id(temp).name == "Renamed"
    categories.delete(temp)
    assert categories.get_by_id(temp) is None

    users = UserRepository(db)
    assert users.has_admin() and users.has_admin(lock=True)
    assert users.count_active_admins() == users.count_users() == len(users.get_all()) == 1
    uid = users.create(User("worker", "fixture", "cashier"))
    users.update(User("worker", "fixture", "cashier", full_name="Staff", user_id=uid))
    users.set_active(uid, False)
    users.set_password_hash(uid, "changed")
    assert not users.get_by_username("worker").is_active
    assert users.get_by_id(uid).password_hash == "changed"
    users.delete(uid)
    assert users.get_by_id(uid) is None

    customers = CustomerRepository(db)
    assert customers.get_sales(data.customer)[0].sale_id == data.sale
    cid = customers.create(Customer("Temp"))
    customers.update(Customer("Edited", customer_id=cid))
    assert customers.search("Edited")[0].customer_id == cid
    assert len(customers.get_all()) == 2
    customers.delete(cid)
    assert customers.get_by_id(cid) is None

    suppliers = SupplierRepository(db)
    suppliers.update(Supplier("Updated", supplier_id=data.supplier))
    assert suppliers.get_by_id(data.supplier).name == "Updated"
    suppliers.delete(data.supplier)
    assert not suppliers.get_all()

    meds = MedicineRepository(db)
    med = meds.get_by_id(data.med)
    med.name = "Renamed"
    meds.update(med)
    assert meds.search_by_name("Renamed") == meds.get_by_category(data.category)
    meds.delete(data.med)
    assert not meds.get_all() and meds.get_inactive()[0].medicine_id == data.med
    assert meds.reactivate(data.med) == 1


def test_purchases_and_payments(db, data):
    purchases = PurchaseRepository(db)
    assert purchases.get_all() == purchases.get_by_supplier(data.supplier) == purchases.search(
        data.supplier, data.today, data.today, "INV")
    assert purchases.get_by_id(data.purchase).payment_status == "Partial"
    assert purchases.get_named_items(data.purchase)[0].item == purchases.get_items(data.purchase)[0]
    payments = SupplierPaymentRepository(db)
    assert payments.get_all() == payments.get_by_purchase_id(data.purchase) == payments.get_by_supplier_id(data.supplier)
    assert payments.get_by_id(data.payment).amount == payments.get_total_paid_for_purchase(data.purchase) == 4
    assert payments.get_supplier_balance(data.supplier)["outstanding_amount"] == 6
    assert payments.get_purchase_payment_summary(data.purchase)["outstanding_amount"] == 6
    assert payments.list_outstanding_purchases() == payments.list_outstanding_purchases(data.supplier)
    reports = ReportRepository(db)
    assert reports.purchases_by_supplier(data.today, data.today)[0]["paid"] == 4
    assert reports.stock_value_by_medicine(data.today)[0]["sellable_value"] == 9


def test_sales_returns_and_reports(db, data):
    start = datetime.combine(data.today - timedelta(days=1), datetime.min.time())
    end = start + timedelta(days=3)
    sales, returns = SaleRepository(db), ReturnRepository(db)
    assert sales.get_all() == sales.get_by_date_range(start, end) == [sales.get_by_id(data.sale)]
    assert sales.get_items(data.sale) == [sales.get_item(data.item)]
    assert sales.get_named_items(data.sale)[0].medicine_name == "Sample"
    assert sales.profit_lines(start, end)
    assert returns.get_all() == returns.get_by_sale(data.sale) == returns.get_by_date_range(start, end)
    assert returns.get_by_id(data.refund).total_amount == 2
    assert returns.get_named_items(data.refund)[0].item == returns.get_items(data.refund)[0]
    assert returns.get_returned_quantity(data.item) == returns.get_returnable(data.sale)[0].returned == 1
    assert returns.get_totals(start, end) == (1, 1, 2)
    for group in ("cashier", "category", "medicine"):
        assert sales.get_gross_by(group, start, end)[0][1] == 4
        assert returns.get_refunds_by(group, start, end)[0][1] == 2


def test_stock_queries(db, data):
    stock = InventoryRepository(db)
    assert stock.get_low_stock() == stock.get_near_expiry(30) == stock.get_by_medicine_fefo(data.med)
    assert not stock.get_low_stock(8)
    stock.quarantine(data.batch, 3)
    stock.release(data.batch, 1)
    stock.dispose(data.batch, 1)
    stock.add_quarantined_quantity(data.batch, 1)
    stock.adjust(data.batch, 12)
    row = stock.get_stock_summary()[0]
    assert (row.sellable, row.quarantined) == (10, 2)
    db.execute("UPDATE inventory_batches SET expiry_date = DATEADD(day,-1,GETDATE())")
    assert stock.get_expired() and not stock.get_by_medicine_fefo(data.med)


def test_all_check_constraints(db):
    checks = db.execute("""
        SELECT OBJECT_NAME(parent_object_id), name, definition
        FROM sys.check_constraints WHERE is_disabled=0 AND is_not_trusted=0
    """).fetchall()
    assert len(checks) == 47
    for table, name, definition in checks:
        column = re.search(r"\[(\w+)\]", definition)[1]
        invalid = {
            "role": "'invalid'", "payment_status": "'invalid'", "payment_method": "'invalid'",
            "tax_percent": "101", "discount": "subtotal + 1",
        }.get(column, "-1")
        if name == "CK_inventory_batches_quarantine_limit":
            invalid = "total_base_quantity + 1"
        with pytest.raises(pyodbc.IntegrityError, match=name):
            db.execute(f"UPDATE [{table}] SET [{column}] = {invalid}")
        db.rollback()


def test_all_foreign_keys(db):
    links = db.execute("""
        SELECT OBJECT_NAME(f.parent_object_id), f.name,
               COL_NAME(f.parent_object_id, c.parent_column_id)
        FROM sys.foreign_keys f JOIN sys.foreign_key_columns c ON c.constraint_object_id=f.object_id
        WHERE f.is_disabled=0 AND f.is_not_trusted=0
    """).fetchall()
    assert len({name for _, name, _ in links}) == 16
    for table, name, column in links:
        if name == "FK_purchase_items_medicine":
            # Isolate this FK from the batch referencing the same medicine.
            db.execute("DELETE FROM return_items")
            db.execute("DELETE FROM sale_items")
            db.execute("DELETE FROM inventory_batches")
        with pytest.raises(pyodbc.IntegrityError, match=name):
            db.execute(f"UPDATE [{table}] SET [{column}] = -1")
        db.rollback()
    # An existing medicine is still invalid if it differs from the purchased one.
    other = MedicineRepository(db).create(Medicine("Other", 1, 1, Decimal(1), Decimal(1), Decimal(1)))
    with pytest.raises(pyodbc.IntegrityError, match="FK_inventory_batches_purchase_item_medicine"):
        db.execute("UPDATE inventory_batches SET medicine_id=?", other)


def test_keys_indexes_and_required_columns(db):
    assert db.execute("""
        SELECT COUNT(*) FROM sys.indexes i JOIN sys.tables t ON t.object_id=i.object_id
        WHERE i.name LIKE 'IX[_]%' AND i.is_disabled=0
    """).fetchval() == 21
    assert db.execute("""
        SELECT COUNT(*) FROM sys.indexes i JOIN sys.tables t ON t.object_id=i.object_id
        WHERE i.type=1 AND i.is_primary_key=1 AND i.is_disabled=0
    """).fetchval() == 13
    assert db.execute("SELECT COUNT(*) FROM sys.default_constraints").fetchval() == 45
    assert db.execute("SELECT COUNT(*) FROM sys.key_constraints WHERE type='UQ'").fetchval() == 4
    keys = db.execute("SELECT OBJECT_NAME(parent_object_id), name FROM sys.key_constraints WHERE type='PK'").fetchall()
    assert len(keys) == 13
    for table, key in keys:
        columns = db.execute("""
            SELECT name, is_identity, is_nullable FROM sys.columns
            WHERE object_id=OBJECT_ID(?) ORDER BY column_id
        """, table).fetchall()
        names = ", ".join(f"[{c.name}]" for c in columns)
        db.execute(f"SET IDENTITY_INSERT [{table}] ON")
        try:
            with pytest.raises(pyodbc.IntegrityError, match=key):
                db.execute(f"INSERT INTO [{table}] ({names}) SELECT TOP 1 {names} FROM [{table}]")
        finally:
            db.rollback()
            db.execute(f"SET IDENTITY_INSERT [{table}] OFF")
        for column in columns:
            if not column.is_identity and not column.is_nullable:
                with pytest.raises(pyodbc.IntegrityError, match=r"\(515\)"):
                    db.execute(f"UPDATE [{table}] SET [{column.name}] = NULL")
                db.rollback()
    result = db.execute("DBCC CHECKCONSTRAINTS WITH ALL_CONSTRAINTS, NO_INFOMSGS")
    assert result.description is None or not result.fetchall()


@pytest.mark.parametrize("table,key", [
    ("users", "UQ_users_username"),
    ("purchases", "UQ_purchases_supplier_invoice"),
    ("inventory_batches", "UQ_inventory_batches_purchase_item"),
])
def test_unique_keys(db, table, key):
    columns = db.execute("SELECT name FROM sys.columns WHERE object_id=OBJECT_ID(?) AND is_identity=0", table)
    names = ", ".join(f"[{row.name}]" for row in columns.fetchall())
    with pytest.raises(pyodbc.IntegrityError, match=key):
        db.execute(f"INSERT INTO [{table}] ({names}) SELECT {names} FROM [{table}]")


def test_existing_store_upgrade_is_repeatable(data):
    from database.setup_database import initialize_database

    # Simulate an existing store missing the new objects, using only the disposable DB.
    with closing(get_admin_connection()) as db:
        assert db.execute("SELECT DB_NAME()").fetchval() == os.environ["STORE_DISPOSABLE_DB"]
        db.execute("DROP PROCEDURE dbo.StoreStockSummary")
        db.execute("DROP INDEX IX_batches_expiry ON dbo.inventory_batches")
        db.commit()
    for _ in range(2):
        assert initialize_database() is False
    with closing(get_connection(data.login, os.environ["TEST_DB_PASSWORD"])) as db:
        assert InventoryRepository(db).get_stock_summary()[0].sellable == 9
        assert db.execute("SELECT COUNT(*) FROM sys.indexes WHERE name='IX_batches_expiry'").fetchval() == 1


def test_payment_trigger_tracks_bulk_changes(db, data):
    def status():
        return PurchaseRepository(db).get_by_id(data.purchase).payment_status

    db.execute("""INSERT dbo.supplier_payments(purchase_id,user_id,amount,payment_date,payment_method)
                  VALUES (?,?,2,GETDATE(),'Cash'), (?,?,4,GETDATE(),'Online')""",
               data.purchase, data.user, data.purchase, data.user)
    assert status() == "Paid"
    db.execute("UPDATE dbo.supplier_payments SET amount=1 WHERE purchase_id=?", data.purchase)
    assert status() == "Partial"
    db.execute("DELETE FROM dbo.supplier_payments WHERE purchase_id=?", data.purchase)
    assert status() == "Unpaid"


def test_payment_trigger_blocks_bulk_overpayment(db, data):
    with pytest.raises(pyodbc.Error, match="51001"):
        db.execute("""INSERT dbo.supplier_payments(purchase_id,user_id,amount,payment_date,payment_method)
                      VALUES (?,?,4,GETDATE(),'Cash'), (?,?,4,GETDATE(),'Cash')""",
                   data.purchase, data.user, data.purchase, data.user)
    db.rollback()
    assert SupplierPaymentRepository(db).get_total_paid_for_purchase(data.purchase) == 4


def test_return_trigger_blocks_unrelated_sale(db, data):
    sale = SaleRepository(db).create(Sale(data.user, Decimal(4), Decimal(4), "Cash", data.customer, datetime.now()))
    refund = ReturnRepository(db).create(SalesReturn(sale, data.user, total_amount=Decimal(2), return_date=datetime.now()))
    with pytest.raises(pyodbc.Error, match="51002"):
        db.execute("INSERT dbo.return_items(return_id,sale_item_id,total_base_quantity,refund_amount) VALUES (?,?,1,2)",
                   refund, data.item)


@pytest.mark.parametrize("refund", [1, 3])
def test_return_trigger_blocks_excess_quantity_or_money(db, data, refund):
    with pytest.raises(pyodbc.Error, match="51003"):
        if refund == 1:
            db.execute("""INSERT dbo.return_items(return_id,sale_item_id,total_base_quantity,refund_amount)
                          VALUES (?,?,1,1), (?,?,1,1)""", data.refund, data.item, data.refund, data.item)
        else:
            db.execute("INSERT dbo.return_items(return_id,sale_item_id,total_base_quantity,refund_amount) VALUES (?,?,1,?)",
                       data.refund, data.item, refund)


def test_payment_rollback_after_insert(db, data, monkeypatch):
    service = SupplierPaymentService(db)

    def fail_status_update(*args):
        assert SupplierPaymentRepository(db).get_total_paid_for_purchase(data.purchase) == 10
        raise RuntimeError("forced status failure")

    monkeypatch.setattr(service.purchase_repository, "update_payment_status", fail_status_update)
    with pytest.raises(RuntimeError, match="forced status failure"):
        service.record_payment(SupplierPayment(data.purchase, data.user, Decimal(6), data.today, "Online"))
    assert SupplierPaymentRepository(db).get_total_paid_for_purchase(data.purchase) == 4
    assert PurchaseRepository(db).get_by_id(data.purchase).payment_status == "Partial"


def test_purchase_rollback_on_second_invalid_item(db, data):
    from backend.utils.exceptions import RecordInUseError

    invoice = Purchase(data.supplier, data.user, "ROLLBACK", data.today, Decimal(20), "Unpaid")
    with pytest.raises(RecordInUseError):
        PurchaseService(db).record_purchase(invoice, [line(data.med), line(2147483647)])
    for table in ("purchases", "purchase_items", "inventory_batches"):
        assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchval() == 1


def test_client_procedures(db, data):
    assert db.execute("EXEC dbo.StoreLogin ?", data.login).fetchval() == data.login
    assert db.execute("EXEC dbo.StoreLogin 'unknown'").fetchone() is None
    db.execute(f"EXECUTE AS USER = '{data.login}'")
    try:
        db.execute("EXEC dbo.StoreSetPasswordHash 'updated'")
    finally:
        db.execute("REVERT")
    assert UserRepository(db).get_by_id(data.user).password_hash == "updated"


def test_return_rollback_after_restock(db, data, monkeypatch):
    service = ReturnService(db)
    restock = service.restock

    def fail_after_restock(*args):
        restock(*args)
        assert InventoryRepository(db).get_by_medicine(data.med)[0].total_base_quantity == 10
        raise RuntimeError("forced restock failure")

    monkeypatch.setattr(service, "restock", fail_after_restock)
    with pytest.raises(RuntimeError, match="forced restock failure"):
        service.record_return(SalesReturn(data.sale, data.user),
                              [ReturnItem(0, data.item, 1, Decimal(2), quantity_units=1)])
    assert InventoryRepository(db).get_by_medicine(data.med)[0].total_base_quantity == 9
    assert ReturnRepository(db).get_returned_quantity(data.item) == 1
    assert len(ReturnRepository(db).get_by_sale(data.sale)) == 1


def test_account_transactions(data):
    auth = AuthService()
    name = "it_staff_" + secrets.token_hex(10)
    password = "Test9!" + secrets.token_hex(10)
    new_password = "Next8!" + secrets.token_hex(10)
    staff = User(name, "", "cashier")
    with closing(get_connection(data.login, os.environ["TEST_DB_PASSWORD"])) as connection:
        admin = Session(UserRepository(connection).get_by_id(data.user), connection)
        uid = auth.register(admin, staff, password)
        try:
            session = auth.login(name, password)
            try:
                assert session.connection.execute("SELECT COUNT(*) FROM dbo.users").fetchval() == 1
                assert UserRepository(session.connection).get_by_id(data.user) is None
                with pytest.raises(PermissionError):
                    auth.list_users(session)
                auth.change_password(session, password, new_password)
            finally:
                auth.logout(session)
            auth.set_user_active(admin, uid, False)
            assert not UserRepository(connection).get_by_id(uid).is_active
            auth.set_user_active(admin, uid, True)
            staff.role = "admin"
            auth.update_user(admin, staff)
            session = auth.login(name, new_password)
            try:
                assert session.connection.execute("SELECT IS_ROLEMEMBER('admin_role')").fetchval() == 1
                assert {u.user_id for u in auth.list_users(session)} == {data.user, uid}
            finally:
                auth.logout(session)
            staff.role = "cashier"
            auth.update_user(admin, staff)
            session = auth.login(name, new_password)
            try:
                assert session.connection.execute("SELECT IS_ROLEMEMBER('admin_role')").fetchval() == 0
                assert session.connection.execute("SELECT COUNT(*) FROM dbo.users").fetchval() == 1
            finally:
                auth.logout(session)
        finally:
            connection.rollback()
            with closing(get_admin_connection()) as cleanup, cleanup:
                cleanup.execute(f"DROP USER [{name}]")
                cleanup.execute(f"DROP LOGIN [{name}]")
                UserRepository(cleanup).delete(uid)


def store_snapshot(db):
    """Compare every column without exposing account details in failure output."""
    assert db.execute("SELECT DB_NAME()").fetchval() == os.environ["STORE_DISPOSABLE_DB"]
    tables = db.execute("SELECT name FROM sys.tables WHERE schema_id=SCHEMA_ID('dbo')").fetchall()
    assert len(tables) == 13
    snapshot = {}
    for (name,) in tables:
        rows = db.execute(f"SELECT * FROM dbo.[{name}] ORDER BY 1").fetchall()
        snapshot[name] = (len(rows), sha256(repr([tuple(row) for row in rows]).encode()).hexdigest())
    return snapshot


def test_backup_restore_round_trip(data, monkeypatch):
    """Exercise the app's backup and recovery with a signed-in admin and committed changes."""
    assert Settings.DB_NAME == os.environ["STORE_DISPOSABLE_DB"]
    folder = Path.cwd() / Settings.DB_NAME
    folder.mkdir()
    damaged = folder / "incomplete.bak"
    service = BackupService()
    auth = AuthService()
    session = auth.login(data.login, os.environ["TEST_DB_PASSWORD"])
    try:
        db = session.connection
        before = store_snapshot(db)
        assert all(count > 0 for count, _ in before.values())
        db.commit()
        name = "MedicalStore_20261213_120000.bak"
        monkeypatch.setattr("backend.services.backup_service.backup_name", lambda: name)
        path = service.backup_to_folder(session, folder.relative_to(Path.cwd()))
        assert path.stat().st_size > 4096
        with closing(master_connection()) as master:
            header = master.execute("RESTORE HEADERONLY FROM DISK = ?", str(path)).fetchone()
            assert header.DatabaseName == Settings.DB_NAME and header.BackupType == 1
            print(f"Full SQL backup: {path.stat().st_size} bytes, {len(before)} populated tables")

        db.execute("UPDATE customers SET name='after backup' WHERE customer_id=?", data.customer)
        db.execute("DELETE FROM supplier_payments WHERE payment_id=?", data.payment)
        db.execute("UPDATE inventory_batches SET total_base_quantity=0 WHERE inventory_batch_id=?", data.batch)
        db.execute("INSERT INTO customers (name) VALUES ('after backup only')")
        db.commit()
        changed = store_snapshot(db)
        assert {name for name in before if before[name] != changed[name]} == {
            "customers", "supplier_payments", "purchases", "inventory_batches"}
        db.commit()

        # A second backup in the same second must preserve the original recovery point.
        second = service.backup_to_folder(session, folder)
        assert second != path and second.stat().st_size > 4096

        # A failed verification must leave the data and the active session intact.
        with path.open("rb") as source:
            damaged.write_bytes(source.read(4096))
        with pytest.raises(pyodbc.Error):
            service.restore_from_file(session, damaged)
        assert store_snapshot(db) == changed
        db.commit()
        service.restore_from_file(session, path)
    finally:
        auth.logout(session)
        damaged.unlink(missing_ok=True)
        for backup in folder.glob("MedicalStore_*.bak"):
            backup.unlink()
        folder.rmdir()

    with closing(get_admin_connection()) as db:
        db.autocommit = True
        state = db.execute("SELECT state_desc, user_access_desc FROM sys.databases "
                           "WHERE name=DB_NAME()").fetchone()
        assert tuple(state) == ("ONLINE", "MULTI_USER")
        check = db.execute("DBCC CHECKDB WITH NO_INFOMSGS, ALL_ERRORMSGS")
        while True:
            if check.description:
                assert not check.fetchall()
            if not check.nextset():
                break
    recovered = auth.login(data.login, os.environ["TEST_DB_PASSWORD"])
    try:
        db = recovered.connection
        assert store_snapshot(db) == before
        assert SupplierPaymentService(db).get_purchase_balance(data.purchase)["outstanding_amount"] == 6
        assert InventoryRepository(db).get_by_medicine(data.med)[0].total_base_quantity == 9
        assert db.execute("UPDATE customers SET name='write test' WHERE customer_id=?", data.customer).rowcount == 1
        db.rollback()
        assert store_snapshot(db) == before
    finally:
        auth.logout(recovered)


def test_concurrent_payments_cannot_overpay(db, data):
    purchases = PurchaseRepository(db)
    invoice = purchases.create(Purchase(data.supplier, data.user, "RACE", data.today, Decimal(10), "Unpaid"))
    db.commit()
    ready = Barrier(2, timeout=10)

    def pay():
        with closing(get_connection(data.login, os.environ["TEST_DB_PASSWORD"])) as connection:
            connection.execute("SET LOCK_TIMEOUT 5000")
            ready.wait()
            try:
                SupplierPaymentService(connection).record_payment(
                    SupplierPayment(invoice, data.user, Decimal(10), data.today, "Cash"))
                return "paid"
            except ValueError as error:
                assert "no outstanding balance" in str(error)
                return "rejected"

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(pay) for _ in range(2)]
            assert sorted(result.result() for result in results) == ["paid", "rejected"]
        assert purchases.get_by_id(invoice).payment_status == "Paid"
        assert SupplierPaymentRepository(db).get_total_paid_for_purchase(invoice) == 10
    finally:
        db.execute("DELETE FROM supplier_payments WHERE purchase_id=?", invoice)
        db.execute("DELETE FROM purchases WHERE purchase_id=?", invoice)
        db.commit()


@pytest.fixture
def financial_store(data):
    """A dedicated supplier, staff member and product with no pre-existing balances."""
    from test_integration_stock import World
    with closing(get_connection(data.login, os.environ["TEST_DB_PASSWORD"])) as connection:
        store = World(connection)
        try:
            connection.execute("DELETE FROM purchases WHERE purchase_id=?", store.purchase_id)
            store.med = Medicine("Financial sample", 10, 5, Decimal("3"), Decimal("20"), Decimal("90"),
                                 category_id=data.category, tax_percent=Decimal("5"))
            store.med.medicine_id = MedicineRepository(connection).create(store.med)
            store.medicine_ids.append(store.med.medicine_id)
            connection.commit()
            store.admin = Session(UserRepository(connection).get_by_id(data.user), connection)
            yield store
        finally:
            store.clean_up()


def buy_financial_sample(store):
    from backend.services.purchase_service import priced_item
    items = []
    for days, qty, price in [(10, 4, "1.25"), (20, 6, "1.50")]:
        item = priced_item(store.med, qty, "Unit", price, "", "")
        item.batch_number = f"F{days}"
        item.expiry_date = date.today() + timedelta(days=days)
        items.append(item)
    invoice = Purchase(store.supplier_id, store.user_id, "FIN-01", date.today() - timedelta(days=31),
                       Decimal("14.00"), "Unpaid")
    return PurchaseService(store.connection).record_purchase(invoice, items)


def test_financial_supplier_reconciliation(financial_store):
    from backend.services.purchasing_report_service import PurchasingReportService
    from backend.services.report_service import ReportService

    store = financial_store
    db = store.connection
    invoice = buy_financial_sample(store)
    payments = SupplierPaymentService(db)
    reports = PurchasingReportService(db)
    day = date.today() - timedelta(days=31)
    assert ReportService(db).purchases_total(day, day) == Decimal("14.00")
    assert PurchaseRepository(db).get_by_id(invoice).payment_status == "Unpaid"

    def pay(amount):
        payments.record_payment(SupplierPayment(invoice, store.user_id, Decimal(amount), date.today(), "Cash"))

    pay("2.25")
    pay("5.50")
    with pytest.raises(ValueError, match="exceed"):
        pay("6.26")
    assert PurchaseRepository(db).get_by_id(invoice).payment_status == "Partial"
    assert payments.get_supplier_balance(store.supplier_id) == {
        "purchase_count": 1, "total_purchase_amount": Decimal("14.00"),
        "total_paid_amount": Decimal("7.75"), "outstanding_amount": Decimal("6.25")}
    row, = reports.purchases_by_supplier(store.admin, day, day)
    assert (row["purchase_count"], row["total"], row["paid"]) == (1, 14, Decimal("7.75"))
    aging = next(r for r in reports.supplier_aging(store.admin) if r["supplier_id"] == store.supplier_id)
    assert aging["31-60"] == aging["total"] == Decimal("6.25")
    assert aging["0-30"] == 0
    pay("6.25")
    assert PurchaseRepository(db).get_by_id(invoice).payment_status == "Paid"
    assert payments.get_purchase_balance(invoice)["outstanding_amount"] == 0
    assert store.supplier_id not in {r["supplier_id"] for r in reports.supplier_dues(store.admin)}
    with pytest.raises(ValueError, match="no outstanding"):
        pay("0.01")


def test_financial_split_pack_sale_and_later_refunds(financial_store):
    from backend.models.sale_line import SaleLine
    from backend.services.purchasing_report_service import PurchasingReportService
    from backend.services.report_service import ReportService
    from backend.services.sale_service import SaleService

    store = financial_store
    db = store.connection
    buy_financial_sample(store)
    day = date.today() - timedelta(days=3)
    following = day + timedelta(days=1)
    sale = Sale(store.user_id, Decimal(0), Decimal(0), "Card", discount=Decimal(10),
                sale_date=datetime.combine(day, datetime.max.time()))
    sale_id = SaleService(db).record_sale(sale, [SaleLine(store.med.medicine_id, quantity_strips=1)])
    saved = SaleRepository(db).get_by_id(sale_id)
    # One strip costs 20, even though stock comes from two batches.
    assert (saved.subtotal, saved.discount, saved.tax_amount, saved.total_amount) == (
        20, 2, Decimal("0.90"), Decimal("18.90"))
    first, second = SaleRepository(db).get_items(sale_id)
    assert (first.line_total, second.line_total) == (8, 12)
    # Return two good units and one damaged unit from the 1.50 batch.
    refund = SalesReturn(sale_id, store.user_id, return_date=datetime.combine(following, datetime.min.time()))
    ReturnService(db).record_return(refund, [
        ReturnItem(0, second.sale_item_id, 2, Decimal(0)),
        ReturnItem(0, second.sale_item_id, 1, Decimal(0), resellable=False)])
    reports = ReportService(db)
    assert reports.daily_sales(day, following) == {day: Decimal("18.90"), following: 0}
    assert reports.returns_total(day, day) == 0
    assert reports.returns_summary(following, following) == {
        "returns_count": 1, "units_returned": 3, "refund_total": Decimal("5.67")}
    assert reports.sales_summary(day, following)["net_sales"] == Decimal("13.23")
    for group in ("medicine", "category", "cashier"):
        row, = reports.sales_by(group, day, following)
        assert (row.gross, row.returned, row.net) == (Decimal("18.90"), Decimal("5.67"), Decimal("13.23"))
    assert reports.gross_profit(day, day) == 4
    profit = reports.profit_for_range(day, following)
    assert (profit.net_sales, profit.cost, profit.gross) == (Decimal("12.60"), 11, Decimal("1.60"))
    assert profit.daily[day].gross == 4
    assert profit.daily[following].gross == Decimal("-2.40")
    assert sum(item.gross for item in profit.daily.values()) == profit.gross
    values = PurchasingReportService(db).stock_valuation(store.admin)["rows"]
    product = next(r for r in values if r["medicine_id"] == store.med.medicine_id)
    assert (product["sellable_value"], product["quarantined_value"]) == (3, Decimal("1.50"))


@pytest.mark.parametrize("tax", [0, 5])
def test_financial_three_partial_refunds_reconcile_to_original_charge(financial_store, tax):
    from backend.models.sale_line import SaleLine
    from backend.services.purchase_service import priced_item
    from backend.services.report_service import ReportService
    from backend.services.sale_service import SaleService

    store = financial_store
    db = store.connection
    med = store.med
    med.units_per_strip, med.selling_price_per_strip, med.tax_percent = 3, Decimal(10), Decimal(tax)
    MedicineRepository(db).update(med)
    day = date.today() - timedelta(days=7)
    item = priced_item(med, 1, "Strip", "", "4.00", "")
    item.batch_number, item.expiry_date = "Thirds", date.today() + timedelta(days=30)
    PurchaseService(db).record_purchase(Purchase(store.supplier_id, store.user_id, "Thirds", day,
                                                 Decimal(4), "Unpaid"), [item])
    sale = Sale(store.user_id, Decimal(0), Decimal(0), "Cash", sale_date=datetime.combine(day, datetime.min.time()))
    sale_id = SaleService(db).record_sale(sale, [SaleLine(med.medicine_id, quantity_units=3)])
    sold, = SaleRepository(db).get_items(sale_id)
    for offset in (1, 2, 3):
        when = sale.sale_date + timedelta(days=offset)
        ReturnService(db).record_return(SalesReturn(sale_id, store.user_id, return_date=when),
                                        [ReturnItem(0, sold.sale_item_id, 1, Decimal(0))])
    end = day + timedelta(days=3)
    reports = ReportService(db)
    assert reports.returns_total(day, end) == sale.total_amount
    middle = day + timedelta(days=2)
    assert reports.profit_for_range(middle, middle).net_sales == Decimal("-3.34")
    assert reports.sales_summary(day, end)["net_sales"] == 0
    assert reports.gross_profit(day, end) == 0
