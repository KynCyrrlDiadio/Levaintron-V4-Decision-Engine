# Levaintron

Autonomous bread ordering system for GR Market Demo Demoville (store 70012004 / HUB 70012004). Uses PyTorch MLP models to make daily order decisions (0/5/10 units) per product, submitted to the HUB ordering grid via headless Selenium.

## Architecture

- **Python backend** (`Application_env/`) — MLP inference, inventory management, HUB scraping, orchestration
- **Dashboard** (`dashboard/`) — React 18 + TypeScript + Express.js + Drizzle ORM + PostgreSQL
- **Systemd daemon** (`tests/pipeline_daemon.py`) — long-running process, triggers pipeline at scheduled time daily
- **Pipeline runner** (`tests/run_pipeline_autonomous.py`) — headless pipeline execution: scrape HUB grid, run MLP per product, write ADJ values back

## Key Products

| Product ID | Name | Lead Time |
|---|---|---|
| 500101 | Mock up White 570G | 3 days |
| 500107 | Mock up Canada Rye 500G | 7 days |
| 500102 | Mock up White 510G | 3 days |

Delivery days: Mon, Tue, Thu, Fri (indices 0, 1, 3, 4).

## Core Files

- `Application_env/ai_orchestrator/mlp_inventory_bridge.py` — MLP Inventory Bridge v9.0. Token-based inventory with runtime burn-rate decay, seasonal/DOW multipliers, hyperbolic confidence damper
- `Application_env/ai_orchestrator/custom_selenium_order_hub_tools.py` — Selenium HUB scraper for reading/writing order grid
- `Application_env/ai_orchestrator/mlp_powered_ordering.py` — MLP inference wrapper
- `Application_env/ai_orchestrator/mlp_engine/` — PyTorch MLP model definitions and training
- `Application_env/ai_orchestrator/baseline_scraper.py` — HUB baseline grid scraper
- `Application_env/ai_orchestrator/per_product_scraper.py` — Per-product HUB scraper
- `Application_env/ai_orchestrator/returns_invoice_parser.py` — Returns/invoice processing
- `Application_env/ai_orchestrator/database_crumbs/` — PostgreSQL database layer

## Database

PostgreSQL with `product_tokens` table tracking individual inventory units:
- Each token has `arrival_date`, `expiration_date` (16-day shelf life), `status` (in_stock/sold/returned/expired)
- `sales_log` and `returns_log` tables are ground truth — never modify with estimated data

## Burn-Rate Decay (Runtime Only)

The MLP inventory bridge estimates units sold since last token sync using:
- Base daily sales rate per product with seasonal monthly multipliers and day-of-week multipliers
- Burn window starts from second-most-recent arrival date (to capture inter-delivery sales)
- Hyperbolic confidence damper: `confidence = 1.0 / (1.0 + (hours / 80.0))` prevents runaway estimates over weekends
- **Never baked into the database** — runtime estimation only, to protect sales_log and returns_log integrity

## Pipeline Run Comparison: Mar 20 (old) vs Mar 22 (burn decay active)

Comparison of the last run before burn-rate decay (Mar 20 Fri 3AM daemon) vs first full run with burn decay (Mar 22 Sun 10AM manual).

### 500101 — Mock up White 570G

| | Mar 20 (old) | Mar 22 (new) |
|---|---|---|
| DB tokens | 60 (delivery day, just synced) | 55 (no delivery, Sunday) |
| Burn decay | none | 13 units (3d, 79h, Mar 19→22) |
| Effective inventory | 60 | 42 |
| MLP decisions | All HOLD (stock 59.6→32.4) | 4 ORDERs: 10+5+10+10 = 35 units |
| ADJ writes | 0 | 4 |

Biggest swing. Without burn decay the MLP saw 60 tokens on delivery day and held everything. With burn decay, 13 estimated sales subtracted → effective stock 42 → MLP orders aggressively for the coming week.

### 500107 — Mock up Rye 500G

| | Mar 20 (old) | Mar 22 (new) |
|---|---|---|
| DB tokens | 126 (delivery day, just synced 27) | 126 (no delivery, Sunday) |
| Burn decay | none | 45 units (5d, 127h, Mar 17→22) |
| Effective inventory | 126 | 81 |
| MLP decisions | 2 HOLD + ORDER 27 + ORDER 36 + HOLD + ORDER 18 | HOLD + ORDER 18 + HOLD + ORDER 18 |
| ADJ writes | 3 (81 pcs total) | 2 (36 pcs total) |
| Pipeline locked | 63 pcs | 135 pcs (self-correcting from prior runs) |

Less total volume on Mar 22 because prior burn-decay-informed runs already filled the pipeline with 135 locked pieces. System is self-correcting. Baseline alert caught external change: Mar 27 F.O. reduced 27→18 outside pipeline.

### 500102 — Mock up White 510G

| | Mar 20 (old) | Mar 22 (new) |
|---|---|---|
| DB tokens | 26 (delivery day, just synced 9) | 26 (no delivery, Sunday) |
| Burn decay | none | 10 units (3d, 79h, Mar 19→22) |
| Effective inventory | 26 | 16 |
| MLP decisions | 4x ORDER 5 = 20 pcs | 6 ORDERs: 9+5+9+9+5+5 = 42 pcs |
| ADJ writes | 4 | 6 |

38% effective stock reduction (26→16) caused MLP to double order volume and bump some orders from 5 to 9.

### Totals

| Metric | Mar 20 (old) | Mar 22 (new) |
|---|---|---|
| Total ADJ writes | 7 | 12 |
| Total pieces ordered | 101 | 113 |
| Burn decay active | No | Yes, all 3 products |
| Products with behavior change | — | All 3 |

The hyperbolic damper keeps estimates sane: 127h for Rye gives confidence ~0.39, properly tempering the raw burn estimate. Mock up going from 0 orders to 35 pieces was the most impactful correction — that product was chronically under-ordered because the MLP couldn't see inter-delivery sales.

## Production Environment

- **Beelink compute cluster** — production machine running the daemon
- Daemon: `levaintron-pipeline.service` (systemd), runs at 3AM daily
- Virtual environment: `crumb/` (Python venv)
- Sensitive: `hub_hash.txt` contains HUB credentials — never commit
- Environment config: `/etc/levaintron/env`

## Commands

```bash
# Run pipeline manually (from project root)
source levaintron/bin/activate
python -m tests.run_pipeline_autonomous --mode live --all-products
python -m tests.run_pipeline_autonomous --mode dry_run --product 500101

# Dashboard
cd dashboard && npm run dev      # development
cd dashboard && npm run build    # production build

# Check daemon logs
sudo journalctl -u levaintron-pipeline --since '03:00' --no-pager

# Database
cd dashboard && npm run db:push  # push schema changes
```

## Development Notes

- The `.timer` file in deploy/ references 6AM Mon-Fri but the actual daemon (`pipeline_daemon.py`) runs at 3AM daily — the timer is legacy/unused
- Rye (500107) has a 7-day lead time requiring HUB week extension navigation (week 12 → week 13) on Fri/Sat
- Model checkpoint files (`.pt`) in `models/` are gitignored — too large for git
- `Levaintron-V4-Decision-Engine/` subdirectory is an embedded repo clone — avoid modifying
