# Sales dashboard: build test

A small web app for the Sep–Oct 2026 sample sales data. It shows net sales by region and by brand, flags the 5 weakest outlets, and writes a one-paragraph summary a sales manager can read in Telegram, in English or Bahasa Indonesia.

## Run it

```
python3 app.py
```

This opens http://localhost:8000 in your browser. It needs Python 3.9 or newer (tested on 3.9 and 3.14) and nothing else: no `pip install`, no internet. On Windows, use `python app.py` or `py app.py`.

| Command | What it does |
| --- | --- |
| `python3 app.py path/to/export.csv` | Use another export with the same 15 columns |
| `python3 app.py --summary` | Print the Telegram paragraph and exit |
| `python3 app.py --summary --lang id --region "Jawa Barat"` | Print it in Bahasa Indonesia for one region |
| `python3 app.py --port 8001` | Use another port |
| `python3 -m unittest -v` | Run the 30 tests |

## What's on the page

- **Region filter.** It applies to everything on the page, including the summary. Picking a region shows its branches instead of regions, and the region goes into the URL (`#region=Jawa%20Barat`), so the view can be shared.
- **Key numbers.** Net sales, October vs September, invoices, outlets ordering, and returns.
- **Net sales by region and by brand.** September and October side by side, with the total and the October change. Hover a bar for the exact amount, or open "Show as table".
- **5 weakest outlets.** Each comes with context and notes (see below).
- **Summary for Telegram.** Plain text in English or Bahasa Indonesia, with a copy button.
- **Data quality.** Every fix the app made to the file, with the rows affected.

## How "weakest" is defined

Weakest means the **lowest net sales over the whole period** (1 Sep to 31 Oct 2026), returns included, within the selected region. Outlets are grouped by `outlet_id`, because several different shops share a name. An outlet with no orders in a month counts as 0 for that month.

Each outlet also shows:

- **vs type median.** The outlet's sales against the national median for its outlet type. A warung isn't compared with a grosir.
- **Notes.** A late first order (possibly a new outlet), a drop of 30% or more in October, no orders in October, a possible duplicate outlet record, or returns.

I also ranked outlets by "% of type median". The same five came out at the bottom, so the list doesn't depend on which definition you pick.

## What the data needed

| Problem in the file | Rows | What the app does |
| --- | --- | --- |
| Regions spelled differently (`Jabar`, `JAWA BARAT`, `JABODETABEK`, `JAWA TIMUR`) | 10 | Merges capitalisation variants into the most common spelling, and maps short forms (`Jabar`, `Jateng`, `Jatim`, `Jabotabek`). Result: 6 regions. |
| Extra spaces in outlet names (`Grosir Berkah `) | 4 | Trims and collapses spaces in every text field |
| Exact duplicate lines (INV500201, INV500386, INV500791) | 3 | Drops the repeat (Rp 2,070,900) |
| Blank salesman | 5 | Fills it from another line on the same invoice. All 5 had one. Otherwise it would show "Unassigned". |
| A return (RTR900001, −2 cartons, −Rp 528,000) | 1 | Keeps it in net sales. It isn't counted as an invoice. |
| One name used by different outlets (e.g. Toko Sinar Abadi is OUT1001, OUT1003 and OUT1040) | 8 names | Groups by outlet ID, never by name |
| Same name **and** same branch: OUT1001 and OUT1003, Toko Sinar Abadi, Jakarta Barat | 1 pair | Flags it as a possible duplicate record but doesn't merge them, since only the branch can confirm |

The app also checks that gross = qty × price and net = gross − discount on every line. All 1,888 lines pass. Rows with an unreadable date or number are skipped and listed.

These are rules, not fixes for specific rows, so they also apply to next month's export.

## Assumptions

- Two identical lines on the same invoice are an export duplicate. If QAD can legitimately repeat a line, remove `_drop_duplicates` in `clean.py`.
- "Change" is the last month against the month before.
- An outlet is flagged as possibly new when its first order comes 14 or more days after the file starts.

## Why the summary comes from a template

Every number in the summary comes straight from the same calculations as the charts. That means it can't make up a figure, it works offline, and it needs no API key on your machine. The paragraph is plain text with no Markdown, so it pastes cleanly into Telegram. Amounts are spelled out ("Rp 1.73 bn" / "Rp 1,73 miliar"), because "M" means million in English but miliar in Indonesian.

## Files

```
app.py        web server and command line
clean.py      loads the CSV and applies the cleaning rules
report.py     totals, breakdowns and the weakest outlets
summary.py    the Telegram paragraph (English and Bahasa Indonesia)
static/       the page (HTML, CSS, JavaScript; no libraries)
data/         the sample export
tests/        unit tests, including the numbers above
```

## What I'd do next

- Send the summary on a schedule through a Telegram bot, one message per regional manager.
- Add an optional AI rewrite of the paragraph, rejected automatically if it contains a number that isn't in the report.
- Allow uploading a new export in the browser, and add weekly and per-salesman views.
