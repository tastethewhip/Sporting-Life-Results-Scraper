#!/usr/bin/env python3
"""
Parquet viewer: a ttk.Frame tab for gui.py, also runnable on its own (requires pyarrow only).

Features
- Lazy, paged reading by row group: large files open instantly
- Filter builder: stack conditions (AND) on any column; runs in the background
- Click a column header to sort (ascending -> descending -> off)
- Choose visible columns (only those columns are read from disk)
- Right-click a header: sort, hide, value counts, filter on column
- Right-click a row: copy row / cell, view full record, filter on cell value
- Double-click a row for the full record; Ctrl+C copies selected rows as TSV
- Schema tab (types, nulls, min/max, sizes from parquet statistics) and file metadata
- Export the current view (filtered / sorted / visible columns) to CSV, TSV or Parquet

Usage:
    python3 parquet_viewer_gui.py [file.parquet]       # standalone window
    tabs.add(ParquetViewerFrame(tabs), text="Parquet viewer")  # as a tab

Shortcuts (active only while the viewer is visible):
    Ctrl+O open    Ctrl+E export    Ctrl+F filter value    Ctrl+C copy rows
    Alt+Left / Alt+Right  previous / next page    Alt+Home / Alt+End  first / last page
"""
import bisect
import functools
import math
import operator
import os
import queue
import sys
import threading
import traceback
from collections import OrderedDict

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font as tkfont

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.dataset as ds
import pyarrow.parquet as pq

PAGE_SIZES = (100, 250, 500, 1000, 2500, 5000)
RG_CACHE = 6           # row groups kept in memory for paging
CELL_MAX = 300         # max characters shown in a grid cell
BIG_SORT = 500_000     # warn before sorting an unfiltered file bigger than this
TOP_VALUES = 5000      # rows shown in the value-counts window

OPS = ["==", "!=", ">", ">=", "<", "<=", "contains", "not contains",
       "starts with", "ends with", "regex", "in", "not in", "is null", "not null"]
NO_VALUE_OPS = {"is null", "not null"}
STRING_OPS = {"contains", "not contains", "starts with", "ends with", "regex"}
COMPARE = {"==": operator.eq, "!=": operator.ne, ">": operator.gt,
           ">=": operator.ge, "<": operator.lt, "<=": operator.le}


# ----------------------------------------------------------------------------
# Value helpers
# ----------------------------------------------------------------------------

def base_type(t):
    return t.value_type if pa.types.is_dictionary(t) else t


def is_stringish(t):
    t = base_type(t)
    return (pa.types.is_string(t) or pa.types.is_large_string(t)
            or (hasattr(pa.types, "is_string_view") and pa.types.is_string_view(t)))


def parse_value(text, typ):
    """Convert user-entered text to a Python value matching the arrow type."""
    typ = base_type(typ)
    if is_stringish(typ):
        return text
    s = text.strip()
    if pa.types.is_boolean(typ):
        if s.lower() in ("1", "true", "t", "yes", "y"):
            return True
        if s.lower() in ("0", "false", "f", "no", "n"):
            return False
        raise ValueError(f"Not a boolean: {text!r}")
    try:
        return pa.scalar(s).cast(typ).as_py()
    except Exception as e:
        raise ValueError(f"Cannot convert {text!r} to {typ}: {e}") from None


def build_expr(col, op, text, typ, ignore_case):
    f = pc.field(col)
    if op == "is null":
        return f.is_null()
    if op == "not null":
        return f.is_valid()
    if op in STRING_OPS:
        s = f if is_stringish(typ) and not pa.types.is_dictionary(typ) else f.cast(pa.string())
        if op in ("contains", "not contains"):
            e = pc.match_substring(s, text, ignore_case=ignore_case)
            return ~e if op == "not contains" else e
        if op == "starts with":
            return pc.starts_with(s, text, ignore_case=ignore_case)
        if op == "ends with":
            return pc.ends_with(s, text, ignore_case=ignore_case)
        return pc.match_substring_regex(s, text, ignore_case=ignore_case)
    if op in ("in", "not in"):
        vals = [parse_value(v.strip(), typ) for v in text.split(",")]
        e = f.isin(vals)
        return ~e if op == "not in" else e
    return COMPARE[op](f, parse_value(text, typ))


def fmt(v):
    """Short single-line representation for a grid cell."""
    if v is None:
        return ""
    if isinstance(v, (bytes, bytearray)):
        s = "0x" + bytes(v[:64]).hex()
    else:
        s = str(v)
    if "\n" in s or "\r" in s or "\t" in s:
        s = s.replace("\r\n", " ⏎ ").replace("\n", " ⏎ ").replace("\r", " ").replace("\t", " ")
    return s if len(s) <= CELL_MAX else s[:CELL_MAX] + "…"


def fmt_full(v):
    if v is None:
        return ""
    if isinstance(v, (bytes, bytearray)):
        return "0x" + bytes(v).hex()
    return str(v)


def human_size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:,.0f} {unit}" if unit == "B" else f"{n:,.1f} {unit}"
        n /= 1024


# ----------------------------------------------------------------------------
# Data sources
# ----------------------------------------------------------------------------

