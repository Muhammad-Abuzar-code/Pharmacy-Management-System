import tkinter as tk
from tkinter import font as tkfont
from typing import Callable, Optional

from frontend.components.icons import ICONS, icon_font
from frontend.components.shapes import round_rect
from frontend.styles.theme import (BORDER_DARK, BOLD, DANGER, HEADER_BG, PRIMARY, PRIMARY_DARK, PRIMARY_SOFT,
                                   SURFACE, TEXT)

# variant -> (text color, fill, hover fill, outline)
VARIANTS = {
    "primary": (SURFACE, PRIMARY, PRIMARY_DARK, PRIMARY),
    "outline": (PRIMARY, SURFACE, PRIMARY_SOFT, PRIMARY),
    "neutral": (TEXT, SURFACE, HEADER_BG, BORDER_DARK),
    "danger": (SURFACE, DANGER, "#b91c1c", DANGER),
}
HEIGHT = 40
ICON_SIZE = 12


class Button(tk.Canvas):
    """Rounded button with an optional leading icon."""

    def __init__(self, master: tk.Misc, text: str, command: Callable[[], None], variant: str = "primary",
                 icon: Optional[str] = None, width: Optional[int] = None):
        self.text_color, self.fill, self.hover_fill, self.outline = VARIANTS[variant]
        self.command = command
        label_width = tkfont.Font(font=BOLD).measure(text)
        icon_width = 26 if icon else 0
        width = width or label_width + icon_width + 40
        super().__init__(master, width=width, height=HEIGHT, bg=master["bg"], highlightthickness=0, cursor="hand2")
        self.shape = round_rect(self, 1, 1, width - 1, HEIGHT - 1, 8, fill=self.fill, outline=self.outline)
        start = (width - label_width - icon_width) / 2
        if icon:
            self.create_text(start, HEIGHT / 2, text=ICONS[icon][1], font=icon_font(icon, ICON_SIZE),
                             fill=self.text_color, anchor="w")
        self.create_text(start + icon_width, HEIGHT / 2, text=text, font=BOLD, fill=self.text_color, anchor="w")
        self.bind("<Enter>", lambda _: self.itemconfigure(self.shape, fill=self.hover_fill))
        self.bind("<Leave>", lambda _: self.itemconfigure(self.shape, fill=self.fill))
        self.bind("<ButtonRelease-1>", lambda _: self.command())


class IconButton(tk.Label):
    """Clickable icon used for row actions; `boxed` adds the bordered square look."""

    def __init__(self, master: tk.Misc, icon: str, color: str, command: Callable[[], None], boxed: bool = False):
        super().__init__(master, text=ICONS[icon][1], font=icon_font(icon, 13), fg=color, bg=master["bg"],
                         cursor="hand2", padx=8, pady=6)
        if boxed:
            self.configure(highlightthickness=1, highlightbackground=BORDER_DARK)
        self.bind("<Button-1>", lambda _: command())
