-- ============================================================
-- Levaintron (Levaintron) — Full PostgreSQL Schema
-- Run once on a fresh levaintron_demo to recreate all tables.
-- Safe to re-run: all statements use IF NOT EXISTS.
--
-- Last updated: 2026-04-17
-- Matches production Beelink schema as of this date.
-- ============================================================

-- ============================================================
-- 1. CORE INVENTORY TABLES (Python pipeline)
-- ============================================================

-- Product master data
CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    product_name TEXT NOT NULL,
    category TEXT,
    sku VARCHAR(30),
    store_id VARCHAR(20) DEFAULT '70012004',
    shelf_life_days INTEGER DEFAULT 12,
    reorder_point INTEGER,
    reorder_quantity INTEGER,
    tray_factor INTEGER,
    delivery_days TEXT DEFAULT 'mon,tue,thu,fri',
    lead_time_days INTEGER DEFAULT 3,
    return_days TEXT DEFAULT 'tue,fri',
    is_active BOOLEAN DEFAULT true,
    mlp_enabled BOOLEAN DEFAULT false,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Store information
CREATE TABLE IF NOT EXISTS stores (
    store_id TEXT PRIMARY KEY,
    store_name TEXT NOT NULL,
    store_type TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Individual inventory tokens (FIFO tracking)
CREATE TABLE IF NOT EXISTS product_tokens (
    token_id TEXT PRIMARY KEY,
    product_id TEXT NOT NULL,
    product_name TEXT,
    store_id TEXT NOT NULL DEFAULT '70012004',
    arrival_date DATE NOT NULL,
    expiration_date DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'in_stock',
    status_date DATE NOT NULL,
    consumed_date DATE,
    batch_id TEXT,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT check_status CHECK (status IN ('in_stock', 'sold', 'expired', 'returned', 'cancelled'))
);

CREATE INDEX IF NOT EXISTS idx_product_tokens_status
    ON product_tokens(product_id, store_id, status);
CREATE INDEX IF NOT EXISTS idx_product_tokens_expiration
    ON product_tokens(expiration_date, status);
CREATE INDEX IF NOT EXISTS idx_product_tokens_fifo
    ON product_tokens(product_id, store_id, arrival_date, token_id);
CREATE INDEX IF NOT EXISTS idx_product_tokens_arrival
    ON product_tokens(arrival_date, store_id);

-- Inventory transactions (all movements)
CREATE TABLE IF NOT EXISTS inventory_transactions (
    transaction_id TEXT PRIMARY KEY,
    product_id TEXT NOT NULL,
    store_id TEXT NOT NULL,
    transaction_type TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    transaction_date DATE NOT NULL,
    source TEXT NOT NULL,
    source_reference TEXT,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT check_transaction_type CHECK (
        transaction_type IN ('delivery', 'sale', 'return', 'expired', 'physical_count', 'adjustment')
    )
);

CREATE INDEX IF NOT EXISTS idx_transactions_date
    ON inventory_transactions(product_id, store_id, transaction_date);

-- Physical counts (snapshot baselines)
CREATE TABLE IF NOT EXISTS physical_counts (
    count_id TEXT PRIMARY KEY,
    product_id TEXT NOT NULL,
    store_id TEXT NOT NULL,
    count_date DATE NOT NULL,
    quantity_counted INTEGER NOT NULL,
    calculated_quantity INTEGER,
    variance INTEGER,
    count_method TEXT,
    photo_path TEXT,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT check_count_method CHECK (
        count_method IN ('manual', 'photo_ai', 'photo_manual', 'system')
    )
);

-- Sales predictions (year-over-year)
CREATE TABLE IF NOT EXISTS sales_predictions (
    prediction_id TEXT PRIMARY KEY,
    product_id TEXT NOT NULL,
    store_id TEXT NOT NULL,
    historical_date DATE NOT NULL,
    predicted_date DATE NOT NULL,
    predicted_quantity INTEGER NOT NULL,
    confidence REAL DEFAULT 1.0,
    actual_quantity INTEGER,
    variance INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(product_id, store_id, predicted_date)
);

-- ============================================================
-- 2. TOKEN SALES & RETURNS LOGS (Python pipeline — ground truth)
-- ============================================================

CREATE TABLE IF NOT EXISTS token_sales_log (
    id SERIAL PRIMARY KEY,
    product_id VARCHAR(20) NOT NULL,
    store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
    sale_date DATE NOT NULL,
    units_sold INTEGER NOT NULL,
    batch_id VARCHAR(50),
    arrival_date DATE,
    expiration_date DATE,
    days_on_shelf INTEGER,
    source VARCHAR(20) NOT NULL DEFAULT 'shelf_life',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS token_returns_log (
    id SERIAL PRIMARY KEY,
    product_id VARCHAR(20) NOT NULL,
    store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
    return_date DATE NOT NULL,
    units_returned INTEGER NOT NULL,
    invoice_id VARCHAR(50),
    batch_id VARCHAR(50),
    arrival_date DATE,
    expiration_date DATE,
    days_on_shelf INTEGER,
    reason TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS returns_invoices (
    id SERIAL PRIMARY KEY,
    invoice_id VARCHAR(50) NOT NULL UNIQUE,
    store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
    invoice_date DATE NOT NULL,
    product_id VARCHAR(20) NOT NULL,
    units_returned INTEGER NOT NULL,
    reason TEXT,
    processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    tokens_updated INTEGER DEFAULT 0
);

-- ============================================================
-- 3. MLP ORDER LOG (Python pipeline)
-- ============================================================

CREATE TABLE IF NOT EXISTS mlp_order_log (
    id SERIAL PRIMARY KEY,
    created_at TIMESTAMP DEFAULT NOW(),
    product_id VARCHAR(50),
    store_id VARCHAR(50),
    delivery_date VARCHAR(20),
    current_stock INTEGER,
    projected_stock REAL,
    expected_sales REAL,
    actual_sales_rate REAL,
    monthly_multiplier REAL,
    pipeline_incoming INTEGER,
    returns_rate REAL,
    day_of_week INTEGER,
    is_holiday BOOLEAN DEFAULT FALSE,
    mlp_decision INTEGER,
    mlp_confidence REAL,
    mlp_method VARCHAR(50),
    standing_order INTEGER DEFAULT 0,
    adj_value INTEGER DEFAULT 0,
    total_units INTEGER DEFAULT 0,
    tray_factor INTEGER,
    features TEXT,
    was_overridden BOOLEAN DEFAULT FALSE,
    override_reason TEXT,
    hub_action VARCHAR(20),
    hub_write_success BOOLEAN,
    verified BOOLEAN,
    dow VARCHAR(5),
    column_index INTEGER,
    reasoning TEXT
);

-- ============================================================
-- 4. SEASONAL / MULTIPLIER TABLES (build_forecast_from_sales.py)
-- ============================================================

CREATE TABLE IF NOT EXISTS seasonal_pattern (
    id SERIAL PRIMARY KEY,
    sku VARCHAR(30) NOT NULL,
    store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
    month INTEGER NOT NULL,
    day_of_week VARCHAR(10) NOT NULL,
    base_avg REAL,
    monthly_multiplier REAL NOT NULL DEFAULT 1.0,
    dow_multiplier REAL NOT NULL DEFAULT 1.0,
    expected_daily REAL NOT NULL,
    confidence VARCHAR(20) DEFAULT 'medium',
    data_points INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(sku, store_id, month, day_of_week)
);

CREATE TABLE IF NOT EXISTS product_monthly_multipliers (
    id SERIAL PRIMARY KEY,
    sku VARCHAR(30) NOT NULL,
    store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
    month INTEGER NOT NULL,
    multiplier REAL NOT NULL DEFAULT 1.0,
    confidence VARCHAR(20) DEFAULT 'medium',
    source VARCHAR(20) DEFAULT 'data',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(sku, store_id, month)
);

CREATE TABLE IF NOT EXISTS product_dow_multipliers (
    id SERIAL PRIMARY KEY,
    sku VARCHAR(30) NOT NULL,
    store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
    day_of_week INTEGER NOT NULL,
    multiplier REAL NOT NULL DEFAULT 1.0,
    confidence VARCHAR(20) DEFAULT 'medium',
    source VARCHAR(20) DEFAULT 'data',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(sku, store_id, day_of_week)
);

CREATE TABLE IF NOT EXISTS product_wom_multipliers (
    id SERIAL PRIMARY KEY,
    sku VARCHAR(30) NOT NULL,
    store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
    month INTEGER NOT NULL,
    week INTEGER NOT NULL,
    multiplier REAL NOT NULL DEFAULT 1.0,
    source VARCHAR(20) DEFAULT 'data',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(sku, store_id, month, week)
);

CREATE TABLE IF NOT EXISTS daily_forecast (
    id SERIAL PRIMARY KEY,
    sku VARCHAR(30) NOT NULL,
    store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
    forecast_date DATE NOT NULL,
    day_of_week VARCHAR(10) NOT NULL,
    month INTEGER NOT NULL,
    expected_sales REAL NOT NULL,
    monthly_multiplier REAL NOT NULL DEFAULT 1.0,
    dow_multiplier REAL NOT NULL DEFAULT 1.0,
    confidence VARCHAR(20) DEFAULT 'medium',
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(sku, store_id, forecast_date)
);

CREATE TABLE IF NOT EXISTS daily_sales_log (
    id SERIAL PRIMARY KEY,
    store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
    sku VARCHAR(30) NOT NULL,
    product_name VARCHAR(200) NOT NULL,
    sale_date DATE NOT NULL,
    day_of_week VARCHAR(10) NOT NULL,
    pieces_sold INTEGER NOT NULL DEFAULT 0,
    month INTEGER NOT NULL,
    year INTEGER NOT NULL,
    notes TEXT,
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(store_id, sku, sale_date)
);

-- ============================================================
-- 5. HUB SCRAPER TABLES (baseline_scraper, per_product_scraper, hub_store_scraper)
-- ============================================================

CREATE TABLE IF NOT EXISTS hub_grid_snapshots (
    id SERIAL PRIMARY KEY,
    run_id VARCHAR(50) NOT NULL,
    product_id VARCHAR(20) NOT NULL,
    store_id VARCHAR(20) NOT NULL,
    snap_date DATE NOT NULL,
    delivery_date DATE NOT NULL,
    cell_type VARCHAR(20) NOT NULL,
    fo_value INTEGER NOT NULL DEFAULT 0,
    so_value INTEGER NOT NULL DEFAULT 0,
    adj_value INTEGER NOT NULL DEFAULT 0,
    cell_status VARCHAR(20) NOT NULL DEFAULT 'unknown',
    column_index INTEGER,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ogs_product_store_date
    ON hub_grid_snapshots(product_id, store_id, snap_date);
CREATE INDEX IF NOT EXISTS idx_ogs_run_id
    ON hub_grid_snapshots(run_id);

CREATE TABLE IF NOT EXISTS mlp_order_baseline (
    id SERIAL PRIMARY KEY,
    run_id VARCHAR(50) NOT NULL,
    product_id VARCHAR(20) NOT NULL,
    store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
    scrape_date DATE NOT NULL,
    delivery_date VARCHAR(20) NOT NULL,
    column_index INTEGER,
    fo_value INTEGER NOT NULL DEFAULT 0,
    so_value INTEGER NOT NULL DEFAULT 0,
    adj_value INTEGER NOT NULL DEFAULT 0,
    cell_status VARCHAR(20) NOT NULL DEFAULT 'unknown',
    is_week_total BOOLEAN NOT NULL DEFAULT FALSE,
    week_view INTEGER,
    mlp_wrote_adj INTEGER,
    verified BOOLEAN,
    verified_at TIMESTAMP,
    verification_note TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS hub_store_snapshots (
    id SERIAL PRIMARY KEY,
    snap_id VARCHAR(50) NOT NULL,
    snap_date DATE NOT NULL,
    hub_week INTEGER,
    store_id VARCHAR(20) NOT NULL,
    product_code VARCHAR(30) NOT NULL,
    product_name VARCHAR(200),
    delivery_date DATE NOT NULL,
    fo_value INTEGER NOT NULL DEFAULT 0,
    so_value INTEGER NOT NULL DEFAULT 0,
    adj_value INTEGER NOT NULL DEFAULT 0,
    cell_status VARCHAR(20) NOT NULL DEFAULT 'unknown',
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_oss_snap_id
    ON hub_store_snapshots(snap_id);
CREATE INDEX IF NOT EXISTS idx_oss_store_date
    ON hub_store_snapshots(store_id, snap_date);

-- ============================================================
-- 6. HUBBOT MONITORING TABLES (Baseline_HubBot schema)
-- ============================================================

CREATE TABLE IF NOT EXISTS tracked_stores (
    store_id VARCHAR(20) PRIMARY KEY,
    store_name VARCHAR(255) NOT NULL,
    route_id VARCHAR(20) DEFAULT '7001',
    monitoring_interval_minutes INTEGER DEFAULT 60,
    is_enabled BOOLEAN DEFAULT false,
    last_scraped_at TIMESTAMP,
    last_baseline_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS store_products (
    id SERIAL PRIMARY KEY,
    store_id VARCHAR(20) NOT NULL,
    product_code VARCHAR(50) NOT NULL,
    product_name VARCHAR(255),
    first_seen_at TIMESTAMP DEFAULT NOW(),
    last_seen_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(store_id, product_code)
);

CREATE TABLE IF NOT EXISTS store_baselines (
    id SERIAL PRIMARY KEY,
    store_id VARCHAR(20) NOT NULL,
    store_name VARCHAR(255),
    route_id VARCHAR(20) DEFAULT '7001',
    baseline_type VARCHAR(20) NOT NULL CHECK (baseline_type IN ('weekly', 'daily', 'on_demand')),
    baseline_date DATE NOT NULL,
    hub_week_number INTEGER,
    column_headers JSONB,
    grand_totals_fo JSONB,
    grand_totals_week1 INTEGER DEFAULT 0,
    grand_totals_week2 INTEGER DEFAULT 0,
    total_products INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS baseline_products (
    id SERIAL PRIMARY KEY,
    baseline_id INTEGER NOT NULL REFERENCES store_baselines(id) ON DELETE CASCADE,
    store_id VARCHAR(20) NOT NULL,
    product_code VARCHAR(50) NOT NULL,
    product_name VARCHAR(255),
    fo_values JSONB,
    so_values JSONB,
    adj_values JSONB,
    status_values JSONB,
    returns_pct NUMERIC(5,2),
    week1_total INTEGER DEFAULT 0,
    week2_total INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS store_snapshots (
    id SERIAL PRIMARY KEY,
    store_id VARCHAR(20) NOT NULL,
    store_name VARCHAR(255),
    route_id VARCHAR(20) DEFAULT '7001',
    hub_week_number INTEGER,
    column_headers JSONB,
    grand_totals_fo JSONB,
    grand_totals_week1 INTEGER DEFAULT 0,
    grand_totals_week2 INTEGER DEFAULT 0,
    total_products INTEGER DEFAULT 0,
    compared_to_baseline_id INTEGER REFERENCES store_baselines(id),
    compared_to_baseline_type VARCHAR(20),
    has_changes BOOLEAN DEFAULT false,
    change_count INTEGER DEFAULT 0,
    change_summary TEXT,
    scraped_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS snapshot_products (
    id SERIAL PRIMARY KEY,
    snapshot_id INTEGER NOT NULL REFERENCES store_snapshots(id) ON DELETE CASCADE,
    store_id VARCHAR(20) NOT NULL,
    product_code VARCHAR(50) NOT NULL,
    product_name VARCHAR(255),
    fo_values JSONB,
    so_values JSONB,
    adj_values JSONB,
    status_values JSONB,
    returns_pct NUMERIC(5,2),
    week1_total INTEGER DEFAULT 0,
    week2_total INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS snapshot_diffs (
    id SERIAL PRIMARY KEY,
    snapshot_id INTEGER NOT NULL REFERENCES store_snapshots(id) ON DELETE CASCADE,
    baseline_id INTEGER REFERENCES store_baselines(id),
    store_id VARCHAR(20) NOT NULL,
    diff_type VARCHAR(20) NOT NULL CHECK (diff_type IN ('grand_totals', 'product')),
    product_code VARCHAR(50),
    product_name VARCHAR(255),
    column_index INTEGER,
    column_header VARCHAR(50),
    field_changed VARCHAR(20) DEFAULT 'fo',
    baseline_value INTEGER DEFAULT 0,
    snapshot_value INTEGER DEFAULT 0,
    value_delta INTEGER DEFAULT 0,
    detected_at TIMESTAMP DEFAULT NOW(),
    notified_at TIMESTAMP
);

-- HubBot indexes
CREATE INDEX IF NOT EXISTS idx_tracked_stores_enabled ON tracked_stores(is_enabled);
CREATE INDEX IF NOT EXISTS idx_store_baselines_store_date ON store_baselines(store_id, baseline_date DESC);
CREATE INDEX IF NOT EXISTS idx_store_baselines_store_created ON store_baselines(store_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_store_baselines_type ON store_baselines(baseline_type);
CREATE INDEX IF NOT EXISTS idx_baseline_products_baseline ON baseline_products(baseline_id);
CREATE INDEX IF NOT EXISTS idx_baseline_products_store ON baseline_products(store_id);
CREATE INDEX IF NOT EXISTS idx_store_snapshots_store ON store_snapshots(store_id);
CREATE INDEX IF NOT EXISTS idx_store_snapshots_scraped ON store_snapshots(scraped_at DESC);
CREATE INDEX IF NOT EXISTS idx_store_snapshots_changes ON store_snapshots(has_changes);
CREATE INDEX IF NOT EXISTS idx_snapshot_products_snapshot ON snapshot_products(snapshot_id);
CREATE INDEX IF NOT EXISTS idx_snapshot_diffs_snapshot ON snapshot_diffs(snapshot_id);
CREATE INDEX IF NOT EXISTS idx_snapshot_diffs_store ON snapshot_diffs(store_id);
CREATE INDEX IF NOT EXISTS idx_snapshot_diffs_detected ON snapshot_diffs(detected_at DESC);
CREATE INDEX IF NOT EXISTS idx_snapshot_diffs_notified ON snapshot_diffs(notified_at) WHERE notified_at IS NULL;

-- ============================================================
-- 7. LEGACY MIGRATION TABLES (order history from SQLite era)
-- ============================================================

CREATE TABLE IF NOT EXISTS order_snapshots (
    id SERIAL PRIMARY KEY,
    timestamp VARCHAR(255) NOT NULL,
    data TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS order_changes (
    id SERIAL PRIMARY KEY,
    timestamp VARCHAR(255) NOT NULL,
    product_name VARCHAR(500) NOT NULL,
    day_column VARCHAR(100) NOT NULL,
    old_value VARCHAR(100),
    new_value VARCHAR(100) NOT NULL,
    change_type VARCHAR(50) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_snapshots_timestamp ON order_snapshots(timestamp);
CREATE INDEX IF NOT EXISTS idx_changes_timestamp ON order_changes(timestamp);

-- ============================================================
-- 8. DASHBOARD-MANAGED TABLES (Drizzle ORM — schema.ts)
--    These are normally created by `npm run db:push` but
--    included here for completeness.
-- ============================================================

CREATE TABLE IF NOT EXISTS seasonal_sales_data (
    id SERIAL PRIMARY KEY,
    store_id VARCHAR(20) NOT NULL DEFAULT '70012004',
    supplier VARCHAR(100) DEFAULT 'Bread Store Demo',
    category VARCHAR(100) NOT NULL,
    sku VARCHAR(30) NOT NULL,
    product_name VARCHAR(200) NOT NULL,
    pack_size INTEGER,
    forecast_period VARCHAR(50),
    on_hand INTEGER DEFAULT 0,
    production INTEGER DEFAULT 0,
    thu_sales INTEGER DEFAULT 0,
    fri_sales INTEGER DEFAULT 0,
    sat_sales INTEGER DEFAULT 0,
    sun_sales INTEGER DEFAULT 0,
    mon_sales INTEGER DEFAULT 0,
    tue_sales INTEGER DEFAULT 0,
    wed_sales INTEGER DEFAULT 0,
    weekly_total INTEGER DEFAULT 0,
    peak_day VARCHAR(10),
    notes TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS hormuz_config (
    id SERIAL PRIMARY KEY,
    product_id VARCHAR(20) NOT NULL UNIQUE,
    multiplier REAL NOT NULL DEFAULT 1.0,
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS training_data (
    id VARCHAR PRIMARY KEY DEFAULT gen_random_uuid(),
    current_inventory INTEGER NOT NULL,
    day_of_week INTEGER NOT NULL,
    expected_sales REAL NOT NULL,
    actual_sales_rate REAL NOT NULL,
    monthly_multiplier REAL NOT NULL DEFAULT 1.0,
    is_holiday BOOLEAN NOT NULL DEFAULT false,
    pipeline_incoming INTEGER NOT NULL DEFAULT 0,
    returns_rate REAL NOT NULL DEFAULT 0,
    decision INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS predictions (
    id VARCHAR PRIMARY KEY DEFAULT gen_random_uuid(),
    input_features JSONB NOT NULL,
    predicted_decision INTEGER NOT NULL,
    confidence REAL NOT NULL,
    model_version TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS orders (
    id VARCHAR PRIMARY KEY DEFAULT gen_random_uuid(),
    quantity INTEGER NOT NULL,
    prediction_id VARCHAR REFERENCES predictions(id),
    status TEXT NOT NULL DEFAULT 'pending',
    notes TEXT,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS training_runs (
    id VARCHAR PRIMARY KEY DEFAULT gen_random_uuid(),
    model_version TEXT NOT NULL,
    epochs INTEGER NOT NULL,
    batch_size INTEGER NOT NULL,
    learning_rate REAL NOT NULL,
    train_loss REAL,
    val_loss REAL,
    accuracy REAL,
    samples_used INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    started_at TIMESTAMP DEFAULT NOW(),
    completed_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS system_logs (
    id VARCHAR PRIMARY KEY DEFAULT gen_random_uuid(),
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    metadata JSONB,
    created_at TIMESTAMP DEFAULT NOW()
);

-- ============================================================
-- DONE. All tables created with production constraints and indexes.
-- To verify: \dt to list tables, \d product_tokens to inspect.
-- ============================================================
