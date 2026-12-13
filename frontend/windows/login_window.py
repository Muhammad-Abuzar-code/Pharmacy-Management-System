import tkinter as tk
from typing import Callable

import pyodbc

from backend.services.auth_service import AuthService, Session
from frontend.components.brand import Logo
from frontend.components.buttons import Button
from frontend.components.cards import Card
from frontend.components.dialogs import error_text
from frontend.components.inputs import INPUT_IPADY, make_entry
from frontend.components.navbar import APP_TITLE
from frontend.styles.theme import BG, BODY, BOLD, BRAND, DANGER, MUTED, SURFACE, TEXT

CARD_WIDTH = 380


class LoginWindow(tk.Frame):
    """Authenticates a user via AuthService and hands the resulting Session to `on_login`."""

    def __init__(self, master: tk.Misc, auth: AuthService, on_login: Callable[[Session], None], on_cashier=None):
        super().__init__(master, bg=BG)
        self.auth = auth
        self.on_login = on_login
        self.username = tk.StringVar()
        self.password = tk.StringVar()
        card = Card(self)
        card.place(relx=0.5, rely=0.5, anchor="center")
        form = tk.Frame(card, bg=SURFACE)
        form.pack(padx=36, pady=32)
        Logo(form, 56).pack()
        tk.Label(form, text=APP_TITLE, font=BRAND, fg=TEXT, bg=SURFACE).pack(pady=(12, 2))
        tk.Label(form, text="Sign in to continue", font=BODY, fg=MUTED, bg=SURFACE).pack(pady=(0, 20))
        self.user_entry = self._add_field(form, "Username", self.username)
        self._add_field(form, "Password", self.password, show="•")
        self.error = tk.Label(form, text="", font=BODY, fg=DANGER, bg=SURFACE, wraplength=CARD_WIDTH - 40)
        self.error.pack(pady=(0, 8))
        Button(form, "Sign In", self._submit, width=CARD_WIDTH - 40).pack()
        if on_cashier:
            Button(form, "Create Cashier Account", on_cashier, "outline", width=CARD_WIDTH - 40).pack(pady=(8, 0))
        self.user_entry.focus_set()
        master.bind("<Return>", lambda _: self._submit())

    def _add_field(self, parent: tk.Misc, label: str, variable: tk.StringVar, show: str = "") -> tk.Entry:
        tk.Label(parent, text=label, font=BOLD, fg=TEXT, bg=SURFACE, anchor="w").pack(fill="x")
        entry = make_entry(parent, variable, show)
        entry.pack(fill="x", pady=(4, 14), ipady=INPUT_IPADY)
        return entry

    def _submit(self) -> None:
        username, password = self.username.get().strip(), self.password.get()
        if not username or not password:
            self.error.configure(text="Enter your username and password.")
            return
        try:
            session = self.auth.login(username, password)
        except pyodbc.Error:
            self.error.configure(text="Could not sign in. Check your credentials and the database connection.")
            return
        except Exception as error:  # domain errors (bad password, inactive user) map to friendly text
            self.error.configure(text=error_text(error))
            return
        self.master.unbind("<Return>")
        self.on_login(session)
