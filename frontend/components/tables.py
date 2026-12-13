import tkinter as tk
from tkinter import font as tkfont
from dataclasses import dataclass
from tkinter import ttk
from typing import Callable, Optional

from frontend.components.badges import Badge
from frontend.components.buttons import IconButton
from frontend.styles.theme import BODY, BOLD, BORDER, FONT, HEADER_BG, HEADING, MUTED, PRIMARY, SURFACE, TEXT

ROW_PAD = 10
CELL_PAD = 8
RECORD_FONT = (FONT, 10)
RECORD_BOLD = (FONT, 10, "bold")
RECORD_HEADER = "#e6eef9"
RECORD_INK = "#233b59"
RECORD_LINK = "#174ea6"
ROW_HOVER = "#e5f1ff"

CellRenderer = Callable[[tk.Misc, dict], tk.Widget]


@dataclass
class Column:
    title: str
    key: str = ""
    weight: int = 1
    anchor: str = "w"
    render: Optional[CellRenderer] = None
    min_width: int = 0


def badge_cell(key: str, styles: dict[str, str]) -> CellRenderer:
    """Renders row[key] as a badge whose color comes from `styles` (value -> badge style, default gray)."""
    return lambda parent, row: Badge(parent, row[key], styles.get(row[key], "gray"))


def actions_cell(*actions: tuple[str, str, Callable[[dict], None]], boxed: bool = False,
                 captions: Optional[dict[str, str]] = None) -> CellRenderer:
    """Renders icon buttons; each action is (icon, color, handler) and its handler receives the row."""

    def render(parent: tk.Misc, row: dict) -> tk.Widget:
        frame = tk.Frame(parent, bg=SURFACE)
        for index, (icon, color, handler) in enumerate(actions):
            def run(event=None, action=handler):
                action(row)

            button = IconButton(frame, icon, color, run, boxed)
            if captions:
                button.configure(takefocus=True, pady=2, highlightthickness=1, highlightbackground=SURFACE,
                                 highlightcolor=PRIMARY)
                button.bind("<Return>", run)
                button.bind("<space>", run)
                button.grid(row=0, column=index, padx=1)
                caption = tk.Label(frame, text=captions[icon], font=BOLD, cursor="hand2",
                                   fg=RECORD_INK, bg=SURFACE, padx=3)
                caption.grid(row=1, column=index)
                caption.bind("<Button-1>", run)
            else:
                button.pack(side="left", padx=3)
        return frame

    return render


