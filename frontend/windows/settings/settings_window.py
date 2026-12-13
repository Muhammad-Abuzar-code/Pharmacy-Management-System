import sqlite3
import tkinter as tk
from dataclasses import replace
from tkinter import filedialog
from typing import Callable

from backend.services.auth_service import AuthService, Session
from backend.services.backup_service import BackupService
from backend.services.settings_service import CURRENCIES, AppSettings, SettingsService
from frontend.components.buttons import Button
from frontend.components.cards import Card
from frontend.components.dialogs import Field, FormDialog, confirm, error_text, show_error, show_info
from frontend.components.icons import Icon
from frontend.components.inputs import labeled, make_combo, make_entry
from frontend.components.page import Page
from frontend.helpers import set_currency_symbol
from frontend.styles.theme import BG, BORDER, HEADING, PAD, PRIMARY, SURFACE
from frontend.windows.users.user_window import UserWindow

MIN_PASSWORD_LENGTH = 8


def open_change_password(master: tk.Misc, auth: AuthService, session: Session) -> FormDialog:
    """Opens the change-password dialog for the logged-in user."""

    def save(values: dict) -> None:
        if len(values["new"]) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"New password must be at least {MIN_PASSWORD_LENGTH} characters.")
        if values["new"] != values["confirm"]:
            raise ValueError("New password and confirmation do not match.")
        auth.change_password(session, values["old"], values["new"])

    fields = [
        Field("old", "Current Password", "password"),
        Field("new", "New Password", "password"),
        Field("confirm", "Confirm New Password", "password"),
    ]
    return FormDialog(master, "Change Password", fields, save, submit_text="Change Password")


