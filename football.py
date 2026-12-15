#!/usr/bin/env python3
"""Football scores and results from ESPN's public API (no key, standard library only).

Used by the Football tab in gui.py, and as a command (symlinked as `scores`):

  scores                       today's games in the default leagues (UK + European cups)
  scores -w                    keep watching: refresh every 60 s, flag new goals (Ctrl+C to stop)
  scores -l epl,spl            only these leagues (see `scores --leagues`)
  scores -d yesterday          another day: yesterday, tomorrow, +2, -3, 2026-12-26
  scores --live                only games in progress
  scores -T celtic             only games with a team whose name contains this
  scores -t epl                league table
  scores -b                    brief: no scorers / red cards
  scores --from 2025-08-01 --to 2026-05-31 -l epl --csv epl_2025-26.csv
                               historical results for a date range (ESPN has about 2001 onwards),
                               saved as CSV; without --csv they are printed
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

API = 'https://site.api.espn.com/apis/site/v2/sports/soccer/{}/scoreboard'
TABLE_API = 'https://site.api.espn.com/apis/v2/sports/soccer/{}/standings'
HERE = Path(__file__).resolve().parent
CACHE = HERE / 'data' / 'football_cache'   # finished days, one JSON file per league per day
CACHE_AFTER = 2       # days: a day this far in the past is final and can be cached
WORKERS = 8           # requests at once

# alias -> (ESPN code, name); order is display order
LEAGUES = {
    'epl':    ('eng.1', 'Premier League'),
    'champ':  ('eng.2', 'Championship'),
    'l1':     ('eng.3', 'League One'),
    'l2':     ('eng.4', 'League Two'),
    'nl':     ('eng.5', 'National League'),
    'fac':    ('eng.fa', 'FA Cup'),
    'efl':    ('eng.league_cup', 'EFL Cup'),
    'spl':    ('sco.1', 'Scottish Premiership'),
    'sch':    ('sco.2', 'Scottish Championship'),
    'sl1':    ('sco.3', 'Scottish League One'),
    'sl2':    ('sco.4', 'Scottish League Two'),
    'scup':   ('sco.tennents', 'Scottish Cup'),
    'slc':    ('sco.cis', 'Scottish League Cup'),
    'ucl':    ('uefa.champions', 'Champions League'),
    'uel':    ('uefa.europa', 'Europa League'),
    'uecl':   ('uefa.europa.conf', 'Conference League'),
    'liga':   ('esp.1', 'La Liga'),
    'seriea': ('ita.1', 'Serie A'),
    'bund':   ('ger.1', 'Bundesliga'),
    'ligue1': ('fra.1', 'Ligue 1'),
    'wc':     ('fifa.world', 'World Cup'),
    'euro':   ('uefa.euro', 'European Championship'),
}
DEFAULT = ['epl', 'champ', 'l1', 'l2', 'fac', 'efl', 'spl', 'sch', 'sl1', 'sl2', 'scup', 'slc', 'ucl', 'uel', 'uecl']

# CSV / GUI row fields, in order
FIELDS = ['date', 'time', 'league', 'status', 'home', 'home_score', 'away_score', 'away',
          'home_pens', 'away_pens', 'home_scorers', 'away_scorers', 'red_cards', 'venue',
          'attendance', 'espn_id', 'url', 'home_ht', 'away_ht']


# ---- fetching -------------------------------------------------------------
def get(url, tries=3):
    req = urllib.request.Request(url, headers={'User-Agent': 'football-scores/1.0'})
    for n in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except (OSError, ValueError):  # timeouts, dropped connections, a cut-off reply
            if n == tries - 1:
                raise
            time.sleep(1 + 2 * n)


def slim(ev):
    """Just the parts of an ESPN event that parse() reads (the cache keeps about a tenth)."""
    comp = ev['competitions'][0]
    athlete = lambda a: {k: a[k] for k in ('shortName', 'displayName') if k in a}
    return {
        'id': ev['id'], 'date': ev['date'], 'status': ev['status'],
        'links': [{'rel': l.get('rel', []), 'href': l.get('href', '')} for l in ev.get('links', [])
                  if 'summary' in l.get('rel', [])][:1],
        'competitions': [{
            'competitors': [{'homeAway': t['homeAway'], 'score': t.get('score'),
                             'shootoutScore': t.get('shootoutScore'),
                             'team': {k: t['team'].get(k) for k in ('id', 'displayName', 'shortDisplayName')}}
                            for t in comp['competitors']],
            'details': [{'team': {'id': (x.get('team') or {}).get('id')},
                         'clock': {'displayValue': (x.get('clock') or {}).get('displayValue', '')},
                         **{k: x.get(k) for k in ('scoringPlay', 'redCard', 'penaltyKick', 'ownGoal', 'shootout')},
                         'athletesInvolved': [athlete(a) for a in (x.get('athletesInvolved') or [])[:1]]}
                        for x in comp.get('details', []) if x.get('scoringPlay') or x.get('redCard')],
            'venue': {'fullName': (comp.get('venue') or {}).get('fullName', '')},
            'attendance': comp.get('attendance'),
        }],
    }


def fetch_events(alias, day, use_cache=True):
    """ESPN events for one league on one day (a list); finished days come from / go to the cache."""
    code = LEAGUES[alias][0]
    path = CACHE / code / f'{day:%Y-%m-%d}.json'
    final = day <= dt.date.today() - dt.timedelta(CACHE_AFTER)
    if use_cache and final and path.exists():
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            pass
    events = [slim(e) for e in get(API.format(code) + f'?dates={day:%Y%m%d}').get('events', [])]
    if use_cache and final:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix('.tmp')
            tmp.write_text(json.dumps(events))
            tmp.replace(path)
        except OSError:
            pass
    return events


def fetch(aliases, start, end=None, progress=None, stop=None, use_cache=True):
    """Games for these leagues from start to end (inclusive), as parsed dicts sorted by kick-off.

    ESPN takes one day per request, so it makes len(aliases) x days requests, WORKERS at a time.
    progress(done, total) is called as they finish; stop() returning True abandons the rest.
    Returns (games, errors) where errors is a list of (alias, day, exception)."""
    end = end or start
    days = [start + dt.timedelta(i) for i in range((end - start).days + 1)]
    jobs = [(a, d) for d in days for a in aliases]
    games, seen, errors, done = [], set(), [], 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(fetch_events, a, d, use_cache): (a, d) for a, d in jobs}
        for f in as_completed(futs):
            a, d = futs[f]
            done += 1
            try:
                for ev in f.result():
                    g = parse(ev, a)
                    # ESPN's day isn't quite ours: skip repeats and games outside the range
                    if g['id'] in seen or not start <= g['day'] <= end:
                        continue
                    seen.add(g['id'])
                    games.append(g)
            except Exception as e:
                errors.append((a, d, e))
            if progress:
                progress(done, len(jobs))
            if stop and stop():
                for other in futs:
                    other.cancel()
                break
    order = {a: i for i, a in enumerate(LEAGUES)}
    games.sort(key=lambda g: (g['kickoff'], order.get(g['alias'], 99), g['home']))
    return games, errors


def add_scottish(aliases, start, end, games, errors, **kw):
    """Put in Scottish League One / Two, which ESPN no longer lists (from sportapi.py or
    football_data.py). A problem is added to errors. Returns the games in order."""
    wanted = [a for a in aliases if a in ('sl1', 'sl2')]
    if not wanted:
        return games
    try:
        import sportapi
        extra, problem = sportapi.scottish(wanted, start, end or start, games, **kw)
    except Exception as e:  # these two leagues shouldn't stop the others
        extra, problem = [], e
    if problem:
        errors.append((wanted[0], start, problem))
    order = {a: i for i, a in enumerate(LEAGUES)}
    return sorted(games + extra, key=lambda g: (g['kickoff'], order.get(g['alias'], 99), g['home']))


def fetch_table(alias):
    """League table(s) for a league: [(group name, [row dicts sorted by position])]."""
    if alias in ('sl1', 'sl2'):  # ESPN's are stuck at September 2025
        import football_data
        import sportapi
        if sportapi.key():
            try:
                return sportapi.table(alias)
            except OSError:
                pass
        return football_data.table(alias)
    code, name = LEAGUES[alias]
    d = get(TABLE_API.format(code))
    out = []
    for grp in d.get('children') or [d]:
        entries = grp.get('standings', {}).get('entries', [])
        if not entries:
            continue
        rows = []
        for e in entries:
            s = {x['name']: x.get('displayValue', '') for x in e.get('stats', [])}
            rows.append({'pos': s.get('rank', ''), 'team': e['team'].get('shortDisplayName')
                         or e['team'].get('displayName', ''),
                         'p': s.get('gamesPlayed', ''), 'w': s.get('wins', ''), 'd': s.get('ties', ''),
                         'l': s.get('losses', ''), 'f': s.get('pointsFor', ''),
                         'a': s.get('pointsAgainst', ''), 'gd': s.get('pointDifferential', ''),
                         'pts': s.get('points', '')})
        rows.sort(key=lambda r: int(r['pos']) if str(r['pos']).isdigit() else 999)
        out.append((grp.get('name', name), rows))
    return out


# ---- parsing --------------------------------------------------------------
def parse(ev, alias):
    comp = ev['competitions'][0]
    st = ev['status']['type']
    teams = {t['homeAway']: t for t in comp['competitors']}
    h, a = teams['home'], teams['away']
    ko = dt.datetime.strptime(ev['date'], '%Y-%m-%dT%H:%MZ').replace(tzinfo=dt.timezone.utc).astimezone()
    g = {
        'id': ev['id'], 'alias': alias, 'league': LEAGUES[alias][1],
        'state': st['state'], 'detail': st.get('shortDetail', ''),
        'clock': ev['status'].get('displayClock', ''),
        'kickoff': ko, 'day': ko.date(),
        'home': h['team'].get('shortDisplayName') or h['team']['displayName'],
        'away': a['team'].get('shortDisplayName') or a['team']['displayName'],
        'home_full': h['team']['displayName'], 'away_full': a['team']['displayName'],
        'hid': h['team']['id'], 'aid': a['team']['id'],
        'hs': h.get('score', '') if st['state'] != 'pre' else '',
        'as': a.get('score', '') if st['state'] != 'pre' else '',
        'hpen': h.get('shootoutScore'), 'apen': a.get('shootoutScore'),
        'details': comp.get('details', []),
        'venue': (comp.get('venue') or {}).get('fullName', ''),
        'attendance': comp.get('attendance') or '',
        'url': next((l['href'] for l in ev.get('links', []) if 'summary' in l.get('rel', [])),
                    (ev.get('links') or [{}])[0].get('href', '')),
    }
    g['home_events'] = side_events(g, g['hid'])
    g['away_events'] = side_events(g, g['aid'])
    return g


def side_events(g, side_id):
    """[(text, is_red_card)] for one team's goals and red cards."""
    out = []
    for x in g['details']:
        if (x.get('team') or {}).get('id') != side_id or x.get('shootout'):
            continue
        who = (x.get('athletesInvolved') or [{}])[0]
        name = who.get('shortName') or who.get('displayName') or '?'
        mins = (x.get('clock') or {}).get('displayValue', '')
        if x.get('scoringPlay'):
            tag = ' pen' if x.get('penaltyKick') else ' og' if x.get('ownGoal') else ''
            out.append((f'{name} {mins}{tag}', False))
        elif x.get('redCard'):
            out.append((f'{name} {mins}', True))
    return out


