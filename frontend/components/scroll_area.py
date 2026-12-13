import tkinter as tk
from tkinter import ttk


class ScrollArea(tk.Frame):
    """Keep the content at its natural size and show scrollbars only when needed."""

    def __init__(self, master, bg):
        super().__init__(master, bg=bg)
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, width=100, height=100)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.body = tk.Frame(self.canvas, bg=bg)
        self.window = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.vertical = ttk.Scrollbar(self, command=self.canvas.yview)
        self.horizontal = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self.vertical.set, xscrollcommand=self.horizontal.set)
        self.bind("<Configure>", self._resize)
        self.body.bind("<Configure>", self._resize)
        top = self.winfo_toplevel()
        wheel = top.bind("<MouseWheel>", self._scroll, add="+")
        self.bind("<Destroy>", lambda _: top.unbind("<MouseWheel>", wheel))

    def _resize(self, event):
        width, height = self.winfo_width(), self.winfo_height()
        needed = self.body.winfo_reqwidth()
        tall = self.body.winfo_reqheight()
        if tall > height:
            width -= self.vertical.winfo_reqwidth()
        if needed > width:
            self.horizontal.grid(row=1, column=0, sticky="ew")
            height -= self.horizontal.winfo_reqheight()
        else:
            self.horizontal.grid_remove()
        if tall > height:
            self.vertical.grid(row=0, column=1, sticky="ns")
            width = self.winfo_width() - self.vertical.winfo_reqwidth()
        else:
            self.vertical.grid_remove()
        width = max(width, needed)
        self.canvas.itemconfigure(self.window, width=width)
        self.canvas.configure(scrollregion=(0, 0, width, tall))

    def _scroll(self, event):
        if isinstance(event.widget, (ttk.Treeview, tk.Text, tk.Listbox)):
            return
        scroll = self.canvas.xview_scroll if event.state & 1 else self.canvas.yview_scroll
        scroll(-1 if event.delta > 0 else 1, "units")
