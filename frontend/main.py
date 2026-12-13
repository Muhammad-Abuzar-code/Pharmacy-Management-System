import logging
import tkinter as tk
from tkinter import messagebox
from typing import Callable, Optional

import pyodbc

from backend.config.logging_config import start_logging
from backend.config.paths import client_welcome_marker
from backend.config.settings import Settings
from backend.services.auth_service import AuthService, Session
from backend.services.backup_service import BackupService
from backend.services.client_registration import start_registration
from backend.services.settings_service import SettingsService
from backend.utils.db_errors import error_numbers, sql_state
from database.setup_database import initialize_database
from frontend.components.navbar import APP_TITLE
from frontend.helpers import set_currency_symbol
from frontend.styles.theme import apply_theme
from frontend.windows.login_window import LoginWindow
from frontend.windows.first_account_window import FirstAccountWindow
from frontend.windows.main_window import MainWindow, Services

WINDOW_SIZE = (1280, 780)
MIN_SIZE = (850, 500)
SCREEN_FRACTION = 0.95


def fit_to_screen(root: tk.Tk) -> None:
    """Centers the window, shrinking it (and its minimum size) on screens smaller than the design size."""
    screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
    width, height = (min(size, int(limit * SCREEN_FRACTION)) for size, limit in zip(WINDOW_SIZE, (screen_w, screen_h)))
    height = min(height, screen_h - 90)
    root.minsize(min(MIN_SIZE[0], width), min(MIN_SIZE[1], height))
    root.geometry(f"{width}x{height}+{(screen_w - width) // 2}+{max((screen_h - height - 80) // 2, 0)}")


def show(root: tk.Tk, build_screen: Callable[[], tk.Frame]) -> None:
    """Replaces whatever the window shows with a freshly built screen."""
    for child in root.winfo_children():
        child.destroy()
    build_screen().pack(fill="both", expand=True)


def backup_on_exit(session: Optional[Session]) -> None:
    """If the settings ask for it, an admin's session saves a backup before the app closes."""
    if session is None:
        return
    settings = SettingsService().load()
    if settings.auto_backup_on_exit:
        BackupService().backup_on_exit(session, settings.backup_folder)


def setup_error(error: Exception) -> str:
    if isinstance(error, (PermissionError, ValueError)):
        return str(error)
    if isinstance(error, OSError):
        return "Could not read the database setup scripts. Check the database/sql folder."
    state = sql_state(error)
    if state.startswith(("08", "HYT")):
        return f"Cannot reach {Settings.DB_SERVER}. Check the server name and that SQL Server is running."
    if state.startswith("IM"):
        return f"Check that {Settings.DB_DRIVER} is installed and matches the configured DB_DRIVER."
    numbers = error_numbers(str(error))
    if Settings.APP_MODE == "client":
        return (f"Cannot access {Settings.DB_NAME} on {Settings.DB_SERVER}. Check the SQL certificate, "
                "the Windows store_client role and server initialization.")
    if state == "28000" or set(numbers).intersection({229, 262, 916, 4060, 15247}):
        return f"Check your Windows account's permissions to open or initialize {Settings.DB_NAME}."
    if state == "23000" or 547 in numbers:
        return "Existing records conflict with a required database constraint. Check the store data before retrying."
    return f"Could not initialize {Settings.DB_NAME} on {Settings.DB_SERVER}. Check medicalstore.log for details."


def main(*, use_sql: bool = True) -> None:
    start_logging()
    root = tk.Tk()
    root.report_callback_exception = lambda kind, error, trace: logging.error(
        "unexpected error", exc_info=(kind, error, trace))
    current: dict = {"session": None}
    root.title(APP_TITLE)
    apply_theme(root)
    fit_to_screen(root)
    set_currency_symbol(SettingsService().load().currency_symbol)
    auth = AuthService()
    welcome = None
    registration = None

    def finish_welcome():
        nonlocal welcome
        if welcome is not None:
            try:
                welcome.parent.mkdir(parents=True, exist_ok=True)
                welcome.touch()
            except OSError:
                logging.warning("Cannot save client welcome preference")
                messagebox.showwarning("Client Setup", "Could not save the client preference. "
                                       "Check write access to the MedicalStore folder in ProgramData.")
            welcome = None

    def close_app() -> None:
        if use_sql:
            backup_on_exit(current["session"])
        root.destroy()

    def show_login() -> None:
        current["session"] = None
        show(root, lambda: LoginWindow(root, auth, show_main, show_cashier if welcome else None))

    def show_cashier():
        root.unbind("<Return>")

        def created():
            finish_welcome()
            show_login()

        show(root, lambda: FirstAccountWindow(root, auth, created, on_cancel=show_login))

    def show_main(session: Session) -> None:
        finish_welcome()
        current["session"] = session

        def log_out() -> None:
            auth.logout(session)
            show_login()

        show(root, lambda: MainWindow(root, session, Services.for_connection(session.connection), log_out))

    root.protocol("WM_DELETE_WINDOW", close_app)
    root.withdraw()
    while True:
        try:
            client = use_sql and Settings.is_client()
            if use_sql and not client:
                initialize_database()
            first_run = auth.needs_setup()
            if client:
                marker = client_welcome_marker()
                if not marker.exists():
                    welcome = marker
            break
        except (pyodbc.Error, OSError, ValueError) as error:
            logging.exception("Database startup failed")
            if not messagebox.askretrycancel("Database Setup", setup_error(error), parent=root):
                root.destroy()
                return
    if use_sql and Settings.APP_MODE == "server":
        try:
            registration = start_registration()
        except (ValueError, OSError, OverflowError) as error:
            messagebox.showwarning("Cashier Registration Offline",
                                   f"Check the server registration host, port and TLS files.\n{error}\n"
                                   "Existing users can still sign in.", parent=root)
    root.deiconify()
    if first_run and not client:
        show(root, lambda: FirstAccountWindow(root, auth, show_login))
    else:
        show_login()
    try:
        root.mainloop()
    finally:
        if registration:
            registration.shutdown()
            registration.server_close()


if __name__ == "__main__":
    main()
