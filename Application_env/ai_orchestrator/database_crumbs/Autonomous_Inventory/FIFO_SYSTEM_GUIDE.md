# FIFO Inventory & Sales Tracking System
## **1.7 Weeks Shelf Life (12 Days) - Market Demo Autonomous Inventory**

---

## 🎯 **Core Concept**

**Every product unit = 1 token** with:
- **Arrival timestamp** (when counted/delivered)
- **Expiration date** (arrival + 12 days)
- **Status** (in_stock → returned OR sold)

### **The FIFO Magic:**
```
Token survives 12 days WITHOUT being in returns invoice = SOLD to customer! 🎉
```

---

## 📦 **Token Lifecycle**

### **Scenario A: Product Expired at Store (Returns Invoice)**
```
Oct 30: Token generated (arrival_date = Oct 30, expiration = Nov 11)
Nov 1:  Returns invoice shows product expired
        → System finds OLDEST token
        → Marks as status='returned', consumed_date = Nov 1
        → Inventory reduced
```

### **Scenario B: Product Sold to Customer (No Returns)**
```
Oct 30: Token generated (arrival_date = Oct 30, expiration = Nov 11)
Nov 11: Expiration date reached, token still status='in_stock'
        → Daily cleanup runs
        → Marks as status='sold', consumed_date = Nov 11
        → SALES TRACKED! 📈
```

---

## 🛠️ **System Components**

### **1. Token Generation** (`generate_tokens.py`)
```bash
python3 generate_tokens.py
```
**What it does:**
- Reads Oct 30 physical count
- Checks for Oct 31 returns (expired products)
- Adjusts: `Net Inventory = Physical Count - Returns`
- Generates tokens with 12-day expiration
- Each token: `arrival_date → expiration_date (arrival + 12 days)`

**Example:**
```
Physical Count (Oct 30): 37 units bread
Returns (Oct 31): 5 units expired
Net Tokens Generated: 32
Expiration: Nov 11, 2025
```

---

### **2. Returns Processing** (`import_returns_invoice.py`)
```bash
python3 import_returns_invoice.py
```
**What it does:**
- Records expired/damaged products
- Uses **FIFO matching**: Finds OLDEST tokens first
- Marks them: `status='returned'`, `consumed_date = return_date`
- Reduces inventory count

**FIFO Logic:**
```python
# Database automatically selects oldest tokens:
ORDER BY expiration_date ASC, arrival_date ASC
```

**Example:**
```
Nov 1 Returns Invoice: 5 units bread expired
System Action:
1. Find 5 oldest bread tokens
2. Mark status='returned', consumed_date='2025-11-01'
3. Inventory: 37 - 5 = 32 units
```

---

### **3. Daily Sales Cleanup** (`daily_sales_cleanup.py`)
```bash
python3 daily_sales_cleanup.py
```
**What it does:**
- Finds tokens where `expiration_date < today` AND `status='in_stock'`
- These survived without being returned = **SOLD!**
- Marks: `status='sold'`, `consumed_date = expiration_date`
- **This is your sales data!**

**Run Options:**
```bash
# Daily run (automate this with cron)
python3 daily_sales_cleanup.py

# Backfill historical dates
# Select option 3, enter date range
```

**Example Output:**
```
Nov 11: Daily cleanup runs
Finds: 32 bread tokens expired Nov 11, still in_stock
Action: Mark all 32 as 'sold'
Result: 32 units sold (Oct 30 - Nov 11)
```

---

### **4. Delivery Imports** (`import_delivery_invoice.py`)
```bash
python3 import_delivery_invoice.py
```
**What it does:**
- Records new product arrivals
- Generates tokens with fresh 12-day expiration
- Adds to inventory

---

## 📊 **Sales Reporting**

### **Get Sales Data:**
```python
from inventory_database import InventoryDatabase

db = InventoryDatabase(db_path='market_demo_inventory.db')

# Get sales for specific period
sales = db.get_sales_report(
    product_id='500103',
    store_id='70012004',
    start_date='2025-10-30',
    end_date='2025-11-11'
)

print(f"Units sold: {sales['units_sold']}")
# Output: Units sold: 32
```

