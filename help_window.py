"""Help for gui.py: a window with a contents list, search, and links between topics.

Topics are written in a tiny markup:
    # Title            (first line of each topic)
    ## Heading
    - bullet           1. numbered step
    > note / tip       (shaded box)
    **bold**           [[Other topic title]] (clickable link)
"""
import re
import tkinter as tk
from tkinter import ttk

from version import __version__

TITLES = []  # in contents order
BODIES = {}  # title -> text


def topic(text, after=None):
    """Add a help topic, at the end of the contents or just after the topic titled `after`.

    Tabs in other files add theirs when they are imported, after this file has loaded."""
    text = text.strip("\n").replace("{VERSION}", __version__)
    title = text.split("\n", 1)[0].lstrip("# ").strip()
    if title not in BODIES:
        TITLES.insert(TITLES.index(after) + 1 if after in TITLES else len(TITLES), title)
    BODIES[title] = text


# =============================================================================================
topic("""
# Getting started
This program collects horse racing results and racecards from Sporting Life, keeps your big
results file (**raceform.csv**) up to date and predicts probable winners. It does the same for
football (**footieform.csv**), and has tools for joining, converting and viewing CSV, SQLite and Parquet files.

## The tabs
- **Scrape results**: download results for a date range, watch replays, add them to raceform.csv
  and fill in missing times and comments. See [[Scrape results]].
- **Racecards**: download today's or a coming day's racecards. See [[Racecards]].
- **Probable winners**: rank each race's runners using a model built from raceform.csv.
  See [[Probable winners]].
- **Football**: live football scores, fixtures, league tables and historical results
  (from ESPN, and SportAPI for Scottish League One and Two), and adding results to footieform.csv. See [[Football]].
- **Football predictions**: home / draw / away and correct-score percentages for coming
  matches, from a model built from footieform.csv. See [[Football predictions]].
- **Join CSV files**: stack CSV files into one, or append them to an existing file.
  See [[Join CSV files]].
- **CSV to table**: turn a CSV into a searchable, sortable web page. See [[CSV to table]].
- **Convert data**: convert between CSV, SQLite and Parquet, and preview files.
  See [[Convert data]].
- **Parquet viewer**: browse, filter and export Parquet files. See [[Parquet viewer]].
- **CSV Viewer**: page through huge CSV files such as raceform.csv. See [[CSV Viewer]].
- **SQLite Viewer**: browse SQLite tables or run SQL. See [[SQLite Viewer]].
- **CSV → SQLite**: load a CSV into a SQLite database using a schema file. See [[CSV → SQLite]].

## The View menu
Untick a tab in **View** to hide it; tick it again to bring it back in its usual place.
**View → Show all tabs** brings every tab back. Your choice is remembered next time.
A hidden tab reappears by itself if something needs it, e.g. opening a CSV in the CSV Viewer.

**View → Save current view as default** remembers which tabs are shown, the tab you are on and
the window size and position. The program then opens in that view every time.
**View → Restore default view** puts it back after you have changed things;
**View → Clear default view** forgets it (the program then opens with the tabs as you last left them).

## Getting help
- **Help → Help contents** (or **F1**) opens this window at the help for the tab you are on.
- Type in the **Search** box to list only the topics that mention those words; matches are
  highlighted.
- Underlined blue text is a link to another topic.

## Where to start
If you just want the usual routine, read [[Daily routine]].
""")

# =============================================================================================
topic("""
# Daily routine
A typical day, from racecards to an up-to-date raceform.csv.

## Before racing
1. **Racecards** tab: choose the day and press **Scrape**. The cards are saved in the
   data folder as cards_races_<date>.csv and cards_runners_<date>.csv.
2. **Probable winners** tab: the Races and Runners boxes fill in with today's files.
   Check **Form file** points at raceform/form_2015-present/form_2015-present/raceform.csv and press **Find winners**.

## After racing
3. **Probable winners**: press **Check results** to see how the picks did.
4. **Scrape results** tab: press **Today** (or set From/To) and **Scrape**.
5. Press **Add to raceform.csv**. New runners are added; runners already there are skipped.

## A couple of days later
6. Sporting Life adds the in-running comments a day or two after the race. On the
   **Scrape results** tab set **From/To** to cover the days still missing comments and press
   **Fill times & comments**. See [[Filling in blanks]].

> Nothing writes to raceform.csv automatically. It only changes when you press
> **Add to raceform.csv** or **Fill times & comments**, or append to it in [[Join CSV files]].

## Football
1. **Football predictions** tab: press **Update results file** to add the games played since
   last time, so the model knows the latest results.
2. Press **Today** (or **Tomorrow** / **Next 7 days**), then **Predict**. Click a match for its
   correct scores and the rest of the detail.
3. While games are on, use the **Football** tab: **Today**, **Fetch**, then tick **Auto-refresh**.
4. Afterwards, go back to **Football predictions** and press **Check results** to see how the
   calls did. If you have closed the program since, choose the day again and press **Predict**:
   finished games show their results.

> footieform.csv only changes when you press **Update results file** or
> **Add to footieform.csv**, or append to it in [[Join CSV files]].
See [[Football]], [[Football predictions]] and [[footieform.csv explained]].
""")

