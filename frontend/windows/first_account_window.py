import logging
import sqlite3
import tkinter as tk

import pyodbc

from backend.models.user import User
from backend.services.client_registration import request_cashier
from backend.utils.exceptions import DuplicateUsernameError
from backend.utils.db_errors import error_numbers, sql_state
from frontend.components.buttons import Button
from frontend.components.cards import Card
from frontend.components.inputs import make_entry
from frontend.components.scroll_area import ScrollArea
from frontend.styles.theme import BG, BODY, BOLD, BRAND, DANGER, MUTED, SURFACE, TEXT


def account_error(error):
    codes = set(error_numbers(str(error)))
    state = sql_state(error)
    logging.error("First account creation failed. SQL state %s, codes %s", state, sorted(codes))
    if codes & {15023, 15025, 2601, 2627}:
        return "That username is already in use. Choose a different username."
    if codes & {15116, 15117, 15118, 15119}:
        return "SQL Server rejected the password. Try a longer one with upper and lowercase letters, numbers and symbols."
    if state.startswith(("08", "HYT")):
        return "Cannot connect to SQL Server. Check that it is running and try again."
    if codes & {229, 262, 15151, 15247} or state == "28000":
        return "Your Windows account needs permission to create SQL Server logins and database users."
    return f"Could not create the account. SQL Server error {min(codes) if codes else state}."


class FirstAccountWindow(ScrollArea):
    def __init__(self, master, auth, on_done, on_cancel=None):
        super().__init__(master, BG)
        self.auth, self.on_done = auth, on_done
        card = Card(self.body)
        card.pack(pady=24)
        form = tk.Frame(card, bg=SURFACE)
        form.pack(padx=30, pady=24)
        self.cashier = on_cancel is not None
        title = "Create Cashier Account" if self.cashier else "Create Admin Account"
        hint = "An Admin must approve this cashier." if self.cashier else "Set up the store administrator."
        tk.Label(form, text=title, font=BRAND, bg=SURFACE, fg=TEXT).pack(anchor="w")
        tk.Label(form, text=hint,
                 font=BODY, fg=MUTED, bg=SURFACE).pack(anchor="w", pady=(4, 14))

        self.entries = {}
        fields = ["Full Name", "Username", "Password", "Confirm Password"]
        if self.cashier:
            fields.extend(["Admin Username", "Admin Password"])
        for label in fields:
            tk.Label(form, text=label, font=BOLD, bg=SURFACE, fg=TEXT).pack(anchor="w", pady=(10, 3))
            entry = make_entry(form, show="*" if "Password" in label else "")
            entry.pack(fill="x", ipady=6)
            entry.bind("<Return>", lambda _: self.submit())
            self.entries[label] = entry
        self.entries["Full Name"].focus_set()
        self.error = tk.Label(form, fg=DANGER, bg=SURFACE, font=BODY, wraplength=390, justify="left")
        self.error.pack(anchor="w", pady=8)
        Button(form, "Create Account", self.submit, width=390).pack(fill="x")
        if on_cancel:
            Button(form, "Back to Sign In", on_cancel, "neutral", width=390).pack(fill="x", pady=(8, 0))

    def submit(self):
        name = self.entries["Full Name"].get().strip()
        username = self.entries["Username"].get().strip()
        password = self.entries["Password"].get()
        try:
            if not name or len(name) > 100:
                raise ValueError("Enter a full name up to 100 characters.")
            if password != self.entries["Confirm Password"].get():
                raise ValueError("Passwords do not match.")
            if self.cashier:
                approval = self.entries["Admin Password"].get()
                self.entries["Admin Password"].delete(0, "end")
                request_cashier(User(username, "", "cashier", name), password,
                                self.entries["Admin Username"].get().strip(), approval)
            else:
                self.auth.create_first_account(User(username, "", "admin", name), password)
        except DuplicateUsernameError:
            self.error.configure(text="That username is already in use. Choose another.")
        except sqlite3.Error:
            self.error.configure(text="Could not save the preview account. Check access to the database and retry.")
        except pyodbc.Error as error:
            self.error.configure(text=account_error(error))
        except (ValueError, PermissionError) as error:
            self.error.configure(text=str(error))
        else:
            self.on_done()
