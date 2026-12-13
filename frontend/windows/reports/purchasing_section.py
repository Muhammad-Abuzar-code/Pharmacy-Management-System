from backend.services.auth_service import Session
from backend.services.purchasing_report_service import BUCKETS, PurchasingReportService
from frontend.components.tables import Column
from frontend.helpers import format_money
from frontend.windows.reports.report_panel import ReportPanel

TABS = (
    ("supplier", "By Supplier"),
    ("stock", "Stock Value"),
    ("dues", "Supplier Dues"),
    ("aging", "Supplier Aging"),
)
COLUMNS = {
    "supplier": [Column("Supplier", "name", 3), Column("Invoices", "count", 2, "e"),
                 Column("Invoiced", "total", 2, "e"), Column("Paid", "paid", 2, "e"),
                 Column("Outstanding", "balance", 2, "e")],
    "stock": [Column("Medicine", "name", 4, min_width=124), Column("Units", "sellable_qty", 2, "e"),
              Column("Sellable Value", "sellable_value", 3, "e"), Column("Expired Value", "expired_value", 3, "e"),
              Column("Quarantined Value", "quarantined_value", 3, "e")],
    "dues": [Column("Supplier", "name", 3), Column("Unpaid Invoices", "count", 2, "e"),
             Column("Outstanding", "outstanding", 3, "e")],
    "aging": [Column("Supplier", "name", 3)] + [Column(f"{b} days", b, 2, "e") for b in BUCKETS]
             + [Column("Total", "total", 2, "e", min_width=88)],
}


class PurchasingSection(ReportPanel):
    def __init__(self, master, service: PurchasingReportService, session: Session):
        self.service, self.session = service, session
        super().__init__(master, "Purchase Reports", TABS, COLUMNS, "purchases", "purple")

    def load_report(self, key):
        if key != "supplier":
            self.range_label.configure(text="Current    /    All dates")
        return {"supplier": self._supplier, "stock": self._stock,
                "dues": self._dues, "aging": self._aging}[key]()

    def _supplier(self):
        if not self.start:
            return [], "Pick a date range above.", ""
        found = self.service.purchases_by_supplier(self.session, self.start, self.end)
        rows = [{"name": r["supplier_name"], "count": r["purchase_count"], "total": format_money(r["total"]),
                 "paid": format_money(r["paid"]), "balance": format_money(r["total"] - r["paid"])}
                for r in found]
        invoiced = sum(r["total"] for r in found)
        paid = sum(r["paid"] for r in found)
        count = sum(r["purchase_count"] for r in found)
        total = (f"Invoices {count}     Invoiced {format_money(invoiced)}     Paid {format_money(paid)}     "
                 f"Outstanding {format_money(invoiced - paid)}")
        return rows, "Invoices issued in this period, with payments recorded to date.", total

    def _stock(self):
        report = self.service.stock_valuation(self.session)
        rows = [{"name": r["medicine_name"], "sellable_qty": r["sellable_qty"],
                 "sellable_value": format_money(r["sellable_value"]),
                 "expired_value": format_money(r["expired_value"]),
                 "quarantined_value": format_money(r["quarantined_value"])} for r in report["rows"]]
        total = (f"Sellable {format_money(report['sellable_total'])}     Expired "
                 f"{format_money(report['expired_total'])}     Quarantined {format_money(report['quarantined_total'])}")
        return rows, "Units are sellable stock. Values use purchase cost across all dates.", total

    def _dues(self):
        found = self.service.supplier_dues(self.session)
        rows = [{"name": r["supplier_name"], "count": r["purchase_count"],
                 "outstanding": format_money(r["outstanding"])} for r in found]
        total = sum(r["outstanding"] for r in found)
        return rows, "Current balances across all purchase dates.", f"Outstanding {format_money(total)}"

    def _aging(self):
        found = self.service.supplier_aging(self.session)
        rows = [{"name": r["supplier_name"], "total": format_money(r["total"]),
                 **{bucket: format_money(r[bucket]) for bucket in BUCKETS}} for r in found]
        total = sum(r["total"] for r in found)
        return rows, "Current balances by days since purchase, across all dates.", f"Outstanding {format_money(total)}"
