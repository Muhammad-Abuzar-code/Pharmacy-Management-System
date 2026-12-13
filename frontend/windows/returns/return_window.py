import tkinter as tk
from decimal import Decimal
from typing import Callable

from backend.models.return_item import ReturnItem
from backend.models.sale import Sale
from backend.models.sale_item import SaleItem
from backend.models.sales_return import SalesReturn
from backend.services.return_service import ReturnService
from frontend.components.buttons import Button
from frontend.components.dialogs import Dialog, error_text
from frontend.components.inputs import labeled, make_combo, make_entry
from frontend.components.tables import LineTable
from frontend.helpers import UNSAVED_ID, format_money
from frontend.styles.theme import BODY, DANGER, HEADING, PRIMARY, SURFACE, TEXT


class ReturnDialog(Dialog):
    """Admin-only: return items from an existing sale (quantities are in single units).

    Refunds use the price actually paid (after discount, with tax). `names` maps
    inventory_batch_id to the medicine name, because a sale item only knows its batch.
    """

    def __init__(self, master: tk.Misc, returns: ReturnService, sale: Sale, items: list[SaleItem],
                 names: dict[int, str], user_id: int, on_done: Callable[[], None],
                 previous_returns: dict[int, int] | None = None):
        super().__init__(master, f"Return Items — Sale #{sale.sale_id}", width=600)
        self.returns, self.sale, self.items, self.on_done = returns, sale, items, on_done
        self.names, self.user_id = names, user_id
        self.lines: list[tuple[SaleItem, int, bool]] = []
        self.item, self.quantity, self.reason = tk.StringVar(), tk.StringVar(value="1"), tk.StringVar()
        self.resellable = tk.BooleanVar(value=True)
        self.previous_returns = previous_returns or {}
        labels = [f"{self._medicine_name(i)} (sold {i.total_base_quantity})" for i in items]
        for index, item in enumerate(items):
            previous = self.previous_returns.get(item.sale_item_id, 0)
            if previous:
                labels[index] += f" — {item.total_base_quantity - previous} left to return"
        adder = tk.Frame(self.body, bg=SURFACE)
        adder.pack(fill="x", pady=(0, 8))
        picker = labeled(adder, "Item", lambda p: make_combo(p, labels, self.item))
        picker.pack(side="left", anchor="n", fill="x", expand=True, padx=(0, 12))
        self.picker = picker.widget
        labeled(adder, "Quantity", lambda p: make_entry(p, self.quantity)).pack(side="left", anchor="n", padx=(0, 12))
        Button(adder, "Add", self._add_line, "outline", "add").pack(side="left", anchor="s")
        tk.Checkbutton(self.body, text="Item can be resold (untick if damaged). Expired returns are quarantined automatically.",
                       variable=self.resellable, font=BODY, fg=TEXT, bg=SURFACE, activebackground=SURFACE,
                       anchor="w").pack(fill="x", pady=(0, 8))
        self.table = LineTable(self.body, [("Medicine", 210), ("Qty", 60), ("Stock", 90), ("Refund", 110)], height=4)
        self.table.pack(fill="x", pady=(0, 8))
        footer = tk.Frame(self.body, bg=SURFACE)
        footer.pack(fill="x")
        remove = tk.Label(footer, text="Remove selected item", font=BODY, fg=PRIMARY, bg=SURFACE, cursor="hand2")
        remove.bind("<Button-1>", lambda _: self._remove_line())
        remove.pack(side="left")
        self.total = tk.Label(footer, text="", font=HEADING, fg=TEXT, bg=SURFACE)
        self.total.pack(side="right")
        labeled(self.body, "Reason (optional)", lambda p: make_entry(p, self.reason)).pack(fill="x", pady=(8, 0))
        self.error = tk.Label(self.body, text="", font=BODY, fg=DANGER, bg=SURFACE, anchor="w", wraplength=560)
        self.error.pack(fill="x", pady=(6, 0))
        self.add_buttons(("Record Return", self._record, "primary"), ("Cancel", self.destroy, "neutral"))
        self._show_total()
        self.present()

    def _medicine_name(self, item: SaleItem) -> str:
        return self.names.get(item.inventory_batch_id, f"Batch #{item.inventory_batch_id}")

    def _priced_lines(self):
        prior = self.previous_returns.copy()
        for item, quantity, resellable in self.lines:
            previous = prior.get(item.sale_item_id, 0)
            refund = ReturnService.refund_for(item, quantity, previous)
            prior[item.sale_item_id] = previous + quantity
            yield item, quantity, resellable, refund

    def _returned(self, item: SaleItem) -> int:
        previous = self.previous_returns.get(item.sale_item_id, 0)
        return previous + sum(q for i, q, _ in self.lines if i is item)

    def _add_line(self) -> None:
        index = self.picker.current()
        raw = self.quantity.get().strip()
        if index < 0:
            self.error.configure(text="Choose an item.")
            return
        item = self.items[index]
        left = item.total_base_quantity - self._returned(item)
        if left <= 0:
            self.error.configure(text="All units of this item have already been returned or selected.")
            return
        if not raw.isdecimal() or int(raw) <= 0 or int(raw) > left:
            self.error.configure(text=f"Quantity must be between 1 and {left}.")
            return
        quantity = int(raw)
        resellable = self.resellable.get()
        self.lines.append((item, quantity, resellable))
        self.error.configure(text="")
        self._show_total()

    def _remove_line(self) -> None:
        position = self.table.remove_selected()
        if position is not None:
            del self.lines[position]
            self._show_total()

    def _show_total(self) -> None:
        # Removing an earlier line can move a rounding cent to a later line.
        tree = self.table.tree
        tree.delete(*tree.get_children())
        total = Decimal(0)
        for item, quantity, resellable, refund in self._priced_lines():
            stock = "Resell" if resellable else "Quarantine"
            self.table.add((self._medicine_name(item), quantity, stock, format_money(refund)))
            total += refund
        self.total.configure(text=f"Refund: {format_money(total)}")

    def _record(self) -> None:
        if not self.lines:
            self.error.configure(text="Add at least one item to return.")
            return
        items = [ReturnItem(UNSAVED_ID, i.sale_item_id, q, amount, quantity_units=q, resellable=r)
                 for i, q, r, amount in self._priced_lines()]
        sales_return = SalesReturn(self.sale.sale_id, self.user_id, self.reason.get().strip() or None,
                                   sum(item.refund_amount for item in items))
        try:
            self.returns.record_return(sales_return, items)
        except Exception as error:
            self.error.configure(text=error_text(error))
            return
        self.on_done()
        self.destroy()
