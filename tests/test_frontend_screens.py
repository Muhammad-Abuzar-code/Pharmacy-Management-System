"""Behavior tests for the Tkinter screens, driven with fake services (no database, no real login)."""
import tkinter as tk
from datetime import date, timedelta
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from backend.models.inventory_batch import InventoryBatch
from backend.models.medicine import Medicine
from backend.models.sale import Sale
from backend.models.sale_item import SaleItem
from backend.models.supplier import Supplier
from backend.services.report_service import Profit
from frontend import helpers
from frontend.components.charts import nice_step
from frontend.components.dialogs import Field, FormDialog, error_text
from frontend.components.sidebar import Sidebar
from frontend.components.tables import Column, DataTable
from frontend.styles.theme import apply_theme
from frontend.windows.returns.return_window import ReturnDialog
from frontend.windows.sales.new_sale_dialog import NewSaleDialog
from frontend.windows.suppliers.supplier_window import SupplierWindow


@pytest.fixture(scope="module")
def root():
    try:
        window = tk.Tk()
    except tk.TclError:
        pytest.skip("no display available for Tk")
    window.geometry("1000x700+5000+0")  # off-screen so the test run does not flash windows
    apply_theme(window)
    helpers.set_currency_symbol("$")
    yield window
    window.destroy()


def texts(widget: tk.Misc) -> list[str]:
    """Every label text under the widget, for asserting what is on screen."""
    found = [widget.cget("text")] if isinstance(widget, tk.Label) else []
    for child in widget.winfo_children():
        found.extend(texts(child))
    return found


def make_suppliers(count: int) -> list[Supplier]:
    return [Supplier(f"Supplier {i}", "555", "Street", f"Company {i}", "Contact", i) for i in range(1, count + 1)]


def test_data_table_pages_rows_and_reports_range(root):
    table = DataTable(root, [Column("Name", "name")], page_size=7)
    table.set_rows([{"name": f"row {i}"} for i in range(15)])
    assert "Showing 1 to 7 of 15 records" in texts(table)
    table._go_to(3)
    assert "Showing 15 to 15 of 15 records" in texts(table)
    assert "row 14" in texts(table)


def test_data_table_hides_footer_when_everything_fits(root):
    table = DataTable(root, [Column("Name", "name")], page_size=7)
    table.set_rows([{"name": "only"}])
    assert not any(text.startswith("Showing") for text in texts(table))


def test_data_table_shows_empty_message(root):
    table = DataTable(root, [Column("Name", "name")])
    table.set_rows([])
    assert "No records found." in texts(table)


def test_list_page_search_filters_rows(root):
    window = SupplierWindow(root, NS(list_suppliers=lambda: make_suppliers(4)))
    assert len(window.visible) == 4
    window.toolbar.search.entry.delete(0, "end")
    window.toolbar.search.entry.insert(0, "supplier 3")
    window.toolbar.search.entry.configure(fg="#111827")  # as if typed by the user, not the placeholder
    window.show_rows()
    assert [row["name"] for row in window.visible] == ["Supplier 3"]


def test_search_suggestions_follow_filters_and_apply_to_table(root):
    window = SupplierWindow(root, NS(list_suppliers=lambda: make_suppliers(4)))
    window.pack(fill="x")
    window.row_allowed = lambda row: row["name"] != "Supplier 1"
    window.refresh_filters()
    root.update()
    search = window.toolbar.search
    search.entry.focus_force()
    root.update()
    search.entry.insert(0, "supplire")
    search.entry.event_generate("<KeyRelease-e>")
    root.update()
    suggestions = search.suggestions
    assert suggestions.listbox.get(0, "end") == ("Supplier 2", "Supplier 3", "Supplier 4")
    search.entry.event_generate("<Down>")
    search.entry.event_generate("<Return>")
    assert search.query() == "Supplier 3"
    assert [row["name"] for row in window.visible] == ["Supplier 3"]
    assert suggestions.panel is None
    window.destroy()


def test_list_page_shows_message_when_service_fails(root):
    def fail():
        raise NotImplementedError

    window = SupplierWindow(root, NS(list_suppliers=fail))
    assert "This feature is not available yet." in texts(window)


def test_cashier_sidebar_only_offers_dashboard_and_sales(root):
    assert list(Sidebar(root, "cashier", lambda _: None).items) == ["dashboard", "sales"]
    assert list(Sidebar(root, "admin", lambda _: None).items) == [
        "dashboard", "medicines", "sales", "purchases", "suppliers", "reports", "settings",
    ]


def test_nice_step_rounds_up_to_clean_numbers():
    assert nice_step(1200) == 200
    assert nice_step(0) == 100
    assert nice_step(7300) == 2000


def test_form_dialog_reports_missing_required_field(root):
    submitted = []
    dialog = FormDialog(root, "Test", [Field("name", "Name")], submitted.append)
    dialog._submit()
    assert dialog.error.cget("text") == "Name is required."
    assert not submitted
    dialog.destroy()


def test_searchable_category_preserves_choice_and_uses_updated_options(root):
    saved = []
    dialog = FormDialog(root, "Medicine", [Field("category", "Category", "combo", ("Pain", "Vitamins"))],
                        saved.append, {"category": "Pain"})
    box = dialog.combos["category"]
    dialog.focus_force()
    root.update()
    box.event_generate("<Button-1>", x=6, y=6)
    root.update()
    box.editor.insert(0, "zzzz")
    box.editor.event_generate("<KeyRelease-z>")
    root.update()
    assert box.suggestions.listbox.get(0) == "No matches"
    box.editor.event_generate("<Escape>")
    root.update()
    assert box.get() == "Pain"
    assert box.suggestions.panel is None
    dialog.set_options("category", ["Pain", "Vitamins", "Antibiotic"])
    selected = []
    box.bind("<<ComboboxSelected>>", lambda _: selected.append(box.current()))
    box.event_generate("<KeyPress-a>")
    root.update()
    box.editor.insert("end", "ntib")
    box.editor.event_generate("<KeyRelease-b>")
    root.update()
    assert box.suggestions.listbox.get(0, "end") == ("Antibiotic",)
    assert box.get() == "Pain"
    box.suggestions.listbox.event_generate("<Button-1>", x=5, y=5)
    assert selected == [2]
    dialog._submit()
    assert saved == [{"category": "Antibiotic"}]


def test_form_dialog_submits_values_and_closes(root):
    submitted = []
    dialog = FormDialog(root, "Test", [Field("name", "Name"), Field("rx", "Rx", "check")], submitted.append)
    dialog.readers["name"] = lambda: "Aspirin"
    dialog._submit()
    assert submitted == [{"name": "Aspirin", "rx": False}]
    assert not dialog.winfo_exists()


def test_form_dialog_shows_service_error_and_stays_open(root):
    def reject(_values):
        raise ValueError("Price must be positive.")

    dialog = FormDialog(root, "Test", [Field("note", "Note", required=False)], reject)
    dialog._submit()
    assert dialog.error.cget("text") == "Price must be positive."
    assert dialog.winfo_exists()
    dialog.destroy()


def test_error_text_maps_known_errors():
    assert error_text(NotImplementedError()) == "This feature is not available yet."
    assert error_text(ValueError("bad value")) == "bad value"


