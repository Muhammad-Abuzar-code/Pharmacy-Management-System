import tkinter as tk

from backend.models.supplier import Supplier
from backend.services.purchase_service import PurchaseService
from backend.services.supplier_service import SupplierService
from frontend.components.dialogs import Field, FormDialog, confirm, error_text, show_error
from frontend.components.page import ListPage
from frontend.components.tables import Column, actions_cell
from frontend.styles.theme import DANGER, PRIMARY
from frontend.windows.suppliers.supplier_history_dialog import SupplierHistoryDialog


class SupplierWindow(ListPage):
    """Admin-only: list, search, add, edit and delete suppliers; view what was bought from each."""

    search_keys = ("name", "company", "contact", "phone")

    def __init__(self, master: tk.Misc, suppliers: SupplierService, purchases: PurchaseService | None = None):
        self.suppliers, self.purchases = suppliers, purchases
        actions = [("edit", PRIMARY, self.edit), ("delete", DANGER, self.delete)]
        if purchases:
            actions.insert(0, ("view", PRIMARY, self.history))
        captions = {"view": "History", "edit": "Edit", "delete": "Delete"}
        columns = [
            Column("Supplier Name", "name", 4, min_width=135),
            Column("Company", "company", 3, min_width=112),
            Column("Contact / Phone", "details", 2, min_width=122),
            Column("Address", "address", 4, min_width=88),
            Column("Actions", render=actions_cell(*actions, captions=captions),
                   weight=1, anchor="center", min_width=154),
        ]
        super().__init__(master, "Suppliers", "Search name, company, contact or phone...", columns,
                         hint="Select a supplier to view purchase history." if purchases else "Select a supplier to edit.")
        self.table.on_row_click = self.history if purchases else self.edit
        self.toolbar.add_button("Add Supplier", self.add, "primary", "add")
        self.load()

    def fetch_rows(self) -> list[dict]:
        return [{
            "supplier": s, "name": s.name, "company": s.company or "—", "contact": s.contact_person or "—",
            "phone": s.phone or "—", "address": s.address or "—",
            "details": "\n".join(value for value in (s.contact_person, s.phone) if value) or "—",
        } for s in self.suppliers.list_suppliers()]

    def add(self) -> None:
        self._open_form("Add Supplier", None)

    def edit(self, row: dict) -> None:
        self._open_form("Edit Supplier", row["supplier"])

    def history(self, row: dict) -> None:
        try:
            purchases = self.purchases.list_by_supplier(row["supplier"].supplier_id)
        except Exception as error:
            show_error("Purchase History", error_text(error))
            return
        SupplierHistoryDialog(self, row["name"], purchases)

    def delete(self, row: dict) -> None:
        if not confirm("Delete Supplier", f"Delete {row['name']}? This cannot be undone."):
            return
        try:
            self.suppliers.delete_supplier(row["supplier"].supplier_id)
        except Exception as error:
            show_error("Delete Failed", error_text(error))
            return
        self.load()

    def _open_form(self, title: str, supplier: Supplier | None) -> None:
        fields = [
            Field("name", "Supplier Name"),
            Field("company", "Company", required=False),
            Field("contact", "Contact Person", required=False),
            Field("phone", "Phone", required=False),
            Field("address", "Address", required=False),
        ]
        initial = {} if not supplier else {
            "name": supplier.name, "company": supplier.company, "contact": supplier.contact_person,
            "phone": supplier.phone, "address": supplier.address,
        }
        FormDialog(self, title, fields, lambda values: self._save(values, supplier), initial)

    def _save(self, values: dict, supplier: Supplier | None) -> None:
        updated = Supplier(
            name=values["name"], phone=values["phone"] or None, address=values["address"] or None,
            company=values["company"] or None, contact_person=values["contact"] or None,
            supplier_id=supplier.supplier_id if supplier else None,
        )
        if supplier:
            self.suppliers.update_supplier(updated)
        else:
            self.suppliers.add_supplier(updated)
        self.load()
