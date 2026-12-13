import pyodbc


class BaseRepository:
    """Shared connection-handling behavior for table-specific repositories.

    Each instance is bound to a single pyodbc connection, opened as the
    logged-in user's own SQL Server login (see backend.services.auth_service
    and backend.database.connection.get_connection). This is what makes
    per-role GRANT/DENY actually take effect: a cashier's repository queries
    run under the cashier's SQL login, not a shared app-wide account.
    """

    def __init__(self, connection: pyodbc.Connection):
        self.connection = connection

    def _execute(self, query: str, params: tuple = ()) -> pyodbc.Cursor:
        cursor = self.connection.cursor()
        cursor.execute(query, params)
        return cursor
