# Changelog

## 3.6.3 – 2026-12-19

New
- **Football predictions: £1 profit / loss on the "Results so far" line.** Each count (Call, Likely
  score, over / under 2.5, HT/FT, home team every time) now ends with "£1 at Ladbrokes +x.xx", like
  Probable Winners' "£1 at SP", and the line says how many played games had a price.
- **Ladbrokes prices are saved.** Every price taken before kick-off goes into
  `data/football_prices/`, one file per day (e.g. `2026-12-19.json`), so the profit / loss is still
  there after the program is closed and opened again. Delete old files whenever you like.

Fixes
- Prices are only taken for games that haven't kicked off; a game already in play when Predict was
  pressed could pick up an in-play price.

## 3.6.2 – 2026-12-19

New
- **Football predictions: Value bet column.** The Call is the likeliest of home / draw / away, and
  that is hardly ever a draw: a draw's chance seldom goes above 30%, even between evenly matched
  sides. Value bet looks at all three and shows whichever has the biggest chance × Ladbrokes price,
  when that is over 1.10 (e.g. "Draw 7/2 (1.35)"), so draws can now be picked when the price is big
  enough.
- A new **Value bets** total on the profit / loss line: £1 on every value bet.
- **Export picks** adds `value_bet` and `value_bet_value` columns.

## 3.6.1 – 2026-12-19

Fixes
- **Results scraper: British races before about 2017 were left out with "UK and Irish meetings
  only".** Sporting Life lists older British courses under "United Kingdom" rather than England,
  Scotland or Wales, so the filter dropped them and only the Irish races came through. They are now
  kept, and those races get the Racing TV replay link too.

## 3.6.0 – 2026-12-18

New
- **Football predictions: Ladbrokes prices and profit / loss.** Predict and Check results fetch
  Ladbrokes' prices for every game not yet kicked off (no account needed), and the tab keeps the last
  price taken before kick-off. Prices aren't saved anywhere.
- New columns beside each call: **Price** and **Value** (chance × price; over 1.10, in green, means
  the price looks bigger than the chance) for home / draw / away, and the same for **over / under 2.5
  goals**, **both teams to score**, the **Likely score** (correct score) and the **HT/FT** double result.
- Five new lines above the table add up **£1 level stakes** at Ladbrokes' prices on the games played
  so far: the model's calls, its value calls only, Ladbrokes' favourite, and a simple comparison
  (home every time, over / under every time, yes / no every time, 1-1 every time, H/H every time).
  HT/FT bets count only games whose half-time score is known.
- Click a match to see Ladbrokes' price and value for home / draw / away, over / under 2.5, both teams
  to score, the top 10 scores and all nine HT/FT double results.
- **Export picks** includes the prices.
- `python ladbrokes.py [date]` lists a day's prices on the command line.

## 3.5.1 – 2026-12-16

Changed
- **Football tab:** double-clicking a Scottish League One or League Two game now opens the league's
  page on spfl.co.uk instead of BBC Sport: results for a finished game, fixtures for one still to
  come, and Match Day for one being played.

## 3.5.0 – 2026-12-16

New
- **Racecards for past days.** On the Racecards tab, type a date in the Day box (10/12/2026 or
  2026-12-10), or paste the address of any race that day (racecard or result page), and press
  **Scrape**. Then choose that cards_races file on the Probable winners tab to test the picks on it.
  On the command line: `python sl_racecards.py --date 2026-12-10 --uk-ire`.
- You are asked before a past card replaces one you already have: a card saved before racing is the
  better test. The command line stops instead.

Fixes
- **Probable winners:** a racecard fetched after the race has career runs, wins and places that
  include that race and later ones. These are no longer used, and past cards leave them blank. The
  "last run" columns only list runs from before the race day.
- Withdrawn horses are left out of the picks, as non-runners already were.

Good to know
- Past cards have the final prices, not the morning ones. **Form only** doesn't use prices.
- The model learns from races since 2021, so test days from about 2022 on.
- Each new past day needs its own model, which takes several minutes to build.

## 3.4.2 – 2026-12-16

Fixes
- **Probable winners no longer uses results from the day it is predicting.** If raceform.csv already
  had results for the racecard's day (or later), the model learned from them, so trying it out on a
  day that had been run gave picks that looked far too good, mostly with **form only**. It now only
  uses results from before the racecard's date. Predicting before that day's results are added was
  never affected.
- If you tested it on past days with an earlier version, those scores were too high: run them again.

Changes
- Predicting a day that raceform.csv already covers needs its own model. It takes several minutes to
  build and is saved separately (winners_model_<name>_past_card.pkl), so your everyday model is kept.
- The line above the results says **Form used up to** and the last date used.
- The same goes for the command line (`form_model.py` and `winners_cli.py`).

## 3.4.1 – 2026-12-15

