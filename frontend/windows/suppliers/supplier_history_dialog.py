import tkinter as tk

from backend.models.purchase import Purchase
from frontend.components.dialogs import Dialog
from frontend.components.tables import LineTable
from frontend.helpers import format_date, format_money
from frontend.styles.theme import BODY, MUTED, SURFACE

STATUS_LABELS = {"Unpaid": "Pending", "Partial": "Partial", "Paid": "Paid"}


class SupplierHistoryDialog(Dialog):
    """Read-only list of everything bought from one supplier, newest first."""

    def __init__(self, master: tk.Misc, supplier_name: str, purchases: list[Purchase]):
        super().__init__(master, f"Purchases from {supplier_name}", width=560)
        if not purchases:
            tk.Label(self.body, text="No purchases from this supplier yet.", font=BODY, fg=MUTED,
                     bg=SURFACE).pack(fill="x")
        else:
            table = LineTable(self.body, [("Invoice", 170), ("Date", 110), ("Total", 120), ("Payment", 100)],
                              height=8)
            for purchase in purchases:
                status = STATUS_LABELS.get(purchase.payment_status, purchase.payment_status)
                table.add((purchase.invoice_number, format_date(purchase.purchase_date),
                           format_money(purchase.total_amount), status))
            table.pack(fill="x")
        self.add_buttons(("Close", self.destroy, "neutral"))
        self.present()