# =============================================================================================
topic("""
# Scrape results
Downloads race results from Sporting Life for a range of days, shows them, and saves them.

## Choosing what to scrape
- **From / To**: the first and last day (YYYY-MM-DD). The buttons **Today**, **Yesterday**,
  **Last 7 days** and **Last 30 days** fill these in.
- **UK & Ireland only**: skip meetings in other countries.
- **Pattern/Listed only outside UK & IRE**: from other countries keep only Group, Grade and
  Listed races (no trotting). Ignored if UK & Ireland only is ticked.
- **Get sire/dam (slower)**: also look up each horse's sire, dam and damsire. The first time a
  horse is seen this costs an extra page; after that it is remembered.
- **Ignore cache**: download every race again instead of using the saved copy. See
  "The cache" below.
- **Delay (s)**: the pause between page requests (at least 0.5 s, to be polite to the site).
- **Output**: the folder the results CSVs and the cache go in (normally the data folder).
  **Browse…** picks another; **Open folder** opens it.

## Scraping
Press **Scrape**. Races appear in the top table as they arrive and the progress bar shows the
day being fetched. **Stop** ends it early (what was fetched is kept). When it finishes,
races_<dates>.csv and runners_<dates>.csv are written to the Output folder.

## Looking at the results
- Click a race to see its runners below.
- Click a column heading to sort by it; click again to reverse.
- **Watch replay** (or double-click a race) plays the replay:
  Racing TV replays play in VLC or ffplay from the start of the race (or in your browser if
  neither is installed). Since 26 November 2026 Sporting Life only gives Timeform replays
  (Video column "Timeform"): for UK, Irish and UAE races these open the race's replay page on
  racingtv.com, where you need to be logged in (a free Racing TV login will do); other countries
  open on sportinglife.com, which needs your Sky Bet login. At The Races replays open on
  attheraces.com, where you need to be logged in; otherwise the Sporting Life result page opens.
- **Right-click a race** to choose where to watch it: Racing TV, At The Races or the Sporting
  Life result page (handy if one of them doesn't have that race).

## Saving
- **Export CSV…** chooses exactly which columns go in a CSV, their order and their headings.
  See [[Export CSV dialog]].
- **Add to raceform.csv** appends the runners to raceform/form_2015-present/form_2015-present/raceform.csv in the Racing Post layout.
  See [[Add to raceform.csv]].
- **Fill times & comments** fills blank runner times and late comments in raceform.csv.
  See [[Filling in blanks]].

## The cache
Each race is saved under <Output>/raw/ once its result is official, so scraping the same day
again is fast and doesn't ask the site again. The catch: if a race was saved before its
comments were published, re-scraping keeps giving you the version without comments. Tick
**Ignore cache** to fetch fresh copies (or use **Fill times & comments**, which always does).

> How far back? Sporting Life results start in February 2005, and only cover full cards from
> about March 2005.
""")

# =============================================================================================
topic("""
# Export CSV dialog
Opened by **Export CSV…** on the Scrape results and Racecards tabs.

- **Dataset**: Runners (one row per horse, with its race's details) or Races (one row per race).
- The list shows every available field. Ticked (☑) fields are included: double-click the tick,
  or select a field and press **Toggle**. **All** and **None** tick or untick everything.
- **Top**, **Up**, **Down** and **Bottom** move the selected field to change the column order.
- To rename a column, select it and type in **Header for selected** (or double-click its
  heading).
- **Blank columns** export as empty cells, to line the CSV up with another spreadsheet.
  **Add blank** adds one and **Remove** removes the selected one; only blank columns can be
  removed (untick the others).
- **Exclude non-runners**: leave out horses that didn't run (Runners only).
- **RP layout** sets the columns, order and headings of a Racing Post results sheet, i.e.
  exactly raceform.csv's 37 columns, and ticks **Exclude non-runners**.
- **Reset** goes back to the default columns.
- **Save CSV…** writes the file. Your column setup is remembered (in export_config.json) and
  **Cancel** keeps it without saving a file.

> Exported files start with an invisible "byte-order mark" so Excel opens them correctly.
> The Join CSV files tab and the Add to raceform.csv button both handle this.
""")

# =============================================================================================
topic("""
# Add to raceform.csv
On the **Scrape results** tab, after a scrape.

It appends the scraped runners to **raceform/form_2015-present/form_2015-present/raceform.csv** in the same 37-column Racing Post
layout ("RP layout" in [[Export CSV dialog]]), leaving out non-runners.

## What counts as already there
A runner is already in the file if the **date, race_id and horse** match. Such runners are not
added again. Instead, any of their **blank** cells are filled from the new scrape (for example a
comment that has appeared since). A value that is already there is never overwritten.

## What you see
1. It asks you to confirm and says how many runners it will add.
2. It works in the background (reading the 740 MB file takes a while).
3. It reports how many rows were added, filled in, and skipped as already complete.

## Safety
- If raceform.csv's columns aren't the expected 37, it stops and changes nothing.
- When cells need filling, the file is rewritten: a new copy is written next to it
  (raceform.csv.updating) and swapped in only when complete, so a failure leaves the original
  untouched. It needs free disk space about the size of the file, and checks first.
- Lines that don't change are copied exactly as they were.

> Racing Post's own times and ratings (rpr, ts) aren't on Sporting Life, so they stay blank on
> rows added this way. Runner times can be worked out: see [[Filling in blanks]].
""")

