import tkinter as tk
from datetime import date
from typing import Callable

from backend.models.supplier_payment import SupplierPayment
from backend.services.supplier_payment_service import SupplierPaymentService
from backend.utils.validators import parse_decimal
from frontend.components.dialogs import Dialog, error_text
from frontend.components.inputs import DateEntry, labeled, make_combo, make_entry
from frontend.helpers import format_money
from frontend.styles.theme import BODY, BOLD, DANGER, MUTED, SURFACE, TEXT

METHODS = ["Cash", "Bank Transfer", "Cheque", "Online"]


class PaymentDialog(Dialog):
    """Records one payment to the supplier for a purchase. Shows total, paid and outstanding."""

    def __init__(self, master: tk.Misc, payments: SupplierPaymentService, purchase_id: int, label: str,
                 user_id: int, on_done: Callable[[], None]):
        super().__init__(master, f"Record Payment - {label}")
        self.payments, self.purchase_id, self.user_id, self.on_done = payments, purchase_id, user_id, on_done
        self.amount, self.method = tk.StringVar(), tk.StringVar(value=METHODS[0])
        self.reference = tk.StringVar()
        self.error = tk.Label(self.body, text="", font=BODY, fg=DANGER, bg=SURFACE, anchor="w", wraplength=400)
        balance = self._load_balance()
        if balance is None:
            return
        self._show_balance(balance)
        self.amount.set(str(balance["outstanding_amount"]))
        self.date_box = labeled(self.body, "Payment Date", lambda p: DateEntry(p, date.today()))
        self.date_box.pack(fill="x", pady=(10, 0))
        labeled(self.body, "Amount", lambda p: make_entry(p, self.amount)).pack(fill="x", pady=(10, 0))
        labeled(self.body, "Method", lambda p: make_combo(p, METHODS, self.method)).pack(fill="x", pady=(10, 0))
        labeled(self.body, "Reference (optional)", lambda p: make_entry(p, self.reference)).pack(fill="x", pady=(10, 0))
        self.error.pack(fill="x", pady=(6, 0))
        self.add_buttons(("Save Payment", self._save, "primary"), ("Cancel", self.destroy, "neutral"))
        self.present()

    def _load_balance(self):
        try:
            balance = self.payments.get_purchase_balance(self.purchase_id)
            if balance is None:
                raise ValueError("Purchase not found.")
        except Exception as error:
            tk.Label(self.body, text=error_text(error), font=BODY, fg=DANGER, bg=SURFACE).pack(fill="x")
            self.add_buttons(("Close", self.destroy, "neutral"))
            self.present()
            return None
        return balance

    def _show_balance(self, balance: dict) -> None:
        lines = [("Total", balance["total_amount"]), ("Paid", balance["paid_amount"]),
                 ("Outstanding", balance["outstanding_amount"])]
        for text, value in lines:
            line = tk.Frame(self.body, bg=SURFACE)
            line.pack(fill="x", pady=1)
            tk.Label(line, text=text, font=BODY, fg=MUTED, bg=SURFACE, width=12, anchor="w").pack(side="left")
            tk.Label(line, text=format_money(value), font=BOLD, fg=TEXT, bg=SURFACE).pack(side="left")

    def _save(self) -> None:
        try:
            payment = self._read_payment()
            self.payments.record_payment(payment)
        except Exception as error:
            self.error.configure(text=error_text(error))
            return
        self.on_done()
        self.destroy()

    def _read_payment(self) -> SupplierPayment:
        payment_date = self.date_box.widget.get_date()
        if not payment_date:
            raise ValueError("Payment Date is required.")
        amount = parse_decimal(self.amount.get().strip())
        return SupplierPayment(self.purchase_id, self.user_id, amount, payment_date, self.method.get(),
                               self.reference.get().strip())
