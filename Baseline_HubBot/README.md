# Baseline HubBot — persistent grid monitoring

A scraper that turns the ordering hub's grid into a database history and
reports every order quantity that changed between two reads.

The hub has no change log. An order cell can be edited by the route operator,
the store, the supplier or another automation, and the grid only ever shows
the current number. HubBot solves that from the outside: it reads the whole
grid on a schedule, stores each read in PostgreSQL, and compares the newest
read against a stored reference. Whatever differs is a change somebody made.

This was the first component of the project (July 2025) and it is the ancestor
of the Selenium hub tools the MLP pipeline uses today
(`Application_env/ai_orchestrator/custom_selenium_order_hub_tools.py`): the
store switcher, the direct cell reader, the product pagination and the week
paginator were all worked out here first.

## The idea in one picture

```
            reference read                         later reads
        (after the MLP pipeline)              (every few hours, all day)
                  │                                      │
                  ▼                                      ▼
   ┌──────────────────────────┐          ┌──────────────────────────┐
   │ BASELINE                 │          │ SNAPSHOT                 │
   │ store_baselines          │          │ store_snapshots          │
   │ baseline_products        │◄─compare─│ snapshot_products        │
   │ kept forever             │          │ pruned after 90/180 days │
   └──────────────────────────┘          └────────────┬─────────────┘
                                                      │ one row per changed cell
                                                      ▼
                                         ┌──────────────────────────┐
                                         │ snapshot_diffs           │
                                         │ store, product, date,    │
                                         │ old value, new value, Δ  │──► email alert
                                         └──────────────────────────┘
```

Two kinds of read, same scraper:

- A **baseline** is a reference copy of the grid. One is taken every day
  (typed `weekly` on Mondays, `daily` otherwise, `on_demand` when run by
  hand). Baselines are never deleted, so they accumulate into a permanent
  day-by-day record of what the grid looked like.
- A **snapshot** is a monitoring read. It is compared to the active baseline
  the moment it is taken, the differences are written to `snapshot_diffs`,
  and the snapshot itself is disposable.

## What one read captures

`product_fo_scraper.py` opens the hub with the session hash and, for each
store on the route:

1. **Switches store** by typing the store ID into the customer box and
   picking the autocomplete option, with up to three attempts.
2. **Sets the product pager to its maximum** (35 rows) and walks every
   product page.
3. **Reads the date headers** from the page, so columns are identified by
   calendar date, not by position.
4. **Reads every product row** in one JavaScript pass over the DOM: product
   name, `UPC - SKU` code, returns percentage, and for every date column the
   three numbers the hub shows:

   | Value | Meaning |
   |---|---|
   | S.O. | standing order, the recurring quantity |
   | ADJ | the adjustment typed for that one day |
   | F.O. | final order, what will actually ship |

   Category subtotal rows and anything without a valid product code are
   skipped. The **Grand Totals** row is read separately.
5. **Reads committed cells too.** F.O. is taken straight from the
   `div.cell.fo` text, which is present whether the cell is still white
   (editable) or already grey (committed and locked by the hub). The helper
   spans the hub overlays on a cell (case count, tray-rounding hint) are
   excluded so they cannot be mistaken for the order quantity.

### The week paginator: a rolling 15-day window

The hub shows two calendar weeks, Sunday to Saturday. That view shrinks as
the week goes on: on Sunday it covers 14 days ahead, by Saturday only 8. Cells
beyond it are already open for ordering but invisible.

With `extend_weeks` on (the default for baselines and monitoring), the scraper
widens the view:

1. Scrape the default view: this week and next week.
2. Find the week selector (told apart from the rows-per-page selector by its
   `N (Current)` text and by not living inside the paginator), open it and
   pick week N+1. Wait until the grid has re-rendered and its headers show
   the new week.
3. Scrape again. The view now shows weeks N+1 and N+2.
4. Take only the missing days from week N+2 (1 on Sunday, up to 7 on
   Saturday) and append them to the first scrape, product by product.
5. Put the week selector back.
6. Drop dates before today and keep exactly **15 daily columns starting
   today**, then recompute the week totals from those days.

Every read therefore covers the same forward distance regardless of the day
of the week, which is what makes two reads comparable.

## How a change is detected

`monitoring_service.py`, per store:

1. Scrape the store (15-day window, all products).
2. Pick the **active baseline**: today's `daily` baseline if there is one,
   otherwise an `on_demand` baseline from the last 7 days, otherwise the
   latest `weekly`.
3. Compare F.O. values for the Grand Totals row and for every product that
   exists in both reads.
4. Compare **by date header, not by column position**. When the two reads
   have identical headers a fast positional compare is used; when they differ
   (the window has rolled forward a day, or a read came from a different week
   view) values are matched on the date string, and dates present in only one
   read are ignored. This is what keeps a midnight rollover from producing a
   wall of false alerts.
5. Write the snapshot, its products and one `snapshot_diffs` row per changed
   cell: store, product, date, baseline value, snapshot value, delta.
6. Stores that failed are retried once after a 10 second pause.

`notifier.py` then emails every diff whose `notified_at` is still empty,
grouped by store, and stamps them so each change is reported once.

### Why the baseline is taken after the pipeline

The MLP pipeline writes to the same grid. If the reference were taken before
it ran, every one of its own orders would show up as a change. So the
pipeline daemon drops a marker file when it finishes
(`/tmp/levaintron_pipeline_complete`), and the monitor takes the day's
baseline only once that marker appears. From then on, anything that differs
from the baseline was changed by someone other than the pipeline.

## Schedulers

Three entry points exist, from three stages of the design. Run one.

