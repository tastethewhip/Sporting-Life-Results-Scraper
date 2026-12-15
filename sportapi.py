#!/usr/bin/env python3
"""Live scores for Scottish League One and League Two, from sportapi.ai.

ESPN stopped listing these two leagues in September 2025. SportAPI has them with live scores,
scorers and red cards, but needs a key (free: 1,000 requests a day, 7,000 a month). The key is kept
in ~/.config/atrs/sportapi_key, never in the program folder. Without a key, or if SportAPI can't be
reached, football-data.co.uk (football_data.py) is used instead: results a day or two later.

One request gives every game on a day; the scorers need one more for each game, so those are only
asked for when a score changes or every few minutes. Finished days are kept in data/football_cache.

SportAPI's terms allow its data in your own apps and analysis, but not passing on the raw data as a
feed, so football_data.public_copy() makes a version of footieform.csv without it for publishing.

  python sportapi.py                      check the key and show today's games
  python sportapi.py --add                add every game since August 2025 to footieform.csv
  python sportapi.py --add --from 2026-12-01
"""
import argparse
import datetime as dt
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import football as fb

API = "https://sportapi.ai/api"
KEY_FILE = Path.home() / ".config" / "atrs" / "sportapi_key"
CACHE = fb.CACHE / "sportapi"
ALIASES = {"Scottish League One": "sl1", "Scottish League Two": "sl2"}
TABLE_IDS = {"sl1": 78, "sl2": 69}
FIRST_DAY = dt.date(2025, 8, 1)   # SportAPI has nothing for these leagues before this season
LIVE_SECS = 55          # a day's games are asked for again after this long while any are being played
IDLE_SECS = 600         # ... and after this long when none are
DETAIL_SECS = 600       # scorers and red cards of a live game, when its score hasn't changed
STALE_SECS = 900        # if a request fails, the last scores are shown for up to this long
KEEP_BACK = 40          # requests left in the day below which scorers are no longer asked for
STATUS = {"PENS": "FT-Pens", "Cancelled": "Canceled"}   # SportAPI's word -> ESPN's
BBC = "https://www.bbc.co.uk/sport/football/{}/scores-fixtures"   # opened in the browser on double-click

_lock = threading.Lock()
_days = {}       # day -> (time fetched, [game])
_details = {}    # game id -> (time fetched, score, status, detail)
remaining = None  # requests left today, from the last reply


class SportAPIError(OSError):
    pass


# ---- the key --------------------------------------------------------------
def key():
    try:
        return KEY_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def save_key(text):
    """Keep the key in a file only this user can read; an empty one removes it."""
    text = text.strip()
    _days.clear()
    if not text:
        KEY_FILE.unlink(missing_ok=True)
        return
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    os.chmod(KEY_FILE, 0o600)


# ---- fetching -------------------------------------------------------------
def get(path):
    global remaining
    k = key()
    if not k:
        raise SportAPIError("no SportAPI key")
    if not k.isascii() or not k.isprintable():
        raise SportAPIError("the SportAPI key has characters in it that can't be right")
    req = urllib.request.Request(API + path, headers={"X-Api-Key": k, "User-Agent": "football-scores/1.0"})
    for n in range(2):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                left = [int(v) for h in ("X-RateLimit-Remaining", "X-RateLimit-Month-Remaining")
                        if (v := r.headers.get(h, "")).isdigit()]
                remaining = min(left) if left else None
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise SportAPIError("SportAPI refused the key (check it with the SportAPI key button)") from None
            if e.code == 429:
                raise SportAPIError("SportAPI's daily or monthly request limit is used up") from None
            if n or e.code < 500:
                raise SportAPIError(f"SportAPI replied with error {e.code}") from None
        except (OSError, ValueError) as e:
            if n:
                raise SportAPIError(f"SportAPI can't be reached ({e})") from None
        time.sleep(1)


def state(status):
    return {"LIVE": "in", "FT": "post", "AET": "post", "PENS": "post"}.get(status, "pre")


def keep_for(games, now):
    """How long a day's games can be reused: briefly while any should be in play, else longer,
    but never past the next kick-off."""
    waits = [IDLE_SECS]
    for f in games:
        st, ko = state(f["status"]), kickoff(f).timestamp()
        if st == "in" or (f["status"] == "Scheduled" and ko <= now < ko + 4 * 3600):
            return LIVE_SECS
        if f["status"] == "Scheduled" and ko > now:
            waits.append(ko - now)
    return max(LIVE_SECS, min(waits))


def kickoff(f):
    return dt.datetime.fromisoformat(f["kickoff_utc"].replace("Z", "+00:00")).astimezone()


def needs_detail(f, now):
    if state(f["status"]) == "pre" or (remaining is not None and remaining < KEEP_BACK):
        return False
    have = _details.get(f["id"])
    if not have:
        return True
    when, score, status, _ = have
    if score != (f["home_score"], f["away_score"]) or status != f["status"]:
        return True
    # the scorer of a goal, or a late correction, can arrive after the score
    missing = state(f["status"]) == "in" and goals_listed(have[3]) != sum(score_of(f))
    return now - when > (LIVE_SECS * 2 if missing else DETAIL_SECS)


