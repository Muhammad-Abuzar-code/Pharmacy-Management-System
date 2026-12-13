import tkinter as tk

from backend.models.inventory_batch import InventoryBatch
from backend.services.inventory_service import InventoryService
from backend.services.medicine_service import MedicineService
from backend.services.settings_service import AppSettings
from backend.utils.helpers import days_until, is_expired
from frontend.components.dialogs import Dialog, error_text
from frontend.components.tables import Column, DataTable, badge_cell
from frontend.helpers import format_date

LOW_STOCK, EXPIRING = "low", "expiring"
TITLES = {LOW_STOCK: "Low Stock Items", EXPIRING: "Expiring Soon"}
STATUS_STYLES = {"Out of Stock": "danger", "Low Stock": "warning", "Expired": "danger", "Expiring Soon": "warning"}


class InventoryWindow(Dialog):
    """Read-only batch list behind the dashboard's Low Stock and Expiring Soon cards."""

    def __init__(self, master: tk.Misc, mode: str, inventory: InventoryService, medicines: MedicineService,
                 settings: AppSettings):
        super().__init__(master, TITLES[mode], width=720)
        columns = [
            Column("Medicine", "name", 4),
            Column("Batch", "batch", 3),
            Column("Expiry Date", "expiry", 3),
            Column("Sellable", "quantity", 2),
            Column("Status", render=badge_cell("status", STATUS_STYLES), weight=3),
        ]
        self.table = DataTable(self.body, columns, page_size=6)
        self.table.pack(fill="x")
        try:
            names = {m.medicine_id: m.name for m in medicines.list_medicines()}
            batches = (inventory.get_low_stock_alerts(settings.low_stock_threshold) if mode == LOW_STOCK
                       else inventory.get_near_expiry_alerts(settings.expiry_alert_days))
            self.table.set_rows([self._row(b, names, settings.expiry_alert_days) for b in batches])
        except Exception as error:
            self.table.show_message(error_text(error))
        self.add_buttons(("Close", self.destroy, "neutral"))
        self.present()

    @staticmethod
    def _row(batch: InventoryBatch, names: dict[int, str], alert_days: int) -> dict:
        available = batch.total_base_quantity - batch.quarantined_quantity
        if is_expired(batch.expiry_date):
            status = "Expired"
            available = 0
        elif days_until(batch.expiry_date) <= alert_days and available > 0:
            status = "Expiring Soon"
        else:
            status = "Out of Stock" if available <= 0 else "Low Stock"
        return {"name": names.get(batch.medicine_id, f"#{batch.medicine_id}"), "batch": batch.batch_number,
                "expiry": format_date(batch.expiry_date), "quantity": str(available), "status": status}
