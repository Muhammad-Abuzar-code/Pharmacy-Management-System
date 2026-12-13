from typing import Optional

from backend.database.base import BaseRepository
from backend.models.customer import Customer
from backend.models.sale import Sale
from backend.repositories.sale_repository import SALE_COLUMNS, make_sale

COLUMNS = "customer_id, name, phone, address, created_at, updated_at"


def make_customer(row) -> Customer:
    return Customer(
        customer_id=row.customer_id,
        name=row.name,
        phone=row.phone,
        address=row.address,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class CustomerRepository(BaseRepository):
    """Repositories never commit. The service commits or rolls back."""

    def get_all(self) -> list[Customer]:
        sql = f"SELECT {COLUMNS} FROM customers ORDER BY name"
        cursor = self._execute(sql)
        rows = cursor.fetchall()
        customers = []
        for row in rows:
            customers.append(make_customer(row))
        return customers

    def get_by_id(self, customer_id: int) -> Optional[Customer]:
        sql = f"SELECT {COLUMNS} FROM customers WHERE customer_id = ?"
        cursor = self._execute(sql, (customer_id,))
        row = cursor.fetchone()
        if row is None:
            return None
        return make_customer(row)

    def search(self, text: str) -> list[Customer]:
        """Match on name or phone."""
        sql = f"SELECT {COLUMNS} FROM customers WHERE name LIKE ? OR phone LIKE ? ORDER BY name"
        pattern = f"%{text}%"
        cursor = self._execute(sql, (pattern, pattern))
        rows = cursor.fetchall()
        customers = []
        for row in rows:
            customers.append(make_customer(row))
        return customers

    def get_sales(self, customer_id: int) -> list[Sale]:
        """The customer's sales, newest first."""
        sql = f"SELECT {SALE_COLUMNS} FROM sales WHERE customer_id = ? ORDER BY sale_date DESC, sale_id DESC"
        cursor = self._execute(sql, (customer_id,))
        rows = cursor.fetchall()
        sales = []
        for row in rows:
            sales.append(make_sale(row))
        return sales

    def create(self, customer: Customer) -> int:
        sql = (
            "INSERT INTO customers (name, phone, address) "
            "OUTPUT INSERTED.customer_id "
            "VALUES (?, ?, ?)"
        )
        cursor = self._execute(sql, (customer.name, customer.phone, customer.address))
        row = cursor.fetchone()
        return int(row.customer_id)

    def update(self, customer: Customer) -> None:
        sql = (
            "UPDATE customers SET name = ?, phone = ?, address = ?, updated_at = SYSUTCDATETIME() "
            "WHERE customer_id = ?"
        )
        self._execute(sql, (customer.name, customer.phone, customer.address, customer.customer_id))

    def delete(self, customer_id: int) -> None:
        """Fails with a foreign key error if the customer already has sales."""
        sql = "DELETE FROM customers WHERE customer_id = ?"
        self._execute(sql, (customer_id,))
