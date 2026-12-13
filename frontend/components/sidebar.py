import tkinter as tk
from typing import Callable

from frontend.components.icons import ICONS, icon_font
from frontend.components.shapes import round_rect
from frontend.styles.theme import BODY, BORDER, PRIMARY, PRIMARY_SOFT, SURFACE, TEXT

# page name -> (label, icon); order is the menu order
MENU = {
    "dashboard": ("Dashboard", "dashboard"),
    "medicines": ("Medicines", "medicines"),
    "sales": ("Sales", "sales"),
    "purchases": ("Purchases", "purchases"),
    "suppliers": ("Suppliers", "suppliers"),
    "reports": ("Reports", "reports"),
    "settings": ("Settings", "settings"),
}
CASHIER_PAGES = ("dashboard", "sales")
ITEM_HEIGHT = 40
WIDTH = 194


class NavItem(tk.Canvas):
    """One menu row: a rounded highlight, an icon and a label."""

    def __init__(self, master: tk.Misc, label: str, icon: str, on_click: Callable[[], None]):
        super().__init__(master, height=ITEM_HEIGHT, bg=SURFACE, highlightthickness=0, cursor="hand2")
        self.label, self.icon = label, icon
        self.active = False
        self.hover = False
        self.bind("<Configure>", lambda _: self._draw())
        self.bind("<Enter>", lambda _: self._set_hover(True))
        self.bind("<Leave>", lambda _: self._set_hover(False))
        self.bind("<Button-1>", lambda _: on_click())

    def set_active(self, active: bool) -> None:
        self.active = active
        self._draw()

    def _set_hover(self, hover: bool) -> None:
        self.hover = hover
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        fill = PRIMARY if self.active else PRIMARY_SOFT if self.hover else SURFACE
        color = SURFACE if self.active else TEXT
        round_rect(self, 0, 0, self.winfo_width(), ITEM_HEIGHT, 8, fill=fill, outline=fill)
        self.create_text(20, ITEM_HEIGHT / 2, text=ICONS[self.icon][1], font=icon_font(self.icon, 14),
                         fill=color, anchor="w")
        self.create_text(52, ITEM_HEIGHT / 2, text=self.label, font=(BODY[0], 11), fill=color, anchor="w")


class Sidebar(tk.Frame):
    """Role-aware navigation menu; calls `on_select(page_name)` when an item is clicked."""

    def __init__(self, master: tk.Misc, role: str, on_select: Callable[[str], None]):
        super().__init__(master, bg=SURFACE, width=WIDTH, highlightthickness=1, highlightbackground=BORDER)
        self.pack_propagate(False)
        self.items: dict[str, NavItem] = {}
        for page, (label, icon) in MENU.items():
            if role == "admin" or page in CASHIER_PAGES:
                item = NavItem(self, label, icon, lambda p=page: on_select(p))
                item.pack(fill="x", padx=12, pady=(14 if not self.items else 4, 0))
                self.items[page] = item

    def set_active(self, page: str) -> None:
        for name, item in self.items.items():
            item.set_active(name == page)
