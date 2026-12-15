#!/usr/bin/env python3
"""Football match predictions: a Dixon-Coles model fitted to the football results CSV.

Each team gets an attack and a defence rating (plus a home advantage), fitted to its results with
recent games counting more. Goals for each side are then Poisson, with Dixon and Coles' correction
for the low scores (0-0, 1-0, 0-1, 1-1), which gives a probability for every correct score and from
those home / draw / away, over/under and both-teams-to-score.

Teams are also grouped by their league, so a team with few games (just promoted, or a European
side met once) starts from its league's average rather than from the average of every team.

Predictions are for 90 minutes. Extra time and penalties in cup games are left out: for those games
the 90-minute score is rebuilt from the scorers' minutes.

Used by the Football predictions tab (football_predict_gui.py). From a terminal:

  python football_model.py                     back-test on the last 120 days and print the results
  python football_model.py --day 2026-12-20    predictions for a day's fixtures (fetched from ESPN)
"""
import argparse
import csv
import datetime as dt
import math
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
RESULTS_CSV = HERE / "data" / "footieform.csv"

HALF_LIFE = 180       # days: a game this old counts half as much as one today
RIDGE_TEAM = 4.0      # pull of a team's ratings toward its league's average (bigger = stronger pull)
RIDGE_LEAGUE = 0.2    # pull of a league's average toward the overall average
MAX_GOALS = 10        # score grid is 0..MAX_GOALS for each side
FINISHED = ("FT", "AET", "FT-Pens")
CUPS = ("FA Cup", "EFL Cup", "Scottish Cup", "Scottish League Cup", "Champions League",
        "Europa League", "Conference League", "World Cup", "European Championship")
EUROPE = ("Champions League", "Europa League", "Conference League")
OTHER_EUROPE = "Other European clubs"
OTHER_CUP = "Other cup teams"


# ---- reading results ------------------------------------------------------
def minute(text):
    """"45'+10'" -> 45, "89'" -> 89, "105'" -> 105; None if there's no minute."""
    m = re.search(r"(\d+)'", text)
    return int(m.group(1)) if m else None


def goals_by_90(scorers):
    """Goals in a scorers string ("A. Bloggs 12', B. Smith 90'+3' pen") scored by the 90th minute."""
    n = 0
    for s in (scorers or "").split(", "):
        m = minute(s)
        if m is not None and m <= 90:
            n += 1
    return n


def first_half(scorers, goals):
    """Goals by half-time from a scorers string, or None if it doesn't list all `goals` goals."""
    mins = [minute(s) for s in (scorers or "").split(", ")]
    mins = [x for x in mins if x is not None]
    return sum(x <= 45 for x in mins) if len(mins) == goals else None


def read_results(path=RESULTS_CSV):
    """Every row of the results CSV, as dicts (fixtures and postponed games included)."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def finished(rows):
    """Played games as dicts with day (date), league, home, away, hg, ag (90-minute goals), venue."""
    out = []
    for r in rows:
        if r.get("status") not in FINISHED or r.get("home_score", "") == "" or r.get("away_score", "") == "":
            continue
        hg, ag = int(r["home_score"]), int(r["away_score"])
        if r["status"] != "FT":  # went to extra time: rebuild the 90-minute score from the minutes
            listed = sum(1 for side in ("home_scorers", "away_scorers")
                         for s in (r.get(side) or "").split(", ") if minute(s) is not None)
            if listed == hg + ag:
                hg, ag = goals_by_90(r.get("home_scorers")), goals_by_90(r.get("away_scorers"))
            elif r["status"] == "AET":
                continue  # scorers missing: the 90-minute score can't be known
            # (on penalties with scorers missing it was level after 90 or 120: keep the level score)
        if r.get("home_ht", "") != "" and r.get("away_ht", "") != "":
            hh, ha = int(r["home_ht"]), int(r["away_ht"])  # stored (football-data games have no scorers)
        else:
            hh = first_half(r.get("home_scorers"), int(r["home_score"]))
            ha = first_half(r.get("away_scorers"), int(r["away_score"]))
        out.append({"day": dt.date.fromisoformat(r["date"]), "league": r["league"], "home": r["home"],
                    "away": r["away"], "hg": hg, "ag": ag, "venue": r.get("venue", ""),
                    "id": r.get("espn_id", ""),
                    "ht": (hh, ha) if hh is not None and ha is not None else None})
    out.sort(key=lambda g: g["day"])
    return out


# ---- the model ------------------------------------------------------------
def team_leagues(games):
    """team -> the league it's in now (its latest league game), else a catch-all group."""
    league, seen = {}, set()
    for g in games:
        for t in (g["home"], g["away"]):
            seen.add(t)
            if g["league"] not in CUPS:
                league[t] = g["league"]
    for g in games:
        for t in (g["home"], g["away"]):
            if t not in league:
                league[t] = OTHER_EUROPE if g["league"] in EUROPE else OTHER_CUP
    return league


