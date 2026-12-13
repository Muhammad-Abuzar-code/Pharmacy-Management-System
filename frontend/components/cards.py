import tkinter as tk
from typing import Callable, Optional

from frontend.components.icons import ICONS, icon_font
from frontend.components.shapes import round_rect
from frontend.styles.theme import BORDER, BODY, MUTED, PRIMARY, STAT, SURFACE, TILES


class Card(tk.Frame):
    """White panel with a thin border."""

    def __init__(self, master: tk.Misc, **options):
        super().__init__(master, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER, **options)


class IconTile(tk.Canvas):
    """Rounded colored square holding an icon."""

    def __init__(self, master: tk.Misc, icon: str, tone: str, size: int = 56):
        tile, color = TILES[tone]
        super().__init__(master, width=size, height=size, bg=master["bg"], highlightthickness=0)
        round_rect(self, 0, 0, size, size, 12, fill=tile, outline=tile)
        self.create_text(size / 2, size / 2, text=ICONS[icon][1], font=icon_font(icon, size // 3), fill=color)


class StatCard(Card):
    """Dashboard number tile: icon on the left, label and big value on the right."""

    def __init__(self, master: tk.Misc, icon: str, tone: str, label: str,
                 on_click: Optional[Callable[[], None]] = None):
        super().__init__(master)
        IconTile(self, icon, tone).pack(side="left", padx=(18, 14), pady=22)
        text = tk.Frame(self, bg=SURFACE)
        text.pack(side="left", fill="both", expand=True, pady=22)
        tk.Label(text, text=label, font=BODY, fg=MUTED, bg=SURFACE, anchor="w").pack(fill="x")
        self.value = tk.Label(text, text="—", font=STAT, fg=PRIMARY, bg=SURFACE, anchor="w")
        self.value.pack(fill="x")
        if on_click:
            for widget in (self, text, *self.winfo_children(), *text.winfo_children()):
                widget.configure(cursor="hand2")
                widget.bind("<Button-1>", lambda _: on_click())

    def set_value(self, text: str) -> None:
        self.value.configure(text=text)
