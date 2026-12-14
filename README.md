# 🍞 Levaintron V4 — Decision Engine

**Decision engine, demand forecasting and ML for autonomous perishable ordering.**

A sanitized, self-contained copy of an autonomous bread-ordering system:
per-product **MLP models** decide daily order quantities, a **FIFO token
inventory** tracks every piece on the shelf, and **Selenium tools** read and
write the supplier's ordering grid. Here the whole thing is wired to a **local
mock ordering hub** and a dedicated **demo Postgres database**.

The code is the production code. Only names were changed: products, stores,
towns, the supplier and its portal are fictional. Model weights, seasonal /
day-of-week / week-of-month multipliers, sales history, token inventory and
the order log are the real data of the production system, re-keyed to the
fictional names.

## Status: a snapshot

This repository is a point-in-time snapshot of a working system. The ordering
tools drive a web portal through its page structure, so they are tied to how
that portal looked when this was published; a redesign there, or updates to
the browser, drivers or libraries, can break them. The mock ordering hub in
this repo is frozen to the same structure, so everything here keeps running
against it. Treat it as a reference and a starting point, not a maintained
product.

## What is in here

| Part | What it does |
|---|---|
| MLP pipeline (`tests/run_pipeline_autonomous.py`) | 17 products, one store: read grid → FIFO inventory → MLP decision → write ADJ → submit → read back → repair anything that did not land |
| Tray balancer (`tests/tray_balancer_daemon.py`) | Rounds a route's loose pieces up to full trays using the grocery stores as filler |
| Biweekly runner (`Application_env/ai_orchestrator/biweekly_v2/`) | Fixed quantities for slow movers on alternating weeks |
| TriWeek manager (`Application_env/ai_orchestrator/triweekly_manager.py`) | Fixed quantities every third week |
| Baseline bot (`Baseline_HubBot/`) | Snapshots the grid into Postgres and reports changes made outside the pipeline — see [Grid monitoring](#grid-monitoring-the-baseline-hubbot) |
| Dashboard (`dashboard/`) | React + Express: tokens, returns, Hormuz burn-rate dials, per-product MLP kill switch, pipeline trigger |
| Mock ordering hub (`demo/mock-ordering-hub/`) | A local stand-in for the supplier's portal: Routes view (one store, all products) and Customers view (one product, every customer on the route) |

## The fictional world

| | |
|---|---|
| Store the MLP orders for | `70012004` — Fictional Market Demo #4 |
| MLP products | `500101`–`500117` ("Mock up White 570G", "Mock up Canada Rye 500G", …) |
| Tray-balanced products | `500201`–`500203` |
| Biweekly roster | `500301`–`500327` |
| Every-third-week products | `500401`–`500403` |
| Route | `7001`, 35 customers (grocery stores, "Burger Joint" restaurants, others) |
| Supplier / portal | "Bread Store Demo" / "the hub" |

## Safety: decoupled from anything real

- **Database**: Python code reads `DEMO_DATABASE_URL`, never `DATABASE_URL`,
  so it cannot inherit another connection string from your shell. The
  dashboard refuses to start on any database not named `levaintron_demo`.
- **Hub**: set `HUB_BASE_URL=http://127.0.0.1:8099/index.html` (the mock hub).
  No session token is needed. The built-in default URL is a placeholder that
  resolves nowhere.
- **Mock hub state** lives in its own database, `mock_hub_v1`.

## Deploy on an always-on server

Once the [Setup](#setup) below works by hand (virtualenv, demo database, mock
hub), the same machine can run everything unattended under systemd.

```bash
# 1. Build the dashboard and install + start the dashboard and pipeline services
bash deploy/deploy.sh

# 2. Fill in the environment file the services read
sudo nano /etc/levaintron/env

# 3. Optional: remote access from your phone over Tailscale
bash deploy/setup-tailscale.sh
#    then open http://<tailscale-ip>:5000/control
```

```
Phone (anywhere) → Tailscale VPN → Server:5000
                                       │
                  ┌────────────────────┤
                  │                    │
            Dashboard (Express)   Pipeline (Python)
            React UI + API        MLP + Selenium
                  │                    │
                  └──── PostgreSQL ────┘
```

| Service | Runs | Installed by `deploy.sh` |
|---|---|---|
| `levaintron-dashboard` | Express server on port 5000 | yes |
| `levaintron-pipeline` | MLP pipeline daemon, 03:00 and 11:00 daily (`PIPELINE_SCHEDULE`) | yes |
| `levaintron-tray-balancer` | Tray balancer, Mon–Sat 10:00 and 11:45 | no — copy the unit yourself |
| `levaintron-biweekly` | Biweekly runner, 02:00 | no — copy the unit yourself |
| `levaintron-triweekly` | TriWeek manager, 01:30 | no — copy the unit yourself |

```bash
# the three optional daemons
sudo cp deploy/levaintron-{tray-balancer,biweekly,triweekly}.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now levaintron-tray-balancer levaintron-biweekly levaintron-triweekly

# status, restart, logs (same pattern for every service)
sudo systemctl status levaintron-pipeline
sudo systemctl restart levaintron-pipeline
sudo journalctl -u levaintron-pipeline -f
```

Before you start the services:

- **Paths and user.** The unit files assume user `demo`, the repo at
  `/home/demo/Levaintron-V4-Decision-Engine` and the virtualenv in
  `levaintron/` inside it. Edit `User=`, `WorkingDirectory=` and `ExecStart=`
  if yours differ.
- **Environment file.** `/etc/levaintron/env` is created from
  `deploy/levaintron.env.example`. Set a real password and make the database
  name `levaintron_demo` in `DEMO_DATABASE_URL`, add the same URL as
  `DATABASE_URL` for the dashboard, and add
  `HUB_BASE_URL=http://127.0.0.1:8099/index.html`.
- **The daemons run in live mode.** They write to whatever `HUB_BASE_URL`
  points at, so keep it on the mock hub, and keep the mock hub running
  (`python demo/mock-ordering-hub/hubctl.py start`).
- **Email reports** are optional: `bash deploy/set_smtp_creds.sh` adds the SMTP
  settings to the environment file without echoing the password.
- `deploy/levaintron-pipeline.timer` and the schedule described in
  `deploy/README.md` are from an older layout; the pipeline service schedules
  itself.

## Setup

```bash
# 1. Python deps
python -m venv levaintron && source levaintron/bin/activate
pip install -r requirements.txt

# 2. Demo database (drops/creates ONLY levaintron_demo), then slide its
#    history forward so it ends this week
./demo_data/setup_demo_db.sh
export DEMO_DATABASE_URL=postgresql://postgres:<password>@127.0.0.1:5432/levaintron_demo
python demo_data/shift_demo_dates.py

# 3. Mock hub: create its database once, seed the grid from the demo history, start it
createdb mock_hub_v1
python demo_data/seed_hub_from_order_history.py
python demo/mock-ordering-hub/hubctl.py start        # http://127.0.0.1:8099
export HUB_BASE_URL=http://127.0.0.1:8099/index.html
```

`setup_demo_db.sh`, the seed script and the hub default to a local Postgres
at `postgres:CHANGE_ME@127.0.0.1:5432`; override with `PG_SUPER_URL`,
`DEMO_DATABASE_URL` and `MOCK_HUB_DB_URL`.

## Run it

```bash
# MLP pipeline — preview decisions, no grid writes
python -m tests.run_pipeline_autonomous --mode dry_run --product 500101 500107

# MLP pipeline — write, submit, verify and repair on the mock hub, all 17 products
python -m tests.run_pipeline_autonomous --mode live

# Switch one product's MLP off (the pipeline then leaves its cells alone)
python -m Application_env.ai_orchestrator.mlp_kill_switch --disable 500113 --reason "ordering by hand"
python -m Application_env.ai_orchestrator.mlp_kill_switch --list

# Check the grid against the last run's decisions without running the MLP
python -m tests.verify_repair_hub --from-db --no-repair

# Route-wide tools (Customers view of the hub)
python -m tests.tray_balancer_daemon --run-now --once --mode dry_run --no-email
python -m Application_env.ai_orchestrator.biweekly_v2.customers_grid_runner --dry-run
python -m Application_env.ai_orchestrator.triweekly_manager --dry-run
```

The tray balancer is a morning tool: like the production one it refuses to
act once the hub's noon order capture has passed for the day.

## Dashboard

```bash
cd dashboard
cp .env.example .env          # DATABASE_URL (demo db), PORT=5001
npm install
npm run dev                   # http://127.0.0.1:5001
```

The dump already contains every table the dashboard needs — do **not** run
`npm run db:push` against the demo database. "Run pipeline" on the Control
page launches the Python pipeline against the demo database and the mock hub.

Guards that keep it off any other instance on the same machine:

- `server/load-env.ts` reads `dashboard/.env` (then `../.env`); its values
  override the shell.
- `server/db.ts` refuses to start unless the database name is
  `levaintron_demo`.
- The pipeline manager launches from this repo and prefers its `levaintron/`
  virtualenv.

## Grid monitoring: the Baseline HubBot

The hub has no change log. An order cell can be edited by the route operator,
the store, the supplier or another automation, and the grid only ever shows
the current number. The Baseline HubBot (`Baseline_HubBot/`) solves that from
the outside: it reads the whole grid on a schedule, stores each read in
PostgreSQL, and compares the newest read against a stored reference. Whatever
differs is a change somebody made.

It was the first component of the project (July 2025) and is the ancestor of
the Selenium hub tools the MLP pipeline uses: the store switcher, the direct
cell reader, the product pagination and the week paginator were worked out
here first.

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

**Two kinds of read, one scraper.** A *baseline* is a reference copy of the
grid, taken once a day (`weekly` on Mondays, `daily` otherwise, `on_demand`
by hand) and never deleted, so baselines accumulate into a permanent
day-by-day record of the grid. A *snapshot* is a monitoring read: it is
compared to the active baseline the moment it is taken, the differences are
written to `snapshot_diffs`, and the snapshot itself is disposable.

**What one read captures.** For each store on the route the scraper switches
store, sets the product pager to its maximum and walks every page, reading
for every product and every date column the standing order (S.O.), the
one-day adjustment (ADJ) and the final order (F.O.), plus the Grand Totals
row. F.O. is read straight from the cell, so it is captured whether the cell
is still white (editable) or already grey (committed and locked by the hub).

**The week paginator: a rolling 15-day window.** The hub shows two calendar
weeks, Sunday to Saturday, so the visible future shrinks from 14 days on
Sunday to 8 on Saturday. The scraper scrapes the default view, advances the
hub's week selector by one, scrapes again, takes only the missing days from
the third week, puts the selector back, and trims the result to exactly 15
daily columns starting today. Every read covers the same forward distance
whatever the day of the week, which is what makes two reads comparable.

**How a change is detected.** The active baseline is today's `daily` one if
it exists, else a recent `on_demand`, else the latest `weekly`. F.O. values
are compared for the Grand Totals and for every product, matched **by date
header, not column position**, so a window that has rolled forward a day
does not produce a wall of false alerts. Each changed cell becomes one
`snapshot_diffs` row (store, product, date, old value, new value, delta), and
the notifier emails every diff once.

**Why the baseline waits for the pipeline.** The MLP pipeline writes to the
same grid. Its daemon drops a marker file when it finishes, and the monitor
takes the day's baseline only once that marker appears. From then on,
anything that differs from the baseline was changed by someone other than
the pipeline.

**Retention.** Baselines and their per-product rows are kept forever.
Snapshots are pruned after 90 days if they found nothing and 180 days if
they found a change; diffs are kept 180 days. Frequent "nothing changed"
reads stay cheap while the long-term record stays complete.

```bash
cd Baseline_HubBot/Application_env/server/python-scraper
export HUB_HASH_TOKEN=demo                               # any value for the mock hub

python baseline_service.py   --mode enable-stores --store-ids 70012004
python baseline_service.py   --hash "$HUB_HASH_TOKEN" --mode baseline --baseline-type on_demand
python monitoring_service.py --hash "$HUB_HASH_TOKEN" --mode monitor
python monitoring_service.py --mode recent-changes --hours 24
```

Schedulers, the full table list, every command and the bot's limits are in
[Baseline_HubBot/README.md](Baseline_HubBot/README.md).

## Known rough edges (inherited from the production code as-is)

- On start the dashboard logs a seeding error for `training_data`, and
  `/api/products`, `/api/products/mlp/enabled` and `/api/returns/summary`
  return 500. The production dashboard does the same; nothing else depends on
  them.
- One old agent script under `database_crumbs/Autonomous_Inventory/` has a
  syntax error and is not used by anything.
- The baseline bot's own snapshot tables ship empty.

## Layout

```
Application_env/ai_orchestrator/   bridge, hub tools, managers, notifier, models/, mlp_engine/
Baseline_HubBot/                   grid snapshot / change-report bot
dashboard/                         React + Express dashboard
demo/mock-ordering-hub/            the mock hub (serve.py, app.js, data.js, hubctl.py)
demo_data/                         demo database dump + setup, date shift and hub seed scripts
deploy/                            systemd units and deploy helpers (see "Deploy on an always-on server")
scripts/, tests/                   training scripts, simulators, runners, daemons, offline tests
```

## License

MIT — see [LICENSE](LICENSE).