### **Query Database Directly:**
```sql
-- All sales for a product
SELECT COUNT(*) as units_sold
FROM product_tokens
WHERE product_id = '500103'
  AND status = 'sold'
  AND consumed_date BETWEEN '2025-10-30' AND '2025-11-11'

-- Sales by day
SELECT consumed_date, COUNT(*) as daily_sales
FROM product_tokens
WHERE product_id = '500103' AND status = 'sold'
GROUP BY consumed_date
ORDER BY consumed_date
```

---

## 🔄 **Complete Workflow Example**

### **October 30: Initial Setup**
```bash
# 1. Physical count done: 37 units bread
python3 add_physical_count.py
# Enter: Product 500103, Quantity 37, Date: 2025-10-30

# 2. Import Oct 31 returns (5 expired)
python3 import_returns_invoice.py
# Enter: Product 500103, Quantity 5, Date: 2025-10-31

# 3. Generate tokens (32 net tokens)
python3 generate_tokens.py
# Answer 'y' to process returns
# Result: 32 tokens created (37 - 5)

# 4. Import Oct 30 delivery (new arrivals)
python3 import_delivery_invoice.py
# Enter: Products received on Oct 30
```

### **November 11: Daily Cleanup**
```bash
python3 daily_sales_cleanup.py
# Select option 1 (run for today)
# Result: 32 bread tokens marked as 'sold'
```

### **Sales Analysis**
```bash
python3 view_inventory.py
# Shows inventory status by product

python3 query_inventory.py
# Get detailed sales reports
```

---

## 🗄️ **Database Schema**

### **product_tokens Table:**
```sql
token_id          TEXT PRIMARY KEY
product_id        TEXT
store_id          TEXT
arrival_date      DATE              -- When token was created
expiration_date   DATE              -- arrival_date + 12 days
status            TEXT              -- 'in_stock', 'sold', 'returned'
status_date       DATE              -- When status changed
consumed_date     DATE              -- When sold/returned (NULL if in_stock)
batch_id          TEXT              -- Links tokens from same delivery/count
```

### **Token Status Flow:**
```
in_stock → returned   (via returns invoice FIFO matching)
in_stock → sold       (via daily cleanup after expiration)
```

---

## ⚙️ **Shelf Life Configuration**

**Current: 12 days (1.7 weeks)**

### **Change for All Products:**
```python
# In inventory_database.py
shelf_life_days INTEGER DEFAULT 12  # Modify this value
```

### **Change for Specific Product:**
```python
db.add_product(
    product_id='500103',
    product_name='MOCK UP BREAD',
    shelf_life_days=12  # Custom shelf life
)
```

---

## 🤖 **Autonomous AI Integration (Next Steps)**

The FIFO system provides data for autonomous ordering:

```python
# AI Decision Logic:
1. Check current inventory (tokens with status='in_stock')
2. Get expiring tokens (next 3 days)
3. Get sales predictions (from historical 'sold' tokens)
4. Calculate reorder quantity
5. Place order automatically

Example:
- Current stock: 32 units
- Expiring in 3 days: 10 units
- Predicted sales (next 7 days): 25 units
- Decision: Order 20 units (2 trays) to maintain 25-unit buffer
```

---

## 📋 **Daily Operations Checklist**

### **Every Day:**
1. ✅ Run `python3 daily_sales_cleanup.py` (automate with cron)
2. ✅ Process any new returns invoices
3. ✅ Import delivery invoices (new arrivals)

### **Weekly:**
1. ✅ Review sales reports
2. ✅ Verify inventory counts
3. ✅ Check expiring products

---

## 🎯 **Key Benefits**

1. **Accurate Sales Tracking**: Real sales data from expired tokens
2. **FIFO Compliance**: Oldest products marked first (real-world behavior)
3. **Real-time Inventory**: Always know current stock levels
4. **Historical Data**: Foundation for AI prediction models
5. **Audit Trail**: Every token change tracked with timestamp

---

## 📞 **Quick Reference**

```bash
# Daily routine:
python3 daily_sales_cleanup.py           # Mark sales
python3 import_returns_invoice.py        # If any returns today
python3 import_delivery_invoice.py       # If delivery today
python3 view_inventory.py                # Check status

# Backfill sales (if you missed running cleanup):
python3 daily_sales_cleanup.py
# Select option 3 (backfill)
# Enter date range
```

---

**System is now fully operational with 12-day (1.7 weeks) shelf life tracking!** 🚀
