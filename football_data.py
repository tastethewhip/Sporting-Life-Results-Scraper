#!/usr/bin/env python3
"""Scottish League One and League Two from football-data.co.uk, for footieform.csv.

ESPN stopped listing these two leagues in September 2025, so their results and fixtures come from
football-data.co.uk's free season files instead (full-time and half-time scores, no scorers).

Team names there are short ("Queen of Sth", "Airdrie Utd"); they are matched to ESPN's names
("Queen of the South", "Airdrieonians") so a team moving between League One and the Championship
stays one team. The match is made from games both sources list (same day, same score), then from
similar names; a name that matches nothing is kept as it is.

  python football_data.py                  add every season since 2023-24 to footieform.csv
  python football_data.py --from 2025      only from the 2025-26 season
  python football_data.py --names          show how the team names are matched
"""
import argparse
import csv
import datetime as dt
import difflib
import io
import re
import time
import urllib.request

import football as fb
import football_model as fm

BASE = "https://www.football-data.co.uk/"
DIVS = {"SC2": "Scottish League One", "SC3": "Scottish League Two"}
LEAGUES = set(DIVS.values())
FIRST_SEASON = 2023       # 2023-24
SCOTTISH = ("Scottish",)  # leagues whose ESPN team names are candidates for matching
# Short names whose ESPN spelling isn't close enough to guess; used only if ESPN has that team
KNOWN = {"Airdrie Utd": "Airdrieonians", "Queen of Sth": "Queen of the South",
         "Inverness C": "Inverness Caledonian Thistle",
         "Inverness CT": "Inverness Caledonian Thistle", "Spartans": "Spartans FC",
         "Morton": "Greenock Morton", "Hamilton": "Hamilton Academical", "Alloa": "Alloa Athletic",
         "Elgin": "Elgin City", "Forfar": "Forfar Athletic", "Stirling": "Stirling Albion",
         "Dunfermline": "Dunfermline Athletic", "Queens Park": "Queen's Park", "Ayr": "Ayr United",
         "Raith Rvs": "Raith Rovers", "Partick": "Partick Thistle", "Clyde": "Clyde",
         "Dumbarton": "Dumbarton", "Bonnyrigg Rose": "Bonnyrigg Rose Athletic"}


KEEP_SECS = 600   # a downloaded file is reused for this long (the Football tab can refresh every minute)
_kept = {}


def get(path):
    """A football-data.co.uk CSV as a list of row dicts (blank lines dropped)."""
    if path in _kept and time.time() - _kept[path][0] < KEEP_SECS:
        return _kept[path][1]
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "football-results/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8-sig", errors="replace")
    rows = [row for row in csv.DictReader(io.StringIO(text)) if row.get("HomeTeam")]
    _kept[path] = (time.time(), rows)
    return rows


def season_code(start_year):
    return f"{start_year % 100:02d}{(start_year + 1) % 100:02d}"


def current_season(today=None):
    today = today or dt.date.today()
    return today.year if today.month >= 7 else today.year - 1


def parse_date(text):
    d, m, y = text.split("/")
    y = int(y) + (2000 if len(y) == 2 else 0)
    return dt.date(y, int(m), int(d))


# ---- team names ---------------------------------------------------------------
def name_map(fd_games, rows):
    """football-data name -> ESPN name, from games in both (same day, league, score), KNOWN, then
    close spellings among Scottish ESPN teams."""
    espn = [r for r in rows if r.get("espn_id") and r["league"].startswith(SCOTTISH)]
    espn_names = sorted({t for r in espn for t in (r["home"], r["away"])})
    by_day = {}
    for r in espn:
        if r.get("home_score", "") != "":
            by_day.setdefault((r["date"], r["league"], r["home_score"], r["away_score"]), []).append(r)
    out = {}
    for g in fd_games:
        same = by_day.get((g["date"], g["league"], g["home_score"], g["away_score"]), [])
        if len(same) == 1:
            out.setdefault(g["home"], same[0]["home"])
            out.setdefault(g["away"], same[0]["away"])
    simple = lambda s: re.sub(r"[^a-z]", "", s.lower().replace("utd", "united").replace("fc", ""))
    for name in sorted({t for g in fd_games for t in (g["home"], g["away"])}):
        if name in out:
            continue
        if KNOWN.get(name) in espn_names:
            out[name] = KNOWN[name]
            continue
        exact = [e for e in espn_names if simple(e) == simple(name) or simple(e).startswith(simple(name))]
        if len(exact) == 1:
            out[name] = exact[0]
            continue
        close = difflib.get_close_matches(name, espn_names, n=1, cutoff=0.8)
        out[name] = close[0] if close else name
    return out


