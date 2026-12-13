"""Opens the real UI with local accounts and in-memory sample data without SQL Server.

Run from the project root:  python -m dev.preview
Create an admin or cashier account on the first run.

Medicines, sales, returns, customers, stock and the dashboard use the REAL services (FEFO, refunds, reports)
on top of in-memory repositories. Only accounts persist across restarts.
Suppliers and categories are fixed sample data.
"""
import tempfile
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace as NS

from backend.models.category import Category
from backend.models.customer import Customer
from backend.models.detail import NamedItem, Returnable, StockRow
from backend.models.inventory_batch import InventoryBatch
from backend.models.medicine import Medicine
from backend.models.purchase import Purchase
from backend.models.purchase_item import PurchaseItem
from backend.models.sale import Sale
from backend.models.sale_line import SaleLine
from backend.models.supplier import Supplier
from backend.models.supplier_payment import SupplierPayment
from dev.preview_auth import PreviewAuth
from backend.services.customer_service import CustomerService
from backend.services.inventory_service import InventoryService
from backend.services.medicine_service import MedicineService
from backend.services.purchasing_report_service import PurchasingReportService
from backend.services.report_service import ReportService
from backend.services.return_service import ReturnService
from backend.services.sale_service import SaleService
from backend.services.settings_service import AppSettings, SettingsService
from backend.utils.helpers import is_expired
from frontend import main as app

TODAY = date.today()
CATEGORIES = [Category("Analgesic", None, 1), Category("Antibiotic", None, 2), Category("Antihistamine", None, 3)]
SUPPLIERS = [
    Supplier("PharmaCorp Inc.", "+1-555-0101", "123 Pharma St", "PharmaCorp Inc.", "John Smith", supplier_id=1),
    Supplier("MediSupply Ltd.", "+1-555-0202", "456 Health Ave", "MediSupply Ltd.", "Sarah Jones", supplier_id=2),
]
PURCHASES = [
    Purchase(1, 1, "INV-2026-001", date(2026, 9, 28), D("2450"), "Paid", 1),
    Purchase(2, 1, "INV-2026-002", date(2026, 9, 30), D("1820"), "Unpaid", 2),
]


def medicine(medicine_id, name, category_id, maker, unit_price, tax, minimum, prescription=False):
    return Medicine(name, 10, 10, D(unit_price), D(unit_price) * 10, D(unit_price) * 100,
                    category_id=category_id, manufacturer=maker, tax_percent=D(tax), minimum_stock=minimum,
                    prescription_required=prescription, medicine_id=medicine_id)


def batch(batch_id, medicine_id, quantity, days_to_expiry):
    return InventoryBatch(medicine_id, batch_id, f"B{batch_id}", TODAY + timedelta(days=days_to_expiry), quantity,
                          inventory_batch_id=batch_id)


class MemMedicines:
    def __init__(self, rows):
        self.rows = rows

    def get_all(self):
        return [m for m in self.rows if m.is_active]

    def get_by_id(self, medicine_id):
        for m in self.rows:
            if m.medicine_id == medicine_id:
                return m
        return None

    def search_by_name(self, name):
        return [m for m in self.get_all() if name.lower() in m.name.lower()]

    def create(self, medicine):
        medicine.medicine_id = max(m.medicine_id for m in self.rows) + 1
        self.rows.append(medicine)
        return medicine.medicine_id

    def update(self, medicine):
        for index, m in enumerate(self.rows):
            if m.medicine_id == medicine.medicine_id:
                self.rows[index] = medicine

    def delete(self, medicine_id):
        self.get_by_id(medicine_id).is_active = False

    def get_inactive(self):
        return [m for m in self.rows if not m.is_active]

    def reactivate(self, medicine_id):
        medicine = self.get_by_id(medicine_id)
        if not medicine or medicine.is_active:
            return 0
        medicine.is_active = True
        return 1


