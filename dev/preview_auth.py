"""Local accounts for the preview. Store data still lives only in memory."""
import sqlite3
from contextlib import closing

from backend.config.paths import app_data_dir
from backend.config.settings import Settings
from backend.models.user import User
from backend.services.auth_service import AuthService, Session, hash_password, verify_password
from backend.utils.exceptions import DuplicateUsernameError, InactiveUserError, InvalidCredentialsError


class PreviewAuth(AuthService):
    def __init__(self, path=None):
        self.path = path or app_data_dir() / "preview_accounts.db"
        with closing(self.connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY, username TEXT UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL, full_name TEXT, role TEXT NOT NULL,
                is_active INTEGER DEFAULT 1, license_number TEXT, counter_no INTEGER)""")

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def needs_setup(self):
        with closing(self.connect()) as db:
            return db.execute("SELECT 1 FROM users WHERE role='admin' LIMIT 1").fetchone() is None

    def create_first_account(self, user, password):
        if Settings.is_client() or user.role != "admin":
            raise PermissionError("Only Admin setup is available on the server.")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM users WHERE role='admin' LIMIT 1").fetchone():
                raise ValueError("An Admin already exists. Please sign in.")
            return self._insert(db, user, password)

    def _insert(self, db, user, password):
        self.check_new_user(user, password)
        try:
            return db.execute("INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
                              (user.username, hash_password(password), user.full_name, user.role)).lastrowid
        except sqlite3.IntegrityError:
            raise DuplicateUsernameError

    def login(self, username, password):
        db = self.connect()
        try:
            row = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            if not row or not verify_password(password, row["password_hash"]):
                raise InvalidCredentialsError
            if not row["is_active"]:
                raise InactiveUserError
            return Session(User(**row), db)
        except Exception:
            db.close()
            raise

    def list_users(self, session):
        self.require_admin(session)
        return [User(**row) for row in session.connection.execute("SELECT * FROM users ORDER BY username")]

    def register(self, session, user, password):
        self.require_admin(session)
        with session.connection as db:
            return self._insert(db, user, password)

    def change_password(self, session, old_password, new_password):
        if not verify_password(old_password, session.user.password_hash):
            raise InvalidCredentialsError
        self.check_password(new_password)
        digest = hash_password(new_password)
        with session.connection as db:
            db.execute("UPDATE users SET password_hash=? WHERE user_id=?", (digest, session.user.user_id))
        session.user.password_hash = digest

    def set_user_active(self, session, user_id, is_active):
        self.require_admin(session)
        if user_id == session.user.user_id and not is_active:
            raise ValueError("You cannot deactivate your own account.")
        with session.connection as db:
            db.execute("UPDATE users SET is_active=? WHERE user_id=?", (is_active, user_id))

    def update_user(self, session, user):
        self.require_admin(session)
        if user.user_id == session.user.user_id and user.role != session.user.role:
            raise ValueError("You cannot change your own role.")
        with session.connection as db:
            db.execute("UPDATE users SET full_name=?, role=?, license_number=?, counter_no=? WHERE user_id=?",
                       (user.full_name, user.role, user.license_number, user.counter_no, user.user_id))