@pytest.fixture
def sale_setup():
    medicine = Medicine("Paracetamol", 1, 1, D("10.00"), D("10.00"), D("10.00"), manufacturer="Pfizer",
                        medicine_id=1)
    batch = InventoryBatch(1, 1, "B1", date.today() + timedelta(days=90), 5, inventory_batch_id=1)
    expired = InventoryBatch(1, 2, "B0", date.today() - timedelta(days=1), 50, inventory_batch_id=2)
    recorded = []
    sales = NS(record_sale=lambda sale, lines: recorded.append((sale, lines)) or 1)
    inventory = NS(get_stock=lambda _id: [batch, expired],
                   get_stock_summary=lambda: [NS(medicine_id=1, sellable=5 - batch.quarantined_quantity)])
    return medicine, sales, inventory, recorded


def open_sale(root, sale_setup):
    medicine, sales, inventory, recorded = sale_setup
    done = []
    customers = NS(search=lambda text: [], add_customer=lambda customer: 9)
    dialog = NewSaleDialog(root, sales, inventory, customers, [medicine], 3, lambda: done.append(True))
    dialog.medicine_box._choose(0)
    return dialog, recorded, done


def test_sale_shows_remaining_units_on_selection_add_and_remove(root, sale_setup):
    sale_setup[2].get_stock(1)[0].quarantined_quantity = 2
    dialog, _, _ = open_sale(root, sale_setup)
    assert dialog.medicine.get() == "Paracetamol (3 left)"
    assert "Remaining (units): 3" in dialog.available.cget("text")
    dialog.quantity.set("3")
    dialog._add_line()
    assert dialog.medicine.get() == "Paracetamol (0 left)"
    assert "In cart: 3" in dialog.available.cget("text")
    dialog.table.tree.selection_set(dialog.table.tree.get_children()[0])
    dialog._remove_line()
    assert dialog.medicine.get() == "Paracetamol (3 left)"
    assert "In cart: 0" in dialog.available.cget("text")
    dialog.destroy()


def test_new_sale_rejects_quantity_above_unexpired_stock(root, sale_setup):
    dialog, _, _ = open_sale(root, sale_setup)
    dialog.quantity.set("6")  # 5 unexpired units; the expired batch must not count
    dialog._run(dialog._add_line)
    assert "Only 5 unit(s)" in dialog.error.cget("text")
    assert dialog.lines == []
    dialog.destroy()


def test_new_sale_counts_units_already_in_the_cart(root, sale_setup):
    dialog, _, _ = open_sale(root, sale_setup)
    dialog.quantity.set("3")
    dialog._run(dialog._add_line)
    dialog.quantity.set("3")
    dialog._run(dialog._add_line)
    assert "Only 2 unit(s)" in dialog.error.cget("text")
    dialog.destroy()


def test_new_sale_applies_percentage_discount_and_records_sale(root, sale_setup):
    dialog, recorded, done = open_sale(root, sale_setup)
    dialog.quantity.set("4")
    dialog._run(dialog._add_line)
    dialog.discount.set("10")
    dialog.customer.set("  Ali  ")
    dialog._show_totals()
    shown_total = dialog.total.cget("text")
    dialog._complete()
    (sale, lines), = recorded
    assert sale.discount == D("10")  # a percent here; SaleService turns it into an amount
    assert sale.user_id == 3
    assert sale.customer_id == 9
    assert shown_total == "Total: $36.00"  # 4 x 10.00, minus 10%
    assert [(l.medicine_id, l.quantity_units) for l in lines] == [(1, 4)]
    assert done == [True]


def test_new_sale_requires_at_least_one_item(root, sale_setup):
    dialog, recorded, _ = open_sale(root, sale_setup)
    dialog._complete()
    assert dialog.error.cget("text") == "Add at least one item."
    assert not recorded
    dialog.destroy()


@pytest.mark.parametrize("bad", ["-5", "101", "abc", "NaN"])
def test_new_sale_rejects_invalid_discount(root, sale_setup, bad):
    dialog, recorded, _ = open_sale(root, sale_setup)
    dialog.quantity.set("1")
    dialog._run(dialog._add_line)
    dialog.discount.set(bad)
    dialog._complete()
    assert dialog.error.cget("text") == "Discount must be a number between 0 and 100."
    assert not recorded
    dialog.destroy()


def make_sale_item(sale_id, batch_id, units, line_total, discount):
    return SaleItem(sale_id, batch_id, 1, 1, units, D("10.00"), D("10.00"), D("10.00"), line_total,
                    D("0"), quantity_units=units, discount_amount=discount, sale_item_id=11)


def test_return_refunds_price_actually_paid_after_discount(root):
    sale = Sale(1, D("100.00"), D("90.00"), "Card", discount=D("10.00"), sale_id=7)
    items = [make_sale_item(7, 1, 5, D("100.00"), D("10.00"))]  # 5 units, 90.00 paid
    recorded = []
    returns = NS(record_return=lambda sales_return, return_items: recorded.append((sales_return, return_items)) or 1)
    dialog = ReturnDialog(root, returns, sale, items, {1: "Paracetamol"}, 4, lambda: None)
    dialog.item.set("Paracetamol (sold 5)")
    dialog.quantity.set("2")
    dialog._add_line()
    dialog._record()
    (sales_return, return_items), = recorded
    assert sales_return.total_amount == D("36.00")  # 2 of 5 units x 90.00 paid
    assert return_items[0].refund_amount == D("36.00")
    assert return_items[0].sale_item_id == 11
    assert return_items[0].quantity_units == 2
    assert sales_return.sale_id == 7
    assert sales_return.user_id == 4


def test_partial_refund_preview_preserves_rounding_when_a_line_is_removed(root):
    sale = Sale(1, D(10), D(10), "Cash", sale_id=7)
    item = make_sale_item(7, 1, 3, D(10), D(0))
    dialog = ReturnDialog(root, NS(), sale, [item], {1: "Sample"}, 4, lambda: None,
                          previous_returns={11: 1})
    dialog.picker.current(0)
    dialog._add_line()
    dialog._add_line()
    assert dialog.total.cget("text") == "Refund: $6.67"
    tree = dialog.table.tree
    tree.selection_set(tree.get_children()[0])
    dialog._remove_line()
    assert dialog.total.cget("text") == "Refund: $3.34"
    assert tree.item(tree.get_children()[0], "values")[-1] == "$3.34"
    dialog.destroy()


def test_dashboard_recent_sales_names_medicine_from_batch(root, sale_setup):
    from datetime import datetime

    from backend.services.settings_service import AppSettings
    from frontend.windows.dashboard_window import DashboardWindow

    medicine, _, inventory, _ = sale_setup
    sale = Sale(1, D("10.00"), D("10.00"), "Cash", sale_date=datetime.now(), sale_id=1)
    sales = NS(list_sales=lambda: [sale], get_items=lambda _id: [make_sale_item(1, 1, 1, D("10.00"), D("0"))])
    medicines = NS(list_medicines=lambda: [medicine])
    reports = NS(sales_total=lambda *a: D("10.00"), daily_sales=lambda *a: {})
    inventory = NS(get_stock=inventory.get_stock, get_low_stock_alerts=lambda _t: [],
                   get_near_expiry_alerts=lambda _d: [])
    window = DashboardWindow(root, sales, medicines, inventory, reports, AppSettings(), True, lambda _p: None)
    assert "Paracetamol" in texts(window.recent)


