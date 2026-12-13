import re

import pyodbc

from backend.utils.exceptions import DatabaseUnavailableError, DuplicateRecordError, RecordInUseError

DUPLICATE_NUMBERS = (2627, 2601)
IN_USE_NUMBER = 547
CONNECTION_STATE_PREFIX = "08"

DUPLICATE_MESSAGES = {
    "UQ_purchases_supplier_invoice": "This supplier invoice number was already entered.",
    "UQ_users_username": "That username is already taken.",
    "UQ_inventory_batches_purchase_item": "Stock for this purchase item was already added.",
    "UQ_purchase_items_item_medicine": "This medicine is already on the purchase.",
}
DUPLICATE_DEFAULT = "This record already exists."
IN_USE_DEFAULT = "This record is linked to other records, so the change is not allowed."
UNAVAILABLE_MESSAGE = "Cannot reach the database. Check that SQL Server is running."


def error_text(error: Exception) -> str:
    """All the text pyodbc gave us (state code and message)."""
    parts = []
    for item in error.args:
        parts.append(str(item))
    return " ".join(parts)


def error_numbers(text: str) -> list[int]:
    """Every SQL Server error number in the text, e.g. 547 and 3621 for a failed DELETE.

    SQL Server often reports two errors at once (the real one, then "The statement has been terminated").
    A number counts when it is followed by the driver call, like '(547) (SQLExecDirectW)', or when it ends
    the text. Brackets that hold a key value, such as "(1234)", are ignored.
    """
    numbers = []
    for found in re.findall(r"\((\d{3,5})\) \(SQL\w+\)", text):
        numbers.append(int(found))
    last = re.findall(r"\((\d{3,5})\)", text)
    if last:
        numbers.append(int(last[-1]))
    return numbers


def sql_state(error: Exception) -> str:
    if error.args:
        return str(error.args[0])
    return ""


def duplicate_message(text: str) -> str:
    for name, message in DUPLICATE_MESSAGES.items():
        if name in text:
            return message
    return DUPLICATE_DEFAULT


def convert_db_error(error: Exception) -> Exception:
    """Return a friendly exception for a known database error, else the original error."""
    if not isinstance(error, pyodbc.Error):
        return error
    text = error_text(error)
    numbers = error_numbers(text)
    for number in numbers:
        if number in DUPLICATE_NUMBERS:
            return DuplicateRecordError(duplicate_message(text))
        if number == IN_USE_NUMBER:
            return RecordInUseError(IN_USE_DEFAULT)
    if sql_state(error).startswith(CONNECTION_STATE_PREFIX):
        return DatabaseUnavailableError(UNAVAILABLE_MESSAGE)
    return error


def raise_friendly(error: Exception) -> None:
    """Raise the friendly version of a database error. Call it inside an except block."""
    friendly = convert_db_error(error)
    if friendly is error:
        raise error
    raise friendly from error
