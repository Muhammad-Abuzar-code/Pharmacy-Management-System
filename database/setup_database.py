"""Create or repair the store schema before sign-in."""
import re
from contextlib import closing
from pathlib import Path

import pyodbc

from backend.config.settings import Settings
from backend.database.connection import get_admin_connection
from backend.services.backup_service import db_name, master_connection
from scripts import create_first_admin

# MedicalStore.spec bundles the SQL files next to this module.
SQL_FOLDER = Path(__file__).resolve().parent / "sql"
SCRIPT_NAMES = [
    "01_create_database.sql",
    "02_create_tables.sql",
    "03_constraints.sql",
    "04_indexes.sql",
    "05_seed_data.sql",
    "06_roles_and_permissions.sql",
    "08_store_routines.sql",
]
GO_LINE = re.compile(r"^\s*GO\s*$", re.IGNORECASE)


def split_batches(text: str) -> list[str]:
    """Split a script into batches on lines that contain only GO."""
    batches = []
    lines = []
    for line in text.splitlines():
        if GO_LINE.match(line):
            batches.append("\n".join(lines))
            lines = []
        else:
            lines.append(line)
    batches.append("\n".join(lines))
    return [batch for batch in batches if batch.strip()]


def tables_exist(connection: pyodbc.Connection) -> bool:
    cursor = connection.cursor()
    cursor.execute("SELECT OBJECT_ID(?, 'U')", (f"{db_name()}.dbo.users",))
    row = cursor.fetchone()
    return row is not None and row[0] is not None


def run_script(connection: pyodbc.Connection, path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    # Keep the standalone scripts usable with their default database name.
    text = text.replace("USE MedicalStoreDB;", f"USE {db_name()};")
    if path.name == SCRIPT_NAMES[0]:
        literal = Settings.DB_NAME.replace("'", "''")
        text = text.replace("DB_ID('MedicalStoreDB')", f"DB_ID(N'{literal}')")
        text = text.replace("CREATE DATABASE MedicalStoreDB;", f"CREATE DATABASE {db_name()};")
    cursor = connection.cursor()
    for batch in split_batches(text):
        cursor.execute(batch)
        while cursor.nextset():
            pass


def build_database(connection: pyodbc.Connection) -> bool:
    """Check every table defined by the schema in one round trip to master."""
    schema = (SQL_FOLDER / SCRIPT_NAMES[1]).read_text(encoding="utf-8")
    tables = re.findall(r"^\s*CREATE TABLE (\w+)", schema, re.MULTILINE | re.IGNORECASE)
    if not tables:
        raise ValueError("No table definitions found in 02_create_tables.sql.")
    names = tuple(f"{db_name()}.dbo.{table}" for table in tables)
    cursor = connection.cursor()
    cursor.execute("SELECT " + ", ".join("OBJECT_ID(?, 'U')" for _ in names), names)
    existing = cursor.fetchone()
    if all(table_id is not None for table_id in existing):
        return False

    # CREATE DATABASE requires autocommit. Apply the schema as one transaction.
    run_script(connection, SQL_FOLDER / SCRIPT_NAMES[0])
    connection.autocommit = False
    try:
        for name in SCRIPT_NAMES[1:]:
            if name == "05_seed_data.sql" and any(existing):
                continue
            run_script(connection, SQL_FOLDER / name)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.autocommit = True
    return True


def initialize_database() -> bool:
    if Settings.is_client():
        raise PermissionError("Only the server computer can initialize the database.")
    with closing(master_connection()) as connection:
        built = build_database(connection)
    with closing(get_admin_connection()) as db, db:
        # Existing invoices keep their base unit cost. New invoices also store pack prices.
        for pack in ("unit", "strip", "box"):
            column = f"purchase_price_per_{pack}"
            db.execute(f"IF COL_LENGTH('dbo.purchase_items', '{column}') IS NULL "
                       f"ALTER TABLE dbo.purchase_items ADD {column} DECIMAL(16,4) NULL")
        db.execute("IF COL_LENGTH('dbo.return_items', 'resellable') IS NULL "
                   "ALTER TABLE dbo.return_items ADD resellable BIT NULL")
        # Existing stores skip build_database when all tables are present.
        if not built:
            run_script(db, SQL_FOLDER / "04_indexes.sql")
            missing = db.execute("""
                SELECT CASE WHEN OBJECT_ID('dbo.StoreStockSummary','P') IS NULL
                    OR OBJECT_ID('dbo.StoreAvailableBatches','P') IS NULL
                    OR OBJECT_ID('dbo.StoreAddSupplierPayment','P') IS NULL
                    OR OBJECT_ID('dbo.StoreAddReturnItem','P') IS NULL
                    OR OBJECT_ID('dbo.TR_supplier_payments_balance','TR') IS NULL
                    OR OBJECT_ID('dbo.TR_return_items_limits','TR') IS NULL
                    THEN 1 ELSE 0 END
            """).fetchval()
            if missing:
                run_script(db, SQL_FOLDER / "08_store_routines.sql")
        # Upgrade existing installations where admin_role could write arbitrary users.
        if db.execute("SELECT COUNT(*) FROM sys.database_permissions WHERE major_id=OBJECT_ID('dbo.users') "
                      "AND grantee_principal_id=DATABASE_PRINCIPAL_ID('admin_role') "
                      "AND permission_name IN ('INSERT','UPDATE','DELETE') AND state='D'").fetchone()[0] != 3:
            db.execute("DENY INSERT, UPDATE, DELETE ON dbo.users TO admin_role")
        if Settings.APP_MODE == "server" and not db.execute(
                "SELECT OBJECT_ID('dbo.StoreLogin', 'P')").fetchone()[0]:
            run_script(db, SQL_FOLDER / "07_client_accounts.sql")
    return built


def main() -> None:
    try:
        built = initialize_database()
    except (pyodbc.Error, OSError, ValueError) as error:
        print(f"Setup failed: {error}")
        return
    if not built:
        print("Existing database checked and upgraded where needed.")
        return
    create_first_admin.main()


if __name__ == "__main__":
    main()
