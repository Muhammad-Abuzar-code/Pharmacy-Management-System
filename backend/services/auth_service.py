import logging
import re
from contextlib import closing
from dataclasses import dataclass
from uuid import uuid4

import bcrypt
import pyodbc

from backend.database.connection import client_connection, get_admin_connection, get_connection, login_name
from backend.config.settings import Settings
from backend.models.user import User
from backend.repositories.user_repository import UserRepository
from backend.utils.db_errors import raise_friendly
from backend.utils.exceptions import DuplicateUsernameError, InactiveUserError, InvalidCredentialsError

SQL_ROLES = {"admin": "admin_role", "cashier": "cashier_role"}
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,50}$")
log = logging.getLogger("medicalstore.auth")
LOGIN_FAILED = "28000"
MIN_PASSWORD = 6


def hash_password(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))


def sql_text(value: str) -> str:
    """Escape a value for a SQL string literal. CREATE/ALTER LOGIN cannot take parameters."""
    return value.replace("'", "''")


def run_sql(connection: pyodbc.Connection, sql: str) -> None:
    cursor = connection.cursor()
    cursor.execute(sql)


@dataclass
class Session:
    """A logged-in user plus the SQL Server connection opened under their own
    login. Every repository/service call for the rest of that session must
    reuse this connection so admin_role/cashier_role GRANT/DENY actually
    apply — see database/sql/06_roles_and_permissions.sql."""

    user: User
    connection: pyodbc.Connection