def status_text(g):
    """Kick-off time, live minute / HT, or FT (and Postponed etc.)."""
    s, d = g['state'], g['detail']
    if s == 'pre':
        return g['kickoff'].strftime('%H:%M') if d in ('Scheduled', '') or ':' in d or 'TBD' in d else d
    if s == 'in':
        return 'HT' if d.upper() in ('HT', 'HALFTIME') else (g['clock'] or d)
    return d or 'FT'


def score_text(g):
    if g['state'] == 'pre':
        return 'v'
    t = f"{g['hs']} - {g['as']}"
    if g['hpen'] is not None and g['apen'] is not None:
        t += f" ({g['hpen']}-{g['apen']} p)"
    return t


def half_time(g):
    """(home, away) goals at half-time from the scorers' minutes, or ('', '') if they're incomplete."""
    if g.get('ht'):  # football-data and SportAPI games come with it
        return g['ht']
    if g.get('source') == 'football-data':  # no scorers to work it out from
        return '', ''
    if g['state'] != 'post' or g['hs'] == '' or g['as'] == '':
        return '', ''
    out = []
    for side, total in (('home', g['hs']), ('away', g['as'])):
        mins = [re.search(r"(\d+)'", t) for t, red in g[f'{side}_events'] if not red]
        if len(mins) != int(total) or not all(mins):
            return '', ''
        out.append(sum(int(m.group(1)) <= 45 for m in mins))
    return tuple(out)


