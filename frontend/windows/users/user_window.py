import tkinter as tk
from dataclasses import replace

from backend.models.user import User
from backend.config.settings import Settings
from backend.services.auth_service import AuthService, Session
from backend.services.client_registration import request_cashier
from frontend.components.buttons import Button
from frontend.components.dialogs import Dialog, Field, FormDialog, confirm, error_text, show_error
from frontend.components.tables import Column, DataTable, actions_cell, badge_cell
from frontend.styles.theme import DANGER, PRIMARY, SURFACE

ROLE_STYLES = {"Admin": "info", "Cashier": "success"}
ACTIVE_STYLES = {"Active": "success", "Inactive": "danger"}
MIN_PASSWORD_LENGTH = 8


class UserWindow(Dialog):
    """Admin-only dialog (opened from Settings): list users, add and edit accounts, and activate or deactivate them."""

    def __init__(self, master: tk.Misc, auth: AuthService, session: Session):
        super().__init__(master, "Manage Users", width=720)
        self.auth, self.session = auth, session
        columns = [
            Column("Full Name", "name", 3),
            Column("Username", "username", 3),
            Column("Role", render=badge_cell("role", ROLE_STYLES), weight=2),
            Column("Status", render=badge_cell("status", ACTIVE_STYLES), weight=2),
            Column("Actions", render=actions_cell(("edit", PRIMARY, self.edit), ("power", DANGER, self.toggle_active)), weight=2, anchor="center"),
        ]
        top = tk.Frame(self.body, bg=SURFACE)
        top.pack(fill="x", pady=(0, 12))
        if Settings.is_client():
            columns.pop()  # Role changes and activation require the server.
        title = "Add Cashier" if Settings.is_client() else "Add User"
        Button(top, title, self.add, "primary", "add").pack(side="right")
        self.table = DataTable(self.body, columns, page_size=5)
        self.table.pack(fill="x")
        self.add_buttons(("Close", self.destroy, "neutral"))
        self.load()
        self.present()

    def load(self) -> None:
        try:
            users = self.auth.list_users(self.session)
        except Exception as error:
            self.table.show_message(error_text(error))
            return
        self.table.set_rows([{
            "user": u, "name": u.full_name, "username": u.username, "role": u.role.title(),
            "status": "Active" if u.is_active else "Inactive",
        } for u in users])

    def toggle_active(self, row: dict) -> None:
        user: User = row["user"]
        if user.user_id == self.session.user.user_id:
            show_error("Manage Users", "You cannot deactivate your own account.")
            return
        action = "Deactivate" if user.is_active else "Activate"
        if not confirm(f"{action} User", f"{action} {user.username}?"):
            return
        try:
            self.auth.set_user_active(self.session, user.user_id, not user.is_active)
        except Exception as error:
            show_error("Manage Users", error_text(error))
            return
        self.load()

    def add(self) -> None:
        fields = [
            Field("name", "Full Name"),
            Field("username", "Username"),
            Field("role", "Role", "combo", ("admin", "cashier")),
            Field("password", "Password", "password"),
        ]
        if Settings.is_client():
            fields.pop(2)
            fields.append(Field("approval", "Your Admin Password", "password"))
            FormDialog(self, "Add Cashier", fields, self._create)
        else:
            FormDialog(self, "Add User", fields, self._create, {"role": "cashier"})

    def _create(self, values: dict) -> None:
        if len(values["password"]) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
        role = "cashier" if Settings.is_client() else values["role"]
        user = User(values["username"], "", role, values["name"])
        if Settings.is_client():
            request_cashier(user, values["password"], self.session.user.username, values["approval"])
        else:
            self.auth.register(self.session, user, values["password"])
        self.load()

    def edit(self, row: dict) -> None:
        user: User = row["user"]
        fields = [
            Field("name", "Full Name"),
            Field("role", "Role", "combo", ("admin", "cashier")),
            Field("license", "License Number", required=False),
            Field("counter", "Counter Number", required=False),
        ]
        initial = {"name": user.full_name, "role": user.role, "license": user.license_number,
                   "counter": user.counter_no}
        FormDialog(self, f"Edit {user.username}", fields, lambda values: self._update(user, values), initial)

    def _update(self, user: User, values: dict) -> None:
        counter = values["counter"]
        if counter != "" and not counter.isdigit():
            raise ValueError("Counter number must be a whole number.")
        counter_no = int(counter) if counter != "" else None
        changed = replace(user, full_name=values["name"], role=values["role"],
                          license_number=values["license"] or None, counter_no=counter_no)
        self.auth.update_user(self.session, changed)
        self.load()
