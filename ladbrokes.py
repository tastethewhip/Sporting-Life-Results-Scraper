#!/usr/bin/env python3
"""Ladbrokes prices for the football predictions tab: match betting (home / draw / away),
over / under 2.5 goals, half-time / full-time (double result), both teams to score and correct score.

Prices come from Ladbrokes' public price feed (the same one their website reads), for games that
haven't kicked off yet: once a game starts Ladbrokes changes or suspends its prices, so the tab
keeps the last price it saw before kick-off. Nothing is saved.

Ladbrokes' team names differ from ESPN's ("Fulham FC", "Boreham Wood FC"), so a fixture is matched
to a Ladbrokes game by kick-off time first, then by the closest team names.

  python ladbrokes.py                 tomorrow's prices
  python ladbrokes.py 2026-12-19      that day's prices
"""
import datetime as dt
import difflib
import json
import re
import sys
import urllib.request

FEED = "https://ss-aka-ori.ladbrokes.com/openbet-ssviewer/Drilldown/2.31/"
# Ladbrokes' football "classes" (country / competition groups) covering every league the tab can show
CLASSES = {"97": "English", "158": "Scottish", "165": "UEFA Club Competitions",
           "826": "Champions League Matches", "166": "Spanish", "120": "Italian", "105": "German",
           "102": "French", "115": "International"}
KICKOFF_SLACK = dt.timedelta(minutes=20)   # kick-off times that differ by this much can still match
NAME_CUTOFF = 0.55                         # lowest average name likeness that counts as a match
# Ladbrokes numbers the nine half-time / full-time results 1-9 in this order
HTFT = {str(i + 1): f"{h}/{f}" for i, (h, f) in enumerate((h, f) for h in "HDA" for f in "HDA")}
DROP = {"fc", "afc", "cf", "sc", "ac", "the", "of", "city", "town", "united", "utd"}


def _get(path):
    req = urllib.request.Request(FEED + path, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["SSResponse"]["children"]


def _utc(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch(start, end):
    """Games from start to end (dates, inclusive) not yet kicked off, each a dict with kickoff (UTC),
    competition, home, away and prices {"H": "13/8", "D": "11/4", "A": "11/8", "O": "19/20", "U": "4/5"}
    (O / U: over / under 2.5 goals) and "H/H" ... "A/A" (half-time / full-time) and "Y" / "N" (both teams to score: yes / no) and
    "2-1" etc. (correct score, home goals first); any may be missing."""
    since = max(dt.datetime.combine(start, dt.time(), dt.timezone.utc) - dt.timedelta(hours=2),
                dt.datetime.now(dt.timezone.utc))
    until = dt.datetime.combine(end + dt.timedelta(1), dt.time(), dt.timezone.utc) + dt.timedelta(hours=2)
    if since >= until:
        return []
    path = (f"EventToOutcomeForClass/{','.join(CLASSES)}?translationLang=en&responseFormat=json"
            f"&simpleFilter=event.startTime:greaterThanOrEqual:{_utc(since)}"
            f"&simpleFilter=event.startTime:lessThan:{_utc(until)}"
            "&simpleFilter=event.isStarted:isFalse"
            "&simpleFilter=market.templateMarketName:intersects:|Match%20Betting|,|Over/Under%20Total%20Goals|,|Half-Time/Full-Time|,|Both%20Teams%20to%20Score|,|Correct%20Score|"
            "&prune=event&prune=market")
    out, seen = [], set()
    for child in _get(path):
        ev = child.get("event")
        if not ev or ev["id"] in seen or " v " not in ev.get("name", ""):
            continue
        seen.add(ev["id"])
        prices = {}
        for mk in ev.get("children", []):
            market = mk.get("market", {})
            if market.get("templateMarketName") == "Match Betting":
                codes = {"H": "H", "D": "D", "A": "A"}
            elif market.get("templateMarketName", "").lower() == "half-time/full-time":
                codes = HTFT
            elif market.get("templateMarketName", "").lower() == "correct score":
                codes = "score"   # "2,1," = 2-1 to the home team
            elif market.get("templateMarketName", "").lower() == "both teams to score":
                codes = None   # its outcomes have no codes: "Yes" / "No"
            elif market.get("rawHandicapValue") == "2.5":
                codes = {"H": "O", "L": "U"}   # over / under use H(igh) / L(ow)
            else:
                continue
            for oc in market.get("children", []):
                o = oc.get("outcome", {})
                p = [x["price"] for x in o.get("children", []) if "price" in x]
                if codes == "score":
                    goals = (o.get("outcomeMeaningScores") or "").strip(",").split(",")
                    code = f"{goals[0]}-{goals[1]}" if len(goals) == 2 and all(g.isdigit() for g in goals) else None
                elif codes is None:
                    code = {"yes": "Y", "no": "N"}.get(o.get("name", "").strip("|").lower())
                else:
                    code = codes.get(o.get("outcomeMeaningMinorCode"))
                if p and code and o.get("outcomeStatusCode", "A") == "A":
                    prices[code] = f'{p[0]["priceNum"]}/{p[0]["priceDen"]}'
        if not prices:
            continue
        home, away = ev["name"].split(" v ", 1)
        out.append({"id": ev["id"], "competition": ev.get("typeName", ""), "home": home.strip(),
                    "away": away.strip(), "prices": prices,
                    "kickoff": dt.datetime.fromisoformat(ev["startTime"].replace("Z", "+00:00"))})
    return out


def decimal(frac):
    """'13/8' -> 2.625, 'EVS' / '1/1' -> 2.0."""
    m = re.match(r"(\d+)/(\d+)$", frac or "")
    if m and int(m[2]):
        return 1 + int(m[1]) / int(m[2])
    return 2.0 if (frac or "").upper().startswith("EV") else None


def _norm(name):
    s = re.sub(r"[^a-z0-9 ]", " ", name.lower().replace("&", " and ").replace("'", ""))
    words = [w for w in s.split() if w not in DROP]
    return " ".join(words) or s.strip()


def _like(a, b):
    a, b = _norm(a), _norm(b)
    if a == b:
        return 1.0
    if a and b and (a in b or b in a):
        return 0.9
    return difflib.SequenceMatcher(None, a, b).ratio()


def match(fixtures, games):
    """{fixture id: Ladbrokes game} for the fixtures that can be matched (each game used once)."""
    pairs = []
    for f in fixtures:
        for g in games:
            if abs(f["kickoff"] - g["kickoff"]) > KICKOFF_SLACK:
                continue
            score = (_like(f["home_full"], g["home"]) + _like(f["away_full"], g["away"])) / 2
            if score >= NAME_CUTOFF:
                pairs.append((score, f["id"], g["id"], g))
    out, used = {}, set()
    for score, fid, gid, g in sorted(pairs, key=lambda p: -p[0]):
        if fid not in out and gid not in used:
            out[fid] = g
            used.add(gid)
    return out


def main():
    day = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else dt.date.today() + dt.timedelta(1)
    games = fetch(day, day)
    for g in sorted(games, key=lambda g: (g["kickoff"], g["competition"])):
        p = g["prices"]
        print(f"{g['kickoff'].astimezone():%H:%M}  {g['competition'][:24]:24} {g['home']} v {g['away']}"
              f"   {p.get('H', '-')} / {p.get('D', '-')} / {p.get('A', '-')}"
              f"   over 2.5 {p.get('O', '-')}, under {p.get('U', '-')}"
              f"   BTTS yes {p.get('Y', '-')}, no {p.get('N', '-')}")
    print(f"{len(games)} games")


if __name__ == "__main__":
    main()