def to_row(g):
    """A flat dict with FIELDS, for CSV and the GUI."""
    goals = lambda evs: ', '.join(t for t, red in evs if not red)
    ht = half_time(g)
    reds = [f"{t} ({g[side]})" for side in ('home', 'away') for t, red in g[f'{side}_events'] if red]
    return {
        'date': g['day'].isoformat(), 'time': g['kickoff'].strftime('%H:%M'), 'league': g['league'],
        'status': status_text(g) if g['state'] != 'pre' else (g['detail'] if g['detail'] != 'Scheduled'
                                                               and ':' not in g['detail'] else ''),
        'home': g['home_full'], 'home_score': g['hs'], 'away_score': g['as'], 'away': g['away_full'],
        'home_pens': g['hpen'] if g['hpen'] is not None else '',
        'away_pens': g['apen'] if g['apen'] is not None else '',
        'home_scorers': goals(g['home_events']), 'away_scorers': goals(g['away_events']),
        'red_cards': ', '.join(reds), 'venue': g['venue'], 'attendance': g['attendance'],
        'espn_id': '' if g.get('source') else g['id'], 'url': g['url'], 'home_ht': ht[0], 'away_ht': ht[1],
    }


def write_csv(games, path):
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for g in games:
            w.writerow(to_row(g))