# =============================================================================================
topic("""
# Filling in blanks
The **Fill times & comments** button on the **Scrape results** tab.

## What it does
1. Looks in raceform.csv for days between **From** and **To** that have runners with a blank
   comment.
2. Fetches again, from Sporting Life and ignoring the cache, just the races on those days that
   have blank comments, and fills in the blank cells of runners already in the file (comments
   mostly, but any blank detail).
   No rows are added and nothing is overwritten.
3. Fills blank runner **times** across the whole file (races since November 2025).
Then it reports how many comments and times it filled.

## Settings it uses
Only **Delay** from the tab: it fetches exactly the races that need it, whatever the other
options say. Pages go to a temporary folder, so your data folder and its cache are not touched.

## Time and stopping
It costs one page per day plus one per race with blank comments, at the tab's **Delay**
(about a second each), so a few days take a minute or so. Days without blank comments are
skipped. **Stop** ends it early; races already fetched are still filled in.

## How the times are worked out
Sporting Life only gives the winner's time. Racing Post gives every finisher a time: the
winner's time plus the distance beaten, converted at a set number of lengths per second.
Since late October 2025 Racing Post uses:
- Flat: **6** lengths per second, or **5** on soft, heavy or yielding ground.
- Jumps: **5** lengths per second, or **4** on soft, heavy or yielding ground.
(Before that it was always 5.) Tested on Racing Post's own data, 90% of the worked-out times
are identical and 99.5% are within 0.04 seconds.

Runners without a finishing position (pulled up, fell, unseated, refused, or shown as "-")
don't get a time, and nor do finishers with no distance beaten.

## Comments that never come
Foreign races (France, the USA, Australia, Japan…) usually never get comments, so those stay
blank however often you re-check.

> Don't run this while another write to raceform.csv is going on (e.g. Add to raceform.csv,
> or a Join CSV files append to it).
""")

# =============================================================================================
topic("""
# Racecards
Downloads racecards (declared runners) from Sporting Life.

## Choosing the day
- **Day**: today, tomorrow, or any of the next six days (the site lists cards about that far
  ahead). Cards are usually published around midnight the day before.
- **A past day**: type its date in the Day box (10/12/2026 or 2026-12-10), or paste the address
  of one of its races (racecard or result page) into **Saved page or race link**. Then use the
  card on [[Probable winners]] to test the picks. Career runs, wins and places are left blank,
  because the site only has today's totals, and the prices are the final ones.
- **UK & Ireland only**, **Get sire/dam (slower)** and **Delay (s)** work as on
  [[Scrape results]].
- **Output**: where the cards are saved (normally the data folder).

## When the site won't serve a day
Some days the site won't give the scraper the racecards page. Instead you can use:
- a racecards page **saved from your browser** (File → Save Page As…), chosen with **Choose…**; or
- the **address of any one race** that day, pasted into the box.
The tab then picks the right day from it. **Clear** empties the box.

## Scraping and browsing
Press **Scrape** (**Stop** ends it early). The cards are saved as cards_races_<date>.csv and
cards_runners_<date>.csv. Click a race to see its runners; click a runner to see its details on
the right: age, colour, sex and breeding; trainer, jockey (and claim) and owner; current, best
and forecast odds; career runs, wins and places; headgear (and whether it's the first time);
the racecard comment; and its recent runs. Column headings sort.

## Showing and exporting
- **Show**: one course, or all courses.
- **Export**: **all races shown**, or **selected races only** (Ctrl-click or Shift-click races to
  select several), then **Export CSV…** (see [[Export CSV dialog]]).
""")

# =============================================================================================
topic("""
# Probable winners
Ranks each race's runners by their chance of winning, using a model learned from your form file.

## The files
- **Form file**: your past results, i.e. **raceform/form_2015-present/form_2015-present/raceform.csv**. Use **Browse…** to point
  at it if the box shows another path.
- **Races (cards_races)**: the day's racecard, from the [[Racecards]] tab. Today's is filled in
  for you.
- **Runners (cards_runners)**: filled in automatically to match the Races file.
- **A past day without a saved card**: fetch it on the [[Racecards]] tab by typing its date, then
  choose its cards_races file here with **Browse…**.
Pick CSV files here, not the model's .pkl file.

## Finding winners
Press **Find winners**. The first time (or after the form file has changed) the model is
built from every race in the form file, which takes a few minutes; it's then saved in the data
folder (winners_model_<name>.pkl) and loaded instantly next time.
- **Rebuild model**: build it again even if it seems up to date. Tick this if you updated
  raceform.csv while the program was open, because the model already loaded is reused for the
  rest of the session.
- **Stop** cancels.

## Reading the tables
Top table, one row per race:
- **Pick**, **Win %**: the top-ranked runner and its chance.
- **Fair**: the decimal odds that chance is worth (1 ÷ chance). **Price**: the current price.
  Green means the price is more than 10% better than fair ("value").
- **Next best**, **Form-only pick** (ignoring the market), **Spotlight pick** (the racecard's
  own verdict), **Result**/**Winner** once results are checked.
Bottom table, the selected race's runners: rank, **Win %**, **Fair**, **Price**, **Value**
(price × chance; above 1 is value), **Form %** and **Form #** (form alone), **OR**, recent
form, **Days** since last run, **Last-run clues** (from the last run's comment, e.g. trouble
in running, finished well, weakened), jockey, trainer and **Spot** (the Spotlight pick).
Click a runner to see what pushed its chance up (green) or down (red).

## Options
- **Show**: one course or all.
- **Rank by**: **form + market** (uses prices too) or **form only**.

## After racing
- **Check results** fetches the results of races that have been run and colours the runners:
  green won, yellow placed (2nd/3rd), red lost. A summary line shows how each way of picking did
  so far (Pick, Form-only, Spotlight, SP favourite): wins, top-3 finishes, and profit or loss
  from £1 on each at starting price.
- **Export picks…** saves the picks as picks_<date>.csv.

> Nothing about a race's own result is used to predict it: the model only uses runs from
> earlier days. If raceform.csv already has results from the card's day or later (e.g. you are
> testing on a day that has been run), they are left out. That needs its own model, which takes
> a few minutes to build and is saved separately (winners_model_<name>_past_card.pkl).
""")

