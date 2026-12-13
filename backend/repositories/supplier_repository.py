from typing import Optional

from backend.database.base import BaseRepository
from backend.models.supplier import Supplier


class SupplierRepository(BaseRepository):
    """Data access for the `suppliers` table.

    Suppliers are referenced by `purchases` (FK), so `delete` is a soft delete
    (is_active = 0). A hard DELETE would fail for any supplier with purchase
    history, and would destroy that history if it did not. All read methods
    return active suppliers only. Repositories never commit; the service does.
    """

    _COLUMNS = "supplier_id, name, phone, address, company, contact_person"

    @staticmethod
    def _to_model(row) -> Supplier:
        return Supplier(
            supplier_id=row.supplier_id,
            name=row.name,
            phone=row.phone,
            address=row.address,
            company=row.company,
            contact_person=row.contact_person,
        )

    def get_all(self) -> list[Supplier]:
        query = f"""
            SELECT {self._COLUMNS}
            FROM suppliers
            WHERE is_active = 1
            ORDER BY name ASC
        """
        rows = self._execute(query).fetchall()
        return [self._to_model(row) for row in rows]

    def get_by_id(self, supplier_id: int) -> Optional[Supplier]:
        query = f"""
            SELECT {self._COLUMNS}
            FROM suppliers
            WHERE supplier_id = ? AND is_active = 1
        """
        row = self._execute(query, (supplier_id,)).fetchone()
        return self._to_model(row) if row else None

    def create(self, supplier: Supplier) -> int:
        query = """
            INSERT INTO suppliers (name, phone, address, company, contact_person)
            OUTPUT INSERTED.supplier_id
            VALUES (?, ?, ?, ?, ?)
        """
        params = (supplier.name, supplier.phone, supplier.address, supplier.company, supplier.contact_person)
        row = self._execute(query, params).fetchone()
        return row.supplier_id

    def update(self, supplier: Supplier) -> None:
        query = """
            UPDATE suppliers
            SET
                name = ?,
                phone = ?,
                address = ?,
                company = ?,
                contact_person = ?,
                updated_at = SYSUTCDATETIME()
            WHERE supplier_id = ?
        """
        params = (
            supplier.name,
            supplier.phone,
            supplier.address,
            supplier.company,
            supplier.contact_person,
            supplier.supplier_id,
        )
        self._execute(query, params)

    def delete(self, supplier_id: int) -> None:
        """Soft delete: hides the supplier but keeps its purchase history intact."""
        query = """
            UPDATE suppliers
            SET is_active = 0, updated_at = SYSUTCDATETIME()
            WHERE supplier_id = ?
        """
        self._execute(query, (supplier_id,))
