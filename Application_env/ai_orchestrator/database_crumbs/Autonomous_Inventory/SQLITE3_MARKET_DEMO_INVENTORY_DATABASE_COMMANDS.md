cd ~/OrderHub-Ordering-Bot/Application_env/qwen_manager/Market_Demo_autonomous_inventory/

# Open the database
sqlite3 market_demo_inventory.db


SQLite version 3.46.1
Enter ".help" for usage hints.
sqlite>


Basic SQLite3 Commands (The Dot Commands)
These commands start with a dot (.) and control SQLite itself:

-- See all available commands
.help

-- List all tables in database
.tables

-- Show schema (structure) of all tables
.schema

-- Show schema of specific table
.schema products

-- Make output prettier (with column names)
.mode column
.headers on

-- Show current settings
.show

-- Exit SQLite
.quit


Table 1: products - Product Master Data


-- Count total products
SELECT COUNT(*) as total_products FROM products;

-- See first 10 products
SELECT product_id, product_name, shelf_life_days, tray_factor 
FROM products 
LIMIT 10;

-- Search for specific product
SELECT * FROM products WHERE product_name LIKE '%MOCK UP%';

-- See all Mock up bread products
SELECT product_id, product_name, shelf_life_days 
FROM products 
WHERE product_name LIKE '%MOCK UP%'
ORDER BY product_name;

-- See product categories
SELECT category, COUNT(*) as product_count 
FROM products 
GROUP BY category;


Table 2: stores - Store Information

-- See all stores
SELECT * FROM stores;

-- Your Market Demo store
SELECT * FROM stores WHERE store_id = '70012004';


Table 3: physical_counts - Your Manual Inventory Counts


-- See all physical count dates
SELECT count_date, COUNT(DISTINCT product_id) as products, SUM(quantity_counted) as total_units
FROM physical_counts
GROUP BY count_date
ORDER BY count_date DESC;

-- See your Nov 3 baseline in detail
SELECT product_id, quantity_counted, count_method
FROM physical_counts
WHERE count_date = '2025-11-03'
ORDER BY quantity_counted DESC;

-- Get product with current count
sqlite> SELECT 
    p.product_id,
    p.product_name,
    pc.quantity_counted,
    pc.count_method
FROM products p
LEFT JOIN physical_counts pc ON p.product_id = pc.product_id 
    AND pc.count_date = '2025-11-03'
WHERE p.product_id = '510020';

-- Update product 510020 to 20 units
sqlite> UPDATE physical_counts 
SET quantity_counted = 20,
    count_method = 'manual_edit'
WHERE product_id = '510020' 
  AND count_date = '2025-11-03' 
  AND store_id = '70012004';

-- Verify the update
sqlite> SELECT product_id, quantity_counted 
FROM physical_counts 
WHERE product_id = '510020' AND count_date = '2025-11-03';

Add a Product (if not in physical_counts yet):

sqlite> INSERT INTO physical_counts 
(product_id, store_id, count_date, quantity_counted, count_method)
VALUES ('510020', '70012004', '2025-11-03', 20, 'manual_edit');

 🔍 Quick Lookup Queries:
    Find Product by ID:
sqlite> SELECT product_id, product_name, tray_factor 
FROM products 
WHERE product_id = '510020';

Find Product by Name (Partial Match):

sqlite> SELECT product_id, product_name 
FROM products 
WHERE product_name LIKE '%WHEAT%';
     
View Top/Bottom Counts:
 
          Top 10 highest counts
sqlite> SELECT p.product_name, pc.quantity_counted
FROM physical_counts pc
JOIN products p ON pc.product_id = p.product_id
WHERE pc.count_date = '2025-11-03'
ORDER BY pc.quantity_counted DESC
LIMIT 10;
         
               Bottom 10 lowest counts

sqlite> SELECT p.product_name, pc.quantity_counted
FROM physical_counts pc
JOIN products p ON pc.product_id = p.product_id
WHERE pc.count_date = '2025-11-03'
ORDER BY pc.quantity_counted ASC
LIMIT 10;






-- See top 10 highest counts from Nov 3
SELECT pc.product_id, p.product_name, pc.quantity_counted
FROM physical_counts pc
LEFT JOIN products p ON pc.product_id = p.product_id
WHERE pc.count_date = '2025-11-03'
ORDER BY pc.quantity_counted DESC
LIMIT 10;

-- Compare Oct 30 vs Nov 3 counts
SELECT 
    COUNT(DISTINCT CASE WHEN count_date = '2025-10-30' THEN product_id END) as oct30_products,
    COUNT(DISTINCT CASE WHEN count_date = '2025-11-03' THEN product_id END) as nov3_products,
    SUM(CASE WHEN count_date = '2025-10-30' THEN quantity_counted ELSE 0 END) as oct30_units,
    SUM(CASE WHEN count_date = '2025-11-03' THEN quantity_counted ELSE 0 END) as nov3_units
FROM physical_counts;



Table 4: product_tokens - Individual Product Units (FIFO Tokens)


-- Count total tokens
SELECT COUNT(*) as total_tokens FROM product_tokens;

-- See token status breakdown
SELECT status, COUNT(*) as count
FROM product_tokens
GROUP BY status;

-- See current in-stock inventory
SELECT product_id, COUNT(*) as units_in_stock
FROM product_tokens
WHERE status = 'in_stock'
GROUP BY product_id
ORDER BY units_in_stock DESC
LIMIT 10;

