import tkinter as tk
from typing import Callable

from backend.models.detail import StockRow
from backend.models.inventory_batch import InventoryBatch
from backend.services.auth_service import Session
from backend.services.inventory_service import InventoryService
from backend.utils.helpers import is_expired
from frontend.components.dialogs import Dialog, Field, FormDialog, error_text
from frontend.components.tables import Column, DataTable, actions_cell, badge_cell
from frontend.helpers import format_date
from frontend.styles.theme import BODY, DANGER, MUTED, PRIMARY, TILES

WARNING = TILES["orange"][1]
STATUS_STYLES = {"Expired": "danger", "Quarantined": "warning", "OK": "success"}

# (service method name, icon, color, form title, quantity label)
ACTIONS = (
    ("quarantine", "lock", WARNING, "Quarantine Stock", "Quantity to quarantine (units)"),
    ("release", "undo", PRIMARY, "Release Stock", "Quantity to release (units)"),
    ("dispose", "delete", DANGER, "Dispose Stock", "Quantity to dispose (units)"),
    ("adjust", "edit", PRIMARY, "Adjust Stock", "New total quantity (units)"),
)


def read_quantity(raw: str) -> int:
    """Whole number from a form field, or ValueError with a friendly message."""
    try:
        return int(raw)
    except ValueError:
        raise ValueError("Quantity must be a whole number.")


class StockWindow(Dialog):
    """Admin-only stock summary per medicine. Each row opens that medicine's batches."""

    def __init__(self, master: tk.Misc, inventory: InventoryService, session: Session):
        super().__init__(master, "Stock Summary", width=820)
        self.inventory = inventory
        self.session = session
        self.names: dict[int, str] = {}
        columns = [
            Column("Medicine", "name", 4),
            Column("Remaining (units)", "sellable", 4, "center"),
            Column("Boxes", "boxes", 2, "center"),
            Column("Strips", "strips", 2, "center"),
            Column("Loose", "units", 2, "center"),
            Column("Quarantined", "quarantined", 3, "center"),
            Column("Batches", render=actions_cell(("view", PRIMARY, self.open_batches)), weight=2, anchor="center"),
        ]
        self.table = DataTable(self.body, columns, page_size=8)
        self.table.pack(fill="x")
        self.load()
        self.add_buttons(("Close", self.destroy, "neutral"), ("Expired Stock", self.open_expired, "outline"))
        self.present()

    def load(self) -> None:
        try:
            found = self.inventory.get_stock_summary()
        except Exception as error:
            self.table.show_message(error_text(error))
            return
        rows = []
        for stock in found:
            self.names[stock.medicine_id] = stock.medicine_name
            rows.append(self._row(stock))
        self.table.set_rows(rows)

    @staticmethod
    def _row(stock: StockRow) -> dict:
        return {"medicine_id": stock.medicine_id, "name": stock.medicine_name, "boxes": stock.boxes,
                "strips": stock.strips, "units": stock.units, "sellable": stock.sellable,
                "quarantined": stock.quarantined}

    def open_batches(self, row: dict) -> None:
        medicine_id = row["medicine_id"]
        BatchDialog(self, f"Batches - {row['name']}", lambda: self.inventory.get_stock(medicine_id),
                    self.inventory, self.session, self.names, self.load)

    def open_expired(self) -> None:
        BatchDialog(self, "Expired Stock", self.inventory.get_expired_stock, self.inventory, self.session,
                    self.names, self.load)


class BatchDialog(Dialog):
    """Batches with quarantine, release, dispose and adjust actions. Reloads itself after each change."""

    def __init__(self, master: tk.Misc, title: str, fetch: Callable[[], list[InventoryBatch]],
                 inventory: InventoryService, session: Session, names: dict[int, str],
                 on_change: Callable[[], None]):
        super().__init__(master, title, width=940)
        self.fetch = fetch
        self.inventory = inventory
        self.session = session
        self.names = names
        self.on_change = on_change
        buttons = []
        for name, icon, color, _, _ in ACTIONS:
            buttons.append((icon, color, lambda row, action=name: self.ask(action, row)))
        columns = [
            Column("Medicine", "name", 3),
            Column("Batch", "batch", 2),
            Column("Expiry", "expiry", 3),
            Column("Total", "total", 2, "center"),
            Column("Remaining", "remaining", 3, "center"),
            Column("Quarantined", "quarantined", 3, "center"),
            Column("Status", render=badge_cell("status", STATUS_STYLES), weight=3),
            Column("Actions", render=actions_cell(*buttons), weight=4, anchor="center"),
        ]
        self.table = DataTable(self.body, columns, page_size=6)
        self.table.pack(fill="x")
        hint = "Actions: quarantine, release, dispose (quarantined stock only), adjust total."
        tk.Label(self.body, text=hint, font=BODY, fg=MUTED, bg=self.body["bg"], anchor="w").pack(fill="x", pady=(8, 0))
        self.load()
        self.add_buttons(("Close", self.destroy, "neutral"))
        self.present()

    def load(self) -> None:
        try:
            batches = self.fetch()
        except Exception as error:
            self.table.show_message(error_text(error))
            return
        self.table.set_rows([self._row(b) for b in batches])

    def _row(self, batch: InventoryBatch) -> dict:
        expired = is_expired(batch.expiry_date)
        if expired:
            status = "Expired"
        elif batch.quarantined_quantity > 0:
            status = "Quarantined"
        else:
            status = "OK"
        name = self.names.get(batch.medicine_id, f"#{batch.medicine_id}")
        return {"batch_id": batch.inventory_batch_id, "name": name, "batch": batch.batch_number,
                "expiry": format_date(batch.expiry_date), "total": batch.total_base_quantity,
                "remaining": 0 if expired else batch.total_base_quantity - batch.quarantined_quantity,
                "quarantined": batch.quarantined_quantity, "status": status}

    def ask(self, name: str, row: dict) -> None:
        """Open a small form for the chosen action, asking the quantity and the reason."""
        for action, _, _, title, label in ACTIONS:
            if action == name:
                fields = [Field("quantity", label), Field("reason", "Reason")]
                FormDialog(self, f"{title} - {row['batch']}", fields,
                           lambda values: self.run(name, row["batch_id"], values), submit_text="Confirm")

    def run(self, name: str, batch_id: int, values: dict) -> None:
        quantity = read_quantity(values["quantity"])
        method = getattr(self.inventory, name)
        method(self.session, batch_id, quantity, values["reason"])
        self.load()
        self.on_change()
