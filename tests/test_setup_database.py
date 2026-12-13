from pathlib import Path
from unittest.mock import Mock

import pyodbc
import pytest

from database import setup_database
from database.setup_database import split_batches


def test_split_on_go_lines():
    text = "CREATE TABLE a (x INT);\nGO\nINSERT INTO a VALUES (1);\nINSERT INTO a VALUES (2);\nGO\n"
    batches = split_batches(text)
    assert len(batches) == 2
    assert batches[0] == "CREATE TABLE a (x INT);"
    assert "VALUES (2)" in batches[1]


def test_go_is_case_insensitive_and_allows_spaces():
    assert len(split_batches("SELECT 1\n  go  \nSELECT 2")) == 2


def test_go_inside_a_word_or_line_is_not_a_split():
    text = "SELECT 'GO' AS word\n-- GO away\nSELECT category_go FROM t"
    assert len(split_batches(text)) == 1


def test_empty_batches_are_dropped():
    assert split_batches("GO\n\nGO\nSELECT 1\nGO") == ["SELECT 1"]


def test_real_scripts_all_exist_and_split():
    for name in setup_database.SCRIPT_NAMES:
        path = setup_database.SQL_FOLDER / name
        assert Path(path).is_file()
        assert len(split_batches(path.read_text(encoding="utf-8"))) >= 1


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, params=()):
        self.connection.sql.append(sql)

    def fetchone(self):
        return self.connection.table_ids

    def nextset(self):
        return False


class FakeConnection:
    def __init__(self, table_id):
        self.table_ids = (table_id,) * 13
        self.sql = []
        self.autocommit = True
        self.committed = self.rolled_back = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


def test_build_stops_when_tables_exist():
    connection = FakeConnection(table_id=12345)
    assert setup_database.build_database(connection) is False
    assert len(connection.sql) == 1  # only the existence check


def test_build_runs_every_batch_when_database_is_fresh():
    connection = FakeConnection(table_id=None)
    assert setup_database.build_database(connection) is True
    assert any("CREATE TABLE" in sql for sql in connection.sql)
    assert any("ROLE" in sql.upper() for sql in connection.sql)
    assert any("INSERT INTO categories" in sql for sql in connection.sql)
    assert connection.committed


def test_missing_table_with_existing_users_repairs_without_seeding():
    connection = FakeConnection(12345)
    connection.table_ids = (12345,) * 12 + (None,)
    assert setup_database.build_database(connection)
    assert any("CREATE TABLE supplier_payments" in sql for sql in connection.sql)
    assert not any("INSERT INTO categories" in sql for sql in connection.sql)
    assert connection.committed


def test_schema_error_rolls_back_and_propagates(monkeypatch):
    connection = FakeConnection(None)

    def fail_on_constraints(db, path):
        if path.name == "03_constraints.sql":
            raise pyodbc.Error("constraint failed")

    monkeypatch.setattr(setup_database, "run_script", fail_on_constraints)
    with pytest.raises(pyodbc.Error, match="constraint failed"):
        setup_database.build_database(connection)
    assert connection.rolled_back and not connection.committed
    assert connection.autocommit


@pytest.mark.parametrize("first_run", [True, False])
def test_startup_retries_before_checking_accounts(monkeypatch, first_run):
    from frontend import main

    root = Mock()
    for name in ("start_logging", "apply_theme", "fit_to_screen", "set_currency_symbol"):
        monkeypatch.setattr(main, name, Mock())
    monkeypatch.setattr(main.tk, "Tk", lambda: root)
    monkeypatch.setattr(main, "SettingsService", Mock())
    retry = Mock(return_value=True)
    monkeypatch.setattr(main.messagebox, "askretrycancel", retry)
    initialize = Mock(side_effect=[pyodbc.Error("08001", "offline"), True])
    monkeypatch.setattr(main, "initialize_database", initialize)
    auth = Mock()
    auth.needs_setup.return_value = first_run
    monkeypatch.setattr(main, "AuthService", lambda: auth)
    monkeypatch.setattr(main, "FirstAccountWindow", Mock())
    monkeypatch.setattr(main, "LoginWindow", Mock())
    root.winfo_children.return_value = []
    main.main()
    assert "Cannot reach" in retry.call_args.args[1]
    assert initialize.call_count == 2
    auth.needs_setup.assert_called_once()
    assert main.FirstAccountWindow.called == first_run
    assert main.LoginWindow.called != first_run