-- See tokens for specific product
SELECT token_id, arrival_date, expiration_date, status
FROM product_tokens
WHERE product_id = '1001'
ORDER BY arrival_date, token_id
LIMIT 10;

-- See expiring products (next 3 days)
SELECT product_id, expiration_date, COUNT(*) as expiring_units
FROM product_tokens
WHERE status = 'in_stock' 
  AND expiration_date <= date('now', '+3 days')
GROUP BY product_id, expiration_date
ORDER BY expiration_date;

-- Total inventory by status
SELECT 
    COUNT(CASE WHEN status = 'in_stock' THEN 1 END) as in_stock,
    COUNT(CASE WHEN status = 'sold' THEN 1 END) as sold,
    COUNT(CASE WHEN status = 'returned' THEN 1 END) as returned,
    COUNT(CASE WHEN status = 'expired' THEN 1 END) as expired
FROM product_tokens;



Table 5: inventory_transactions - Complete History Log


-- Count all transactions
SELECT COUNT(*) FROM inventory_transactions;

-- See transaction types
SELECT transaction_type, COUNT(*) as count, SUM(quantity) as total_units
FROM inventory_transactions
GROUP BY transaction_type;

-- See recent transactions (last 10)
SELECT transaction_date, transaction_type, product_id, quantity, source
FROM inventory_transactions
ORDER BY transaction_date DESC, created_at DESC
LIMIT 10;

-- See all deliveries
SELECT transaction_date, product_id, quantity, source_reference
FROM inventory_transactions
WHERE transaction_type = 'delivery'
ORDER BY transaction_date DESC;

-- See all returns
SELECT transaction_date, product_id, quantity, notes
FROM inventory_transactions
WHERE transaction_type = 'return'
ORDER BY transaction_date DESC;




Table 6: sales_predictions - Year-Over-Year Sales Forecasts


-- Count predictions
SELECT COUNT(*) FROM sales_predictions;

-- See predictions by product
SELECT product_id, predicted_date, predicted_quantity, confidence
FROM sales_predictions
ORDER BY predicted_date DESC
LIMIT 10;

-- See predictions vs actuals (after sales happen)
SELECT product_id, predicted_date, predicted_quantity, actual_quantity, variance
FROM sales_predictions
WHERE actual_quantity IS NOT NULL
ORDER BY ABS(variance) DESC;



🎯 PRACTICAL EXAMPLES (Copy/Paste These)
Example 1: Full Inventory Report
.mode column
.headers on
.width 15 40 10 15 15
SELECT 
    pt.product_id,
    p.product_name,
    COUNT(*) as current_stock,
    MIN(pt.expiration_date) as earliest_exp,
    MAX(pt.expiration_date) as latest_exp
FROM product_tokens pt
LEFT JOIN products p ON pt.product_id = p.product_id
WHERE pt.status = 'in_stock' AND pt.store_id = '70012004'
GROUP BY pt.product_id
ORDER BY current_stock DESC;

Example 2: Find Specific Product's Complete History
-- Replace '1001' with any product_id you want to investigate
.mode column
.headers on
SELECT 
    'Current Stock' as metric,
    COUNT(*) as value
FROM product_tokens
WHERE product_id = '1001' AND status = 'in_stock'
UNION ALL
SELECT 
    'Sold Units',
    COUNT(*)
FROM product_tokens
WHERE product_id = '1001' AND status = 'sold'
UNION ALL
SELECT 
    'Returned Units',
    COUNT(*)
FROM product_tokens
WHERE product_id = '1001' AND status = 'returned';

Example 3: Sales Analysis
.mode column
.headers on
SELECT 
    DATE(consumed_date) as sale_date,
    COUNT(*) as units_sold
FROM product_tokens
WHERE status = 'sold' AND consumed_date IS NOT NULL
GROUP BY DATE(consumed_date)
ORDER BY sale_date DESC;

💡 USEFUL SQLite3 TIPS
Make Output Pretty:
.mode column          -- Column format
.headers on           -- Show column names
.width 10 30 15       -- Set column widths
.separator " | "      -- Use pipe separator

Export to CSV:
.mode csv
.output inventory_report.csv
SELECT * FROM product_tokens WHERE status = 'in_stock';
.output stdout
.mode column

Save Your Query Results:
.output results.txt
SELECT * FROM products;
.output stdout

Run SQL Script from File:
sqlite3 market_demo_inventory.db < my_queries.sql

🔍 QUICK REFERENCE CHEAT SHEET
-- Always start with these for readable output
.mode column
.headers on
-- Core exploration commands
.tables                          -- List all tables
.schema TABLE_NAME              -- Show table structure
SELECT * FROM TABLE_NAME LIMIT 5;  -- Preview table
-- Count records
SELECT COUNT(*) FROM TABLE_NAME;
-- See unique values
SELECT DISTINCT column_name FROM TABLE_NAME;
-- Filter data
SELECT * FROM TABLE_NAME WHERE condition = 'value';
-- Sort results
SELECT * FROM TABLE_NAME ORDER BY column_name DESC;
-- Join tables
SELECT * FROM table1 
JOIN table2 ON table1.id = table2.id;
-- Exit SQLite
.quit

Try opening your database now and run some of these queries! Start with:

sqlite3 market_demo_inventory.db

Then:

.mode column
.headers on
.tables
SELECT COUNT(*) FROM products;
SELECT COUNT(*) FROM physical_counts WHERE count_date = '2025-11-03';