# =============================================================================================
topic("""
# Join CSV files
Stacks several CSV files into one, or adds them to the end of an existing file.

## Steps
1. **Add files…** and pick the CSVs. They are joined top to bottom in the order listed;
   **Move up**/**Move down** change the order, **Remove** (or the Delete key) and **Clear**
   take them off the list.
2. **Output file**: where the result goes (**Browse…**).
3. Choose how to write it (below) and press **Combine**.
The work happens in the background; **Combine** is greyed out until it finishes.

## Writing a new file
With **Append to output file if it exists** unticked, the output is created (or replaced),
keeping only the first file's header row.

## Appending
With **Append** ticked and the output file already there, rows are added to its end. Rows
already in it are skipped, so appending the same file twice does no harm.

**…and fill in blank cells on rows already in it, matching rows on** (ticked by default):
rows count as "already there" when the columns named in the box match (normally
**date, race_id, horse**), even if other details differ. Such rows aren't added again;
instead their blank cells are filled from your input file. Existing values are never
overwritten. Unticked, a row only counts as already there if every column is identical.

## Header checks
Before joining, the header rows are compared (when appending, with the output's header).
- If they differ you're warned and can **Combine anyway** (their header rows are dropped and
  columns may not line up).
- Filling in blanks needs every file to have the same columns, so with that option it stops
  instead and tells you which files differ.
- Invisible byte-order marks (added by Excel and by Export CSV…) and spaces around names are
  ignored, so headers that look the same are treated as the same.

> Appending to raceform.csv with fill-in-blanks rewrites the file safely, like
> [[Add to raceform.csv]]. It needs free disk space about the size of the file.
""")

# =============================================================================================
topic("""
# CSV to table
Turns a CSV into a web page with a searchable, sortable table (using the csvtotable tool).
This is how the yearly pages on the website are made.

## Files
- **Input CSV**: the CSV to convert.
- **Output HTML**: the page to create.

## Heading & options
- **Heading**: the title shown above the table (and the page title). **Size (px)**: its size.
- **Pagination**: split the table into pages instead of one long list.
- **Export buttons**: add buttons to the page for copying or downloading the table.
- **Open in browser when done**: show the page straight away.

## Colours
Click a swatch to change that colour: page and table background, heading, column header text
and background, the line under the headers, cell text, row lines, row hover text, and buttons /
current page. **Reset colours** goes back to the defaults.

Press **Convert**. Your settings are remembered between runs.

> A big CSV makes a big page: a full year of results is 30–85 MB, which takes a while to load in
> a browser. GitHub refuses single files over 100 MB.
""")

# =============================================================================================
topic("""
# Convert data
Converts a file between **CSV**, **SQLite** and **Parquet**, and previews any of them.
Large files are converted in batches, so they don't need to fit in memory.

## Source file
- **File**: type a path and press Enter, or **Browse…**. The format is detected and shown.
- **Table**: for a SQLite source, the table to use.
- **Rows to show** and **Load preview**: show the first rows, with the column names and types on
  the left.

## Convert to
1. Pick the output format: **CSV**, **SQLite** or **Parquet**.
2. **Detect CSV column types (otherwise all text)**: for a CSV source, store whole numbers and
   decimals as numbers. Unticked, everything is text.
3. **Output**: suggested from the source's name; change it or **Browse…**.
4. For SQLite output: **SQLite table** is the table to create.
5. Press **Convert**. **Cancel** stops it; **View output** opens the result in the preview.
An existing output file (or SQLite table) is replaced, after asking.

## Schema file (SQLite output)
**Schema** lets you choose a file with a **CREATE TABLE** statement (for example the
**.schema** file that defines raceform's 37-column "data" table). Then:
- the table is created exactly as the file defines it, including any indexes it creates;
- **SQLite table** becomes a list of the tables in the file;
- source columns are matched to the table's columns by name (ignoring capitals and [ ] around
  names); table columns missing from the source are left empty, and source columns not in the
  table are skipped; the status line says what matched;
- empty cells and lone dashes (-, –, —) are stored as NULL, so number columns hold numbers.
**Clear** goes back to building the table from the source's columns. The schema file you choose
is remembered next time.

> The [[CSV → SQLite]] tab also loads CSVs with a schema file, and can append to an existing
> table instead of replacing it.
""")

# =============================================================================================
topic("""
# Parquet viewer
Browses Parquet files of any size: only the page you're looking at is read.

## Opening
**Open…** (Ctrl+O) chooses a file. The **Data** tab shows the rows; **Schema** shows each
column's type, number of empty values, smallest and largest value and size; **Metadata** shows
the file's details.

## Moving around
Use the page arrows, type a **Page** number, or change **Rows/page**. Alt+Left / Alt+Right go
to the previous / next page, Alt+Home / Alt+End to the first / last.

## Choosing columns
**Columns…** picks which columns to show (only those are read from disk, so it's faster).
**All** / **None** tick or untick every column.

## Sorting
Click a column heading: ascending, then descending, then off.

## Filtering
Build a filter from a column, a condition (==, !=, >, <, contains, starts with, ends with,
regex, is null, not null and so on) and a **Value** (Ctrl+F jumps to the value box);
**Add (AND)** stacks another condition, **Remove last** takes one off, **Clear** removes them
all. Tick **ignore case** for text. Filtering runs in the background on big files.

## Right-click menus
- On a heading: sort, hide the column, **Value counts…** (how often each value appears),
  **Filter on this column…**, show all columns.
- On a row: copy the row or cell, **View record…** (all its fields), filter on the cell's value.
Double-click a row to see the full record. Ctrl+C copies the selected rows (tab-separated,
ready to paste into a spreadsheet); Ctrl+A selects all rows on the page.

## Exporting
**Export…** (Ctrl+E) saves what you're looking at (filters, sort and visible columns applied)
as CSV, TSV or Parquet.

> The keyboard shortcuts only work while the Parquet viewer tab is showing.
""")

