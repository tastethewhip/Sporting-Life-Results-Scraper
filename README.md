# Sporting Life Results Scraper

Scrapes UK/IRE (and international) horse racing results and racecards from sportinglife.com
(results go back to about February 2005), keeps a big Racing Post-style results file
(**raceform.csv**) up to date, picks probable winners from it, and has tools for joining,
converting and viewing CSV, SQLite and Parquet files.

Everything runs from one window, `gui.py`. Press **F1** in any tab for its help.

## What you need

- **Python 3.14** (tested with 3.14.3) with **Tk**. Check with `python -c "import tkinter"`.
  On Ubuntu/Debian install `tk-dev` *before* building a pyenv Python, or use
  `sudo apt install python3-tk` with the system Python.
- The packages in `requirements.txt`.
- Your own **raceform.csv** (see below). It is not included in this pack.

## Install

Unzip the pack into a folder (e.g. `~/atrs`), then either use pyenv and pyenv-virtualenv:

    pyenv install 3.14.3                    # skip if already installed
    pyenv virtualenv 3.14.3 atrs
    cd ~/atrs
    pyenv local atrs                        # writes .python-version
    pip install -r requirements.txt

or a plain venv:

    cd ~/atrs
    python3 -m venv .venv
    source .venv/bin/activate               # Windows: .venv\Scripts\activate
    pip install -r requirements.txt

## Your raceform.csv

Put your results file here (the folder is already in the pack):

    raceform/form_2015-present/form_2015-present/raceform.csv

It uses the 37 Racing Post (rpscrape) columns:
`date,course,race_id,off,race_name,type,class,pattern,rating_band,age_band,sex_rest,dist,going,ran,num,pos,draw,ovr_btn,btn,horse,age,sex,wgt,hg,time,sp,jockey,trainer,prize,or,rpr,ts,sire,dam,damsire,owner,comment`

If you don't have one, a full copy (2015 onwards, plus 1988–2014 archives) is on Kaggle:
<https://www.kaggle.com/datasets/deltaromeo/horse-racing-results-ukireland-2015-2025>.
**Add to raceform.csv** on the Scrape results tab then keeps it up to date. The Probable winners
tab and the other tools also let you browse to a file somewhere else.

## Live Scottish League One and Two scores (your own API key)

**The API key is only needed for live scores in two leagues: Scottish League One and Scottish
League Two.** Every other league, and everything else in the program, works without one.

ESPN no longer lists these two, so their live scores come from [SportAPI](https://sportapi.ai),
which needs your own key. None is included.

1. Make a free account at sportapi.ai and create a key (no card needed; 1,000 requests a day and
   7,000 a month when this was written).
2. On the **Football** tab press **SportAPI key…**, paste it and press OK, then **Fetch**.

The key is saved in `~/.config/atrs/sportapi_key`, outside the program folder. Don't share it or
put it in a public repository: SportAPI's terms forbid sharing keys and allow one free account per
person. Without a key the two leagues come from football-data.co.uk, with results a day or two
after the games and no live scores.

SportAPI's terms also don't allow passing on its raw data as a feed. If you publish your
`footieform.csv`, see "Sharing the file" on the **footieform.csv explained** help page.

## Run

    python gui.py                                                      # everything
    python sl_results.py --from 2026-10-01 --to 2026-10-07 --uk-ire    # results, command line
    python sl_racecards.py --tomorrow --uk-ire                         # racecards, command line (or --date)
    python winners_cli.py --races data/cards_races_<date>.csv          # probable winners, command line
    python live_winners.py                                             # today's winners, auto-refreshing
    python raceform_tk.py [file.csv | file.db]                         # CSV/SQLite viewer on its own
    python football.py -w                                              # live football scores (--help for more)
    python football_model.py --day 2026-12-20                          # football predictions for a day
    python football_data.py                                            # add Scottish League One / Two (football-data.co.uk)
    python sportapi.py                                                 # check your SportAPI key (--add: add its games)
    python ladbrokes.py 2026-12-20                                     # Ladbrokes football prices for a day

## The tabs

- **Scrape results**: download results for a date range, watch replays, export CSV, add them to
  raceform.csv and fill in missing times and late comments.
- **Racecards**: today's, a coming day's or a past day's racecards, with runners, forecasts, Spotlight and form.
- **Probable winners**: ranks each race's runners with a model fitted to raceform.csv, and checks
  the picks against the results afterwards.
- **Football**: live football scores, fixtures, league tables and historical results (back to
  about 2001) from ESPN, with auto-refresh and CSV export. No account or key needed,
  except for live scores in Scottish League One and Two, which need your own free SportAPI key
  (see above). **Add to footieform.csv** keeps your football results file up to date.
- **Football predictions**: home / draw / away, correct score and half-time / full-time chances
  for coming matches, from a model fitted to `data/footieform.csv`, checked against the results
  afterwards, with Ladbrokes' prices and the profit / loss of £1 on each call (home / draw / away,
  over / under 2.5, both teams to score, correct score and HT/FT), and a value bet (home, draw or away) when a price beats the chance. Scottish League One and Two, which ESPN no longer lists, come from
  SportAPI (with your own key) or football-data.co.uk.
