import math
import tkinter as tk
from decimal import Decimal

from frontend.styles.theme import BODY, BORDER, MUTED, PRIMARY, SURFACE, TEXT

LEFT, RIGHT, TOP, BOTTOM = 56, 16, 16, 34
GRID_LINES = 7
MIN_SCALE = 600  # an empty chart still gets a sensible 0-100 axis


def nice_step(largest: float) -> float:
    """Rounds largest/6 up to 1, 2 or 5 times a power of ten, e.g. 1200 -> 200."""
    raw = max(largest, MIN_SCALE) / (GRID_LINES - 1)
    magnitude = 10 ** math.floor(math.log10(raw))
    return next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw)


class BarChart(tk.Canvas):
    """Vertical bar chart with a labelled y axis, drawn directly on a canvas."""

    def __init__(self, master: tk.Misc, labels: list[str], legend: str):
        super().__init__(master, bg=SURFACE, highlightthickness=0, height=300)
        self.labels = labels
        self.legend = legend
        self.values = [Decimal(0)] * len(labels)
        self.bind("<Configure>", lambda _: self._draw())

    def set_values(self, values: list[Decimal]) -> None:
        self.values = values
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        plot_h = height - TOP - BOTTOM - 22
        largest = float(max(self.values))
        step = nice_step(largest)
        top = (math.floor(largest / step) + 1) * step
        for tick in range(int(top / step) + 1):
            y = TOP + plot_h - plot_h * tick * step / top
            self.create_line(LEFT, y, width - RIGHT, y, fill=BORDER, dash=(2, 3))
            self.create_text(LEFT - 10, y, text=f"{int(tick * step):,}", font=BODY, fill=TEXT, anchor="e")
        slot = (width - LEFT - RIGHT) / len(self.labels)
        for index, (label, value) in enumerate(zip(self.labels, self.values)):
            center = LEFT + slot * (index + 0.5)
            bar_top = TOP + plot_h - plot_h * float(value) / top
            self.create_rectangle(center - slot * 0.2, bar_top, center + slot * 0.2, TOP + plot_h,
                                  fill=PRIMARY, outline=PRIMARY)
            self.create_text(center, TOP + plot_h + 16, text=label, font=BODY, fill=MUTED)
        legend_x, legend_y = width / 2 - 40, height - 12
        self.create_rectangle(legend_x, legend_y - 6, legend_x + 12, legend_y + 6, fill=PRIMARY, outline=PRIMARY)
        self.create_text(legend_x + 20, legend_y, text=self.legend, font=BODY, fill=TEXT, anchor="w")