# =============================================================================================
topic("""
# CSV Viewer
Pages through very large CSV files, such as raceform.csv, without loading them into memory.

- **Open CSV…** chooses the file. It opens straight away; in the background the viewer works
  out where every row starts, so any page can be jumped to.
- Move with the page arrows, the **Page** box, or **Rows/page**.
- **Go to row**: type a row number and press **Go**.
- **Find**: type some text, choose a column **in** which to look (or all columns), tick
  **Match case** if needed, and press **Find next** (again for the next match). **Stop** ends a
  long search.
- Double-click a row to see the whole record, which is handy for long comments.
- **Display blank cell dates**: choose a period (**Last 2 days**, **Last week**, **Last month**
  or **All dates**) and press the button. A window lists each date with how many runners have a
  blank comment, time, sp, going or jockey, and which courses they are at, so you know exactly
  which days to re-scrape (see [[Filling in blanks]]). It reads the open file if it has a date
  column, otherwise raceform.csv. Select dates and press **Copy dates** to copy them, or
  **Rescrape selected** to set **From/To** on the Scrape results tab to the first and last
  selected date and start **Fill times & comments** (nothing selected means every date listed).
  Some blanks never fill: non-finishers have no time, and foreign races often get no comments.
- **Dead races**: when the site re-lists a race under a new id (usually after the off time
  changes by a few minutes) the old race stays in the file with no SP or jockey for anyone, and
  can never be filled. The blank cell dates window lists these separately and leaves them out
  of the counts. **Remove dead races** deletes their rows; the file as it was is kept as
  raceform.csv.bak (replacing any older one).
""")

# =============================================================================================
topic("""
# SQLite Viewer
Browses SQLite databases (for example raceform.db) and runs your own SQL.

- **Open DB…** chooses the database.
- **Table**: pick a table to page through it (page arrows, **Page**, **Rows/page**).
- **SQL**: type a query and press **Run SQL (Ctrl+Enter)**. Long queries can be stopped
  with **Stop**. The result pages like a table.
- **Export results to CSV…** saves the current table or query result.
- Double-click a row to see the whole record.

> Example query: SELECT horse, COUNT(*) AS wins FROM data WHERE pos = 1 GROUP BY horse
> ORDER BY wins DESC LIMIT 20
""")

# =============================================================================================
topic("""
# CSV → SQLite
Creates a SQLite database from a CSV, or adds a CSV's rows to an existing database, using the
table definition in a schema file.

1. **CSV file**: the CSV to load.
2. **Schema file**: a file with a CREATE TABLE statement (the **.schema** file in the program
   folder defines raceform's "data" table and is chosen for you). **Reload schema** reads it
   again after you edit it.
3. **Output database**: the .db file to create or add to.
4. Options:
   - **Replace the table if it already exists (otherwise rows are appended)**.
   - **Store empty, '-' and '–' values as NULL** (recommended, so numbers stay numbers).
5. **Create database**. The log shows which CSV columns matched the table; table columns not in
   the CSV are left empty and CSV columns not in the table are skipped. **Cancel** stops it.
6. **Open in SQLite Viewer** shows the result.

> The [[Convert data]] tab can also use a schema file, and converts from Parquet and SQLite too.
""")

# =============================================================================================
topic("""
# raceform.csv explained
Your main results file: **raceform/form_2015-present/form_2015-present/raceform.csv** in the program folder, one row per runner,
oldest first. It currently covers 2015 onwards (earlier years are in the raceform archive
folders).

## Columns
date, course, race_id, off (time), race_name, type (Flat, Hurdle, Chase…), class, pattern
(Group/Listed), rating_band, age_band, sex_rest (sex restriction), dist, going, ran (runners),
num (saddle-cloth), pos, draw, ovr_btn (total distance behind the winner), btn (distance behind
the horse in front), horse, age, sex, wgt, hg (headgear), time, sp, jockey, trainer, prize, or
(official rating), rpr and ts (Racing Post ratings), sire, dam, damsire, owner, comment.

## Where the rows come from
Up to April 2026 the rows are from Racing Post. From May 2026 they are added from Sporting
Life with [[Add to raceform.csv]].

## Blanks that are normal
- **pattern**, **sex_rest**, **rating_band**: only some races have them.
- **class**: Irish and foreign races often have none.
- **draw**: jump races have no draw.
- **hg**: blank means no headgear.
- **prize**: unplaced runners won nothing.
- **or**: unrated horses.
- **ovr_btn**, **btn**, **time**: non-finishers.
- **comment**: foreign races usually have none.

## Blanks from Sporting Life
- **rpr**, **ts**, **rating_band**: Sporting Life doesn't publish them, so rows added from it have none.
- **time**: Sporting Life only gives the winner's time; the rest can be worked out.
- **comment**: published a day or two after the race.
The last two are what [[Filling in blanks]] fixes.

> raceform.csv is large (about 740 MB). Opening it in a spreadsheet is slow or impossible; use
> the [[CSV Viewer]], or convert it to SQLite or Parquet with [[Convert data]].
""")

