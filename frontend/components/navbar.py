import tkinter as tk
from typing import Callable

from frontend.components.brand import Avatar, Logo
from frontend.components.icons import Icon
from frontend.styles.theme import BODY, BORDER, BRAND, SURFACE, TEXT, MUTED

APP_TITLE = "Pharmacy Management System"


class Navbar(tk.Frame):
    """Top bar: logo and app title on the left, the logged-in user menu on the right."""

    def __init__(self, master: tk.Misc, full_name: str, on_change_password: Callable[[], None],
                 on_logout: Callable[[], None]):
        super().__init__(master, bg=SURFACE, height=72, highlightthickness=1, highlightbackground=BORDER)
        self.pack_propagate(False)
        Logo(self).pack(side="left", padx=(24, 12))
        tk.Label(self, text=APP_TITLE, font=BRAND, fg=TEXT, bg=SURFACE).pack(side="left")
        self.menu = tk.Menu(self, tearoff=False, font=BODY)
        self.menu.add_command(label="Change Password", command=on_change_password)
        self.menu.add_separator()
        self.menu.add_command(label="Logout", command=on_logout)
        user = tk.Frame(self, bg=SURFACE, cursor="hand2")
        user.pack(side="right", padx=24)
        Avatar(user).pack(side="left", padx=(0, 10))
        tk.Label(user, text=full_name, font=(BODY[0], 11), fg=TEXT, bg=SURFACE).pack(side="left")
        Icon(user, "chevron_down", 9, MUTED).pack(side="left", padx=(8, 0))
        for widget in (user, *user.winfo_children()):
            widget.bind("<Button-1>", self._open_menu)

    def _open_menu(self, event: tk.Event) -> None:
        self.menu.tk_popup(event.x_root, event.y_root)
