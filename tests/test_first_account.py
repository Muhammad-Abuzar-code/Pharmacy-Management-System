import pytest
from unittest.mock import MagicMock
from types import SimpleNamespace

from backend.models.user import User
from backend.services import auth_service
from backend.utils.exceptions import InvalidCredentialsError
from dev.preview_auth import PreviewAuth


def test_first_account_survives_restart(tmp_path):
    path = tmp_path / "accounts.db"
    auth = PreviewAuth(path)
    assert auth.needs_setup()
    with pytest.raises(PermissionError):
        auth.create_first_account(User("sam", "", "cashier", "Sam"), "Example123!")
    account = User("sam", "", "admin", "Sam Khan")
    auth.create_first_account(account, "Example123!")

    reopened = PreviewAuth(path)
    assert not reopened.needs_setup()
    with pytest.raises(ValueError, match="already"):
        reopened.create_first_account(User("other", "", "admin", "Other"), "Example123!")
    with pytest.raises(InvalidCredentialsError):
        reopened.login("admin", "admin")
    with pytest.raises(InvalidCredentialsError):
        reopened.login("sam", "incorrect")
    session = reopened.login("sam", "Example123!")
    assert session.user.role == "admin"
    assert session.user.full_name == "Sam Khan"
    assert session.user.password_hash != "Example123!"
    reopened.logout(session)


def test_recovery_preserves_cashiers_and_counts_disabled_admins(tmp_path):
    auth = PreviewAuth(tmp_path / "accounts.db")
    auth.create_first_account(User("boss", "", "admin", "Boss"), "Example123!")
    session = auth.login("boss", "Example123!")
    auth.register(session, User("desk", "", "cashier", "Desk"), "Cashier123!")
    with session.connection as db:
        db.execute("UPDATE users SET is_active=0 WHERE role='admin'")
    assert not auth.needs_setup()
    with session.connection as db:
        db.execute("DELETE FROM users WHERE role='admin'")
    auth.logout(session)
    assert auth.needs_setup()
    auth.create_first_account(User("next", "", "admin", "New Admin"), "Example123!")
    cashier = auth.login("desk", "Cashier123!")
    assert cashier.user.role == "cashier"
    auth.logout(cashier)


def test_invalid_account_keeps_setup_open(tmp_path):
    auth = PreviewAuth(tmp_path / "accounts.db")
    with pytest.raises(ValueError):
        auth.create_first_account(User("bad name", "", "admin", "Sam"), "Example123!")
    assert auth.needs_setup()


def test_sql_first_account_only_admin_once(monkeypatch):
    db = MagicMock()
    db.execute.return_value.fetchone.side_effect = [(0,), None, None, (0,)]
    created = MagicMock(user_id=1)
    db.cursor.return_value.fetchone.side_effect = [None, created, (1,)]
    monkeypatch.setattr(auth_service, "get_admin_connection", lambda: db)
    auth = auth_service.AuthService()
    with pytest.raises(PermissionError):
        auth.create_first_account(User("sam", "", "cashier"), "Example123!")
    user = User("sam", "", "admin", "Sam Khan")
    assert auth.create_first_account(user, "Example123!") == 1
    cursor = db.cursor.return_value
    cursor.execute.assert_called_with("ALTER ROLE admin_role ADD MEMBER [sam]")
    cursor.reset_mock()
    with pytest.raises(ValueError, match="already"):
        auth.create_first_account(user, "Example123!")
    assert "TABLOCKX" in cursor.execute.call_args.args[0]
    assert not any("INSERT" in call.args[0] for call in cursor.execute.call_args_list)


def test_first_account_does_not_take_over_existing_sql_login(monkeypatch):
    db = MagicMock()
    db.execute.return_value.fetchone.side_effect = [(0,), None, (1,)]
    db.cursor.return_value.fetchone.side_effect = [None, MagicMock(user_id=1)]
    monkeypatch.setattr(auth_service, "get_admin_connection", lambda: db)
    user = User("admin", "", "admin", "First User")
    auth_service.AuthService().create_first_account(user, "Example123!")
    statements = [call.args[0] for call in db.cursor.return_value.execute.call_args_list][1:]
    assert statements[1].startswith("CREATE LOGIN [Store$")
    assert statements[2].startswith("CREATE USER [admin] FOR LOGIN [Store$")
    assert statements[3] == "ALTER ROLE admin_role ADD MEMBER [admin]"


@pytest.fixture(scope="module")
def tk_root():
    import tkinter as tk

    try:
        root = tk.Tk()
    except tk.TclError as error:
        if "display" in str(error).lower():
            pytest.skip("Tk requires a display")
        raise
    root.withdraw()
    yield root
    root.destroy()


@pytest.mark.parametrize("register", [False, True])
def test_client_welcome_then_login_only(monkeypatch, tmp_path, register, tk_root):
    from frontend import main
    from frontend.windows import first_account_window
    from frontend.components.buttons import Button
    import tkinter as tk

    marker = tmp_path / "welcome.done"
    monkeypatch.setattr(main.Settings, "APP_MODE", "client")
    monkeypatch.setattr(main, "start_logging", lambda: None)
    monkeypatch.setattr(main, "client_welcome_marker", lambda: marker)
    initialize = MagicMock()
    monkeypatch.setattr(main, "initialize_database", initialize)
    auth = MagicMock()
    auth.needs_setup.return_value = False
    auth.login.return_value = SimpleNamespace(connection=None)
    monkeypatch.setattr(main, "AuthService", lambda: auth)
    monkeypatch.setattr(main.Services, "for_connection", lambda connection: None)
    monkeypatch.setattr(main, "MainWindow", lambda parent, *args: tk.Frame(parent))
    request = MagicMock()
    monkeypatch.setattr(first_account_window, "request_cashier", request)

    def buttons(widget):
        if isinstance(widget, Button):
            yield widget
        for child in widget.winfo_children():
            yield from buttons(child)

    def inspect(root):
        root.withdraw()
        login = root.winfo_children()[0]
        assert isinstance(login, main.LoginWindow)
        actions = list(buttons(login))
        if marker.exists():
            assert len(actions) == 1
        elif register:
            assert len(actions) == 2
            actions[1].command()
            form = root.winfo_children()[0]
            assert form.cashier and "Role" not in form.entries
            for field, value in zip(form.entries.values(), ["Desk", "desk", "Example123!", "Example123!", "boss", "pass"]):
                field.insert(0, value)
            form.submit()
            assert request.call_args.args[0].role == "cashier"
            assert isinstance(root.winfo_children()[0], main.LoginWindow)
        else:
            assert len(actions) == 2
            login.username.set("existing")
            login.password.set("example")
            login._submit()
            auth.login.assert_called_once()
        root.destroy()

    # Give each launch a fresh window while sharing one Tcl interpreter.
    monkeypatch.setattr(main, "tk", SimpleNamespace(Tk=lambda: tk.Toplevel(tk_root)))
    monkeypatch.setattr(tk.Toplevel, "mainloop", inspect)
    main.main()
    assert marker.exists()
    main.main()
    initialize.assert_not_called()
