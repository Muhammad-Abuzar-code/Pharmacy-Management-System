import pyodbc
import pytest

from backend.services.customer_service import CustomerService
from backend.utils.db_errors import convert_db_error
from backend.utils.exceptions import DatabaseUnavailableError, DuplicateRecordError, RecordInUseError
from fakes import FakeConnection


def duplicate_error(number, name):
    text = (f"[23000] [Microsoft][ODBC Driver 17 for SQL Server][SQL Server]Violation of UNIQUE KEY "
            f"constraint '{name}'. Cannot insert duplicate key. ({number}) (SQLExecDirectW)")
    return pyodbc.IntegrityError("23000", text)


def test_duplicate_invoice_has_specific_message():
    friendly = convert_db_error(duplicate_error(2627, "UQ_purchases_supplier_invoice"))
    assert isinstance(friendly, DuplicateRecordError)
    assert "invoice number" in str(friendly)


def test_unique_index_number_2601_is_duplicate_too():
    friendly = convert_db_error(duplicate_error(2601, "UQ_users_username"))
    assert isinstance(friendly, DuplicateRecordError)
    assert "username" in str(friendly)


def test_unknown_constraint_gets_default_duplicate_message():
    friendly = convert_db_error(duplicate_error(2627, "UQ_something_new"))
    assert isinstance(friendly, DuplicateRecordError)
    assert str(friendly) == "This record already exists."


def test_foreign_key_violation_is_record_in_use():
    error = pyodbc.IntegrityError("23000", "[23000] conflicted with the FOREIGN KEY constraint (547) (SQLExecDirectW)")
    assert isinstance(convert_db_error(error), RecordInUseError)


def test_connection_state_is_database_unavailable():
    error = pyodbc.OperationalError("08001", "[08001] Cannot open server (53) (SQLDriverConnect)")
    assert isinstance(convert_db_error(error), DatabaseUnavailableError)


def test_other_errors_are_returned_unchanged():
    error = pyodbc.ProgrammingError("42000", "[42000] Syntax error (102) (SQLExecDirectW)")
    assert convert_db_error(error) is error
    plain = ValueError("x")
    assert convert_db_error(plain) is plain


def test_service_save_rolls_back_and_raises_friendly_error():
    connection = FakeConnection()
    service = CustomerService(connection, customer_repository=object())

    def fail():
        raise duplicate_error(2627, "UQ_users_username")

    with pytest.raises(DuplicateRecordError):
        service.save(fail)
    assert connection.rollbacks == 1
    assert connection.commits == 0


def test_service_save_keeps_other_errors():
    connection = FakeConnection()
    service = CustomerService(connection, customer_repository=object())

    def fail():
        raise ValueError("bad")

    with pytest.raises(ValueError):
        service.save(fail)
    assert connection.rollbacks == 1


def test_key_value_in_brackets_does_not_hide_the_error_number():
    text = ("[23000] [SQL Server]Violation of UNIQUE KEY constraint 'UQ_users_username'. "
            "The duplicate key value is (1234). (2627) (SQLExecDirectW)")
    friendly = convert_db_error(pyodbc.IntegrityError("23000", text))
    assert isinstance(friendly, DuplicateRecordError)


def test_two_errors_in_one_message_still_find_the_real_one():
    # What SQL Server really sends for a blocked DELETE: the 547 error, then "statement terminated" (3621).
    text = ("[23000] [Microsoft][ODBC Driver 17 for SQL Server][SQL Server]The DELETE statement conflicted with the "
            "REFERENCE constraint \"FK_purchases_supplier\". (547) (SQLExecDirectW); [23000] [Microsoft][ODBC Driver 17 "
            "for SQL Server][SQL Server]The statement has been terminated. (3621)")
    assert isinstance(convert_db_error(pyodbc.IntegrityError("23000", text)), RecordInUseError)


def test_two_errors_for_a_duplicate_invoice_give_the_specific_message():
    text = ("[23000] [SQL Server]Violation of UNIQUE KEY constraint 'UQ_purchases_supplier_invoice'. Cannot insert "
            "duplicate key in object 'dbo.purchases'. The duplicate key value is (1, INV-1). (2627) (SQLExecDirectW); "
            "[23000] [SQL Server]The statement has been terminated. (3621)")
    friendly = convert_db_error(pyodbc.IntegrityError("23000", text))
    assert isinstance(friendly, DuplicateRecordError)
    assert "invoice number" in str(friendly)


def test_key_value_547_in_brackets_is_not_taken_for_a_foreign_key_error():
    text = ("[42000] [SQL Server]Something failed for the key (547). (8152) (SQLExecDirectW); "
            "[42000] [SQL Server]The statement has been terminated. (3621)")
    error = pyodbc.ProgrammingError("42000", text)
    assert convert_db_error(error) is error