# =============================================================================================
topic("""
# footieform.csv explained
Your football results file: **data/footieform.csv** in the program folder, one row per game.
[[Football predictions]] is built from it. It isn't in the download: you make your own.

## Making one
1. On the [[Football]] tab tick the leagues you want under **Leagues**.
2. Press **This season**, or set **From** / **To** to go back further. A season or two is
   plenty, because older games count for less and less.
3. Press **Fetch**, then **Add to footieform.csv**. The file is created if it isn't there.

After that, **Update results file** on the Football predictions tab keeps it up to date.

## Columns
- **date**, **time**: the day and kick-off, in your computer's time zone.
- **league**: the competition, e.g. Premier League, Scottish Cup.
- **status**: FT (full time), AET (after extra time) or FT-Pens (decided on penalties).
- **home**, **home_score**, **away_score**, **away**: the teams and the final score. This
  includes extra time, but not penalty shoot-outs.
- **home_pens**, **away_pens**: the penalty shoot-out score.
- **home_scorers**, **away_scorers**: scorers with the minute (pen = penalty, og = own goal).
- **red_cards**: players sent off, with the minute and team.
- **venue**, **attendance**: the ground and the crowd.
- **espn_id**, **url**: ESPN's number for the game and its match page. For Scottish League One
  and Two, **url** shows where the game came from: SportAPI or football-data.co.uk.
- **home_ht**, **away_ht**: the half-time score.

## Blanks that are normal
- **home_pens**, **away_pens**: the game didn't go to penalties.
- **home_scorers**, **away_scorers**: that side didn't score, or ESPN didn't list the scorers.
- **red_cards**: nobody was sent off.
- **home_ht**, **away_ht**: worked out from the scorers' minutes, so blank if any are missing.
- **venue**, **attendance**, **espn_id**: Scottish League One and Two games since September 2025
  have none of these. They only have scorers and red cards if you have a SportAPI key.

## How games are matched
A game is already there if its **espn_id** matches. Games from SportAPI and football-data.co.uk
are matched by date, league and teams instead. Games already there aren't added again, but their
blank cells are filled in. Values already in the file are never changed.

## Order
New games go on the end, so the file isn't always in date order. That doesn't matter: the
model sorts the games itself.

## Sharing the file
SportAPI's terms let you use its data yourself, but not pass the raw data on as a feed. If you
publish footieform.csv, leave out what came from SportAPI. From a terminal, in the program folder:
python -c "import football_data as f; f.public_copy('data/footieform.csv', 'public.csv')"
makes a copy with football-data's version of those games instead.

> Games that went to extra time are predicted and checked on their 90-minute score, which is
> worked out from the scorers' minutes.
""")

# =============================================================================================
topic("""
# Files and folders
Everything lives in the program folder (atrs).

## In the program folder
- **data/**: scrapes and cards.
  - races_<dates>.csv and runners_<dates>.csv: results from [[Scrape results]].
  - cards_races_<date>.csv and cards_runners_<date>.csv: cards from [[Racecards]].
  - picks_<date>.csv: from [[Probable winners]].
  - footieform.csv: your football results, used by [[Football predictions]]. See
    [[footieform.csv explained]].
  - football_picks_<date>.csv: from [[Football predictions]].
  - football_cache/: saved ESPN and SportAPI days, so fetching them again is instant.
  - winners_model_<name>.pkl: the saved winners model.
  - raw/: the saved copies (cache) of each race page and horse.
- **raceform/form_2015-present/form_2015-present/raceform.csv**: your main results file. See [[raceform.csv explained]].
- **raceform/archive_…/**: earlier years as yearly .html pages and .db databases.
- **.schema**: the table definition for raceform data, used by [[CSV → SQLite]] and
  [[Convert data]].
- **export_config.json**: your Export CSV column setups.

## Remembered settings (in your home folder)
- ~/.config/atrs/gui_view.json: which tabs are shown, and the saved default view (View menu).
- ~/.config/atrs/sportapi_key: your SportAPI key, if you have one (see [[Football]]).
- ~/.config/atrs/convert_gui.json: the Convert data schema file.
- ~/.join_csv_gui.json: Join CSV files' output file and options.
- ~/.csvtotable_gui.json: CSV to table settings and colours.
Deleting one of these just puts that tab back to its defaults.
""")

# =============================================================================================
topic("""
# Keyboard shortcuts
## Anywhere
- **F1**: help for the tab you're on.

## Parquet viewer (while it's showing)
- **Ctrl+O**: open a file. **Ctrl+E**: export the view.
- **Ctrl+F**: jump to the filter value box.
- **Ctrl+C**: copy selected rows. **Ctrl+A**: select all rows on the page.
- **Alt+Left / Alt+Right**: previous / next page. **Alt+Home / Alt+End**: first / last page.

## SQLite Viewer
- **Ctrl+Enter**: run the SQL.

## Join CSV files
- **Delete**: remove the selected files from the list.

## Lists and tables
- Click a column heading to sort; click again to reverse.
- **Ctrl-click / Shift-click**: select several races (Racecards).
- **Double-click** a race (Scrape results) to watch its replay, a game (Football) to open its
  match page, or a row (viewers) to see the whole record.
""")

