import tkinter as tk
from dataclasses import dataclass
from tkinter import messagebox, ttk
from typing import Any, Callable, Optional

from backend.utils.exceptions import (DatabaseUnavailableError, DuplicateRecordError, DuplicateUsernameError,
                                      InactiveUserError, InsufficientStockError, InvalidCredentialsError,
                                      RecordInUseError)
from frontend.components.buttons import Button
from frontend.components.scroll_area import ScrollArea
from frontend.components.inputs import INPUT_IPADY, DateEntry, make_combo, make_entry
from frontend.styles.theme import BODY, BORDER, BOLD, DANGER, HEADING, PRIMARY, SURFACE, TEXT

KNOWN_ERRORS = {
    InvalidCredentialsError: "Invalid username or password.",
    InactiveUserError: "This account has been deactivated.",
    DuplicateUsernameError: "That username is already taken.",
    InsufficientStockError: "Not enough stock available for this sale.",
    NotImplementedError: "This feature is not available yet.",
    # None means: show the message the exception carries (it is already friendly and specific).
    DuplicateRecordError: None,
    RecordInUseError: None,
    DatabaseUnavailableError: None,
}


def confirm(title: str, message: str) -> bool:
    return messagebox.askyesno(title, message)


def show_error(title: str, message: str) -> None:
    messagebox.showerror(title, message)


def show_info(title: str, message: str) -> None:
    messagebox.showinfo(title, message)


def error_text(error: Exception) -> str:
    """User-facing message for an exception raised by validation, a service, or the database."""
    for kind, message in KNOWN_ERRORS.items():
        if isinstance(error, kind):
            return message or str(error)
    return str(error) or error.__class__.__name__


class Dialog(tk.Toplevel):
    """Modal window with a title, a `body` frame, and a right-aligned `footer` frame."""

    def __init__(self, master: tk.Misc, title: str, width: int = 460):
        super().__init__(master, bg=SURFACE)
        self.title(title)
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        tk.Label(self, text=title, font=HEADING, fg=TEXT, bg=SURFACE, anchor="w").pack(fill="x", padx=24, pady=(20, 4))
        self.area = ScrollArea(self, SURFACE)
        self.area.pack(fill="both", expand=True, padx=24, pady=8)
        self.body = self.area.body
        tk.Frame(self.body, bg=SURFACE, width=width, height=1).pack()  # sets the dialog's minimum width
        tk.Frame(self, bg=BORDER, height=1).pack(fill="x", pady=(8, 0))
        self.footer = tk.Frame(self, bg=SURFACE)
        self.footer.pack(fill="x", padx=24, pady=14)
        self.bind("<Escape>", lambda _: self.destroy())

    def add_buttons(self, *buttons: tuple[str, Callable[[], None], str]) -> None:
        """Adds footer buttons as (text, command, variant); the first is placed rightmost."""
        for text, command, variant in buttons:
            Button(self.footer, text, command, variant).pack(side="right", padx=(8, 0))

    def destroy(self) -> None:
        parent = self.master.winfo_toplevel()
        super().destroy()
        if isinstance(parent, Dialog) and parent.winfo_exists():
            parent.grab_set()

    def present(self) -> None:
        """Centers the dialog over its parent window and makes it modal."""
        self.update_idletasks()
        width = min(self.body.winfo_reqwidth() + 20, self.winfo_screenwidth() - 80)
        height = min(self.body.winfo_reqheight() + 20, self.winfo_screenheight() - 250)
        self.area.canvas.configure(width=width, height=height)
        self.update_idletasks()
        parent = self.master.winfo_toplevel()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2
        x = min(x, self.winfo_screenwidth() - self.winfo_width() - 16)
        y = min(y, self.winfo_screenheight() - self.winfo_height() - 90)
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.wait_visibility()
        self.grab_set()


@dataclass
class Field:
    key: str
    label: str
    kind: str = "text"  # text | password | combo | search | check | date
    options: tuple[str, ...] = ()
    required: bool = True


