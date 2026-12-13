import tkinter as tk
from typing import Callable

from backend.models.category import Category
from backend.services.category_service import CategoryService
from frontend.components.buttons import Button
from frontend.components.dialogs import Dialog, Field, FormDialog, confirm, error_text, show_error
from frontend.components.tables import Column, DataTable, actions_cell
from frontend.styles.theme import DANGER, PRIMARY, SURFACE


class CategoryWindow(Dialog):
    """Admin-only dialog opened from the medicine form: list, add, edit and delete categories."""

    def __init__(self, master: tk.Misc, categories: CategoryService, on_change: Callable[[], None]):
        super().__init__(master, "Manage Categories", width=620)
        self.categories = categories
        self.on_change = on_change
        columns = [
            Column("Name", "name", 3),
            Column("Description", "description", 4),
            Column("Actions", render=actions_cell(("edit", PRIMARY, self.edit), ("delete", DANGER, self.delete)),
                   weight=2, anchor="center"),
        ]
        top = tk.Frame(self.body, bg=SURFACE)
        top.pack(fill="x", pady=(0, 12))
        Button(top, "Add Category", self.add, "primary", "add").pack(side="right")
        self.table = DataTable(self.body, columns, page_size=5)
        self.table.pack(fill="x")
        self.add_buttons(("Close", self.destroy, "neutral"))
        self.load()
        self.present()

    def load(self) -> None:
        try:
            categories = self.categories.list_categories()
        except Exception as error:
            self.table.show_message(error_text(error))
            return
        self.table.set_rows([{"category": c, "name": c.name, "description": c.description or "—"}
                             for c in categories])

    def add(self) -> None:
        self._open_form("Add Category", None)

    def edit(self, row: dict) -> None:
        self._open_form("Edit Category", row["category"])

    def delete(self, row: dict) -> None:
        if not confirm("Delete Category", f"Delete {row['name']}?"):
            return
        try:
            self.categories.delete_category(row["category"].category_id)
        except Exception as error:
            show_error("Delete Failed", error_text(error))
            return
        self._changed()

    def _open_form(self, title: str, category: Category | None) -> None:
        fields = [Field("name", "Name"), Field("description", "Description", required=False)]
        initial = {"name": category.name, "description": category.description} if category else {}
        FormDialog(self, title, fields, lambda values: self._save(values, category), initial)

    def _save(self, values: dict, category: Category | None) -> None:
        updated = Category(values["name"], values["description"] or None, category.category_id if category else None)
        if category:
            self.categories.update_category(updated)
        else:
            self.categories.add_category(updated)
        self._changed()

    def _changed(self) -> None:
        self.load()
        self.on_change()
