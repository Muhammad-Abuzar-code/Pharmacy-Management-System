import tkinter as tk

from backend.models.purchase import Purchase
from backend.models.detail import NamedItem
from frontend.components.dialogs import Dialog
from frontend.helpers import format_date, format_money
from frontend.styles.theme import BODY, BOLD, MUTED, SURFACE, TEXT


class PurchaseDetailDialog(Dialog):
    """Read-only view of one purchase and the batches it brought into stock."""

    def __init__(self, master: tk.Misc, purchase: Purchase, supplier_name: str, items: list[NamedItem],
                 on_pay=None):
        super().__init__(master, f"Purchase #P{purchase.purchase_id:03d}", width=640)
        info = [
            ("Invoice", purchase.invoice_number),
            ("Supplier", supplier_name),
            ("Date", format_date(purchase.purchase_date)),
            ("Payment", "Pending" if purchase.payment_status == "Unpaid" else purchase.payment_status),
        ]
        for label, value in info:
            line = tk.Frame(self.body, bg=SURFACE)
            line.pack(fill="x", pady=1)
            tk.Label(line, text=label, font=BODY, fg=MUTED, bg=SURFACE, width=10, anchor="w").pack(side="left")
            tk.Label(line, text=value, font=BODY, fg=TEXT, bg=SURFACE).pack(side="left")
        for named in items:
            item = named.item
            unit, strip, box = item.prices()
            title = f"{named.medicine_name}    {format_money(item.line_total)}"
            tk.Label(self.body, text=title, font=BOLD, fg=TEXT, bg=SURFACE, anchor="w",
                     wraplength=530).pack(fill="x", pady=(12, 4))
            expiry = format_date(named.expiry_date) if named.expiry_date else "—"
            lines = [
                f"Batch {named.batch_number or '—'}    •    Expiry {expiry}",
                f"{item.quantity_boxes} boxes, {item.quantity_strips} strips, {item.quantity_units} loose units"
                f"    •    {item.total_base_quantity} units total",
                f"{item.units_per_strip_snapshot} units per strip    •    {item.strips_per_box_snapshot} strips per box",
                f"Purchase per unit   {format_money(unit, 4)}",
                f"Purchase per strip   {format_money(strip, 4)}",
                f"Purchase per box   {format_money(box, 4)}",
            ]
            for line in lines:
                tk.Label(self.body, text=line, font=BODY, fg=TEXT, bg=SURFACE, anchor="w",
                         wraplength=530).pack(fill="x")
        tk.Label(self.body, text=f"Total: {format_money(purchase.total_amount)}", font=BOLD, fg=TEXT, bg=SURFACE,
                 anchor="e").pack(fill="x")
        def pay():
            self.destroy()
            on_pay()

        buttons = [("Close", self.destroy, "neutral")]
        if on_pay and purchase.payment_status != "Paid":
            buttons.append(("Record Payment", pay, "primary"))
        self.add_buttons(*buttons)
        self.present()