def score_of(f):
    return int(f["home_score"] or 0), int(f["away_score"] or 0)


def goals_listed(detail):
    return sum(e["event_type"] == "goal" for e in detail.get("events") or [])


def day_games(day, use_cache=True):
    """Both leagues' games on one day, with events and half-time score where they have been played."""
    path = CACHE / f"{day:%Y-%m-%d}.json"
    final = day <= dt.date.today() - dt.timedelta(fb.CACHE_AFTER)
    if use_cache and final and path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    with _lock:
        now = time.time()
        kept = _days.get(day)
        if kept and now - kept[0] < keep_for(kept[1], now):
            return kept[1]
        try:
            got = get(f"/fixtures/date/{day:%Y-%m-%d}").get("data") or []
        except SportAPIError:
            if kept and now - kept[0] < STALE_SECS:
                return kept[1]      # a brief failure during a game: leave the last scores showing
            raise
        games, complete = [], True
        for f in got:
            if f.get("league_name") not in ALIASES or not f.get("kickoff_utc"):
                continue
            if needs_detail(f, now):
                try:
                    d = get(f"/fixtures/{f['id']}")["fixture"]
                    _details[f["id"]] = (now, (f["home_score"], f["away_score"]), f["status"], d)
                except (SportAPIError, KeyError):
                    complete = False     # the score still shows, without its scorers
            detail = _details[f["id"]][3] if f["id"] in _details else {}
            if state(f["status"]) != "pre" and not detail:
                complete = False
            games.append({**{k: f.get(k) for k in ("id", "kickoff_utc", "status", "minute", "league_name",
                                                  "home_team", "away_team", "home_score", "away_score",
                                                  "penalty_home", "penalty_away")},
                          "ht_home": detail.get("ht_home"), "ht_away": detail.get("ht_away"),
                          "events": [e for e in detail.get("events") or []
                                     if e.get("event_type") in ("goal", "red_card")]})
        _days[day] = (now, games)
        if final and complete:
            try:
                CACHE.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(games), encoding="utf-8")
                tmp.replace(path)
            except OSError:
                pass
        return games


# ---- into the shape football.parse() gives ------------------------------------
def minute_key(e):
    n = [int(x) for x in re.findall(r"\d+", e.get("minute") or "")]
    return (n + [0, 0])[:2]


def side_events(f, side):
    """[(text, is_red_card)] as football.side_events gives: "A. Bloggs 45'+2' pen"."""
    out = []
    for e in sorted(f["events"], key=minute_key):
        if e.get("team_side") != side:
            continue
        mins = re.sub(r"\+(\d+)$", r"+\1'", e.get("minute") or "")
        red = e["event_type"] == "red_card"
        info = (e.get("extra_info") or "").lower()
        tag = "" if red else " pen" if "pen" in info else " og" if "own" in info else ""
        out.append((f"{e.get('player_name') or '?'} {mins}{tag}".rstrip(), red))
    return out


def to_game(f, names):
    st, ko, alias = state(f["status"]), kickoff(f), ALIASES[f["league_name"]]
    home, away = names.get(f["home_team"], f["home_team"]), names.get(f["away_team"], f["away_team"])
    clock = f.get("minute") or ""
    played = st != "pre"
    hs, as_ = score_of(f) if played else ("", "")
    ht = (f["ht_home"], f["ht_away"])
    return {"id": f"sa:{f['id']}", "alias": alias, "league": f["league_name"], "state": st,
            "detail": (clock or "LIVE") if st == "in" else STATUS.get(f["status"], f["status"]), "clock": clock,
            "kickoff": ko, "day": ko.date(), "home": home, "away": away, "home_full": home, "away_full": away,
            "hid": home, "aid": away, "hs": str(hs), "as": str(as_),
            "hpen": f.get("penalty_home"), "apen": f.get("penalty_away"), "details": [],
            "venue": "", "attendance": "", "url": f"{API}/fixtures/{f['id']}",
            "page": BBC.format(f["league_name"].lower().replace(" ", "-")),
            "home_events": side_events(f, "home") if played else [],
            "away_events": side_events(f, "away") if played else [],
            "ht": tuple(map(int, ht)) if st == "post" and None not in ht else None, "source": "sportapi"}


def espn_names(found, rows):
    """SportAPI team name -> the name the results file uses (ESPN's)."""
    import football_data as fd
    text = lambda v: "" if v is None else str(v)
    return fd.name_map([{"date": kickoff(f).date().isoformat(), "league": f["league_name"],
                         "home": f["home_team"], "away": f["away_team"],
                         "home_score": text(f["home_score"]), "away_score": text(f["away_score"])}
                        for f in found], rows)


def games(start, end, rows, use_cache=True, stop=None, progress=None, days=None):
    """Both leagues' games from start to end (inclusive), or only on these days in that range."""
    start = max(start, FIRST_DAY)
    if days is None:
        days = [start + dt.timedelta(i) for i in range((end - start).days + 1)]
    found = []
    for i, day in enumerate(days):
        if stop and stop():
            break
        found += day_games(day, use_cache)
        if progress:
            progress(i + 1, len(days))
    names = espn_names(found, rows) if found else {}
    out = [to_game(f, names) for f in {f["id"]: f for f in found}.values()]
    return [g for g in out if start <= g["day"] <= end]