class DataTable(tk.Frame):
    """Paged table with a gray header row. Rows are dicts; each Column picks or renders its cell."""

    def __init__(self, master: tk.Misc, columns: list[Column], page_size: int = 7, always_footer: bool = False,
                 bordered: bool = True, records: bool = False):
        super().__init__(master, bg=SURFACE, highlightthickness=1 if bordered else 0, highlightbackground=BORDER)
        self.columns = columns
        self.records = records
        if records:
            heading = tkfont.Font(font=RECORD_BOLD)
            self.widths = [max(col.min_width, heading.measure(col.title) + 24) for col in columns]
        self.page_size = page_size
        self.always_footer = always_footer
        self.on_row_click = None
        self.rows: list[dict] = []
        self.page = 1
        header = tk.Frame(self, bg=RECORD_HEADER if records else HEADER_BG)
        header.pack(fill="x")
        self._lay_out(header)
        for index, column in enumerate(columns):
            tk.Label(header, text=column.title, font=RECORD_BOLD if records else BOLD,
                     fg=RECORD_INK if records else TEXT, bg=header["bg"], anchor=column.anchor,
                     width=1 if records else 0
                     ).grid(row=0, column=index, sticky="ew", padx=CELL_PAD, pady=ROW_PAD)
        tk.Frame(self, bg=BORDER, height=1).pack(fill="x")
        self.body = tk.Frame(self, bg=SURFACE)
        self.body.pack(fill="both", expand=True)
        self.footer = tk.Frame(self, bg=SURFACE)

    def _lay_out(self, frame: tk.Frame) -> None:
        for index, column in enumerate(self.columns):
            if self.records:
                frame.columnconfigure(index, weight=column.weight, minsize=self.widths[index])
            else:
                frame.columnconfigure(index, weight=column.weight, uniform="columns")

    def set_rows(self, rows: list[dict]) -> None:
        self.rows = rows
        self.page = 1
        self._render()

    def show_message(self, text: str) -> None:
        """Replaces the rows with a centered notice (empty or error state)."""
        self.rows = []
        self._clear()
        self.footer.pack_forget()
        tk.Label(self.body, text=text, font=BODY, fg=MUTED, bg=SURFACE, wraplength=600).pack(pady=40)

    def _clear(self) -> None:
        for child in self.body.winfo_children():
            child.destroy()

    def _render(self) -> None:
        self._clear()
        if not self.rows:
            self.show_message("No records found.")
            return
        start = (self.page - 1) * self.page_size
        for index, row in enumerate(self.rows[start:start + self.page_size]):
            self._add_row(row, index)
        self._render_footer(start)

    def _add_row(self, row: dict, position: int) -> None:
        background = "#f6f9fd" if self.records and position % 2 else SURFACE
        line = tk.Frame(self.body, bg=background)
        line.pack(fill="x")
        self._lay_out(line)
        for index, column in enumerate(self.columns):
            if column.render:
                cell = column.render(line, row)
                sticky = "" if column.anchor == "center" else column.anchor
            elif self.records:
                strong = column.key in ("total", "on_hand", "balance", "outstanding", "net")
                face = HEADING if index == 0 else RECORD_BOLD if strong else RECORD_FONT
                cell = tk.Label(line, text=str(row.get(column.key, "")), font=face, width=1,
                                fg=RECORD_LINK if index == 0 and self.on_row_click else TEXT if strong else RECORD_INK,
                                bg=background, anchor=column.anchor,
                                justify={"w": "left", "e": "right"}.get(column.anchor, "center"))
                cell.bind("<Configure>", self._wrap_text)
                sticky = "ew"
            else:
                cell = tk.Label(line, text=str(row.get(column.key, "")), font=BODY, fg=TEXT, bg=SURFACE,
                                anchor=column.anchor)
                sticky = "ew"
            padding = 10 if self.records and column.key else ROW_PAD - 3
            cell.grid(row=0, column=index, sticky=sticky, padx=CELL_PAD, pady=padding)
        if self.on_row_click:
            for widget in [line, *line.winfo_children()]:
                if isinstance(widget, tk.Frame) and widget is not line:
                    continue  # The action buttons have their own commands.
                widget.configure(cursor="hand2")
                widget.bind("<Button-1>", lambda event: self.on_row_click(row))
            if self.records:
                self._interactive_row(line, row, background)
        tk.Frame(self.body, bg=BORDER, height=1).pack(fill="x")

    @staticmethod
    def _wrap_text(event) -> None:
        width = max(1, event.width - 5)
        if int(event.widget.cget("wraplength")) != width:
            event.widget.configure(wraplength=width)

    def _interactive_row(self, line, row, background):
        cells = [line, *line.winfo_children()]
        for child in line.winfo_children():
            if isinstance(child, tk.Frame):
                cells.extend(child.winfo_children())

        def paint(color):
            for widget in cells:
                widget.configure(bg=color)
                if isinstance(widget, IconButton):
                    widget.configure(highlightbackground=color)

        paint(background)
        line.configure(takefocus=True)
        line.bind("<Enter>", lambda _: paint(ROW_HOVER))
        line.bind("<Leave>", lambda _: paint(ROW_HOVER if line.focus_get() is line else background))
        line.bind("<FocusIn>", lambda _: paint(ROW_HOVER))
        line.bind("<FocusOut>", lambda _: paint(background))
        line.bind("<Return>", lambda _: self.on_row_click(row))
        line.bind("<space>", lambda _: self.on_row_click(row))

    def _render_footer(self, start: int) -> None:
        pages = -(-len(self.rows) // self.page_size)
        if pages <= 1 and not self.always_footer:
            self.footer.pack_forget()
            return
        for child in self.footer.winfo_children():
            child.destroy()
        self.footer.pack(fill="x", padx=CELL_PAD, pady=14)
        end = min(start + self.page_size, len(self.rows))
        tk.Label(self.footer, text=f"Showing {start + 1} to {end} of {len(self.rows)} records", font=BODY,
                 fg=MUTED, bg=SURFACE).pack(side="left")
        self._add_pager(pages)

    def _add_pager(self, pages: int) -> None:
        def pager_button(text: str, target: int, active: bool = False) -> None:
            button = tk.Label(self.footer, text=text, font=BOLD if active else BODY, width=3, pady=6,
                              fg=SURFACE if active else TEXT, bg=PRIMARY if active else SURFACE,
                              highlightthickness=1, highlightbackground=PRIMARY if active else BORDER,
                              cursor="hand2")
            button.bind("<Button-1>", lambda _: self._go_to(target))
            button.pack(side="right", padx=3)

        pager_button(">", min(self.page + 1, pages))
        for number in reversed(range(max(1, self.page - 2), min(pages, self.page + 2) + 1)):
            pager_button(str(number), number, active=number == self.page)
        pager_button("<", max(self.page - 1, 1))

    def _go_to(self, page: int) -> None:
        self.page = page
        self._render()


class LineTable(tk.Frame):
    """Compact scrolling list for line items inside dialogs (sale lines, purchase lines, ...)."""

    def __init__(self, master: tk.Misc, columns: list[tuple[str, int]], height: int = 6):
        super().__init__(master, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER)
        names = [name for name, _ in columns]
        self.tree = ttk.Treeview(self, columns=names, show="headings", height=height, selectmode="browse")
        for name, width in columns:
            self.tree.heading(name, text=name, anchor="w")
            self.tree.column(name, width=width, anchor="w")
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def add(self, values: tuple) -> None:
        self.tree.insert("", "end", values=values)

    def remove_selected(self) -> Optional[int]:
        """Removes the selected line and returns its position, or None when nothing is selected."""
        selected = self.tree.selection()
        if not selected:
            return None
        position = self.tree.index(selected[0])
        self.tree.delete(selected[0])
        return position
