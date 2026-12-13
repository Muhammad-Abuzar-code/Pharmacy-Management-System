import logging
from typing import Optional

import pyodbc

from backend.models.supplier import Supplier
from backend.repositories.supplier_repository import SupplierRepository
from backend.utils.db_errors import raise_friendly
from backend.utils.validators import required_text, valid_id, valid_phone

log = logging.getLogger(__name__)

# Limits mirror the column sizes in database/sql/02_create_tables.sql.
NAME_MAX = 150
COMPANY_MAX = 150
CONTACT_PERSON_MAX = 100


class SupplierService:
    """Validation and business rules for suppliers; storage is delegated to the repository."""

    def __init__(self, connection: pyodbc.Connection, supplier_repository: Optional[SupplierRepository] = None):
        self.connection = connection
        self.supplier_repository = supplier_repository or SupplierRepository(connection)

    def list_suppliers(self) -> list[Supplier]:
        return self.supplier_repository.get_all()

    def add_supplier(self, supplier: Supplier) -> int:
        self._clean_and_validate(supplier)
        self._ensure_name_available(supplier.name)
        supplier_id = self.save(lambda: self.supplier_repository.create(supplier))
        supplier.supplier_id = supplier_id
        log.info("Supplier %s added: %s", supplier_id, supplier.name)
        return supplier_id

    def update_supplier(self, supplier: Supplier) -> None:
        self._require_valid_id(supplier.supplier_id)
        self._clean_and_validate(supplier)
        self._require_existing(supplier.supplier_id)
        self._ensure_name_available(supplier.name, ignore_id=supplier.supplier_id)
        self.save(lambda: self.supplier_repository.update(supplier))
        log.info("Supplier %s updated", supplier.supplier_id)

    def delete_supplier(self, supplier_id: int) -> None:
        """Deactivates the supplier; its purchase history is kept."""
        self._require_valid_id(supplier_id)
        self._require_existing(supplier_id)
        self.save(lambda: self.supplier_repository.delete(supplier_id))
        log.info("Supplier %s deactivated", supplier_id)

    def save(self, action):
        """Run one repository call, then commit. Roll back if it fails."""
        try:
            result = action()
            self.connection.commit()
        except Exception as error:
            self.connection.rollback()
            raise_friendly(error)
        return result

    # -- helpers ---------------------------------------------------------

    @staticmethod
    def _require_valid_id(supplier_id: Optional[int]) -> None:
        valid_id(supplier_id, "supplier ID")

    def _require_existing(self, supplier_id: int) -> None:
        if self.supplier_repository.get_by_id(supplier_id) is None:
            raise ValueError("Supplier not found.")

    def _ensure_name_available(self, name: str, ignore_id: Optional[int] = None) -> None:
        wanted = name.casefold()
        for existing in self.supplier_repository.get_all():
            if existing.supplier_id != ignore_id and existing.name.casefold() == wanted:
                raise ValueError(f"A supplier named '{existing.name}' already exists.")

    @staticmethod
    def _clean(value: Optional[str]) -> Optional[str]:
        """Trims text; blank optional fields become None so they are stored as NULL."""
        if value is None:
            return None
        value = value.strip()
        return value or None

    def _clean_and_validate(self, supplier: Supplier) -> None:
        supplier.name = (supplier.name or "").strip()
        supplier.phone = self._clean(supplier.phone)
        supplier.address = self._clean(supplier.address)
        supplier.company = self._clean(supplier.company)
        supplier.contact_person = self._clean(supplier.contact_person)

        supplier.name = required_text(supplier.name, "Supplier name", NAME_MAX)
        if supplier.company:
            supplier.company = required_text(supplier.company, "Company", COMPANY_MAX)
        if supplier.contact_person:
            supplier.contact_person = required_text(supplier.contact_person, "Contact person", CONTACT_PERSON_MAX)
        if supplier.phone:
            supplier.phone = valid_phone(supplier.phone)