class MemInventory:
    def __init__(self, batches, medicines):
        self.batches, self.medicines = batches, medicines

    def get_by_medicine(self, medicine_id):
        return [b for b in self.batches if b.medicine_id == medicine_id]

    def get_by_medicine_fefo(self, medicine_id):
        return sorted(self.get_by_medicine(medicine_id), key=lambda b: b.expiry_date)

    def get_low_stock(self, threshold=None):
        low = []
        for m in self.medicines.get_all():
            batches = self.get_by_medicine(m.medicine_id)
            on_hand = sum(b.total_base_quantity - b.quarantined_quantity
                          for b in batches if not is_expired(b.expiry_date))
            if on_hand <= (threshold if threshold is not None else m.minimum_stock):
                low.extend(batches or [batch(0, m.medicine_id, 0, 0)])
        return low

    def get_near_expiry(self, within_days):
        return [b for b in self.batches if 0 <= (b.expiry_date - date.today()).days <= within_days
                and b.total_base_quantity > b.quarantined_quantity]

    def is_batch_expired(self, batch_id):
        return is_expired(self.find(batch_id).expiry_date)

    def deduct_quantity(self, batch_id, quantity):
        self.find(batch_id).total_base_quantity -= quantity

    def add_quantity(self, batch_id, quantity):
        self.find(batch_id).total_base_quantity += quantity

    def add_quarantined_quantity(self, batch_id, quantity):
        batch = self.find(batch_id)
        batch.total_base_quantity += quantity
        batch.quarantined_quantity += quantity

    def find(self, batch_id):
        return [b for b in self.batches if b.inventory_batch_id == batch_id][0]

    def get_expired(self):
        return [b for b in self.batches if is_expired(b.expiry_date) and b.total_base_quantity - b.quarantined_quantity > 0]

    def get_stock_summary(self):
        rows = []
        for m in self.medicines.get_all():
            batches = self.get_by_medicine(m.medicine_id)
            sellable = sum(b.total_base_quantity - b.quarantined_quantity
                           for b in batches if not is_expired(b.expiry_date))
            quarantined = sum(b.quarantined_quantity for b in batches)
            rows.append(StockRow(m.medicine_id, m.name, sellable, quarantined, m.units_per_strip, m.strips_per_box))
        return rows

    def quarantine(self, batch_id, quantity):
        batch = self.find(batch_id)
        if batch.total_base_quantity - batch.quarantined_quantity < quantity:
            raise ValueError("Not enough sellable stock to quarantine.")
        batch.quarantined_quantity += quantity

    def release(self, batch_id, quantity):
        batch = self.find(batch_id)
        if batch.quarantined_quantity < quantity:
            raise ValueError("Not enough quarantined stock to release.")
        batch.quarantined_quantity -= quantity

    def dispose(self, batch_id, quantity):
        batch = self.find(batch_id)
        if batch.quarantined_quantity < quantity:
            raise ValueError("Only quarantined stock can be disposed.")
        batch.quarantined_quantity -= quantity
        batch.total_base_quantity -= quantity

    def adjust(self, batch_id, new_total):
        batch = self.find(batch_id)
        if new_total < batch.quarantined_quantity:
            raise ValueError("The new total cannot be less than the quarantined quantity.")
        batch.total_base_quantity = new_total


class MemSales:
    def __init__(self):
        self.sales, self.items = {}, {}

    def get_all(self):
        return list(self.sales.values())

    def get_by_id(self, sale_id):
        return self.sales.get(sale_id)

    def get_by_date_range(self, start, end):
        return [s for s in self.sales.values() if start <= s.sale_date < end]

    def create(self, sale):
        sale.sale_id = 1001 + len(self.sales)
        self.sales[sale.sale_id] = sale
        return sale.sale_id

    def add_item(self, item):
        item.sale_item_id = len(self.items) + 1
        self.items[item.sale_item_id] = item
        return item.sale_item_id

    def get_items(self, sale_id):
        return [i for i in self.items.values() if i.sale_id == sale_id]

    def get_item(self, sale_item_id):
        return self.items.get(sale_item_id)

    def get_gross_by(self, group, start, end):
        totals = {}
        for item in self.items.values():
            sale = self.sales[item.sale_id]
            if start <= sale.sale_date < end:
                name = self.group_name(group, item, sale)
                paid = item.line_total - item.discount_amount + item.tax_amount
                totals[name] = totals.get(name, D("0")) + paid
        return sorted(totals.items())


