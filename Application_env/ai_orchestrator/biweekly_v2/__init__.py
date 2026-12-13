"""
Biweekly Manager v2 — Customers-grid navigation.

Product-major iteration of the biweekly ordering run: select one product on
HUB's Customers view (route 7001, every store as a row), parse the whole
grid once, write the row-scoped ADJ cells for every store, move to the next
product. Roster, parity, week-offset and token logic are imported from the
v1 `biweekly_manager` module so there is a single source of truth.

Nothing in here modifies v1 files. Entry point:

    python -m Application_env.ai_orchestrator.biweekly_v2.customers_grid_runner --help
"""
