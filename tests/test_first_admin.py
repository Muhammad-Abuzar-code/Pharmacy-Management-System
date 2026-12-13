from unittest.mock import Mock

import pyodbc
import pytest

from backend.config.settings import Settings
from backend.database.connection import require_local_server
from backend.models.user import User
from backend.services import auth_service
from backend.services.auth_service import AuthService
from backend.services.client_registration import approve, request_cashier
from database.setup_database import initialize_database
from scripts import create_first_admin
from fakes import FakeSession


def test_cli_uses_the_same_locked_admin_setup(monkeypatch):
    auth = Mock()
    monkeypatch.setattr(create_first_admin, "AuthService", lambda: auth)
    answers = iter(["boss", "The Boss"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    monkeypatch.setattr(create_first_admin, "ask_password", lambda: "Example123!")
    create_first_admin.main()
    auth.create_first_account.assert_called_once_with(User("boss", "", "admin", "The Boss"), "Example123!")


def test_cli_refuses_when_admin_exists(monkeypatch, capsys):
    auth = Mock()
    auth.needs_setup.return_value = False
    monkeypatch.setattr(create_first_admin, "AuthService", lambda: auth)
    create_first_admin.main()
    assert "already exist" in capsys.readouterr().out
    auth.create_first_account.assert_not_called()


def test_ask_password_needs_matching_entries(monkeypatch):
    answers = iter(["secret12", "other"])
    monkeypatch.setattr(create_first_admin.getpass, "getpass", lambda prompt: next(answers))
    with pytest.raises(ValueError, match="match"):
        create_first_admin.ask_password()


def test_client_cannot_initialize_or_create_or_promote_admin(monkeypatch):
    monkeypatch.setattr(Settings, "APP_MODE", "client")
    account = User("boss", "", "admin", "The Boss")
    auth = AuthService()
    with pytest.raises(PermissionError):
        initialize_database()
    with pytest.raises(PermissionError):
        auth.create_first_account(account, "Example123!")
    with pytest.raises(PermissionError):
        auth.register(FakeSession("admin"), account, "Example123!")
    with pytest.raises(PermissionError):
        auth.update_user(FakeSession("admin"), account)
    with pytest.raises(PermissionError):
        request_cashier(account, "Example123!", "boss", "anything")


@pytest.mark.parametrize("mode", ["standalone", "server"])
def test_remote_connection_cannot_claim_local_privileges(monkeypatch, mode):
    monkeypatch.setattr(Settings, "APP_MODE", mode)
    db = Mock()
    db.execute.return_value.fetchone.return_value = (0,)
    with pytest.raises(PermissionError):
        require_local_server(db)


def test_no_admin_is_never_client_setup(monkeypatch):
    monkeypatch.setattr(Settings, "APP_MODE", "client")
    connection = Mock()
    monkeypatch.setattr(auth_service, "client_connection", lambda: connection)
    assert AuthService().needs_setup() is False
    connection.execute.assert_called_once_with("EXEC dbo.StoreLogin ?", "")
    connection.close.assert_called_once()


@pytest.mark.parametrize("mode", ["standalone", "server", "client"])
def test_connection_failure_never_means_setup(monkeypatch, mode):
    monkeypatch.setattr(Settings, "APP_MODE", mode)
    unavailable = Mock(side_effect=pyodbc.Error("08001", "offline"))
    monkeypatch.setattr(auth_service, "client_connection", unavailable)
    monkeypatch.setattr(auth_service, "get_admin_connection", unavailable)
    with pytest.raises(pyodbc.Error):
        AuthService().needs_setup()


def test_server_rejects_role_substitution_and_cashier_approval(monkeypatch):
    monkeypatch.setattr(Settings, "APP_MODE", "server")
    assert approve({"database": Settings.DB_NAME, "role": "admin"})
    auth = AuthService()
    session = FakeSession("cashier")
    monkeypatch.setattr(auth, "login", lambda *args: session)
    with pytest.raises(PermissionError):
        auth.authorize_cashier("staff", "example", User("new", "", "cashier"), "Example123!")
    assert session.connection.closed
