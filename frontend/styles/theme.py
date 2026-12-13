from tkinter import ttk

# Colors
PRIMARY = "#2563eb"
PRIMARY_DARK = "#1d4ed8"
PRIMARY_SOFT = "#eff6ff"
DANGER = "#dc2626"
SUCCESS = "#16a34a"
BG = "#f9fafb"
SURFACE = "#ffffff"
BORDER = "#e5e7eb"
BORDER_DARK = "#d1d5db"
HEADER_BG = "#f9fafb"
TEXT = "#111827"
MUTED = "#6b7280"

# Fonts
FONT = "Segoe UI"
BODY = (FONT, 9)
BOLD = (FONT, 9, "bold")
SMALL = (FONT, 9)
HEADING = (FONT, 11, "bold")
TITLE = (FONT, 17, "bold")
BRAND = (FONT, 14, "bold")
STAT = (FONT, 20, "bold")

# Spacing
PAD = 16

# Badge name -> (text color, fill color, outline color)
BADGES = {
    "success": ("#15803d", "#dcfce7", "#86efac"),
    "warning": ("#c2410c", "#ffedd5", "#fdba74"),
    "danger": ("#b91c1c", "#fee2e2", "#fca5a5"),
    "info": ("#1d4ed8", "#dbeafe", "#93c5fd"),
    "blue": ("#ffffff", "#3b82f6", "#3b82f6"),
    "orange": ("#ffffff", "#f59e0b", "#f59e0b"),
    "green": ("#ffffff", "#22c55e", "#22c55e"),
    "gray": ("#ffffff", "#9ca3af", "#9ca3af"),
    "slate": ("#ffffff", "#7c9be8", "#7c9be8"),
}

# Soft tile colors behind dashboard/report icons: name -> (tile, icon)
TILES = {
    "blue": ("#dbeafe", "#2563eb"),
    "green": ("#dcfce7", "#16a34a"),
    "orange": ("#ffedd5", "#ea580c"),
    "red": ("#fee2e2", "#dc2626"),
    "purple": ("#ede9fe", "#7c3aed"),
}


def apply_theme(root) -> None:
    """Configures the ttk widgets that have no tk equivalent (combobox, scrollbar, treeview)."""
    root.configure(bg=SURFACE)
    root.option_add("*Font", BODY)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("TCombobox", fieldbackground=SURFACE, background=SURFACE, bordercolor=BORDER_DARK,
                    lightcolor=SURFACE, darkcolor=SURFACE, arrowcolor=MUTED, padding=(6, 9))
    style.map("TCombobox", fieldbackground=[("readonly", SURFACE)], bordercolor=[("focus", PRIMARY)])
    style.configure("Vertical.TScrollbar", background=BORDER, troughcolor=BG, bordercolor=BG, arrowcolor=MUTED)
    style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, rowheight=30,
                    bordercolor=BORDER, font=BODY, foreground=TEXT)
    style.configure("Treeview.Heading", background=HEADER_BG, foreground=TEXT, font=BOLD, relief="flat", padding=6)
    style.map("Treeview", background=[("selected", PRIMARY_SOFT)], foreground=[("selected", TEXT)])
