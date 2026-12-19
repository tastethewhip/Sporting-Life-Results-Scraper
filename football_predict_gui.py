#!/usr/bin/env python
"""Football predictions tab for gui.py: home / draw / away and correct-score percentages for
fixtures fetched from ESPN, from a Dixon-Coles model fitted to footieform.csv (football_model.py)."""

import csv
import json
import queue
import threading
import tkinter as tk
from datetime import date, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import football as fb
import football_data as fd
import football_model as fm
import ladbrokes as lb
import sportapi
from help_window import TAB_TOPICS, topic

HERE = Path(__file__).resolve().parent
ALL = "All leagues"
BACKTEST_DAYS = 120
BACKTEST_CACHE = HERE / "data" / "football_backtest.json"
PRICES_DIR = HERE / "data" / "football_prices"  # one file of pre-kick-off Ladbrokes prices per day
GRID = 6  # score grid shows 0..GRID-1 goals, plus a "GRID+" row and column

MATCH_COLS = [("date", "Date", 85), ("time", "KO", 45), ("league", "League", 140),
              ("home", "Home", 160), ("away", "Away", 160), ("p_home", "Home %", 55),
              ("p_draw", "Draw %", 55), ("p_away", "Away %", 55), ("call", "Call", 150),
              ("fair", "Fair", 50), ("price", "Price", 55), ("value", "Value", 50),
              ("value_bet", "Value bet", 170),
              ("score", "Likely score", 75), ("score_p", "Score %", 60),
              ("score_price", "Score price", 75), ("score_value", "Score value", 75),
              ("over", "O2.5 %", 55),
              ("ou_price", "O/U price", 80), ("ou_value", "O/U value", 65), ("btts", "BTTS %", 55),
              ("btts_price", "BTTS price", 80), ("btts_value", "BTTS value", 70),
              ("htft", "HT/FT", 80), ("htft_price", "HT/FT price", 75), ("htft_value", "HT/FT value", 75),
              ("result", "Result", 95)]
HTFT_NAMES = {"H": "home", "D": "draw", "A": "away"}
VALUE = 1.1  # chance × decimal price above this (green) means the price looks bigger than the chance
GRID_COLS = [("h", "Home \\ Away", 85)] + [(str(j), str(j) if j < GRID else f"{GRID}+", 55)
                                         for j in range(GRID + 1)]

topic("""
# Football predictions
Home / draw / away chances and **correct score percentages** for coming football matches,
from a model fitted to your football results file, **data/footieform.csv**.

## Making predictions
1. Choose the days with **From** / **To** or a quick button (**Today**, **Tomorrow**,
   **Next 7 days**, **Yesterday**).
2. Press **Predict**. The fixtures for those days are fetched from ESPN for every league in
   footieform.csv, and each one gets:
   - **Home % / Draw % / Away %** and the **Call** (the likeliest of the three) with its **Fair**
     odds (decimal: 1 ÷ chance). A bookmaker's price bigger than Fair looks like value.
   - **Likely score**: the likeliest correct score that agrees with the Call (a home-win score when
     the Call is a home win), and its **Score %**. 1-1 is often the likeliest single score even
     when a home win is much likelier than a draw, because a win's chance is spread over 1-0, 2-1,
     2-0 and so on; the top 10 list (click the match) shows every score in order.
   - **O2.5 %**: chance of 3 or more goals. **BTTS %**: chance both teams score.
   - **HT/FT**: the likeliest half-time / full-time double result that agrees with the Call
     (and so with the Likely score), and its chance, e.g.
     D/H 18% = level at half-time, home win at full time.
   - Rows in **bold** are the confident calls: the Call has a 60% or better chance. Most
     calls are 40–55%, so bold picks out games with a clear favourite (still not a certainty:
     a 60% call loses about 4 times in 10).
3. Click a match for the full **correct score grid** (home goals down, away goals across;
   * marks the Likely score, [ ] the actual score once played) and, on the right, the expected goals,
   the top 10 scores with fair odds, all nine HT/FT double results with fair odds, over/under lines,
   both teams' ratings and recent form.

Predictions are for 90 minutes: extra time and penalties aren't counted.
Nothing from the days being predicted is used: the model is fitted only to games before **From**.

## Checking how it did
Games already finished when you press **Predict** show their **Result** straight away; press
**Check results** later to fetch the scores again. Green rows got the call right, red wrong;
a ✓ after the result means the likely score was spot on, and a ✓ in the **HT/FT** column means
the double result was right (the row's colour is for the home / draw / away call only). The
half-time score is shown too (from the scorers' minutes, or football-data's half-time score). The line above the table adds up the
calls, likely scores, and (for comparison) how often simply backing the home team would have won.

The grey line shows a **back-test**: the model rebuilt every week over the last 120 days of
footieform.csv and tried on the following week's games, which is a fair idea of how it does.

## Ladbrokes prices and profit / loss
**Predict** and **Check results** also fetch Ladbrokes' home / draw / away prices for games that
haven't kicked off. **Price** is Ladbrokes' price for the Call and **Value** is the Call's chance ×
that price (as a decimal): over 1.10 (green text) means the price looks bigger than the chance.
**Value bet** looks at home, draw and away together and shows whichever has the biggest chance ×
price, when that is over 1.10, e.g. "Draw 7/2 (1.15)". The Call is hardly ever a draw: a draw's
chance seldom goes above 30% (two evenly matched sides still win more often than they draw), so a
draw is almost never the likeliest result. A 30% draw at 7/2 is still value, and Value bet shows it.
**O/U price** is Ladbrokes' price for the over / under 2.5 goals call (Over when O2.5 % is
over 50%, otherwise Under) and **O/U value** is that call's chance × price, worked out the same way.
Click a match to see all the prices.

Once a game kicks off Ladbrokes changes or suspends its prices, so the tab keeps the last price it
fetched before kick-off: press **Check results** shortly before the games start to take the latest
prices. Each price fetched before kick-off is saved in **data/football_prices/**, one file per day
(e.g. 2026-12-19.json), so closing the tab doesn't lose them; delete old files whenever you like.
Games whose price was never fetched before kick-off have no price.

The **Results so far** line shows, after each count, £1 level stakes at Ladbrokes' price on the
played games that had one (the Call, the Likely score, the O/U call, the HT/FT call and the
home team), like Probable Winners' "£1 at SP".

The second line above the table adds up £1 level stakes on games played so far that had a price:
- **Call**: £1 on every Call.
- **Value calls**: £1 on the Calls whose Value is over 1.10.
- **Value bets**: £1 on every Value bet (home, draw or away).
- **Favourite**: £1 on Ladbrokes' favourite (shortest price) every time.
- **Home every time**: £1 on the home team every time.

the third line does the same for over / under 2.5 goals:
- **O/U call**: £1 on Over or Under, whichever the model makes likelier.
- **O/U value calls**: £1 on the O/U calls whose O/U value is over 1.10.
- **Over every time** / **Under every time**: for comparison.

and the fourth for both teams to score (**BTTS price** is Ladbrokes' price for the model's call,
Yes when BTTS % is over 50%, otherwise No; **BTTS value** is its chance × price):
- **BTTS call**: £1 on the BTTS call every time.
- **BTTS value calls**: £1 on the BTTS calls whose BTTS value is over 1.10.
- **Yes every time** / **No every time**: for comparison.

and the fifth for correct score (**Score price** is Ladbrokes' price for the Likely score and
**Score value** is its Score % × price):
- **Likely score**: £1 on the Likely score every time.
- **Score value calls**: £1 on the Likely scores whose Score value is over 1.10.
- **Favourite**: £1 on Ladbrokes' shortest-priced score.
- **1-1 every time**: for comparison.

Click a match to see Ladbrokes' price and value beside each of the top 10 scores.

and the sixth for the half-time / full-time double result (**HT/FT price** and **HT/FT value**
are Ladbrokes' price for the HT/FT call and its chance × price):
- **HT/FT call**: £1 on the HT/FT call every time.
- **HT/FT value calls**: £1 on the HT/FT calls whose HT/FT value is over 1.10.
- **Favourite**: £1 on Ladbrokes' shortest-priced double result.
- **H/H every time**: £1 on home leading at half-time and winning, for comparison.

HT/FT bets only count games whose half-time score is known (from the scorers' minutes or
football-data). Click a match to see Ladbrokes' price and value for all nine double results; a
value over 1.10 shows in green.

Prices aren't saved anywhere: they're only for the matches on screen.

## Keeping footieform.csv up to date
- **Update results file** fetches every game since the last one in footieform.csv (for its
  leagues) and adds the finished ones.
- Or on the [[Football]] tab: fetch any days and leagues, then **Add to footieform.csv**.

Either way games already there (same ESPN game id) aren't added twice; a fixture saved before it
was played gets its score filled in. Games not yet finished or postponed aren't added.
To start predicting a new league, tick it on the Football tab, fetch its past season or two and
**Add to footieform.csv**.

## Scottish League One and League Two
ESPN stopped listing these two leagues in September 2025. With a key (see [[Football]]) they come
from **SportAPI**: fixtures, live scores, results and scorers. Without one they come from
**football-data.co.uk**: fixtures for the next few days, and results a day or two after the games
with no scorers. **Update results file** adds them from both, so nothing is missed.

Team names are changed to ESPN's (e.g. "Queen of Sth" to "Queen of the South"), so a team moving to
or from the Championship stays one team. From a terminal:
- python sportapi.py (check your key), python sportapi.py --add (add every game since August 2025,
  and fill in the scorers of games already there)
- python football_data.py (add every season since 2023-24 from football-data)
- python football_data.py --names (show how the names are matched)

**Export picks…** saves the matches shown as a CSV (football_picks_<date>.csv).

## How the model works
Each team gets an attack and a defence rating and there is a home advantage, fitted to
footieform.csv with recent games counting more (a game 6 months old counts half). Goals for each
side then follow a Poisson spread, with Dixon and Coles' correction for 0-0, 1-0, 0-1 and 1-1.
For HT/FT each half is worked out separately, using the share of goals that come before half-time
in footieform.csv (about 45%, from the scorers' minutes), then matched to the full-time chances.
Teams are rated within their league, so a team with few games (just promoted, or a European side
met once) starts from its league's average. Cup finals and other games away from the home team's
usual ground get no home advantage. From a terminal: python football_model.py (back-test) or
python football_model.py --day 2026-12-20.

> Football is low-scoring and close: a good model calls about half of all results right and the
> exact score roughly one game in ten. Treat the percentages as chances, not certainties.
""", after="Football")
TAB_TOPICS["Football predictions"] = "Football predictions"