class MemReturns:
    def __init__(self):
        self.returns, self.items = [], []

    def get_all(self):
        return list(self.returns)

    def get_by_id(self, return_id):
        return self.returns[return_id - 1] if 0 < return_id <= len(self.returns) else None

    def get_by_sale(self, sale_id):
        return [r for r in self.returns if r.sale_id == sale_id]

    def get_by_date_range(self, start, end):
        return [r for r in self.returns if start <= r.return_date < end]

    def create(self, sales_return):
        self.returns.append(sales_return)
        sales_return.return_id = len(self.returns)
        return sales_return.return_id

    def add_item(self, item):
        self.items.append(item)
        return len(self.items)

    def get_items(self, return_id):
        return [i for i in self.items if i.return_id == return_id]

    def get_returned_quantity(self, sale_item_id):
        return sum(i.total_base_quantity for i in self.items if i.sale_item_id == sale_item_id)

    def get_returnable(self, sale_id):
        sale = self.sales_repo.get_by_id(sale_id)
        return [Returnable(i.sale_item_id, self.sales_repo.group_name("medicine", i, sale),
                           i.total_base_quantity, self.get_returned_quantity(i.sale_item_id))
                for i in self.sales_repo.get_items(sale_id)]

    def get_refunds_by(self, group, start, end):
        totals = {}
        for item in self.items:
            sales_return = self.returns[item.return_id - 1]
            if start <= sales_return.return_date < end:
                sale_item = self.sales_repo.get_item(item.sale_item_id)
                sale = self.sales_repo.get_by_id(sale_item.sale_id)
                name = self.sales_repo.group_name(group, sale_item, sale)
                totals[name] = totals.get(name, D("0")) + item.refund_amount
        return sorted(totals.items())

    def get_totals(self, start, end):
        found = [r for r in self.returns if start <= r.return_date < end]
        ids = [r.return_id for r in found]
        items = [i for i in self.items if i.return_id in ids]
        return len(found), sum(i.total_base_quantity for i in items), sum((i.refund_amount for i in items), D("0"))


class MemCustomers:
    def __init__(self, sales_repo):
        self.rows = []
        self.sales_repo = sales_repo

    def get_sales(self, customer_id):
        return [s for s in self.sales_repo.get_all() if s.customer_id == customer_id]

    def get_all(self):
        return list(self.rows)

    def get_by_id(self, customer_id):
        return next((c for c in self.rows if c.customer_id == customer_id), None)

    def search(self, text):
        return [c for c in self.rows if text in c.name or text in (c.phone or "")]

    def create(self, customer):
        customer.customer_id = len(self.rows) + 1
        self.rows.append(customer)
        return customer.customer_id

    def update(self, customer):
        pass

    def delete(self, customer_id):
        self.rows = [c for c in self.rows if c.customer_id != customer_id]


class MemPayments:
    """Supplier payments kept in memory; recording one updates the sample purchase's status."""

    def __init__(self, purchases, suppliers):
        self.purchases = purchases
        self.suppliers = suppliers
        self.payments = [SupplierPayment(1, 1, D("2450"), date(2026, 9, 29), "Cash")]

    def find(self, purchase_id):
        for purchase in self.purchases:
            if purchase.purchase_id == purchase_id:
                return purchase
        return None

    def get_purchase_balance(self, purchase_id):
        purchase = self.find(purchase_id)
        if purchase is None:
            return None
        paid = sum((p.amount for p in self.payments if p.purchase_id == purchase_id), D("0"))
        return {"total_amount": purchase.total_amount, "paid_amount": paid,
                "outstanding_amount": purchase.total_amount - paid}

    def record_payment(self, payment):
        balance = self.get_purchase_balance(payment.purchase_id)
        if payment.amount <= 0 or payment.amount > balance["outstanding_amount"]:
            raise ValueError("Amount must be more than 0 and not above the outstanding amount.")
        self.payments.append(payment)
        purchase = self.find(payment.purchase_id)
        if payment.amount == balance["outstanding_amount"]:
            purchase.payment_status = "Paid"
        else:
            purchase.payment_status = "Partial"
        return len(self.payments)

    def list_outstanding_purchases(self, supplier_id=None):
        rows = []
        for purchase in self.purchases:
            outstanding = self.get_purchase_balance(purchase.purchase_id)["outstanding_amount"]
            if outstanding > 0:
                supplier = [s for s in self.suppliers if s.supplier_id == purchase.supplier_id][0]
                rows.append({"supplier_id": supplier.supplier_id, "supplier_name": supplier.name,
                             "purchase_date": purchase.purchase_date, "outstanding_amount": outstanding})
        return rows


