"""Football tab for gui.py: live scores and historical results from ESPN (football.py), with
Scottish League One and Two from SportAPI (sportapi.py) or football-data.co.uk (football_data.py)."""
import queue
import threading
import time
import tkinter as tk
import webbrowser
from datetime import date, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import football as fb
import football_data as fdata
import football_model as fmodel
import sportapi
from help_window import TAB_TOPICS, topic

HERE = Path(__file__).resolve().parent
FLASH_SECS = 300        # a changed score stays highlighted this long
ASK_ABOVE = 1000        # ask before making more than this many uncached requests
REQS_PER_SEC = 4        # roughly what ESPN gives with 8 at once (for the estimate)

COLS = [("date", "Date", 90), ("time", "KO", 50), ("league", "League", 150), ("status", "Status", 70),
        ("home", "Home", 170), ("score", "Score", 105), ("away", "Away", 170),
        ("scorers", "Scorers", 420), ("red_cards", "Red cards", 180)]

topic("""
# Football
Live football scores, fixtures and historical results from ESPN (free, no account needed),
for the UK leagues and cups, the European competitions and the big European leagues.

## Getting scores
1. Choose the days with **From** / **To** or a quick button (**Today**, **Yesterday**,
   **Last 7 days**, **Last 30 days**, **This season**: 1 August to today).
2. Choose the competitions under **Leagues** (the UK leagues and cups and the European cups are
   ticked to start with; **Default** and **None** reset the ticks).
3. Press **Fetch**. Each game shows its kick-off time, the minute (green) while it is being
   played, HT, or FT, with the scorers (pen = penalty, og = own goal) and any red cards.

Double-click a game to open its ESPN match page with line-ups and statistics.
Click a column heading to sort by it.

## Following live games
Tick **Auto-refresh** to fetch again every so many seconds. A score that changes is shown on
a yellow background for 5 minutes and the computer beeps. **Live only** hides every game that
isn't being played right now; **Team** shows only games with a team whose name contains
what you type (e.g. celtic, man u).

## Scottish League One and League Two
ESPN stopped listing these two leagues in September 2025. They can come from two other places:
- **SportAPI** (sportapi.ai), if you give the program a key: live scores, scorers, red cards and
  the current table. Scores change about once a minute. It has games from August 2025.
- **football-data.co.uk**, if there is no key or SportAPI can't be reached: fixtures for the next
  few days, and results (with the half-time score) a day or two after the games. There are no
  live scores, scorers or red cards.

To get live scores:
1. Make a free account at sportapi.ai and create a key there (no card is needed).
2. Press **SportAPI key…**, paste the key and press OK.
3. Press **Fetch**. If the key doesn't work, the reason is in the box at the bottom of the tab.

The free account allows 1,000 requests a day and 7,000 a month. Following a Saturday afternoon
with **Auto-refresh** uses a few hundred at most. Scorers are asked for when a score changes and
otherwise every 10 minutes, so a red card can take that long to show. If the day's requests run
low, scores carry on without scorers; if they run out, football-data is used until
midnight (UTC).

> The key is only needed for live scores in these two leagues. Every other league, and everything
> else in the program, works without one. None comes with the program, so you need your own. SportAPI doesn't allow keys to be
> shared, and allows one free account per person.

Keep your key to yourself. It is saved in your home folder, not the program folder. To remove it,
press **SportAPI key…** and OK with the box empty.

Double-clicking one of these games opens the league's page on spfl.co.uk: results for
a finished game, fixtures for one still to come, Match Day for one being played.
**Add to footieform.csv** adds them too, matched by date and teams.

## Historical results
ESPN has results back to about 2001 for the English and Scottish leagues. Pick a long range
(e.g. **This season**, or From 2024-08-01 To 2025-05-31) and **Fetch**: ESPN gives one day per
request, so a season of one league is about 300 requests, roughly a minute or two.
Finished days are kept in **data/football_cache**, so fetching them again is instant.
**Ignore cache** fetches everything from ESPN again.

> More than about 1,000 requests not already in the cache (e.g. every default league for a
> whole season) asks first and says roughly how long it will take.

**Add to footieform.csv** adds the finished games fetched (all of them, whatever the Team /
Live only filters show) to **data/footieform.csv**, the results file [[Football predictions]] is
built from. Games already in it (same ESPN game id) aren't added again, a fixture saved before
it was played gets its score filled in, and games not yet finished or postponed are left out.
To keep it up to date, fetch the days since you last added (or **Last 7 days**) and add them.

**Export CSV…** saves the games shown (after the Team / Live only filters) with date, kick-off,
league, status, teams, score, penalties, scorers, red cards, venue, attendance and the ESPN link.

## League tables
Choose a league next to **League table** and press the button for the current table. Without a
SportAPI key, the Scottish League One and Two tables are worked out from football-data's results,
so they can be a day or two behind and don't include points deductions.

## From a terminal
The same is available as a command, **scores** (football.py):
- scores (today), scores -w (watch, refreshing every minute), scores --live, scores -T rangers
- scores -d yesterday, scores -t spl (table), scores --leagues (the league names)
- scores --from 2025-08-01 --to 2026-05-31 -l epl --csv epl.csv (a season to CSV)
""", after="Probable winners")
TAB_TOPICS["Football"] = "Football"


