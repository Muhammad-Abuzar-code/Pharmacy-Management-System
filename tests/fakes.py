class FakeConnection:
    """Stands in for a pyodbc connection and counts commits and rollbacks."""

    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def close(self):
        self.closed = True

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.rowcount = 0

    def execute(self, sql, params=()):
        self.connection.calls.append((sql, params))
        # Each execute takes the next prepared answer; with none left, nothing changed.
        if self.connection.answers:
            answer = self.connection.answers.pop(0)
        else:
            answer = (0, None)
        self.rowcount, self.connection.row = answer
        return self

    def fetchone(self):
        return self.connection.row

    def fetchall(self):
        return self.connection.rows


class FakeSqlConnection(FakeConnection):
    """A connection that records SQL and gives prepared answers: answers = [(rowcount, fetchone_row), ...]."""

    def __init__(self, answers=None, rows=None):
        super().__init__()
        self.calls = []
        self.answers = answers or []
        self.rows = rows or []
        self.row = None

    def cursor(self):
        return FakeCursor(self)

    def execute(self, sql, *params):
        return self.cursor().execute(sql, params)

    def __enter__(self):
        return self

    def __exit__(self, kind, error, trace):
        if error is None:
            self.commit()
        else:
            self.rollback()


class FakeSession:
    """Looks like auth_service.Session: a user with a role plus a connection."""

    def __init__(self, role="admin", connection=None):
        self.user = type("User", (), {"user_id": 1, "role": role, "username": "tester"})()
        self.connection = connection or FakeConnection()