class MemReports:
    """Report queries over the sample purchases and the in-memory batches."""

    def __init__(self, purchases, suppliers, inventory, medicines, costs, payments):
        self.payments = payments
        self.costs = costs
        self.purchases, self.suppliers = purchases, suppliers
        self.inventory, self.medicines = inventory, medicines

    def purchases_by_supplier(self, start, end):
        rows = []
        for supplier in self.suppliers:
            mine = [p for p in self.purchases if p.supplier_id == supplier.supplier_id and start <= p.purchase_date <= end]
            if mine:
                rows.append({"supplier_id": supplier.supplier_id, "supplier_name": supplier.name,
                             "purchase_count": len(mine), "total": sum(p.total_amount for p in mine),
                             "paid": sum(self.payments.get_purchase_balance(p.purchase_id)["paid_amount"]
                                         for p in mine)})
        return rows

    def stock_value_by_medicine(self, today):
        rows = []
        for medicine in self.medicines.get_all():
            row = {"medicine_id": medicine.medicine_id, "medicine_name": medicine.name, "sellable_qty": 0,
                   "sellable_value": D("0"), "expired_qty": 0, "expired_value": D("0"),
                   "quarantined_qty": 0, "quarantined_value": D("0")}
            for b in self.inventory.get_by_medicine(medicine.medicine_id):
                kind = "expired" if b.expiry_date < today else "sellable"
                row[kind + "_qty"] += b.total_base_quantity
                total, units = self.costs.get(b.inventory_batch_id, (D("0.30"), 1))
                row[kind + "_value"] += b.total_base_quantity * total / units
            rows.append(row)
        return rows


class FakeConnection:
    def close(self) -> None:
        pass

    def commit(self) -> None:
        pass

    def rollback(self) -> None:
        pass


def seed_sales(sales: SaleService) -> None:
    """A few sales over the last days, recorded through the real service (this also uses up some stock)."""
    plan = [(3, 1, 30, "Cash"), (2, 2, 50, "Card"), (1, 1, 20, "Cash"), (0, 3, 15, "Card")]
    for days_ago, medicine_id, units, payment in plan:
        sale = Sale(2, D("0"), D("0"), payment, sale_date=datetime.now() - timedelta(days=days_ago, hours=1))
        sales.record_sale(sale, [SaleLine(medicine_id, quantity_units=units)])