# =============================================================================================
topic("""
# Troubleshooting
## "Headers don't match" when the headers look the same
That warning only appears for real differences now: invisible byte-order marks and spaces
around names are ignored. Look at the list of columns it shows for each file.

## Comments are still blank after re-scraping
The saved copy (cache) of the race was made before the comments were published. Tick
**Ignore cache** before scraping, or use **Fill times & comments** (see [[Filling in blanks]]).
Foreign races usually never get comments.

## Probable winners seems out of date
After updating raceform.csv in the same session, tick **Rebuild model** before
**Find winners**.

## "Could not update raceform.csv" / not enough disk space
Filling blanks rewrites the file and needs free space about its size (740 MB or so). Free some
space and try again; the original file is never left half-written.

## A Sporting Life day shows no races
Results only go back to February 2005. Racecards for a day are usually published around
midnight before; until then a scrape finds nothing. For racecards the site won't serve, use a
saved page or a race link (see [[Racecards]]).

## A replay won't play
Racing TV replays need VLC or ffplay installed (otherwise they open in the browser). At The
Races replays open on attheraces.com and need you to be logged in there. Timeform replays open
on racingtv.com (UK, Irish and UAE races; log in there, a free login will do) or on
sportinglife.com (log in with your Sky Bet account). If the site that opens doesn't have the race,
right-click the race and try another. A Video column showing "?" means Sporting Life says there
is a video but hasn't supplied one.

## Two things writing raceform.csv at once
Let one finish before starting another (Add to raceform.csv, Fill times & comments, or a Join
CSV files append to raceform.csv).

## The window is slow while something runs
Big jobs (scraping, filling, joining) run in the background; the progress bar and status line
show what's happening. Reading raceform.csv alone takes the best part of a minute.

## Football: no games are shown
Check that **Live only** is off and the **Team** box is empty, as both hide games. Then check
the dates and that the right competitions are ticked under **Leagues**. If requests failed,
the reason is in the box at the bottom of the tab.

## Football: a score or scorer is missing or wrong
Days more than a day old are saved and not fetched again. If ESPN corrected a game later, tick
**Ignore cache** and **Fetch** again. Adding it to footieform.csv again fills in blanks, but
doesn't change a score already there.

## Football predictions: "Can't find footieform.csv"
You need to make the results file first. See [[footieform.csv explained]].

## Football predictions: a league or match is missing
Only leagues already in footieform.csv are predicted. To start a new one, fetch its past season
on the [[Football]] tab and press **Add to footieform.csv**. Postponed games are left out.
Without a SportAPI key, Scottish League One and Two fixtures only appear a few days ahead.

## Football: no live scores for Scottish League One or Two
These need a free SportAPI key: see [[Football]]. If you have one, **Fetch** and look in the box at
the bottom of the tab, which says if the key was refused or the day's requests are used up.

## Football predictions: the first Predict is slow
The back-test is run again whenever footieform.csv has changed. After that it is saved, so the
next **Predict** is quicker.

## Football predictions: a team's chances look odd
Look at the number of games under **Ratings** when you click the match. A team with few games
is treated as close to average for its league. The model only knows results: it doesn't know
about injuries, suspensions, transfers or a new manager.
""")

# =============================================================================================
topic("""
# About
**Sporting Life Results Scraper** version {VERSION} and racing data tools.

- Results and racecards come from sportinglife.com. Results are available from February 2005.
- Older form (from 1988) comes from Racing Post data in the raceform archive folders.
- The winners model is a conditional logit fitted to every race in the form file.

Built with Python and Tkinter.
""")

# =============================================================================================

TAB_TOPICS = {
    "Scrape results": "Scrape results", "Racecards": "Racecards",
    "Probable winners": "Probable winners", "Join CSV files": "Join CSV files",
    "CSV to table": "CSV to table", "Convert data": "Convert data",
    "Parquet viewer": "Parquet viewer", "CSV Viewer": "CSV Viewer",
    "SQLite Viewer": "SQLite Viewer", "CSV → SQLite": "CSV → SQLite",
}

INLINE = re.compile(r"\*\*(.+?)\*\*|\[\[(.+?)\]\]")


def logical_lines(body):
    """Rejoin the source's wrapped lines: an indented line continues the line before it, a plain
    line continues a plain paragraph, and consecutive '> ' lines form one note."""
    out = []
    for raw in body.split("\n"):
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            out.append("")
            continue
        if line[0] == " " and stripped.startswith("- "):
            out.append("  - " + stripped[2:])          # sub-bullet
            continue
        prev = out[-1] if out else ""
        if line[0] == " " and prev:
            out[-1] = prev + " " + stripped             # continuation of a bullet or step
            continue
        if line.startswith("> ") and prev.startswith("> "):
            out[-1] = prev + " " + line[2:].strip()
            continue
        is_block = line.startswith(("# ", "## ", "- ", "> ")) or re.match(r"\d+\. ", line)
        if (not is_block and prev and not prev.startswith(("#", "- ", "  - ", "> "))
                and not re.match(r"\d+\. ", prev)):
            out[-1] = prev + " " + stripped             # continuation of a paragraph
            continue
        out.append(line)
    return out


