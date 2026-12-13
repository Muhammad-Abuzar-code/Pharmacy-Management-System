from backend.services.report_service import ReportService
from frontend.components.tables import Column
from frontend.helpers import format_money
from frontend.windows.reports.report_panel import ReportPanel

GROUPS = {"medicine": "Medicine", "category": "Category", "cashier": "Cashier"}


class SalesSection(ReportPanel):
    def __init__(self, master, reports: ReportService):
        self.reports = reports
        options = [(key, "By " + label) for key, label in GROUPS.items()]
        columns = {
            key: [Column(label, "name", 3), Column("Billed", "gross", 2, "e"),
                  Column("Refunds", "returned", 2, "e"), Column("After refunds", "net", 2, "e")]
            for key, label in GROUPS.items()
        }
        super().__init__(master, "Sales Reports", options, columns, "sales", "blue")

    def load_report(self, key):
        if not self.start:
            return [], "Pick a date range above.", ""
        found = self.reports.sales_by(key, self.start, self.end)
        summary = self.reports.returns_summary(self.start, self.end)
        rows = [{"name": item.name, "gross": format_money(item.gross),
                 "returned": format_money(item.returned), "net": format_money(item.net)}
                for item in found]
        billed = sum(item.gross for item in found)
        refunds = sum(item.returned for item in found)
        note = "Billed amounts include tax and discounts. Refunds use the return date."
        if key == "cashier":
            note += " Refunds count against the original cashier."
        total = (f"Billed {format_money(billed)}     Refunds {format_money(refunds)}     "
                 f"After refunds {format_money(billed - refunds)}     "
                 f"{summary['returns_count']} returns ({summary['units_returned']} units)")
        return rows, note, total
