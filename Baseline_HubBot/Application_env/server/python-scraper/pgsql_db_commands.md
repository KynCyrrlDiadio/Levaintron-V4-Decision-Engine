# order_db 


systemctl status postgresql
  847  pg_isready
  848  psql -U postgres -d levaintron_demo -c "SELECT 1;"
  849  sudo systemctl start postgresql
  850  systemctl status postgresql
  851  pg_isready
psql -U postgres -d levaintron_demo

pgsql query commands for products

sudo -u postgres psql -d levaintron_demo


SELECT count_id, product_id, quantity_counted, count_date, baseline_id, created_at FROM physical_counts WHERE product_id = '510024';
SELECT * FROM physical_counts WHERE product_id = '510024';






# querry product change

SELECT 
  sd.product_code, 
  sd.product_name, 
  sd.column_header,
  sd.field_changed,
  sd.baseline_value, 
  sd.snapshot_value, 
  sd.value_delta
FROM snapshot_diffs sd
WHERE sd.store_id = '70012001' 
  AND sd.diff_type = 'product'
ORDER BY sd.created_at DESC;


# Export database url
export DEMO_DATABASE_URL="postgresql://postgres:CHANGE_ME@localhost:5432/levaintron_demo"

# Qeury Baselines previously generated
SELECT store_id, store_name, baseline_type, total_products, created_at 
FROM store_baselines ORDER BY created_at DESC;

# Query product change

SELECT 
  sd.product_code, 
  sd.product_name, 
  sd.column_header,
  sd.field_changed,
  sd.baseline_value, 
  sd.snapshot_value, 
  sd.value_delta
FROM snapshot_diffs sd
WHERE sd.store_id = '70012001' 
  AND sd.diff_type = 'product'; 


#  View Grand Totals for a specific store's baseline:

-- Get baseline details for GROCERY DEMO EASTFIELD (latest)
SELECT id, store_name, grand_totals_fo, grand_totals_week1, grand_totals_week2, column_headers
FROM store_baselines 
WHERE store_id = '70012001' 
ORDER BY created_at DESC 
LIMIT 1;

#  View all products in that baseline:

-- Get the baseline ID first, then query products
SELECT bp.product_code, bp.product_name, bp.fo_values, bp.week1_total, bp.week2_total
FROM baseline_products bp
JOIN store_baselines sb ON bp.baseline_id = sb.id
WHERE sb.store_id = '70012001'
AND sb.created_at = (SELECT MAX(created_at) FROM store_baselines WHERE store_id = '70012001')
ORDER BY bp.product_name
LIMIT 20;

# Quick product count per store:

SELECT sb.store_name, sb.total_products, sb.grand_totals_week1, sb.grand_totals_week2
FROM store_baselines sb
WHERE sb.created_at IN (
  SELECT MAX(created_at) FROM store_baselines GROUP BY store_id
)
ORDER BY sb.total_products DESC;

# Search for a specific product across all stores:

SELECT sb.store_name, bp.product_name, bp.fo_values
FROM baseline_products bp
JOIN store_baselines sb ON bp.baseline_id = sb.id
WHERE bp.product_name ILIKE '%MOCK UP%'
ORDER BY sb.store_name;

# ============= Query Monitor Recent Snapshots and daily order activities on HUB ===========================

#  Latest snapshots from most recent session

SELECT 
    store_name,
    scraped_at,
    grand_totals_week1,
    grand_totals_week2,
    total_products,
    has_changes,
    change_count,
    compared_to_baseline_type
FROM store_snapshots
ORDER BY scraped_at DESC
LIMIT 30;



# Summary: changes detected today

SELECT 
    store_name,
    COUNT(*) as snapshot_count,
    SUM(change_count) as total_changes
FROM store_snapshots
WHERE scraped_at > now() - interval '24 hours'
GROUP BY store_name
ORDER BY total_changes DESC;


# View actual diffs (product-level changes)


SELECT 
    store_id,
    product_name,
    column_header,
    field_changed,
    baseline_value,
    snapshot_value,
    value_delta,
    detected_at
FROM snapshot_diffs
ORDER BY detected_at DESC
LIMIT 20;



