import tkinter as tk
from datetime import date
from decimal import Decimal
from typing import Callable

from backend.models.medicine import Medicine
from backend.models.purchase import Purchase
from backend.models.purchase_item import PurchaseItem
from backend.models.supplier import Supplier
from backend.services.purchase_service import PurchaseService, priced_item
from backend.utils.validators import is_future_or_today
from frontend.components.buttons import Button
from frontend.components.dialogs import Dialog, error_text, show_error
from frontend.components.inputs import DateEntry, labeled, make_combo, make_entry
from frontend.components.tables import LineTable
from frontend.helpers import format_date, format_money
from frontend.styles.theme import BODY, DANGER, HEADING, MUTED, PRIMARY, SURFACE, TEXT

# "Paid" records a full payment right after the purchase is saved; the stored status comes from payments only.
PAYMENT_CHOICES = ("Pending", "Paid")


class NewPurchaseDialog(Dialog):
    """Records a supplier purchase with one line per medicine batch (batch number and expiry are required)."""

    def __init__(self, master: tk.Misc, purchases: PurchaseService, suppliers: list[Supplier],
                 medicines: list[Medicine], user_id: int, on_done: Callable[[], None], boxes: int = 0):
        super().__init__(master, "New Purchase", width=780)
        self.purchases, self.suppliers, self.medicines, self.on_done = purchases, suppliers, medicines, on_done
        self.user_id = user_id
        self.pack_type = tk.StringVar(value="Box" if boxes else "Unit")
        self.strip_price, self.box_price = tk.StringVar(), tk.StringVar()
        self.lines: list[PurchaseItem] = []
        self.supplier, self.invoice = tk.StringVar(), tk.StringVar()
        self.status = tk.StringVar(value="Pending")
        self.medicine, self.quantity = tk.StringVar(), tk.StringVar(value="1")
        self.price, self.batch = tk.StringVar(), tk.StringVar()
        self._build_details()
        self._build_lines()
        if boxes:
            self.medicine_box.widget.current(0)
            self.quantity.set(str(boxes))
        self.error = tk.Label(self.body, text="", font=BODY, fg=DANGER, bg=SURFACE, anchor="w", wraplength=650)
        self.error.pack(fill="x", pady=(6, 0))
        self.add_buttons(("Save Purchase", self._save, "primary"), ("Cancel", self.destroy, "neutral"))
        self.present()

    def _build_details(self) -> None:
        details = tk.Frame(self.body, bg=SURFACE)
        details.pack(fill="x")
        self.supplier_box = labeled(details, "Supplier",
                                    lambda p: make_combo(p, [s.name for s in self.suppliers], self.supplier))
        self.date_box = labeled(details, "Purchase Date", lambda p: DateEntry(p, date.today()))
        cells = [
            self.supplier_box,
            labeled(details, "Invoice Number", lambda p: make_entry(p, self.invoice)),
            self.date_box,
            labeled(details, "Payment Status", lambda p: make_combo(p, list(PAYMENT_CHOICES), self.status)),
        ]
        for index, cell in enumerate(cells):
            details.columnconfigure(index % 2, weight=1, uniform="details")
            cell.grid(row=index // 2, column=index % 2, sticky="new", padx=(0, 12) if index % 2 == 0 else 0,
                      pady=(0, 12))

    def _build_lines(self) -> None:
        adder = tk.Frame(self.body, bg=SURFACE)
        adder.pack(fill="x", pady=(4, 8))
        for column in range(4):
            adder.columnconfigure(column, weight=1, uniform="adder")
        self.medicine_box = labeled(adder, "Medicine",
                                    lambda p: make_combo(p, [m.name for m in self.medicines], self.medicine))
        self.medicine_box.grid(row=0, column=0, columnspan=2, sticky="new", padx=(0, 12), pady=(0, 10))
        labeled(adder, "Quantity", lambda p: make_entry(p, self.quantity)).grid(
            row=0, column=2, sticky="new", padx=(0, 12), pady=(0, 10))
        labeled(adder, "Purchased as", lambda p: make_combo(p, ["Unit", "Strip", "Box"], self.pack_type)
                ).grid(row=0, column=3, sticky="new", pady=(0, 10))
        prices = tk.Frame(adder, bg=SURFACE)
        prices.grid(row=1, column=0, columnspan=4, sticky="ew")
        for col, (pack, var) in enumerate((("Unit", self.price), ("Strip", self.strip_price), ("Box", self.box_price))):
            prices.columnconfigure(col, weight=1, uniform="prices")
            labeled(prices, f"Purchase Price per {pack}", lambda p, v=var: make_entry(p, v)).grid(
                row=0, column=col, sticky="ew", padx=(0, 12 if col < 2 else 0))
        tk.Label(prices, text="Enter at least one price. Blank prices use the medicine's pack sizes.",
                 font=BODY, fg=MUTED, bg=SURFACE).grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 8))
        labeled(adder, "Batch Number", lambda p: make_entry(p, self.batch)).grid(
            row=2, column=0, sticky="new", padx=(0, 12))
        self.expiry_box = labeled(adder, "Expiry Date", lambda p: DateEntry(p))
        self.expiry_box.grid(row=2, column=1, columnspan=2, sticky="new", padx=(0, 12))
        Button(adder, "Add Item", self._add_line, "outline", "add").grid(row=2, column=3, sticky="se")
        self.table = LineTable(self.body, [("Medicine", 155), ("Quantity", 85), ("Purchase Price", 120), ("Batch", 100),
                                           ("Expiry", 100), ("Subtotal", 100)], height=5)
        self.table.pack(fill="x", pady=(4, 8))
        footer = tk.Frame(self.body, bg=SURFACE)
        footer.pack(fill="x")
        remove = tk.Label(footer, text="Remove selected item", font=BODY, fg=PRIMARY, bg=SURFACE, cursor="hand2")
        remove.bind("<Button-1>", lambda _: self._remove_line())
        remove.pack(side="left")
        self.total = tk.Label(footer, text="", font=HEADING, fg=TEXT, bg=SURFACE)
        self.total.pack(side="right")
        self._show_total()

    def _total(self) -> Decimal:
        return sum((i.line_total for i in self.lines), Decimal(0))

    def _show_total(self) -> None:
        self.total.configure(text=f"Total: {format_money(self._total())}")

    def _add_line(self) -> None:
        try:
            item = self._read_line()
        except ValueError as error:
            self.error.configure(text=error_text(error))
            return
        self.lines.append(item)
        name = next(m.name for m in self.medicines if m.medicine_id == item.medicine_id)
        pack = self.pack_type.get()
        price = dict(zip(("Unit", "Strip", "Box"), item.prices()))[pack]
        self.table.add((name, f"{self.quantity.get()} {pack}", format_money(price, 4),
                        item.batch_number, format_date(item.expiry_date), format_money(item.line_total)))
        self.error.configure(text="")
        self.batch.set("")
        for price_field in (self.price, self.strip_price, self.box_price):
            price_field.set("")
        self._show_total()

    def _read_line(self) -> PurchaseItem:
        index = self.medicine_box.widget.current()
        if index < 0:
            raise ValueError("Choose a medicine.")
        quantity = self.quantity.get().strip()
        if not quantity.isdigit() or int(quantity) <= 0:
            raise ValueError("Quantity must be a whole number greater than zero.")
        batch = self.batch.get().strip()
        expiry = self.expiry_box.widget.get_date()
        if not batch or not expiry:
            raise ValueError("Batch Number and Expiry Date are required.")
        if not is_future_or_today(expiry):
            raise ValueError("Expiry Date must not be in the past.")
        medicine = self.medicines[index]
        item = priced_item(medicine, int(quantity), self.pack_type.get(), self.price.get(),
                           self.strip_price.get(), self.box_price.get())
        # The service reads these two to create the inventory batch.
        item.batch_number = batch
        item.expiry_date = expiry
        return item

    def _remove_line(self) -> None:
        position = self.table.remove_selected()
        if position is not None:
            del self.lines[position]
            self._show_total()

    def _save(self) -> None:
        try:
            purchase = self._read_purchase()
            purchase_id = self.purchases.record_purchase(purchase, self.lines)
        except Exception as error:
            self.error.configure(text=error_text(error))
            return
        if self.status.get() == "Paid":
            self._pay(purchase_id)
        self.on_done()
        self.destroy()

    def _pay(self, purchase_id: int) -> None:
        try:
            self.purchases.pay_in_full(purchase_id, self.user_id, date.today())
        except Exception as error:
            show_error("Payment Not Recorded", "The purchase was saved as Pending, but the payment failed: "
                       f"{error_text(error)}\nUse Record Payment on the purchase to try again.")

    def _read_purchase(self) -> Purchase:
        index = self.supplier_box.widget.current()
        invoice = self.invoice.get().strip()
        purchase_date = self.date_box.widget.get_date()
        if index < 0 or not invoice or not purchase_date:
            raise ValueError("Supplier, Invoice Number and Purchase Date are required.")
        if not self.lines:
            raise ValueError("Add at least one item.")
        return Purchase(self.suppliers[index].supplier_id, self.user_id, invoice, purchase_date, self._total(),
                        "Unpaid")