def home_grounds(games):
    """team -> the venue of most of its home games (to spot neutral grounds: cup finals etc.)."""
    c = defaultdict(Counter)
    for g in games:
        if g["venue"]:
            c[g["home"]][g["venue"]] += 1
    return {t: v.most_common(1)[0][0] for t, v in c.items()}


def is_neutral(home, venue, grounds):
    return bool(venue) and home in grounds and venue != grounds[home]


def fit(games, cutoff=None, half_life=HALF_LIFE, ridge_team=RIDGE_TEAM, ridge_league=RIDGE_LEAGUE):
    """Fit the model to games played before cutoff (a date; default: all of them).

    Log goal rate of side t against side o = mu + home (if t is at home) + att[t] + latt[league of t]
    - def[o] - ldef[league of o]; fitted by weighted Poisson regression (Newton's method) with
    ridge penalties, then the Dixon-Coles rho by a 1-D search."""
    games = [g for g in games if cutoff is None or g["day"] < cutoff]
    if not games:
        raise ValueError("No finished games to fit the model to.")
    last = max(g["day"] for g in games)
    ref = cutoff or last + dt.timedelta(1)
    league = team_leagues(games)
    grounds = home_grounds(games)
    teams = sorted(league)
    leagues = sorted(set(league.values()))
    ti = {t: i for i, t in enumerate(teams)}
    li = {l: i for i, l in enumerate(leagues)}
    nT, nL = len(teams), len(leagues)
    # parameter layout: mu, home, att[nT], def[nT], latt[nL], ldef[nL]
    A, D, LA, LD = 2, 2 + nT, 2 + 2 * nT, 2 + 2 * nT + nL
    P = 2 + 2 * nT + 2 * nL

    rows, y, w = [], [], []
    for g in games:
        wt = 0.5 ** ((ref - g["day"]).days / half_life)
        home_adv = 0.0 if is_neutral(g["home"], g["venue"], grounds) else 1.0
        for t, o, goals, h in ((g["home"], g["away"], g["hg"], home_adv), (g["away"], g["home"], g["ag"], 0.0)):
            rows.append((ti[t], ti[o], li[league[t]], li[league[o]], h))
            y.append(goals)
            w.append(wt)
    R = np.array(rows)
    y, w = np.array(y, float), np.array(w, float)
    n = len(y)
    # each observation touches 6 parameters with these signs (home column holds h, the 0/1 flag)
    idx = np.stack([np.zeros(n, int), np.ones(n, int), A + R[:, 0].astype(int), D + R[:, 1].astype(int),
                    LA + R[:, 2].astype(int), LD + R[:, 3].astype(int)], axis=1)
    val = np.stack([np.ones(n), R[:, 4], np.ones(n), -np.ones(n), np.ones(n), -np.ones(n)], axis=1)

    pen = np.zeros(P)
    pen[A:LA] = ridge_team
    pen[LA:] = ridge_league
    beta = np.zeros(P)
    beta[0] = math.log(max(y.mean(), 0.1))
    for _ in range(30):
        eta = (beta[idx] * val).sum(1)
        mu = np.exp(eta)
        grad = np.zeros(P)
        np.add.at(grad, idx, (w * (y - mu))[:, None] * val)
        grad -= pen * beta
        H = np.zeros((P, P))
        wm = (w * mu)[:, None, None] * val[:, :, None] * val[:, None, :]
        np.add.at(H, (idx[:, :, None], idx[:, None, :]), wm)
        H += np.diag(pen)
        step = np.linalg.solve(H + 1e-9 * np.eye(P), grad)
        beta += step
        if np.abs(step).max() < 1e-7:
            break

    m = {"teams": teams, "leagues": leagues, "league_of": league, "grounds": grounds,
         "mu": beta[0], "home": beta[1],
         "att": dict(zip(teams, beta[A:D])), "def": dict(zip(teams, beta[D:LA])),
         "latt": dict(zip(leagues, beta[LA:LD])), "ldef": dict(zip(leagues, beta[LD:])),
         "games": Counter(t for g in games for t in (g["home"], g["away"])),
         "first": games[0]["day"], "last": last, "n": len(games), "rho": 0.0}

    # Dixon-Coles rho: only the four low scores are touched
    lam = np.array([rate(m, g["home"], g["away"], not is_neutral(g["home"], g["venue"], grounds))
                    for g in games])
    hg = np.array([g["hg"] for g in games])
    ag = np.array([g["ag"] for g in games])
    gw = w[::2]
    best = (-np.inf, 0.0)
    for rho in np.arange(-0.25, 0.101, 0.005):
        tau = np.ones(len(games))
        l1, l2 = lam[:, 0], lam[:, 1]
        tau[(hg == 0) & (ag == 0)] = (1 - l1 * l2 * rho)[(hg == 0) & (ag == 0)]
        tau[(hg == 0) & (ag == 1)] = (1 + l1 * rho)[(hg == 0) & (ag == 1)]
        tau[(hg == 1) & (ag == 0)] = (1 + l2 * rho)[(hg == 1) & (ag == 0)]
        tau[(hg == 1) & (ag == 1)] = 1 - rho
        if (tau <= 0).any():
            continue
        ll = (gw * np.log(tau)).sum()
        if ll > best[0]:
            best = (ll, float(rho))
    m["rho"] = best[1]

    # half-time / full-time: the share of goals scored in the first half, from the scorers' minutes
    with_ht = [(g, wt) for g, wt in zip(games, gw) if g["ht"]]
    goals = sum(wt * (g["hg"] + g["ag"]) for g, wt in with_ht)
    m["half1"] = sum(wt * sum(g["ht"]) for g, wt in with_ht) / goals if goals else 0.45
    m["n_ht"] = len(with_ht)
    return m


