import calendar
import tkinter as tk
from datetime import date, timedelta

from backend.services.auth_service import Session
from backend.services.purchasing_report_service import PurchasingReportService
from backend.services.report_service import ReportService
from frontend.components.buttons import Button
from frontend.components.cards import Card
from frontend.components.dialogs import error_text
from frontend.components.inputs import DateEntry, make_combo
from frontend.components.page import Page
from frontend.components.tables import RECORD_BOLD, RECORD_FONT, RECORD_INK
from frontend.helpers import format_money
from frontend.styles.theme import BG, DANGER, FONT, PAD, PRIMARY_DARK, PRIMARY_SOFT, SURFACE
from frontend.windows.reports.purchasing_section import PurchasingSection
from frontend.windows.reports.report_panel import caption, heading, tabs
from frontend.windows.reports.sales_section import SalesSection


class ReportsWindow(Page):
    def __init__(self, master: tk.Misc, reports: ReportService,
                 purchasing: PurchasingReportService | None = None, session: Session | None = None):
        super().__init__(master, "Reports")
        self.reports = reports
        today = date.today()
        self.applied = (today.replace(day=1), today)
        self.checked_dates = None
        self._build_profit(today)
        filters = Card(self)
        filters.pack(fill="x", padx=PAD)
        bar = tk.Frame(filters, bg=SURFACE)
        bar.pack(fill="x", padx=16, pady=(10, 0))
        label = "Sales and purchase dates" if purchasing and session else "Sales dates"
        tk.Label(bar, text=label, font=RECORD_BOLD, bg=SURFACE, fg=RECORD_INK).pack(side="left")
        self.use_dates = tk.Button(bar, text="Use profit dates", command=self._copy_profit_dates,
                                   font=RECORD_BOLD, fg=PRIMARY_DARK, bg=PRIMARY_SOFT,
                                   relief="flat", bd=0, padx=10, pady=5, cursor="hand2")
        self.use_dates.pack(side="right")
        row = tk.Frame(filters, bg=SURFACE)
        row.pack(fill="x", padx=16, pady=(4, 14))
        self.start_entry = self._date_field(row, "From Date", self.applied[0])
        self.end_entry = self._date_field(row, "To Date", today)
        for field in (self.start_entry, self.end_entry):
            field.entry.bind("<Return>", lambda _: self.generate())
        Button(row, "Generate Report", self.generate, icon="reports").pack(side="left", anchor="s")
        self.error = tk.Label(filters, font=RECORD_FONT, fg=DANGER, bg=SURFACE, anchor="w")
        self.sales_section = SalesSection(self, reports)
        self.sales_section.pack(fill="x", padx=PAD, pady=(16, 0))
        self.purchasing_section = None
        if purchasing and session:
            self.purchasing_section = PurchasingSection(self, purchasing, session)
            self.purchasing_section.pack(fill="x", padx=PAD, pady=(16, 0))
        self._build_shortcuts()
        self.show_profit()
        self.generate()

    def _build_shortcuts(self):
        canvas = self.master.master
        if not isinstance(canvas, tk.Canvas):
            return

        def jump(section):
            self.update_idletasks()
            top = max(0, section.winfo_y() - PAD) if section is not self else 0
            canvas.yview_moveto(top / max(1, self.master.winfo_height()))

        links = tk.Frame(self.title_label, bg=BG)
        links.place(relx=1, rely=0.5, anchor="e")
        for label, section in (("Profit", self), ("Sales", self.sales_section), ("Purchases", self.purchasing_section)):
            if section is not None:
                tk.Button(links, text=label, command=lambda target=section: jump(target),
                          font=RECORD_BOLD, relief="flat", fg=PRIMARY_DARK, bg=SURFACE,
                          activebackground=PRIMARY_SOFT, cursor="hand2", bd=0, padx=12, pady=4
                          ).pack(side="left", padx=(5, 0))

    def _copy_profit_dates(self):
        if self.checked_dates:
            start, end = self.checked_dates
            self.start_entry.set_date(start)
            self.end_entry.set_date(end)
            self.generate()

    @staticmethod
    def _date_field(parent, label, initial):
        box = tk.Frame(parent, bg=SURFACE)
        box.pack(side="left", padx=(0, 16))
        tk.Label(box, text=label, font=RECORD_BOLD, fg=RECORD_INK, bg=SURFACE, anchor="w").pack(fill="x", pady=(0, 4))
        entry = DateEntry(box, initial, width=14)
        entry.entry.configure(font=RECORD_FONT)
        entry.pack()
        return entry

    def generate(self):
        try:
            start, end = self.start_entry.get_date(), self.end_entry.get_date()
            if not start or not end:
                raise ValueError("Choose both a From Date and a To Date.")
            if start > end:
                raise ValueError("From Date must not be after To Date.")
        except ValueError as error:
            self.error.configure(text=f"{error} The previous range is still applied.")
            self.error.pack(fill="x", padx=16, pady=(0, 12))
            return
        self.error.pack_forget()
        self.applied = start, end
        self.sales_section.set_range(start, end)
        if self.purchasing_section:
            self.purchasing_section.set_range(start, end)

    def _build_profit(self, today):
        card = Card(self)
        card.pack(fill="x", padx=PAD, pady=(0, 14))
        heading(card, "Profit", "trend", "green")
        self.period = tk.StringVar(self, "Custom range")
        tabs(card, [(name, name) for name in ("Custom range", "Day", "Week", "Month", "Year")],
             self.period, self.select_period)
        self.controls = tk.Frame(card, bg=SURFACE)
        self.custom = tk.Frame(self.controls, bg=SURFACE)
        self.profit_start = self._date_field(self.custom, "From Date", self.applied[0])
        self.profit_end = self._date_field(self.custom, "To Date", today)
        for field in (self.profit_start, self.profit_end):
            field.entry.bind("<Return>", lambda _: self.show_profit())
        self.day = DateEntry(self.controls, today, width=14)
        self.month = make_combo(self.controls, list(calendar.month_name)[1:])
        self.month.configure(width=13)
        self.month.current(today.month - 1)
        self.year = make_combo(self.controls, [str(y) for y in range(today.year + 1, 1899, -1)], editable=True)
        self.year.configure(width=7)
        self.year.set(str(today.year))
        self.check = Button(self.controls, "Check Profit", self.show_profit, icon="trend")
        self.controls.pack(fill="x", padx=16, pady=(8, 0))
        self._show_controls()
        self.period_note = caption(card, RECORD_BOLD, RECORD_INK)
        self.summary = tk.Frame(card, bg=SURFACE)
        self.summary.pack(fill="x", padx=12)
        self.amounts = []
        for index, (title, color, fill) in enumerate((
            ("Net Sales", "#194ba3", "#edf4ff"),
            ("Stock Cost", "#874600", "#fff5e6"),
            ("Gross Profit", "#066648", "#e6f8ef"),
        )):
            self.summary.columnconfigure(index, weight=1, uniform="amounts")
            tile = tk.Frame(self.summary, bg=fill)
            tile.grid(row=0, column=index, sticky="nsew", padx=4)
            tk.Label(tile, text=title, font=RECORD_BOLD, bg=fill, fg=color, anchor="w").pack(
                fill="x", padx=12, pady=(10, 2))
            value = tk.Label(tile, font=(FONT, 16, "bold"), bg=fill, fg=color, width=1, anchor="w")
            value.pack(fill="x", padx=12, pady=(0, 10))
            value.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(1, event.width - 5)))
            self.amounts.append(value)
        caption(card).configure(text="Net sales exclude tax and account for discounts and refunds. "
                               "Gross profit is net sales minus stock cost.")

    def select_period(self, name):
        self.period.set(name)
        self._show_controls()
        self.show_profit()

    def _show_controls(self):
        name = self.period.get()
        for widget in self.controls.winfo_children():
            widget.pack_forget()
        if name == "Custom range":
            self.custom.pack(side="left")
        if name in ("Day", "Week"):
            self.day.pack(side="left", padx=(0, 12))
        if name == "Month":
            self.month.pack(side="left", padx=(0, 12))
        if name in ("Month", "Year"):
            self.year.pack(side="left", padx=(0, 12))
        self.check.pack(side="left", anchor="s")

    def profit_dates(self):
        period = self.period.get()
        if period == "Custom range":
            start, end = self.profit_start.get_date(), self.profit_end.get_date()
            if not start or not end:
                raise ValueError("Choose both a From Date and a To Date.")
            if start > end:
                raise ValueError("From Date must not be after To Date.")
            if end == date.max:
                raise ValueError("Choose an end date before 31 December 9999.")
            return start, end
        if period in ("Day", "Week"):
            day = self.day.get_date()
            if not day:
                raise ValueError("Choose a day.")
            if period == "Day":
                return day, day
            monday = day - timedelta(days=day.weekday())
            return monday, monday + timedelta(days=6)
        raw = self.year.get().strip()
        if not raw.isdecimal() or len(raw) != 4 or not 1900 <= int(raw) <= 9998:
            raise ValueError("Enter a year between 1900 and 9998.")
        year = int(raw)
        if period == "Year":
            return date(year, 1, 1), date(year, 12, 31)
        month = self.month.current() + 1
        return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])

    def show_profit(self):
        try:
            start, end = self.profit_dates()
            profit = self.reports.profit_for_range(start, end)
        except Exception as error:
            self.period_note.configure(text=error_text(error), fg=DANGER)
            self.checked_dates = None
            self.use_dates.configure(state="disabled")
            for value in self.amounts:
                value.configure(text="—")
            return
        self.checked_dates = start, end
        self.use_dates.configure(state="normal")
        dates = f"{start:%d %b %Y}"
        if start != end:
            dates += f" to {end:%d %b %Y}"
        if self.period.get() == "Custom range":
            days = (end - start).days + 1
            dates += f"    ({days} {'day' if days == 1 else 'days'})"
        self.period_note.configure(text=f"{self.period.get()}    {dates}", fg=RECORD_INK)
        for label, amount in zip(self.amounts, (profit.net_sales, profit.cost, profit.gross)):
            label.configure(text=format_money(amount))
        color, fill = ("#b42318", "#fff0ee") if profit.gross < 0 else ("#066648", "#e6f8ef")
        tile = self.amounts[-1].master
        tile.configure(bg=fill)
        for label in tile.winfo_children():
            label.configure(fg=color, bg=fill)
