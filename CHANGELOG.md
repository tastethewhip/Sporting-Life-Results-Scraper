# Changelog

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
