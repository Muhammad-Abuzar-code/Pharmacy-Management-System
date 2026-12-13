import tkinter as tk
from datetime import date, timedelta
from decimal import Decimal
from typing import Callable

from backend.services.inventory_service import InventoryService
from backend.services.medicine_service import MedicineService
from backend.services.report_service import ReportService
from backend.services.sale_service import SaleService
from backend.services.settings_service import AppSettings
from frontend.components.cards import Card, StatCard
from frontend.components.charts import BarChart
from frontend.components.dialogs import error_text
from frontend.components.tables import Column, DataTable
from frontend.helpers import format_date_long, format_money
from frontend.styles.theme import BG, BODY, DANGER, HEADING, PAD, PRIMARY, SURFACE, TEXT
from frontend.windows.inventory.inventory_window import EXPIRING, LOW_STOCK, InventoryWindow

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
RECENT_SALES = 5


class DashboardWindow(tk.Frame):
    """Landing screen: headline numbers, this week's sales chart and the latest sales."""

    def __init__(self, master: tk.Misc, sales: SaleService, medicines: MedicineService, inventory: InventoryService,
                 reports: ReportService, settings: AppSettings, is_admin: bool, navigate: Callable[[str], None]):
        super().__init__(master, bg=BG)
        self.sales, self.medicines, self.inventory, self.reports = sales, medicines, inventory, reports
        self.settings = settings
        self.errors: list[str] = []
        self._build_stats(is_admin, navigate)
        self.status = tk.Label(self, text="", font=BODY, fg=DANGER, bg=BG, anchor="w")
        self.status.pack(fill="x", padx=PAD)
        self._build_panels(navigate)
        self.refresh()

    def _build_stats(self, is_admin: bool, navigate: Callable[[str], None]) -> None:
        row = tk.Frame(self, bg=BG)
        row.pack(fill="x", padx=PAD, pady=(PAD, 16))
        specs = [
            ("medicines", "blue", "Total Medicines", (lambda: navigate("medicines")) if is_admin else None),
            ("dollar", "green", "Today's Sales", lambda: navigate("sales")),
            ("box", "orange", "Low Stock Items", lambda: self._open_inventory(LOW_STOCK)),
            ("calendar", "red", "Expiring Soon", lambda: self._open_inventory(EXPIRING)),
        ]
        self.cards: list[StatCard] = []
        for column, (icon, tone, label, on_click) in enumerate(specs):
            row.columnconfigure(column, weight=1, uniform="stats")
            card = StatCard(row, icon, tone, label, on_click)
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 0 if column == 3 else 8))
            self.cards.append(card)

    def _build_panels(self, navigate: Callable[[str], None]) -> None:
        row = tk.Frame(self, bg=BG)
        row.pack(fill="both", expand=True, padx=PAD, pady=(0, PAD))
        row.columnconfigure(0, weight=11, uniform="panels")
        row.columnconfigure(1, weight=10, uniform="panels")
        row.rowconfigure(0, weight=1)
        chart_card = Card(row)
        chart_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        tk.Label(chart_card, text="Weekly Sales (PKR)", font=HEADING, fg=TEXT, bg=SURFACE, anchor="w"
                 ).pack(fill="x", padx=20, pady=(18, 4))
        self.chart = BarChart(chart_card, WEEKDAYS, "Sales (PKR)")
        self.chart.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        recent_card = Card(row)
        recent_card.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        tk.Label(recent_card, text="Recent Sales", font=HEADING, fg=TEXT, bg=SURFACE, anchor="w"
                 ).pack(fill="x", padx=20, pady=(18, 12))
        columns = [Column("Date", "date", 3), Column("Medicine", "medicine", 4), Column("Amount (PKR)", "amount", 3, "e")]
        self.recent = DataTable(recent_card, columns, page_size=RECENT_SALES, bordered=False)
        self.recent.pack(fill="x")
        link = tk.Label(recent_card, text="View all sales  ›", font=BODY, fg=PRIMARY, bg=SURFACE, cursor="hand2")
        link.bind("<Button-1>", lambda _: navigate("sales"))
        link.pack(anchor="w", padx=20, pady=14)

    def _attempt(self, action: Callable, default=None):
        """Runs one data lookup; a failure is recorded for the status line instead of blanking the whole screen."""
        try:
            return action()
        except Exception as error:
            self.errors.append(error_text(error))
            return default

    def refresh(self) -> None:
        self.errors.clear()
        today = date.today()
        monday = today - timedelta(days=today.weekday())
        medicines = self._attempt(self.medicines.list_medicines)
        todays = self._attempt(lambda: self.reports.sales_total(today, today))
        low = self._attempt(lambda: self.inventory.get_low_stock_alerts(self.settings.low_stock_threshold))
        expiring = self._attempt(lambda: self.inventory.get_near_expiry_alerts(self.settings.expiry_alert_days))
        daily = self._attempt(lambda: self.reports.daily_sales(monday, monday + timedelta(days=6)), {})
        counts = [None if medicines is None else len(medicines), None if todays is None else format_money(todays, 0),
                  None if low is None else len(low), None if expiring is None else len(expiring)]
        for card, value in zip(self.cards, counts):
            card.set_value("—" if value is None else str(value))
        self.chart.set_values([daily.get(monday + timedelta(days=i), Decimal(0)) for i in range(7)])
        self._show_recent_sales(self._batch_names(medicines or []))
        self.status.configure(text=f"Some data could not be loaded: {self.errors[0]}" if self.errors else "")

    def _batch_names(self, medicines: list) -> dict[int, str]:
        """Map inventory_batch_id to medicine name, because a sale item only knows its batch."""
        names = {}
        for medicine in medicines:
            batches = self._attempt(lambda mid=medicine.medicine_id: self.inventory.get_stock(mid), [])
            for batch in batches:
                names[batch.inventory_batch_id] = medicine.name
        return names

    def _show_recent_sales(self, names: dict[int, str]) -> None:
        sales = self._attempt(self.sales.list_sales)
        if sales is None:
            self.recent.show_message("Recent sales are unavailable.")
            return
        latest = sorted(sales, key=lambda s: s.sale_id or 0, reverse=True)[:RECENT_SALES]
        self.recent.set_rows([{
            "date": format_date_long(s.sale_date), "medicine": self._describe_items(s.sale_id, names),
            "amount": format_money(s.total_amount),
        } for s in latest])

    def _describe_items(self, sale_id: int, names: dict[int, str]) -> str:
        items = self._attempt(lambda: self.sales.get_items(sale_id), [])
        if not items:
            return "—"
        batch_id = items[0].inventory_batch_id
        first = names.get(batch_id, f"Batch #{batch_id}")
        return first if len(items) == 1 else f"{first} +{len(items) - 1} more"

    def _open_inventory(self, mode: str) -> None:
        InventoryWindow(self, mode, self.inventory, self.medicines, self.settings)