def test_return_cannot_exceed_quantity_sold(root):
    sale = Sale(1, D("20.00"), D("20.00"), "Cash", sale_id=8)
    items = [make_sale_item(8, 1, 2, D("20.00"), D("0"))]
    dialog = ReturnDialog(root, NS(record_return=lambda *a: 1), sale, items, {1: "Paracetamol"}, 4, lambda: None)
    dialog.item.set("Paracetamol (sold 2)")
    dialog.quantity.set("3")
    dialog._add_line()
    assert dialog.lines == []
    assert dialog.error.cget("text") == "Quantity must be between 1 and 2."
    dialog.destroy()


def make_login(root, login):
    from frontend.windows.login_window import LoginWindow

    opened = []
    window = LoginWindow(root, NS(login=login), opened.append)
    return window, opened


def test_login_requires_both_fields(root):
    window, opened = make_login(root, lambda *_: pytest.fail("must not call the service"))
    window._submit()
    assert window.error.cget("text") == "Enter your username and password."
    assert not opened


def test_login_shows_friendly_message_for_wrong_password(root):
    from backend.utils.exceptions import InvalidCredentialsError

    def reject(*_):
        raise InvalidCredentialsError

    window, opened = make_login(root, reject)
    window.username.set("jane")
    window.password.set("wrong")
    window._submit()
    assert window.error.cget("text") == "Invalid username or password."
    assert not opened


def test_login_hides_database_details_on_connection_failure(root):
    import pyodbc

    def unreachable(*_):
        raise pyodbc.Error("08001", "[secret server details]")

    window, _ = make_login(root, unreachable)
    window.username.set("jane")
    window.password.set("pw")
    window._submit()
    assert "secret" not in window.error.cget("text")
    assert "database connection" in window.error.cget("text")


def test_login_hands_session_to_callback(root):
    session = object()
    window, opened = make_login(root, lambda username, password: session if (username, password) == ("a", "b") else None)
    window.username.set(" a ")
    window.password.set("b")
    window._submit()
    assert opened == [session]


def button_texts(widget: tk.Misc) -> list[str]:
    """The text drawn on every canvas button under the widget."""
    found = []
    if isinstance(widget, tk.Canvas):
        for item in widget.find_all():
            if widget.type(item) == "text":
                found.append(widget.itemcget(item, "text"))
    for child in widget.winfo_children():
        found.extend(button_texts(child))
    return found


def find_dialog(parent):
    return [w for w in parent.winfo_children() if isinstance(w, tk.Toplevel)][-1]


def test_supplier_history_action_lists_that_suppliers_purchases(root):
    from backend.models.purchase import Purchase

    asked = []

    def list_by_supplier(supplier_id):
        asked.append(supplier_id)
        return [Purchase(supplier_id, 1, "INV-7", date(2026, 1, 5), D("12.50"), "Unpaid", 3)]

    suppliers = [Supplier("Supplier 1", supplier_id=1), Supplier("Supplier 2", supplier_id=2)]
    window = SupplierWindow(root, NS(list_suppliers=lambda: suppliers), NS(list_by_supplier=list_by_supplier))
    window.history(window.visible[1])
    dialog = find_dialog(window)
    assert asked == [2]
    assert dialog.title() == "Purchases from Supplier 2"
    assert "INV-7" not in texts(dialog)  # purchases are rows in a Treeview, not labels
    assert "No purchases from this supplier yet." not in texts(dialog)
    dialog.destroy()


def test_supplier_history_failure_does_not_crash(root, monkeypatch):
    shown = []
    monkeypatch.setattr("frontend.windows.suppliers.supplier_window.show_error", lambda *args: shown.append(args))

    def fail(_id):
        raise NotImplementedError

    window = SupplierWindow(root, NS(list_suppliers=lambda: make_suppliers(1)), NS(list_by_supplier=fail))
    window.history(window.visible[0])
    assert shown == [("Purchase History", "This feature is not available yet.")]


def test_supplier_window_without_purchases_has_no_history_action(root):
    window = SupplierWindow(root, NS(list_suppliers=lambda: make_suppliers(1)))
    assert window.purchases is None


def test_customer_history_dialog_shows_sales_or_empty_message(root):
    from backend.models.customer import Customer
    from frontend.windows.sales.customer_history_dialog import CustomerHistoryDialog

    customer = Customer("Ali Khan", "0300", customer_id=4)
    sale = Sale(1, D("10.00"), D("10.00"), "Cash", sale_date=date(2026, 2, 1), sale_id=9)
    empty = CustomerHistoryDialog(root, customer, [])
    assert "No sales for this customer yet." in texts(empty)
    empty.destroy()
    full = CustomerHistoryDialog(root, customer, [sale])
    assert full.title() == "Sales to Ali Khan"
    full.destroy()


def test_sale_detail_offers_customer_history_only_for_known_customers(root):
    from backend.models.customer import Customer
    from frontend.windows.sales.sale_detail_dialog import SaleDetailDialog

    sale = Sale(1, D("10.00"), D("10.00"), "Cash", sale_date=date(2026, 2, 1), sale_id=9)
    known = SaleDetailDialog(root, sale, [], {}, Customer("Ali", "1", customer_id=4), on_history=lambda: None)
    assert "Customer History" in button_texts(known)
    known.destroy()
    walk_in = SaleDetailDialog(root, sale, [], {}, None, on_history=lambda: None)
    assert "Customer History" not in button_texts(walk_in)
    walk_in.destroy()


class FakePurchasing:
    def purchases_by_supplier(self, session, start, end):
        return [{"supplier_id": 1, "supplier_name": "Acme", "purchase_count": 2,
                 "total": D("150.50"), "paid": D("110.50")}]

    def stock_valuation(self, session):
        row = {"medicine_name": "Aspirin", "sellable_qty": 5, "sellable_value": D("1.50"),
               "expired_value": D("2.00"), "quarantined_value": D("0.50")}
        return {"rows": [row], "sellable_total": D("1.50"), "expired_total": D("2.00"),
                "quarantined_total": D("0.50")}

    def supplier_dues(self, session):
        return [{"supplier_name": "Acme", "purchase_count": 1, "outstanding": D("40.00")}]

    def supplier_aging(self, session):
        row = {"supplier_name": "Acme", "total": D("40.00"), "0-30": D("40.00"), "31-60": D("0"),
               "61-90": D("0"), "over 90": D("0")}
        return [row]


def test_purchasing_section_shows_each_report(root):
    from frontend.windows.reports.purchasing_section import PurchasingSection

    section = PurchasingSection(root, FakePurchasing(), object())
    assert "Pick a date range above." in texts(section)
    section.set_range(date(2026, 1, 1), date(2026, 1, 31))
    assert "Acme" in texts(section)
    assert section.table.rows[0]["balance"] == "$40.00"
    assert "Paid $110.50" in section.total["text"]
    section.select("stock")
    assert "Aspirin" in texts(section)
    assert any("Expired $2.00" in text for text in texts(section))
    section.select("dues")
    assert "$40.00" in texts(section)
    section.select("aging")
    assert "Acme" in texts(section)