def parse_day(text):
    today = dt.date.today()
    t = text.strip().lower()
    if t in ('today', ''):
        return today
    if t in ('yesterday', 'yday'):
        return today - dt.timedelta(1)
    if t in ('tomorrow', 'tmrw'):
        return today + dt.timedelta(1)
    if t.lstrip('+-').isdigit():
        return today + dt.timedelta(int(t))
    return dt.date.fromisoformat(text.strip())


# ---- terminal output ------------------------------------------------------
USE_COLOUR = sys.stdout.isatty() and not os.environ.get('NO_COLOR')
BOLD, DIM, GREEN, YELLOW, RED, CYAN, REV = '1', '2', '32', '33', '31', '36', '7'


def c(text, code):
    return f'\033[{code}m{text}\033[0m' if USE_COLOUR else text


def pad(text, width):
    """ljust that ignores colour codes."""
    vis = len(re.sub(r'\033\[[0-9;]*m', '', text))
    return text + ' ' * max(0, width - vis)


def status_cell(g):
    t = status_text(g)
    if g['state'] == 'pre':
        return c(t[:9], DIM if ':' in t else YELLOW)
    if g['state'] == 'in':
        return c(t[:9], GREEN + ';' + BOLD)
    return c(t[:9], DIM)


def render(games, args, prev, flashes, by_day=False):
    """Text lines grouped by (day and) league; prev/flashes mark changed scores as GOAL!."""
    lines, now_scores = [], {}
    groups = {}
    for g in games:
        groups.setdefault((g['day'] if by_day else None, g['alias']), []).append(g)
    order = {a: i for i, a in enumerate(LEAGUES)}
    last_day = None
    for (day, alias) in sorted(groups, key=lambda k: (k[0] or dt.date.min, order[k[1]])):
        gs = groups[(day, alias)]
        if by_day and day != last_day:
            lines.append('')
            lines.append(c(f'{day:%A %d %B %Y}', BOLD))
            last_day = day
        lines.append('')
        lines.append(c(LEAGUES[alias][1], BOLD + ';' + CYAN))
        w = max(12, *(len(g['home']) for g in gs))
        for g in gs:
            key = g['id']
            now_scores[key] = (g['hs'], g['as'])
            if prev is not None and key in prev and prev[key] != now_scores[key] and g['state'] != 'pre':
                flashes[key] = time.time()
            goal = key in flashes and time.time() - flashes[key] < args.flash
            score = score_text(g)
            score = score if g['state'] != 'pre' else '  v  '
            sc = c(f' {score} ', REV + ';' + YELLOW + ';' + BOLD) if goal else \
                c(f' {score} ', BOLD if g['state'] != 'pre' else DIM)
            line = f"  {pad(status_cell(g), 9)} {g['home'].rjust(w)} {sc} {g['away']}"
            if goal:
                line += c('  GOAL!', YELLOW + ';' + BOLD)
            lines.append(line)
            if not args.brief and g['state'] != 'pre':
                for side in ('home', 'away'):
                    evs = g[f'{side}_events']
                    if evs:
                        lines.append(c(f"            {g[side]}: ", DIM)
                                     + ', '.join(c(t + ' RED', RED) if red else t for t, red in evs))
    if not games:
        lines.append('')
        lines.append('No games' + (' in progress' if args.live else '') + ' for that day.')
    return lines, now_scores