| Entry point | Baseline | Monitoring | Pruning |
|---|---|---|---|
| `python-scraper/baseline_orchestrator.py` (what `hubbot.service` starts) | when the pipeline marker appears, once per day | every 6 hours at :25 | 05:00 |
| `tests/grid_monitor_daemon.py` (repo root) | when the pipeline marker appears; marker is kept for retry if the baseline fails | every N hours after the baseline (default 4) | none |
| `python-scraper/orchestrator.py` (original) | fixed 01:00 | every 4 hours at :20 | 03:00 |

Each one only decides *when*; the work is done by running
`baseline_service.py`, `monitoring_service.py`, `notifier.py` and `pruner.py`
as subprocesses, with their output streamed into the log.

## Storage and retention

| Table | Holds | Kept |
|---|---|---|
| `tracked_stores` | which stores are monitored, last scrape / baseline time | permanent |
| `store_products` | per-store product catalog with first and last seen | permanent |
| `store_baselines` | one row per baseline: type, date, hub week, headers, grand totals | **forever** |
| `baseline_products` | per-product F.O. / S.O. / ADJ arrays for a baseline | **forever** |
| `store_snapshots` | one row per monitoring read, which baseline it was compared to, change count | 90 days without changes, 180 days with |
| `snapshot_products` | per-product arrays for a snapshot | deleted with its snapshot |
| `snapshot_diffs` | one row per changed cell | 180 days |

Value arrays are stored as JSONB, aligned with the `column_headers` array on
the parent row. `pruner.py` enforces the retention
(`SNAPSHOT_RETENTION_DAYS`, `EVENT_RETENTION_DAYS`, `DIFF_RETENTION_DAYS`).

The split is the point of the design. Monitoring reads are frequent and
almost always say "nothing changed", so they are disposable. Baselines are
one per store per day and are the long-term record, so they stay.

## Running it

Needs Chrome, a display or Xvfb, and
`pip install selenium psycopg2-binary apscheduler pytz pyvirtualdisplay`.
Chrome is started headful inside a virtual display with the automation flags
masked, because the hub's bot check rejects the headless browser fingerprint.

```bash
cd Baseline_HubBot/Application_env/server/python-scraper
export DEMO_DATABASE_URL=postgresql://postgres:<password>@127.0.0.1:5432/levaintron_demo
export HUB_BASE_URL=http://127.0.0.1:8099/index.html     # the mock hub
export HUB_HASH_TOKEN=demo                               # any value for the mock hub

# choose what to monitor
python baseline_service.py --mode list-stores
python baseline_service.py --mode enable-stores --store-ids 70012004,70012001

# one read to the terminal, nothing stored
python product_fo_scraper.py --hash "$HUB_HASH_TOKEN" --store-id 70012004 --extend-weeks --verbose

# take a reference, then look for changes against it
python baseline_service.py   --hash "$HUB_HASH_TOKEN" --mode baseline --baseline-type on_demand
python monitoring_service.py --hash "$HUB_HASH_TOKEN" --mode monitor
python monitoring_service.py --mode recent-changes --hours 24

# alerts and housekeeping
python notifier.py --mode preview       # print what would be emailed
python notifier.py --mode send          # needs SMTP_* and NOTIFICATION_EMAIL
python pruner.py --dry-run
```

`--txt` on the scraper also writes a human-readable file per store under
`scraped_data/<date>/`, labelling each cell COMMITTED (S.O. + ADJ equals
F.O.), ADJUSTED or UNCOMMITTED.

## Files

```
Application_env/server/python-scraper/
  product_fo_scraper.py     the scraper: store switch, pagination, week paginator, cell extraction, 15-day trim
  baseline_service.py       take and store baselines; enable / disable / list stores
  monitoring_service.py     take a snapshot, compare to the active baseline, store diffs
  notifier.py               email unnotified diffs; scrape-summary emails
  pruner.py                 retention
  baseline_orchestrator.py  marker-driven scheduler (current)
  orchestrator.py           fixed-time scheduler (original)
  qwen_analyzer.py          optional: plain-language summary of a change via a local LLM
  hubbot.service            systemd unit for baseline_orchestrator.py
Application_env/server/*.ts  the first-generation Node/Express service (hub API polling, Puppeteer); not used by the Python path
```

## Limits and rough edges

- **Resolution is one monitoring interval.** A cell changed and changed back
  between two reads is never seen, and a change is timestamped when it was
  detected, not when it was made.
- **Only F.O. is diffed.** S.O. and ADJ are stored with every baseline and
  snapshot but not compared, so a diff says the final order moved, not which
  of the two inputs moved it.
- **Locked state is not stored.** F.O. is read from locked cells, but the
  `status_values` column is never filled; the committed / uncommitted label
  exists only in the `--txt` report, inferred from the numbers.
- **Products are matched by code.** A product that appears or disappears
  between baseline and snapshot produces no diff.
- **One browser per store.** Baselines and monitoring start a fresh Chrome
  for each store, which is slow but isolates failures.
- `schema.sql` predates the tables the code now expects (UUID keys,
  `store_products.returns_pct`). Use the tables from the demo database dump.
- `pruner.py` also reads two first-generation tables
  (`grand_totals_snapshots`, `grand_totals_baselines`) that are not in the
  demo database, so it stops with an error there until they exist.
- `scheduler.py` (cron entry point) imports a function that no longer exists;
  `INSTALL.md` describes the original fixed-time schedule.
- The week paginator is moved relative to wherever it currently sits. If the
  step back fails, the next store starts one week ahead; the 15-day trim
  drops stale dates but the far end of the window comes up short.
