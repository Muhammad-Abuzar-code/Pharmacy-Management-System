import tkinter as tk

from backend.models.customer import Customer
from backend.models.sale import Sale
from frontend.components.dialogs import Dialog
from frontend.components.tables import LineTable
from frontend.helpers import format_date, format_money
from frontend.styles.theme import BODY, MUTED, SURFACE


class CustomerHistoryDialog(Dialog):
    """Read-only list of every sale made to one customer."""

    def __init__(self, master: tk.Misc, customer: Customer, sales: list[Sale]):
        super().__init__(master, f"Sales to {customer.name}", width=520)
        if not sales:
            tk.Label(self.body, text="No sales for this customer yet.", font=BODY, fg=MUTED,
                     bg=SURFACE).pack(fill="x")
        else:
            table = LineTable(self.body, [("Sale", 80), ("Date", 130), ("Payment", 120), ("Total", 120)], height=8)
            for sale in sales:
                table.add((f"#{sale.sale_id}", format_date(sale.sale_date), sale.payment_method.title(),
                           format_money(sale.total_amount)))
            table.pack(fill="x")
        self.add_buttons(("Close", self.destroy, "neutral"))
        self.present()