def season_start(today=None):
    today = today or date.today()
    return date(today.year if today.month >= 7 else today.year - 1, 8, 1)


class FootballFrame(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.q = queue.Queue()
        self.stop_flag = False
        self.worker = None
        self.games = []           # parsed games from the last fetch
        self.prev_scores = None   # espn id -> (home, away) from the fetch before, for GOAL flashes
        self.flashes = {}         # espn id -> time its score changed
        self.by_iid = {}
        self.refresh_job = None
        self.sort = ("date", False)

        self._build_controls()
        self._build_results()
        self._build_log()
        self.after(100, self._poll)

    # --- layout -----------------------------------------------------------

    def _build_controls(self):
        f = ttk.Frame(self, padding=8)
        f.pack(fill="x")
        today = date.today().isoformat()
        self.start_var = tk.StringVar(value=today)
        self.end_var = tk.StringVar(value=today)
        ttk.Label(f, text="From").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.start_var, width=12).grid(row=0, column=1, padx=(4, 12))
        ttk.Label(f, text="To").grid(row=0, column=2, sticky="w")
        ttk.Entry(f, textvariable=self.end_var, width=12).grid(row=0, column=3, padx=(4, 12))
        quick = ttk.Frame(f)
        quick.grid(row=0, column=4, columnspan=6, sticky="w")
        for label, fn in [("Today", lambda: self._set_range(0, 1)),
                          ("Yesterday", lambda: self._set_range(1, 1)),
                          ("Last 7 days", lambda: self._set_range(0, 7)),
                          ("Last 30 days", lambda: self._set_range(0, 30)),
                          ("This season", self._this_season)]:
            ttk.Button(quick, text=label, command=fn).pack(side="left", padx=2)

        # leagues: a drop-down menu of tick boxes
        self.league_vars = {a: tk.BooleanVar(value=a in fb.DEFAULT) for a in fb.LEAGUES}
        self.league_btn = ttk.Menubutton(f, width=16)
        menu = tk.Menu(self.league_btn, tearoff=False)
        menu.add_command(label="Default", command=lambda: self._set_leagues(fb.DEFAULT))
        menu.add_command(label="None", command=lambda: self._set_leagues([]))
        menu.add_separator()
        for a, (_, name) in fb.LEAGUES.items():
            menu.add_checkbutton(label=name, variable=self.league_vars[a], command=self._league_label)
        self.league_btn["menu"] = menu
        self.league_btn.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self._league_label()

        self.nocache_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="Ignore cache", variable=self.nocache_var
                        ).grid(row=1, column=2, columnspan=2, sticky="w", pady=(6, 0))
        opts = ttk.Frame(f)
        opts.grid(row=1, column=4, columnspan=6, sticky="w", pady=(6, 0))
        ttk.Label(opts, text="Team").pack(side="left")
        self.team_var = tk.StringVar()
        ttk.Entry(opts, textvariable=self.team_var, width=16).pack(side="left", padx=(4, 12))
        self.team_var.trace_add("write", lambda *_: self._fill())
        self.live_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(opts, text="Live only", variable=self.live_var, command=self._fill
                        ).pack(side="left", padx=(0, 12))
        self.auto_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(opts, text="Auto-refresh every", variable=self.auto_var,
                        command=self._auto_changed).pack(side="left")
        self.every_var = tk.IntVar(value=60)
        ttk.Spinbox(opts, from_=20, to=600, increment=10, textvariable=self.every_var, width=5
                    ).pack(side="left", padx=4)
        ttk.Label(opts, text="seconds").pack(side="left")

        bar = ttk.Frame(self, padding=(8, 0, 8, 8))
        bar.pack(fill="x")
        self.fetch_btn = ttk.Button(bar, text="Fetch", command=self._fetch)
        self.fetch_btn.pack(side="left")
        self.stop_btn = ttk.Button(bar, text="Stop", command=self._stop, state="disabled")
        self.stop_btn.pack(side="left", padx=4)
        self.export_btn = ttk.Button(bar, text="Export CSV…", command=self._export, state="disabled")
        self.export_btn.pack(side="left")
        self.add_btn = ttk.Button(bar, text="Add to footieform.csv", command=self._add_to_form,
                                  state="disabled")
        self.add_btn.pack(side="left", padx=4)
        ttk.Button(bar, text="League table", command=self._table).pack(side="left", padx=(12, 4))
        self.table_var = tk.StringVar(value=fb.LEAGUES["epl"][1])
        ttk.Combobox(bar, textvariable=self.table_var, state="readonly", width=22,
                     values=[n for _, n in fb.LEAGUES.values()]).pack(side="left")
        ttk.Button(bar, text="SportAPI key…", command=self._set_key).pack(side="left", padx=(8, 0))
        self.progress = ttk.Progressbar(bar, mode="determinate")
        self.progress.pack(side="left", fill="x", expand=True, padx=8)
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(bar, textvariable=self.status_var, width=42).pack(side="left")

    def _build_results(self):
        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True, padx=8)
        t = self.tree = ttk.Treeview(frame, columns=[c for c, _, _ in COLS], show="headings")
        for key, title, width in COLS:
            t.heading(key, text=title, command=lambda k=key: self._sort_by(k))
            t.column(key, width=width, stretch=key == "scorers",
                     anchor="e" if key == "home" else "center" if key in ("score", "time", "status") else "w")
        ys = ttk.Scrollbar(frame, orient="vertical", command=t.yview)
        xs = ttk.Scrollbar(frame, orient="horizontal", command=t.xview)
        t.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        t.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        t.tag_configure("live", foreground="#0a7d16")
        t.tag_configure("pre", foreground="#777777")
        t.tag_configure("goal", background="#ffe14d")
        t.bind("<Double-1>", self._open_match)
        t.bind("<<TreeviewSelect>>", self._show_detail)

    def _build_log(self):
        f = ttk.Frame(self, padding=8)
        f.pack(fill="x")
        self.detail_var = tk.StringVar(value="Double-click a game to open its ESPN match page.")
        ttk.Label(f, textvariable=self.detail_var, anchor="w").pack(fill="x", pady=(0, 4))
        self.log_text = tk.Text(f, height=4, state="disabled", wrap="none")
        ys = ttk.Scrollbar(f, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=ys.set)
        self.log_text.pack(side="left", fill="x", expand=True)
        ys.pack(side="left", fill="y")

    # --- small helpers ----------------------------------------------------

    def _log(self, text):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", time.strftime("%H:%M:%S ") + text + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _set_key(self):
        have = sportapi.key()
        text = simpledialog.askstring(
            "SportAPI key", "Live scores for Scottish League One and League Two come from sportapi.ai,\n"
            "which needs your own key (free). It is only needed for these two leagues.\nSign up there, then paste the key here.\n\n"
            + (f"A key ending …{have[-4:]} is saved. OK with the box empty removes it." if have
               else "No key is saved, so these leagues come from football-data.co.uk."), parent=self)
        if text is None:
            return
        try:
            sportapi.save_key(text)
        except OSError as e:
            messagebox.showerror("SportAPI key", str(e), parent=self)
            return
        self._log("SportAPI key saved: press Fetch to use it." if text.strip() else "SportAPI key removed.")

    def _set_range(self, back, span):
        end = date.today() - timedelta(days=back)
        self.start_var.set((end - timedelta(days=span - 1)).isoformat())
        self.end_var.set(end.isoformat())

    def _this_season(self):
        self.start_var.set(season_start().isoformat())
        self.end_var.set(date.today().isoformat())

    def _set_leagues(self, aliases):
        for a, v in self.league_vars.items():
            v.set(a in aliases)
        self._league_label()

    def _league_label(self):
        chosen = self._leagues()
        self.league_btn["text"] = (f"League: {fb.LEAGUES[chosen[0]][1]}" if len(chosen) == 1
                                   else f"Leagues ({len(chosen)})")

    def _leagues(self):
        return [a for a, v in self.league_vars.items() if v.get()]

    def _range(self):
        try:
            start = date.fromisoformat(self.start_var.get().strip())
            end = date.fromisoformat(self.end_var.get().strip())
        except ValueError:
            messagebox.showerror("Football", "Dates must be YYYY-MM-DD.", parent=self)
            return None
        if start > end:
            messagebox.showerror("Football", "'From' must not be after 'To'.", parent=self)
            return None
        return start, end

    # --- fetching ---------------------------------------------------------

    def _fetch(self, auto=False):
        self.refresh_job = None
        if self.worker and self.worker.is_alive():
            return
        rng = self._range() if not auto else self._last_range
        if not rng:
            return
        leagues = self._leagues()
        if not leagues:
            messagebox.showinfo("Football", "Tick at least one league under Leagues.", parent=self)
            return
        start, end = rng
        use_cache = not self.nocache_var.get()
        if not auto:
            days = (end - start).days + 1
            final = date.today() - timedelta(fb.CACHE_AFTER)
            todo = sum(1 for a in leagues for i in range(days)
                       if not (use_cache and (d := start + timedelta(i)) <= final
                               and (fb.CACHE / fb.LEAGUES[a][0] / f"{d:%Y-%m-%d}.json").exists()))
            if todo > ASK_ABOVE:
                mins = max(1, round(todo / REQS_PER_SEC / 60))
                if not messagebox.askyesno(
                        "Football", f"That needs {todo:,} requests to ESPN ({len(leagues)} leagues × "
                        f"{days} days, less what's cached), about {mins} minutes.\n\n"
                        "Go ahead? (Stop keeps what has come in so far.)", parent=self):
                    return
            # a new search: forget the old scores so nothing flashes
            if rng != getattr(self, "_last_range", None) or leagues != getattr(self, "_last_leagues", None):
                self.prev_scores, self.flashes = None, {}
        self._last_range, self._last_leagues = rng, leagues
        self.stop_flag = False
        self.fetch_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.progress.configure(value=0, maximum=1)
        self.status_var.set("Fetching…")
        self.worker = threading.Thread(target=self._run, args=(leagues, start, end, use_cache, auto),
                                       daemon=True)
        self.worker.start()

    def _run(self, leagues, start, end, use_cache, auto):
        try:
            games, errors = fb.fetch(leagues, start, end,
                                     progress=lambda d, n: self.q.put(("progress", (d, n))),
                                     stop=lambda: self.stop_flag, use_cache=use_cache)
            if not self.stop_flag:
                # Scottish League One / Two: ESPN stopped listing them, so SportAPI or football-data
                games = fb.add_scottish(leagues, start, end, games, errors, use_cache=use_cache,
                                        stop=lambda: self.stop_flag,
                                        progress=lambda d, n: self.q.put(("progress", (d, n))))
            self.q.put(("done", (games, errors, auto)))
        except Exception as e:  # shouldn't happen: fetch collects per-request errors
            self.q.put(("error", e))

    def _stop(self):
        self.stop_flag = True
        self.auto_var.set(False)
        self._cancel_refresh()
        self.status_var.set("Stopping…")

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "progress":
                    d, n = data
                    self.progress.configure(value=d, maximum=n)
                    self.status_var.set(f"Fetching {d:,} / {n:,}")
                elif kind == "done":
                    self._done(*data)
                elif kind == "error":
                    self._finish()
                    self._log(f"Failed: {data}")
                    self.status_var.set("Failed")
                elif kind == "added":
                    self._on_added(*data)
                elif kind == "table":
                    self._show_table(*data)
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _finish(self):
        self.fetch_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")

    def _done(self, games, errors, auto):
        self._finish()
        scores = {g["id"]: (g["hs"], g["as"]) for g in games}
        changed = 0
        if self.prev_scores is not None:
            now = time.time()
            for k, v in scores.items():
                if k in self.prev_scores and self.prev_scores[k] != v:
                    self.flashes[k] = now
                    changed += 1
        if changed:
            self.bell()
            self._log(f"{changed} score(s) changed")
        self.prev_scores = scores
        self.games = games
        self._fill()
        for a, d, e in errors[:5]:
            self._log(f"{fb.LEAGUES[a][1]} {d}: {e}")
        if len(errors) > 5:
            self._log(f"... and {len(errors) - 5} more failed requests")
        live = sum(g["state"] == "in" for g in games)
        stopped = " (stopped early)" if self.stop_flag else ""
        self.status_var.set(f"{len(games):,} games{', ' + str(live) + ' live' if live else ''}"
                            f"{stopped}, at {time.strftime('%H:%M:%S')}")
        if not auto:
            self._log(f"Fetched {len(games):,} games{stopped}"
                      + (f", {len(errors)} requests failed" if errors else ""))
        self.export_btn.configure(state="normal" if games else "disabled")
        self.add_btn.configure(state="normal" if games else "disabled")
        self._schedule_refresh()

    # --- auto-refresh -----------------------------------------------------

    def _auto_changed(self):
        if self.auto_var.get():
            if not self.worker or not self.worker.is_alive():
                self._fetch()
        else:
            self._cancel_refresh()

    def _schedule_refresh(self):
        self._cancel_refresh()
        if self.auto_var.get() and not self.stop_flag:
            try:
                secs = max(20, int(self.every_var.get()))
            except (ValueError, tk.TclError):
                secs = 60
            self.refresh_job = self.after(secs * 1000, lambda: self._fetch(auto=True))

    def _cancel_refresh(self):
        if self.refresh_job:
            self.after_cancel(self.refresh_job)
            self.refresh_job = None

    # --- showing ----------------------------------------------------------

    def _shown(self):
        games = self.games
        if self.live_var.get():
            games = [g for g in games if g["state"] == "in"]
        team = self.team_var.get().strip().lower()
        if team:
            games = [g for g in games if team in g["home_full"].lower() or team in g["away_full"].lower()]
        return games

    def _values(self, g):
        r = fb.to_row(g)
        sc = lambda side: ", ".join(t for t, red in g[f"{side}_events"] if not red)
        scorers = "; ".join(f"{g[s]}: {sc(s)}" for s in ("home", "away") if sc(s))
        return {"date": r["date"], "time": r["time"], "league": r["league"], "status": fb.status_text(g),
                "home": g["home_full"], "score": fb.score_text(g), "away": g["away_full"],
                "scorers": scorers, "red_cards": r["red_cards"]}

    def _fill(self):
        sel = self.tree.selection()
        top = self.tree.yview()[0]
        self.tree.delete(*self.tree.get_children())
        self.by_iid = {}
        rows = [(g, self._values(g)) for g in self._shown()]
        key, rev = self.sort
        if key != "date":
            num = lambda v: (0, float(v.split()[0])) if v.split() and v.split()[0].replace(".", "", 1).isdigit() \
                else (1, v.lower())
            rows.sort(key=lambda gv: num(gv[1][key]) if key == "score" else gv[1][key].lower(), reverse=rev)
        elif rev:
            rows.reverse()
        now = time.time()
        for g, v in rows:
            tag = "goal" if now - self.flashes.get(g["id"], 0) < FLASH_SECS else \
                "live" if g["state"] == "in" else "pre" if g["state"] == "pre" else ""
            self.tree.insert("", "end", iid=g["id"], values=[v[c] for c, _, _ in COLS],
                             tags=(tag,) if tag else ())
            self.by_iid[g["id"]] = g
        keep = [i for i in sel if i in self.by_iid]
        if keep:
            self.tree.selection_set(keep)
        self.tree.yview_moveto(top)
        n, total = len(rows), len(self.games)
        if total:
            self.detail_var.set(f"Showing {n:,} of {total:,} games. Double-click a game to open its ESPN page."
                                if n != total else "Double-click a game to open its ESPN match page.")

    def _sort_by(self, key):
        k, rev = self.sort
        self.sort = (key, not rev if k == key else False)
        self._fill()

    def _show_detail(self, _=None):
        sel = self.tree.selection()
        if not sel or sel[0] not in self.by_iid:
            return
        g = self.by_iid[sel[0]]
        bits = [f"{g['home_full']} {fb.score_text(g)} {g['away_full']}", g["league"],
                g["kickoff"].strftime("%a %d %b %Y %H:%M")]
        if g["venue"]:
            bits.append(g["venue"])
        if g["attendance"]:
            bits.append(f"attendance {g['attendance']:,}" if isinstance(g["attendance"], int)
                        else f"attendance {g['attendance']}")
        self.detail_var.set("  ·  ".join(bits))

    def _open_match(self, event):
        iid = self.tree.identify_row(event.y)
        g = self.by_iid.get(iid)
        if g and (g.get("page") or g["url"]):
            webbrowser.open(g.get("page") or g["url"])

    def _export(self):
        games = [self.by_iid[i] for i in self.tree.get_children()]
        if not games:
            return
        start, end = self._last_range
        name = f"football_{start}" + (f"_to_{end}" if end != start else "") + ".csv"
        path = filedialog.asksaveasfilename(parent=self, initialdir=HERE / "data", initialfile=name,
                                            defaultextension=".csv", filetypes=[("CSV files", "*.csv")])
        if not path:
            return
        try:
            fb.write_csv(games, path)
        except OSError as e:
            messagebox.showerror("Export CSV", str(e), parent=self)
            return
        self._log(f"Saved {len(games):,} games to {path}")

    # --- adding to footieform.csv -----------------------------------------

    def _add_to_form(self):
        path = fmodel.RESULTS_CSV
        done = [g for g in self.games if g["state"] == "post" and fb.to_row(g)["status"] in fmodel.FINISHED]
        fd_days = sorted(g["day"] for g in done if g.get("source") == "football-data")
        if not done:
            messagebox.showinfo("Add to footieform.csv", "None of the games fetched have finished.", parent=self)
            return
        if not messagebox.askyesno("Add to footieform.csv",
                                   f"Add {len(done):,} finished game(s) to\n{path}?\n\n"
                                   "Games already in it (same ESPN game id) aren't added again,\n"
                                   "but a fixture saved before it was played gets its score.", parent=self):
            return
        self.add_btn.configure(state="disabled")
        self.status_var.set("Adding to footieform.csv…")

        def work():
            try:
                added = fmodel.add_games([g for g in done if not g.get("source")], path)
                more = sportapi.add_games([g for g in done if g.get("source") == "sportapi"], path)
                added = tuple(a + b for a, b in zip(added, more))
                if fd_days:  # football-data games go in the football-data way (matched by date and teams)
                    more = fdata.add_to_file(path, fdata.current_season(fd_days[0]),
                                             fdata.current_season(fd_days[-1]), log=lambda m: None)
                    added = tuple(a + b for a, b in zip(added, more))
                self.q.put(("added", (added, None)))
            except Exception as e:  # file problems etc.: say why
                self.q.put(("added", (None, e)))
        threading.Thread(target=work, daemon=True).start()

    def _on_added(self, result, err):
        self.add_btn.configure(state="normal" if self.games else "disabled")
        if err:
            self.status_var.set("footieform.csv not updated")
            messagebox.showerror("Could not update footieform.csv", str(err), parent=self)
            return
        added, updated, skipped = result
        msg = f"Added {added:,} game(s) to footieform.csv, filled in {updated:,}, {skipped:,} already there."
        self.status_var.set(msg)
        self._log(msg)
        messagebox.showinfo("footieform.csv updated", msg, parent=self)

    # --- league table -----------------------------------------------------

    def _table(self):
        name = self.table_var.get()
        alias = next(a for a, (_, n) in fb.LEAGUES.items() if n == name)
        self.status_var.set(f"Fetching the {name} table…")

        def run():
            try:
                self.q.put(("table", (name, fb.fetch_table(alias), None)))
            except Exception as e:
                self.q.put(("table", (name, None, e)))
        threading.Thread(target=run, daemon=True).start()

    def _show_table(self, name, groups, err):
        self.status_var.set("Ready")
        if err or not groups:
            messagebox.showerror("League table", f"Couldn't get the {name} table"
                                 + (f": {err}" if err else " (ESPN has none for it)."), parent=self)
            return
        win = tk.Toplevel(self)
        win.title(f"{name} table")
        win.geometry("560x640")
        cols = [("pos", "Pos", 40), ("team", "Team", 180), ("p", "P", 40), ("w", "W", 40), ("d", "D", 40),
                ("l", "L", 40), ("f", "F", 40), ("a", "A", 40), ("gd", "GD", 50), ("pts", "Pts", 50)]
        t = ttk.Treeview(win, columns=[c for c, _, _ in cols], show="headings")
        for k, title, w in cols:
            t.heading(k, text=title)
            t.column(k, width=w, anchor="w" if k == "team" else "center", stretch=k == "team")
        ys = ttk.Scrollbar(win, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=ys.set)
        t.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        ys.pack(side="left", fill="y", pady=8)
        t.tag_configure("group", background="#dde6f0")
        for gname, rows in groups:
            if len(groups) > 1 or gname != name:
                t.insert("", "end", values=["", gname] + [""] * 8, tags=("group",))
            for r in rows:
                t.insert("", "end", values=[r[c] for c, _, _ in cols])
