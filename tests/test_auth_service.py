import pyodbc
import pytest

from backend.models.user import User
from backend.services import auth_service
from backend.services.auth_service import AuthService, hash_password, verify_password
from backend.utils.exceptions import DuplicateUsernameError, InactiveUserError, InvalidCredentialsError
from fakes import FakeConnection, FakeSession, FakeSqlConnection


class FakeUsers:
    """Stands in for UserRepository. `users` maps username to User."""

    users = {}
    created = []
    active_changes = []
    password_changes = []

    def __init__(self, connection):
        self.connection = connection

    def get_by_username(self, username):
        return FakeUsers.users.get(username)

    def get_by_id(self, user_id):
        for user in FakeUsers.users.values():
            if user.user_id == user_id:
                return user
        return None

    def create(self, user):
        FakeUsers.created.append(user)
        return 10

    def set_active(self, user_id, is_active):
        FakeUsers.active_changes.append((user_id, is_active))

    def set_password_hash(self, user_id, new_hash):
        FakeUsers.password_changes.append((user_id, new_hash))


@pytest.fixture(autouse=True)
def fake_users(monkeypatch):
    FakeUsers.users = {}
    FakeUsers.created = []
    FakeUsers.active_changes = []
    FakeUsers.password_changes = []
    monkeypatch.setattr(auth_service, "UserRepository", FakeUsers)


@pytest.fixture
def admin_connection(monkeypatch):
    """Every get_admin_connection() call gives this one fake connection."""
    connection = FakeSqlConnection()
    monkeypatch.setattr(auth_service, "get_admin_connection", lambda: connection)
    return connection


def make_user(username="sara", role="cashier", active=True, password="secret1", user_id=3):
    return User(username, hash_password(password), role, is_active=active, user_id=user_id)


# ---- passwords

def test_hash_is_not_the_password_and_verifies():
    hashed = hash_password("secret1")
    assert hashed != "secret1"
    assert verify_password("secret1", hashed)
    assert not verify_password("wrong", hashed)


def test_password_must_be_at_least_six_characters():
    service = AuthService()
    with pytest.raises(ValueError):
        service.check_password("12345")
    service.check_password("123456")


# ---- roles and new users

def test_require_admin():
    service = AuthService()
    service.require_admin(FakeSession("admin"))
    with pytest.raises(PermissionError):
        service.require_admin(FakeSession("cashier"))


@pytest.mark.parametrize("username, role", [("ab", "admin"), ("bad name", "admin"), ("x]; DROP", "cashier"),
                                            ("okname", "pharmacist")])
def test_check_new_user_rejects_bad_username_or_role(username, role):
    with pytest.raises(ValueError):
        AuthService().check_new_user(User(username, "", role), "secret1")


def test_register_is_admin_only():
    with pytest.raises(PermissionError):
        AuthService().register(FakeSession("cashier"), make_user(), "secret1")


def test_register_refuses_duplicate_username():
    FakeUsers.users["sara"] = make_user()
    session = FakeSession("admin")
    with pytest.raises(DuplicateUsernameError):
        AuthService().register(session, make_user(), "secret1")
    assert session.connection.commits == 0


def test_register_creates_user_and_login_then_commits(admin_connection):
    admin_connection.answers = [(1, (1,)), (0, None), (0, None)]
    session = FakeSession("admin")
    user = User("newbie", "", "cashier")
    user_id = AuthService().register(session, user, "secret1")
    assert user_id == 10
    assert user.user_id == 10
    assert user.password_hash != "secret1"
    assert admin_connection.commits == 1
    sql_calls = [sql for sql, _ in admin_connection.calls if not sql.startswith("SELECT")]
    assert "CREATE LOGIN [newbie]" in sql_calls[0]
    assert "ALTER ROLE cashier_role ADD MEMBER [newbie]" in sql_calls[2]


def test_register_rolls_back_when_login_creation_fails(monkeypatch):
    def broken():
        raise RuntimeError("no SQL rights")

    monkeypatch.setattr(auth_service, "get_admin_connection", broken)
    session = FakeSession("admin")
    with pytest.raises(RuntimeError):
        AuthService().register(session, User("newbie", "", "cashier"), "secret1")
    assert session.connection.rollbacks == 1
    assert session.connection.commits == 0


# ---- login

def test_login_with_wrong_sql_password_is_invalid_credentials(monkeypatch):
    def refuse(username, password):
        raise pyodbc.Error("28000", "Login failed")

    monkeypatch.setattr(auth_service, "get_connection", refuse)
    with pytest.raises(InvalidCredentialsError):
        AuthService().login("sara", "bad")


def test_login_success_returns_session(monkeypatch):
    connection = FakeConnection()
    monkeypatch.setattr(auth_service, "get_connection", lambda username, password: connection)
    FakeUsers.users["sara"] = make_user()
    session = AuthService().login("sara", "secret1")
    assert session.user.username == "sara"
    assert session.connection is connection
    assert not connection.closed


@pytest.mark.parametrize("user, error", [
    (None, InvalidCredentialsError),
    (make_user(active=False), InactiveUserError),
    (make_user(password="other-password"), InvalidCredentialsError),
])
def test_login_failures_close_the_connection(monkeypatch, user, error):
    connection = FakeConnection()
    monkeypatch.setattr(auth_service, "get_connection", lambda username, password: connection)
    if user is not None:
        FakeUsers.users["sara"] = user
    with pytest.raises(error):
        AuthService().login("sara", "secret1")
    assert connection.closed


def test_logout_closes_connection():
    session = FakeSession()
    AuthService().logout(session)
    assert session.connection.closed


# ---- activate / deactivate

def test_set_user_active_is_admin_only():
    with pytest.raises(PermissionError):
        AuthService().set_user_active(FakeSession("cashier"), 3, False)


def test_admin_cannot_deactivate_self():
    with pytest.raises(ValueError):
        AuthService().set_user_active(FakeSession("admin"), 1, False)


def test_set_user_active_unknown_user():
    with pytest.raises(ValueError):
        AuthService().set_user_active(FakeSession("admin"), 99, False)


def test_deactivate_disables_the_sql_login_and_commits_both(admin_connection):
    admin_connection.answers = [(1, ("sara",))]
    FakeUsers.users["sara"] = make_user()
    session = FakeSession("admin")
    AuthService().set_user_active(session, 3, False)
    assert FakeUsers.active_changes == [(3, False)]
    assert "ALTER LOGIN [sara] DISABLE" in admin_connection.calls[-1][0]
    assert session.connection.commits == 1
    assert admin_connection.commits == 1
    assert admin_connection.closed


# ---- change password

def test_change_password_wrong_old_password():
    session = FakeSession("cashier")
    session.user = make_user()
    with pytest.raises(InvalidCredentialsError):
        AuthService().change_password(session, "wrong", "newsecret")


def test_change_password_rejects_short_new_password():
    session = FakeSession("cashier")
    session.user = make_user()
    with pytest.raises(ValueError):
        AuthService().change_password(session, "secret1", "123")


def test_change_password_updates_login_and_hash(admin_connection):
    admin_connection.answers = [(1, ("Store$test",))]
    session = FakeSession("cashier")
    session.user = make_user()
    AuthService().change_password(session, "secret1", "newsecret")
    assert "ALTER LOGIN [Store$test] WITH PASSWORD = 'newsecret'" in admin_connection.calls[-1][0]
    assert FakeUsers.password_changes[0][0] == 3
    assert verify_password("newsecret", session.user.password_hash)
    assert admin_connection.commits == 1