def pct(p):
    return f"{100 * p:.0f}%"


class FootballPredictFrame(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.q = queue.Queue()
        self.stop_flag = False
        self.worker = None
        self.model = None
        self.model_key = None
        self.games = []          # finished games from the results file (for form)
        self.rows = []           # the results file's rows (for football-data team names)
        self.matches = []        # [{fixture..., pred...}]
        self.by_iid = {}

        self._build_controls()
        self._build_results()
        self._build_log()
        self.after(100, self._poll)

    # --- layout -----------------------------------------------------------

    def _build_controls(self):
        f = ttk.Frame(self, padding=8)
        f.pack(fill="x")
        self.file_var = tk.StringVar(value=str(fm.RESULTS_CSV))
        ttk.Label(f, text="Results file").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(f, textvariable=self.file_var).grid(row=0, column=1, columnspan=5, sticky="ew", padx=4)
        ttk.Button(f, text="Browse…", command=self._pick_file).grid(row=0, column=6)
        today = date.today().isoformat()
        self.start_var = tk.StringVar(value=today)
        self.end_var = tk.StringVar(value=today)
        ttk.Label(f, text="From").grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(f, textvariable=self.start_var, width=12).grid(row=1, column=1, sticky="w", padx=4, pady=(6, 0))
        ttk.Label(f, text="To").grid(row=1, column=2, sticky="w", pady=(6, 0))
        ttk.Entry(f, textvariable=self.end_var, width=12).grid(row=1, column=3, sticky="w", padx=4, pady=(6, 0))
        quick = ttk.Frame(f)
        quick.grid(row=1, column=4, columnspan=3, sticky="w", pady=(6, 0))
        for label, back, span in (("Today", 0, 1), ("Tomorrow", -1, 1), ("Next 7 days", 0, 7),
                                  ("Yesterday", 1, 1)):
            ttk.Button(quick, text=label, command=lambda b=back, s=span: self._set_range(b, s)
                       ).pack(side="left", padx=2)
        f.columnconfigure(5, weight=1)

        bar = ttk.Frame(self, padding=(8, 0, 8, 4))
        bar.pack(fill="x")
        self.go_btn = ttk.Button(bar, text="Predict", command=self._start)
        self.go_btn.pack(side="left")
        self.stop_btn = ttk.Button(bar, text="Stop", command=self._stop, state="disabled")
        self.stop_btn.pack(side="left", padx=4)
        self.export_btn = ttk.Button(bar, text="Export picks…", command=self._export, state="disabled")
        self.export_btn.pack(side="left")
        self.check_btn = ttk.Button(bar, text="Check results", command=self._check, state="disabled")
        self.check_btn.pack(side="left", padx=4)
        self.update_btn = ttk.Button(bar, text="Update results file", command=self._update_file)
        self.update_btn.pack(side="left", padx=(12, 0))
        self.progress = ttk.Progressbar(bar, mode="determinate", maximum=1)
        self.progress.pack(side="left", fill="x", expand=True, padx=8)
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(bar, textvariable=self.status_var, width=38).pack(side="left")

        flt = ttk.Frame(self, padding=(8, 0, 8, 6))
        flt.pack(fill="x")
        ttk.Label(flt, text="Show").pack(side="left")
        self.league_var = tk.StringVar(value=ALL)
        self.league_cb = ttk.Combobox(flt, textvariable=self.league_var, values=[ALL],
                                      state="readonly", width=24)
        self.league_cb.pack(side="left", padx=6)
        self.league_cb.bind("<<ComboboxSelected>>", lambda e: self._refill())
        self.stats_var = tk.StringVar(value="Percentages are for 90 minutes and come from a model fitted "
                                            "to the results file before the first day shown.")
        ttk.Label(self, textvariable=self.stats_var, foreground="grey", padding=(8, 0, 8, 6)).pack(fill="x")
        self.results_var = tk.StringVar()
        ttk.Label(self, textvariable=self.results_var, padding=(8, 0, 8, 2)).pack(fill="x")
        self.pl_var = tk.StringVar()
        ttk.Label(self, textvariable=self.pl_var, padding=(8, 0, 8, 6)).pack(fill="x")

    def _tree(self, parent, cols, stretch, height=None):
        frame = ttk.Frame(parent)
        tree = ttk.Treeview(frame, columns=[c for c, _, _ in cols], show="headings", selectmode="browse",
                            **({"height": height} if height else {}))
        for key, title, width in cols:
            tree.heading(key, text=title, command=lambda k=key, t=tree: self._sort(t, k, False))
            tree.column(key, width=width, stretch=key in stretch,
                        anchor="w" if key in ("league", "home", "away", "call", "value_bet", "h") else "center")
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
        mf, self.match_tree = self._tree(pane, MATCH_COLS, ("home", "away", "call"))
        lower = ttk.PanedWindow(pane, orient="horizontal")
        gf = ttk.Frame(lower)
        self.grid_title = tk.StringVar(value="Correct score % (home goals down, away goals across)")
        ttk.Label(gf, textvariable=self.grid_title, font=("TkDefaultFont", 9, "bold")).pack(anchor="w")
        gtf, self.grid_tree = self._tree(gf, GRID_COLS, ("h",), height=GRID + 1)
        gtf.pack(fill="both", expand=True)
        df = ttk.Frame(lower)
        self.detail = tk.Text(df, wrap="word", state="disabled", width=50)
        ys = ttk.Scrollbar(df, orient="vertical", command=self.detail.yview)
        self.detail.configure(yscrollcommand=ys.set)
        self.detail.pack(side="left", fill="both", expand=True)
        ys.pack(side="left", fill="y")
        self.detail.tag_configure("h", font=("TkDefaultFont", 10, "bold"))
        self.detail.tag_configure("up", foreground="#1a7f37")
        self.detail.tag_configure("down", foreground="#c62828")
        self.detail.tag_configure("note", foreground="grey")
        lower.add(gf, weight=3)
        lower.add(df, weight=2)
        pane.add(mf, weight=2)
        pane.add(lower, weight=3)
        self.match_tree.tag_configure("won", background="#c8efd0")
        self.match_tree.tag_configure("lost", background="#f6d5d8")
        self.match_tree.tag_configure("live", foreground="#0a7d16")
        self.match_tree.tag_configure("strong", font=("TkDefaultFont", 9, "bold"))
        self.match_tree.tag_configure("value", foreground="#1a7f37")
        self.grid_tree.tag_configure("odd", background="#f2f4f7")
        self.match_tree.bind("<<TreeviewSelect>>", self._show_match)

    def _build_log(self):
        f = ttk.Frame(self, padding=8)
        f.pack(fill="x")
        self.log_text = tk.Text(f, height=4, state="disabled", wrap="none")
        ys = ttk.Scrollbar(f, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=ys.set)
        self.log_text.pack(side="left", fill="x", expand=True)
        ys.pack(side="left", fill="y")

    # --- small helpers ----------------------------------------------------

    def _log(self, line):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", line + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _pick_file(self):
        cur = Path(self.file_var.get() or HERE)
        p = filedialog.askopenfilename(initialdir=cur.parent if cur.suffix else cur, parent=self,
                                       filetypes=[("CSV files", "*.csv"), ("All files", "*")])
        if p:
            self.file_var.set(p)

    def _set_range(self, back, span):
        start = date.today() - timedelta(days=back)
        self.start_var.set(start.isoformat())
        self.end_var.set((start + timedelta(days=span - 1)).isoformat())

    def _range(self):
        try:
            start = date.fromisoformat(self.start_var.get().strip())
            end = date.fromisoformat(self.end_var.get().strip())
        except ValueError:
            messagebox.showerror("Football predictions", "Dates must be YYYY-MM-DD.", parent=self)
            return None
        if start > end:
            messagebox.showerror("Football predictions", "'From' must not be after 'To'.", parent=self)
            return None
        if (end - start).days > 31:
            messagebox.showerror("Football predictions", "Choose at most a month of days.", parent=self)
            return None
        return start, end

    def _busy(self, busy, status=None):
        for b in (self.go_btn, self.update_btn):
            b.configure(state="disabled" if busy else "normal")
        for b in (self.check_btn, self.export_btn):
            b.configure(state="disabled" if busy or not self.matches else "normal")
        self.stop_btn.configure(state="normal" if busy else "disabled")
        if status:
            self.status_var.set(status)

    def _results_file(self):
        p = Path(self.file_var.get())
        if not p.is_file():
            messagebox.showerror("Missing file", f"Can't find:\n{p}\n\nTo make one: on the Football tab "
                                 "tick the leagues you want, press This season (or choose a longer "
                                 "range), Fetch, then Add to footieform.csv.", parent=self)
            return None
        return p

    # --- predicting -------------------------------------------------------

    def _start(self):
        path, rng = self._results_file(), self._range()
        if not path or not rng:
            return
        self.stop_flag = False
        self.progress.configure(value=0, maximum=1)
        self._busy(True, "Loading results…")
        self.worker = threading.Thread(target=self._run, args=(path, *rng), daemon=True)
        self.worker.start()

    def _run(self, path, start, end):
        try:
            rows = fm.read_results(path)
            games = fm.finished(rows)
            key = (str(path), path.stat().st_mtime, start)
            model = self.model if key == self.model_key else None
            if model is None:
                self.q.put(("progress", (0.05, "Fitting the model…")))
                model = fm.fit(games, cutoff=start)
            self.q.put(("model", (model, key, games)))
            self.q.put(("stats", self._backtest(path, games)))
            aliases = fm.league_aliases(rows)
            if not aliases:
                raise ValueError("None of the leagues in the results file are ones ESPN is fetched for.")
            fixtures = self._fetch(aliases, start, end)
            self.rows = rows
            fixtures += self._fd_fixtures(rows, start, end, fixtures)
            out = self._predict(model, fixtures)
            prices = self._prices([m["fx"] for m in out], start, end)
            for m in out:
                m["price"] = prices.get(m["fx"]["id"])
            self.q.put(("done", out))
        except InterruptedError:
            self.q.put(("error", None))
        except Exception as e:  # surface anything unexpected in the GUI
            self.q.put(("error", f"{type(e).__name__}: {e}"))

    def _fetch(self, aliases, start, end):
        fixtures, errors = fb.fetch(aliases, start, end, stop=lambda: self.stop_flag,
                                    progress=lambda d, n: self.q.put(("progress", (d / n, f"Fixtures {d}/{n}"))))
        if self.stop_flag:
            raise InterruptedError
        for a, d, e in errors[:5]:
            self.q.put(("log", f"{fb.LEAGUES[a][1]} {d}: {e}"))
        return fixtures

    def _predict(self, model, fixtures):
        out = []
        for f in fixtures:
            if f["detail"] in ("Postponed", "Canceled", "Abandoned"):
                continue
            p = fm.predict(model, f["home_full"], f["away_full"], f["league"], f["venue"])
            out.append({"fx": f, "p": p})
        return out

    def _prices(self, fixtures, start, end):
        """{fixture id: {"H": "13/8", ...}}: Ladbrokes' prices for fixtures not yet kicked off, saved
        to PRICES_DIR by day, plus the prices saved earlier for the ones that have."""
        if not fixtures:
            return {}
        self.q.put(("progress", (0.97, "Fetching Ladbrokes prices…")))
        pre = [f for f in fixtures if f["state"] == "pre"]
        found = {}
        if pre:
            try:
                found = {fid: g["prices"] for fid, g in lb.match(pre, lb.fetch(start, end)).items()}
            except Exception as e:  # no prices shouldn't stop the predictions
                self.q.put(("log", f"Ladbrokes prices: {type(e).__name__}: {e}"))
            self.q.put(("log", f"Ladbrokes prices for {len(found)} of {len(pre)} games not yet kicked off"))
        out = {}
        for day in sorted({f["day"] for f in fixtures}):
            path = PRICES_DIR / f"{day.isoformat()}.json"
            try:
                saved = json.loads(path.read_text()) if path.exists() else {}
            except (OSError, ValueError) as e:
                self.q.put(("log", f"{path.name}: {type(e).__name__}: {e}"))
                saved = {}
            new = {str(f["id"]): found[f["id"]] for f in fixtures if f["day"] == day and f["id"] in found}
            if new:  # the latest price before kick-off replaces an earlier one
                saved.update(new)
                try:
                    PRICES_DIR.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(saved, indent=1))
                except OSError as e:
                    self.q.put(("log", f"Saving {path.name}: {type(e).__name__}: {e}"))
            for f in fixtures:
                if f["day"] == day and str(f["id"]) in saved:
                    out[f["id"]] = saved[str(f["id"])]
        return out

    def _backtest(self, path, games):
        """Back-test stats, cached by results file and its time stamp (it takes a while)."""
        st = path.stat()
        key = f"{path}|{st.st_mtime}|{st.st_size}|{fm.HALF_LIFE}|{fm.RIDGE_TEAM}|htft-call|score-call"
        try:
            cached = json.loads(BACKTEST_CACHE.read_text())
            if cached.get("key") == key:
                return cached["stats"]
        except (OSError, ValueError):
            pass
        last = games[-1]["day"]
        start = last - timedelta(BACKTEST_DAYS)
        stats, _ = fm.backtest(games, start, stop=lambda: self.stop_flag,
                               on_progress=lambda f, msg: self.q.put(("progress", (0.1 + 0.6 * f, msg))))
        s = dict(fm.summary(stats), start=str(start), last=str(last))
        try:
            BACKTEST_CACHE.write_text(json.dumps({"key": key, "stats": s}))
        except OSError:
            pass
        return s

    def _check(self):
        if not self.matches:
            return
        days = sorted({m["fx"]["day"] for m in self.matches})
        aliases = sorted({m["fx"]["alias"] for m in self.matches})
        self.stop_flag = False
        self._busy(True, "Checking results…")

        def work():
            try:
                fresh = {f["id"]: f for f in self._fetch(aliases, days[0], days[-1])}
                if any(m["fx"].get("source") for m in self.matches):
                    fresh.update({f["id"]: f for f in self._fd_fixtures(self.rows, days[0], days[-1], [])})
                waiting = [fresh.get(m["fx"]["id"], m["fx"]) for m in self.matches]
                prices = self._prices(waiting, days[0], days[-1])
                self.q.put(("checked", (fresh, prices)))
            except InterruptedError:
                self.q.put(("error", None))
            except Exception as e:
                self.q.put(("error", f"{type(e).__name__}: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _fd_fixtures(self, rows, start, end, espn):
        """Scottish League One / Two games from SportAPI or football-data.co.uk, for leagues in the
        results file that ESPN gave nothing for."""
        want = {r["league"] for r in rows} & fd.LEAGUES
        if not want:
            return []
        try:
            got, problem = sportapi.scottish([sportapi.ALIASES[n] for n in want], start, end, espn, rows,
                                             stop=lambda: self.stop_flag)
        except Exception as e:  # a problem here shouldn't stop the ESPN predictions
            self.q.put(("log", f"Scottish League One / Two: {e}"))
            return []
        if self.stop_flag:
            raise InterruptedError
        if problem:
            self.q.put(("log", f"{problem}; using football-data.co.uk"))
        if got:
            where = "SportAPI" if any(g["source"] == "sportapi" for g in got) else "football-data.co.uk"
            self.q.put(("log", f"{len(got)} Scottish League One / Two game(s) from {where}"))
        return got

    def _stop(self):
        self.stop_flag = True
        self.stop_btn.configure(state="disabled")
        self.status_var.set("Stopping…")

    # --- updating the results file ---------------------------------------

    def _update_file(self):
        path = self._results_file()
        if not path:
            return
        try:
            rows = fm.read_results(path)
        except (OSError, ValueError) as e:
            messagebox.showerror("Update results file", str(e), parent=self)
            return
        games = fm.finished(rows)
        aliases = fm.league_aliases(rows) or fb.DEFAULT
        start = (games[-1]["day"] - timedelta(3)) if games else date.today() - timedelta(7)
        end = date.today()
        if not messagebox.askyesno(
                "Update results file",
                f"Fetch {', '.join(fb.LEAGUES[a][1] for a in aliases)} from {start} to {end} "
                f"and add the finished games to\n{path}?\n\n"
                "Games already in it aren't added again; fixtures saved earlier get their scores."
                + ("\n\nScottish League One and Two come from SportAPI (if you have a key) and "
                   "football-data.co.uk."
                   if {r["league"] for r in rows} & fd.LEAGUES else ""),
                parent=self):
            return
        self.stop_flag = False
        self.progress.configure(value=0, maximum=1)
        self._busy(True, "Fetching results…")

        def work():
            try:
                fetched = self._fetch(aliases, start, end)
                added, updated, skipped = fm.add_games(fetched, path)
                if {r["league"] for r in rows} & fd.LEAGUES:
                    if sportapi.key():  # first, as it has the scorers; football-data fills any gaps
                        self.q.put(("progress", (0.9, "Fetching SportAPI…")))
                        try:
                            got = sportapi.games(start, end, rows, stop=lambda: self.stop_flag)
                            a, u, s = sportapi.add_games(got, path)
                            added, updated, skipped = added + a, updated + u, skipped + s
                        except sportapi.SportAPIError as e:
                            self.q.put(("log", f"{e}; using football-data.co.uk"))
                    self.q.put(("progress", (0.95, "Fetching football-data.co.uk…")))
                    season = fd.current_season(start)
                    a, u, s = fd.add_to_file(path, season, log=lambda m: self.q.put(("log", m)))
                    added, updated, skipped = added + a, updated + u, skipped + s
                self.q.put(("updated", ((added, updated, skipped), path)))
            except InterruptedError:
                self.q.put(("error", None))
            except Exception as e:
                self.q.put(("error", f"{type(e).__name__}: {e}"))
        threading.Thread(target=work, daemon=True).start()

    # --- queue ------------------------------------------------------------

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self._log(data)
                elif kind == "progress":
                    frac, msg = data
                    self.progress.configure(value=frac, maximum=1)
                    self.status_var.set(msg)
                elif kind == "model":
                    self.model, self.model_key, self.games = data
                    m = self.model
                    self._log(f"Model fitted to {m['n']:,} games {m['first']} to {m['last']} "
                              f"(home advantage ×{2.718281828 ** m['home']:.2f}, rho {m['rho']:+.3f})")
                elif kind == "stats":
                    s = data
                    self.stats_var.set(
                        f"Back-test {s['start']} to {s['last']} ({s['n']:,} games, model rebuilt weekly): "
                        f"call right {100 * s['right']:.0f}% (home team every time {100 * s['home']:.0f}%), "
                        f"likely score right {100 * s['score']:.0f}% (in top 3 {100 * s['top3']:.0f}%), "
                        f"over/under 2.5 right {100 * s['ou']:.0f}%, HT/FT right "
                        f"{100 * s.get('htft', 0):.0f}% (H/H every time {100 * s.get('htft_hh', 0):.0f}%).")
                elif kind == "done":
                    self.matches = data
                    self._log(f"{len(data)} matches predicted")
                    self._done(f"{len(data)} matches")
                elif kind == "checked":
                    fresh, prices = data
                    for m in self.matches:
                        if m["fx"]["id"] in fresh:
                            m["fx"] = fresh[m["fx"]["id"]]
                        if m["fx"]["id"] in prices:  # the latest price before kick-off
                            m["price"] = prices[m["fx"]["id"]]
                    played = sum(m["fx"]["state"] == "post" for m in self.matches)
                    self._done(f"{played} of {len(self.matches)} played")
                elif kind == "updated":
                    (added, updated, skipped), path = data
                    msg = (f"Added {added} game(s) to {path.name}, filled in {updated}, "
                           f"{skipped} already there.")
                    self._log(msg)
                    self._done(msg)
                    messagebox.showinfo("Results file updated", msg, parent=self)
                elif kind == "error":
                    self._done("Stopped" if data is None else "Failed")
                    if data:
                        self._log(data)
                        messagebox.showerror("Error", data, parent=self)
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _done(self, status):
        self._busy(False, status)
        self.progress.configure(value=1 if self.matches else 0)
        leagues = sorted({m["fx"]["league"] for m in self.matches})
        self.league_cb.configure(values=[ALL] + leagues)
        if self.league_var.get() not in leagues:
            self.league_var.set(ALL)
        self._refill()

    # --- display ----------------------------------------------------------

    @staticmethod
    def _played(fx):
        return fx["state"] == "post" and fx["hs"] != "" and fx["as"] != ""

    @staticmethod
    def _score90(fx):
        """The 90-minute score of a finished fixture (extra time taken off where it can be)."""
        hs, as_ = int(fx["hs"]), int(fx["as"])
        if fx["detail"] in ("AET", "FT-Pens"):
            evs = lambda side: ", ".join(t for t, red in fx[f"{side}_events"] if not red)
            if len([1 for s in (fx["home_events"] + fx["away_events"]) if not s[1]]) == hs + as_:
                hs, as_ = fm.goals_by_90(evs("home")), fm.goals_by_90(evs("away"))
        return hs, as_

    @staticmethod
    def _half_time(fx):
        """(home, away) goals at half-time from the scorers' minutes, or None if they're incomplete."""
        if fx.get("ht") or fx.get("source") == "football-data":
            return fx.get("ht")
        hs, as_ = int(fx["hs"]), int(fx["as"])
        sides = [[fm.minute(t) for t, red in fx[f"{side}_events"] if not red] for side in ("home", "away")]
        if len(sides[0]) != hs or len(sides[1]) != as_ or None in sides[0] + sides[1]:
            return None
        return tuple(sum(x <= 45 for x in mins) for mins in sides)

    @staticmethod
    def _price(m, outcome):
        """(Ladbrokes price as text, as a decimal) for "H", "D" or "A"; ("", None) without one."""
        frac = (m.get("price") or {}).get(outcome, "")
        return frac, lb.decimal(frac)

    def _value(self, m):
        dec = self._price(m, m["p"]["call"])[1]
        return m["p"]["call_p"] * dec if dec else None

    def _value_bet(self, m):
        """("H" / "D" / "A", value) for whichever of home, draw and away has the biggest
        chance × price, if that is over VALUE; None otherwise (or without prices). Unlike the Call
        this can be a draw: a 30% draw is the likeliest result in hardly any game, but at 7/2 it
        is value."""
        p = m["p"]
        vals = {o: p[k] * dec for o, k in (("H", "home"), ("D", "draw"), ("A", "away"))
                if (dec := self._price(m, o)[1])}
        if not vals:
            return None
        o = max(vals, key=vals.get)
        return (o, vals[o]) if vals[o] > VALUE else None

    def _value_bet_text(self, m):
        vb = self._value_bet(m)
        if not vb:
            return ""
        o, v = vb
        fx = m["fx"]
        name = fx["home_full"] if o == "H" else fx["away_full"] if o == "A" else "Draw"
        return f"{name} {self._price(m, o)[0]} ({v:.2f})"

    @staticmethod
    def _ou_call(m):
        """("O", chance) or ("U", chance): the likelier side of over / under 2.5 goals."""
        o = m["p"]["over2.5"]
        return ("O", o) if o > 0.5 else ("U", 1 - o)

    def _ou_value(self, m):
        side, chance = self._ou_call(m)
        dec = self._price(m, side)[1]
        return chance * dec if dec else None

    @staticmethod
    def _btts_call(m):
        """("Y", chance) or ("N", chance): the likelier answer to both teams to score."""
        b = m["p"]["btts"]
        return ("Y", b) if b > 0.5 else ("N", 1 - b)

    def _btts_value(self, m):
        side, chance = self._btts_call(m)
        dec = self._price(m, side)[1]
        return chance * dec if dec else None

    def _btts_text(self, m):
        side = self._btts_call(m)[0]
        frac = self._price(m, side)[0]
        return f"{'Yes' if side == 'Y' else 'No'} {frac}" if frac else ""

    def _score_value(self, m):
        dec = self._price(m, m["p"]["score"])[1]
        return m["p"]["score_p"] * dec if dec else None

    def _htft_value(self, m):
        dec = self._price(m, m["p"]["htft_call"])[1]
        return m["p"]["htft"][m["p"]["htft_call"]] * dec if dec else None

    def _ou_text(self, m):
        side = self._ou_call(m)[0]
        frac = self._price(m, side)[0]
        return f"{'Over' if side == 'O' else 'Under'} {frac}" if frac else ""

    def _call_text(self, m):
        c, fx = m["p"]["call"], m["fx"]
        return fx["home_full"] if c == "H" else fx["away_full"] if c == "A" else "Draw"

    def _shown(self):
        lg = self.league_var.get()
        return [m for m in self.matches if lg == ALL or m["fx"]["league"] == lg]

    def _refill(self):
        self.match_tree.delete(*self.match_tree.get_children())
        self.grid_tree.delete(*self.grid_tree.get_children())
        self._set_detail([])
        self.by_iid.clear()
        shown = self._shown()
        for m in shown:
            fx, p = m["fx"], m["p"]
            tags, result, htft_hit = (), "", ""
            if self._played(fx):
                hs, as_ = self._score90(fx)
                hit = f"{hs}-{as_}" == p["score"]
                result = f"{hs}-{as_}" + (" ✓" if hit else "")
                ht = self._half_time(fx)
                if ht:
                    result += f" (HT {ht[0]}-{ht[1]})"
                    if p["htft_call"] == f"{fm.result_code(*ht)}/{fm.result_code(hs, as_)}":
                        htft_hit = " ✓"
                tags += ("won",) if fm.result_code(hs, as_) == p["call"] else ("lost",)
            elif fx["state"] == "in":
                result = f"{fx['hs']}-{fx['as']} {fb.status_text(fx)}"
                tags += ("live",)
            if p["call_p"] >= 0.6:
                tags += ("strong",)
            value, ou_value, hf_value = self._value(m), self._ou_value(m), self._htft_value(m)
            bt_value, sc_value = self._btts_value(m), self._score_value(m)
            if value and value > VALUE:
                tags += ("value",)
            iid = self.match_tree.insert("", "end", tags=tags, values=(
                fx["day"].isoformat(), fx["kickoff"].strftime("%H:%M"), fx["league"],
                fx["home_full"], fx["away_full"], pct(p["home"]), pct(p["draw"]), pct(p["away"]),
                self._call_text(m), fm.fair_odds(p["call_p"]), self._price(m, p["call"])[0],
                f"{value:.2f}" if value else "", self._value_bet_text(m), p["score"],
                f"{100 * p['score_p']:.1f}%", self._price(m, p["score"])[0],
                f"{sc_value:.2f}" if sc_value else "", pct(p["over2.5"]), self._ou_text(m),
                f"{ou_value:.2f}" if ou_value else "", pct(p["btts"]), self._btts_text(m),
                f"{bt_value:.2f}" if bt_value else "",
                f"{p['htft_call']} {pct(p['htft'][p['htft_call']])}{htft_hit}",
                self._price(m, p["htft_call"])[0], f"{hf_value:.2f}" if hf_value else "", result))
            self.by_iid[iid] = m
        self._show_results(shown)

    def _show_results(self, shown):
        played = [m for m in shown if self._played(m["fx"])]
        if not played:
            self.results_var.set("")
            self.pl_var.set("")
            return
        right = score = top3 = home = ou = hf = hf_n = 0
        for m in played:
            hs, as_ = self._score90(m["fx"])
            res, sc = fm.result_code(hs, as_), f"{hs}-{as_}"
            right += m["p"]["call"] == res
            score += m["p"]["score"] == sc
            top3 += sc in [s for s, _ in m["p"]["scores"][:3]]
            home += res == "H"
            ou += (m["p"]["over2.5"] > 0.5) == (hs + as_ > 2.5)
            ht = self._half_time(m["fx"])
            if ht:
                hf_n += 1
                hf += m["p"]["htft_call"] == f"{fm.result_code(*ht)}/{res}"
        n = len(played)
        priced = [m for m in played if m.get("price")]

        def pl(pick):  # ", £1 at Ladbrokes +x.xx" on the priced games, like Probable Winners' "£1 at SP"
            bets, _, profit = self._level_stakes(priced, pick)
            return f", £1 at Ladbrokes {profit:+.2f}" if bets else ""

        self.results_var.set(
            f"Results so far: {n} of {len(shown)} played"
            + (f" ({len(priced)} with a Ladbrokes price)" if priced else "")
            + f"  |  Call right {right}/{n} ({100 * right / n:.0f}%){pl(lambda m: m['p']['call'])}"
            f"  |  Likely score right {score}/{n} (in top 3 {top3}){pl(lambda m: m['p']['score'])}"
            f"  |  Over/under 2.5 right {ou}/{n}{pl(lambda m: self._ou_call(m)[0])}"
            + (f"  |  HT/FT right {hf}/{hf_n}{pl(lambda m: m['p']['htft_call'])}" if hf_n else "")
            + f"  |  Home team every time {home}/{n}{pl(lambda m: 'H')}")
        self._show_profit(played)

    def _result_codes(self, m):
        """The 90-minute result in Ladbrokes' codes: H / D / A, O / U, Y / N, the score and HT/FT."""
        hs, as_ = self._score90(m["fx"])
        ht = self._half_time(m["fx"])
        return (fm.result_code(hs, as_), "O" if hs + as_ > 2.5 else "U", "Y" if hs and as_ else "N",
                f"{hs}-{as_}",
                f"{fm.result_code(*ht)}/{fm.result_code(hs, as_)}" if ht else None)

    def _level_stakes(self, priced, pick):
        """(bets, wins, profit) for £1 on pick(m) at Ladbrokes' price in each priced game."""
        bets = wins = 0
        profit = 0.0
        for m in priced:
            o = pick(m)
            dec = self._price(m, o)[1] if o else None
            res = self._result_codes(m) if dec else None
            if not dec or ("/" in o and not res[-1]):  # HT/FT needs the half-time score
                continue
            bets += 1
            if o in res:
                wins += 1
                profit += dec - 1
            else:
                profit -= 1
        return bets, wins, profit

    def _show_profit(self, played):
        """£1 level stakes at Ladbrokes' prices on the played games that had one."""
        priced = [m for m in played if m.get("price")]
        if not priced:
            self.pl_var.set("")
            return

        def line(head, pickers):
            parts = [head]
            for label, pick in pickers:
                bets, wins, profit = self._level_stakes(priced, pick)
                if bets:
                    parts.append(f"{label}: {wins}/{bets} won, {profit:+.2f}")
            return "  |  ".join(parts)

        self.pl_var.set(line(
            f"£1 at Ladbrokes ({len(priced)} of {len(played)} played had a price)",
            (("Call", lambda m: m["p"]["call"]),
             ("Value calls", lambda m: m["p"]["call"] if (self._value(m) or 0) > VALUE else None),
             ("Value bets", lambda m: (self._value_bet(m) or (None,))[0]),
             ("Favourite", lambda m: min("HDA", key=lambda o: self._price(m, o)[1] or 1e9)),
             ("Home every time", lambda m: "H")))
            + "\n" + line(
            "Over / under 2.5",
            (("O/U call", lambda m: self._ou_call(m)[0]),
             ("O/U value calls", lambda m: self._ou_call(m)[0] if (self._ou_value(m) or 0) > VALUE else None),
             ("Over every time", lambda m: "O"),
             ("Under every time", lambda m: "U")))
            + "\n" + line(
            "Both teams to score",
            (("BTTS call", lambda m: self._btts_call(m)[0]),
             ("BTTS value calls", lambda m: self._btts_call(m)[0] if (self._btts_value(m) or 0) > VALUE else None),
             ("Yes every time", lambda m: "Y"),
             ("No every time", lambda m: "N")))
            + "\n" + line(
            "Correct score",
            (("Likely score", lambda m: m["p"]["score"]),
             ("Score value calls", lambda m: m["p"]["score"] if (self._score_value(m) or 0) > VALUE else None),
             ("Favourite", lambda m: min((k for k in m.get("price") or {} if "-" in k),
                                         key=lambda o: self._price(m, o)[1] or 1e9, default=None)),
             ("1-1 every time", lambda m: "1-1")))
            + "\n" + line(
            "Half-time / full-time",
            (("HT/FT call", lambda m: m["p"]["htft_call"]),
             ("HT/FT value calls", lambda m: m["p"]["htft_call"] if (self._htft_value(m) or 0) > VALUE else None),
             ("Favourite", lambda m: min(lb.HTFT.values(), key=lambda o: self._price(m, o)[1] or 1e9)),
             ("H/H every time", lambda m: "H/H"))))

    def _show_match(self, _=None):
        sel = self.match_tree.selection()
        if not sel:
            return
        m = self.by_iid[sel[0]]
        fx, p = m["fx"], m["p"]
        g = p["grid"]
        actual = self._score90(fx) if self._played(fx) else None
        best = p["score"]
        self.grid_title.set(f"Correct score %: {fx['home_full']} (down) v {fx['away_full']} (across)")
        self.grid_tree.delete(*self.grid_tree.get_children())
        for i in range(GRID + 1):
            cells = []
            for j in range(GRID + 1):
                rs = slice(i, i + 1) if i < GRID else slice(GRID, None)
                cs = slice(j, j + 1) if j < GRID else slice(GRID, None)
                v = 100 * g[rs, cs].sum()
                t = f"{v:.1f}" if v >= 0.05 else "·"
                if i < GRID and j < GRID and f"{i}-{j}" == best:
                    t = "*" + t
                if actual and min(actual[0], GRID) == i and min(actual[1], GRID) == j:
                    t = f"[{t}]"
                cells.append(t)
            self.grid_tree.insert("", "end", values=[str(i) if i < GRID else f"{GRID}+"] + cells,
                                  tags=("odd",) if i % 2 else ())

        model = self.model
        lines = [("h", f"{fx['home_full']} v {fx['away_full']}\n"),
                 ("", f"{fx['league']}, {fx['kickoff']:%a %d %b %Y %H:%M}"
                      + (f", {fx['venue']}" if fx["venue"] else "")
                      + (" (neutral ground: no home advantage)" if p["neutral"] else "") + "\n"),
                 ("", f"Expected goals {p['xg_home']:.2f} – {p['xg_away']:.2f}\n")]
        if fx.get("source") == "football-data":
            lines.append(("note", "Fixture and result from football-data.co.uk (ESPN doesn't list "
                                  "this league): no scorers.\n"))
        elif fx.get("source") == "sportapi":
            lines.append(("note", "Fixture and result from SportAPI (ESPN doesn't list this league).\n"))
        if actual:
            lines.append(("up" if fm.result_code(*actual) == p["call"] else "down",
                          f"Result (90 min) {actual[0]}-{actual[1]}"
                          + (f", {fx['hs']}-{fx['as']} {fx['detail']}" if fx["detail"] != "FT" else "") + "\n"))
        lines += [("h", "\nHome / draw / away\n"),
                  ("", f"{fx['home_full']} {pct(p['home'])} ({fm.fair_odds(p['home'])})   "
                       f"Draw {pct(p['draw'])} ({fm.fair_odds(p['draw'])})   "
                       f"{fx['away_full']} {pct(p['away'])} ({fm.fair_odds(p['away'])})\n"),
                  ]
        if m.get("price"):
            names = {"H": fx["home_full"], "D": "Draw", "A": fx["away_full"]}
            lines.append(("h", "\nLadbrokes (price, value = chance × price)\n"))
            for o, key in (("H", "home"), ("D", "draw"), ("A", "away")):
                frac, dec = self._price(m, o)
                if not dec:
                    continue
                v = p[key] * dec
                lines.append(("up" if v > VALUE else "", f"{names[o]} {frac}  ({dec:.2f})  value {v:.2f}\n"))
            for o, label, chance in (("O", "Over 2.5 goals", p["over2.5"]),
                                     ("U", "Under 2.5 goals", 1 - p["over2.5"]),
                                     ("Y", "Both teams to score: yes", p["btts"]),
                                     ("N", "Both teams to score: no", 1 - p["btts"])):
                frac, dec = self._price(m, o)
                if dec:
                    v = chance * dec
                    lines.append(("up" if v > VALUE else "",
                                  f"{label} {frac}  ({dec:.2f})  value {v:.2f}\n"))
        lines.append(("h", "\nMost likely scores (fair odds"
                           + (", Ladbrokes price, value" if m.get("price") else "") + ")\n"))
        for s, v in p["scores"][:10]:
            frac, dec = self._price(m, s)
            lad = f"   {frac:>6} {v * dec:5.2f}" if dec else ""
            lines.append(("up" if dec and v * dec > VALUE else "",
                          f"{s:>5}   {100 * v:4.1f}%   {fm.fair_odds(v):>6}{lad}\n"))
        ht = self._half_time(fx) if actual else None
        actual_hf = f"{fm.result_code(*ht)}/{fm.result_code(*actual)}" if ht else None
        lines.append(("h", "\nHalf-time / full-time (fair odds"
                           + (", Ladbrokes price, value" if m.get("price") else "") + ")\n"))
        lines.append(("note", "half-time result first: D/H = level at half-time, home win at full time\n"))
        for key, v in sorted(p["htft"].items(), key=lambda kv: -kv[1]):
            h, f = key.split("/")
            tag = ("up" if key == p["htft_call"] else "down") if key == actual_hf else ""
            frac, dec = self._price(m, key)
            lad = f"{frac:>6} {v * dec:5.2f}   " if dec else ""
            if dec and v * dec > VALUE and not tag:
                tag = "up"
            lines.append((tag, f"{key}  {100 * v:4.1f}%  {fm.fair_odds(v):>6}  {lad} "
                               f"{HTFT_NAMES[h]} at half-time, {HTFT_NAMES[f]} at full time"
                               + ("   ← result" if key == actual_hf else "") + "\n"))
        if ht:
            lines.append(("", f"Half-time {ht[0]}-{ht[1]}\n"))
        lines.append(("h", "\nGoals\n"))
        for line in (0.5, 1.5, 2.5, 3.5, 4.5):
            o = p[f"over{line}"]
            lines.append(("", f"Over {line} {pct(o)}  /  under {pct(1 - o)}\n"))
        lines.append(("", f"Both teams score {pct(p['btts'])}  /  not {pct(1 - p['btts'])}\n"))
        if model:
            lines.append(("h", "\nRatings\n"))
            for text, _ in fm.why(model, fx["home_full"], fx["away_full"], fx["league"]):
                lines.append(("", text + "\n"))
            for team in (fx["home_full"], fx["away_full"]):
                form = fm.recent_form(self.games, team, before=fx["day"])
                if form:
                    lines.append(("h", f"\n{team}: last {len(form)}\n"))
                    for d, text, lg in form:
                        lines.append(("up" if text[0] == "W" else "down" if text[0] == "L" else "",
                                      f"{d}  {text}  ({lg})\n"))
        lines.append(("note", "\nFair odds = 1 ÷ chance. All figures are for 90 minutes.\n"))
        self._set_detail(lines)

    def _set_detail(self, lines):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        for tag, text in lines:
            self.detail.insert("end", text, tag or ())
        self.detail.configure(state="disabled")

    def _sort(self, tree, col, reverse):
        def key(v):
            if col in ("price", "ou_price", "htft_price", "btts_price", "score_price"):
                d = lb.decimal(str(v).split()[-1] if str(v) else "")
                return (0, d) if d else (1, "")
            s = str(v).lstrip("*[").rstrip("%]✓ ").split("-")[0] if col not in ("date", "time") else str(v)
            try:
                return (0, float(s))
            except ValueError:
                return (1, str(v).lower())
        items = sorted(tree.get_children(), key=lambda i: key(tree.set(i, col)), reverse=reverse)
        for n, i in enumerate(items):
            tree.move(i, "", n)
        tree.heading(col, command=lambda: self._sort(tree, col, not reverse))

    def _export(self):
        rows = [self.by_iid[i] for i in self.match_tree.get_children()]
        if not rows:
            return
        day = rows[0]["fx"]["day"]
        p = filedialog.asksaveasfilename(parent=self, initialdir=HERE / "data",
                                         initialfile=f"football_picks_{day}.csv",
                                         defaultextension=".csv", filetypes=[("CSV files", "*.csv")])
        if not p:
            return
        fields = ["date", "time", "league", "home", "away", "p_home", "p_draw", "p_away", "call",
                  "fair", "price_home", "price_draw", "price_away", "call_price", "value_bet", "value_bet_value",
                  "price_over2.5", "price_under2.5", "price_btts_yes", "price_btts_no",
                  "likely_score_price", "htft_call_price",
                  *[f"price_htft_{h}{f}" for h in "HDA" for f in "HDA"],
                  "xg_home", "xg_away", "likely_score", "likely_score_p",
                  "score_1", "score_1_p", "score_2", "score_2_p",
                  "score_3", "score_3_p", "over2.5", "btts", "htft_call",
                  *[f"htft_{h}{f}" for h in "HDA" for f in "HDA"], "result_90", "half_time", "espn_id"]
        try:
            with open(p, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(fields)
                for m in rows:
                    fx, pr = m["fx"], m["p"]
                    sc = pr["scores"]
                    vb = self._value_bet(m)
                    res = "-".join(map(str, self._score90(fx))) if self._played(fx) else ""
                    ht = self._half_time(fx) if res else None
                    w.writerow([fx["day"], fx["kickoff"].strftime("%H:%M"), fx["league"], fx["home_full"],
                                fx["away_full"], f"{pr['home']:.4f}", f"{pr['draw']:.4f}", f"{pr['away']:.4f}",
                                self._call_text(m), fm.fair_odds(pr["call_p"]),
                                *[self._price(m, o)[0] for o in ("H", "D", "A", pr["call"])],
                                {"H": "Home", "D": "Draw", "A": "Away"}[vb[0]] if vb else "",
                                f"{vb[1]:.2f}" if vb else "",
                                *[self._price(m, o)[0] for o in ("O", "U", "Y", "N", pr["score"],
                                                                  pr["htft_call"],
                                                                  *lb.HTFT.values())],
                                f"{pr['xg_home']:.2f}",
                                f"{pr['xg_away']:.2f}", pr["score"], f"{pr['score_p']:.4f}",
                                sc[0][0], f"{sc[0][1]:.4f}", sc[1][0],
                                f"{sc[1][1]:.4f}", sc[2][0], f"{sc[2][1]:.4f}", f"{pr['over2.5']:.4f}",
                                f"{pr['btts']:.4f}", pr["htft_call"],
                                *[f"{pr['htft'][f'{h}/{f}']:.4f}" for h in "HDA" for f in "HDA"],
                                res, "-".join(map(str, ht)) if ht else "", fx["id"]])
        except OSError as e:
            messagebox.showerror("Export picks", str(e), parent=self)
            return
        self._log(f"wrote {p}")


def main():
    root = tk.Tk()
    root.title("Football predictions")
    root.geometry("1400x850")
    FootballPredictFrame(root).pack(fill="both", expand=True)
    root.mainloop()


if __name__ == "__main__":
    main()
