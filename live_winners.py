#!/usr/bin/env python
"""Today's horse racing winners from Sporting Life, newest first, auto-refreshing every 2 minutes.

One request per refresh: the day's results page (/racing/results/<date>) already lists each
race's placed horses (Sporting Life's place terms: 1 to 4 places by field size and race type),
so no per-race pages are fetched. An "F" after a price marks the favourite.

    python live_winners.py
Double-click a race to open its Sporting Life result page.
"""

import logging
import threading
import tkinter as tk
import webbrowser
from datetime import date, datetime
from tkinter import ttk

import sl_results as sl

REFRESH_SECS = 120

COLS = [("time", "Off", 55), ("course", "Course", 120), ("winner", "Winner", 180),
        ("sp", "SP", 60), ("second", "2nd", 190), ("third", "3rd", 190),
        ("fourth", "4th", 190), ("runners", "Rnrs", 45), ("race", "Race", 380)]


def horse_text(h):
    """'Name (11/4)', with 'F' after the price for the favourite; blank when unplaced."""
    if not h:
        return ""
    sp = (h.get("odds") or "") + ("F" if h.get("favourite") else "")
    return f"{h.get('name', '')} ({sp})" if sp else h.get("name", "")


def winners(day, uk_ire_only):
    """Return result rows for every race on `day` that has a winner, newest off time first."""
    pp = sl.Client(delay=0).page_props(f"/racing/results/{day.isoformat()}")
    rows = []
    for meeting in pp.get("meetings") or []:
        ms = meeting["meeting_summary"]
        if uk_ire_only and ms["course"].get("country", {}).get("long_name") not in sl.UK_IRE:
            continue
        for r in meeting.get("races") or []:
            placed = {h.get("position"): h for h in r.get("top_horses") or []}
            win = placed.get(1)
            if not win:
                continue
            off_utc = r.get("off_time") or r.get("time") or ""
            rows.append({
                "id": r["race_summary_reference"]["id"],
                "sort": f"{r['date']} {off_utc}",
                "path": sl.race_path(r),
                "time": sl.uk_time(r["date"], off_utc)[:5],
                "course": r.get("course_name", ""),
                "winner": win.get("name", ""),
                "sp": (win.get("odds") or "") + ("F" if win.get("favourite") else ""),
                "second": horse_text(placed.get(2)),
                "third": horse_text(placed.get(3)),
                "fourth": horse_text(placed.get(4)),
                "runners": r.get("ride_count") or "",
                "race": r.get("name", ""),
            })
    rows.sort(key=lambda x: x["sort"], reverse=True)
    return rows


class App:
    def __init__(self, root):
        self.root = root
        self.seen = None          # race ids shown so far today; None until the first load
        self.day = None
        self.busy = False
        self.countdown = 0
        self.paths = {}

        root.title("Today's Winners - Sporting Life")
        root.geometry("1300x700")

        top = ttk.Frame(root, padding=6)
        top.pack(fill="x")
        self.title = ttk.Label(top, font=("TkDefaultFont", 14, "bold"))
        self.title.pack(side="left")
        ttk.Button(top, text="Refresh now", command=self.refresh).pack(side="right")
        self.uk_ire = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="UK & Ireland only", variable=self.uk_ire,
                        command=self.refresh).pack(side="right", padx=10)

        frame = ttk.Frame(root)
        frame.pack(fill="both", expand=True, padx=6)
        self.tree = ttk.Treeview(frame, columns=[c[0] for c in COLS], show="headings")
        for key, head, width in COLS:
            self.tree.heading(key, text=head)
            self.tree.column(key, width=width, anchor="w", stretch=key == "race")
        sb = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("new", background="#fff3a0")
        self.tree.bind("<Double-1>", self.open_race)

        self.status = ttk.Label(root, padding=6, anchor="w")
        self.status.pack(fill="x")

        self.refresh()
        self.tick()

    def tick(self):
        """Once a second: count down and refresh when it reaches zero."""
        if not self.busy:
            self.countdown -= 1
            if self.countdown <= 0:
                self.refresh()
            else:
                self.status.configure(text=f"{self.last_msg}   |   next refresh in {self.countdown}s")
        self.root.after(1000, self.tick)

    def refresh(self):
        if self.busy:
            return
        self.busy = True
        self.status.configure(text="Fetching results from Sporting Life...")
        day, uk = date.today(), self.uk_ire.get()
        threading.Thread(target=self._fetch, args=(day, uk), daemon=True).start()

    def _fetch(self, day, uk):
        try:
            rows, err = winners(day, uk), None
        except Exception as e:  # network trouble: keep the old table, try again next cycle
            rows, err = None, e
        self.root.after(0, self._show, day, rows, err)

    def _show(self, day, rows, err):
        self.busy = False
        self.countdown = REFRESH_SECS
        now = datetime.now().strftime("%H:%M:%S")
        if err is not None:
            self.last_msg = f"Refresh failed at {now}: {err}"
            self.status.configure(text=self.last_msg)
            return
        if day != self.day:       # new day (or first load): nothing counts as new
            self.day, self.seen = day, None
        self.title.configure(text=f"Winners for {day:%A %d %B %Y}")
        new_ids = set() if self.seen is None else {r["id"] for r in rows} - self.seen
        self.seen = (self.seen or set()) | {r["id"] for r in rows}

        self.tree.delete(*self.tree.get_children())
        self.paths = {}
        for r in rows:
            iid = str(r["id"])
            self.paths[iid] = r["path"]
            self.tree.insert("", "end", iid=iid, values=[r[c[0]] for c in COLS],
                             tags=("new",) if r["id"] in new_ids else ())
        extra = f", {len(new_ids)} new (highlighted)" if new_ids else ""
        self.last_msg = f"{len(rows)} winners{extra}   |   updated {now}"
        self.status.configure(text=self.last_msg)

    def open_race(self, _event):
        iid = self.tree.focus()
        if iid in self.paths:
            webbrowser.open(sl.BASE + self.paths[iid])


def main():
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
