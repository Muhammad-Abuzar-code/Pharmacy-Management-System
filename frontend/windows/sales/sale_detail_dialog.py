import tkinter as tk
from typing import Callable, Optional

from backend.models.customer import Customer
from backend.models.sale import Sale
from backend.models.sale_item import SaleItem
from frontend.components.dialogs import Dialog
from frontend.components.tables import LineTable
from frontend.helpers import format_date, format_money
from frontend.styles.theme import BODY, BOLD, MUTED, SURFACE, TEXT


class SaleDetailDialog(Dialog):
    """Read-only receipt view of one sale; admins also get a 'Return Items' button, and `on_print` adds a Print button.

    `names` maps inventory_batch_id to the medicine name. `customer` is None for a walk-in sale; `on_history` adds a Customer History button for the others.
    """

    def __init__(self, master: tk.Misc, sale: Sale, items: list[SaleItem], names: dict[int, str],
                 customer: Optional[Customer] = None, on_return: Optional[Callable[[], None]] = None,
                 on_print: Optional[Callable[[], None]] = None,
                 on_history: Optional[Callable[[], None]] = None):
        super().__init__(master, f"Sale #{sale.sale_id}", width=560)
        info = [
            ("Date", format_date(sale.sale_date)),
            ("Payment", sale.payment_method.title()),
            ("Customer", customer.name if customer else "—"),
            ("Phone", (customer.phone if customer else None) or "—"),
            ("Discount", format_money(sale.discount)),
            ("Tax", format_money(sale.tax_amount)),
        ]
        for label, value in info:
            line = tk.Frame(self.body, bg=SURFACE)
            line.pack(fill="x", pady=1)
            tk.Label(line, text=label, font=BODY, fg=MUTED, bg=SURFACE, width=10, anchor="w").pack(side="left")
            tk.Label(line, text=value, font=BODY, fg=TEXT, bg=SURFACE).pack(side="left")
        table = LineTable(self.body, [("Medicine", 240), ("Qty", 60), ("Price", 100), ("Subtotal", 110)], height=5)
        for item in items:
            name = names.get(item.inventory_batch_id, f"Batch #{item.inventory_batch_id}")
            price = format_money(item.price_per_unit)
            if item.price_per_unit * item.total_base_quantity != item.line_total:
                price = "Pack price"
            table.add((name, item.total_base_quantity, price, format_money(item.line_total)))
        table.pack(fill="x", pady=(12, 8))
        tk.Label(self.body, text=f"Total: {format_money(sale.total_amount)}", font=BOLD, fg=TEXT, bg=SURFACE,
                 anchor="e").pack(fill="x")
        buttons = [("Close", self.destroy, "neutral")]
        if on_return:
            buttons.insert(0, ("Return Items", lambda: (self.destroy(), on_return()), "primary"))
        if on_print:
            buttons.append(("Print", on_print, "outline"))
        if on_history and customer:
            buttons.append(("Customer History", on_history, "outline"))
        self.add_buttons(*buttons)
        self.present()