# ---- results and fixtures --------------------------------------------------------
def season_games(div, start_year):
    """A season's finished games for one division, as footieform rows (team names as given)."""
    url_path = f"mmz4281/{season_code(start_year)}/{div}.csv"
    out = []
    for r in get(url_path):
        if r.get("FTHG", "") == "" or r.get("FTAG", "") == "":
            continue
        out.append({"date": parse_date(r["Date"]).isoformat(), "time": r.get("Time", ""),
                    "league": DIVS[div], "status": "FT", "home": r["HomeTeam"],
                    "home_score": r["FTHG"], "away_score": r["FTAG"], "away": r["AwayTeam"],
                    "home_pens": "", "away_pens": "", "home_scorers": "", "away_scorers": "",
                    "red_cards": "", "venue": "", "attendance": "", "espn_id": "",
                    "url": BASE + url_path, "home_ht": r.get("HTHG", ""), "away_ht": r.get("HTAG", "")})
    return out


def upcoming():
    """Coming games in both divisions from football-data's fixtures file (the next few days)."""
    out = []
    for r in get("fixtures.csv"):
        if r.get("Div") in DIVS:
            out.append({"date": parse_date(r["Date"]).isoformat(), "time": r.get("Time", ""),
                        "league": DIVS[r["Div"]], "home": r["HomeTeam"], "away": r["AwayTeam"]})
    return out


def add_to_file(path=fm.RESULTS_CSV, first_season=FIRST_SEASON, last_season=None, log=print):
    """Add every finished League One / Two game from first_season on to the results file.

    A game already there (same date, league and teams, e.g. from ESPN) isn't added again, but its
    blank cells (the half-time score) are filled. Returns (added, updated, skipped)."""
    from join_csv_files import append_rows
    last_season = last_season or current_season()
    games = []
    for year in range(first_season, last_season + 1):
        for div in DIVS:
            try:
                got = season_games(div, year)
            except OSError as e:
                log(f"{DIVS[div]} {year}-{(year + 1) % 100:02d}: {e}")
                continue
            log(f"{DIVS[div]} {year}-{(year + 1) % 100:02d}: {len(got)} games")
            games += got
    if not games:
        return 0, 0, 0
    fm.upgrade_file(path)
    names = name_map(games, fm.read_results(path))
    for g in games:
        g["home"], g["away"] = names.get(g["home"], g["home"]), names.get(g["away"], g["away"])
    return append_rows(fb.FIELDS, [[g[f] for f in fb.FIELDS] for g in games], path,
                       key_cols=["date", "league", "home", "away"], fill_blanks=True)


def fixtures(start, end, rows):
    """Games from start to end (dates) in both divisions, shaped like football.parse() output so the
    predictions tab can show them: played ones (from this season's results) and coming ones."""
    played = []
    for year in range(current_season(start), current_season(end) + 1):
        for div in DIVS:
            try:
                played += season_games(div, year)
            except OSError:
                pass
    coming = []
    try:
        coming = upcoming()
    except OSError:
        pass
    names = name_map(played, rows)
    out, seen = [], set()
    for g, done in [(g, True) for g in played] + [(g, False) for g in coming]:
        day = dt.date.fromisoformat(g["date"])
        if not start <= day <= end:
            continue
        home, away = names.get(g["home"], g["home"]), names.get(g["away"], g["away"])
        key = (g["date"], home, away)
        if key in seen:
            continue
        seen.add(key)
        hh, mm = (g["time"] or "15:00").split(":")[:2]
        out.append(fixture(g["league"], day, int(hh), int(mm), home, away,
                           (g["home_score"], g["away_score"]) if done else None,
                           (int(g["home_ht"]), int(g["away_ht"])) if done and g["home_ht"] != "" else None))
    return out


