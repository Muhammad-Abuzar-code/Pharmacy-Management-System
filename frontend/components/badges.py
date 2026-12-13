import tkinter as tk
from tkinter import font as tkfont

from frontend.components.shapes import round_rect
from frontend.styles.theme import BADGES, SMALL

HEIGHT = 28


class Badge(tk.Canvas):
    """Small rounded status label such as 'In Stock' or 'Cash'."""

    def __init__(self, master: tk.Misc, text: str, style: str):
        color, fill, outline = BADGES[style]
        font = (SMALL[0], SMALL[1] + 1, "bold")
        width = tkfont.Font(font=font).measure(text) + 26
        super().__init__(master, width=width, height=HEIGHT, bg=master["bg"], highlightthickness=0)
        round_rect(self, 1, 1, width - 1, HEIGHT - 1, 7, fill=fill, outline=outline)
        self.create_text(width / 2, HEIGHT / 2, text=text, font=font, fill=color)
