-- Migration: Merge products schema between Dashboard and Fedora
-- Run on Fedora levaintron_demo to add dashboard-required columns
-- Safe to run multiple times (IF NOT EXISTS)

-- Add dashboard columns to Fedora products table
ALTER TABLE products ADD COLUMN IF NOT EXISTS sku varchar(30);
ALTER TABLE products ADD COLUMN IF NOT EXISTS store_id varchar(20) DEFAULT '70012004';
ALTER TABLE products ADD COLUMN IF NOT EXISTS delivery_days text DEFAULT 'mon,tue,thu,fri';
ALTER TABLE products ADD COLUMN IF NOT EXISTS lead_time_days integer DEFAULT 3;
ALTER TABLE products ADD COLUMN IF NOT EXISTS return_days text DEFAULT 'tue,fri';
ALTER TABLE products ADD COLUMN IF NOT EXISTS is_active boolean DEFAULT true;
ALTER TABLE products ADD COLUMN IF NOT EXISTS mlp_enabled boolean DEFAULT false;

-- Backfill sku from product_id where null
UPDATE products SET sku = product_id WHERE sku IS NULL;

-- Enable MLP for both white bread and rye bread
UPDATE products SET mlp_enabled = true WHERE product_id = '500101';
UPDATE products SET mlp_enabled = true WHERE product_id = '500107';

-- Set rye bread lead time to 7 days (white stays at default 3)
UPDATE products SET lead_time_days = 7 WHERE product_id = '500107';

-- Set tray factors
UPDATE products SET tray_factor = 10 WHERE product_id = '500101';
UPDATE products SET tray_factor = 9 WHERE product_id = '500107';

-- Verify
SELECT product_id, product_name, sku, tray_factor, lead_time_days, mlp_enabled, is_active
FROM products
WHERE mlp_enabled = true
ORDER BY product_id;