def scottish(aliases, start, end, espn_games, rows=None, use_cache=True, stop=None, progress=None):
    """Games for the League One / Two aliases among `aliases` that ESPN gave nothing for: from
    SportAPI if there is a key, otherwise (or for days before SportAPI has any) football-data.

    Returns (games, problem), problem being why SportAPI couldn't be used, or None."""
    import football_data as fd
    import football_model as fm
    have = {g["league"] for g in espn_games}
    want = {name for name, a in ALIASES.items() if a in aliases} - have
    if not want:
        return [], None
    if rows is None:
        try:
            rows = fm.read_results()
        except (OSError, ValueError):
            rows = []
    out, problem, old_end = [], None, end
    if key() and end >= FIRST_DAY:
        try:
            out = games(start, end, rows, use_cache, stop, progress)
            old_end = FIRST_DAY - dt.timedelta(1)
        except SportAPIError as e:
            problem = e
    if start <= old_end and not (stop and stop()):
        out += fd.fixtures(start, old_end, rows)
    return [g for g in out if g["league"] in want], problem


def table(alias):
    """League table in the shape of football.fetch_table."""
    d = get(f"/standings/{TABLE_IDS[alias]}")
    name = next(n for n, a in ALIASES.items() if a == alias)
    rows = [{"pos": str(r["position"]), "team": r["team"]["name"], "p": r["played"], "w": r["won"],
             "d": r["draw"], "l": r["lost"], "f": r["goals_for"], "a": r["goals_against"],
             "gd": f"{r['goal_difference']:+d}" if r["goal_difference"] else "0", "pts": r["points"]}
            for r in d.get("data") or []]
    return [(f"{d.get('season', '')} {name}".strip(), rows)] if rows else []


# ---- the results file -------------------------------------------------------
def days_to_add(rows, start, end):
    """The days worth asking SportAPI for: those with League One / Two games in the results file that
    didn't come from ESPN, and every day since the last of them (every day, if there are none)."""
    known = {dt.date.fromisoformat(r["date"]) for r in rows if r["league"] in ALIASES and not r["espn_id"]}
    known = {d for d in known if d >= FIRST_DAY}
    since = max(known) if known else start
    return [d for i in range((end - start).days + 1)
            if (d := start + dt.timedelta(i)) in known or d >= since]


def add_games(found, path=None):
    """Add finished SportAPI games to the results file, matched by date, league and teams. A game
    already there from football-data has its blanks filled (scorers, red cards); one from ESPN is
    left alone, so that football_data.public_copy() can tell what came from SportAPI."""
    import football_model as fm
    from join_csv_files import append_rows
    path = path or fm.RESULTS_CSV
    rows = [r for g in found if g["state"] == "post" and (r := fb.to_row(g))["status"] in fm.FINISHED]
    if not rows:
        return 0, 0, 0
    fm.upgrade_file(path)
    key_of = lambda r: (r["date"], r["league"], r["home"], r["away"])
    espn = {key_of(r) for r in fm.read_results(path) if r["espn_id"]} if Path(path).exists() else set()
    from_espn = sum(key_of(r) in espn for r in rows)
    rows = [r for r in rows if key_of(r) not in espn]
    if not rows:
        return 0, 0, from_espn
    added, updated, skipped = append_rows(fb.FIELDS, [[r[f] for f in fb.FIELDS] for r in rows], path,
                       key_cols=["date", "league", "home", "away"], fill_blanks=True)
    return added, updated, skipped + from_espn


def main():
    import football_model as fm
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--add", action="store_true", help="add finished games to the results file")
    p.add_argument("--from", dest="start", type=dt.date.fromisoformat, default=FIRST_DAY,
                   help="with --add: first day (default 2025-08-01)")
    p.add_argument("--file", default=str(fm.RESULTS_CSV))
    args = p.parse_args()
    if not key():
        raise SystemExit(f"No key: get a free one at sportapi.ai and put it in {KEY_FILE}")
    today = dt.date.today()
    try:
        rows = fm.read_results(args.file) if Path(args.file).exists() else []
        if args.add:
            show = lambda d, n: print(f"\r{d}/{n} days", end="", flush=True)
            got = games(args.start, today, rows, progress=show,
                        days=days_to_add(rows, max(args.start, FIRST_DAY), today))
            added, updated, skipped = add_games(got, args.file)
            print(f"\nAdded {added} game(s), filled in {updated}, {skipped} already there.")
        else:
            for g in games(today, today, rows):
                print(f"{fb.status_text(g):>9}  {g['home']} {fb.score_text(g)} {g['away']}")
            print("The key works.")
    except SportAPIError as e:
        raise SystemExit(str(e))
    print(f"{remaining} requests left." if remaining is not None else "")


if __name__ == "__main__":
    main()