def strength(m, team, kind):
    """A team's attack or defence on the log scale, its league's average included."""
    lg = m["league_of"].get(team)
    base = (m["latt"] if kind == "att" else m["ldef"]).get(lg, 0.0)
    return base + m[kind].get(team, 0.0)


def rate(m, home, away, home_adv=True, league=None):
    """Expected goals (home, away). A team the model hasn't seen takes the fixture's league average."""
    def s(t, kind):
        if t in m[kind]:
            return strength(m, t, kind)
        return (m["latt"] if kind == "att" else m["ldef"]).get(league, 0.0)
    lh = math.exp(m["mu"] + (m["home"] if home_adv else 0) + s(home, "att") - s(away, "def"))
    la = math.exp(m["mu"] + s(away, "att") - s(home, "def"))
    return lh, la


def score_grid(lh, la, rho, n=MAX_GOALS):
    """P[home goals, away goals] for 0..n each, Dixon-Coles adjusted, summing to 1."""
    k = np.arange(n + 1)
    fact = np.array([math.factorial(i) for i in k], float)
    ph = np.exp(-lh) * lh ** k / fact
    pa = np.exp(-la) * la ** k / fact
    g = np.outer(ph, pa)
    g[0, 0] *= 1 - lh * la * rho
    g[0, 1] *= 1 + lh * rho
    g[1, 0] *= 1 + la * rho
    g[1, 1] *= 1 - rho
    g = np.clip(g, 0, None)
    return g / g.sum()