class HelpWindow(tk.Toplevel):
    _instance = None

    @classmethod
    def show(cls, parent, title=None):
        """Open (or raise) the help window at a topic."""
        if cls._instance is None or not cls._instance.winfo_exists():
            cls._instance = cls(parent)
        win = cls._instance
        win.deiconify()
        win.lift()
        win.focus_set()
        win.open_topic(title if title in BODIES else TITLES[0])
        return win

    def __init__(self, parent):
        super().__init__(parent)
        self.title("Help")
        self.geometry("980x680")
        self.minsize(600, 400)
        self.current = None
        self.history = []

        top = ttk.Frame(self, padding=(8, 8, 8, 4))
        top.pack(fill="x")
        self.back_btn = ttk.Button(top, text="◀ Back", command=self.back, state="disabled")
        self.back_btn.pack(side="left")
        ttk.Label(top, text="Search").pack(side="left", padx=(16, 4))
        self.search_var = tk.StringVar()
        entry = ttk.Entry(top, textvariable=self.search_var, width=34)
        entry.pack(side="left")
        entry.bind("<Return>", lambda e: self._next_match())
        ttk.Button(top, text="✕", width=3, command=lambda: self.search_var.set("")).pack(side="left", padx=2)
        self.match_var = tk.StringVar()
        ttk.Label(top, textvariable=self.match_var, foreground="grey").pack(side="left", padx=8)
        self.search_var.trace_add("write", lambda *_: self._search_changed())

        pane = ttk.PanedWindow(self, orient="horizontal")
        pane.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        left = ttk.Frame(pane)
        self.toc = tk.Listbox(left, activestyle="none", exportselection=False, width=26)
        self.toc.pack(fill="both", expand=True)
        self.toc.bind("<<ListboxSelect>>", self._toc_clicked)
        right = ttk.Frame(pane)
        self.text = tk.Text(right, wrap="word", padx=14, pady=10, cursor="arrow",
                            borderwidth=0, highlightthickness=0, spacing1=1, spacing3=2)
        ys = ttk.Scrollbar(right, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=ys.set)
        self.text.pack(side="left", fill="both", expand=True)
        ys.pack(side="left", fill="y")
        pane.add(left, weight=1)
        pane.add(right, weight=4)

        base = ("TkDefaultFont", 10)
        t = self.text
        t.tag_configure("body", font=base, lmargin1=0, lmargin2=0)
        t.tag_configure("h1", font=("TkDefaultFont", 16, "bold"), spacing3=8, foreground="#1f3f6f")
        t.tag_configure("h2", font=("TkDefaultFont", 12, "bold"), spacing1=10, spacing3=3,
                        foreground="#1f3f6f")
        t.tag_configure("bullet", lmargin1=12, lmargin2=28)
        t.tag_configure("bullet2", lmargin1=32, lmargin2=48)
        t.tag_configure("note", background="#eef3fb", lmargin1=8, lmargin2=8, rmargin=8,
                        spacing1=4, spacing3=4)
        t.tag_configure("bold", font=("TkDefaultFont", 10, "bold"))
        t.tag_configure("link", foreground="#1a5fb4", underline=True)
        t.tag_configure("match", background="#ffe066")
        t.tag_configure("current_match", background="#ff9f1a")
        t.tag_bind("link", "<Enter>", lambda e: t.configure(cursor="hand2"))
        t.tag_bind("link", "<Leave>", lambda e: t.configure(cursor="arrow"))
        t.configure(state="disabled")
        self.bind("<Escape>", lambda e: self.withdraw())
        self.bind("<Alt-Left>", lambda e: self.back())
        self._fill_toc(TITLES)

    # ---------- contents & navigation ----------
    def _fill_toc(self, titles):
        self.toc_titles = titles
        self.toc.delete(0, "end")
        for title in titles:
            self.toc.insert("end", title)
        self._select_in_toc()

    def _select_in_toc(self):
        self.toc.selection_clear(0, "end")
        if self.current in self.toc_titles:
            i = self.toc_titles.index(self.current)
            self.toc.selection_set(i)
            self.toc.see(i)

    def _toc_clicked(self, _e):
        sel = self.toc.curselection()
        if sel:
            self.open_topic(self.toc_titles[sel[0]])

    def open_topic(self, title, remember=True):
        if title == self.current:
            self._highlight()
            return
        if remember and self.current:
            self.history.append(self.current)
        self.back_btn.configure(state="normal" if self.history else "disabled")
        self.current = title
        self._render(BODIES[title])
        self._select_in_toc()
        self._highlight()

    def back(self):
        if self.history:
            self.open_topic(self.history.pop(), remember=False)
            self.back_btn.configure(state="normal" if self.history else "disabled")

    # ---------- rendering ----------
    def _render(self, body):
        t = self.text
        t.configure(state="normal")
        t.delete("1.0", "end")
        links = 0
        for line in logical_lines(body):
            stripped = line.strip()
            if line.startswith("# "):
                t.insert("end", line[2:].strip() + "\n", ("h1",))
                continue
            if line.startswith("## "):
                t.insert("end", line[3:].strip() + "\n", ("h2",))
                continue
            tags = ("body",)
            if line.startswith("> "):
                tags = ("body", "note")
                line = line[2:]
            elif line.startswith("  - "):
                tags = ("body", "bullet2")
                line = "◦ " + line[4:]
            elif line.startswith("- "):
                tags = ("body", "bullet")
                line = "• " + line[2:]
            elif re.match(r"\d+\. ", line):
                tags = ("body", "bullet")
            elif not stripped:
                t.insert("end", "\n", ("body",))
                continue
            pos = 0
            for m in INLINE.finditer(line):
                t.insert("end", line[pos:m.start()], tags)
                if m.group(1):
                    t.insert("end", m.group(1), tags + ("bold",))
                else:
                    target = m.group(2)
                    tag = f"link{links}"
                    links += 1
                    t.insert("end", target, tags + ("link", tag))
                    t.tag_bind(tag, "<Button-1>", lambda e, x=target: self.open_topic(x))
                pos = m.end()
            t.insert("end", line[pos:] + "\n", tags)
        t.configure(state="disabled")
        t.yview_moveto(0)

    # ---------- search ----------
    def _words(self):
        return [w for w in self.search_var.get().lower().split() if w]

    def _search_changed(self):
        words = self._words()
        if not words:
            self._fill_toc(TITLES)
            self.match_var.set("")
        else:
            hits = [title for title in TITLES if all(w in BODIES[title].lower() for w in words)]
            self._fill_toc(hits)
            self.match_var.set(f"{len(hits)} topic(s)" if hits else "no matches")
            if hits and self.current not in hits:
                self.open_topic(hits[0])
        self._highlight()

    def _highlight(self):
        t = self.text
        t.tag_remove("match", "1.0", "end")
        t.tag_remove("current_match", "1.0", "end")
        self.matches = []
        for w in self._words():
            start = "1.0"
            while True:
                pos = t.search(w, start, "end", nocase=True)
                if not pos:
                    break
                end = f"{pos}+{len(w)}c"
                t.tag_add("match", pos, end)
                self.matches.append((pos, end))
                start = end
        self.matches.sort(key=lambda m: tuple(map(int, m[0].split("."))))
        self.match_index = -1
        if self.matches:
            self._next_match()

    def _next_match(self):
        if not getattr(self, "matches", None):
            return
        t = self.text
        t.tag_remove("current_match", "1.0", "end")
        self.match_index = (self.match_index + 1) % len(self.matches)
        pos, end = self.matches[self.match_index]
        t.tag_add("current_match", pos, end)
        t.see(pos)


def show_about(parent):
    HelpWindow.show(parent, "About")
