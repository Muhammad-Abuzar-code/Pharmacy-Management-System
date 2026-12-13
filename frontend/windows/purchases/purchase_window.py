import tkinter as tk

from backend.services.medicine_service import MedicineService
from backend.services.purchase_service import PurchaseService
from backend.services.supplier_payment_service import SupplierPaymentService
from backend.services.supplier_service import SupplierService
from frontend.components.dialogs import Field, FormDialog, error_text, show_error
from frontend.components.page import ListPage
from frontend.components.tables import Column, badge_cell
from frontend.helpers import format_date, format_money
from frontend.windows.purchases.new_purchase_dialog import NewPurchaseDialog
from frontend.windows.purchases.payment_dialog import PaymentDialog
from frontend.windows.purchases.purchase_detail_dialog import PurchaseDetailDialog

STATUS_LABELS = {"Unpaid": "Pending", "Partial": "Partial", "Paid": "Paid"}
STATUS_STYLES = {"Pending": "danger", "Partial": "warning", "Paid": "success"}
ALL = "All"


class PurchaseWindow(ListPage):
    """Admin-only: browse and record purchases, view their batches, and record supplier payments."""

    search_keys = ("invoice", "supplier", "id")

    def __init__(self, master: tk.Misc, purchases: PurchaseService, suppliers: SupplierService,
                 medicines: MedicineService, payments: SupplierPaymentService, user_id: int):
        self.purchases, self.suppliers, self.medicines = purchases, suppliers, medicines
        self.payments, self.user_id = payments, user_id
        self.defaults = {"start": None, "end": None, "status": ALL, "supplier": ALL, "invoice": ""}
        self.filters = self.defaults.copy()
        columns = [
            Column("Invoice Number", "invoice", 3),
            Column("Supplier", "supplier", 5),
            Column("Date", "date", 2, "center", min_width=105),
            Column("Total Amount", "total", 2, "e", min_width=120),
            Column("Payment Status", "status", 2, "center", render=badge_cell("status", STATUS_STYLES)),
        ]
        super().__init__(master, "Purchase Records", "Search by invoice or supplier...", columns,
                         hint="Open an invoice to see batches or record a payment.")
        self.toolbar.add_button("Filter", self.open_filter, "outline", "filter")
        self.toolbar.add_button("New Purchase", self.new_purchase, "primary", "add")
        self.table.on_row_click = self.view
        self.load()

    def fetch_rows(self) -> list[dict]:
        names = {s.supplier_id: s.name for s in self.suppliers.list_suppliers()}
        wanted = self.filters["supplier"]
        supplier_id = None if wanted == ALL else next(i for i, n in names.items() if n == wanted)
        purchases = self.purchases.search_purchases(supplier_id, self.filters["start"], self.filters["end"],
                                                    self.filters["invoice"])
        return [{
            "purchase": p, "id": f"#P{p.purchase_id:03d}", "invoice": p.invoice_number,
            "supplier": names.get(p.supplier_id, "—"), "date": format_date(p.purchase_date), "day": p.purchase_date,
            "total": format_money(p.total_amount), "status": STATUS_LABELS.get(p.payment_status, "Pending"),
        } for p in purchases]

    def row_allowed(self, row: dict) -> bool:
        status = self.filters["status"]
        return status == ALL or row["status"] == status

    def open_filter(self) -> None:
        try:
            suppliers = self.suppliers.list_suppliers()
        except Exception as error:
            show_error("Filter Purchases", error_text(error))
            return
        fields = [
            Field("start", "From Date", "date", required=False),
            Field("end", "To Date", "date", required=False),
            Field("status", "Payment Status", "combo", (ALL, *STATUS_LABELS.values())),
            Field("supplier", "Supplier", "combo", (ALL, *(s.name for s in suppliers))),
            Field("invoice", "Invoice Number", "search",
                  tuple(dict.fromkeys(row["invoice"] for row in self.rows if row["invoice"])), required=False),
        ]
        FormDialog(self, "Filter Purchases", fields, self._apply_filter, self.filters, "Apply")

    def _apply_filter(self, values: dict) -> None:
        if values["start"] and values["end"] and values["start"] > values["end"]:
            raise ValueError("From Date must not be after To Date.")
        self.filters = values
        self.show_filter_reset(values != self.defaults, lambda: self._apply_filter(self.defaults.copy()))
        self.load()

    def new_purchase(self) -> None:
        try:
            suppliers, medicines = self.suppliers.list_suppliers(), self.medicines.list_medicines()
        except Exception as error:
            show_error("New Purchase", error_text(error))
            return
        NewPurchaseDialog(self, self.purchases, suppliers, medicines, self.user_id, self.load)

    def view(self, row: dict) -> None:
        purchase = row["purchase"]
        try:
            items = self.purchases.get_named_items(purchase.purchase_id)
        except Exception as error:
            show_error("Purchase Details", error_text(error))
            return
        PurchaseDetailDialog(self, purchase, row["supplier"], items, lambda: self.pay(row))

    def pay(self, row: dict) -> None:
        PaymentDialog(self, self.payments, row["purchase"].purchase_id, row["id"], self.user_id, self.load)