def markets(g):
    """Probabilities from a score grid."""
    n = g.shape[0]
    i, j = np.indices(g.shape)
    tot = i + j
    out = {"home": g[i > j].sum(), "draw": g[i == j].sum(), "away": g[i < j].sum(),
           "btts": g[(i > 0) & (j > 0)].sum()}
    for line in (0.5, 1.5, 2.5, 3.5, 4.5):
        out[f"over{line}"] = g[tot > line].sum()
    flat = sorted(((g[a, b], a, b) for a in range(n) for b in range(n)), reverse=True)
    out["scores"] = [(f"{a}-{b}", p) for p, a, b in flat]
    return out


def predict(m, home, away, league=None, venue=""):
    neutral = is_neutral(home, venue, m["grounds"])
    lh, la = rate(m, home, away, not neutral, league)
    g = score_grid(lh, la, m["rho"])
    out = markets(g)
    out.update(xg_home=lh, xg_away=la, grid=g, neutral=neutral)
    p = {"H": out["home"], "D": out["draw"], "A": out["away"]}
    out["call"] = max(p, key=p.get)
    out["call_p"] = p[out["call"]]
    # likely score: the likeliest one that agrees with the call. The likeliest of all is 1-1 in most
    # games (a win's chance is spread over 1-0, 2-1, 2-0..., a draw's is mostly on 1-1).
    out["score"], out["score_p"] = next(
        (s, v) for s, v in out["scores"] if result_code(*map(int, s.split("-"))) == out["call"])
    out["htft"] = htft(lh, la, m.get("half1", 0.45), p)
    # the likeliest double result that ends in the call, so it agrees with the likely score
    out["htft_call"] = max((k for k in out["htft"] if k.endswith(out["call"])), key=out["htft"].get)
    return out


def htft(lh, la, half1, ft):
    """Half-time / full-time double result: {'H/H': p, 'D/H': p, ...} (half-time first).

    Each half's goals are Poisson, half1 of the expected goals coming before half-time; the nine
    chances are then scaled so the full-time results add up to the full model's home / draw / away."""
    n = MAX_GOALS
    k = np.arange(n + 1)
    fact = np.array([math.factorial(i) for i in k], float)
    pois = lambda lam: np.exp(-lam) * lam ** k / fact
    first = np.outer(pois(lh * half1), pois(la * half1))
    second = np.outer(pois(lh * (1 - half1)), pois(la * (1 - half1)))
    # second-half goal difference distribution
    i, j = np.indices(second.shape)
    d2 = np.bincount((i - j + n).ravel(), weights=second.ravel(), minlength=2 * n + 1)
    out = Counter()
    for a in range(n + 1):
        for b in range(n + 1):
            p1 = first[a, b]
            if p1 < 1e-12:
                continue
            ht = result_code(a, b)
            lead = a - b
            for diff in range(-n, n + 1):
                q = d2[diff + n]
                if q:
                    out[f"{ht}/{result_code(lead + diff, 0)}"] += p1 * q
    for r in "HDA":  # match the full model's home / draw / away
        tot = sum(v for key, v in out.items() if key.endswith(r))
        if tot:
            for key in [x for x in out if x.endswith(r)]:
                out[key] *= ft[r] / tot
    keys = [f"{h}/{f}" for h in "HDA" for f in "HDA"]
    total = sum(out[x] for x in keys)
    return {x: out[x] / total for x in keys}


def result_code(hg, ag):
    return "H" if hg > ag else "A" if hg < ag else "D"


def fair_odds(p):
    return f"{1 / p:.2f}" if p > 0.005 else ""


def why(m, home, away, league=None):
    """Plain-English notes on the two teams' ratings, strongest first: [(text, +1/-1 for home)]."""
    out = []
    for t, side in ((home, "home"), (away, "away")):
        if t not in m["att"]:
            out.append((f"{t}: no games in the results file; taken as an average {league or ''} side", 0))
            continue
        a, d, lg = m["att"][t], m["def"][t], m["league_of"][t]
        out.append((f"{t}: scores {math.exp(a):.2f}× and concedes {math.exp(-d):.2f}× what an "
                    f"average {lg} side would ({m['games'][t]} games)", 0))
    return out


