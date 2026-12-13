import tkinter as tk
from dataclasses import dataclass
from typing import Callable, Optional

import pyodbc

from backend.services.auth_service import AuthService, Session
from backend.services.category_service import CategoryService
from backend.services.customer_service import CustomerService
from backend.services.inventory_service import InventoryService
from backend.services.medicine_service import MedicineService
from backend.services.purchase_service import PurchaseService
from backend.services.purchasing_report_service import PurchasingReportService
from backend.services.receipt_service import ReceiptService
from backend.services.report_service import ReportService
from backend.services.return_service import ReturnService
from backend.services.sale_service import SaleService
from backend.services.settings_service import SettingsService
from backend.services.supplier_payment_service import SupplierPaymentService
from backend.services.supplier_service import SupplierService
from frontend.components.navbar import Navbar
from frontend.components.scroll_area import ScrollArea
from frontend.components.sidebar import Sidebar
from frontend.styles.theme import BG
from frontend.windows.dashboard_window import DashboardWindow
from frontend.windows.medicines.medicine_window import MedicineWindow
from frontend.windows.purchases.purchase_window import PurchaseWindow
from frontend.windows.reports.reports_window import ReportsWindow
from frontend.windows.sales.sale_window import SaleWindow
from frontend.windows.settings.settings_window import SettingsWindow, open_change_password
from frontend.windows.suppliers.supplier_window import SupplierWindow


@dataclass
class Services:
    """Every backend service the screens use, all sharing the session's own database connection."""

    auth: AuthService
    settings: SettingsService
    categories: CategoryService
    customers: CustomerService
    medicines: MedicineService
    inventory: InventoryService
    suppliers: SupplierService
    purchases: PurchaseService
    sales: SaleService
    returns: ReturnService
    reports: ReportService
    receipts: Optional[ReceiptService] = None  # the dev preview has no receipts
    supplier_payments: Optional[SupplierPaymentService] = None
    purchasing_reports: Optional[PurchasingReportService] = None

    @classmethod
    def for_connection(cls, connection: pyodbc.Connection) -> "Services":
        return cls(
            auth=AuthService(),
            settings=SettingsService(),
            categories=CategoryService(connection),
            customers=CustomerService(connection),
            medicines=MedicineService(connection),
            inventory=InventoryService(connection),
            suppliers=SupplierService(connection),
            purchases=PurchaseService(connection),
            sales=SaleService(connection),
            returns=ReturnService(connection),
            reports=ReportService(connection),
            receipts=ReceiptService(connection),
            supplier_payments=SupplierPaymentService(connection),
            purchasing_reports=PurchasingReportService(connection),
        )


class MainWindow(tk.Frame):
    """Post-login shell: navbar, role-aware sidebar, and the page currently selected.

    Pages are rebuilt on every visit so they always show fresh data. All services
    reuse session.connection, so database-level role permissions apply to every query."""

    def __init__(self, master: tk.Misc, session: Session, services: Services, on_logout: Callable[[], None]):
        super().__init__(master, bg=BG)
        self.session = session
        self.services = services
        self.on_logout = on_logout
        self.is_admin = session.user.role == "admin"
        self.current_page: tk.Misc | None = None
        Navbar(self, session.user.full_name, self.change_password, on_logout).pack(fill="x")
        self.sidebar = Sidebar(self, session.user.role, self.show)
        self.sidebar.pack(side="left", fill="y")
        self.area = ScrollArea(self, BG)
        self.area.pack(side="left", fill="both", expand=True)
        self.show("dashboard")

    def show(self, page: str) -> None:
        if page not in self.sidebar.items:
            raise PermissionError("Your role cannot open this page.")
        if self.current_page:
            self.current_page.destroy()
        self.current_page = self._build(page)
        self.current_page.pack(fill="both", expand=True)
        self.area.canvas.xview_moveto(0)
        self.area.canvas.yview_moveto(0)
        self.sidebar.set_active(page)

    def change_password(self) -> None:
        open_change_password(self, self.services.auth, self.session)

    def _build(self, page: str) -> tk.Frame:
        s, parent = self.services, self.area.body
        builders = {
            "dashboard": lambda: DashboardWindow(parent, s.sales, s.medicines, s.inventory, s.reports,
                                                 s.settings.load(), self.is_admin, self.show),
            "medicines": lambda: MedicineWindow(parent, s.medicines, s.categories, s.inventory, self.session,
                                                s.purchases, s.suppliers),
            "sales": lambda: SaleWindow(parent, s.sales, s.medicines, s.inventory, s.customers, s.returns,
                                        self.session.user.user_id, self.is_admin, s.receipts),
            "purchases": lambda: PurchaseWindow(parent, s.purchases, s.suppliers, s.medicines, s.supplier_payments,
                                                self.session.user.user_id),
            "suppliers": lambda: SupplierWindow(parent, s.suppliers, s.purchases),
            "reports": lambda: ReportsWindow(parent, s.reports, s.purchasing_reports, self.session),
            "settings": lambda: SettingsWindow(parent, self.session, s.auth, s.settings, self.on_logout),
        }
        return builders[page]()