def test_purchasing_section_shows_service_error_in_table(root):
    from frontend.windows.reports.purchasing_section import PurchasingSection

    class Broken(FakePurchasing):
        def stock_valuation(self, session):
            raise PermissionError("Admins only.")

    section = PurchasingSection(root, Broken(), object())
    section.select("stock")
    assert "Admins only." in texts(section)


def test_reports_window_feeds_its_date_range_to_purchasing_reports(root):
    from frontend.windows.reports.reports_window import ReportsWindow

    reports = NS(profit_for_range=lambda *a: Profit(D("10"), D("3")))
    window = ReportsWindow(root, reports, FakePurchasing(), object())
    sections = window.pack_slaves()
    assert sections.index(window.summary.master) < sections.index(window.sales_section) < sections.index(window.purchasing_section)
    window.profit_start.set_date(date(2024, 2, 1))
    window.profit_end.set_date(date(2024, 2, 29))
    window.show_profit()
    window.use_dates.invoke()
    assert window.applied == (date(2024, 2, 1), date(2024, 2, 29))
    assert window.purchasing_section.end == window.sales_section.end == date(2024, 2, 29)
    window.purchasing_section.select("stock")
    assert "All dates" in window.purchasing_section.range_label["text"]
    window.purchasing_section.select("supplier")
    assert "29 Feb 2024" in window.purchasing_section.range_label["text"]
    assert "Acme" in texts(window.purchasing_section)
    assert ReportsWindow(root, reports).purchasing_section is None


def test_preview_payments_update_purchase_status():
    from backend.models.supplier_payment import SupplierPayment
    from dev.preview import PURCHASES, SUPPLIERS, MemPayments

    payments = MemPayments(PURCHASES, SUPPLIERS)
    assert payments.get_purchase_balance(2)["outstanding_amount"] == D("1820")
    with pytest.raises(ValueError):
        payments.record_payment(SupplierPayment(2, 1, D("9999"), date.today(), "Cash"))
    payments.record_payment(SupplierPayment(2, 1, D("20"), date.today(), "Cash"))
    assert PURCHASES[1].payment_status == "Partial"
    payments.record_payment(SupplierPayment(2, 1, D("1800"), date.today(), "Cash"))
    assert PURCHASES[1].payment_status == "Paid"
    assert payments.list_outstanding_purchases() == []
    PURCHASES[1].payment_status = "Unpaid"  # leave the shared sample data as it was


def test_medicine_window_counts_sellable_stock_from_real_batches(root):
    from frontend.windows.medicines.medicine_window import MedicineWindow

    medicine = Medicine("Panadol", 1, 1, D("1"), D("1"), D("1"), minimum_stock=5, medicine_id=1)
    soon = date.today() + timedelta(days=90)
    batches = [InventoryBatch(1, 1, "B1", soon, 10, quarantined_quantity=4, inventory_batch_id=1),
               InventoryBatch(1, 2, "B2", date.today() - timedelta(days=1), 50, inventory_batch_id=2)]
    medicines = NS(list_medicines=lambda: [medicine])
    categories = NS(list_categories=lambda: [])
    inventory = NS(get_stock=lambda _id: batches)
    window = MedicineWindow(root, medicines, categories, inventory)
    assert window.rows[0]["level"] == "In Stock"  # 10 - 4 quarantined = 6 unexpired, minimum is 5
    assert "6" in texts(window.table.body)
    assert "Stock" not in [b.text for b in window.toolbar.winfo_children() if hasattr(b, "text")]


def test_medicine_row_opens_selected_details(root):
    from frontend.windows.medicines.medicine_window import MedicineWindow

    first = Medicine("First", 1, 1, D("1"), D("1"), D("1"), medicine_id=1)
    second = Medicine("Second", 10, 5, D("2"), D("20"), D("100"), category_id=3,
                      manufacturer="Acme", tax_percent=D("5"), prescription_required=True, medicine_id=2)
    batch = InventoryBatch(2, 1, "B1", date.today() + timedelta(days=30), 123)
    window = MedicineWindow(root, NS(list_medicines=lambda: [first, second]),
                            NS(list_categories=lambda: [NS(category_id=3, name="Pain")]),
                            NS(get_stock=lambda mid: [batch] if mid == 2 else []))
    window.pack()
    root.update()
    assert [c.key for c in window.table.columns] == ["name", "manufacturer", "category", "on_hand", "level"]
    assert "0" in texts(window.table.body)
    line = window.table.body.winfo_children()[2]
    assert texts(line) == ["Second", "Acme", "Pain", "123"]
    from tkinter.font import Font
    name = line.winfo_children()[0]
    assert Font(font=name.cget("font")).actual("weight") == "bold"
    assert name.cget("fg") != line.winfo_children()[1].cget("fg")
    line.winfo_children()[0].event_generate("<Button-1>")
    dialog = root.grab_current()
    values = texts(dialog.body)
    assert "First" not in values
    for value in ("Acme", "Second", "Pain", "5%", "Yes", "2 strips, 3 units", helpers.format_money(D("100"))):
        assert value in values
    assert values[values.index("Number of Boxes Available") + 1] == "2"
    assert values[values.index("Remaining (units)") + 1] == "123"
    dialog.destroy()
    window.destroy()


def test_medicine_stock_filters_work_with_search(root):
    from frontend.windows.medicines.medicine_window import MedicineWindow

    meds = [Medicine(f"Sample {i}", 1, 1, D("1"), D("1"), D("1"), minimum_stock=5, medicine_id=i)
            for i in (1, 2, 3)]
    inventory = NS(get_stock=lambda mid: [InventoryBatch(mid, mid, "B", date.today(), [0, 2, 8][mid-1])])
    page = MedicineWindow(root, NS(list_medicines=lambda: meds), NS(list_categories=list), inventory)
    buttons = {b["text"]: b for b in widgets(page.summary, tk.Radiobutton)}
    for title, mid in (("Out of Stock", 1), ("Low Stock", 2), ("In Stock", 3)):
        buttons[title].invoke()
        assert [row["name"] for row in page.visible] == [f"Sample {mid}"]
        assert page.count["text"] == "1 record"
    page.toolbar.search._choose(0)
    buttons["All"].invoke()
    assert [row["name"] for row in page.visible] == ["Sample 3"]
    page.destroy()


def make_stock_inventory(calls):
    batch = InventoryBatch(1, 1, "B1", date.today() + timedelta(days=90), 20, quarantined_quantity=5,
                           inventory_batch_id=7)
    row = NS(medicine_id=1, medicine_name="Panadol", boxes=1, strips=2, units=3, sellable=15, quarantined=5)
    return NS(get_stock_summary=lambda: [row], get_stock=lambda _id: [batch],
              get_expired_stock=lambda: [batch],
              quarantine=lambda *a: calls.append(("quarantine",) + a[1:]),
              dispose=lambda *a: calls.append(("dispose",) + a[1:]))