def recent_form(games, team, before=None, n=6):
    """The team's last n results before a date: [(day, 'W 2-1 v Opp (H)', league)]."""
    out = []
    for g in reversed(games):
        if before and g["day"] >= before:
            continue
        if team not in (g["home"], g["away"]):
            continue
        home = g["home"] == team
        f, a = (g["hg"], g["ag"]) if home else (g["ag"], g["hg"])
        res = "W" if f > a else "L" if f < a else "D"
        out.append((g["day"], f"{res} {f}-{a} v {g['away'] if home else g['home']} ({'H' if home else 'A'})",
                    g["league"]))
        if len(out) == n:
            break
    return out


# ---- back-test ------------------------------------------------------------
def backtest(games, start, end=None, refit_days=7, stop=None, on_progress=None, **fit_kw):
    """Walk forward from start: refit every refit_days on games before then, predict the next block.

    Returns stats: games, pick right, home-always right, likely score right, average log loss
    of the 1X2 probabilities, over 2.5 call right, plus per-league counts."""
    end = end or max(g["day"] for g in games) + dt.timedelta(1)
    test = [g for g in games if start <= g["day"] < end]
    stats = Counter()
    per_league = defaultdict(Counter)
    day, n_blocks = start, max(1, ((end - start).days + refit_days - 1) // refit_days)
    for b in range(n_blocks):
        if stop and stop():
            raise InterruptedError
        if on_progress:
            on_progress(b / n_blocks, f"Back-testing {day}")
        nxt = day + dt.timedelta(refit_days)
        block = [g for g in test if day <= g["day"] < nxt]
        if block:
            m = fit(games, cutoff=day, **fit_kw)
            for g in block:
                p = predict(m, g["home"], g["away"], g["league"], g["venue"])
                res = result_code(g["hg"], g["ag"])
                pr = {"H": p["home"], "D": p["draw"], "A": p["away"]}[res]
                for s in (stats, per_league[g["league"]]):
                    s["n"] += 1
                    s["right"] += p["call"] == res
                    s["home"] += res == "H"
                    s["score"] += p["score"] == f"{g['hg']}-{g['ag']}"
                    s["top3"] += f"{g['hg']}-{g['ag']}" in [x for x, _ in p["scores"][:3]]
                    s["ou"] += (p["over2.5"] > 0.5) == (g["hg"] + g["ag"] > 2.5)
                    s["logloss"] += -math.log(max(pr, 1e-9))
                    if g["ht"]:
                        hf = f"{result_code(*g['ht'])}/{res}"
                        s["n_ht"] += 1
                        s["htft"] += p["htft_call"] == hf
                        s["htft_ll"] += -math.log(max(p["htft"][hf], 1e-9))
                        s["htft_hh"] += hf == "H/H"
                        for key, v in p["htft"].items():
                            s["pred_" + key] += v
                        s["act_" + hf] += 1
        day = nxt
    return stats, per_league


def summary(stats):
    n = stats["n"] or 1
    return {"n": stats["n"], "right": stats["right"] / n, "home": stats["home"] / n,
            "score": stats["score"] / n, "top3": stats["top3"] / n, "ou": stats["ou"] / n,
            "logloss": stats["logloss"] / n,
            "htft": stats["htft"] / (stats["n_ht"] or 1), "htft_hh": stats["htft_hh"] / (stats["n_ht"] or 1),
            "htft_ll": stats["htft_ll"] / (stats["n_ht"] or 1)}


# ---- updating the results file ---------------------------------------------
def add_games(games, path=RESULTS_CSV):
    """Add finished ESPN games (football.fetch output) to the results CSV, matching on espn_id.

    Games already there aren't added again, but blank cells are filled (so a fixture saved before
    it was played gets its score). Games not yet finished, postponed or abandoned are left out.
    Returns (added, updated, skipped)."""
    import football as fb
    from join_csv_files import append_rows
    rows = [fb.to_row(g) for g in games if g["state"] == "post" and fb.to_row(g)["status"] in FINISHED]
    if not rows:
        return 0, 0, 0
    upgrade_file(path)
    return append_rows(fb.FIELDS, [[r[f] for f in fb.FIELDS] for r in rows], path,
                       key_cols=["espn_id"], fill_blanks=True)


def upgrade_file(path=RESULTS_CSV):
    """Bring an older results file up to football.FIELDS (3.2.0 files lack home_ht / away_ht).

    Missing columns are added; the half-time scores are worked out from the scorers' minutes where
    every goal is listed. Rewritten through a temporary file, so a failure leaves the old one.
    Returns True if the file was changed."""
    import football as fb
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        return False
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header = [h.strip() for h in (reader.fieldnames or [])]
        if header == fb.FIELDS:
            return False
        if not set(header) <= set(fb.FIELDS):
            raise ValueError(f"{path} has columns this version doesn't know: "
                             f"{', '.join(sorted(set(header) - set(fb.FIELDS)))}")
        rows = list(reader)
    for r in rows:
        if r.get("home_ht", "") == "" and r.get("home_score", "") != "" and r.get("status") in FINISHED:
            hh = first_half(r.get("home_scorers"), int(r["home_score"]))
            ha = first_half(r.get("away_scorers"), int(r["away_score"]))
            if hh is not None and ha is not None:
                r["home_ht"], r["away_ht"] = hh, ha
    tmp = path.with_suffix(".csv.tmp")
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fb.FIELDS, restval="")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)
    return True


