from contextlib import closing

import pyodbc

from backend.config.settings import Settings
from backend.utils.exceptions import InvalidCredentialsError


def require_local_server(db):
    """Only a local Windows connection may initialize or administer the store."""
    if Settings.is_client():
        raise PermissionError("Account administration requires the server computer.")
    local = db.execute(
        "SELECT CASE WHEN CONNECTIONPROPERTY('physical_net_transport') = 'Shared memory' "
        "AND CONNECTIONPROPERTY('auth_scheme') IN ('NTLM','KERBEROS') THEN 1 ELSE 0 END"
    ).fetchone()[0]
    if local != 1:
        raise PermissionError("Use a local SQL Server shared-memory connection or configure APP_MODE=client.")


def client_connection():
    """The client Windows identity only needs permission to execute StoreLogin."""
    return pyodbc.connect(
        f"DRIVER={Settings.DB_DRIVER};SERVER={Settings.DB_SERVER};DATABASE={Settings.DB_NAME};"
        "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=no;", timeout=5)


def client_login(username):
    with closing(client_connection()) as db:
        row = db.execute("EXEC dbo.StoreLogin ?", username).fetchone()
        if not row or not row[0]:
            raise InvalidCredentialsError("No matching store login.")
        return row[0]


def login_name(db, username: str) -> str:
    """Resolve the store user by its SQL Server identity, never by a conflicting login name."""
    cursor = db.cursor()
    cursor.execute(
        "SELECT s.name FROM sys.database_principals d JOIN sys.server_principals s ON s.sid = d.sid "
        "WHERE d.name = ? AND d.type = 'S' AND d.principal_id > 4 AND s.type = 'S' "
        "AND (s.name = d.name OR s.name LIKE 'Store$%')", (username,))
    row = cursor.fetchone()
    if not row:
        raise InvalidCredentialsError("No matching store login.")
    return row[0]


def get_connection(username: str, password: str) -> pyodbc.Connection:
    """Open a connection authenticated as the given user's own SQL Server login.

    Role enforcement (admin vs cashier) is done at the database level: each
    app user maps 1:1 to a SQL Server login that is a member of a role
    (admin_role / cashier_role) with GRANT/DENY set on the relevant tables
    and stored procedures (see database/sql/06_roles_and_permissions.sql).
    A cashier's connection is therefore physically unable to touch
    admin-only objects, regardless of what the Tkinter UI allows.
    """
    if Settings.is_client():
        username = client_login(username)
        security = "Encrypt=yes;TrustServerCertificate=no;"
    else:
        with closing(get_admin_connection()) as db:
            username = login_name(db, username)
        security = ""
    conn_str = (
        f"DRIVER={Settings.DB_DRIVER};"
        f"SERVER={Settings.DB_SERVER};"
        f"DATABASE={Settings.DB_NAME};"
        f"{security}"
        "UID={" + username.replace("}", "}}") + "};"
        "PWD={" + password.replace("}", "}}") + "};"
    )
    return pyodbc.connect(conn_str, timeout=3)


def get_admin_connection() -> pyodbc.Connection:
    """Open a privileged connection for schema setup and user/login provisioning only.

    Never used for ordinary application queries — those must go through a
    per-user connection from get_connection() so role permissions apply.
    """
    conn_str = (
        f"DRIVER={Settings.DB_DRIVER};"
        f"SERVER={Settings.DB_SERVER};"
        f"DATABASE={Settings.DB_NAME};"
        "Trusted_Connection=yes;"
    )
    db = pyodbc.connect(conn_str, timeout=3)
    try:
        require_local_server(db)
        return db
    except Exception:
        db.close()
        raise