def test_stock_window_lists_summary_and_opens_batches(root):
    from frontend.windows.inventory.stock_window import BatchDialog, StockWindow

    calls = []
    window = StockWindow(root, make_stock_inventory(calls), object())
    assert "Panadol" in texts(window.table)
    assert window.table.rows[0]["quarantined"] == 5
    assert "Remaining (units)" in texts(window.table)
    assert "15" in texts(window.table.body)
    dialog = BatchDialog(window, "Batches", lambda: make_stock_inventory(calls).get_stock(1),
                         make_stock_inventory(calls), object(), window.names, window.load)
    assert dialog.table.rows[0]["status"] == "Quarantined"
    assert dialog.table.rows[0]["total"] == 20
    assert dialog.table.rows[0]["remaining"] == 15
    expired = InventoryBatch(1, 1, "Old", date.today() - timedelta(days=1), 20)
    assert dialog._row(expired)["remaining"] == 0
    dialog.destroy()
    window.destroy()


def test_batch_dialog_action_calls_service_and_rejects_bad_quantity(root):
    from frontend.windows.inventory.stock_window import BatchDialog

    calls = []
    inventory = make_stock_inventory(calls)
    session = object()
    dialog = BatchDialog(root, "Batches", lambda: inventory.get_stock(1), inventory, session, {1: "Panadol"},
                         lambda: calls.append("changed"))
    dialog.run("quarantine", 7, {"quantity": "3", "reason": "damaged"})
    assert calls == [("quarantine", 7, 3, "damaged"), "changed"]
    with pytest.raises(ValueError, match="whole number"):
        dialog.run("dispose", 7, {"quantity": "abc", "reason": "x"})
    dialog.destroy()


def test_reports_window_shows_sales_reports_for_the_range(root):
    from backend.models.detail import SalesRow
    from frontend.windows.reports.reports_window import ReportsWindow

    asked = []

    def sales_by(group, start, end):
        asked.append(group)
        return [SalesRow("Panadol", D("100"), D("20"))]

    reports = NS(profit_for_range=lambda *a: Profit(D("10"), D("3")), sales_by=sales_by,
                 returns_summary=lambda *a: {"returns_count": 2, "units_returned": 3, "refund_total": D("20")})
    window = ReportsWindow(root, reports)
    assert asked == ["medicine"]
    assert window.sales_section.table.rows[0]["net"] == "$80.00"
    window.sales_section.select("cashier")
    assert asked[-1] == "cashier"
    assert "2 returns (3 units)" in window.sales_section.total["text"]
    assert "After refunds $80.00" in window.sales_section.total["text"]


def test_profit_calendar_choices_are_independent_of_report_range(root):
    from frontend.windows.reports.reports_window import ReportsWindow

    requests = []

    def profit(start, end):
        requests.append((start, end))
        return Profit(D("10"), D("11"))

    reports = NS(profit_for_range=profit, sales_by=lambda *args: [],
                 returns_summary=lambda *args: {"returns_count": 0, "units_returned": 0})
    window = ReportsWindow(root, reports)
    applied = requests[-1]
    window.day.set_date(date(2024, 2, 29))
    window.select_period("Day")
    assert requests[-1] == (date(2024, 2, 29),) * 2
    window.select_period("Week")
    assert requests[-1] == (date(2024, 2, 26), date(2024, 3, 3))
    window.year.set("2024")
    window.month.current(1)
    window.select_period("Month")
    assert requests[-1] == (date(2024, 2, 1), date(2024, 2, 29))
    window.select_period("Year")
    assert requests[-1] == (date(2024, 1, 1), date(2024, 12, 31))
    assert window.amounts[-1]["text"] == helpers.format_money(D("-1"))
    window.year.set("bad")
    window.show_profit()
    assert all(label["text"] == "—" for label in window.amounts)
    assert window.use_dates["state"] == "disabled"
    window.select_period("Custom range")
    assert requests[-1] == applied
    assert window.sales_section.start == applied[0]
    window.profit_start.set_date(date(2024, 2, 28))
    window.profit_end.set_date(date(2024, 3, 1))
    window.check.command()
    assert requests[-1] == (date(2024, 2, 28), date(2024, 3, 1))
    assert "3 days" in window.period_note["text"]
    assert window.applied == applied
    window.select_period("Month")
    window.select_period("Custom range")
    assert requests[-1] == (date(2024, 2, 28), date(2024, 3, 1))
    window.profit_end.set_date(date(2024, 2, 28))
    window.show_profit()
    assert requests[-1] == (date(2024, 2, 28),) * 2
    assert "1 day" in window.period_note["text"]
    count = len(requests)
    for end in (None, date(2024, 2, 27), date.max):
        window.profit_end.set_date(end)
        window.show_profit()
        assert all(label["text"] == "—" for label in window.amounts)
    assert len(requests) == count
    window.destroy()


def test_medicine_form_saves_all_packaging_and_price_fields(root):
    from frontend.windows.medicines.medicine_window import MedicineWindow

    saved = []
    medicines = NS(list_medicines=lambda: [], add_medicine=lambda m: saved.append(m) or 1)
    categories = NS(list_categories=lambda: [NS(name="Pain", category_id=4)])
    window = MedicineWindow(root, medicines, categories, NS(get_stock=lambda _id: []))
    values = {"name": "Panadol", "manufacturer": "", "category": "Pain", "min_stock": "20", "units_per_strip": "10",
              "strips_per_box": "5", "price_unit": "2.50", "price_strip": "", "price_box": "",
              "prescription": False}
    window._save(values, None)
    medicine = saved[0]
    assert (medicine.units_per_strip, medicine.strips_per_box, medicine.category_id) == (10, 5, 4)
    assert medicine.selling_price_per_unit == D("2.50")
    assert medicine.selling_price_per_strip == D("25.00")  # blank strip price = unit price x 10
    assert medicine.selling_price_per_box == D("125.00")  # blank box price = strip price x 5
    assert medicine.tax_percent == D("0")
    with pytest.raises(ValueError, match="Units per Strip"):
        window._save({**values, "units_per_strip": "0"}, None)
    with pytest.raises(ValueError, match="Price per Unit"):
        window._save({**values, "price_unit": "-1"}, None)


def test_purchase_prices_and_click_details(root):
    from backend.models.detail import NamedItem
    from frontend.windows.purchases.new_purchase_dialog import NewPurchaseDialog
    from frontend.windows.purchases.purchase_window import PurchaseWindow

    med = Medicine("Sample", 10, 5, D("3"), D("28"), D("125"), medicine_id=4)
    suppliers = make_suppliers(1)
    dialog = NewPurchaseDialog(root, None, suppliers, [med], 1, lambda: None, boxes=2)
    dialog.batch.set("XYZ")
    dialog.expiry_box.widget.set_date(date.today() + timedelta(days=50))
    dialog.box_price.set("80")
    dialog.supplier_box.widget.current(0)
    dialog.invoice.set("Invoice001")
    dialog.date_box.widget.set_date(date.today())
    dialog._add_line()
    item = dialog.lines[0]
    assert item.prices() == (D("1.6"), D("16"), D("80"))
    assert item.line_total == D("160") and item.total_base_quantity == 100
    assert med.selling_price_per_box == D("125")
    purchase = dialog._read_purchase()
    purchase.purchase_id = 1
    dialog.destroy()
    purchases = NS(search_purchases=lambda *args: [purchase],
                   get_named_items=lambda key: [NamedItem(item, med.name, item.batch_number, item.expiry_date)])
    window = PurchaseWindow(root, purchases, NS(list_suppliers=lambda: suppliers), None, None, 1)
    assert len(window.table.columns) == 5
    window.table.on_row_click(window.rows[0])
    details = next(w for w in window.winfo_children() if isinstance(w, tk.Toplevel))
    labels = texts(details)
    assert any("XYZ" in label for label in labels)
    for price in item.prices():
        assert any(helpers.format_money(price, 4) in label for label in labels)
    details.destroy()


