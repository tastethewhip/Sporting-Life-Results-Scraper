#!/usr/bin/env python
"""Tkinter front end for sl_results: pick a date range, scrape, browse the results."""

import logging
import os
import queue
import subprocess
import sys
import shutil
import threading
import json
import tkinter as tk
import webbrowser
from datetime import date, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import sl_results
from convert_gui import ConvertFrame
from csvtotable_gui import CsvToTableFrame
from export_dialog import RP_LAYOUT, ExportDialog
from football_gui import FootballFrame
from football_predict_gui import FootballPredictFrame
from help_window import TAB_TOPICS, HelpWindow
from join_csv_files import append_rows
from raceform_fill import fill_from_scrape, fill_times, scan_days
from join_csv_gui import JoinCsvApp
from parquet_viewer_gui import ParquetViewerFrame
from raceform_tk import RaceformTabs
from racecards_gui import RacecardsFrame
from winners_gui import WinnersFrame

try:  # personal Publish tab (Kaggle/GitHub upload); not in the public pack
    from publish_gui import PublishFrame
except ImportError:
    PublishFrame = None

from version import __version__

HERE = Path(__file__).resolve().parent
RACEFORM_CSV = HERE / "raceform" / "form_2015-present" / "form_2015-present" / "raceform.csv"
VIEW_CONFIG = Path.home() / ".config" / "atrs" / "gui_view.json"

RACE_COLS = [("date", "Date", 85), ("time", "Time", 50), ("course", "Course", 110),
             ("race_name", "Race", 300), ("distance", "Dist", 70), ("going", "Going", 100),
             ("runners", "Rnrs", 45), ("winner", "Winner", 150), ("sp", "SP", 55), ("video", "Video", 75)]
RUNNER_COLS = [("position", "Pos", 40), ("beaten", "Btn", 45), ("horse", "Horse", 150),
               ("horse_age", "Age", 40), ("weight", "Wgt", 50), ("official_rating", "OR", 40),
               ("jockey", "Jockey", 140), ("trainer", "Trainer", 140), ("sp", "SP", 55),
               ("status", "Status", 85), ("comment", "Comment", 400)]


class QueueHandler(logging.Handler):
    def __init__(self, q):
        super().__init__()
        self.q = q

    def emit(self, record):
        self.q.put(("log", self.format(record)))