- **Join CSV files**: stack CSV files into one, or append them to an existing file.
- **CSV to table**: turn a CSV into a searchable, sortable web page (csvtotable).
- **Convert data**: convert between CSV, SQLite and Parquet, and preview files.
- **Parquet viewer**: browse, filter and export Parquet files.
- **CSV Viewer**: page through huge CSV files such as raceform.csv.
- **SQLite Viewer**: browse SQLite tables or run SQL.
- **CSV → SQLite**: load a CSV into a SQLite database using a schema file (`.schema` is
  raceform's table and is picked up automatically).

Untick tabs in the **View** menu to hide the ones you don't use; **Help → Help contents** has a
page for every tab plus a suggested **Daily routine**.

## Files

| File | What it is |
| --- | --- |
| `gui.py` | the main window |
| `sl_results.py`, `sl_racecards.py` | Sporting Life results / racecards scrapers (also command line) |
| `racecards_gui.py`, `winners_gui.py`, `join_csv_gui.py`, `csvtotable_gui.py`, `convert_gui.py`, `parquet_viewer_gui.py`, `raceform_tk.py` | the tabs (most also run on their own) |
| `form_model.py`, `winners_cli.py` | the probable winners model and its command line |
| `raceform_fill.py`, `join_csv_files.py` | adding to and filling in raceform.csv |
| `export_dialog.py`, `export_config.json` | the Export CSV column chooser and its saved layouts (incl. **RP layout**) |
| `help_window.py`, `version.py` | the help window and the version number |
| `live_winners.py` | small stand-alone window of today's winners |
| `football.py`, `football_gui.py` | football scores from ESPN: the command line and the Football tab |
| `football_model.py`, `football_predict_gui.py` | the football predictions model (also command line) and its tab |
| `football_data.py` | Scottish League One and Two results and fixtures from football-data.co.uk |
| `sportapi.py` | live scores for the same two leagues from SportAPI, with your own key |
| `ladbrokes.py` | Ladbrokes prices for the football predictions tab (also command line) |
| `.schema` | raceform's SQLite table definition (a hidden file) |
| `data/` | scrapes, racecards, picks and the download caches go here (`data/raw/`, `data/football_cache/`, `data/football_prices/`) |

Settings are remembered in `~/.config/atrs/`, `~/.csvtotable_gui.json` and `export_config.json`.

## Notes

- Requests to Sporting Life are spaced at least 0.5 s apart (1 s by default). Downloaded race
  pages are cached in `data/raw/`, so rescraping the same dates is quick.
- `race_id` is Sporting Life's id, not Racing Post's; horse names from Sporting Life have no
  country suffix; `rpr` and `ts` are not available from Sporting Life.
- All times are UK local time.
- Replays: races up to 25 Nov 2026 with Racing TV video play in VLC/ffplay. Since then Sporting
  Life only gives Timeform replays, so UK, Irish and UAE races open on racingtv.com (log in there;
  a free Racing TV login will do). At The Races replays open on attheraces.com (log in there).
  Right-click a race in Scrape results to choose the site.

## Support the software

This program is free and open source, and it will stay that way. I write and maintain it in my own
time. If it saves you some of yours, you can [buy me a coffee](https://ko-fi.com/derekreid).

Donations go towards the software only. They don't buy data, tips or extra features, and everyone
gets the same program. Bug reports are just as welcome.

**Need something built?** I take on small paid jobs in Python: desktop data tools, CSV / SQLite /
Parquet clean-up, forecasting models, and changes to this program. Jobs use data you own or have a
licence for, at a fixed price agreed first. [Tell me what you need](mailto:ziggystardust@riseup.net).

## Licence

GPL-3.0, see `LICENSE`.
