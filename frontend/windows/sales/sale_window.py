import tkinter as tk
from datetime import date
from typing import Optional

from backend.services.customer_service import CustomerService
from backend.services.inventory_service import InventoryService
from backend.services.medicine_service import MedicineService
from backend.services.receipt_service import ReceiptService
from backend.services.return_service import ReturnService
from backend.services.sale_service import SaleService
from frontend.components.dialogs import Field, FormDialog, error_text, show_error
from frontend.components.page import ListPage
from frontend.components.tables import Column, RECORD_FONT, actions_cell, badge_cell
from frontend.helpers import format_money, pluralize
from frontend.styles.theme import PRIMARY, SURFACE, TEXT, TILES
from frontend.windows.returns.return_window import ReturnDialog
from frontend.windows.sales.customer_history_dialog import CustomerHistoryDialog
from frontend.windows.sales.new_sale_dialog import PAYMENT_METHODS, NewSaleDialog
from frontend.windows.sales.sale_detail_dialog import SaleDetailDialog

PAYMENT_STYLES = {"Cash": "success", "Card": "info"}
RETURN_COLOR = TILES["orange"][1]
ALL = "All"


class SaleWindow(ListPage):
    """Admin + Cashier: browse, filter and record sales. Admins can also return items from a sale."""

    search_keys = ("id", "date")

    def __init__(self, master: tk.Misc, sales: SaleService, medicines: MedicineService,
                 inventory: InventoryService, customers: CustomerService, returns: ReturnService,
                 user_id: int, is_admin: bool, receipts: Optional[ReceiptService] = None):
        self.sales, self.medicines, self.inventory, self.returns = sales, medicines, inventory, returns
        self.receipts = receipts
        self.customers, self.user_id = customers, user_id
        self.is_admin = is_admin
        self.defaults = {"start": None, "end": None, "payment": ALL}
        self.filters = self.defaults.copy()
        actions = [("view", PRIMARY, self.view)]
        if is_admin:
            actions.append(("undo", RETURN_COLOR, self.start_return))
        columns = [
            Column("Sale ID", "id", 2),
            Column("Date", "date", 2, "center", min_width=98),
            Column("Items", weight=1, anchor="center", render=self._items_cell, min_width=69),
            Column("Payment", render=badge_cell("payment", PAYMENT_STYLES), weight=2, anchor="center"),
            Column("Discount", "discount", 2, "e", min_width=84),
            Column("Total", "total", 3, "e", min_width=96),
            Column("Actions", render=actions_cell(*actions, captions={"view": "View", "undo": "Return"}),
                   weight=1, anchor="center", min_width=106),
        ]
        super().__init__(master, "Sales Records", "Search by sale ID or date...", columns,
                         hint="Select a sale to view its items and receipt.")
        self.table.on_row_click = self.view
        self.toolbar.add_button("Filter", self.open_filter, "outline", "filter")
        self.toolbar.add_button("New Sale", self.new_sale, "primary", "add")
        self.load()

    def fetch_rows(self) -> list[dict]:
        return [{
            "sale": s, "id": f"#{s.sale_id}", "date": s.sale_date.strftime("%Y-%m-%d") if s.sale_date else "—",
            "day": s.sale_date.date() if s.sale_date else None, "payment": s.payment_method.title(),
            "discount": format_money(s.discount), "total": format_money(s.total_amount),
        } for s in sorted(self.sales.list_sales(), key=lambda s: s.sale_id or 0, reverse=True)]

    def row_allowed(self, row: dict) -> bool:
        start, end, payment = self.filters["start"], self.filters["end"], self.filters["payment"]
        day: date | None = row["day"]
        if (start and (not day or day < start)) or (end and (not day or day > end)):
            return False
        return payment == ALL or row["payment"] == payment

    def _items_cell(self, parent: tk.Misc, row: dict) -> tk.Widget:
        """Counts a sale's lines only for rows actually on screen, then caches the count."""
        if "items" not in row:
            try:
                row["items"] = pluralize(len(self.sales.get_items(row["sale"].sale_id)), "item")
            except Exception:  # a failed lookup must not hide the rest of the row
                row["items"] = "—"
        return tk.Label(parent, text=row["items"], font=RECORD_FONT, fg=TEXT, bg=SURFACE)

    def open_filter(self) -> None:
        fields = [
            Field("start", "From Date", "date", required=False),
            Field("end", "To Date", "date", required=False),
            Field("payment", "Payment Method", "combo", (ALL, *PAYMENT_METHODS)),
        ]
        FormDialog(self, "Filter Sales", fields, self._apply_filter, self.filters, "Apply")

    def _apply_filter(self, values: dict) -> None:
        if values["start"] and values["end"] and values["start"] > values["end"]:
            raise ValueError("From Date must not be after To Date.")
        self.filters = values
        self.show_filter_reset(values != self.defaults, lambda: self._apply_filter(self.defaults.copy()))
        self.refresh_filters()

    def new_sale(self) -> None:
        try:
            medicines = self.medicines.list_medicines()
        except Exception as error:
            show_error("New Sale", error_text(error))
            return
        NewSaleDialog(self, self.sales, self.inventory, self.customers, medicines, self.user_id, self.load)

    def view(self, row: dict) -> None:
        sale = row["sale"]
        loaded = self._load_sale_details(sale.sale_id)
        if loaded:
            items, names = loaded
            customer = self._load_customer(sale.customer_id)
            on_return = (lambda: self.start_return(row)) if self.is_admin else None
            on_print = (lambda: self.print_receipt(sale.sale_id)) if self.receipts else None
            on_history = (lambda: self.show_history(customer, details)) if customer else None
            details = SaleDetailDialog(self, sale, items, names, customer, on_return, on_print, on_history)

    def show_history(self, customer, parent=None) -> None:
        try:
            sales = self.customers.get_sales(customer.customer_id)
        except Exception as error:
            show_error("Customer History", error_text(error))
            return
        CustomerHistoryDialog(parent or self, customer, sales)

    def print_receipt(self, sale_id: int) -> None:
        try:
            receipt = self.receipts.build(sale_id)
            self.receipts.print_receipt(receipt)
        except Exception as error:
            show_error("Print Receipt", error_text(error))

    def start_return(self, row: dict) -> None:
        if not self.is_admin:
            raise PermissionError("Only an admin can record returns.")
        loaded = self._load_sale_details(row["sale"].sale_id)
        if loaded:
            items, names = loaded
            try:
                history = self.returns.get_returnable(row["sale"].sale_id)
            except Exception as error:
                show_error("Return Items", error_text(error))
                return
            returned = {i.sale_item_id: i.returned for i in history}
            ReturnDialog(self, self.returns, row["sale"], items, names, self.user_id, self.load, returned)

    def _load_customer(self, customer_id):
        """A walk-in sale has no customer; a failed lookup only hides the customer, not the sale."""
        if customer_id is None:
            return None
        try:
            return self.customers.get_customer(customer_id)
        except Exception:
            return None

    def _load_sale_details(self, sale_id: int):
        """Sale items plus a map of inventory_batch_id -> medicine name (items only know their batch)."""
        try:
            items = self.sales.get_items(sale_id)
            names = {}
            for medicine in self.medicines.list_medicines():
                for batch in self.inventory.get_stock(medicine.medicine_id):
                    names[batch.inventory_batch_id] = medicine.name
        except Exception as error:
            show_error("Sale Details", error_text(error))
            return None
        return items, names