def fake_services(_connection) -> app.Services:
    connection = FakeConnection()
    medicines_repo = MemMedicines([
        medicine(1, "Paracetamol", 1, "Pfizer", "0.50", "0", 100),
        medicine(2, "Amoxicillin", 2, "Novartis", "1.20", "5", 50, True),
        medicine(3, "Ibuprofen", 1, "GSK", "0.80", "0", 150),
        medicine(4, "Cetirizine", 3, "Novartis", "0.40", "0", 30),
    ])
    inventory_repo = MemInventory([
        batch(1, 1, 300, 60), batch(2, 1, 500, 300),   # two Paracetamol batches: the earlier expiry sells first
        batch(3, 2, 120, 10),                          # Amoxicillin: expires soon
        batch(4, 3, 40, 200),                          # Ibuprofen: below minimum stock
        batch(5, 4, 0, 200),                           # Cetirizine: out of stock
        batch(6, 3, 100, -5),                          # expired: never sold
    ], medicines_repo)
    sales_repo, returns_repo = MemSales(), MemReturns()
    returns_repo.sales_repo = sales_repo

    def group_name(group, item, sale):
        found = medicines_repo.get_by_id(inventory_repo.find(item.inventory_batch_id).medicine_id)
        if group == "medicine":
            return found.name
        if group == "category":
            names = {c.category_id: c.name for c in CATEGORIES}
            return names.get(found.category_id, "Uncategorized")
        row = _connection.execute("SELECT full_name FROM users WHERE user_id=?", (sale.user_id,)).fetchone()
        return row[0] if row else "Sample Cashier"

    sales_repo.group_name = group_name
    customers_repo = MemCustomers(sales_repo)
    purchases = PURCHASES.copy()
    payments = MemPayments(purchases, SUPPLIERS)
    purchases_repo = NS(get_all=lambda: purchases)
    details = {}
    costs = {}

    def profit_lines(start, end):
        for item in sales_repo.items.values():
            when = sales_repo.get_by_id(item.sale_id).sale_date
            cost, units = costs.get(item.inventory_batch_id, (D("0.30"), 1))
            line = (item.line_total - item.discount_amount, item.tax_amount, item.total_base_quantity, cost, units)
            if start <= when < end:
                yield when, *line, None, 0, True, 0
            previous = 0
            for returned in returns_repo.items:
                if returned.sale_item_id == item.sale_item_id:
                    when = returns_repo.get_by_id(returned.return_id).return_date
                    if start <= when < end:
                        yield (when, *line, returned.total_base_quantity, returned.refund_amount,
                               returned.resellable, previous)
                    previous += returned.total_base_quantity

    sales_repo.profit_lines = profit_lines

    def record_purchase(purchase, items):
        purchase.purchase_id = len(purchases) + 1
        purchases.append(purchase)
        details[purchase.purchase_id] = []
        for item in items:
            item.purchase_id = purchase.purchase_id
            item.purchase_item_id = len(inventory_repo.batches) + 1
            costs[item.purchase_item_id] = (item.line_total, item.total_base_quantity)
            inventory_repo.batches.append(InventoryBatch(
                item.medicine_id, item.purchase_item_id, item.batch_number, item.expiry_date,
                item.total_base_quantity, inventory_batch_id=item.purchase_item_id))
            name = medicines_repo.get_by_id(item.medicine_id).name
            details[purchase.purchase_id].append(NamedItem(item, name, item.batch_number, item.expiry_date))
        return purchase.purchase_id

    def pay_in_full(purchase_id, user_id, payment_date):
        amount = payments.find(purchase_id).total_amount
        return payments.record_payment(SupplierPayment(purchase_id, user_id, amount, payment_date, "Cash"))

    customers_repo.create(Customer("Ali Khan", "0300-1111111"))
    sale_service = SaleService(connection, sales_repo, inventory_repo, medicines_repo)
    seed_sales(sale_service)
    settings_path = Path(tempfile.gettempdir()) / "pharmacy_preview_settings.json"
    SettingsService(settings_path).save(AppSettings("City Pharmacy", "123 Main Street", "+1-555-0100",
                                                    "info@citypharmacy.com"))
    fixed = lambda value: (lambda *_args: value)  # noqa: E731 - stand-in for fixed-data write operations
    return app.Services(
        auth=PreviewAuth(),
        settings=SettingsService(settings_path),
        categories=NS(list_categories=lambda: CATEGORIES, add_category=fixed(0), update_category=fixed(None),
                      delete_category=fixed(None)),
        customers=CustomerService(connection, customers_repo),
        medicines=MedicineService(connection, medicines_repo),
        inventory=InventoryService(connection, inventory_repo),
        suppliers=NS(list_suppliers=lambda: SUPPLIERS, add_supplier=fixed(0), update_supplier=fixed(None),
                     delete_supplier=fixed(None)),
        purchases=NS(search_purchases=lambda *filters: purchases, record_purchase=record_purchase,
                     pay_in_full=pay_in_full,
                     list_by_supplier=lambda supplier_id: [p for p in purchases if p.supplier_id == supplier_id],
                     get_named_items=lambda purchase_id: details.get(purchase_id) or [NamedItem(
                         PurchaseItem(purchase_id, 1, 10, 10, 100, D("0.3"), D("30"), quantity_units=100,
                                      purchase_item_id=1), "Paracetamol", "B1", date.today() + timedelta(days=300))]),
        sales=sale_service,
        returns=ReturnService(connection, returns_repo, inventory_repo, sales_repo),
        reports=ReportService(connection, sales_repo, purchases_repo, returns_repo, inventory_repo),
        supplier_payments=payments,
        purchasing_reports=PurchasingReportService(
            connection, MemReports(purchases, SUPPLIERS, inventory_repo, medicines_repo, costs, payments), payments),
    )


if __name__ == "__main__":
    if app.Settings.is_client():
        raise SystemExit("Client mode uses the central database. Run python -m frontend.main.")
    app.APP_TITLE += " - Preview (sample data only)"
    app.AuthService = PreviewAuth
    app.Services.for_connection = fake_services
    app.main(use_sql=False)
