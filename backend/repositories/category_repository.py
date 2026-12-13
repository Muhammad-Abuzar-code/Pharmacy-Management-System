from typing import Optional

from backend.database.base import BaseRepository
from backend.models.category import Category


class CategoryRepository(BaseRepository):

    def get_all(self) -> list[Category]:
        query = """
            SELECT
                category_id,
                name,
                description,
                created_at,
                updated_at
            FROM categories
            ORDER BY name ASC
        """

        cursor = self._execute(query)

        return [
            Category(
                name=row.name,
                description=row.description,
                category_id=row.category_id,
                created_at=row.created_at,
                updated_at=row.updated_at
            )
            for row in cursor.fetchall()
        ]

    def get_by_id(self, category_id: int) -> Optional[Category]:
        query = """
            SELECT
                category_id,
                name,
                description,
                created_at,
                updated_at
            FROM categories
            WHERE category_id = ?
        """

        cursor = self._execute(query, (category_id,))
        row = cursor.fetchone()

        if row is None:
            return None

        return Category(
            name=row.name,
            description=row.description,
            category_id=row.category_id,
            created_at=row.created_at,
            updated_at=row.updated_at
        )

    def create(self, category: Category) -> int:
        query = """
            INSERT INTO categories (name, description)
            OUTPUT INSERTED.category_id
            VALUES (?, ?)
        """

        try:
            cursor = self._execute(
                query,
                (category.name, category.description)
            )

            category_id = cursor.fetchone()[0]
            self.connection.commit()

            return category_id

        except Exception:
            self.connection.rollback()
            raise

    def update(self, category: Category) -> None:
        query = """
            UPDATE categories
            SET
                name = ?,
                description = ?,
                updated_at = SYSUTCDATETIME()
            WHERE category_id = ?
        """

        try:
            cursor = self._execute(
                query,
                (
                    category.name,
                    category.description,
                    category.category_id
                )
            )

            if cursor.rowcount == 0:
                raise LookupError(
                    f"Category with ID {category.category_id} was not found."
                )

            self.connection.commit()

        except Exception:
            self.connection.rollback()
            raise

    def delete(self, category_id: int) -> None:
        query = """
            DELETE FROM categories
            WHERE category_id = ?
        """

        try:
            cursor = self._execute(query, (category_id,))

            if cursor.rowcount == 0:
                raise LookupError(
                    f"Category with ID {category_id} was not found."
                )

            self.connection.commit()

        except Exception:
            self.connection.rollback()
            raise