def widgets(parent, kind):
    for child in parent.winfo_children():
        if isinstance(child, kind):
            yield child
        if not isinstance(child, tk.Toplevel):
            yield from widgets(child, kind)


def click(parent, caption):
    from frontend.components.buttons import Button

    parent.update()
    for button in widgets(parent, Button):
        if caption in button_texts(button):
            assert button.winfo_viewable(), caption
            button.event_generate("<ButtonPress-1>", x=10, y=10)
            button.event_generate("<ButtonRelease-1>", x=10, y=10)
            return
    for label in widgets(parent, tk.Label):
        if label.cget("text").startswith(caption) and label.bind("<Button-1>"):
            label.event_generate("<Button-1>")
            return
    pytest.fail(f"Missing control {caption}")


def row_action(page, icon, index=0):
    from frontend.components.buttons import IconButton
    from frontend.components.icons import ICONS

    page.update()
    buttons = [b for b in widgets(page.table, IconButton) if b.cget("text") == ICONS[icon][1]]
    buttons[index].event_generate("<Button-1>")


def fill(form, **values):
    for key, value in values.items():
        if key in form.combos:
            form.combos[key].set(value)
        else:
            label = next(field.label for field in form.fields if field.key == key)
            field = next(w for w in widgets(form.body, tk.Label) if w.cget("text") == label)
            siblings = field.master.winfo_children()
            entry = siblings[siblings.index(field) + 1]
            entry.delete(0, "end")
            entry.insert(0, value)


@pytest.fixture
def desktop(root, tmp_path, monkeypatch):
    """Drive real Tk callbacks with isolated preview accounts, settings and sample inventory."""
    from tkinter import messagebox
    from unittest.mock import Mock
    from backend.config.settings import Settings
    from backend.models.user import User
    from dev import preview
    from frontend.windows.main_window import MainWindow

    monkeypatch.setattr(Settings, "APP_MODE", "standalone")
    auth = preview.PreviewAuth(tmp_path / "accounts.db")
    auth.create_first_account(User("admin", "", "admin", "Manager"), "Example8!")
    session = auth.login("admin", "Example8!")
    monkeypatch.setattr(preview, "PreviewAuth", lambda: auth)
    monkeypatch.setattr(preview, "tempfile", NS(gettempdir=lambda: tmp_path))
    services = preview.fake_services(session.connection)
    failures = []
    monkeypatch.setattr(root, "report_callback_exception", lambda kind, error, tb: failures.append(error))
    monkeypatch.setattr(messagebox, "showerror", lambda title, text: failures.append((title, text)))
    monkeypatch.setattr(messagebox, "showinfo", Mock())
    monkeypatch.setattr(messagebox, "askyesno", lambda *args: True)
    shell = MainWindow(root, session, services, Mock())
    shell.pack(fill="both", expand=True)
    root.update()
    try:
        yield shell
    finally:
        shell.destroy()
        auth.logout(session)
        helpers.set_currency_symbol("$")
        assert not failures


def navigate(shell, name):
    shell.sidebar.items[name].event_generate("<Button-1>")
    shell.update()
    assert shell.sidebar.items[name].active
    return shell.current_page


def test_record_tables_highlight_open_and_reset_filters(desktop):
    from frontend.components.tables import ROW_HOVER

    sales = navigate(desktop, "sales")
    sales._apply_filter(dict(sales.defaults, payment="Cash"))
    sales.update()
    assert sales.clear_filters.winfo_ismapped()
    assert all(r["payment"] == "Cash" for r in sales.visible)
    sales.clear_filters.invoke()
    assert sales.visible == sales.rows
    line = sales.table.body.winfo_children()[0]
    sales.update()
    line.event_generate("<Enter>")
    assert line["bg"] == ROW_HOVER
    line.focus_force()
    sales.update()
    line.event_generate("<Return>")
    click(find_dialog(sales), "Close")
    suppliers = navigate(desktop, "suppliers")
    click(suppliers.table, "History")
    click(find_dialog(suppliers), "Close")
    purchases = navigate(desktop, "purchases")
    purchases._apply_filter(dict(purchases.defaults, status="Pending"))
    purchases.clear_filters.invoke()
    assert purchases.visible == purchases.rows


def test_desktop_inventory_and_medicine_actions(desktop, tmp_path, monkeypatch):
    from tkinter import filedialog

    page = navigate(desktop, "medicines")
    path = tmp_path / "medicines.csv"
    monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **kwargs: str(path))
    click(page, "Export CSV")
    assert "Paracetamol" in path.read_text(encoding="utf-8-sig")
    click(page, "Stock")
    stock = find_dialog(page)
    click(stock, "Expired Stock")
    click(find_dialog(stock), "Close")
    row_action(stock, "view")
    batches = find_dialog(stock)
    for icon, qty in [("lock", "3"), ("undo", "1"), ("delete", "1"), ("edit", "25")]:
        row_action(batches, icon)
        form = find_dialog(batches)
        if icon == "lock":
            fill(form, quantity="-1", reason="Invalid")
            click(form, "Confirm")
            assert form.error.cget("text")
        if icon == "edit":
            fill(form, quantity="0", reason="Below held quantity")
            click(form, "Confirm")
            assert form.error.cget("text")
        fill(form, quantity=qty, reason="Counted")
        click(form, "Confirm")
        assert not form.winfo_exists()
    click(batches, "Close")
    click(stock, "Close")
    assert page.rows[0]["on_hand"] == 524
    click(page.table, "Paracetamol")
    click(find_dialog(page), "Edit")
    form = find_dialog(page)
    fill(form, manufacturer="Updated")
    click(form, "Save")
    assert page.rows[0]["manufacturer"] == "Updated"
    click(page.table, "Paracetamol")
    click(find_dialog(page), "Delete")
    click(page, "Inactive / Active")
    assert [r["name"] for r in page.rows] == ["Paracetamol"]
    click(page.table, "Paracetamol")
    click(find_dialog(page), "Reactivate")
    click(page, "Inactive / Active")
    assert len(page.rows) == 4


