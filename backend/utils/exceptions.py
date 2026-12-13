class InsufficientStockError(Exception):
    """Raised when a sale requests more quantity than available across a medicine's batches."""


class DuplicateUsernameError(Exception):
    """Raised when creating a user with a username that already exists."""


class InvalidCredentialsError(Exception):
    """Raised when login fails due to a wrong username/password."""


class InactiveUserError(Exception):
    """Raised when a login is attempted for a deactivated user account."""


class DuplicateRecordError(Exception):
    """Raised when the database rejects a value that must be unique."""


class RecordInUseError(Exception):
    """Raised when a record cannot be saved or removed because other records point at it."""


class DatabaseUnavailableError(Exception):
    """Raised when the app cannot reach SQL Server."""