class FormDialog(Dialog):
    """Dialog built from Field definitions. `on_submit` receives a dict of values and may raise to reject them."""

    def __init__(self, master: tk.Misc, title: str, fields: list[Field], on_submit: Callable[[dict], None],
                 initial: Optional[dict] = None, submit_text: str = "Save",
                 links: tuple[tuple[str, Callable[[], None]], ...] = (), columns: int = 1):
        super().__init__(master, title, width=460 if columns == 1 else 820)
        self.fields = fields
        self.on_submit = on_submit
        self.readers: dict[str, Callable[[], Any]] = {}
        self.combos: dict[str, ttk.Combobox] = {}
        initial = initial or {}
        self._add_fields(fields, initial, columns)
        for text, command in links:
            link = tk.Label(self.body, text=text, font=BODY, fg=PRIMARY, bg=SURFACE, cursor="hand2")
            link.bind("<Button-1>", lambda _, c=command: c())
            link.pack(anchor="w", pady=(0, 6))
        self.error = tk.Label(self.body, text="", font=BODY, fg=DANGER, bg=SURFACE, wraplength=380,
                              justify="left", anchor="w")
        self.error.pack(fill="x")
        self.add_buttons((submit_text, self._submit, "primary"), ("Cancel", self.destroy, "neutral"))
        self.present()

    def set_options(self, key: str, options: list[str]) -> None:
        self.combos[key].configure(values=options)

    def _add_fields(self, fields: list[Field], initial: dict, columns: int) -> None:
        """One field under another, or laid out in a grid when `columns` is more than 1."""
        if columns == 1:
            for field in fields:
                self._add_field(field, initial.get(field.key), self.body)
            return
        grid = tk.Frame(self.body, bg=SURFACE)
        grid.pack(fill="x")
        for column in range(columns):
            grid.columnconfigure(column, weight=1, uniform="fields")
        for index, field in enumerate(fields):
            cell = tk.Frame(grid, bg=SURFACE)
            cell.grid(row=index // columns, column=index % columns, sticky="ew",
                      padx=(0, 12) if index % columns < columns - 1 else (0, 0))
            self._add_field(field, initial.get(field.key), cell)

    def _add_field(self, field: Field, value: Any, parent: tk.Misc) -> None:
        if field.kind == "check":
            checked = tk.BooleanVar(value=bool(value))
            tk.Checkbutton(parent, text=field.label, variable=checked, font=BODY, bg=SURFACE, fg=TEXT,
                           activebackground=SURFACE, anchor="w").pack(fill="x", pady=(0, 10))
            self.readers[field.key] = checked.get
            return
        tk.Label(parent, text=field.label, font=BOLD, fg=TEXT, bg=SURFACE, anchor="w").pack(fill="x")
        if field.kind == "date":
            widget = DateEntry(parent, value)
            self.readers[field.key] = widget.get_date
        else:
            text = tk.StringVar(value="" if value is None else str(value))
            if field.kind in ("combo", "search"):
                widget = make_combo(parent, list(field.options), text, editable=field.kind == "search")
                self.combos[field.key] = widget
            else:
                widget = make_entry(parent, text, show="•" if field.kind == "password" else "")
            if field.kind == "password":
                self.readers[field.key] = text.get
            else:
                self.readers[field.key] = lambda variable=text: variable.get().strip()
        widget.pack(fill="x", pady=(4, 12), ipady=0 if field.kind in ("date", "combo", "search") else INPUT_IPADY)

    def _read(self, field: Field) -> Any:
        value = self.readers[field.key]()
        if field.kind != "check" and value in ("", None) and field.required:
            raise ValueError(f"{field.label} is required.")
        return value

    def _submit(self) -> None:
        try:
            self.on_submit({field.key: self._read(field) for field in self.fields})
        except Exception as error:  # validation and service errors are reported inline, not raised
            self.error.configure(text=error_text(error))
            return
        self.destroy()
