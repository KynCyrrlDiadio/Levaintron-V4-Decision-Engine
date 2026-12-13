# Seasonal backfill tools

Paper Item Forecast sheets from the store -> `daily_sales_log` -> multiplier tables.
Dumps and filled templates live in `data/seasonal_backfill/<YYYYMMDD>/` (one folder per round).

All tools read `DEMO_DATABASE_URL`; on the dev box export it first (the builder's default
`demo:bread` does not match the dev Postgres). Run from the repo root inside `crumb/`.

Workflow per round:

1. **Snapshot first, always.** The builder recomputes from whatever rows exist and
   silently overwrites good multipliers if a SKU's history is partial on this machine.
   `python -m Application_env.ai_orchestrator.tools.snapshot_multiplier_tables`
2. **Templates.** One per contiguous date range on the sheets.
   `python -m Application_env.ai_orchestrator.tools.make_sales_templates 2026-08-20 2026-08-26`
   New SKU: add `--sku 500501 --name "..."`.
3. **Fill** the CSV. Blank = not on the sheet / projection column. `report_total` = printed total.
   500102 is the "Mock up ItalianStyl Bread Wht, 51" row, not Bakery Style.
4. **Load.** Dry run, then `--commit`.
   `python -m Application_env.ai_orchestrator.tools.load_sales_csv data/seasonal_backfill/<date>/template_....csv --commit`
4b. **Preview before rebuilding** (read-only): what the builder WOULD write vs the stored tables,
   plus year-over-year and forecast-vs-actual for the rows you just entered.
   `python -m Application_env.ai_orchestrator.tools.preview_builder_impact --since <entry date>`
   Note: new rows shift the SKU's overall average, so every month moves a little; only the
   months you entered should move by more than a few hundredths.
5. **Rebuild** per SKU: `python -m Application_env.ai_orchestrator.build_forecast_from_sales --sku 500101`
   Monthly: 14+ days high, 7-13 medium, 1-6 low, 0 -> flat 1.0 'estimated' (no interp).
   WOM: 14+ days data, 1-13 flat, 0 interp from neighbours.
6. **Snapshot again** with `--tag after` and diff against `before_*`; only the months
   you added data for should move. A SKU gone flat everywhere = missing history, restore.
7. **Beelink**: ship the new sales-log rows (dump + INSERT ... DO NOTHING), verify per-SKU
   count+sum both sides, back up its 5 tables, run its own builder per SKU. No daemon restart.

**Rollback.** Any point after step 1 can be undone from the snapshot, for this store only:
`python -m Application_env.ai_orchestrator.tools.restore_snapshot data/seasonal_backfill/<date> --only daily_sales_log --commit`
undoes entered sheets before the builder ran; drop `--only` to also restore the 5 multiplier/forecast
tables after it ran. Dry run without `--commit`. It is a full replace of the store's rows (not a
delete-since), so overwritten existing days are restored too. Refuses if a CSV fails its sha256.
