import tkinter as tk
from typing import Optional

from frontend.components.buttons import Button
from frontend.components.dialogs import error_text
from frontend.components.inputs import SearchBox
from frontend.components.tables import Column, DataTable, RECORD_FONT, RECORD_INK
from frontend.helpers import matches
from frontend.styles.theme import BG, BOLD, PAD, PRIMARY_DARK, PRIMARY_SOFT, TEXT, TITLE


class Page(tk.Frame):
    """Content area shared by every screen: a background and the uppercase page title."""

    def __init__(self, master: tk.Misc, title: str):
        super().__init__(master, bg=BG)
        self.title_label = tk.Label(self, text=title.upper(), font=TITLE, fg=TEXT, bg=BG, anchor="w")
        self.title_label.pack(fill="x", padx=PAD, pady=(PAD, 14))


class Toolbar(tk.Frame):
    """Search box on the left, action buttons on the right."""

    def __init__(self, master: tk.Misc, placeholder: str, on_search):
        super().__init__(master, bg=BG)
        self.search = SearchBox(self, placeholder, on_search)
        self.search.entry.configure(font=RECORD_FONT, width=12)
        self.search.grid(row=0, column=0, sticky="ew")
        self.actions = tk.Frame(self, bg=BG)
        self.actions.grid(row=0, column=1, sticky="e", padx=(8, 0))
        self.columnconfigure(0, weight=1)
        self.stacked = False
        self.bind("<Configure>", self._layout)

    def _layout(self, event):
        stacked = event.width < self.actions.winfo_reqwidth() + 330
        if stacked != self.stacked:
            self.stacked = stacked
            self.search.grid_configure(columnspan=2 if stacked else 1)
            self.actions.grid_configure(row=1 if stacked else 0, padx=(0 if stacked else 8, 0),
                                        pady=(8 if stacked else 0, 0))

    def add_button(self, text: str, command, variant: str = "primary", icon: Optional[str] = None) -> None:
        Button(self.actions, text, command, variant, icon).pack(side="right", padx=(7, 0))


class ListPage(Page):
    """Title + toolbar + paged table. Subclasses provide `fetch_rows` and the `search_keys` to match against."""

    search_keys: tuple[str, ...] = ()

    def __init__(self, master: tk.Misc, title: str, placeholder: str, columns: list[Column],
                 page_size: int = 7, always_footer: bool = False, hint: str = ""):
        super().__init__(master, title)
        self.toolbar = Toolbar(self, placeholder, self.show_rows)
        self.toolbar.pack(fill="x", padx=PAD, pady=(0, 12))
        self.summary = tk.Frame(self, bg=BG)
        self.summary.pack(fill="x", padx=PAD, pady=(0, 10))
        self.count = tk.Label(self.summary, font=BOLD, fg=RECORD_INK, bg=BG)
        self.count.pack(side="right")
        self.clear_filters = tk.Button(self.summary, text="Clear filters", font=BOLD, fg=PRIMARY_DARK,
                                       cursor="hand2", relief="flat", bg=PRIMARY_SOFT, bd=0, padx=9)
        if hint:
            tk.Label(self.summary, text=hint, font=RECORD_FONT, fg=RECORD_INK, bg=BG).pack(side="left")
        self.table = DataTable(self, columns, page_size, always_footer, records=True)
        self.table.pack(fill="x", padx=PAD)
        self.rows: list[dict] = []
        self.visible: list[dict] = []

    def show_filter_reset(self, active, reset):
        if active:
            self.clear_filters.configure(command=reset)
            self.clear_filters.pack(side="right", padx=12)
        else:
            self.clear_filters.pack_forget()

    def fetch_rows(self) -> list[dict]:
        raise NotImplementedError

    def row_allowed(self, row: dict) -> bool:
        """Extra filter applied on top of the search text (e.g. a date range)."""
        return True

    def load(self) -> None:
        self.toolbar.search.suggestions.close()
        self.toolbar.search.options = []
        try:
            self.rows = self.fetch_rows()
        except Exception as error:  # any service/database failure becomes an on-screen message
            self.rows = []
            self.visible = []
            self.count.configure(text="")
            self.table.show_message(error_text(error))
            return
        self.refresh_filters()

    def refresh_filters(self) -> None:
        self.toolbar.search.options = list(dict.fromkeys(
            str(row[key]) for row in self.rows if self.row_allowed(row)
            for key in self.search_keys if row[key] and row[key] != "—"
        ))
        self.show_rows()

    def show_rows(self) -> None:
        query = self.toolbar.search.query()
        self.visible = [row for row in self.rows
                        if self.row_allowed(row) and matches(query, [str(row[key]) for key in self.search_keys])]
        count = len(self.visible)
        self.count.configure(text=f"{count} record" if count == 1 else f"{count} records")
        self.table.set_rows(self.visible)
