# 🤖 Autonomous Inventory System

**Real-time inventory tracking with AI-powered autonomous ordering**

---

## 🎯 Purpose

Transform from **semi-autonomous command system** to **fully autonomous agent** by creating a real-time inventory simulation using actual Market Demo store data.

### The Vision:
```
BEFORE (Semi-Autonomous):
Human → "Order 2 trays of bread" → AI executes

AFTER (Fully Autonomous):
Real-Time Inventory → AI Monitors → AI Decides → AI Orders → NO HUMAN INPUT
```

---

## 📊 How It Works

### **Data Inputs:**
1. **Physical Counts** - Your manual shelf counts (yesterday's baseline)
2. **Delivery Invoices** - Products you deliver to Market Demo
3. **Sales Predictions** - Market Demo year-over-year data (Nov 2024 → Nov 2025)
4. **Returns/Expired Invoices** - Products coming back to you

### **The Math:**
```
Current Inventory = Physical Count (baseline)
                    + Deliveries
                    - Predicted Sales
                    - Returns/Expired
```

### **AI Autonomous Logic:**
```python
if current_stock < reorder_point:
    or expiring_units > 30% of stock:
        calculate_order_quantity()
        place_order_on_hub()  # NO HUMAN COMMAND!
```

---

## 🗄️ Database Schema

### **1. Product Tokens** (Individual Units)
Each bread loaf gets a unique token with ~1.5 week expiration:
```
Token: bread_500103_abc123
  - Arrival: 2025-11-01
  - Expiration: 2025-11-11 (~10 days)
  - Status: in_stock
```

### **2. Inventory Transactions**
All movements tracked:
- Deliveries (+)
- Sales (-)
- Returns (-)
- Expirations (-)
- Physical counts (baseline)

### **3. Sales Predictions**
Year-over-year forecasts from Market Demo

### **4. Physical Counts**
Snapshot baselines for accuracy validation

---

## 🚀 Quick Start

### **Step 1: Initialize Database**
```bash
cd autonomous_inventory
python3 initialize_market_demo.py
```

This creates:
- ✅ Market Demo store entry
- ✅ Sample bread products (500103, 510077, 500109)
- ✅ Empty database ready for your data

### **Step 2: Add Your Physical Count**
```bash
python3 add_physical_count.py
```

Enter your shelf count from yesterday:
```
Sandwich Bread White (500103): 24
Bagels 6pk (510077): 16
English Muffins (500109): 12
```

### **Step 3: Add Sales Predictions**
```bash
python3 add_sales_predictions.py
```

Options:
1. **Manual entry** - Enter dates and quantities
2. **CSV import** - Upload Market Demo data file
3. **Sample data** - Test with example predictions

### **Step 4: View Inventory**
```bash
python3 view_inventory.py
```

See:
- Current stock levels
- Expiring products (next 2 days)
- Recent transactions
- Total inventory count

---

## 📁 File Structure

```
autonomous_inventory/
├── inventory_database.py          # Core database class
├── initialize_market_demo.py           # Setup script
├── add_physical_count.py          # Physical count entry
├── add_sales_predictions.py       # Import YoY predictions
├── view_inventory.py              # Inventory dashboard
├── market_demo_inventory.db            # SQLite database (created on first run)
└── README.md                      # This file
```

---

## 🔧 Database API

### **InventoryDatabase Class**

```python
from inventory_database import InventoryDatabase

db = InventoryDatabase()

# Add products
db.add_product(
    product_id='500103',
    product_name='Sandwich Bread',
    shelf_life_days=10,
    tray_factor=12,
    reorder_point=24,
    reorder_quantity=48
)

# Record physical count
db.insert_physical_count(
    product_id='500103',
    store_id='70012004',
    quantity=24,
    count_date='2025-11-01'
)

# Record delivery
txn_id, tokens = db.record_delivery(
    product_id='500103',
    store_id='70012004',
    quantity=48,
    delivery_date='2025-11-03'
)

# Add sales prediction
db.record_sales_prediction(
    product_id='500103',
    store_id='70012004',
    historical_date='2024-11-02',
    predicted_date='2025-11-02',
    predicted_quantity=8
)

# Apply predicted sales (marks tokens as sold)
sold_count = db.apply_predicted_sales(
    product_id='500103',
    store_id='70012004',
    sale_date='2025-11-02'
)

# Record returns
db.record_returns(
    product_id='500103',
    store_id='70012004',
    quantity=4,
    return_date='2025-11-04',
    reason='expired'
)

# Get current inventory
current_stock = db.calculate_current_inventory(
    product_id='500103',
    store_id='70012004'
)

# Get expiring products
expiring = db.get_expiring_products(
    store_id='70012004',
    days_ahead=2
)

# Get inventory summary
summary = db.get_inventory_summary(store_id='70012004')

db.close()
```

---

## 🤖 Integration with AI Orchestrator

The autonomous agent will use this database to make ordering decisions:

```python
# Daily autonomous loop:
1. Calculate current inventory
2. Check expiring products
3. Apply today's predicted sales
4. If stock < reorder_point:
      Calculate order quantity
      Place order via orderhub.example
5. Generate daily report
```

---

## 📈 Next Steps

1. ✅ **Database built** - Real-time inventory tracking ready
2. ⏳ **AI decision engine** - Build autonomous ordering logic
3. ⏳ **Groq integration** - Connect to existing ordering system
4. ⏳ **Photo counter** - Automate physical counts with computer vision
5. ⏳ **Multi-product expansion** - Scale beyond bread to all Market Demo inventory

---

## 🎯 Success Metrics

Once deployed, the autonomous agent will:

- ✅ **Zero manual orders** - AI places all orders automatically
- ✅ **Minimize waste** - Predictive ordering reduces expirations
- ✅ **Prevent stockouts** - Reorder before running out
- ✅ **Optimize inventory** - Right quantities at right times
- ✅ **Learn patterns** - Improve predictions over time

---

**Built for:** Market Demo autonomous inventory management  
**Status:** Database layer complete, ready for AI integration  
**Date:** November 2025
