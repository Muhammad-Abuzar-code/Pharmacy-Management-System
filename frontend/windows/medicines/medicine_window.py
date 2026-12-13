import tkinter as tk
from decimal import Decimal
from tkinter import filedialog

from backend.models.medicine import Medicine
from backend.services.auth_service import Session
from backend.services.category_service import CategoryService
from backend.services.inventory_service import InventoryService
from backend.services.medicine_service import MedicineService
from backend.utils.helpers import is_expired
from backend.utils.quantity import split_base
from backend.utils.validators import is_positive_decimal, parse_decimal
from frontend.components.dialogs import Dialog, Field, FormDialog, confirm, error_text, show_error, show_info
from frontend.components.page import ListPage
from frontend.components.tables import Column, badge_cell
from frontend.helpers import export_csv, format_money, format_percent, stock_level
from frontend.styles.theme import BOLD, HEADING, MUTED, PRIMARY_DARK, PRIMARY_SOFT, SURFACE, TEXT
from frontend.windows.categories.category_window import CategoryWindow
from frontend.windows.inventory.stock_window import StockWindow
from frontend.windows.purchases.new_purchase_dialog import NewPurchaseDialog

STOCK_STYLES = {"In Stock": "success", "Low Stock": "warning", "Out of Stock": "danger"}
EXPORT_COLUMNS = (("Medicine Name", "name"), ("Category", "category"), ("Manufacturer", "manufacturer"),
                  ("Selling Price", "price"), ("Min Stock", "min_stock"), ("Prescription", "prescription"),
                  ("Stock Level", "level"))