Changes
- **Football predictions: the Likely score now agrees with the Call.** It used to be the likeliest
  single score, which was 1-1 in most games even when a home win was much likelier than a draw (a
  win's chance is spread over 1-0, 2-1, 2-0 and so on). It is now the likeliest score for the result
  called. Over the last 120 days the score shown had the right result in 50% of games (was 37%), and
  was exactly right in 9% (was 12%, because 1-1 is the most common score). Click a match to see the
  top 10 scores in order, 1-1 included.
- **HT/FT agrees too**: it is the likeliest double result that ends in the Call. This changes about
  3 games in 100, all close ones that used to say D/D; it is right as often as before (31%).
- The home / draw / away, correct score and HT/FT chances themselves haven't changed.
- **Export picks** has two new columns, likely_score and likely_score_p.
- The first Predict after updating is slower, as the back-test is worked out again.

## 3.4.0 – 2026-12-15

**The API key is only needed for live scores in two leagues: Scottish League One and Scottish
League Two.** Every other league, and everything else in the program, works without one. None is
included: make a free account at [sportapi.ai](https://sportapi.ai), create a key (no card needed),
then press **SportAPI key…** on the Football tab and paste it. Don't share your key: SportAPI's
terms don't allow it. Without a key these two leagues still come from football-data.co.uk, with
results a day or two after the games.

New
- **Live scores for Scottish League One and League Two** from SportAPI (`sportapi.py`), with the
  minute, scorers, penalties, own goals and red cards. ESPN stopped listing them in September 2025.
- **SportAPI key…** button on the Football tab, to add, change or remove your key. It is saved in
  your home folder, not the program folder.
- **Football predictions** uses SportAPI for these leagues' fixtures and results if you have a key.
- **footieform.csv** gets their scorers and red cards. `python sportapi.py --add` fills them in for
  games since September 2025 that came from football-data.

Fixes
- The Scottish League One and Two **league tables** showed ESPN's from September 2025. They are now
  current: from SportAPI, or worked out from football-data's results without a key.
- The `scores` command shows these two leagues.

Changes
- Double-clicking a Scottish League One or Two game opens the league's BBC Sport scores page.
- Help: getting and using a key, request limits, and what to leave out if you publish footieform.csv.

## 3.3.3 – 2026-12-15

Fixes
- **The football help pages now show.** Since 3.1.0 the Football and Football predictions help
  was written but never reached the help window, so **F1** on those tabs opened Getting started
  and searching didn't find them. Both are now in the contents, after Probable winners.

Help
- New page **footieform.csv explained**: how to make the file, its columns, which blanks are
  normal and how games are matched. It's in the Help menu too.
- **Daily routine** has a football part.
- **Troubleshooting** covers missing games, wrong scores, missing leagues, a slow first Predict
  and odd-looking chances.

## 3.3.2 – 2026-12-15

Football predictions
- The **HT/FT** column shows a ✓ when the half-time / full-time double result was right, so
  you can see it in the table without opening each match. The row colour is still for the
  home / draw / away call only, and the ✓ after the result still means the likely score was exact.
  The help page explains all three.

## 3.3.1 – 2026-12-15

Football tab
- **Scottish League One and League Two** show again. ESPN stopped listing them in September
  2025, so when they're ticked and ESPN has nothing, their fixtures (the next few days) and
  results (a day or two after the games, with the half-time score) come from football-data.co.uk,
  as on the Football predictions tab. There are no live scores, scorers or red cards for them;
  double-click opens football-data's Scotland page.
- Both leagues are now ticked by default.
- **Add to footieform.csv** adds them too, matched by date and teams, so nothing is added twice.
- **Export CSV** keeps their half-time score and leaves the ESPN id blank.
- football-data's files are kept for 10 minutes, so auto-refresh doesn't download them every minute.

## 3.3.0 – 2026-12-15

Football predictions
- **Scottish League One and League Two** are back. ESPN stopped listing them in September 2025,
  so their results (full-time and half-time scores) and coming fixtures now come from
  **football-data.co.uk** (`football_data.py`). Its short team names ("Queen of Sth") are matched
  to ESPN's ("Queen of the South"), so a team moving to or from the Championship stays one team.
  `python football_data.py` adds every season since 2023-24 to footieform.csv; after that the
  tab's **Update results file** keeps them up to date, and their fixtures and results show on the
  tab with the other leagues.
- The help page now explains **bold rows**: confident calls, where the call has a 60% or better
  chance.

footieform.csv
- Two new columns, **home_ht** and **away_ht** (the half-time score), so games without scorers
  still give half-time / full-time results. A 3.2.0 file is converted by itself the first time
  anything is added to it, with the half-time scores worked out from the scorers' minutes.
  The Football tab's **Export CSV** has the two columns too.

## 3.2.0 – 2026-12-15

New
- **Football predictions** tab (`football_predict_gui.py`, `football_model.py`), in the style of
  Probable winners. For the fixtures on the days you choose (fetched from ESPN for every league in
  your results file) it gives:
  - home / draw / away chances, the call and its fair odds;
  - the most likely **correct score** and a full correct-score grid with percentages;
  - **half-time / full-time** double results (all nine, with fair odds);
  - over/under 0.5–4.5 goals and both teams to score;
  - each team's rating against its league and its last six results.
  Finished games show their result (and half-time score); green / red rows and a summary line show
  how the calls did, and **Check results** fetches the scores again. **Export picks…** saves them.
- The model is a Dixon-Coles model fitted to **data/footieform.csv** (a game 6 months old counts
  half as much; teams are rated within their league; no home advantage on neutral grounds).
  Predictions are for 90 minutes; the half-time score and the 90-minute score of extra-time games
  are worked out from the scorers' minutes. Only games before the first day predicted are used.
  A weekly-refit back-test over the last 120 days is shown on the tab (about 50% of results called
  right against 45% for always backing the home team; exact score about 12%; HT/FT about 30%).
- `python football_model.py` runs the back-test in a terminal; `--day YYYY-MM-DD` predicts a day.

Football tab
- **Add to footieform.csv** adds the finished games fetched to `data/footieform.csv`, like Add to
  raceform.csv: no duplicates (matched on ESPN's game id), and fixtures saved before they were
  played get their scores. The predictions tab also has **Update results file**, which fetches
  everything since the last game in the file.

## 3.1.2 – 2026-12-13

Fixes
- **Add to raceform.csv** crashed (`TypeError: unsupported operand type(s) for +: 'PosixPath' and 'str'`)
  whenever the add had to fill in blanks in rows already in raceform.csv, leaving the buttons
  greyed out until the program was restarted. It now works, and if an add ever fails you get a
  message saying why and the buttons come back.

## 3.1.1 – 2026-12-13

Replays
- Since 26 November 2026 Sporting Life only gives Timeform replays, which need a Sky Bet login.
  For UK, Irish and UAE races, **Watch replay** (or double-click) now opens the race's replay page
  on **racingtv.com** instead, where a free Racing TV login plays it. Other countries still open
  the Sporting Life result page.
- **Right-click a race** to choose where to watch it: Racing TV, At The Races or the Sporting Life
  result page.
- Racing TV replays from before 26 November still play straight in VLC / ffplay.

## 3.1.0 – 2026-12-13

New
- **Football** tab (`football_gui.py`, `football.py`): live scores, fixtures, league tables and
  historical results from ESPN's free public data (no account or key) for the English and Scottish
  leagues and cups, the European competitions and the big European leagues. Goal scorers
  (penalties, own goals) and red cards, auto-refresh that highlights and beeps on a new goal,
  Team and Live only filters, double-click for ESPN's match page, and Export CSV. Results go back
  to about 2001; finished days are cached in `data/football_cache/`, so a season fetched once
  loads instantly after that.
- `football.py` also works in a terminal: `python football.py -w` to watch today's games,
  `-t spl` for a table, `--from 2025-08-01 --to 2026-05-31 -l epl --csv epl.csv` for a season.

Scrape results
- Timeform replays (Sporting Life's own player, since Nov 2026) are recognised: the Video column
  says "Timeform" and Watch replay opens the race on sportinglife.com, which needs your Sporting
  Life (Sky Bet) login.
- A race cached before its replay was attached is fetched again for up to a week, so the video
  turns up once Sporting Life adds it.

## 3.0.0 – 2026-11-28

New tabs and tools
- **Probable winners** tab (`winners_gui.py`, `form_model.py`): ranks runners with a model fitted
  to raceform.csv and checks the picks against the results. Command line: `winners_cli.py`.
- **Convert data** tab: convert between CSV, SQLite and Parquet, with an optional schema file.
- **Parquet viewer** tab: browse, filter and export Parquet files.
- `live_winners.py`: today's winners, refreshing every 2 minutes.

Scrape results
- **Add to raceform.csv**: append scraped runners to raceform.csv in the Racing Post layout
  (duplicates skipped, file swapped in safely).
- **Fill times & comments**: fill blank runner times and late in-running comments.
- Watch replays (Racing TV in VLC, At The Races in the browser).

Window
- Built-in help (F1) with search and a page per tab.
- **View** menu: hide/show tabs, save and restore a default view.
- Version shown in the title bar and Help → About.

Other
- raceform.csv is expected at `raceform/form_2015-present/form_2015-present/raceform.csv`.
- `requirements.txt` adds numpy and pyarrow.

## 1.0.1 – 2026-10-22
## 1.0.0 – 2026-10-18
First releases: Scrape results, Racecards, Join CSV files, CSV to table, CSV/SQLite viewers.