class FileSource:
    """Lazy view over a parquet file: reads only the row groups a page needs."""

    def __init__(self, pf, columns):
        self.pf = pf
        self.columns = list(columns)
        md = pf.metadata
        self.offsets = [0]
        for i in range(md.num_row_groups):
            self.offsets.append(self.offsets[-1] + md.row_group(i).num_rows)
        self.num_rows = md.num_rows
        self.schema = pa.schema([pf.schema_arrow.field(c) for c in self.columns])
        self._cache = OrderedDict()

    def _group(self, i):
        if i in self._cache:
            self._cache.move_to_end(i)
            return self._cache[i]
        t = self.pf.read_row_group(i, columns=self.columns).select(self.columns)
        self._cache[i] = t
        while len(self._cache) > RG_CACHE:
            self._cache.popitem(last=False)
        return t

    def slice(self, start, stop):
        stop = min(stop, self.num_rows)
        parts = []
        g = bisect.bisect_right(self.offsets, start) - 1
        pos = start
        while pos < stop and g < len(self.offsets) - 1:
            gs, ge = self.offsets[g], self.offsets[g + 1]
            if ge > gs:
                a, b = pos - gs, min(stop, ge) - gs
                parts.append(self._group(g).slice(a, b - a))
                pos = gs + b
            g += 1
        if not parts:
            return self.schema.empty_table()
        return pa.concat_tables(parts)

    def iter_tables(self):
        for i in range(self.pf.metadata.num_row_groups):
            yield self.pf.read_row_group(i, columns=self.columns).select(self.columns)

    def column(self, name):
        return self.pf.read(columns=[name]).column(name)


class TableSource:
    """In-memory view (result of a filter and/or sort)."""

    def __init__(self, table):
        self.table = table
        self.num_rows = table.num_rows
        self.columns = table.column_names
        self.schema = table.schema

    def slice(self, start, stop):
        return self.table.slice(start, max(0, stop - start))

    def iter_tables(self):
        yield self.table

    def column(self, name):
        return self.table.column(name)


# ----------------------------------------------------------------------------
# Background worker (single thread => pyarrow file handles are never shared)
# ----------------------------------------------------------------------------

class Worker:
    def __init__(self, root):
        self.root = root
        self.jobs = queue.Queue()
        self.results = queue.Queue()
        threading.Thread(target=self._loop, daemon=True).start()
        root.after(40, self._poll)

    def submit(self, fn, on_ok, on_err):
        self.jobs.put((fn, on_ok, on_err))

    def _loop(self):
        while True:
            fn, ok, err = self.jobs.get()
            try:
                self.results.put((ok, (fn(),)))
            except Exception as e:  # noqa: BLE001
                self.results.put((err, (e, traceback.format_exc())))

    def _poll(self):
        try:
            while True:
                cb, args = self.results.get_nowait()
                try:
                    cb(*args)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
        except queue.Empty:
            pass
        try:
            self.root.after(40, self._poll)
        except tk.TclError:
            pass  # widget destroyed


# ----------------------------------------------------------------------------
# Main window
# ----------------------------------------------------------------------------

