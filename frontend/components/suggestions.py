"""Ranked local suggestions for fixed choices and free-text searches."""
import re
import tkinter as tk
from tkinter import ttk

from frontend.styles.theme import BODY, BORDER_DARK, MUTED, PRIMARY, SURFACE, TEXT


def _near_prefix(word, query):
    """Allow one substitution, missing/extra letter or swapped adjacent letters."""
    if len(word) < len(query) - 1:
        return False
    for i, char in enumerate(query):
        if i == len(word):
            return True
        if word[i] != char:
            tail = query[i + 1:]
            return (word.startswith(tail, i) or word.startswith(tail, i + 1)
                    or word.startswith(query[i:], i + 1)
                    or (tail and word[i] == tail[0] and word.startswith(char + tail[1:], i + 1)))
    return True


def ranked_indices(values, query):
    """Keep original indices, including when different records have identical labels."""
    needle = query.strip().casefold()
    if not needle:
        return list(range(len(values)))
    ranked = []
    for index, value in enumerate(values):
        text = value.casefold()
        position = text.find(needle)
        if text == needle:
            score = 0
        elif position == 0:
            score = 1
        elif position > 0:
            score = 2 if not text[position - 1].isalnum() else 3
        elif (len(needle) >= 4 and needle.isalpha()
              and any(_near_prefix(word, needle) for word in re.findall(r"\w+", text))):
            score = 4
        else:
            continue
        ranked.append((score, position, len(text), index))
    return [row[-1] for row in sorted(ranked)]


class Suggestions:
    """Keep focus in the input and place results inside its window, including modal dialogs."""

    def __init__(self, anchor, entry, values, choose, *, fixed=False, changed=None):
        self.anchor, self.entry = anchor, entry
        self.values, self.choose = values, choose
        self.fixed, self.changed = fixed, changed
        self.top = anchor.winfo_toplevel()
        self.panel = None
        self.pending = None
        self.bindings = []
        entry.bind("<Down>", lambda _: self.move(1))
        entry.bind("<Up>", lambda _: self.move(-1))
        entry.bind("<Return>", self.accept)
        entry.bind("<KP_Enter>", self.accept)
        entry.bind("<Escape>", self.cancel)
        entry.bind("<FocusOut>", lambda _: self.close(), add="+")
        entry.bind("<KeyRelease>", self._edited, add="+")
        for event in ("<<Paste>>", "<<Cut>>", "<<Clear>>"):
            entry.bind(event, self._schedule, add="+")
        anchor.bind("<Unmap>", lambda _: self.close(), add="+")
        entry.bind("<Destroy>", lambda _: self.close(), add="+")
        if fixed:
            self.hint = tk.Label(entry, text="Type to search", font=BODY, fg=MUTED, bg=SURFACE, cursor="xterm")
            self.hint.bind("<Button-1>", lambda _: "break")

    def _edited(self, event):
        if event.keysym in ("BackSpace", "Delete") or (event.char and event.char.isprintable()):
            self._schedule()

    def _schedule(self, event=None):
        if self.pending is None:
            self.pending = self.entry.after_idle(self._refresh)

    def _refresh(self):
        self.pending = None
        if self.changed:
            self.changed()
        if self.entry.focus_get() == self.entry:
            self.show()

    def _build(self):
        self.panel = tk.Frame(self.top, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER_DARK)
        self.listbox = tk.Listbox(self.panel, font=BODY, bg=SURFACE, fg=TEXT, activestyle="none",
                                  selectbackground=PRIMARY, selectforeground=SURFACE, exportselection=False,
                                  bd=0, highlightthickness=0, takefocus=False)
        self.scroll = ttk.Scrollbar(self.panel, command=self.listbox.yview, takefocus=False)
        self.listbox.configure(yscrollcommand=self.scroll.set)
        self.listbox.pack(side="left", fill="both", expand=True, padx=3, pady=3)
        self.listbox.bind("<Button-1>", self._click)
        for event in ("<Button-1>", "<MouseWheel>", "<Configure>"):
            self.bindings.append((event, self.top.bind(event, self._outside, add="+")))

    def _outside(self, event):
        if event.type == tk.EventType.Configure:
            if event.widget == self.top:
                self.close()
        elif event.widget not in (self.anchor, self.entry, self.panel, self.listbox, self.scroll):
            self.close()

    def show(self, *, all_options=False):
        query = "" if all_options else self.entry.get().strip()
        if not self.fixed and not query and not all_options:
            self.close()
            return
        values = self.values()
        if self.fixed:
            if self.entry.get():
                self.hint.place_forget()
            else:
                self.hint.place(x=5, rely=0.5, anchor="w")
        self.indices = ranked_indices(values, query)
        if not self.indices and not self.fixed:
            self.close()
            return
        if self.panel is None:
            self._build()
        box = self.listbox
        box.delete(0, "end")
        if self.indices:
            box.configure(fg=TEXT)
            box.insert("end", *(values[i] for i in self.indices))
            selected = self.anchor.current() if self.fixed and not query else -1
            self._highlight(max(0, selected))
        else:
            box.configure(fg=MUTED)
            box.insert("end", "No matches")
        x = self.anchor.winfo_rootx() - self.top.winfo_rootx()
        y = self.anchor.winfo_rooty() - self.top.winfo_rooty()
        bottom = y + self.anchor.winfo_height()
        below = self.top.winfo_height() - bottom
        box.configure(height=min(8, box.size()))
        height = min(box.winfo_reqheight() + 8, max(1, y, below))
        width = min(max(190, self.anchor.winfo_width()), self.top.winfo_width())
        if box.winfo_reqheight() + 8 > height or box.size() > 8:
            self.scroll.pack(side="right", fill="y")
        else:
            self.scroll.pack_forget()
        self.panel.place(x=max(0, min(x, self.top.winfo_width() - width)),
                         y=bottom if height <= below else y - height, width=width, height=height)
        self.panel.lift()
        if box.curselection():
            box.see(box.curselection()[0])

    def _highlight(self, index):
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(index)
        self.listbox.see(index)

    def move(self, delta):
        if self.panel is None:
            self.show()
        elif self.indices:
            index = self.listbox.curselection()[0] + delta
            self._highlight(max(0, min(index, len(self.indices) - 1)))
        return "break"

    def _click(self, event):
        if self.indices:
            self._highlight(self.listbox.nearest(event.y))
            self.accept()
        return "break"

    def accept(self, event=None):
        if self.panel is None:
            return
        if self.indices:
            index = self.indices[self.listbox.curselection()[0]]
            self.close()
            if self.fixed:
                self.anchor.focus_set()
            self.choose(index)
        return "break"

    def cancel(self, event):
        if self.panel is not None:
            self.close()
            if self.fixed:
                self.anchor.focus_set()
            return "break"

    def close(self):
        if self.pending is not None:
            self.entry.after_cancel(self.pending)
            self.pending = None
        if self.panel is None:
            return
        for event, token in self.bindings:
            self.top.unbind(event, token)
        self.bindings.clear()
        self.panel.destroy()
        self.panel = None
        if self.fixed and self.entry.winfo_exists():
            self.entry.place_forget()


