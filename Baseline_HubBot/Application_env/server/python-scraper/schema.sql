-- HubBot Order Monitoring System - Database Schema
-- PostgreSQL 16+

-- Tracked stores table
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

-- Store products catalog (per-store product list)
CREATE TABLE IF NOT EXISTS store_products (
    id SERIAL PRIMARY KEY,
    store_id VARCHAR(20) NOT NULL,
    product_code VARCHAR(50) NOT NULL,
    product_name VARCHAR(255),
    first_seen_at TIMESTAMP DEFAULT NOW(),
    last_seen_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(store_id, product_code)
);

-- Store baselines (KEPT FOREVER)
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

-- Baseline products (per-product FO/SO/ADJ in baseline - KEPT FOREVER)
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

-- Store snapshots (hourly monitoring - PRUNED)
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

-- Snapshot products (per-product data in snapshot - PRUNED with snapshot)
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

-- Snapshot diffs (detected changes - PRUNED)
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

-- Indexes for performance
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

-- Grant permissions (optional, adjust as needed)
-- GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO postgres;
-- GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO postgres;
