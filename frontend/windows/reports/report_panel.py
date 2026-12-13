import tkinter as tk

from frontend.components.cards import Card, IconTile
from frontend.components.dialogs import error_text
from frontend.components.tables import DataTable, RECORD_BOLD, RECORD_FONT, RECORD_INK
from frontend.styles.theme import BRAND, PRIMARY_DARK, PRIMARY_SOFT, SURFACE, TEXT


def tabs(parent, options, selected, command):
    bar = tk.Frame(parent, bg=SURFACE)
    bar.pack(fill="x", padx=16)
    for key, title in options:
        tk.Radiobutton(bar, text=title, variable=selected, value=key, indicatoron=False,
                       command=lambda k=key: command(k), font=RECORD_BOLD, cursor="hand2",
                       relief="flat", offrelief="flat", bd=0, highlightthickness=1,
                       highlightbackground=SURFACE, highlightcolor=PRIMARY_DARK,
                       bg="#f3f6fa", fg=RECORD_INK, selectcolor="#cfe4ff",
                       activebackground="#e1edff", activeforeground=PRIMARY_DARK,
                       padx=11, pady=7).pack(side="left", padx=(0, 5))


def heading(parent, title, icon, tone):
    bar = tk.Frame(parent, bg=SURFACE)
    bar.pack(fill="x", padx=16, pady=(14, 10))
    IconTile(bar, icon, tone, 34).pack(side="left", padx=(0, 10))
    tk.Label(bar, text=title, font=BRAND, fg=TEXT, bg=SURFACE).pack(side="left")
    return bar


def caption(parent, font=RECORD_FONT, color="#415672"):
    label = tk.Label(parent, font=font, fg=color, bg=SURFACE, justify="left", anchor="w", width=1)
    label.pack(fill="x", padx=16, pady=8)
    label.bind("<Configure>", lambda event: label.configure(wraplength=max(1, event.width - 24)))
    return label


class ReportPanel(Card):
    def __init__(self, master, title, options, columns, icon, tone):
        super().__init__(master)
        self.start = self.end = None
        self.columns = columns
        self.current = tk.StringVar(self, options[0][0])
        bar = heading(self, title, icon, tone)
        self.range_label = tk.Label(bar, font=RECORD_BOLD, bg=PRIMARY_SOFT, fg=PRIMARY_DARK, padx=10, pady=5)
        self.range_label.pack(side="right")
        tabs(self, options, self.current, self.select)
        self.note = caption(self)
        self.holder = tk.Frame(self, bg=SURFACE)
        self.holder.pack(fill="x", padx=8)
        self.total = caption(self, RECORD_BOLD, RECORD_INK)
        self.total.configure(bg=PRIMARY_SOFT, padx=10, pady=10)
        self.table = None
        self.note.configure(text="Pick a date range above.")

    def set_range(self, start, end):
        self.start, self.end = start, end
        self.select(self.current.get())

    def select(self, key):
        self.current.set(key)
        if self.table:
            self.table.destroy()
        self.table = DataTable(self.holder, self.columns[key], page_size=4, bordered=False, records=True)
        self.table.pack(fill="x")
        self.total.configure(text="")
        self.total.pack_forget()
        self.range_label.configure(text=self.dates if self.start else "")
        try:
            rows, note, total = self.load_report(key)
        except Exception as error:
            self.table.show_message(error_text(error))
            self.note.configure(text="")
            return
        self.note.configure(text=note)
        self.table.set_rows(rows)
        self.total.configure(text=total)
        if total:
            self.total.pack(fill="x", padx=16, pady=(6, 14))

    def load_report(self, key):
        raise NotImplementedError

    @property
    def dates(self):
        return f"{self.start:%d %b %Y} to {self.end:%d %b %Y}"