def table(alias):
    """This season's table worked out from the results, in the shape of football.fetch_table
    (points deductions aren't known)."""
    name = fb.LEAGUES[alias][1]
    div, year = next(d for d, n in DIVS.items() if n == name), current_season()
    t = {}
    for g in season_games(div, year):
        hs, as_ = int(g["home_score"]), int(g["away_score"])
        for team, f, a in ((g["home"], hs, as_), (g["away"], as_, hs)):
            r = t.setdefault(team, dict.fromkeys(("p", "w", "d", "l", "f", "a"), 0))
            r["p"] += 1
            r["w" if f > a else "l" if f < a else "d"] += 1
            r["f"] += f
            r["a"] += a
    rows = [{"team": k, **r, "gd": r["f"] - r["a"], "pts": 3 * r["w"] + r["d"]} for k, r in t.items()]
    rows.sort(key=lambda r: (-r["pts"], -r["gd"], -r["f"], r["team"]))
    for i, r in enumerate(rows, 1):
        r["pos"], r["gd"] = str(i), f"{r['gd']:+d}" if r["gd"] else "0"
    return [(f"{year}-{(year + 1) % 100:02d} {name}", rows)] if rows else []


SPORTAPI = "https://sportapi.ai/"


def public_copy(src, dst, log=print):
    """A copy of the results file without anything from SportAPI, whose terms don't allow its raw
    data to be passed on as a feed: its games are swapped for football-data's (which can be a day or
    two behind) and scorers etc. it filled in on football-data's games are blanked again."""
    with open(src, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    out, dropped = [], []
    for r in rows:
        if r["url"].startswith(SPORTAPI):
            dropped.append(r["date"])
            continue
        if r["url"].startswith(BASE):
            r.update(home_scorers="", away_scorers="", red_cards="")
        out.append(r)
    with open(dst, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out)
    added = 0
    if dropped:
        seasons = [current_season(dt.date.fromisoformat(d)) for d in (min(dropped), max(dropped))]
        added = add_to_file(dst, *seasons, log=lambda m: None)[0]
    log(f"  football/footieform.csv: {len(dropped)} SportAPI game(s) left out, {added} put in from football-data")
    return len(dropped), added


def spfl_page(league, state):
    """The SPFL page opened on double-click: results for a finished game, fixtures for one not
    played yet, Match Day Live for one being played."""
    if state == "in":
        return "https://spfl.co.uk/match-day"
    name = league.lower().replace("scottish ", "").replace(" ", "-")
    return f"https://spfl.co.uk/league/{name}/{'results' if state == 'post' else 'fixtures'}"


def fixture(league, day, hh, mm, home, away, score=None, ht=None):
    alias = next(a for a, (_, n) in fb.LEAGUES.items() if n == league)
    ko = dt.datetime(day.year, day.month, day.day, hh, mm).astimezone()
    return {"id": f"fd:{day}:{home}:{away}", "alias": alias, "league": league,
            "state": "post" if score else "pre", "detail": "FT" if score else "Scheduled", "clock": "",
            "kickoff": ko, "day": day, "home": home, "away": away, "home_full": home, "away_full": away,
            "hid": home, "aid": away, "hs": score[0] if score else "", "as": score[1] if score else "",
            "hpen": None, "apen": None, "details": [], "venue": "", "attendance": "",
            "url": BASE + "scotlandm.php",
            "page": spfl_page(league, "post" if score else "pre"), "home_events": [], "away_events": [], "ht": ht,
            "source": "football-data"}


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--file", default=str(fm.RESULTS_CSV))
    p.add_argument("--from", dest="first", type=int, default=FIRST_SEASON,
                   help="first season, by the year it starts (default 2023 = 2023-24)")
    p.add_argument("--names", action="store_true", help="show the team-name matching and stop")
    args = p.parse_args()
    if args.names:
        games = [g for y in range(args.first, current_season() + 1) for d in DIVS for g in season_games(d, y)]
        for k, v in sorted(name_map(games, fm.read_results(args.file)).items()):
            print(f"  {k:<22} -> {v}{'' if k != v else '   (kept as is)'}")
        return
    added, updated, skipped = add_to_file(args.file, args.first)
    print(f"Added {added} game(s), filled in {updated}, {skipped} already there.")


if __name__ == "__main__":
    main()