def test_desktop_purchase_to_payment(desktop):
    page = navigate(desktop, "purchases")
    click(page, "New Purchase")
    dialog = find_dialog(page)
    click(dialog, "Save Purchase")
    assert dialog.error.cget("text")
    dialog.supplier_box.widget.current(0)
    dialog.medicine_box.widget.current(0)
    dialog.invoice.set("TEST-1")
    dialog.expiry_box.widget.set_date(date.today() + timedelta(days=90))
    for attempt in range(2):
        dialog.batch.set("B99")
        dialog.price.set("30")
        click(dialog, "Add Item")
        assert len(dialog.lines) == 1, dialog.error.cget("text")
        if not attempt:
            remove_selected(dialog)
    click(dialog, "Save Purchase")
    click(page, "Filter")
    form = find_dialog(page)
    fill(form, status="Pending")
    click(form, "Apply")
    click(page.table, "TEST-1")
    click(find_dialog(page), "Record Payment")
    payment = find_dialog(page)
    payment.amount.set("31")
    click(payment, "Save Payment")
    assert payment.error.cget("text")
    payment.amount.set("30")
    click(payment, "Save Payment")
    assert not payment.winfo_exists()
    assert all(r["invoice"] != "TEST-1" for r in page.visible)
    assert page.rows[-1]["status"] == "Paid"


def remove_selected(dialog):
    tree = dialog.table.tree
    tree.selection_set(tree.get_children()[0])
    click(dialog, "Remove selected item")
    assert not dialog.lines


def test_desktop_sale_receipt_history_and_return(desktop):
    from unittest.mock import Mock

    desktop.services.receipts = Mock()
    page = navigate(desktop, "sales")
    click(page, "Filter")
    click(find_dialog(page), "Apply")
    click(page, "New Sale")
    sale = find_dialog(page)
    sale.customer.set("New customer")
    sale.phone.set("03001234567")
    sale.medicine_box.current(0)
    sale.quantity.set("2")
    click(sale, "Add Item")
    remove_selected(sale)
    click(sale, "Add Item")
    sale.discount.set("20")
    assert sale.lines, sale.error.cget("text")
    assert sale.total.cget("text") == "Total: " + helpers.format_money(D("0.80"))
    click(sale, "Complete Sale")
    assert not sale.winfo_exists()
    row_action(page, "view")
    details = find_dialog(page)
    click(details, "Print")
    desktop.services.receipts.print_receipt.assert_called_once()
    click(details, "Customer History")
    click(desktop.grab_current(), "Close")
    assert desktop.grab_current() == details
    click(details, "Return Items")
    refund = find_dialog(page)
    refund.picker.current(0)
    click(refund, "Add")
    remove_selected(refund)
    next(widgets(refund, tk.Checkbutton)).invoke()
    click(refund, "Add")
    click(refund, "Record Return")
    assert not refund.winfo_exists()
    assert desktop.services.inventory.get_stock(1)[0].quarantined_quantity == 1
    row_action(page, "undo")
    again = find_dialog(page)
    again.picker.current(0)
    assert "1 left to return" in again.item.get()
    again.quantity.set("2")
    click(again, "Add")
    assert not again.lines and "between 1 and 1" in again.error.cget("text")
    click(again, "Cancel")


def test_desktop_dashboard_and_reports(desktop):
    desktop.current_page.settings.expiry_alert_days = 75
    for index in (2, 3):
        page = desktop.current_page
        page.cards[index].event_generate("<Button-1>")
        alert = find_dialog(page)
        if index == 3:
            assert alert.table.rows[0]["status"] == "Expiring Soon"
        click(alert, "Close")
    for index, name in enumerate(("medicines", "sales")):
        page = navigate(desktop, "dashboard")
        page.cards[index].event_generate("<Button-1>")
        assert desktop.sidebar.items[name].active
    click(navigate(desktop, "dashboard"), "View all sales")
    assert desktop.sidebar.items["sales"].active
    reports = navigate(desktop, "reports")
    links = {b["text"]: b for b in widgets(reports.title_label, tk.Button)}
    assert list(links) == ["Profit", "Sales", "Purchases"]
    links["Purchases"].invoke()
    assert desktop.area.canvas.yview()[0] > 0
    links["Profit"].invoke()
    assert desktop.area.canvas.yview()[0] == 0
    reports.start_entry.set_date(date.today() + timedelta(days=1))
    click(reports, "Generate Report")
    assert "after" in reports.error.cget("text")
    reports.start_entry.set_date(date.today() - timedelta(days=10))
    click(reports, "Generate Report")
    assert not reports.error.winfo_manager()
    for section in (reports.sales_section, reports.purchasing_section):
        for tab in list(widgets(section, tk.Radiobutton)):
            tab.invoke()
            assert section.current.get() == tab.cget("value")
            assert section.note.cget("text"), texts(section)
    for tab in widgets(reports.controls.master, tk.Radiobutton):
        tab.invoke()
        click(reports, "Check Profit")
        assert reports.checked_dates, reports.period_note.cget("text")
    reports.select_period("Custom range")
    reports.profit_start.set_date(date.today() - timedelta(days=10))
    reports.profit_end.set_date(date.today())
    click(reports, "Check Profit")
    assert len(reports.amounts) == 3
    assert "Daily breakdown" not in texts(reports.summary.master)
    assert not list(widgets(reports.summary.master, DataTable))
    reports.profit_start.set_date(date(2001, 1, 1))
    reports.profit_end.set_date(date(2001, 1, 2))
    click(reports, "Check Profit")
    assert reports.amounts[-1]["text"] == helpers.format_money(D("0"))


def test_desktop_supplier_category_and_new_medicine(desktop):
    from unittest.mock import Mock

    page = navigate(desktop, "suppliers")
    suppliers = page.suppliers
    suppliers.add_supplier, suppliers.update_supplier, suppliers.delete_supplier = Mock(), Mock(), Mock()
    click(page, "Add Supplier")
    form = find_dialog(page)
    click(form, "Save")
    assert form.error.cget("text")
    fill(form, name="Supply", contact="Ali")
    click(form, "Save")
    suppliers.add_supplier.assert_called_once()
    row_action(page, "view")
    click(find_dialog(page), "Close")
    row_action(page, "edit")
    click(find_dialog(page), "Save")
    suppliers.update_supplier.assert_called_once()
    row_action(page, "delete")
    suppliers.delete_supplier.assert_called_once()
    page = navigate(desktop, "medicines")
    categories = page.categories
    categories.add_category, categories.update_category, categories.delete_category = Mock(), Mock(), Mock()
    click(page, "Add New Medicine")
    form = find_dialog(page)
    click(form, "Manage categories")
    manager = find_dialog(form)
    click(manager, "Add Category")
    add = find_dialog(manager)
    fill(add, name="Sample")
    click(add, "Save")
    categories.add_category.assert_called_once()
    row_action(manager, "edit")
    click(find_dialog(manager), "Save")
    categories.update_category.assert_called_once()
    row_action(manager, "delete")
    categories.delete_category.assert_called_once()
    click(manager, "Close")
    fill(form, name="New product", category="Analgesic", min_stock="1", price_unit="1", boxes="2")
    next(widgets(form, tk.Checkbutton)).invoke()
    click(form, "Save")
    page.update()
    assert page.rows[-1]["name"] == "New product"
    purchase = find_dialog(page)
    assert purchase.quantity.get() == "2" and purchase.pack_type.get() == "Box"
    click(purchase, "Cancel")


