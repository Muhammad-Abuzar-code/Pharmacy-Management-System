"""Run from the project root with python -m scripts.test_sql_server.

Requires local SQL Express with mixed authentication and Windows rights to
create databases and logins. SQL Server needs write access to the project
folder for the temporary backup. Only the randomly named test resources are
removed. No store data or existing account credentials are needed.
"""
import os
import re
import secrets
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pyodbc


def main():
    root = Path(__file__).resolve().parents[1]
    name = "StoreTest_" + secrets.token_hex(10)
    login = "it_admin_" + secrets.token_hex(10)
    password = "Aa9!" + secrets.token_hex(20)
    server = r".\SQLEXPRESS"
    driver = "{ODBC Driver 17 for SQL Server}"
    os.environ.update(APP_MODE="standalone", DB_NAME=name, DB_SERVER=server,
                      DB_DRIVER=driver, TEST_DB_USER=login, TEST_DB_PASSWORD=password,
                      STORE_DISPOSABLE_DB=name)
    # Settings reads the environment at import time.
    from backend.models.user import User
    from backend.services.auth_service import AuthService

    pyodbc.pooling = False
    connection = f"DRIVER={driver};SERVER={server};DATABASE=master;Trusted_Connection=yes;"
    with closing(pyodbc.connect(connection, autocommit=True, timeout=5)) as db:
        db.execute(f"CREATE DATABASE [{name}]")
        try:
            db.execute(f"USE [{name}]")
            for _ in range(2):  # Initial install and repeat installation
                for path in sorted((root / "database/sql").glob("*.sql")):
                    sql = path.read_text(encoding="utf-8-sig").replace("MedicalStoreDB", name)
                    for batch in re.split(r"(?im)^GO\s*$", sql):
                        if batch.strip():
                            cursor = db.execute(batch)
                            while cursor.nextset():
                                pass
            assert db.execute("SELECT DB_NAME()").fetchval() == name
            auth = AuthService()
            assert auth.needs_setup()
            auth.create_first_account(User(login, "", "admin"), password)
            try:
                assert not auth.needs_setup()
                db.execute("USE master")
                return subprocess.call([sys.executable, "-m", "pytest", "tests", "-q",
                                        "-rs", "--tb=short", *sys.argv[1:]], cwd=root)
            finally:
                db.execute(f"DROP LOGIN [{login}]")
        finally:
            db.execute("USE master")
            db.execute(f"DROP DATABASE [{name}]")


if __name__ == "__main__":
    sys.exit(main())