def show_table(alias):
    for name, rows in fetch_table(alias):
        print(c(name, BOLD + ';' + CYAN))
        w = max(len(r['team']) for r in rows)
        print(c(f"{'':>3}  {'Team':<{w}}   P   W   D   L   F   A    GD  Pts", DIM))
        for r in rows:
            print(f"{r['pos']:>3}  {r['team']:<{w}} {r['p']:>3} {r['w']:>3} {r['d']:>3} {r['l']:>3} "
                  f"{r['f']:>3} {r['a']:>3} {r['gd']:>5} " + c(f"{r['pts']:>4}", BOLD))
        print()


def filter_games(games, args):
    if args.live:
        games = [g for g in games if g['state'] == 'in']
    if args.team:
        t = args.team.lower()
        games = [g for g in games if t in g['home_full'].lower() or t in g['away_full'].lower()]
    return games


def main():
    p = argparse.ArgumentParser(description='Football scores and results (ESPN).',
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog=__doc__.split('\n', 3)[3])
    p.add_argument('-l', '--league', help='comma-separated leagues, e.g. epl,spl (default: UK + Europe)')
    p.add_argument('-d', '--date', default='today', help='today, yesterday, tomorrow, +N, -N or YYYY-MM-DD')
    p.add_argument('--from', dest='start', help='first day of a date range (historical results)')
    p.add_argument('--to', dest='end', help='last day of the range (default: today)')
    p.add_argument('--csv', metavar='FILE', help='save the games as CSV instead of printing them')
    p.add_argument('-w', '--watch', nargs='?', const=60, type=int, metavar='SECS',
                   help='refresh every SECS seconds (default 60)')
    p.add_argument('--live', action='store_true', help='only games in progress')
    p.add_argument('-T', '--team', help='only games involving this team (part of the name)')
    p.add_argument('-t', '--table', metavar='LEAGUE', help='show a league table')
    p.add_argument('-b', '--brief', action='store_true', help="don't list scorers and red cards")
    p.add_argument('--leagues', action='store_true', help='list league names')
    p.add_argument('--no-cache', action='store_true', help="don't read or write the finished-days cache")
    p.add_argument('--flash', type=int, default=300, help=argparse.SUPPRESS)  # secs a new goal stays marked
    args = p.parse_args()

    if args.leagues:
        for k, (code, name) in LEAGUES.items():
            print(f"  {k:<7} {name}{'  (default)' if k in DEFAULT else ''}")
        return
    if args.table:
        a = args.table.lower()
        if a not in LEAGUES:
            sys.exit(f"Unknown league '{args.table}'. Try: scores --leagues")
        try:
            show_table(a)
        except Exception as e:
            sys.exit(f'Could not fetch the table: {e}')
        return

    aliases = DEFAULT
    if args.league:
        aliases = [x.strip().lower() for x in args.league.split(',') if x.strip()]
        bad = [x for x in aliases if x not in LEAGUES]
        if bad:
            sys.exit(f"Unknown league(s): {', '.join(bad)}. Try: scores --leagues")
    try:
        parse_day(args.date)
        rng = (parse_day(args.start), parse_day(args.end or 'today')) if args.start else None
    except ValueError as e:
        sys.exit(f"Can't read that date ({e}).")
    if rng and rng[1] < rng[0]:
        sys.exit('--to is before --from.')

    if rng or args.csv:  # a range, or one day saved as CSV
        start, end = rng or (parse_day(args.date),) * 2
        n = len(aliases) * ((end - start).days + 1)
        tell = sys.stderr.isatty()

        def progress(done, total):
            if tell:
                print(f'\rFetching {done}/{total}', end='', file=sys.stderr, flush=True)

        games, errors = fetch(aliases, start, end, progress if n > 20 else None,
                              use_cache=not args.no_cache)
        games = add_scottish(aliases, start, end, games, errors, use_cache=not args.no_cache)
        if tell and n > 20:
            print('\r' + ' ' * 30 + '\r', end='', file=sys.stderr)
        for a, d, e in errors[:5]:
            print(f'{LEAGUES[a][1]} {d}: {e}', file=sys.stderr)
        if len(errors) > 5:
            print(f'... and {len(errors) - 5} more failed requests', file=sys.stderr)
        games = filter_games(games, args)
        if args.csv:
            write_csv(games, args.csv)
            print(f'{len(games)} games saved to {args.csv}')
            return
        print(c(f'Football results  {start:%a %d %b %Y} to {end:%a %d %b %Y}  ({len(games)} games)', DIM))
        print('\n'.join(render(games, args, None, {}, by_day=True)[0]))
        return

    prev, flashes = None, {}
    while True:
        day = parse_day(args.date)  # again each round, so a watch left running rolls over at midnight
        games, errors = fetch(aliases, day, use_cache=not args.no_cache)
        games = add_scottish(aliases, day, day, games, errors, use_cache=not args.no_cache)
        err = errors[0][2] if errors and len(errors) == len(aliases) else None
        lines, scores = render(filter_games(games, args), args, prev, flashes)
        if args.league:  # only complain about leagues asked for by name
            lines += [c(f'{LEAGUES[a][1]}: could not fetch ({e})', RED) for a, _, e in errors]
        if args.watch:
            print('\033[2J\033[H', end='')  # clear screen
            print(c(f"Football scores  {day:%a %d %b %Y}   updated {dt.datetime.now():%H:%M:%S}"
                    f"   every {args.watch}s, Ctrl+C to stop", DIM))
            if err:
                print(c(f'Fetch failed ({err}); trying again.', RED))
            if prev is not None and any(k in prev and prev[k] != v for k, v in scores.items()):
                print('\a', end='')  # bell on a new goal
        elif err:
            sys.exit(f'Could not fetch scores: {err}')
        else:
            print(c(f"Football scores  {day:%a %d %b %Y}", DIM))
        print('\n'.join(lines))
        sys.stdout.flush()
        if not args.watch:
            return
        if not err:
            prev = scores
        time.sleep(args.watch)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print()