class SearchCombo(ttk.Combobox):
    """Search in a temporary entry so partial input never replaces a valid choice."""

    def __init__(self, master, values, variable=None, *, editable=False):
        super().__init__(master, values=values, textvariable=variable, font=BODY,
                         state="normal" if editable else "readonly")
        self.editor = self if editable else tk.Entry(self, font=BODY, fg=TEXT, bg=SURFACE,
                                                     bd=0, highlightthickness=0, takefocus=False)
        self.suggestions = Suggestions(self, self.editor, lambda: self["values"], self._choose, fixed=not editable)
        self.bind("<Button-1>", self._press)
        self.bind("<F4>", self._open)
        self.bind("<Alt-Down>", self._open)
        self.bind("<MouseWheel>", lambda _: "break")
        if not editable:
            self.bind("<Down>", self._open)
            self.bind("<Up>", self._open)
            self.bind("<space>", self._open)
            self.bind("<KeyPress>", self._type)

    def _choose(self, index):
        self.current(index)
        self.event_generate("<<ComboboxSelected>>")

    def _press(self, event):
        if self.editor is self and "arrow" not in self.identify(event.x, event.y):
            return
        if self.suggestions.panel is not None:
            self.suggestions.close()
            self.focus_set()
            return "break"
        return self._open()

    def _type(self, event):
        if event.char and event.char.isprintable():
            return self._open(initial=event.char)

    def _open(self, event=None, initial=""):
        if self.instate(["disabled"]):
            return "break"
        if self.editor is not self:
            self.editor.delete(0, "end")
            self.editor.insert(0, initial)
            self.editor.place(x=5, y=3, relwidth=1, width=-25, relheight=1, height=-6)
        self.editor.focus_set()
        self.suggestions.show(all_options=not initial)
        return "break"