class MedicineWindow(ListPage):
    """Admin-only: list, search, add, edit, delete and export medicines."""

    search_keys = ("name", "category", "manufacturer")

    def __init__(self, master: tk.Misc, medicines: MedicineService, categories: CategoryService,
                 inventory: InventoryService, session: Session | None = None, purchases=None, suppliers=None):
        self.medicines, self.categories, self.inventory = medicines, categories, inventory
        self.session = session
        self.purchases, self.suppliers = purchases, suppliers
        self.show_inactive = False
        columns = [
            Column("Medicine Name", "name", 5),
            Column("Manufacturer", "manufacturer", 3),
            Column("Category", "category", 2, min_width=111),
            Column("Remaining (units)", "on_hand", anchor="center"),
            Column("Stock level", "level", anchor="center", render=badge_cell("level", STOCK_STYLES),
                   min_width=126),
        ]
        super().__init__(master, "Medicine Inventory", "Search medicines by name, category, or manufacturer...",
                         columns)
        self.table.on_row_click = self.show_details
        self.stock_filter = tk.StringVar(self, "All")
        for level in ("All", *STOCK_STYLES):
            tk.Radiobutton(self.summary, text=level, variable=self.stock_filter, value=level,
                           command=self.refresh_filters, indicatoron=False, font=BOLD, padx=12, pady=6,
                           fg=PRIMARY_DARK, bg=SURFACE, selectcolor="#dbeafe", activebackground=PRIMARY_SOFT,
                           activeforeground=PRIMARY_DARK, relief="flat", offrelief="flat", bd=0,
                           cursor="hand2").pack(side="left", padx=(0, 4))
        if session:
            self.toolbar.add_button("Stock", self.open_stock, "outline", "box")
        self.toolbar.add_button("Inactive / Active", self.toggle_inactive, "outline", "filter")
        self.toolbar.add_button("Export CSV", self.export, "outline", "download")
        self.toolbar.add_button("Add New Medicine", self.add, "primary", "add")
        self.load()

    def row_allowed(self, row: dict) -> bool:
        return self.stock_filter.get() in ("All", row["level"])

    def fetch_rows(self) -> list[dict]:
        category_names = {c.category_id: c.name for c in self.categories.list_categories()}
        rows = []
        if self.show_inactive:
            listed = self.medicines.list_inactive()
        else:
            listed = self.medicines.list_medicines()
        for medicine in listed:
            batches = self.inventory.get_stock(medicine.medicine_id)
            on_hand = sum(b.total_base_quantity - b.quarantined_quantity for b in batches
                          if not is_expired(b.expiry_date))
            rows.append({
                "medicine": medicine,
                "name": medicine.name,
                "category": category_names.get(medicine.category_id, "—"),
                "manufacturer": medicine.manufacturer or "—",
                "price": format_money(medicine.selling_price_per_unit),
                "min_stock": str(medicine.minimum_stock),
                "prescription": "Yes" if medicine.prescription_required else "No",
                "level": stock_level(on_hand, medicine.minimum_stock),
                "on_hand": on_hand,
            })
        return rows

    def show_details(self, row: dict) -> None:
        medicine = row["medicine"]
        boxes, strips, units = split_base(row["on_hand"], medicine.units_per_strip, medicine.strips_per_box)
        details = [
            ("Medicine Name", medicine.name), ("Manufacturer", row["manufacturer"]),
            ("Category", row["category"]), ("Minimum Stock (units)", medicine.minimum_stock),
            ("Units per Strip", medicine.units_per_strip), ("Strips per Box", medicine.strips_per_box),
            ("Selling Price per Unit", row["price"]), ("Tax Percent", format_percent(medicine.tax_percent)),
            ("Selling Price per Strip", format_money(medicine.selling_price_per_strip)),
            ("Selling Price per Box", format_money(medicine.selling_price_per_box)),
            ("Number of Boxes Available", boxes), ("Prescription Required", row["prescription"]),
            ("Remaining Strips and Units", f"{strips} strips, {units} units"), ("Stock Level", row["level"]),
            ("Remaining (units)", row["on_hand"]),
        ]
        dialog = Dialog(self, "Medicine Details", width=560)
        grid = tk.Frame(dialog.body, bg=SURFACE)
        grid.pack(fill="x")
        for index, (label, value) in enumerate(details):
            cell = tk.Frame(grid, bg=SURFACE)
            cell.grid(row=index // 2, column=index % 2, sticky="nw", padx=8, pady=6)
            tk.Label(cell, text=label, font=BOLD, fg=MUTED, bg=SURFACE).pack(anchor="w")
            tk.Label(cell, text=str(value), font=HEADING, fg=TEXT, bg=SURFACE,
                     wraplength=260, justify="left").pack(anchor="w")
        grid.columnconfigure((0, 1), weight=1, uniform="details")

        def run(action):
            dialog.destroy()
            action(row)

        dialog.add_buttons(("Close", dialog.destroy, "neutral"))
        if self.show_inactive:
            dialog.add_buttons(("Reactivate", lambda: run(self.reactivate), "primary"))
        else:
            dialog.add_buttons(("Edit", lambda: run(self.edit), "primary"),
                               ("Delete", lambda: run(self.delete), "danger"))
        dialog.present()

    def open_stock(self) -> None:
        stock = StockWindow(self, self.inventory, self.session)

        def refresh_after_close(event):
            if event.widget is stock and self.table.winfo_exists():
                self.load()

        stock.bind("<Destroy>", refresh_after_close)

    def toggle_inactive(self) -> None:
        self.show_inactive = not self.show_inactive
        self.stock_filter.set("All")
        self.title_label.configure(text="INACTIVE MEDICINES" if self.show_inactive else "MEDICINE INVENTORY")
        self.load()

    def reactivate(self, row: dict) -> None:
        try:
            self.medicines.reactivate_medicine(row["medicine"].medicine_id)
        except Exception as error:
            show_error("Reactivate Failed", error_text(error))
            return
        self.load()

    def add(self) -> None:
        self._open_form("Add New Medicine", None)

    def edit(self, row: dict) -> None:
        self._open_form("Edit Medicine", row["medicine"])

    def delete(self, row: dict) -> None:
        if not confirm("Delete Medicine", f"Move {row['name']} to inactive medicines?"):
            return
        try:
            self.medicines.delete_medicine(row["medicine"].medicine_id)
        except Exception as error:
            show_error("Delete Failed", error_text(error))
            return
        self.load()

    def export(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV files", "*.csv")],
                                            initialfile="medicines.csv")
        if not path:
            return
        titles = [title for title, _ in EXPORT_COLUMNS]
        try:
            export_csv(path, titles, [[row[key] for _, key in EXPORT_COLUMNS] for row in self.visible])
        except OSError as error:
            show_error("Export Failed", error_text(error))
            return
        show_info("Export Complete", f"Saved {len(self.visible)} medicines to {path}.")

    def _open_form(self, title: str, medicine: Medicine | None) -> None:
        try:
            category_names = {c.name: c.category_id for c in self.categories.list_categories()}
        except Exception as error:
            show_error(title, error_text(error))
            return
        current = next((n for n, i in category_names.items() if medicine and i == medicine.category_id), None)
        fields = [
            Field("name", "Medicine Name"),
            Field("manufacturer", "Manufacturer", required=False),
            Field("category", "Category", "combo", tuple(category_names)),
            Field("min_stock", "Minimum Stock (units)"),
            Field("units_per_strip", "Units per Strip"),
            Field("strips_per_box", "Strips per Box"),
            Field("price_unit", "Selling Price per Unit"),
            Field("price_strip", "Selling Price per Strip (auto if blank)", required=False),
            Field("price_box", "Selling Price per Box (auto if blank)", required=False),
            Field("prescription", "Prescription required", "check"),
        ]
        initial = {"units_per_strip": 1, "strips_per_box": 1}
        if medicine is None:
            fields.insert(-1, Field("boxes", "Number of Boxes", required=False))
            initial["boxes"] = 0
        if medicine:
            initial = {
                "name": medicine.name, "manufacturer": medicine.manufacturer, "category": current,
                "min_stock": medicine.minimum_stock, "units_per_strip": medicine.units_per_strip,
                "strips_per_box": medicine.strips_per_box, "price_unit": medicine.selling_price_per_unit,
                "price_strip": medicine.selling_price_per_strip,
                "price_box": medicine.selling_price_per_box, "prescription": medicine.prescription_required,
            }

        def save(values: dict) -> None:
            self._save(values, medicine)

        def manage_categories() -> None:
            CategoryWindow(form, self.categories, lambda: self._refresh_categories(form))

        form = FormDialog(self, title, fields, save, initial, links=(("Manage categories…", manage_categories),),
                          columns=2)

    def _refresh_categories(self, form: FormDialog) -> None:
        form.set_options("category", [c.name for c in self.categories.list_categories()])

    def _save(self, values: dict, medicine: Medicine | None) -> None:
        units_per_strip = self._whole_number(values["units_per_strip"], "Units per Strip", 1)
        strips_per_box = self._whole_number(values["strips_per_box"], "Strips per Box", 1)
        min_stock = self._whole_number(values["min_stock"], "Minimum Stock", 0)
        price_unit = self._price(values["price_unit"], "Selling Price per Unit")
        # A blank strip or box price is worked out from the unit price.
        if values["price_strip"]:
            price_strip = self._price(values["price_strip"], "Selling Price per Strip")
        else:
            price_strip = price_unit * units_per_strip
        if values["price_box"]:
            price_box = self._price(values["price_box"], "Selling Price per Box")
        else:
            price_box = price_strip * strips_per_box
        category_ids = {c.name: c.category_id for c in self.categories.list_categories()}
        if values["category"] not in category_ids:
            raise ValueError("Choose an existing category.")
        updated = Medicine(
            name=values["name"],
            units_per_strip=units_per_strip,
            strips_per_box=strips_per_box,
            selling_price_per_unit=price_unit,
            selling_price_per_strip=price_strip.quantize(Decimal("0.01")),
            selling_price_per_box=price_box.quantize(Decimal("0.01")),
            category_id=category_ids[values["category"]],
            manufacturer=values["manufacturer"] or None,
            tax_percent=medicine.tax_percent if medicine else Decimal("0"),
            minimum_stock=min_stock,
            prescription_required=values["prescription"],
            medicine_id=medicine.medicine_id if medicine else None,
        )
        if medicine:
            self.medicines.update_medicine(updated)
        else:
            boxes = self._whole_number(values.get("boxes") or "0", "Number of Boxes", 0)
            if boxes:
                suppliers = self.suppliers.list_suppliers()
                if not suppliers:
                    raise ValueError("Add a supplier first, or enter 0 boxes to save without stock.")
            self.medicines.add_medicine(updated)
            if boxes:
                # Open the purchase after the medicine form releases its modal grab.
                self.after_idle(lambda: NewPurchaseDialog(self, self.purchases, suppliers, [updated],
                                                          self.session.user.user_id, self.load, boxes))
        self.load()

    @staticmethod
    def _whole_number(raw: str, label: str, smallest: int) -> int:
        if not raw.isdigit() or int(raw) < smallest:
            raise ValueError(f"{label} must be a whole number, {smallest} or more.")
        return int(raw)

    @staticmethod
    def _price(raw: str, label: str) -> Decimal:
        price = parse_decimal(raw)
        if not is_positive_decimal(price):
            raise ValueError(f"{label} must be greater than zero.")
        return price.quantize(Decimal("0.01"))