def test_desktop_settings_users_and_menu(desktop, monkeypatch, tmp_path):
    from tkinter import filedialog
    from unittest.mock import Mock
    from frontend.components.navbar import Navbar

    page = navigate(desktop, "settings")
    assert page.backup is None
    click(page, "Back Up Now")
    click(page, "Restore")
    desktop.on_logout.assert_not_called()
    page.backup = Mock()
    monkeypatch.setattr(filedialog, "askdirectory", lambda **kw: str(tmp_path))
    monkeypatch.setattr(filedialog, "askopenfilename", lambda **kw: str(tmp_path / "test.bak"))
    click(page, "Back Up Now")
    page.backup.backup_to_folder.assert_called_once()
    page.vars["pharmacy_name"].set("Test pharmacy")
    page.vars["low_stock_threshold"].set("0")
    page.vars["expiry_alert_days"].set("0")
    next(widgets(page, tk.Checkbutton)).invoke()
    click(page, "Save Changes")
    assert page.settings_service.load().pharmacy_name == "Test pharmacy"
    assert page.settings_service.load().low_stock_threshold == 0
    assert page.settings_service.load().expiry_alert_days == 0
    click(page, "Manage Users")
    users = find_dialog(page)
    click(users, "Add User")
    form = find_dialog(users)
    fill(form, name="Staff", username="staff", password="Example8!")
    click(form, "Save")
    assert len(users.table.rows) == 2
    row_action(users, "edit", 1)
    edit = find_dialog(users)
    fill(edit, counter="bad")
    click(edit, "Save")
    assert edit.error.cget("text")
    fill(edit, counter="7")
    click(edit, "Save")
    assert users.table.rows[1]["user"].counter_no == 7
    for expected in ("Inactive", "Active"):
        row_action(users, "power", 1)
        assert users.table.rows[1]["status"] == expected
    click(users, "Close")
    click(page, "Change Password")
    change = find_dialog(page)
    fill(change, old="Example8!", new=" Password9! ", confirm="Password9!")
    click(change, "Change Password")
    assert "match" in change.error.cget("text")
    fill(change, confirm=" Password9! ")
    click(change, "Change Password")
    assert not change.winfo_exists()
    menu = next(widgets(desktop, Navbar)).menu
    menu.invoke(0)
    click(find_dialog(desktop), "Cancel")
    menu.invoke(2)
    desktop.on_logout.assert_called_once()
    click(page, "Restore")
    page.backup.restore_from_file.assert_called_once()
    assert desktop.on_logout.call_count == 2


def test_exact_customer_phone_only(root, sale_setup):
    dialog, _, _ = open_sale(root, sale_setup)
    dialog.customer.set("Ali")
    dialog.phone.set("1234")
    dialog.customers.search = lambda _: [NS(phone="12345", customer_id=2)]
    assert dialog._find_customer() == 9
    dialog.customers.search = lambda _: [NS(phone="1234", customer_id=3)]
    assert dialog._find_customer() == 3
    dialog.destroy()


def test_desktop_lookup_errors_leave_page_usable(desktop, monkeypatch):
    from tkinter import messagebox
    from unittest.mock import Mock

    alert = Mock()
    monkeypatch.setattr(messagebox, "showerror", alert)
    page = navigate(desktop, "purchases")
    page.suppliers.list_suppliers = Mock(side_effect=ValueError("Suppliers unavailable"))
    click(page, "Filter")
    alert.assert_called_with("Filter Purchases", "Suppliers unavailable")
    page = navigate(desktop, "medicines")
    page.categories.list_categories = Mock(side_effect=ValueError("Categories unavailable"))
    click(page, "Add New Medicine")
    alert.assert_called_with("Add New Medicine", "Categories unavailable")
    page.load()
    assert not page.visible
    assert "Categories unavailable" in texts(page.table)


def test_account_buttons_and_cashier_navigation(root, desktop, monkeypatch):
    from unittest.mock import Mock
    from backend.config.settings import Settings
    from frontend.windows.first_account_window import FirstAccountWindow
    from frontend.windows.login_window import LoginWindow
    from frontend.windows.main_window import MainWindow
    from frontend.windows.users.user_window import UserWindow

    auth, done, back = Mock(), Mock(), Mock()
    desktop.pack_forget()
    for cancel in (None, back):
        account = FirstAccountWindow(root, auth, done, on_cancel=cancel)
        account.pack(fill="both", expand=True)
        if cancel:
            click(account, "Back to Sign In")
            back.assert_called_once()
        else:
            click(account, "Create Account")
            assert account.error.cget("text")
            for entry, text in zip(account.entries.values(), ("Staff", "staff", "Password8!", "Password8!")):
                entry.insert(0, text)
            click(account, "Create Account")
            auth.create_first_account.assert_called_once()
        account.destroy()
    login = LoginWindow(root, auth, done, back)
    login.pack(fill="both", expand=True)
    click(login, "Create Cashier Account")
    login.username.set("staff")
    login.password.set("Password8!")
    click(login, "Sign In")
    auth.login.assert_called_once_with("staff", "Password8!")
    login.destroy()
    session = NS(user=NS(role="cashier", user_id=2, full_name="Staff"))
    shell = MainWindow(root, session, desktop.services, back)
    shell.pack(fill="both", expand=True)
    root.update()
    assert list(shell.sidebar.items) == ["dashboard", "sales"]
    for restricted in ("medicines", "purchases", "suppliers", "reports", "settings"):
        dashboard = shell.current_page
        with pytest.raises(PermissionError):
            shell.show(restricted)
        assert shell.current_page is dashboard and dashboard.winfo_exists()
    page = navigate(shell, "sales")
    with pytest.raises(PermissionError):
        page.start_return(page.rows[0])
    row_action(page, "view")
    details = find_dialog(page)
    assert "Return Items" not in button_texts(details)
    click(details, "Close")
    click(page, "New Sale")
    click(find_dialog(page), "Cancel")
    shell.destroy()
    monkeypatch.setattr(Settings, "APP_MODE", "client")
    request = Mock()
    monkeypatch.setattr("frontend.windows.users.user_window.request_cashier", request)
    users = UserWindow(root, desktop.services.auth, desktop.session)
    click(users, "Add Cashier")
    form = find_dialog(users)
    fill(form, name="Staff", username="staff", password="Password8!", approval="AdminPass")
    click(form, "Save")
    request.assert_called_once()
    click(users, "Close")


def test_calendar_buttons_and_pagination(root):
    from frontend.components.inputs import DateEntry

    table = DataTable(root, [Column("Name", "name")], page_size=2)
    table.pack()
    table.set_rows([{"name": str(n)} for n in range(5)])
    for caption, number in [(">", 2), ("3", 3), ("<", 2), ("1", 1)]:
        click(table.footer, caption)
        assert table.page == number
    table.destroy()
    dialog = FormDialog(root, "Date", [Field("day", "Day", "date")], lambda _: None)
    entry = next(widgets(dialog, DateEntry))
    entry.set_date(date(2026, 12, 1))
    entry.winfo_children()[-1].event_generate("<Button-1>")
    popup = find_dialog(entry)
    for symbol in (">", "<", "15"):
        next(b for b in widgets(popup, tk.Button) if str(b.cget("text")) == symbol).invoke()
    assert entry.get_date() == date(2026, 12, 15)
    click(dialog, "Cancel")
