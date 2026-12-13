from typing import Optional

from backend.database.base import BaseRepository
from backend.models.user import User

COLUMNS = (
    "user_id, username, password_hash, full_name, role, is_active, "
    "License_number AS license_number, Counter_No AS counter_no, created_at, updated_at"
)


def make_user(row) -> User:
    return User(
        user_id=row.user_id,
        username=row.username,
        password_hash=row.password_hash,
        full_name=row.full_name,
        role=row.role,
        is_active=bool(row.is_active),
        license_number=row.license_number,
        counter_no=row.counter_no,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class UserRepository(BaseRepository):
    """Repositories never commit. The service commits or rolls back."""

    def get_by_username(self, username: str) -> Optional[User]:
        sql = f"SELECT {COLUMNS} FROM users WHERE username = ?"
        cursor = self._execute(sql, (username,))
        row = cursor.fetchone()
        if row is None:
            return None
        return make_user(row)

    def get_by_id(self, user_id: int) -> Optional[User]:
        sql = f"SELECT {COLUMNS} FROM users WHERE user_id = ?"
        cursor = self._execute(sql, (user_id,))
        row = cursor.fetchone()
        if row is None:
            return None
        return make_user(row)

    def get_all(self) -> list[User]:
        sql = f"SELECT {COLUMNS} FROM users ORDER BY username"
        cursor = self._execute(sql)
        rows = cursor.fetchall()
        users = []
        for row in rows:
            users.append(make_user(row))
        return users

    def create(self, user: User) -> int:
        sql = (
            "INSERT INTO users (username, password_hash, full_name, role, is_active, License_number, Counter_No) "
            "OUTPUT INSERTED.user_id "
            "VALUES (?, ?, ?, ?, ?, ?, ?)"
        )
        params = (
            user.username,
            user.password_hash,
            user.full_name,
            user.role,
            user.is_active,
            user.license_number,
            user.counter_no,
        )
        cursor = self._execute(sql, params)
        row = cursor.fetchone()
        return int(row.user_id)

    def set_active(self, user_id: int, is_active: bool) -> None:
        sql = "UPDATE users SET is_active = ?, updated_at = SYSUTCDATETIME() WHERE user_id = ?"
        self._execute(sql, (is_active, user_id))

    def set_password_hash(self, user_id: int, password_hash: str) -> None:
        sql = "UPDATE users SET password_hash = ?, updated_at = SYSUTCDATETIME() WHERE user_id = ?"
        self._execute(sql, (password_hash, user_id))

    def update(self, user: User) -> None:
        """Change the editable details. The username is the login name, so it is never changed."""
        sql = (
            "UPDATE users SET full_name = ?, role = ?, License_number = ?, Counter_No = ?, "
            "updated_at = SYSUTCDATETIME() WHERE user_id = ?"
        )
        params = (user.full_name, user.role, user.license_number, user.counter_no, user.user_id)
        self._execute(sql, params)

    def count_active_admins(self) -> int:
        sql = "SELECT COUNT(*) AS total FROM users WHERE role = 'admin' AND is_active = 1"
        cursor = self._execute(sql)
        row = cursor.fetchone()
        return int(row.total)

    def has_admin(self, *, lock=False) -> bool:
        # The first-account transaction holds the table lock through SQL login creation.
        hint = " WITH (TABLOCKX, HOLDLOCK)" if lock else ""
        return self._execute(f"SELECT TOP 1 1 FROM dbo.users{hint} WHERE role = 'admin'").fetchone() is not None

    def count_users(self) -> int:
        cursor = self._execute("SELECT COUNT(*) AS total FROM users")
        row = cursor.fetchone()
        return int(row.total)

    def delete(self, user_id: int) -> None:
        self._execute("DELETE FROM users WHERE user_id = ?", (user_id,))