class AuthService:
    """Authenticates against the user's own SQL Server login (database-level
    role enforcement), not just an application-layer check of users.role."""

    def needs_setup(self) -> bool:
        if Settings.is_client():
            with closing(client_connection()) as db:
                db.execute("EXEC dbo.StoreLogin ?", "").fetchall()
            return False
        with closing(get_admin_connection()) as db:
            return not UserRepository(db).has_admin()

    def create_first_account(self, user: User, password: str) -> int:
        if Settings.is_client() or user.role != "admin":
            raise PermissionError("Initial setup is for an Admin on the server computer only.")
        self.check_new_user(user, password)
        user.password_hash = hash_password(password)
        with closing(get_admin_connection()) as db, db:
            if db.execute("SELECT CAST(SERVERPROPERTY('IsIntegratedSecurityOnly') AS int)").fetchone()[0]:
                raise ValueError("SQL Server accepts Windows accounts only. Enable mixed authentication "
                                 "and restart SQL Server before creating an account.")
            if UserRepository(db).has_admin(lock=True):
                raise ValueError("An Admin already exists. Please sign in.")
            return self._create_account(db, user, password)

    def _create_account(self, db, user, password):
        if db.execute("SELECT 1 FROM dbo.users WHERE username = ?", user.username).fetchone():
            raise DuplicateUsernameError("Username already in use.")
        user_id = UserRepository(db).create(user)
        taken = db.execute("SELECT 1 FROM sys.server_principals WHERE name = ?", user.username).fetchone()
        login = "Store$" + uuid4().hex if taken else user.username
        self._provision_login(db, user, password, login)
        return user_id

    def authorize_cashier(self, admin_name, admin_password, user, password):
        """Server side of client registration. Always authenticate the approving Admin."""
        if Settings.APP_MODE != "server" or user.role != "cashier":
            raise PermissionError("Only cashier registration is available.")
        session = self.login(admin_name, admin_password)
        try:
            return self.register(session, user, password)
        finally:
            self.logout(session)

    def login(self, username: str, password: str) -> Session:
        """Open a per-user connection via get_connection(username, password);
        a wrong password or a disabled login fails at the database level."""
        try:
            connection = get_connection(username, password)
        except pyodbc.Error as error:
            if error.args and error.args[0] == LOGIN_FAILED:
                log.warning("login failed for %s", username)
                raise InvalidCredentialsError("Wrong username or password.")
            log.error("login error for %s: %s", username, error.args[0] if error.args else "")
            raise
        try:
            user = self.load_user(connection, username, password)
        except Exception:
            log.warning("login refused for %s", username)
            raise
        log.info("login ok for %s (%s)", username, user.role)
        return Session(user, connection)

    def load_user(self, connection: pyodbc.Connection, username: str, password: str) -> User:
        """Read the users row for this login. Close the connection if the user may not log in."""
        try:
            user = UserRepository(connection).get_by_username(username)
            if user is None:
                raise InvalidCredentialsError("Wrong username or password.")
            if not user.is_active:
                raise InactiveUserError("This account is disabled.")
            if not verify_password(password, user.password_hash):
                raise InvalidCredentialsError("Wrong username or password.")
        except Exception:
            connection.close()
            raise
        return user

    def logout(self, session: Session) -> None:
        log.info("logout for %s", session.user.username)
        try:
            session.connection.close()
        except pyodbc.Error:
            pass  # after a restore the server already dropped this connection

    def change_password(self, session: Session, old_password: str, new_password: str) -> None:
        """Changes both users.password_hash and the user's SQL Server login password."""
        user = session.user
        if not verify_password(old_password, user.password_hash):
            raise InvalidCredentialsError("The old password is wrong.")
        self.check_password(new_password)
        new_hash = hash_password(new_password)
        if Settings.is_client():
            with session.connection as db:
                login = db.execute("SELECT ORIGINAL_LOGIN()").fetchone()[0].replace("]", "]]")
                run_sql(db, f"ALTER LOGIN [{login}] WITH PASSWORD = '{sql_text(new_password)}' "
                            f"OLD_PASSWORD = '{sql_text(old_password)}'")
                db.execute("EXEC dbo.StoreSetPasswordHash ?", new_hash)
            user.password_hash = new_hash
            return
        admin = get_admin_connection()
        try:
            login = login_name(admin, user.username).replace("]", "]]")
            run_sql(admin, f"ALTER LOGIN [{login}] WITH PASSWORD = '{sql_text(new_password)}'")
            UserRepository(admin).set_password_hash(user.user_id, new_hash)
            admin.commit()
        except pyodbc.Error as error:
            admin.rollback()
            raise ValueError("SQL Server did not accept the new password.") from error
        finally:
            admin.close()
        user.password_hash = new_hash

    def is_admin(self, session: Session) -> bool:
        return session.user.role == "admin"

    def register(self, requesting_session: Session, user: User, sql_login_password: str) -> int:
        """Admin-only: creates both the `users` row and a matching SQL Server
        login added to admin_role or cashier_role (uses get_admin_connection()
        for the CREATE LOGIN step, since login creation needs server-level
        permission that admin_role itself need not carry)."""
        self.require_admin(requesting_session)
        if Settings.is_client():
            raise PermissionError("Use the authorized cashier form. Admin accounts require the server.")
        self.check_new_user(user, sql_login_password)
        repository = UserRepository(requesting_session.connection)
        if repository.get_by_username(user.username) is not None:
            raise DuplicateUsernameError(f"Username '{user.username}' is already taken.")
        user.password_hash = hash_password(sql_login_password)
        try:
            with closing(get_admin_connection()) as db, db:
                if not db.execute("SELECT 1 FROM dbo.users WITH (HOLDLOCK) WHERE user_id=? "
                                  "AND username=? AND role='admin' AND is_active=1",
                                  requesting_session.user.user_id, requesting_session.user.username).fetchone():
                    raise PermissionError("An active Admin must authorize registration.")
                user_id = self._create_account(db, user, sql_login_password)
        except Exception as error:
            requesting_session.connection.rollback()
            raise_friendly(error)
        user.user_id = user_id
        log.info("user %s (%s) created by %s", user.username, user.role, requesting_session.user.username)
        return user_id

    def list_users(self, session: Session) -> list[User]:
        self.require_admin(session)
        return UserRepository(session.connection).get_all()

    def set_user_active(self, requesting_session: Session, user_id: int, is_active: bool) -> None:
        """Admin-only: also disables the matching SQL Server login (ALTER LOGIN ... DISABLE)
        via get_admin_connection() so a deactivated user is locked out at the database level."""
        self.require_admin(requesting_session)
        if user_id == requesting_session.user.user_id and not is_active:
            raise ValueError("You cannot deactivate your own account.")
        repository = UserRepository(requesting_session.connection)
        target = repository.get_by_id(user_id)
        if target is None:
            raise ValueError("User not found.")
        action = "ENABLE" if is_active else "DISABLE"
        admin = get_admin_connection()
        try:
            UserRepository(admin).set_active(user_id, is_active)
            login = login_name(admin, target.username).replace("]", "]]")
            run_sql(admin, f"ALTER LOGIN [{login}] {action}")
            admin.commit()
            requesting_session.connection.commit()
        except Exception:
            admin.rollback()
            requesting_session.connection.rollback()
            raise
        finally:
            admin.close()

    def update_user(self, session: Session, user: User) -> None:
        """Admin-only: change full name, role, license number and counter number.

        The username cannot change because it is the SQL Server login name.
        A role change also moves the SQL Server login to the other database role.
        """
        self.require_admin(session)
        if Settings.is_client():
            raise PermissionError("Edit account roles and details on the server computer.")
        if user.role not in SQL_ROLES:
            raise ValueError("Role must be admin or cashier.")
        repository = UserRepository(session.connection)
        old = repository.get_by_id(user.user_id)
        if old is None:
            raise ValueError("User not found.")
        role_changed = old.role != user.role
        if role_changed:
            self.check_role_change(session, repository, old)
        try:
            with closing(get_admin_connection()) as db, db:
                UserRepository(db).update(user)
                if role_changed:
                    self.move_sql_role(db, old, user)
            session.connection.commit()
        except Exception as error:
            session.connection.rollback()
            raise_friendly(error)
        if user.user_id == session.user.user_id:
            session.user.full_name = user.full_name
            session.user.license_number = user.license_number
            session.user.counter_no = user.counter_no
        log.info("user %s updated by %s", old.username, session.user.username)

    def check_role_change(self, session: Session, repository: UserRepository, old: User) -> None:
        if old.user_id == session.user.user_id:
            raise ValueError("You cannot change your own role.")
        if old.role == "admin" and old.is_active and repository.count_active_admins() <= 1:
            raise ValueError("You cannot demote the last admin.")

    def move_sql_role(self, admin, old: User, user: User) -> None:
        """Take the login out of its old database role and put it in the new one."""
        old_role = SQL_ROLES[old.role]
        new_role = SQL_ROLES[user.role]
        run_sql(admin, f"ALTER ROLE {old_role} DROP MEMBER [{old.username}]")
        run_sql(admin, f"ALTER ROLE {new_role} ADD MEMBER [{old.username}]")

    def require_admin(self, session: Session) -> None:
        if not self.is_admin(session):
            raise PermissionError("Only an admin can do this.")

    def check_new_user(self, user: User, password: str) -> None:
        # The username goes into CREATE LOGIN as an identifier, so only safe characters are allowed.
        if not USERNAME_PATTERN.fullmatch(user.username):
            raise ValueError("Username must be 3-50 letters, digits or underscores.")
        if user.role not in SQL_ROLES:
            raise ValueError("Role must be admin or cashier.")
        self.check_password(password)

    def check_password(self, password: str) -> None:
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"Password must be at least {MIN_PASSWORD} characters.")

    def create_sql_login(self, user: User, password: str) -> None:
        """Create the SQL Server login and database user, and add it to the role."""
        admin = get_admin_connection()
        try:
            self._provision_login(admin, user, password)
            admin.commit()
        except Exception:
            admin.rollback()
            raise
        finally:
            admin.close()

    def _provision_login(self, db, user, password, login=None):
        role = SQL_ROLES[user.role]
        login = login or user.username
        run_sql(db, f"CREATE LOGIN [{login}] WITH PASSWORD = '{sql_text(password)}'")
        run_sql(db, f"CREATE USER [{user.username}] FOR LOGIN [{login}]")
        run_sql(db, f"ALTER ROLE {role} ADD MEMBER [{user.username}]")
