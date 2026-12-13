import tkinter as tk

from frontend.styles.theme import TEXT

ICON_FONT = "Segoe MDL2 Assets"

# Icon name -> (font family, glyph). Pill and dollar are not in the icon font.
ICONS = {
    "dashboard": (ICON_FONT, "\uE80A"),
    "home": (ICON_FONT, "\uE80F"),
    "medicines": ("Segoe UI Emoji", "\U0001F48A"),
    "sales": (ICON_FONT, "\uE7BF"),
    "purchases": (ICON_FONT, "\uE77F"),
    "suppliers": (ICON_FONT, "\uE716"),
    "reports": (ICON_FONT, "\uE9F9"),
    "settings": (ICON_FONT, "\uE713"),
    "search": (ICON_FONT, "\uE721"),
    "add": (ICON_FONT, "\uE710"),
    "download": (ICON_FONT, "\uE896"),
    "filter": (ICON_FONT, "\uE71C"),
    "edit": (ICON_FONT, "\uE70F"),
    "delete": (ICON_FONT, "\uE74D"),
    "view": (ICON_FONT, "\uE7B3"),
    "calendar": (ICON_FONT, "\uE787"),
    "lock": (ICON_FONT, "\uE72E"),
    "save": (ICON_FONT, "\uE74E"),
    "user": (ICON_FONT, "\uE77B"),
    "chevron_down": (ICON_FONT, "\uE70D"),
    "chevron_left": (ICON_FONT, "\uE76B"),
    "chevron_right": (ICON_FONT, "\uE76C"),
    "undo": (ICON_FONT, "\uE7A7"),
    "power": (ICON_FONT, "\uE7E8"),
    "store": (ICON_FONT, "\uE825"),
    "sliders": (ICON_FONT, "\uE9E9"),
    "trend": (ICON_FONT, "\uE9D9"),
    "area_chart": (ICON_FONT, "\uE9D2"),
    "box": (ICON_FONT, "\uE7B8"),
    "dollar": ("Segoe UI", "$"),
}


def icon_font(name: str, size: int) -> tuple:
    family, _ = ICONS[name]
    return (family, size, "bold") if name == "dollar" else (family, size)


class Icon(tk.Label):
    """A single glyph from the icon font, colored and sized like text."""

    def __init__(self, master: tk.Misc, name: str, size: int = 14, color: str = TEXT, bg: str | None = None):
        super().__init__(master, text=ICONS[name][1], font=icon_font(name, size), fg=color,
                         bg=bg or master["bg"], bd=0)
