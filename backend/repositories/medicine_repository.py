from typing import Optional

from backend.database.base import BaseRepository
from backend.models.medicine import Medicine

COLUMNS = (
    "medicine_id, category_id, name, manufacturer, units_per_strip, strips_per_box, "
    "selling_price_per_unit, selling_price_per_strip, selling_price_per_box, "
    "tax_percent, minimum_stock, prescription_required, is_active, created_at, updated_at"
)


def make_medicine(row) -> Medicine:
    return Medicine(
        medicine_id=row.medicine_id,
        category_id=row.category_id,
        name=row.name,
        manufacturer=row.manufacturer,
        units_per_strip=row.units_per_strip,
        strips_per_box=row.strips_per_box,
        selling_price_per_unit=row.selling_price_per_unit,
        selling_price_per_strip=row.selling_price_per_strip,
        selling_price_per_box=row.selling_price_per_box,
        tax_percent=row.tax_percent,
        minimum_stock=row.minimum_stock,
        prescription_required=bool(row.prescription_required),
        is_active=bool(row.is_active),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class MedicineRepository(BaseRepository):
    """Repositories never commit. The service commits or rolls back."""

    def get_all(self) -> list[Medicine]:
        """Active medicines only. Deleted medicines are hidden (see delete)."""
        sql = f"SELECT {COLUMNS} FROM medicines WHERE is_active = 1 ORDER BY name"
        cursor = self._execute(sql)
        rows = cursor.fetchall()
        medicines = []
        for row in rows:
            medicines.append(make_medicine(row))
        return medicines

    def get_by_category(self, category_id: int) -> list[Medicine]:
        """Active medicines of one category."""
        sql = f"SELECT {COLUMNS} FROM medicines WHERE is_active = 1 AND category_id = ? ORDER BY name"
        cursor = self._execute(sql, (category_id,))
        rows = cursor.fetchall()
        medicines = []
        for row in rows:
            medicines.append(make_medicine(row))
        return medicines

    def get_inactive(self) -> list[Medicine]:
        """Medicines that were deleted (soft delete), so they can be reactivated."""
        sql = f"SELECT {COLUMNS} FROM medicines WHERE is_active = 0 ORDER BY name"
        cursor = self._execute(sql)
        rows = cursor.fetchall()
        medicines = []
        for row in rows:
            medicines.append(make_medicine(row))
        return medicines

    def get_by_id(self, medicine_id: int) -> Optional[Medicine]:
        sql = f"SELECT {COLUMNS} FROM medicines WHERE medicine_id = ?"
        cursor = self._execute(sql, (medicine_id,))
        row = cursor.fetchone()
        if row is None:
            return None
        return make_medicine(row)

    def search_by_name(self, name: str) -> list[Medicine]:
        sql = f"SELECT {COLUMNS} FROM medicines WHERE is_active = 1 AND name LIKE ? ORDER BY name"
        cursor = self._execute(sql, (f"%{name}%",))
        rows = cursor.fetchall()
        medicines = []
        for row in rows:
            medicines.append(make_medicine(row))
        return medicines

    def create(self, medicine: Medicine) -> int:
        sql = (
            "INSERT INTO medicines (category_id, name, manufacturer, units_per_strip, strips_per_box, "
            "selling_price_per_unit, selling_price_per_strip, selling_price_per_box, "
            "tax_percent, minimum_stock, prescription_required, is_active) "
            "OUTPUT INSERTED.medicine_id "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        )
        params = (
            medicine.category_id,
            medicine.name,
            medicine.manufacturer,
            medicine.units_per_strip,
            medicine.strips_per_box,
            medicine.selling_price_per_unit,
            medicine.selling_price_per_strip,
            medicine.selling_price_per_box,
            medicine.tax_percent,
            medicine.minimum_stock,
            medicine.prescription_required,
            medicine.is_active,
        )
        cursor = self._execute(sql, params)
        row = cursor.fetchone()
        return int(row.medicine_id)

    def update(self, medicine: Medicine) -> None:
        sql = (
            "UPDATE medicines SET category_id = ?, name = ?, manufacturer = ?, units_per_strip = ?, "
            "strips_per_box = ?, selling_price_per_unit = ?, selling_price_per_strip = ?, "
            "selling_price_per_box = ?, tax_percent = ?, minimum_stock = ?, "
            "prescription_required = ?, is_active = ?, updated_at = SYSUTCDATETIME() "
            "WHERE medicine_id = ?"
        )
        params = (
            medicine.category_id,
            medicine.name,
            medicine.manufacturer,
            medicine.units_per_strip,
            medicine.strips_per_box,
            medicine.selling_price_per_unit,
            medicine.selling_price_per_strip,
            medicine.selling_price_per_box,
            medicine.tax_percent,
            medicine.minimum_stock,
            medicine.prescription_required,
            medicine.is_active,
            medicine.medicine_id,
        )
        self._execute(sql, params)

    def delete(self, medicine_id: int) -> None:
        """Soft delete. Purchase and sale history points at the medicine, so the row must stay."""
        sql = "UPDATE medicines SET is_active = 0, updated_at = SYSUTCDATETIME() WHERE medicine_id = ?"
        self._execute(sql, (medicine_id,))

    def reactivate(self, medicine_id: int) -> int:
        """Undo a soft delete. Returns the number of rows changed (0 if the medicine is not inactive)."""
        sql = (
            "UPDATE medicines SET is_active = 1, updated_at = SYSUTCDATETIME() "
            "WHERE medicine_id = ? AND is_active = 0"
        )
        cursor = self._execute(sql, (medicine_id,))
        return cursor.rowcount
