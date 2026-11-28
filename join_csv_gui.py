#!/usr/bin/env python3
"""Tkinter front-end for join_csv_files.

Pick some CSV files, put them in order, choose where to save, and they are
combined into one file keeping only the first file's header row. Optionally
append to an existing file instead, skipping rows it already contains.
"""
import csv
import json
import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from join_csv_files import append_csv_files, append_csv_files_filled, combine_csv_files

CSV_TYPES = [("CSV files", "*.csv"), ("All files", "*.*")]
SETTINGS_FILE = Path.home() / ".join_csv_gui.json"


def read_header(path):
    """Return the first row of a CSV file (raises StopIteration if it's empty).

    Reads as utf-8-sig so a byte-order mark (added by Excel and some exporters)
    isn't glued onto the first column name, and ignores spaces around names.
    """
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [name.strip() for name in next(csv.reader(f))]


def header_mismatches(paths):
    """Return (path, header) for every file whose header differs from the first file's."""
    first = read_header(paths[0])
    result = []
    for path in paths[1:]:
        header = read_header(path)
        if header != first:
            result.append((path, header))
    return result


class JoinCsvApp(ttk.Frame):
    def __init__(self, master):
        super().__init__(master, padding=12)
        settings = self.load_settings()
        self.output_var = tk.StringVar(value=settings.get("output", ""))
        self.append_var = tk.BooleanVar(value=True)
        self.fill_var = tk.BooleanVar(value=settings.get("fill_blanks", True))
        self.key_var = tk.StringVar(value=settings.get("match_on", "date, race_id, horse"))
        self.status_var = tk.StringVar(value="Add the CSV files you want to join.")
        self.last_dir = settings.get("last_dir") or str(Path.cwd())
        self._results = queue.Queue()
        self._build()

    def _build(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        ttk.Label(self, text="Input files (joined top to bottom):").grid(
            row=0, column=0, columnspan=2, sticky="w")

        list_frame = ttk.Frame(self)
        list_frame.grid(row=1, column=0, sticky="nsew", pady=(4, 8))
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)
        self.file_list = tk.Listbox(list_frame, selectmode=tk.EXTENDED, height=12,
                                    activestyle="none")
        self.file_list.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.file_list.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.file_list.configure(yscrollcommand=scroll.set)
        self.file_list.bind("<Delete>", lambda e: self.remove_selected())

        buttons = ttk.Frame(self)
        buttons.grid(row=1, column=1, sticky="n", padx=(8, 0), pady=(4, 8))
        for text, command in [
            ("Add files…", self.add_files),
            ("Remove", self.remove_selected),
            ("Move up", lambda: self.move_selected(-1)),
            ("Move down", lambda: self.move_selected(1)),
            ("Clear", self.clear_files),
        ]:
            ttk.Button(buttons, text=text, command=command, width=12).pack(fill="x", pady=2)

        out_frame = ttk.Frame(self)
        out_frame.grid(row=2, column=0, columnspan=2, sticky="ew")
        out_frame.columnconfigure(1, weight=1)
        ttk.Label(out_frame, text="Output file:").grid(row=0, column=0, sticky="w")
        ttk.Entry(out_frame, textvariable=self.output_var).grid(
            row=0, column=1, sticky="ew", padx=6)
        ttk.Button(out_frame, text="Browse…", command=self.choose_output).grid(row=0, column=2)

        ttk.Checkbutton(out_frame, variable=self.append_var,
                        text="Append to output file if it exists (skip rows already in it)").grid(
            row=1, column=1, columnspan=2, sticky="w", padx=6, pady=(6, 0))
        fill = ttk.Frame(out_frame)
        fill.grid(row=2, column=1, columnspan=2, sticky="w", padx=(26, 6), pady=(2, 0))
        self.fill_check = ttk.Checkbutton(fill, variable=self.fill_var,
                                          text="…and fill in blank cells on rows already in it, matching rows on")
        self.fill_check.pack(side="left")
        self.key_entry = ttk.Entry(fill, textvariable=self.key_var, width=24)
        self.key_entry.pack(side="left", padx=(4, 0))
        self.append_var.trace_add("write", lambda *_: self._update_fill_state())
        self.fill_var.trace_add("write", lambda *_: self._update_fill_state())
        self._update_fill_state()

        self.combine_btn = ttk.Button(self, text="Combine", command=self.combine)
        self.combine_btn.grid(
            row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Label(self, textvariable=self.status_var, foreground="#555").grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))

    def _update_fill_state(self):
        appending = self.append_var.get()
        self.fill_check.configure(state="normal" if appending else "disabled")
        self.key_entry.configure(state="normal" if appending and self.fill_var.get() else "disabled")

    def key_cols(self):
        return [k.strip() for k in self.key_var.get().split(",") if k.strip()]

    # ---------- settings ----------
    def load_settings(self):
        try:
            return json.loads(SETTINGS_FILE.read_text())
        except (OSError, ValueError):
            return {}

    def save_settings(self):
        data = {"output": self.output_var.get().strip(), "last_dir": self.last_dir,
                "fill_blanks": self.fill_var.get(), "match_on": self.key_var.get()}
        try:
            SETTINGS_FILE.write_text(json.dumps(data, indent=2))
        except OSError:
            pass

    def files(self):
        return list(self.file_list.get(0, tk.END))

    def add_files(self):
        paths = filedialog.askopenfilenames(title="Choose CSV files", filetypes=CSV_TYPES,
                                            initialdir=self.last_dir)
        existing = set(self.files())
        for path in paths:
            if path not in existing:
                self.file_list.insert(tk.END, path)
                existing.add(path)
        if paths:
            self.last_dir = os.path.dirname(paths[0])
            if not self.output_var.get():
                self.output_var.set(os.path.join(self.last_dir, "combined.csv"))
        self.status_var.set(f"{self.file_list.size()} file(s) selected.")

    def remove_selected(self):
        for index in reversed(self.file_list.curselection()):
            self.file_list.delete(index)
        self.status_var.set(f"{self.file_list.size()} file(s) selected.")

    def move_selected(self, step):
        selected = list(self.file_list.curselection())
        if not selected:
            return
        size = self.file_list.size()
        if (step < 0 and selected[0] == 0) or (step > 0 and selected[-1] == size - 1):
            return
        items = self.files()
        order = selected if step < 0 else reversed(selected)
        for i in order:
            items[i], items[i + step] = items[i + step], items[i]
        self.file_list.delete(0, tk.END)
        for item in items:
            self.file_list.insert(tk.END, item)
        for i in selected:
            self.file_list.selection_set(i + step)

    def clear_files(self):
        self.file_list.delete(0, tk.END)
        self.status_var.set("Add the CSV files you want to join.")

    def choose_output(self):
        path = filedialog.asksaveasfilename(title="Save combined CSV as",
                                            defaultextension=".csv", filetypes=CSV_TYPES,
                                            initialdir=self.last_dir,
                                            initialfile="combined.csv",
                                            confirmoverwrite=not self.append_var.get())
        if path:
            self.output_var.set(path)

    def combine(self):
        inputs = self.files()
        output = self.output_var.get().strip()
        if not inputs:
            messagebox.showwarning("Nothing to join", "Add at least one CSV file first.")
            return
        if not output:
            messagebox.showwarning("No output file", "Choose where to save the combined CSV.")
            return
        missing = [f for f in inputs if not os.path.exists(f)]
        if missing:
            messagebox.showerror("Missing files", "These files no longer exist:\n\n" + "\n".join(missing))
            return
        out_abs = os.path.abspath(output)
        if any(os.path.abspath(f) == out_abs for f in inputs):
            messagebox.showerror("Output is an input",
                                 "The output file is also one of the input files and would be overwritten.")
            return

        appending = (self.append_var.get() and os.path.exists(output)
                     and os.path.getsize(output) > 0)
        # When appending, the existing output's header is the one to match
        check = [output] + inputs if appending else inputs

        try:
            mismatched = header_mismatches(check)
        except StopIteration:
            messagebox.showerror("Empty file", "One of the input files is empty (no header row).")
            return
        except (OSError, UnicodeDecodeError) as exc:
            messagebox.showerror("Could not read files", str(exc))
            return
        filling = self.append_var.get() and self.fill_var.get()
        if filling and not self.key_cols():
            messagebox.showwarning("No columns to match on",
                                   "Enter the column(s) that identify a row, e.g. date, race_id, horse.")
            return
        if filling and mismatched:
            messagebox.showerror("Can't fill in blanks",
                                 f"Filling in blanks needs every file to have the same columns.\n\n"
                                 f"Different from {os.path.basename(check[0])}: "
                                 f"{', '.join(os.path.basename(f) for f, _ in mismatched)}\n\n"
                                 "Untick \"fill in blank cells\" to just append.")
            return

        if mismatched:
            first_name = os.path.basename(check[0])
            details = "\n".join(f"• {os.path.basename(f)}: {', '.join(h)}" for f, h in mismatched)
            if not messagebox.askyesno(
                    "Headers don't match",
                    f"These files have different headers from {first_name}\n"
                    f"({', '.join(read_header(check[0]))}):\n\n{details}\n\n"
                    "Their header rows will be dropped and their columns may not line up.\n"
                    "Combine anyway?",
                    icon=messagebox.WARNING):
                self.status_var.set("Cancelled: headers don't match.")
                return

        appending = self.append_var.get()
        keys = self.key_cols()
        self.save_settings()
        self.combine_btn.configure(state="disabled")
        self.status_var.set("Working… (large files can take a minute)")

        def work():
            try:
                if filling:
                    result = append_csv_files_filled(inputs, output, keys)
                elif appending:
                    added, skipped = append_csv_files(inputs, output)
                    result = (added, 0, skipped)
                else:
                    combine_csv_files(inputs, output)
                    result = None
                self._results.put(("done", result))
            except StopIteration:
                self._results.put(("error", ("Empty file", "One of the input files is empty (no header row).")))
            except (OSError, UnicodeDecodeError, ValueError, csv.Error) as exc:
                self._results.put(("error", ("Could not combine files", str(exc))))

        def finish(kind, payload):
            self.combine_btn.configure(state="normal")
            if kind == "error":
                self.status_var.set("Nothing changed.")
                messagebox.showerror(*payload)
                return
            if payload is None:
                self.status_var.set(f"Combined {len(inputs)} file(s) into {output}")
                messagebox.showinfo("Done", f"Combined {len(inputs)} file(s) into:\n{output}")
                return
            added, updated, skipped = payload
            summary = (f"Appended {added} new row(s) from {len(inputs)} file(s) to {output}; "
                       + (f"filled in blanks on {updated}; skipped {skipped} already complete."
                          if filling else f"skipped {skipped} already there."))
            self.status_var.set(summary)
            messagebox.showinfo("Done", summary)

        def poll():
            try:
                finish(*self._results.get_nowait())
            except queue.Empty:
                self.after(200, poll)

        threading.Thread(target=work, daemon=True).start()
        self.after(200, poll)

def main():
    root = tk.Tk()
    root.title("Join CSV Files")
    root.minsize(560, 360)
    app = JoinCsvApp(root)
    app.pack(fill="both", expand=True)
    root.mainloop()


if __name__ == "__main__":
    main()