class ResultsFrame(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)

        self.q = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.runners = {}  # race treeview iid -> runner rows
        self.races = {}  # race treeview iid -> race row

        handler = QueueHandler(self.q)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
        sl_results.log.addHandler(handler)
        sl_results.log.setLevel(logging.INFO)

        self._build_controls()
        self._build_results()
        self._build_log()
        self.after(100, self._poll)

    # --- layout -----------------------------------------------------------

    def _build_controls(self):
        f = ttk.Frame(self, padding=8)
        f.pack(fill="x")

        today = date.today()
        self.start_var = tk.StringVar(value=today.isoformat())
        self.end_var = tk.StringVar(value=today.isoformat())
        ttk.Label(f, text="From").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.start_var, width=12).grid(row=0, column=1, padx=(4, 12))
        ttk.Label(f, text="To").grid(row=0, column=2, sticky="w")
        ttk.Entry(f, textvariable=self.end_var, width=12).grid(row=0, column=3, padx=(4, 12))

        quick = ttk.Frame(f)
        quick.grid(row=0, column=4, columnspan=4, sticky="w")
        for label, back, span in [("Today", 0, 1), ("Yesterday", 1, 1), ("Last 7 days", 0, 7),
                                  ("Last 30 days", 0, 30)]:
            ttk.Button(quick, text=label, command=lambda b=back, s=span: self._set_range(b, s)
                       ).pack(side="left", padx=2)

        self.uk_ire_var = tk.BooleanVar(value=False)
        self.refresh_var = tk.BooleanVar(value=False)
        self.breeding_var = tk.BooleanVar(value=True)
        self.intl_pattern_var = tk.BooleanVar(value=True)
        self.delay_var = tk.DoubleVar(value=1.0)
        self.out_var = tk.StringVar(value=str(HERE / "data"))

        ttk.Checkbutton(f, text="UK & Ireland only", variable=self.uk_ire_var
                        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Checkbutton(f, text="Ignore cache", variable=self.refresh_var
                        ).grid(row=1, column=2, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Checkbutton(f, text="Get sire/dam (slower)", variable=self.breeding_var
                        ).grid(row=1, column=4, sticky="w", pady=(6, 0))
        dl = ttk.Frame(f)
        dl.grid(row=1, column=5, sticky="w", pady=(6, 0))
        ttk.Label(dl, text="Delay (s)").pack(side="left")
        ttk.Spinbox(dl, from_=0.5, to=10, increment=0.5, textvariable=self.delay_var, width=5
                    ).pack(side="left", padx=4)
        ttk.Checkbutton(f, text="Pattern/Listed only outside UK & IRE", variable=self.intl_pattern_var
                        ).grid(row=1, column=6, columnspan=2, sticky="w", pady=(6, 0))

        ttk.Label(f, text="Output").grid(row=2, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(f, textvariable=self.out_var).grid(row=2, column=1, columnspan=5, sticky="ew",
                                                     padx=(4, 4), pady=(6, 0))
        ttk.Button(f, text="Browse…", command=self._browse).grid(row=2, column=6, pady=(6, 0))
        ttk.Button(f, text="Open folder", command=self._open_folder).grid(row=2, column=7, pady=(6, 0))
        f.columnconfigure(5, weight=1)

        bar = ttk.Frame(self, padding=(8, 0, 8, 8))
        bar.pack(fill="x")
        self.start_btn = ttk.Button(bar, text="Scrape", command=self._start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(bar, text="Stop", command=self._stop, state="disabled")
        self.stop_btn.pack(side="left", padx=4)
        self.export_btn = ttk.Button(bar, text="Export CSV…", command=self._export, state="disabled")
        self.export_btn.pack(side="left")
        self.raceform_btn = ttk.Button(bar, text="Add to raceform.csv", command=self._add_to_raceform,
                                       state="disabled")
        self.raceform_btn.pack(side="left", padx=(4, 0))
        self.times_btn = ttk.Button(bar, text="Fill times & comments", command=self._fill_blanks)
        self.times_btn.pack(side="left", padx=(4, 0))
        self.watch_btn = ttk.Button(bar, text="Watch replay", command=self._watch, state="disabled")
        self.watch_btn.pack(side="left", padx=4)
        self.progress = ttk.Progressbar(bar, mode="determinate")
        self.progress.pack(side="left", fill="x", expand=True, padx=8)
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(bar, textvariable=self.status_var, width=30).pack(side="left")

    def _tree(self, parent, cols):
        frame = ttk.Frame(parent)
        tree = ttk.Treeview(frame, columns=[c for c, _, _ in cols], show="headings")
        for key, title, width in cols:
            tree.heading(key, text=title, command=lambda k=key, t=tree: self._sort(t, k, False))
            tree.column(key, width=width, stretch=key in ("race_name", "comment"))
        ys = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        xs = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        return frame, tree

    def _build_results(self):
        pane = ttk.PanedWindow(self, orient="vertical")
        pane.pack(fill="both", expand=True, padx=8)
        rf, self.race_tree = self._tree(pane, RACE_COLS)
        uf, self.runner_tree = self._tree(pane, RUNNER_COLS)
        pane.add(rf, weight=3)
        pane.add(uf, weight=2)
        self.race_tree.bind("<<TreeviewSelect>>", self._show_runners)
        self.race_tree.bind("<Double-1>", self._watch)
        self.race_tree.bind("<Button-3>", self._replay_menu)

    def _build_log(self):
        f = ttk.Frame(self, padding=8)
        f.pack(fill="x")
        self.log_text = tk.Text(f, height=6, state="disabled", wrap="none")
        ys = ttk.Scrollbar(f, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=ys.set)
        self.log_text.pack(side="left", fill="x", expand=True)
        ys.pack(side="left", fill="y")

    # --- actions ----------------------------------------------------------

    def _set_range(self, back, span):
        end = date.today() - timedelta(days=back)
        self.start_var.set((end - timedelta(days=span - 1)).isoformat())
        self.end_var.set(end.isoformat())

    def _browse(self):
        d = filedialog.askdirectory(initialdir=self.out_var.get())
        if d:
            self.out_var.set(d)

    def _open_folder(self):
        path = Path(self.out_var.get())
        path.mkdir(parents=True, exist_ok=True)
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        if sys.platform.startswith("win"):
            os.startfile(path)
        else:
            subprocess.Popen([opener, str(path)])

    def _start(self):
        try:
            start = date.fromisoformat(self.start_var.get().strip())
            end = date.fromisoformat(self.end_var.get().strip())
            delay = float(self.delay_var.get())
        except (ValueError, tk.TclError):
            messagebox.showerror("Invalid input", "Dates must be YYYY-MM-DD and delay a number.")
            return
        if start > end:
            messagebox.showerror("Invalid input", "'From' must not be after 'To'.")
            return
        if delay < 0.5:
            delay = 0.5  # stay polite to the site

        self.race_tree.delete(*self.race_tree.get_children())
        self.runner_tree.delete(*self.runner_tree.get_children())
        self.runners.clear()
        self.races.clear()
        self.export_btn.configure(state="disabled")
        self.raceform_btn.configure(state="disabled")
        self.watch_btn.configure(state="disabled")
        self.stop_event.clear()
        self.progress.configure(value=0, maximum=(end - start).days + 1)
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.status_var.set("Starting…")

        kwargs = dict(out=Path(self.out_var.get()), uk_ire=self.uk_ire_var.get(), delay=delay,
                      refresh=self.refresh_var.get(), breeding=self.breeding_var.get(),
                      intl_pattern=self.intl_pattern_var.get(),
                      stop=self.stop_event,
                      on_race=lambda r, u: self.q.put(("race", (r, u))),
                      on_day=lambda i, n, d: self.q.put(("day", (i, n, d))))
        self.worker = threading.Thread(target=self._run, args=(start, end), kwargs=kwargs, daemon=True)
        self.worker.start()

    def _run(self, start, end, **kwargs):
        try:
            paths = sl_results.scrape(start, end, **kwargs)
            self.q.put(("done", paths))
        except Exception as e:  # surface anything unexpected in the GUI
            self.q.put(("error", str(e)))

    def _stop(self):
        self.stop_event.set()
        self.stop_btn.configure(state="disabled")
        self.status_var.set("Stopping…")

    def _export(self):
        ExportDialog(self.winfo_toplevel(), self._rows_for, self.out_var.get())

    def _add_to_raceform(self):
        """Append the scraped runners to raceform.csv in its Racing Post layout (= Export CSV's
        "RP layout" with non-runners left out), skipping rows that are already there."""
        header = [h for _, h in RP_LAYOUT]
        rows = [[r.get(field) if field else None for field, _ in RP_LAYOUT]
                for r in self._rows_for("Runners") if r.get("status") not in sl_results.NON_RUNNER]
        if not rows:
            messagebox.showerror("No data", "Scrape some results first.")
            return
        if not messagebox.askyesno("Add to raceform.csv",
                                   f"Append {len(rows)} runner(s) to\n{RACEFORM_CSV}?\n\n"
                                   "Runners already in it (same date, race and horse) aren't added again,\n"
                                   "but any of their blank details (comment, rating…) are filled in."):
            return
        self.raceform_btn.configure(state="disabled")
        self.times_btn.configure(state="disabled")
        self.start_btn.configure(state="disabled")
        self.status_var.set("Adding to raceform.csv…")

        def work():
            try:
                self.q.put(("raceform_done", append_rows(header, rows, RACEFORM_CSV,
                                                            key_cols=["date", "race_id", "horse"],
                                                            fill_blanks=True)))
            except Exception as e:  # any failure must re-enable the buttons and say why
                self.q.put(("raceform_error", str(e) if isinstance(e, (OSError, ValueError))
                            else f"{type(e).__name__}: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _fill_blanks(self):
        """For the From–To days: re-scrape days that have blank comments in raceform.csv and fill
        them in, then fill blank runner times. Only blank cells change; no rows are added."""
        try:
            start = date.fromisoformat(self.start_var.get().strip())
            end = date.fromisoformat(self.end_var.get().strip())
            delay = max(float(self.delay_var.get()), 0.5)
        except (ValueError, tk.TclError):
            messagebox.showerror("Invalid input", "Dates must be YYYY-MM-DD and delay a number.")
            return
        if start > end:
            messagebox.showerror("Invalid input", "'From' must not be after 'To'.")
            return
        if not messagebox.askyesno(
                "Fill times & comments",
                f"For {start} to {end}, in\n{RACEFORM_CSV}:\n\n"
                "• Races with blank comments are fetched again from Sporting Life (ignoring the "
                "cache) and blank details filled in.\n"
                "• Blank runner times are worked out from the winner's time and distance beaten.\n\n"
                "Only blank cells are filled; no rows are added and nothing is overwritten. "
                "Foreign races often never get comments, so some will stay blank."):
            return
        self.stop_event.clear()
        for b in (self.times_btn, self.raceform_btn, self.start_btn):
            b.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.status_var.set("Looking for blank comments…")
        self.progress.configure(value=0, maximum=1)

        def work():
            try:
                present, days = scan_days(RACEFORM_CSV, start, end)
                n = (end - start).days + 1
                absent = [d.isoformat() for d in (start + timedelta(i) for i in range(n))
                          if d.isoformat() not in present]
                if not present:
                    self.q.put(("fill_empty", (start, end)))
                    return
                if absent:
                    self.q.put(("log", "No rows in raceform.csv for " + ", ".join(absent)
                                + "; nothing can be filled for those days"))
                self.q.put(("log", f"{len(days)} day(s) with blank comments between {start} and {end}"))
                comments = updated = done = 0
                if days:
                    comments, updated, done = fill_from_scrape(
                        RACEFORM_CSV, days, stop=self.stop_event,
                        on_day=lambda i, n, d, k: self.q.put(("fill_day", (i, n, f"{d} ({k} race(s))"))),
                        delay=delay)
                self.q.put(("fill_day", (None, None, "Filling race times…")))
                times, _ = fill_times(RACEFORM_CSV)
                self.q.put(("fill_done", (len(days), done, comments, updated, times, absent)))
            except Exception as e:  # report anything (network, file) in the GUI
                self.q.put(("raceform_error", str(e)))
        threading.Thread(target=work, daemon=True).start()

    def _on_fill_day(self, payload):
        i, n, d = payload
        if i is None:
            self.status_var.set(d)
            return
        self.progress.configure(value=i, maximum=n)
        self.status_var.set(f"Re-checking day {i + 1}/{n}: {d}")

    def _on_fill_done(self, result):
        days, done, comments, updated, times, absent = result
        stopped = self.stop_event.is_set()
        parts = [f"Re-checked {done} of {days} day(s) with blank comments" + (" (stopped early)" if stopped else ""),
                 f"filled {comments} comment(s) ({updated} runner(s) got new details)",
                 f"filled {times} runner time(s)"]
        msg = "; ".join(parts) + "."
        self.progress.configure(value=self.progress["maximum"])
        self._on_raceform_finish(msg)
        if absent:
            messagebox.showwarning("Fill times & comments",
                                   msg + "\n\nraceform.csv has no rows for " + ", ".join(absent)
                                   + ", so nothing was filled for those days. If you've scraped "
                                   "them, click 'Add to raceform.csv' first, then fill again.")
        else:
            messagebox.showinfo("Fill times & comments", msg)

    def _on_fill_empty(self, payload):
        start, end = payload
        span = str(start) if start == end else f"{start} to {end}"
        msg = f"raceform.csv has no rows for {span}; nothing filled."
        self.progress.configure(value=0)
        self._on_raceform_finish(msg)
        messagebox.showwarning("Fill times & comments",
                               f"raceform.csv has no rows for {span}, so there is nothing to fill.\n\n"
                               "Fill times & comments only fills blanks in rows already in the file. "
                               "Scrape those results, click 'Add to raceform.csv', then fill again.")

    def _on_raceform_done(self, result):
        added, updated, skipped = result
        msg = (f"Added {added} row(s) to raceform.csv, filled in missing details on {updated}, "
               f"skipped {skipped} already complete.")
        self._on_raceform_finish(msg)
        messagebox.showinfo("raceform.csv updated", msg)

    def _on_raceform_error(self, msg):
        self._on_raceform_finish("raceform.csv not updated")
        messagebox.showerror("Could not update raceform.csv", msg)

    def _on_raceform_finish(self, status):
        self.raceform_btn.configure(state="normal" if self.races else "disabled")
        self.times_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.start_btn.configure(state="normal")
        self.status_var.set(status)
        self._on_log(status)

    def _rows_for(self, dataset):
        order = self.race_tree.get_children()  # export in the order currently shown
        if dataset == "Races":
            return [self.races[i] for i in order]
        return [{**self.races[i], **r} for i in order for r in self.runners[i]]

    def _show_runners(self, _event=None):
        self.runner_tree.delete(*self.runner_tree.get_children())
        sel = self.race_tree.selection()
        if not sel:
            return
        for row in self.runners.get(sel[0], []):
            self.runner_tree.insert("", "end", values=[_fmt(row.get(c)) for c, _, _ in RUNNER_COLS])

    def _watch(self, _event=None):
        """Play the selected race's replay.

        Racing TV replays are public mp4s, played from the race's start in VLC or ffplay
        (or the browser if neither is installed). Since 26 Nov 2026 Sporting Life gives only
        Timeform replays, which need a Sporting Life (Sky Bet) login; for UK, Irish and UAE
        races those open the race's replay page on racingtv.com instead (Racing TV login,
        a free one will do), otherwise the Sporting Life result page. At The Races replays
        open the race on attheraces.com, whose player uses your ATR login in the browser.
        Anything else opens the Sporting Life result page. Right-click a race to choose.
        """
        sel = self.race_tree.selection()
        if not sel:
            return
        race = self.races[sel[0]]
        url = race.get("video_url")
        if url:
            src, _, frag = url.partition("#t=")
            start, _, stop = frag.partition(",")
            self._play(race, src, start, stop, fallback=url)
            return
        if not race.get("video"):
            messagebox.showinfo("No replay", "Sporting Life has no video for this race.")
            return
        if race.get("video") in ("Timeform", "?"):
            rtv = self._rtv_link(race)
            webbrowser.open(rtv or race["page_url"])  # Racing TV, else Sporting Life's player
            return
        webbrowser.open(race.get("atr_url") or race["page_url"])

    @staticmethod
    def _rtv_link(race):
        """The race's Racing TV replay page, for UK, Irish and UAE races (else None)."""
        if race.get("country") not in sl_results.RTV_COUNTRIES:
            return None
        return sl_results.rtv_url(race.get("course"), race.get("date"), race.get("time"))

    def _replay_menu(self, event):
        """Right-click a race: choose where to watch its replay."""
        iid = self.race_tree.identify_row(event.y)
        if not iid:
            return
        self.race_tree.selection_set(iid)
        race = self.races[iid]
        menu = tk.Menu(self, tearoff=False)
        if race.get("video_url"):
            menu.add_command(label="Play Racing TV replay (VLC)", command=self._watch)
        rtv = self._rtv_link(race) or sl_results.rtv_url(race.get("course"), race.get("date"),
                                                         race.get("time"))
        atr = race.get("atr_url") or sl_results.atr_url(race.get("course"), race.get("date"),
                                                        race.get("time"))
        for label, url in (("Replay on Racing TV", rtv), ("Replay on At The Races", atr),
                           ("Sporting Life result page", race.get("page_url"))):
            menu.add_command(label=label, command=lambda u=url: webbrowser.open(u),
                             state="normal" if url else "disabled")
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _play(self, race, src, start, stop, fallback):
        """Play src from start to stop (seconds, as strings, may be empty) in VLC or ffplay."""
        title = f"{race.get('time') or ''} {race.get('course') or ''} – {race.get('race_name') or ''}"
        if shutil.which("vlc"):
            cmd = ["vlc", "--play-and-exit", f"--meta-title={title}"]
            if start:
                cmd.append(f"--start-time={start}")
            if stop:
                cmd.append(f"--stop-time={stop}")
            cmd.append(src)
        elif shutil.which("ffplay"):
            cmd = ["ffplay", "-autoexit", "-window_title", title, src]
            if start:
                cmd[1:1] = ["-ss", start] + (["-t", str(float(stop) - float(start))] if stop else [])
        else:
            webbrowser.open(fallback)  # browsers honour the #t= fragment
            return
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _sort(self, tree, col, reverse):
        def key(iid):
            v = tree.set(iid, col)
            try:
                return (0, float(v))
            except ValueError:
                return (1, v.lower())
        items = sorted(tree.get_children(""), key=key, reverse=reverse)
        for i, iid in enumerate(items):
            tree.move(iid, "", i)
        tree.heading(col, command=lambda: self._sort(tree, col, not reverse))

    # --- worker -> UI -----------------------------------------------------

    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                getattr(self, f"_on_{kind}")(payload)
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _on_log(self, msg):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _on_day(self, payload):
        i, n, d = payload
        self.progress.configure(value=i)
        self.status_var.set(f"Day {i + 1}/{n}: {d}")

    def _on_race(self, payload):
        race, runners = payload
        winner = next((r for r in runners if r.get("position") == 1), {})
        values = {**race, "winner": winner.get("horse"), "sp": winner.get("sp")}
        iid = self.race_tree.insert("", "end", values=[_fmt(values.get(c)) for c, _, _ in RACE_COLS])
        self.runners[iid] = runners
        self.races[iid] = race

    def _finish(self, status):
        self.progress.configure(value=self.progress["maximum"])
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.export_btn.configure(state="normal" if self.races else "disabled")
        self.raceform_btn.configure(state="normal" if self.races else "disabled")
        self.watch_btn.configure(state="normal" if self.races else "disabled")
        self.status_var.set(status)

    def _on_done(self, paths):
        n = len(self.race_tree.get_children())
        self._finish(("Stopped" if self.stop_event.is_set() else "Done") + f" – {n} races")
        self._on_log(f"Saved {paths[0].name} and {paths[1].name}")

    def _on_error(self, msg):
        self._finish("Error")
        messagebox.showerror("Scrape failed", msg)


def _fmt(v):
    return "" if v is None else v


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Sporting Life Results Scraper {__version__}")
        self.geometry("1300x800")
        self.minsize(800, 500)

        tabs = ttk.Notebook(self)
        tabs.pack(fill="both", expand=True)
        self.results = ResultsFrame(tabs)
        tabs.add(self.results, text="Scrape results")
        tabs.add(RacecardsFrame(tabs), text="Racecards")
        tabs.add(WinnersFrame(tabs), text="Probable winners")
        tabs.add(FootballFrame(tabs), text="Football")
        tabs.add(FootballPredictFrame(tabs), text="Football predictions")
        tabs.add(JoinCsvApp(tabs), text="Join CSV files")
        tabs.add(CsvToTableFrame(tabs), text="CSV to table")
        tabs.add(ConvertFrame(tabs), text="Convert data")
        tabs.add(ParquetViewerFrame(tabs, initial_dir=HERE / "raceform"), text="Parquet viewer")
        self.raceform = RaceformTabs(self, tabs)
        self.raceform.rescrape = self._rescrape_days
        if PublishFrame:
            tabs.add(PublishFrame(tabs), text="Publish")
        self.tabs = tabs
        self._build_view_menu()
        self._build_help_menu()

    def _rescrape_days(self, days):
        """From the CSV Viewer's blank cell dates: set From/To on Scrape results to the first and
        last chosen date and run Fill times & comments (which asks before doing anything)."""
        r = self.results
        if str(r.times_btn["state"]) == "disabled":
            messagebox.showinfo("Rescrape selected",
                                "Scrape results is busy. Wait for it to finish, then try again.")
            return
        r.start_var.set(days[0])
        r.end_var.set(days[-1])
        self.tabs.add(r)          # un-hides it if hidden in the View menu
        self.tabs.select(r)
        self.update_idletasks()
        r._fill_blanks()

    def _read_view_config(self):
        try:
            cfg = json.loads(VIEW_CONFIG.read_text())
            return cfg if isinstance(cfg, dict) else {}
        except (OSError, ValueError):
            return {}

    def _build_view_menu(self):
        cfg = self._read_view_config()
        default = cfg.get("default") if isinstance(cfg.get("default"), dict) else None
        # Start in the saved default view if there is one, else as the tabs were last left.
        hidden = set((default or cfg).get("hidden", []))

        menubar = tk.Menu(self)
        view = tk.Menu(menubar, tearoff=False)
        menubar.add_cascade(label="View", menu=view)
        self.config(menu=menubar)

        self._tab_vars = {}
        for tab_id in self.tabs.tabs():
            name = self.tabs.tab(tab_id, "text")
            var = tk.BooleanVar(value=name not in hidden)
            self._tab_vars[tab_id] = (name, var)
            view.add_checkbutton(label=name, variable=var,
                                 command=lambda t=tab_id: self._toggle_tab(t))
            if name in hidden:
                self.tabs.hide(tab_id)
        view.add_separator()
        view.add_command(label="Show all tabs", command=self._show_all_tabs)
        view.add_separator()
        view.add_command(label="Save current view as default", command=self._save_default_view)
        view.add_command(label="Restore default view", command=self._restore_default_view)
        view.add_command(label="Clear default view", command=self._clear_default_view)
        self._view_menu = view
        self._update_default_menu(default is not None)
        # Tabs can be re-shown by code (e.g. opening a file selects its tab); keep the menu in step.
        self.tabs.bind("<<NotebookTabChanged>>", self._sync_view_menu, add="+")
        if default:
            self._apply_window_view(default)

    def _update_default_menu(self, has_default):
        state = "normal" if has_default else "disabled"
        self._view_menu.entryconfigure("Restore default view", state=state)
        self._view_menu.entryconfigure("Clear default view", state=state)

    def _is_zoomed(self):
        try:
            return self.state() == "zoomed" or bool(self.attributes("-zoomed"))
        except tk.TclError:
            return False

    def _set_zoomed(self, zoomed):
        try:
            self.state("zoomed" if zoomed else "normal")  # Windows / macOS
        except tk.TclError:
            try:
                self.attributes("-zoomed", zoomed)  # X11
            except tk.TclError:
                pass

    def _apply_window_view(self, view):
        geometry = view.get("geometry")
        if geometry:
            try:
                self.geometry(geometry)
            except tk.TclError:
                pass
        self._set_zoomed(bool(view.get("zoomed")))
        name = view.get("tab")
        for tab_id, (tab_name, var) in self._tab_vars.items():
            if tab_name == name and var.get():
                self.tabs.select(tab_id)
                break

    def _save_default_view(self):
        current = self.tabs.select()
        zoomed = self._is_zoomed()
        if zoomed:  # store the un-maximised size so restoring the default still has a sensible one
            self._set_zoomed(False)
            self.update_idletasks()
        geometry = self.geometry()
        if zoomed:
            self._set_zoomed(True)
        default = {
            "hidden": [name for name, var in self._tab_vars.values() if not var.get()],
            "tab": self.tabs.tab(current, "text") if current else None,
            "geometry": geometry,
            "zoomed": zoomed,
        }
        cfg = self._read_view_config()
        cfg["default"] = default
        if self._write_view_config(cfg):
            self._update_default_menu(True)
            messagebox.showinfo("Default view", "The current view will be used each time the program starts.",
                                parent=self)

    def _restore_default_view(self):
        default = self._read_view_config().get("default")
        if not isinstance(default, dict):
            self._update_default_menu(False)
            return
        hidden = set(default.get("hidden", []))
        for tab_id, (name, var) in self._tab_vars.items():
            show = name not in hidden
            var.set(show)
            if show:
                self.tabs.add(tab_id)
            else:
                self.tabs.hide(tab_id)
        self._apply_window_view(default)
        self._save_view()

    def _clear_default_view(self):
        cfg = self._read_view_config()
        cfg.pop("default", None)
        if self._write_view_config(cfg):
            self._update_default_menu(False)

    def _write_view_config(self, cfg):
        try:
            VIEW_CONFIG.parent.mkdir(parents=True, exist_ok=True)
            VIEW_CONFIG.write_text(json.dumps(cfg, indent=2))
            return True
        except OSError as e:
            messagebox.showerror("View", f"Could not save {VIEW_CONFIG}:\n{e}", parent=self)
            return False

    def _build_help_menu(self):
        menubar = self.nametowidget(self["menu"])
        help_menu = tk.Menu(menubar, tearoff=False)
        menubar.add_cascade(label="Help", menu=help_menu)
        help_menu.add_command(label="Help for this tab", accelerator="F1", command=self._help_for_tab)
        help_menu.add_command(label="Help contents", command=lambda: HelpWindow.show(self, "Getting started"))
        help_menu.add_separator()
        for title in ("Daily routine", "Filling in blanks", "Add to raceform.csv",
                      "raceform.csv explained", "footieform.csv explained", "Files and folders",
                      "Keyboard shortcuts", "Troubleshooting"):
            help_menu.add_command(label=title, command=lambda t=title: HelpWindow.show(self, t))
        help_menu.add_separator()
        help_menu.add_command(label="About", command=lambda: HelpWindow.show(self, "About"))
        self.bind_all("<F1>", lambda e: self._help_for_tab())

    def _help_for_tab(self):
        current = self.tabs.select()
        name = self.tabs.tab(current, "text") if current else ""
        HelpWindow.show(self, TAB_TOPICS.get(name, "Getting started"))

    def _toggle_tab(self, tab_id):
        if self._tab_vars[tab_id][1].get():
            self.tabs.add(tab_id)  # restores a hidden tab in its original position
        else:
            self.tabs.hide(tab_id)
        self._save_view()

    def _show_all_tabs(self):
        for tab_id, (_, var) in self._tab_vars.items():
            var.set(True)
            self.tabs.add(tab_id)
        self._save_view()

    def _sync_view_menu(self, _event=None):
        changed = False
        for tab_id, (_, var) in self._tab_vars.items():
            shown = self.tabs.tab(tab_id, "state") != "hidden"
            if var.get() != shown:
                var.set(shown)
                changed = True
        if changed:
            self._save_view()

    def _save_view(self):
        cfg = self._read_view_config()  # keep the saved default alongside the last-used tabs
        cfg["hidden"] = [name for name, var in self._tab_vars.values() if not var.get()]
        try:
            VIEW_CONFIG.parent.mkdir(parents=True, exist_ok=True)
            VIEW_CONFIG.write_text(json.dumps(cfg, indent=2))
        except OSError:
            pass


if __name__ == "__main__":
    App().mainloop()
