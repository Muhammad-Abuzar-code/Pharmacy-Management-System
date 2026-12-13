import pyodbc
import pytest

from backend.models.supplier import Supplier
from backend.services.supplier_service import SupplierService
from backend.utils.exceptions import DuplicateRecordError
from tests.fakes import FakeConnection


class FakeSuppliers:
    def __init__(self, suppliers=None, error=None):
        self.suppliers = suppliers or []
        self.error = error
        self.created = []
        self.updated = []
        self.deleted = []

    def get_all(self):
        return self.suppliers

    def get_by_id(self, supplier_id):
        for supplier in self.suppliers:
            if supplier.supplier_id == supplier_id:
                return supplier
        return None

    def create(self, supplier):
        if self.error:
            raise self.error
        self.created.append(supplier)
        return 7

    def update(self, supplier):
        if self.error:
            raise self.error
        self.updated.append(supplier)

    def delete(self, supplier_id):
        self.deleted.append(supplier_id)


def make_service(suppliers=None, error=None):
    connection = FakeConnection()
    repo = FakeSuppliers(suppliers, error)
    return SupplierService(connection, repo), connection, repo


def test_add_supplier_commits_and_cleans_text():
    service, connection, repo = make_service()
    supplier = Supplier(name="  Acme  ", phone="  ")
    supplier_id = service.add_supplier(supplier)
    assert supplier_id == 7
    assert supplier.supplier_id == 7
    assert repo.created[0].name == "Acme"
    assert repo.created[0].phone is None
    assert (connection.commits, connection.rollbacks) == (1, 0)


@pytest.mark.parametrize("supplier, message", [
    (Supplier(name="   "), "name is required"),
    (Supplier(name="x" * 151), "cannot exceed"),
    (Supplier(name="A", company="c" * 151), "Company cannot exceed"),
    (Supplier(name="A", contact_person="p" * 101), "Contact person cannot exceed"),
    (Supplier(name="A", phone="12"), "between 7 and 20 digits"),
    (Supplier(name="A", phone="abc1234567"), "can only have digits"),
])
def test_add_supplier_rejects_bad_input(supplier, message):
    service, connection, repo = make_service()
    with pytest.raises(ValueError, match=message):
        service.add_supplier(supplier)
    assert repo.created == []
    assert (connection.commits, connection.rollbacks) == (0, 0)


def test_add_supplier_rejects_duplicate_name_ignoring_case():
    service, connection, repo = make_service([Supplier(name="Acme", supplier_id=1)])
    with pytest.raises(ValueError, match="already exists"):
        service.add_supplier(Supplier(name="ACME"))
    assert connection.commits == 0


def test_update_supplier_happy_path_and_own_name_allowed():
    service, connection, repo = make_service([Supplier(name="Acme", supplier_id=1)])
    service.update_supplier(Supplier(name="Acme", phone="0300 1234567", supplier_id=1))
    assert len(repo.updated) == 1
    assert connection.commits == 1


def test_update_supplier_requires_valid_and_existing_id():
    service, connection, repo = make_service()
    with pytest.raises(ValueError, match="valid supplier ID"):
        service.update_supplier(Supplier(name="A"))
    with pytest.raises(ValueError, match="not found"):
        service.update_supplier(Supplier(name="A", supplier_id=5))
    assert connection.commits == 0


def test_delete_supplier_commits():
    service, connection, repo = make_service([Supplier(name="Acme", supplier_id=1)])
    service.delete_supplier(1)
    assert repo.deleted == [1]
    assert connection.commits == 1


def test_delete_supplier_requires_existing():
    service, connection, repo = make_service()
    with pytest.raises(ValueError, match="not found"):
        service.delete_supplier(3)
    assert repo.deleted == []


def test_failed_save_rolls_back():
    service, connection, repo = make_service(error=RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        service.add_supplier(Supplier(name="A"))
    assert (connection.commits, connection.rollbacks) == (0, 1)


def test_database_duplicate_becomes_friendly_error():
    error = pyodbc.IntegrityError("23000", "Violation of UNIQUE KEY constraint (2627)")
    service, connection, repo = make_service(error=error)
    with pytest.raises(DuplicateRecordError):
        service.add_supplier(Supplier(name="A"))
    assert connection.rollbacks == 1
