import calendar
import tkinter as tk
from datetime import date
from tkinter import ttk
from typing import Callable, Optional

from frontend.components.icons import Icon
from frontend.components.suggestions import SearchCombo, Suggestions
from frontend.helpers import DATE_INPUT_FORMAT, parse_date
from frontend.styles.theme import BODY, BORDER_DARK, BOLD, MUTED, PRIMARY, PRIMARY_SOFT, SURFACE, TEXT


INPUT_IPADY = 8


def make_entry(master: tk.Misc, variable: Optional[tk.StringVar] = None, show: str = "",
               readonly: bool = False) -> tk.Entry:
    """Bordered single-line input that highlights blue on focus."""
    return tk.Entry(master, textvariable=variable, show=show, font=BODY, fg=TEXT, bg="#f3f4f6" if readonly else SURFACE,
                    relief="flat", highlightthickness=1, highlightbackground=BORDER_DARK, highlightcolor=PRIMARY,
                    insertbackground=TEXT, state="readonly" if readonly else "normal",
                    readonlybackground="#f3f4f6")


def make_combo(master: tk.Misc, values: list[str], variable: Optional[tk.StringVar] = None,
               *, editable=False) -> SearchCombo:
    return SearchCombo(master, values, variable, editable=editable)


def labeled(master: tk.Misc, text: str, make_widget: Callable[[tk.Misc], tk.Widget]) -> tk.Frame:
    """A bold label above an input; the created input is available as `frame.widget`."""
    frame = tk.Frame(master, bg=SURFACE)
    tk.Label(frame, text=text, font=BOLD, fg=TEXT, bg=SURFACE, anchor="w").pack(fill="x")
    frame.widget = make_widget(frame)
    frame.widget.pack(fill="x", pady=(4, 0), ipady=0 if isinstance(frame.widget, (ttk.Combobox, DateEntry)) else INPUT_IPADY)
    return frame


class SearchBox(tk.Frame):
    """Search field with a leading icon and placeholder text; calls `on_change` on every keystroke."""

    def __init__(self, master: tk.Misc, placeholder: str, on_change: Callable[[], None]):
        super().__init__(master, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER_DARK,
                         highlightcolor=PRIMARY)
        self.placeholder = placeholder
        self.on_change = on_change
        Icon(self, "search", 12, MUTED).pack(side="left", padx=(12, 6))
        self.entry = tk.Entry(self, font=BODY, bd=0, bg=SURFACE, fg=MUTED, insertbackground=TEXT)
        self.entry.pack(side="left", fill="x", expand=True, ipady=9, padx=(0, 8))
        self.entry.insert(0, placeholder)
        self.entry.bind("<FocusIn>", self._clear_placeholder)
        self.entry.bind("<FocusOut>", self._restore_placeholder)
        self.options = []
        self.suggestions = Suggestions(self, self.entry, lambda: self.options, self._choose, changed=on_change)

    def _choose(self, index):
        self.entry.delete(0, "end")
        self.entry.insert(0, self.options[index])
        self.entry.icursor("end")
        self.on_change()

    def query(self) -> str:
        text = self.entry.get()
        return "" if text == self.placeholder and self.entry.cget("fg") == MUTED else text

    def _clear_placeholder(self, _event) -> None:
        if not self.query() and self.entry.get() == self.placeholder:
            self.entry.delete(0, "end")
            self.entry.configure(fg=TEXT)

    def _restore_placeholder(self, _event) -> None:
        if not self.entry.get():
            self.entry.insert(0, self.placeholder)
            self.entry.configure(fg=MUTED)


class CalendarPopup(tk.Toplevel):
    """Month grid shown under a date field; calls `on_pick` with the chosen date."""

    def __init__(self, anchor: tk.Misc, current: date, on_pick: Callable[[date], None]):
        super().__init__(anchor, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER_DARK)
        self.overrideredirect(True)
        self.on_pick = on_pick
        self.year, self.month = current.year, current.month
        self.header = tk.Frame(self, bg=SURFACE)
        self.header.pack(fill="x", padx=8, pady=8)
        self.grid_frame = tk.Frame(self, bg=SURFACE)
        self.grid_frame.pack(padx=8, pady=(0, 8))
        self.bind("<FocusOut>", lambda _: self.destroy())
        self._draw()
        self.focus_force()

    def _shift(self, months: int) -> None:
        index = self.year * 12 + self.month - 1 + months
        self.year, self.month = divmod(index, 12)
        self.month += 1
        self._draw()

    def _draw(self) -> None:
        for frame in (self.header, self.grid_frame):
            for child in frame.winfo_children():
                child.destroy()
        for symbol, step, side in (("<", -1, "left"), (">", 1, "right")):
            tk.Button(self.header, text=symbol, relief="flat", bg=SURFACE, command=lambda s=step: self._shift(s)
                      ).pack(side=side)
        tk.Label(self.header, text=f"{calendar.month_name[self.month]} {self.year}", font=BOLD, bg=SURFACE
                 ).pack(side="top")
        for column, name in enumerate(calendar.day_abbr):
            tk.Label(self.grid_frame, text=name[:2], font=BODY, fg=MUTED, bg=SURFACE, width=4
                     ).grid(row=0, column=column)
        for row, week in enumerate(calendar.monthcalendar(self.year, self.month), start=1):
            for column, day in enumerate(week):
                if day:
                    tk.Button(self.grid_frame, text=day, width=3, relief="flat", bg=SURFACE, activebackground=PRIMARY_SOFT,
                              command=lambda d=day: self._pick(d)).grid(row=row, column=column)
        self.update_idletasks()
        x = min(self.master.winfo_rootx(), self.winfo_screenwidth() - self.winfo_reqwidth())
        y = self.master.winfo_rooty() + self.master.winfo_height()
        if y + self.winfo_reqheight() > self.winfo_screenheight() - 60:
            y = self.master.winfo_rooty() - self.winfo_reqheight()
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def _pick(self, day: int) -> None:
        self.on_pick(date(self.year, self.month, day))
        self.destroy()


class DateEntry(tk.Frame):
    """Date input in DD/MM/YYYY with a calendar picker; empty means 'no date'."""

    def __init__(self, master: tk.Misc, initial: Optional[date] = None, width: int = 20):
        super().__init__(master, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER_DARK,
                         highlightcolor=PRIMARY)
        self.entry = tk.Entry(self, font=BODY, bd=0, bg=SURFACE, fg=TEXT, insertbackground=TEXT, width=width)
        self.entry.pack(side="left", fill="x", expand=True, ipady=INPUT_IPADY + 1, padx=(10, 0))
        picker = Icon(self, "calendar", 12, MUTED)
        picker.configure(cursor="hand2")
        picker.pack(side="right", padx=10)
        picker.bind("<Button-1>", lambda _: self._open_picker())
        self.set_date(initial)

    def set_date(self, value: Optional[date]) -> None:
        self.entry.delete(0, "end")
        if value:
            self.entry.insert(0, value.strftime(DATE_INPUT_FORMAT))

    def get_date(self) -> Optional[date]:
        """Returns the entered date, or None when empty. Raises ValueError for malformed text."""
        raw = self.entry.get().strip()
        return parse_date(raw) if raw else None

    def _open_picker(self) -> None:
        try:
            current = self.get_date() or date.today()
        except ValueError:
            current = date.today()
        CalendarPopup(self, current, self.set_date)