class SettingsWindow(Page):
    """Admin-only: pharmacy details, alert preferences, and the signed-in user's profile."""

    def __init__(self, master: tk.Misc, session: Session, auth: AuthService, settings_service: SettingsService,
                 on_logout: Callable[[], None]):
        super().__init__(master, "Settings")
        self.session, self.auth, self.settings_service = session, auth, settings_service
        self.on_logout = on_logout
        # Preview accounts use SQLite. Their sample inventory is only in memory.
        self.backup = None if isinstance(session.connection, sqlite3.Connection) else BackupService()
        saved = settings_service.load()
        self.vars = {
            "pharmacy_name": tk.StringVar(value=saved.pharmacy_name), "address": tk.StringVar(value=saved.address),
            "phone": tk.StringVar(value=saved.phone), "email": tk.StringVar(value=saved.email),
            "currency": tk.StringVar(value=saved.currency),
            "low_stock_threshold": tk.StringVar(value=str(saved.low_stock_threshold)),
            "expiry_alert_days": tk.StringVar(value=str(saved.expiry_alert_days)),
            "backup_folder": tk.StringVar(value=saved.backup_folder),
        }
        self.auto_backup = tk.BooleanVar(value=saved.auto_backup_on_exit)
        self._build_pharmacy_section()
        self._build_preferences_section()
        self._build_profile_section()
        self._build_backup_section()
        self._build_save_bar()

    def _section(self, icon: str, title: str, columns: int) -> tuple[tk.Frame, tk.Frame]:
        """Returns (header, grid) frames for a titled card whose fields are laid out in `columns` columns."""
        card = Card(self)
        card.pack(fill="x", padx=PAD, pady=(0, 14))
        header = tk.Frame(card, bg=SURFACE)
        header.pack(fill="x", padx=20, pady=(14, 8))
        Icon(header, icon, 16, PRIMARY).pack(side="left", padx=(0, 10))
        tk.Label(header, text=title, font=HEADING, fg=PRIMARY, bg=SURFACE).pack(side="left")
        grid = tk.Frame(card, bg=SURFACE)
        grid.pack(fill="x", padx=20, pady=(0, 14))
        for column in range(columns):
            grid.columnconfigure(column, weight=1, uniform="fields")
        return header, grid

    @staticmethod
    def _place(grid: tk.Frame, field: tk.Frame, row: int, column: int, last: bool) -> None:
        field.grid(row=row, column=column, sticky="new", padx=(0, 0 if last else 16), pady=(0, 8))

    def _build_pharmacy_section(self) -> None:
        _, grid = self._section("store", "1. Pharmacy Info", 2)
        fields = [("Pharmacy Name", "pharmacy_name"), ("Address", "address"), ("Phone", "phone"), ("Email", "email")]
        for index, (label, key) in enumerate(fields):
            field = labeled(grid, label, lambda p, k=key: make_entry(p, self.vars[k]))
            self._place(grid, field, index // 2, index % 2, index % 2 == 1)

    def _build_preferences_section(self) -> None:
        _, grid = self._section("sliders", "2. Preferences", 3)
        fields = [
            ("Currency", lambda p: make_combo(p, list(CURRENCIES), self.vars["currency"])),
            ("Low Stock Alert Threshold", lambda p: make_entry(p, self.vars["low_stock_threshold"])),
            ("Expiry Alert Days", lambda p: make_entry(p, self.vars["expiry_alert_days"])),
        ]
        for column, (label, make) in enumerate(fields):
            self._place(grid, labeled(grid, label, make), 0, column, column == 2)

    def _build_profile_section(self) -> None:
        header, grid = self._section("user", "3. User Profile", 3)
        Button(header, "Manage Users", self._open_users, "outline", "suppliers").pack(side="right")
        user = self.session.user
        fields = [("Username", user.username), ("Role", "Administrator" if user.role == "admin" else "Cashier")]
        for column, (label, value) in enumerate(fields):
            text = tk.StringVar(value=value)
            self._place(grid, labeled(grid, label, lambda p, t=text: make_entry(p, t, readonly=True)), 0, column, False)
        Button(grid, "Change Password", lambda: open_change_password(self, self.auth, self.session), "outline",
               "lock", width=240).grid(row=0, column=2, sticky="se", pady=(0, 8))

    def _build_backup_section(self) -> None:
        header, grid = self._section("save", "4. Backup and Restore", 2)
        Button(header, "Restore", self._restore, "outline").pack(side="right", padx=(8, 0))
        Button(header, "Back Up Now", self._back_up, "outline").pack(side="right")
        folder = labeled(grid, "Backup Folder", lambda p: make_entry(p, self.vars["backup_folder"]))
        self._place(grid, folder, 0, 0, False)
        check = tk.Checkbutton(grid, text="Back up automatically when the app closes", variable=self.auto_backup,
                               bg=SURFACE, anchor="w")
        check.grid(row=0, column=1, sticky="sw", pady=(0, 14))

    def _back_up(self) -> None:
        if self.backup is None:
            show_info("Backup", "Database backups are unavailable in Preview.")
            return
        folder = self.vars["backup_folder"].get().strip()
        if not folder:
            folder = filedialog.askdirectory(title="Choose the backup folder")
        if not folder:
            return
        try:
            path = self.backup.backup_to_folder(self.session, folder)
        except Exception as error:
            show_error("Backup", f"Backup failed: {error_text(error)}")
            return
        self.vars["backup_folder"].set(folder)
        show_info("Backup", f"Backup saved and checked:\n{path}")

    def _restore(self) -> None:
        if self.backup is None:
            show_info("Restore", "Database restore is unavailable in Preview.")
            return
        path = filedialog.askopenfilename(title="Choose a backup file", filetypes=[("Backup files", "*.bak")])
        if not path:
            return
        if not confirm("Restore", "Restoring replaces ALL current data with this backup. Continue?"):
            return
        try:
            self.backup.restore_from_file(self.session, path)
        except Exception as error:
            show_error("Restore", f"Restore failed: {error_text(error)}")
            return
        show_info("Restore", "Restore finished. You will be logged out now.")
        self.on_logout()

    def _build_save_bar(self) -> None:
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", pady=(4, 0))
        tk.Frame(bar, bg=BORDER, height=1).pack(fill="x", padx=PAD)
        Button(bar, "Save Changes", self._save, "primary", "save", width=240).pack(pady=14)

    def _open_users(self) -> None:
        UserWindow(self, self.auth, self.session)

    def _read_settings(self) -> AppSettings:
        values = {key: var.get().strip() for key, var in self.vars.items()}
        for key, label in (("low_stock_threshold", "Low Stock Alert Threshold"), ("expiry_alert_days", "Expiry Alert Days")):
            if not values[key].isdecimal():
                raise ValueError(f"{label} must be a whole number of zero or more.")
            values[key] = int(values[key])
        if not values["pharmacy_name"]:
            raise ValueError("Pharmacy Name is required.")
        return replace(AppSettings(), auto_backup_on_exit=self.auto_backup.get(), **values)

    def _save(self) -> None:
        try:
            settings = self._read_settings()
            self.settings_service.save(settings)
        except ValueError as error:
            show_error("Settings", error_text(error))
            return
        except OSError as error:
            show_error("Settings", f"Could not save settings: {error}")
            return
        set_currency_symbol(settings.currency_symbol)
        show_info("Settings", "Your changes have been saved.")