def league_aliases(rows):
    """football.py league aliases for the leagues in the results file."""
    import football as fb
    names = {r["league"] for r in rows}
    return [a for a, (_, name) in fb.LEAGUES.items() if name in names]


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--file", default=str(RESULTS_CSV), help="results CSV")
    p.add_argument("--days", type=int, default=120, help="back-test over this many last days")
    p.add_argument("--day", help="predict this day's fixtures (YYYY-MM-DD, fetched from ESPN)")
    p.add_argument("--half-life", type=float, default=HALF_LIFE)
    p.add_argument("--ridge", type=float, default=RIDGE_TEAM)
    args = p.parse_args()
    rows = read_results(args.file)
    games = finished(rows)
    if args.day:
        import football as fb
        day = dt.date.fromisoformat(args.day)
        m = fit(games, cutoff=day)
        fixtures, _ = fb.fetch(league_aliases(rows), day)
        for f in fixtures:
            pr = predict(m, f["home_full"], f["away_full"], f["league"], f["venue"])
            print(f"{f['kickoff']:%H:%M} {f['league'][:18]:<18} {f['home_full'][:22]:>22} v "
                  f"{f['away_full'][:22]:<22} H {pr['home']:.0%} D {pr['draw']:.0%} A {pr['away']:.0%}  "
                  f"{pr['score']} {pr['score_p']:.0%}")
        return
    last = max(g["day"] for g in games)
    start = last - dt.timedelta(args.days)
    st, per = backtest(games, start, half_life=args.half_life, ridge_team=args.ridge)
    s = summary(st)
    print(f"Back-test {start} to {last}: {s['n']} games (half-life {args.half_life}, ridge {args.ridge})")
    print(f"  1X2 pick right {s['right']:.1%} (home win every time {s['home']:.1%}), "
          f"log loss {s['logloss']:.4f}")
    print(f"  likely score right {s['score']:.1%}, in top 3 {s['top3']:.1%}, "
          f"over/under 2.5 right {s['ou']:.1%}")
    print(f"  HT/FT call right {s['htft']:.1%} (H/H every time {s['htft_hh']:.1%}), "
          f"log loss {s['htft_ll']:.4f}")
    nh = st["n_ht"] or 1
    print("  HT/FT   predicted  actual")
    for k in [f"{h}/{f}" for h in "HDA" for f in "HDA"]:
        print(f"  {k}      {st['pred_' + k] / nh:6.1%}  {st['act_' + k] / nh:6.1%}")
    for lg, c in sorted(per.items(), key=lambda kv: -kv[1]["n"]):
        x = summary(c)
        print(f"  {lg:<24} {x['n']:>4}  pick {x['right']:.0%}  score {x['score']:.0%}")


if __name__ == "__main__":
    main()
