import pytest

from backend.models.user import User
from backend.services import auth_service
from backend.services.auth_service import AuthService
from fakes import FakeSession, FakeSqlConnection


class FakeUsers:
    users = {}
    updated = []
    admins = 2

    def __init__(self, connection):
        pass

    def get_by_id(self, user_id):
        return FakeUsers.users.get(user_id)

    def update(self, user):
        FakeUsers.updated.append(user)

    def count_active_admins(self):
        return FakeUsers.admins


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    FakeUsers.users = {
        2: User("sara", "h", "cashier", "Sara", user_id=2),
        3: User("adam", "h", "admin", "Adam", user_id=3),
    }
    FakeUsers.updated = []
    FakeUsers.admins = 2
    monkeypatch.setattr(auth_service, "UserRepository", FakeUsers)


@pytest.fixture
def admin_connection(monkeypatch):
    connection = FakeSqlConnection()
    monkeypatch.setattr(auth_service, "get_admin_connection", lambda: connection)
    return connection


def changed(user_id, role, name="New Name"):
    return User(FakeUsers.users[user_id].username, "h", role, name, user_id=user_id)


def test_update_without_role_change_only_updates_row(admin_connection):
    session = FakeSession("admin")
    AuthService().update_user(session, changed(2, "cashier"))
    assert len(FakeUsers.updated) == 1
    assert session.connection.commits == 1
    assert admin_connection.calls == []


def test_role_change_moves_sql_role(admin_connection):
    session = FakeSession("admin")
    AuthService().update_user(session, changed(2, "admin"))
    sql = [call[0] for call in admin_connection.calls]
    assert sql == ["ALTER ROLE cashier_role DROP MEMBER [sara]", "ALTER ROLE admin_role ADD MEMBER [sara]"]
    assert admin_connection.commits == 1
    assert session.connection.commits == 1


def test_cashier_cannot_update(admin_connection):
    with pytest.raises(PermissionError):
        AuthService().update_user(FakeSession("cashier"), changed(2, "cashier"))
    assert FakeUsers.updated == []


def test_invalid_role_rejected(admin_connection):
    with pytest.raises(ValueError):
        AuthService().update_user(FakeSession("admin"), changed(2, "boss"))


def test_unknown_user_rejected(admin_connection):
    with pytest.raises(ValueError):
        AuthService().update_user(FakeSession("admin"), User("x", "h", "cashier", user_id=99))


def test_cannot_change_own_role(admin_connection):
    session = FakeSession("admin")  # session user id is 1
    FakeUsers.users[1] = User("tester", "h", "admin", user_id=1)
    with pytest.raises(ValueError, match="own role"):
        AuthService().update_user(session, changed(1, "cashier"))
    assert session.connection.commits == 0


def test_cannot_demote_last_admin(admin_connection):
    FakeUsers.admins = 1
    with pytest.raises(ValueError, match="last admin"):
        AuthService().update_user(FakeSession("admin"), changed(3, "cashier"))
    assert FakeUsers.updated == []


def test_can_demote_admin_when_another_exists(admin_connection):
    AuthService().update_user(FakeSession("admin"), changed(3, "cashier"))
    assert len(FakeUsers.updated) == 1


def test_sql_role_failure_rolls_back_row_update(monkeypatch):
    class Broken(FakeSqlConnection):
        def cursor(self):
            raise RuntimeError("no server")

    monkeypatch.setattr(auth_service, "get_admin_connection", lambda: Broken())
    session = FakeSession("admin")
    with pytest.raises(RuntimeError):
        AuthService().update_user(session, changed(2, "admin"))
    assert session.connection.rollbacks == 1
    assert session.connection.commits == 0
