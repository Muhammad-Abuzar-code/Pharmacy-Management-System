import tkinter as tk

from frontend.components.shapes import round_rect
from frontend.styles.theme import PRIMARY, PRIMARY_SOFT, SURFACE


class Logo(tk.Canvas):
    """Blue rounded square with a white medical cross."""

    def __init__(self, master: tk.Misc, size: int = 36):
        super().__init__(master, width=size, height=size, bg=master["bg"], highlightthickness=0)
        round_rect(self, 0, 0, size, size, size // 4, fill=PRIMARY, outline=PRIMARY)
        arm, thick, center = size * 0.28, size * 0.1, size / 2
        self.create_rectangle(center - thick, center - arm, center + thick, center + arm, fill=SURFACE, outline=SURFACE)
        self.create_rectangle(center - arm, center - thick, center + arm, center + thick, fill=SURFACE, outline=SURFACE)


class Avatar(tk.Canvas):
    """Round user avatar: a head and shoulders on a soft blue disc."""

    def __init__(self, master: tk.Misc, size: int = 44):
        super().__init__(master, width=size, height=size, bg=master["bg"], highlightthickness=0)
        self.create_oval(0, 0, size - 1, size - 1, fill=PRIMARY_SOFT, outline=PRIMARY_SOFT)
        head = size * 0.18
        self.create_oval(size / 2 - head, size * 0.2, size / 2 + head, size * 0.2 + head * 2,
                         fill=PRIMARY, outline=PRIMARY)
        self.create_oval(size * 0.24, size * 0.62, size * 0.76, size * 1.2, fill=PRIMARY, outline=PRIMARY)