class ParquetViewerFrame(ttk.Frame):
    def __init__(self, master, path=None, initial_dir=None):
        super().__init__(master)
        self.initial_dir = str(initial_dir) if initial_dir else os.getcwd()
        self._setup_style()

        self.worker = Worker(self)
        self._busy = 0

        self.path = None
        self.pf = None
        self.all_cols = []
        self.col_types = {}
        self.visible = []
        self.filters = []          # list of (description, expression)
        self.sort = None           # (column, "ascending" | "descending")
        self.source = None
        self.page = 0
        self.page_table = None
        self.page_start = 0
        self.gen = 0
        self._filtered_cache = None  # (key, table) - filtered, unsorted

        self.page_size = tk.IntVar(value=500)
        self.page_var = tk.StringVar(value="1")
        self.status_var = tk.StringVar(value="Open a .parquet file (Ctrl+O)")
        self.state_var = tk.StringVar(value="")
        self.pages_var = tk.StringVar(value="of 1")

        self._build_ui()
        self._bind_keys()
        if path:
            self.after(50, lambda: self.open_file(path))

    # ---------------------------------------------------------------- setup
    def _setup_style(self):
        style = ttk.Style(self)
        f = tkfont.nametofont("TkDefaultFont")
        style.configure("PV.Treeview", rowheight=f.metrics("linespace") + 6)
        style.configure("PV.State.TLabel", foreground="#1f5fa8")

    def build_menu(self, m, quit_cmd=None):
        """Add File/View menus for this viewer to an existing menubar."""
        fm = tk.Menu(m, tearoff=0)
        fm.add_command(label="Open…", accelerator="Ctrl+O", command=self.ask_open)
        fm.add_command(label="Export view…", accelerator="Ctrl+E", command=self.export)
        if quit_cmd:
            fm.add_separator()
            fm.add_command(label="Quit", accelerator="Ctrl+Q", command=quit_cmd)
        m.add_cascade(label="File", menu=fm)
        vm = tk.Menu(m, tearoff=0)
        vm.add_command(label="Choose columns…", command=self.choose_columns)
        vm.add_command(label="Show all columns", command=lambda: self.apply_state(visible=list(self.all_cols)))
        vm.add_separator()
        vm.add_command(label="Clear sort", command=lambda: self.apply_state(sort=None))
        vm.add_command(label="Clear filters", command=lambda: self.apply_state(filters=[]))
        m.add_cascade(label="View", menu=vm)

    def _build_ui(self):
        # --- toolbar
        bar = ttk.Frame(self, padding=(6, 6, 6, 2))
        bar.pack(fill="x")
        ttk.Button(bar, text="Open…", command=self.ask_open).pack(side="left")
        ttk.Button(bar, text="Columns…", command=self.choose_columns).pack(side="left", padx=(4, 0))
        ttk.Button(bar, text="Export…", command=self.export).pack(side="left", padx=(4, 12))
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=4)
        ttk.Label(bar, text="Filter:").pack(side="left", padx=(6, 4))
        self.f_col = ttk.Combobox(bar, width=18, state="readonly")
        self.f_col.pack(side="left")
        self.f_op = ttk.Combobox(bar, width=11, state="readonly", values=OPS)
        self.f_op.set("contains")
        self.f_op.pack(side="left", padx=4)
        self.f_val = ttk.Entry(bar, width=26)
        self.f_val.pack(side="left")
        self.f_val.bind("<Return>", lambda e: self.add_filter())
        self.f_ic = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="ignore case", variable=self.f_ic).pack(side="left", padx=4)
        ttk.Button(bar, text="Add (AND)", command=self.add_filter).pack(side="left")
        ttk.Button(bar, text="Remove last", command=self.remove_last_filter).pack(side="left", padx=4)
        ttk.Button(bar, text="Clear", command=lambda: self.apply_state(filters=[])).pack(side="left")

        info = ttk.Frame(self, padding=(8, 0, 8, 4))
        info.pack(fill="x")
        self.file_var = tk.StringVar(value="No file open")
        ttk.Label(info, textvariable=self.file_var, font="TkHeadingFont").pack(side="left")
        ttk.Label(info, textvariable=self.state_var, style="PV.State.TLabel").pack(side="left", padx=(16, 0))

        # --- notebook
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=6)

        data = ttk.Frame(self.nb)
        self.nb.add(data, text="Data")
        self.tree = ttk.Treeview(data, show="tree headings", selectmode="extended", style="PV.Treeview")
        vs = ttk.Scrollbar(data, orient="vertical", command=self.tree.yview)
        hs = ttk.Scrollbar(data, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        data.rowconfigure(0, weight=1)
        data.columnconfigure(0, weight=1)
        self.tree.tag_configure("odd", background="#f2f5f9")
        self.tree.column("#0", width=70, stretch=False, anchor="e")
        self.tree.heading("#0", text="#")
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<Button-3>", self._on_right_click)
        self.tree.bind("<Control-c>", lambda e: self.copy_rows())
        self.tree.bind("<Control-a>", lambda e: self.tree.selection_set(self.tree.get_children()))

        schema = ttk.Frame(self.nb)
        self.nb.add(schema, text="Schema")
        cols = ("name", "arrow", "physical", "logical", "nulls", "min", "max",
                "compressed", "uncompressed", "codec")
        self.schema_tree = ttk.Treeview(schema, columns=cols, show="headings")
        widths = (180, 150, 100, 120, 90, 160, 160, 100, 110, 90)
        for c, w in zip(cols, widths):
            self.schema_tree.heading(c, text=c.capitalize())
            self.schema_tree.column(c, width=w, stretch=c in ("min", "max"),
                                    anchor="e" if c in ("nulls", "compressed", "uncompressed") else "w")
        svs = ttk.Scrollbar(schema, orient="vertical", command=self.schema_tree.yview)
        shs = ttk.Scrollbar(schema, orient="horizontal", command=self.schema_tree.xview)
        self.schema_tree.configure(yscrollcommand=svs.set, xscrollcommand=shs.set)
        self.schema_tree.grid(row=0, column=0, sticky="nsew")
        svs.grid(row=0, column=1, sticky="ns")
        shs.grid(row=1, column=0, sticky="ew")
        schema.rowconfigure(0, weight=1)
        schema.columnconfigure(0, weight=1)

        meta = ttk.Frame(self.nb)
        self.nb.add(meta, text="Metadata")
        self.meta_text = tk.Text(meta, wrap="word", font="TkFixedFont", padx=8, pady=8)
        mvs = ttk.Scrollbar(meta, orient="vertical", command=self.meta_text.yview)
        self.meta_text.configure(yscrollcommand=mvs.set, state="disabled")
        self.meta_text.pack(side="left", fill="both", expand=True)
        mvs.pack(side="right", fill="y")

        # --- pager / status
        bottom = ttk.Frame(self, padding=(6, 4))
        bottom.pack(fill="x")
        ttk.Button(bottom, text="⏮", width=3, command=lambda: self.goto_page(0)).pack(side="left")
        ttk.Button(bottom, text="◀", width=3, command=lambda: self.goto_page(self.page - 1)).pack(side="left")
        ttk.Label(bottom, text=" Page ").pack(side="left")
        pe = ttk.Entry(bottom, width=7, textvariable=self.page_var, justify="right")
        pe.pack(side="left")
        pe.bind("<Return>", self._on_page_entry)
        ttk.Label(bottom, textvariable=self.pages_var).pack(side="left", padx=(4, 4))
        ttk.Button(bottom, text="▶", width=3, command=lambda: self.goto_page(self.page + 1)).pack(side="left")
        ttk.Button(bottom, text="⏭", width=3, command=lambda: self.goto_page(self.num_pages() - 1)).pack(side="left")
        ttk.Label(bottom, text="   Rows/page ").pack(side="left")
        ps = ttk.Combobox(bottom, width=6, state="readonly", values=PAGE_SIZES, textvariable=self.page_size)
        ps.pack(side="left")
        ps.bind("<<ComboboxSelected>>", self._on_page_size)
        self.progress = ttk.Progressbar(bottom, mode="indeterminate", length=120)
        self.progress.pack(side="right")
        ttk.Label(bottom, textvariable=self.status_var, anchor="e").pack(side="right", fill="x", expand=True, padx=8)

        # context menus
        self.row_menu = tk.Menu(self, tearoff=0)
        self.head_menu = tk.Menu(self, tearoff=0)

    def _bind_keys(self):
        top = self.winfo_toplevel()
        keys = {
            "<Control-o>": self.ask_open,
            "<Control-e>": self.export,
            "<Control-f>": lambda: (self.f_val.focus_set(), self.f_val.select_range(0, "end")),
            "<Alt-Left>": lambda: self.goto_page(self.page - 1),
            "<Alt-Right>": lambda: self.goto_page(self.page + 1),
            "<Alt-Home>": lambda: self.goto_page(0),
            "<Alt-End>": lambda: self.goto_page(self.num_pages() - 1),
        }
        for seq, fn in keys.items():
            # Only react while this viewer is the visible tab (and the event is in its window).
            def handler(e, fn=fn):
                if e.widget.winfo_toplevel() is top and self.winfo_viewable():
                    fn()
                    return "break"
            top.bind(seq, handler, add="+")

    # ----------------------------------------------------------- background
    def run(self, fn, done, msg=None, on_error=None):
        self._busy += 1
        self._update_busy(msg)

        def ok(result):
            self._busy -= 1
            self._update_busy()
            done(result)

        def err(e, tb):
            self._busy -= 1
            self._update_busy()
            sys.stderr.write(tb)
            if on_error:
                on_error(e)
            messagebox.showerror("Error", f"{type(e).__name__}: {e}", parent=self)

        self.worker.submit(fn, ok, err)

    def _update_busy(self, msg=None):
        if self._busy > 0:
            self.progress.start(12)
            self.configure(cursor="watch")
            self.tree.configure(cursor="watch")
            if msg:
                self.status_var.set(msg)
        else:
            self.progress.stop()
            self.configure(cursor="")
            self.tree.configure(cursor="")
            self._update_status()

    # ------------------------------------------------------------- opening
    def ask_open(self):
        fn = filedialog.askopenfilename(
            parent=self, title="Open Parquet file",
            initialdir=os.path.dirname(self.path) if self.path else self.initial_dir,
            filetypes=[("Parquet files", "*.parquet *.parq *.pq"), ("All files", "*")])
        if fn:
            self.open_file(fn)

    def open_file(self, path):
        path = os.path.abspath(path)
        try:
            pf = pq.ParquetFile(path)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Cannot open file", f"{path}\n\n{e}", parent=self)
            return
        self.path, self.pf = path, pf
        self.all_cols = list(pf.schema_arrow.names)
        self.col_types = {f.name: f.type for f in pf.schema_arrow}
        self.visible = list(self.all_cols)
        self.filters, self.sort, self._filtered_cache = [], None, None
        self.file_var.set(os.path.basename(path))
        self.event_generate("<<ParquetFileOpened>>")
        self.f_col.configure(values=self.all_cols)
        if self.all_cols:
            self.f_col.set(self.all_cols[0])
        self.nb.select(0)
        self._fill_metadata()
        self._load_schema_stats()
        self.rebuild()

    # ------------------------------------------------------- view building
    def apply_state(self, filters=None, sort=..., visible=None):
        """Change filters / sort / visible columns; reverts if the query fails."""
        if not self.pf:
            return
        old = (list(self.filters), self.sort, list(self.visible))
        if filters is not None:
            self.filters = filters
        if sort is not ...:
            self.sort = sort
        if visible is not None:
            self.visible = visible
            if self.sort and self.sort[0] not in visible:
                self.sort = None

        def revert(_e):
            self.filters, self.sort, self.visible = old
            self._update_state_label()

        self.rebuild(on_error=revert)

    def rebuild(self, on_error=None):
        if not self.pf:
            return
        self.gen += 1
        gen = self.gen
        filters, sort, cols = list(self.filters), self.sort, list(self.visible)
        pf, path = self.pf, self.path
        key = (tuple(d for d, _ in filters), tuple(cols))
        cache = self._filtered_cache

        def job():
            if not filters and not sort:
                return FileSource(pf, cols), None
            if cache and cache[0] == key:
                table = cache[1]
            elif filters:
                expr = functools.reduce(operator.and_, [e for _, e in filters])
                table = ds.dataset(path, format="parquet").to_table(columns=cols, filter=expr)
            else:
                table = pf.read(columns=cols)
            newcache = (key, table)
            if sort:
                table = table.sort_by([sort])
            return TableSource(table), newcache

        def done(res):
            if gen != self.gen:
                return
            self.source, self._filtered_cache = res
            self.page = 0
            self._configure_columns()
            self._update_state_label()
            self.load_page(autosize=True)

        msg = "Filtering…" if filters else ("Sorting…" if sort else "Loading…")
        self.run(job, done, msg, on_error=on_error)

    def _configure_columns(self):
        self.tree.delete(*self.tree.get_children())
        self.tree.configure(displaycolumns="#all")
        self.tree.configure(columns=self.visible)
        self.tree.configure(displaycolumns="#all")
        for c in self.visible:
            arrow = ""
            if self.sort and self.sort[0] == c:
                arrow = " ▲" if self.sort[1] == "ascending" else " ▼"
            self.tree.heading(c, text=c + arrow, anchor="w", command=lambda c=c: self.cycle_sort(c))
        digits = len(f"{max(self.source.num_rows, 1)}")
        self.tree.column("#0", width=max(50, digits * 9 + 24))

    def _update_state_label(self):
        parts = []
        if self.filters:
            parts.append("Filters: " + "  AND  ".join(d for d, _ in self.filters))
        if self.sort:
            parts.append(f"Sort: {self.sort[0]} {'↑' if self.sort[1] == 'ascending' else '↓'}")
        if self.pf and len(self.visible) != len(self.all_cols):
            parts.append(f"{len(self.visible)}/{len(self.all_cols)} columns shown")
        self.state_var.set("    |    ".join(parts))

    # ------------------------------------------------------------- paging
    def num_pages(self):
        if not self.source:
            return 1
        return max(1, math.ceil(self.source.num_rows / self.page_size.get()))

    def goto_page(self, p):
        if not self.source:
            return
        p = max(0, min(p, self.num_pages() - 1))
        if p != self.page:
            self.page = p
            self.load_page()
        self.page_var.set(str(self.page + 1))

    def _on_page_entry(self, _e):
        try:
            self.goto_page(int(self.page_var.get().replace(",", "")) - 1)
        except ValueError:
            self.page_var.set(str(self.page + 1))

    def _on_page_size(self, _e):
        if not self.source:
            return
        self.page = self.page_start // self.page_size.get()
        self.load_page()

    def load_page(self, autosize=False):
        src, gen, page, ps = self.source, self.gen, self.page, self.page_size.get()
        start = page * ps

        def job():
            return src.slice(start, start + ps)

        def done(tbl):
            if gen != self.gen or page != self.page or ps != self.page_size.get():
                return
            self.page_table, self.page_start = tbl, start
            self._fill_tree(tbl, start, autosize)

        self.run(job, done)

    def _fill_tree(self, tbl, start, autosize):
        self.tree.delete(*self.tree.get_children())
        cols = [tbl.column(c).to_pylist() for c in tbl.column_names]
        for i in range(tbl.num_rows):
            self.tree.insert("", "end", iid=str(start + i), text=f"{start + i + 1:,}",
                             values=[fmt(col[i]) for col in cols],
                             tags=("odd",) if i % 2 else ())
        if autosize:
            self._autosize(tbl.column_names, cols)
        self.tree.yview_moveto(0)
        self.page_var.set(str(self.page + 1))
        self.pages_var.set(f"of {self.num_pages():,}")
        self._update_status()

    def _autosize(self, names, cols):
        body = tkfont.nametofont("TkDefaultFont")
        head = tkfont.nametofont("TkHeadingFont")
        for name, values in zip(names, cols):
            w = head.measure(name + " ▼") + 24
            longest = sorted({fmt(v)[:70] for v in values[:300]}, key=len)[-3:]
            for s in longest:
                w = max(w, body.measure(s) + 18)
            self.tree.column(name, width=min(max(w, 50), 420), stretch=False)

    def _update_status(self):
        if not self.source:
            return
        n = self.source.num_rows
        if n == 0:
            text = "No rows"
        else:
            a = self.page_start + 1
            b = self.page_start + (self.page_table.num_rows if self.page_table is not None else 0)
            text = f"Rows {a:,}–{b:,} of {n:,}"
        total = self.pf.metadata.num_rows
        if self.filters:
            text += f"  (filtered from {total:,})"
        self.status_var.set(text)

    # -------------------------------------------------------- sort/filter
    def cycle_sort(self, col):
        if self.sort and self.sort[0] == col:
            new = (col, "descending") if self.sort[1] == "ascending" else None
        else:
            new = (col, "ascending")
        self.set_sort(new)

    def set_sort(self, new):
        already_loaded = self._filtered_cache and self._filtered_cache[0] == ((), tuple(self.visible))
        if new and not self.filters and self.pf.metadata.num_rows > BIG_SORT and not already_loaded:
            ok = messagebox.askyesno(
                "Sort whole file?",
                f"Sorting loads all {self.pf.metadata.num_rows:,} rows of the "
                f"{len(self.visible)} visible column(s) into memory.\n\n"
                "Tip: hide columns or add a filter first to make this faster.\n\nContinue?",
                parent=self)
            if not ok:
                return
        self.apply_state(sort=new)

    def add_filter(self):
        if not self.pf:
            return
        col, op, text = self.f_col.get(), self.f_op.get(), self.f_val.get()
        if not col:
            return
        if op not in NO_VALUE_OPS and text == "" and op not in ("==", "!="):
            self.f_val.focus_set()
            return
        try:
            expr = build_expr(col, op, text, self.col_types[col], self.f_ic.get())
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Invalid filter", str(e), parent=self)
            return
        ic = " (i)" if op in STRING_OPS and self.f_ic.get() else ""
        desc = f"{col} {op}" if op in NO_VALUE_OPS else f"{col} {op} {text!r}{ic}"
        self.apply_state(filters=self.filters + [(desc, expr)])

    def add_value_filter(self, col, value, negate=False):
        f = pc.field(col)
        if value is None:
            expr, desc = (f.is_valid(), f"{col} not null") if negate else (f.is_null(), f"{col} is null")
        else:
            expr = (f != value) if negate else (f == value)
            desc = f"{col} {'!=' if negate else '=='} {value!r}"
        self.apply_state(filters=self.filters + [(desc, expr)])

    def remove_last_filter(self):
        if self.filters:
            self.apply_state(filters=self.filters[:-1])

    # -------------------------------------------------------- tree events
    def _row_index(self, iid):
        return int(iid) - self.page_start

    def _row_values(self, iid):
        i = self._row_index(iid)
        return self.page_table.slice(i, 1).to_pylist()[0]

    def _col_at(self, x):
        cid = self.tree.identify_column(x)  # "#0", "#1", ...
        n = int(cid[1:]) if cid.startswith("#") else 0
        return self.visible[n - 1] if 0 < n <= len(self.visible) else None

    def _on_double(self, e):
        if self.tree.identify_region(e.x, e.y) == "heading":
            return
        iid = self.tree.identify_row(e.y)
        if iid:
            self.show_record(iid)

    def _on_right_click(self, e):
        region = self.tree.identify_region(e.x, e.y)
        col = self._col_at(e.x)
        if region == "heading" and col:
            m = self.head_menu
            m.delete(0, "end")
            m.add_command(label=f"Sort ascending: {col}", command=lambda: self.set_sort((col, "ascending")))
            m.add_command(label="Sort descending", command=lambda: self.set_sort((col, "descending")))
            m.add_command(label="Clear sort", command=lambda: self.apply_state(sort=None))
            m.add_separator()
            m.add_command(label="Value counts…", command=lambda: self.value_counts(col))
            m.add_command(label="Filter on this column…", command=lambda: self._prefill_filter(col))
            m.add_separator()
            m.add_command(label="Hide column", command=lambda: self.hide_column(col))
            m.tk_popup(e.x_root, e.y_root)
            return
        iid = self.tree.identify_row(e.y)
        if not iid:
            return
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
        self.tree.focus(iid)
        m = self.row_menu
        m.delete(0, "end")
        m.add_command(label="View record…", command=lambda: self.show_record(iid))
        m.add_command(label="Copy selected rows", accelerator="Ctrl+C", command=self.copy_rows)
        if col:
            value = self._row_values(iid)[col]
            m.add_command(label=f"Copy cell ({col})", command=lambda: self._clip(fmt_full(value)))
            m.add_separator()
            short = fmt(value)[:40] or "∅"
            m.add_command(label=f"Filter: {col} == {short}", command=lambda: self.add_value_filter(col, value))
            m.add_command(label=f"Filter: {col} != {short}", command=lambda: self.add_value_filter(col, value, True))
            m.add_command(label=f"Value counts: {col}…", command=lambda: self.value_counts(col))
        m.tk_popup(e.x_root, e.y_root)

    def _prefill_filter(self, col):
        self.f_col.set(col)
        self.f_op.set("contains" if is_stringish(self.col_types[col]) else "==")
        self.f_val.focus_set()
        self.f_val.select_range(0, "end")

    def hide_column(self, col):
        if len(self.visible) <= 1:
            return
        self.apply_state(visible=[c for c in self.visible if c != col])

    def _clip(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)

    def copy_rows(self):
        sel = self.tree.selection()
        if not sel or self.page_table is None:
            return "break"
        clean = lambda s: fmt_full(s).replace("\t", " ").replace("\r", " ").replace("\n", " ")  # noqa: E731
        lines = ["\t".join(self.visible)]
        for iid in sorted(sel, key=int):
            row = self._row_values(iid)
            lines.append("\t".join(clean(row[c]) for c in self.visible))
        self._clip("\n".join(lines))
        self.status_var.set(f"Copied {len(sel):,} row(s) to clipboard")
        return "break"

    # ------------------------------------------------------------ dialogs
    def show_record(self, iid):
        row = self._row_values(iid)
        win = tk.Toplevel(self)
        win.title(f"Record #{int(iid) + 1:,}")
        win.geometry("720x560")
        txt = tk.Text(win, wrap="word", padx=10, pady=8)
        vs = ttk.Scrollbar(win, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        txt.pack(fill="both", expand=True)
        txt.tag_configure("k", font=tkfont.nametofont("TkHeadingFont"), foreground="#1f5fa8")
        txt.tag_configure("null", foreground="#999999")
        for k, v in row.items():
            txt.insert("end", f"{k}", "k")
            txt.insert("end", f"  ({self.col_types.get(k, '')})\n", "null")
            if v is None:
                txt.insert("end", "null\n\n", "null")
            else:
                txt.insert("end", fmt_full(v) + "\n\n")
        txt.configure(state="disabled")
        win.bind("<Escape>", lambda e: win.destroy())

    def choose_columns(self):
        if not self.pf:
            return
        win = tk.Toplevel(self)
        win.title("Visible columns")
        win.geometry("340x520")
        win.transient(self)
        ttk.Label(win, text="Select columns to show (only these are read):",
                  padding=8).pack(fill="x")
        frm = ttk.Frame(win)
        frm.pack(fill="both", expand=True, padx=8)
        lb = tk.Listbox(frm, selectmode="multiple", exportselection=False, activestyle="none")
        vs = ttk.Scrollbar(frm, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=vs.set)
        lb.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        for i, c in enumerate(self.all_cols):
            lb.insert("end", f"{c}   [{self.col_types[c]}]")
            if c in self.visible:
                lb.selection_set(i)
        btns = ttk.Frame(win, padding=8)
        btns.pack(fill="x")
        ttk.Button(btns, text="All", command=lambda: lb.selection_set(0, "end")).pack(side="left")
        ttk.Button(btns, text="None", command=lambda: lb.selection_clear(0, "end")).pack(side="left", padx=4)

        def ok():
            chosen = [self.all_cols[i] for i in lb.curselection()]
            if not chosen:
                messagebox.showwarning("No columns", "Select at least one column.", parent=win)
                return
            win.destroy()
            if chosen != self.visible:
                self.apply_state(visible=chosen)

        ttk.Button(btns, text="OK", command=ok).pack(side="right")
        ttk.Button(btns, text="Cancel", command=win.destroy).pack(side="right", padx=4)
        win.bind("<Return>", lambda e: ok())
        win.bind("<Escape>", lambda e: win.destroy())

    def value_counts(self, col):
        src = self.source
        if src is None:
            return
        if col not in src.columns:
            src = FileSource(self.pf, [col])

        def job():
            arr = src.column(col)
            total = len(arr)
            vc = pc.value_counts(arr)
            counts = vc.field("counts")
            idx = pc.array_sort_indices(counts, order="descending")[:TOP_VALUES]
            top = vc.take(idx)
            return (list(zip(top.field("values").to_pylist(), top.field("counts").to_pylist())),
                    len(vc), total)

        def done(res):
            pairs, distinct, total = res
            win = tk.Toplevel(self)
            win.title(f"Value counts — {col}")
            win.geometry("560x600")
            scope = "current view" if self.filters else "whole file"
            note = f"{distinct:,} distinct values in {total:,} rows ({scope})"
            if distinct > len(pairs):
                note += f" — top {len(pairs):,} shown"
            ttk.Label(win, text=note + ".  Double-click a value to filter on it.", padding=8,
                      wraplength=520).pack(fill="x")
            frm = ttk.Frame(win)
            frm.pack(fill="both", expand=True, padx=8, pady=(0, 8))
            t = ttk.Treeview(frm, columns=("value", "count", "pct"), show="headings")
            t.heading("value", text="Value")
            t.heading("count", text="Count")
            t.heading("pct", text="%")
            t.column("value", width=320)
            t.column("count", width=100, anchor="e", stretch=False)
            t.column("pct", width=70, anchor="e", stretch=False)
            vs = ttk.Scrollbar(frm, orient="vertical", command=t.yview)
            t.configure(yscrollcommand=vs.set)
            t.pack(side="left", fill="both", expand=True)
            vs.pack(side="right", fill="y")
            t.tag_configure("odd", background="#f2f5f9")
            for i, (v, n) in enumerate(pairs):
                t.insert("", "end", iid=str(i), values=("∅ (null)" if v is None else fmt(v), f"{n:,}",
                                                         f"{100 * n / total:.2f}" if total else ""),
                         tags=("odd",) if i % 2 else ())

            def pick(_e):
                sel = t.focus()
                if sel:
                    win.destroy()
                    self.add_value_filter(col, pairs[int(sel)][0])

            t.bind("<Double-1>", pick)
            win.bind("<Escape>", lambda e: win.destroy())

        self.run(job, done, f"Counting values in {col}…")

    # ------------------------------------------------------------- export
    def export(self):
        if not self.source:
            return
        base = os.path.splitext(os.path.basename(self.path))[0]
        fn = filedialog.asksaveasfilename(
            parent=self, title="Export current view",
            initialdir=os.path.dirname(self.path), initialfile=f"{base}_view.csv",
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv"), ("TSV", "*.tsv"), ("Parquet", "*.parquet")])
        if not fn:
            return
        if os.path.abspath(fn) == self.path:
            messagebox.showerror("Export", "Refusing to overwrite the file being viewed.", parent=self)
            return
        src = self.source
        ext = os.path.splitext(fn)[1].lower()

        def job():
            if ext in (".parquet", ".parq", ".pq"):
                with pq.ParquetWriter(fn, src.schema) as w:
                    for t in src.iter_tables():
                        w.write_table(t)
            else:
                opts = pacsv.WriteOptions(delimiter="\t" if ext == ".tsv" else ",")
                with pacsv.CSVWriter(fn, src.schema, write_options=opts) as w:
                    for t in src.iter_tables():
                        w.write_table(t)
            return fn

        def done(path):
            messagebox.showinfo("Export complete",
                                f"Wrote {src.num_rows:,} rows × {len(src.columns)} columns to\n{path}",
                                parent=self)

        self.run(job, done, f"Exporting {src.num_rows:,} rows…")

    # ---------------------------------------------------- schema/metadata
    def _fill_metadata(self):
        pf, md = self.pf, self.pf.metadata
        rg_rows = [md.row_group(i).num_rows for i in range(md.num_row_groups)]
        lines = [
            f"File            {self.path}",
            f"Size            {human_size(os.path.getsize(self.path))}",
            f"Rows            {md.num_rows:,}",
            f"Columns         {len(self.all_cols)} top-level, {md.num_columns} leaf",
            f"Row groups      {md.num_row_groups:,}",
        ]
        if rg_rows:
            lines.append(f"Rows per group  min {min(rg_rows):,} / avg {sum(rg_rows) // len(rg_rows):,}"
                         f" / max {max(rg_rows):,}")
        lines += [
            f"Format version  {md.format_version}",
            f"Created by      {md.created_by}",
            f"Footer size     {human_size(md.serialized_size)}",
            "",
            "Arrow schema",
            "------------",
            pf.schema_arrow.remove_metadata().to_string(show_field_metadata=False),
        ]
        kv = md.metadata or {}
        if kv:
            lines += ["", "Key/value metadata", "------------------"]
            for k, v in kv.items():
                k = k.decode(errors="replace")
                v = v.decode(errors="replace")
                if len(v) > 2000:
                    v = v[:2000] + f"… ({len(v):,} chars)"
                lines.append(f"{k}:\n  {v}")
        self.meta_text.configure(state="normal")
        self.meta_text.delete("1.0", "end")
        self.meta_text.insert("1.0", "\n".join(lines))
        self.meta_text.configure(state="disabled")

    def _load_schema_stats(self):
        pf, path = self.pf, self.path
        self.schema_tree.delete(*self.schema_tree.get_children())

        def job():
            md = pf.metadata
            sch = md.schema
            arrow_types = {f.name: str(f.type) for f in pf.schema_arrow}
            rows = []
            for ci in range(md.num_columns):
                col = sch.column(ci)
                nulls, comp, uncomp, mn, mx, codec = 0, 0, 0, None, None, ""
                have_nulls = True
                for rg in range(md.num_row_groups):
                    cc = md.row_group(rg).column(ci)
                    comp += cc.total_compressed_size
                    uncomp += cc.total_uncompressed_size
                    codec = cc.compression
                    st = cc.statistics
                    if st is None:
                        have_nulls = False
                        continue
                    if st.has_null_count:
                        nulls += st.null_count
                    else:
                        have_nulls = False
                    if st.has_min_max:
                        try:
                            mn = st.min if mn is None else min(mn, st.min)
                            mx = st.max if mx is None else max(mx, st.max)
                        except TypeError:
                            pass
                rows.append((col.path, arrow_types.get(col.path, ""), col.physical_type,
                             "" if str(col.logical_type) in ("None", "") else str(col.logical_type),
                             f"{nulls:,}" if have_nulls else "?",
                             "" if mn is None else fmt(mn)[:80], "" if mx is None else fmt(mx)[:80],
                             human_size(comp), human_size(uncomp), codec))
            return rows

        def done(rows):
            if path != self.path:
                return
            for i, r in enumerate(rows):
                self.schema_tree.insert("", "end", values=r, tags=("odd",) if i % 2 else ())
            self.schema_tree.tag_configure("odd", background="#f2f5f9")

        self.run(job, done, "Reading statistics…")


class App(tk.Tk):
    """Standalone window."""

    def __init__(self, path=None):
        super().__init__()
        self.title("Parquet Viewer")
        self.geometry("1300x780")
        self.minsize(700, 400)
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        self.viewer = ParquetViewerFrame(self, path=path)
        self.viewer.pack(fill="both", expand=True)
        menubar = tk.Menu(self)
        self.viewer.build_menu(menubar, quit_cmd=self.destroy)
        self.config(menu=menubar)
        self.bind("<Control-q>", lambda e: self.destroy())
        self.viewer.bind("<<ParquetFileOpened>>",
                         lambda e: self.title(f"Parquet Viewer — {self.viewer.file_var.get()}"))


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else None
    App(path).mainloop()


if __name__ == "__main__":
    main()
