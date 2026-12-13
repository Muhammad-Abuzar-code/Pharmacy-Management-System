from typing import Optional

import pyodbc

from backend.models.customer import Customer
from backend.models.sale import Sale
from backend.repositories.customer_repository import CustomerRepository
from backend.utils.db_errors import raise_friendly
from backend.utils.validators import required_text, valid_id


def check_customer(customer: Customer) -> None:
    customer.name = required_text(customer.name, "Customer name", 100)


class CustomerService:
    def __init__(self, connection: pyodbc.Connection, customer_repository: Optional[CustomerRepository] = None):
        self.connection = connection
        self.customer_repository = customer_repository or CustomerRepository(connection)

    def list_customers(self) -> list[Customer]:
        return self.customer_repository.get_all()

    def get_customer(self, customer_id: int) -> Optional[Customer]:
        return self.customer_repository.get_by_id(customer_id)

    def get_sales(self, customer_id: int) -> list[Sale]:
        """Purchase history of one customer."""
        valid_id(customer_id, "customer id")
        return self.customer_repository.get_sales(customer_id)

    def search(self, text: str) -> list[Customer]:
        text = text.strip()
        if text == "":
            return self.customer_repository.get_all()
        return self.customer_repository.search(text)

    def add_customer(self, customer: Customer) -> int:
        check_customer(customer)
        customer.name = customer.name.strip()
        customer_id = self.save(lambda: self.customer_repository.create(customer))
        customer.customer_id = customer_id
        return customer_id

    def update_customer(self, customer: Customer) -> None:
        if customer.customer_id is None:
            raise ValueError("Customer id is required to update.")
        check_customer(customer)
        customer.name = customer.name.strip()
        self.save(lambda: self.customer_repository.update(customer))

    def delete_customer(self, customer_id: int) -> None:
        try:
            self.save(lambda: self.customer_repository.delete(customer_id))
        except pyodbc.IntegrityError:
            raise ValueError("This customer has sales and cannot be deleted.")

    def save(self, action):
        """Run one repository call, then commit. Roll back if it fails."""
        try:
            result = action()
            self.connection.commit()
        except Exception as error:
            self.connection.rollback()
            raise_friendly(error)
        return result
