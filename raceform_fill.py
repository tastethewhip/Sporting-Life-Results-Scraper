"""Fill blanks in raceform.csv: comments (by re-scraping Sporting Life) and runner times.

Comments: Sporting Life publishes them a day or two after the race, so runners added
straight after racing have none. fill_from_scrape() re-fetches the races that still have
blank comments, ignoring the cache, and fills blank cells of runners already in the file
(it never adds rows or overwrites a value).

Times: fill_times() works them out the way Racing Post does, as below.

Sporting Life only gives the winner's time, so runners added from it have no time.
Racing Post's time for each finisher is the winner's time plus the distance beaten
(ovr_btn) converted at a set number of lengths per second. Since late October 2025:

                 good/firm/standard   soft/heavy/yielding
    Flat                 6                    5
    Jumps                5                    4

Checked against Jan-Apr 2026 Racing Post data: 90% of times identical, 99.5% within
0.04s (Racing Post now uses timing data for some runners, which no formula reproduces).

Only blank times of finishers in races whose winner has a time are filled; nothing
else in the file changes. Races before SINCE are left alone (they use the older scale).
"""
import collections
import csv
import datetime as dt
import re
import tempfile
from pathlib import Path

import sl_results
from export_dialog import RP_LAYOUT
from join_csv_files import append_rows

SINCE = "2025-11-01"
KEY = ["date", "race_id", "horse"]


def secs(t):
    """'1:49.75' or '59.85' -> seconds, or None."""
    m = re.fullmatch(r"(?:(\d+):)?(\d+(?:\.\d+)?)", (t or "").strip())
    return None if not m else int(m.group(1) or 0) * 60 + float(m.group(2))


def fmt(s):
    """Seconds -> Racing Post style 'm:ss.xx'."""
    m, s = divmod(round(s, 2), 60)
    return f"{int(m)}:{s:05.2f}"


def lengths_per_second(race_type, going):
    g = (going or "").lower()
    soft = any(w in g for w in ("soft", "heavy", "yielding")) and not g.startswith("good to")
    if race_type == "Flat":
        return 5 if soft else 6
    return 4 if soft else 5


def fill_times(path, since=SINCE):
    """Fill blank finisher times in the CSV at path. Returns (times_filled, races_affected)."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = [h.strip() for h in next(reader)]
        missing = [c for c in KEY + ["pos", "time", "ovr_btn", "type", "going"] if c not in header]
        if missing:
            raise ValueError(f"{path} has no column called {', '.join(missing)}.")
        I = {c: i for i, c in enumerate(header)}
        races = collections.defaultdict(list)
        for row in reader:
            if row and row[I["date"]] >= since:
                races[(row[I["date"]], row[I["race_id"]])].append(row)

    rows, affected = [], set()
    for race, runners in races.items():
        winners = [r for r in runners if r[I["pos"]].strip() == "1"]
        win_time = secs(winners[0][I["time"]]) if len(winners) == 1 else None
        if win_time is None:
            continue
        for r in runners:
            if r[I["time"]].strip() or not r[I["pos"]].strip().isdigit():
                continue
            try:
                beaten = float(r[I["ovr_btn"]])
            except ValueError:
                continue
            new = [""] * len(header)
            for c in KEY:
                new[I[c]] = r[I[c]]
            new[I["time"]] = fmt(win_time + beaten / lengths_per_second(r[I["type"]], r[I["going"]]))
            rows.append(new)
            affected.add(race)
    if not rows:
        return 0, 0
    _, updated, _ = append_rows(header, rows, str(path), key_cols=KEY, fill_blanks=True)
    return updated, len(affected)


def _read_header(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [h.strip() for h in next(csv.reader(f))]


def scan_days(path, start, end):
    """For ISO dates between start and end (inclusive), returns (days_in_file, days_with_blank_comments):
    the dates that have any rows in path, and those with a runner whose comment is blank."""
    start, end = start.isoformat(), end.isoformat()
    present, blank = set(), set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = [h.strip() for h in next(reader)]
        d, c = header.index("date"), header.index("comment")
        for row in reader:
            if row and start <= row[d] <= end:
                present.add(row[d])
                if not row[c].strip():
                    blank.add(row[d])
    return sorted(present), sorted(blank)


def fill_from_scrape(path, days, stop=None, on_day=None, delay=1.0):
    """Re-fetch from Sporting Life, ignoring the cache, the races on these days (ISO dates) that
    have runners with a blank comment, and fill blank cells of runners already in path.
    Returns (comments_filled, rows_updated, days_done).

    Only those races are fetched (plus one list page per day), so it's quick. Pages go to a
    temporary folder: the usual output folder and its cache are left alone.
    on_day(i, n, day, races) reports progress; setting stop (threading.Event) ends it early, and
    whatever was fetched by then is still filled in.
    """
    header = [h for _, h in RP_LAYOUT]
    if _read_header(path) != header:
        raise ValueError(f"{path} doesn't have raceform.csv's columns.")
    I = {c: i for i, c in enumerate(header)}
    wanted = set(days)
    blank_comment = {}                      # runner key -> is its comment blank?
    races_needed = collections.defaultdict(set)  # day -> race ids with a blank comment
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        next(reader)
        for row in reader:
            if row and row[0] in wanted:
                blank = not row[I["comment"]].strip()
                blank_comment[tuple(row[I[c]] for c in KEY)] = blank
                if blank:
                    races_needed[row[0]].add(row[I["race_id"]])

    client = sl_results.Client(delay=delay)
    rows, comments, done = [], 0, 0
    with tempfile.TemporaryDirectory() as tmp:
        raw_dir = Path(tmp) / "raw"
        for i, day in enumerate(days):
            if stop is not None and stop.is_set():
                break
            ids = races_needed.get(day, set())
            if on_day:
                on_day(i, len(days), day, len(ids))
            summaries = [(ms, rs) for ms, rs in sl_results.day_races(client, dt.date.fromisoformat(day), False)
                         if str(rs["race_summary_reference"]["id"]) in ids]
            for ms, rs in summaries:
                if stop is not None and stop.is_set():
                    break
                try:
                    race = sl_results.fetch_race(client, raw_dir, ms, rs, refresh=True)
                except RuntimeError:
                    continue  # the site gave up on this race; try again another time
                if not race:
                    continue
                race_row = sl_results.race_row(race)
                for runner in sl_results.runner_rows(race):
                    if runner.get("status") in sl_results.NON_RUNNER:
                        continue
                    full = {**race_row, **runner}
                    row = ["" if (v := (full.get(f) if f else None)) is None else str(v)
                           for f, _ in RP_LAYOUT]
                    key = tuple(row[I[c]] for c in KEY)
                    if key in blank_comment:  # only runners already in the file
                        rows.append(row)
                        comments += blank_comment[key] and bool(row[I["comment"]].strip())
            else:
                done += 1
    if not rows:
        return 0, 0, done
    _, updated, _ = append_rows(header, rows, str(path), key_cols=KEY, fill_blanks=True)
    return comments, updated, done


if __name__ == "__main__":
    import sys
    target = sys.argv[1] if len(sys.argv) > 1 else "raceform/form_2015-present/form_2015-present/raceform.csv"
    filled, n = fill_times(target)
    print(f"Filled {filled} time(s) in {n} race(s).")
