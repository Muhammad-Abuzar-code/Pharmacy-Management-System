import tkinter as tk
from collections import Counter
from decimal import Decimal, InvalidOperation
from typing import Callable, Optional

from backend.models.customer import Customer
from backend.models.medicine import Medicine
from backend.models.sale import Sale
from backend.models.sale_line import SaleLine
from backend.services.customer_service import CustomerService
from backend.services.inventory_service import InventoryService
from backend.services.sale_service import SaleService, selling_total
from backend.utils.helpers import is_expired, round_money
from frontend.components.buttons import Button
from frontend.components.dialogs import Dialog, error_text
from frontend.components.inputs import labeled, make_combo, make_entry
from frontend.components.tables import LineTable
from frontend.helpers import format_money
from frontend.styles.theme import BODY, DANGER, HEADING, MUTED, PRIMARY, SURFACE, TEXT

PAYMENT_METHODS = ("Cash", "Card")


class NewSaleDialog(Dialog):
    """Builds a sale line by line (quantities are in single units). The discount is a percentage.

    The total shown here is an estimate. SaleService works out the final prices.
    """

    def __init__(self, master: tk.Misc, sales: SaleService, inventory: InventoryService,
                 customers: CustomerService, medicines: list[Medicine], user_id: int,
                 on_done: Callable[[], None]):
        super().__init__(master, "New Sale", width=640)
        self.sales, self.inventory, self.customers = sales, inventory, customers
        self.medicines, self.user_id, self.on_done = medicines, user_id, on_done
        self.lines: list[tuple[Medicine, int]] = []
        self.customer, self.phone = tk.StringVar(), tk.StringVar()
        self.payment, self.discount = tk.StringVar(value=PAYMENT_METHODS[0]), tk.StringVar(value="0")
        self.medicine, self.quantity = tk.StringVar(), tk.StringVar(value="1")
        self._build_details()
        self._build_lines()
        trace = self.discount.trace_add("write", lambda *_: self._show_totals())
        self.total.bind("<Destroy>", lambda _: self.discount.trace_remove("write", trace))
        self.error = tk.Label(self.body, text="", font=BODY, fg=DANGER, bg=SURFACE, anchor="w", wraplength=600)
        self.error.pack(fill="x", pady=(6, 0))
        self.add_buttons(("Complete Sale", self._complete, "primary"), ("Cancel", self.destroy, "neutral"))
        self.present()

    def _build_details(self) -> None:
        details = tk.Frame(self.body, bg=SURFACE)
        details.pack(fill="x")
        fields = [
            ("Customer Name (optional)", lambda p: make_entry(p, self.customer)),
            ("Customer Phone (optional)", lambda p: make_entry(p, self.phone)),
            ("Payment Method", lambda p: make_combo(p, list(PAYMENT_METHODS), self.payment)),
            ("Discount (%)", lambda p: make_entry(p, self.discount)),
        ]
        for index, (text, make) in enumerate(fields):
            details.columnconfigure(index % 2, weight=1, uniform="details")
            labeled(details, text, make).grid(row=index // 2, column=index % 2, sticky="new",
                                              padx=(0, 12) if index % 2 == 0 else 0, pady=(0, 12))

    def _build_lines(self) -> None:
        adder = tk.Frame(self.body, bg=SURFACE)
        adder.pack(fill="x", pady=(4, 8))
        names = [m.name for m in self.medicines]
        picker = labeled(adder, "Medicine", lambda p: make_combo(p, names, self.medicine))
        picker.pack(side="left", anchor="n", fill="x", expand=True, padx=(0, 12))
        self.medicine_box = picker.widget
        self.medicine_box.bind("<<ComboboxSelected>>", lambda _: self._show_available())
        labeled(adder, "Quantity (units)", lambda p: make_entry(p, self.quantity)).pack(side="left", anchor="n",
                                                                                      padx=(0, 12))
        Button(adder, "Add Item", lambda: self._run(self._add_line), "outline", "add").pack(side="left", anchor="s")
        self.available = tk.Label(self.body, text="", font=BODY, fg=PRIMARY, bg=SURFACE, anchor="w")
        self.available.pack(fill="x")
        self._show_available()
        self.table = LineTable(self.body, [("Medicine", 260), ("Qty", 70), ("Price", 100), ("Subtotal", 120)])
        self.table.pack(fill="x", pady=(8, 8))
        footer = tk.Frame(self.body, bg=SURFACE)
        footer.pack(fill="x")
        remove = tk.Label(footer, text="Remove selected item", font=BODY, fg=PRIMARY, bg=SURFACE, cursor="hand2")
        remove.bind("<Button-1>", lambda _: self._remove_line())
        remove.pack(side="left")
        self.total = tk.Label(footer, text="", font=HEADING, fg=TEXT, bg=SURFACE)
        self.total.pack(side="right")
        self._show_totals()

    def _run(self, action: Callable[[], None]) -> None:
        self.error.configure(text="")
        try:
            action()
        except Exception as error:  # validation and service errors are reported inline
            self.error.configure(text=error_text(error))

    def _selected_medicine(self) -> Medicine:
        index = self.medicine_box.current()
        if index < 0:
            raise ValueError("Choose a medicine.")
        return self.medicines[index]

    def _in_stock(self, medicine: Medicine) -> int:
        """Unexpired, unquarantined units on hand, minus what this sale already holds for the medicine."""
        on_hand = 0
        for batch in self.inventory.get_stock(medicine.medicine_id):
            if not is_expired(batch.expiry_date):
                on_hand += batch.total_base_quantity - batch.quarantined_quantity
        held = sum(q for m, q in self.lines if m.medicine_id == medicine.medicine_id)
        return max(0, on_hand - held)

    def _show_available(self) -> None:
        index = self.medicine_box.current()
        held = Counter()
        for medicine, quantity in self.lines:
            held[medicine.medicine_id] += quantity
        try:
            stock = {row.medicine_id: row.sellable for row in self.inventory.get_stock_summary()}
        except Exception as error:
            self.medicine_box.configure(values=[m.name for m in self.medicines])
            if index >= 0:
                self.medicine_box.current(index)
            self.available.configure(text=error_text(error), fg=DANGER)
            return
        remaining = [max(0, stock.get(m.medicine_id, 0) - held[m.medicine_id]) for m in self.medicines]
        self.medicine_box.configure(values=[f"{m.name} ({n} left)" for m, n in zip(self.medicines, remaining)])
        if index < 0:
            self.available.configure(text="Remaining counts are in sellable units.", fg=MUTED)
            return
        self.medicine_box.current(index)
        in_cart = held[self.medicines[index].medicine_id]
        self.available.configure(text=f"Remaining (units): {remaining[index]}     In cart: {in_cart}",
                                 fg=PRIMARY if remaining[index] else DANGER)

    def _add_line(self) -> None:
        medicine = self._selected_medicine()
        raw = self.quantity.get().strip()
        if not raw.isdigit() or int(raw) <= 0:
            raise ValueError("Quantity must be a whole number greater than zero.")
        quantity = int(raw)
        available = self._in_stock(medicine)
        if quantity > available:
            self._show_available()
            raise ValueError(f"Only {available} unit(s) of {medicine.name} are in stock.")
        self.lines.append((medicine, quantity))
        subtotal = selling_total(medicine, quantity)
        price = medicine.selling_price_per_unit
        label = format_money(price) if price * quantity == subtotal else "Pack price"
        self.table.add((medicine.name, quantity, label, format_money(subtotal)))
        self._show_totals()
        self._show_available()

    def _remove_line(self) -> None:
        position = self.table.remove_selected()
        if position is not None:
            del self.lines[position]
            self._show_totals()
            self._show_available()

    def _discount_percent(self) -> Decimal:
        try:
            percent = Decimal(self.discount.get().strip() or "0")
        except InvalidOperation as error:
            raise ValueError("Discount must be a number between 0 and 100.") from error
        if not percent.is_finite() or not 0 <= percent <= 100:
            raise ValueError("Discount must be a number between 0 and 100.")
        return percent

    def _totals(self, percent: Decimal) -> Decimal:
        total = Decimal(0)
        for medicine, quantity in self.lines:
            line = selling_total(medicine, quantity)
            after_discount = line - round_money(line * percent / 100)
            total += after_discount + round_money(after_discount * medicine.tax_percent / 100)
        return round_money(total)

    def _show_totals(self) -> None:
        try:
            self.total.configure(text=f"Total: {format_money(self._totals(self._discount_percent()))}")
        except ValueError:
            self.total.configure(text="Total: —")

    def _complete(self) -> None:
        self._run(self._record)

    def _find_customer(self) -> Optional[int]:
        """Reuse a customer with the same phone, otherwise create one. No name means a walk-in sale."""
        name = self.customer.get().strip()
        if not name:
            return None
        phone = self.phone.get().strip() or None
        if phone:
            for customer in self.customers.search(phone):
                if customer.phone == phone:
                    return customer.customer_id
        return self.customers.add_customer(Customer(name, phone))

    def _record(self) -> None:
        if not self.lines:
            raise ValueError("Add at least one item.")
        percent = self._discount_percent()
        sale = Sale(user_id=self.user_id, subtotal=Decimal(0), total_amount=Decimal(0),
                    payment_method=self.payment.get(), discount=percent, customer_id=self._find_customer())
        lines = [SaleLine(m.medicine_id, quantity_units=q) for m, q in self.lines]
        self.sales.record_sale(sale, lines)
        self.on_done()
        self.destroy()
