from typing import Optional

import pyodbc

from backend.models.category import Category
from backend.repositories.category_repository import CategoryRepository
from backend.utils.db_errors import raise_friendly
from backend.utils.validators import required_text, valid_id


class CategoryService:

    def __init__(
        self,
        connection: pyodbc.Connection,
        category_repository: Optional[CategoryRepository] = None
    ):
        self.category_repository = (
            category_repository or CategoryRepository(connection)
        )

    def list_categories(self) -> list[Category]:
        return self.category_repository.get_all()

    def add_category(self, category: Category) -> int:
        category.name = required_text(category.name, "Category name", 100)

        if category.description is not None:
            category.description = category.description.strip()

            if not category.description:
                category.description = None

        return self.save(lambda: self.category_repository.create(category))

    def update_category(self, category: Category) -> None:
        valid_id(category.category_id, "category ID")

        category.name = required_text(category.name, "Category name", 100)

        if category.description is not None:
            category.description = category.description.strip()

            if not category.description:
                category.description = None

        self.save(lambda: self.category_repository.update(category))

    def delete_category(self, category_id: int) -> None:
        valid_id(category_id, "category ID")

        self.save(lambda: self.category_repository.delete(category_id))

    def save(self, action):
        """Run one repository call (it commits itself). Turn database errors into friendly ones."""
        try:
            return action()
        except Exception as error:
            raise_friendly(error)
