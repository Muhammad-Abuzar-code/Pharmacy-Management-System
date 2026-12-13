from decimal import Decimal
from typing import Optional

import pyodbc

from backend.models.medicine import Medicine
from backend.repositories.medicine_repository import MedicineRepository
from backend.utils.db_errors import raise_friendly
from backend.utils.validators import positive_int, required_text


def check_medicine(medicine: Medicine) -> None:
    """Raise ValueError if a field is not allowed. The database CHECKs enforce the same rules."""
    medicine.name = required_text(medicine.name, "Medicine name", 150)
    positive_int(medicine.units_per_strip, "Units per strip")
    positive_int(medicine.strips_per_box, "Strips per box")
    prices = [
        medicine.selling_price_per_unit,
        medicine.selling_price_per_strip,
        medicine.selling_price_per_box,
    ]
    for price in prices:
        if price < Decimal("0"):
            raise ValueError("Prices cannot be negative.")
    if medicine.tax_percent < Decimal("0") or medicine.tax_percent > Decimal("100"):
        raise ValueError("Tax percent must be between 0 and 100.")
    if medicine.minimum_stock < 0:
        raise ValueError("Minimum stock cannot be negative.")


class MedicineService:
    def __init__(self, connection: pyodbc.Connection, medicine_repository: Optional[MedicineRepository] = None):
        self.connection = connection
        self.medicine_repository = medicine_repository or MedicineRepository(connection)

    def list_medicines(self) -> list[Medicine]:
        return self.medicine_repository.get_all()

    def get_medicine(self, medicine_id: int) -> Optional[Medicine]:
        return self.medicine_repository.get_by_id(medicine_id)

    def search(self, name: str) -> list[Medicine]:
        text = name.strip()
        if text == "":
            return self.medicine_repository.get_all()
        return self.medicine_repository.search_by_name(text)

    def list_by_category(self, category_id: int) -> list[Medicine]:
        if category_id is None or category_id <= 0:
            raise ValueError("A valid category id is required.")
        return self.medicine_repository.get_by_category(category_id)

    def list_inactive(self) -> list[Medicine]:
        return self.medicine_repository.get_inactive()

    def reactivate_medicine(self, medicine_id: int) -> None:
        if medicine_id is None or medicine_id <= 0:
            raise ValueError("A valid medicine id is required.")
        changed = self.save(lambda: self.medicine_repository.reactivate(medicine_id))
        if changed == 0:
            raise ValueError("This medicine is not inactive.")

    def add_medicine(self, medicine: Medicine) -> int:
        check_medicine(medicine)
        medicine.name = medicine.name.strip()
        medicine_id = self.save(lambda: self.medicine_repository.create(medicine))
        medicine.medicine_id = medicine_id
        return medicine_id

    def update_medicine(self, medicine: Medicine) -> None:
        if medicine.medicine_id is None:
            raise ValueError("Medicine id is required to update.")
        check_medicine(medicine)
        medicine.name = medicine.name.strip()
        self.save(lambda: self.medicine_repository.update(medicine))

    def delete_medicine(self, medicine_id: int) -> None:
        self.save(lambda: self.medicine_repository.delete(medicine_id))

    def save(self, action):
        """Run one repository call, then commit. Roll back if it fails."""
        try:
            result = action()
            self.connection.commit()
        except Exception as error:
            self.connection.rollback()
            raise_friendly(error)
        return result
