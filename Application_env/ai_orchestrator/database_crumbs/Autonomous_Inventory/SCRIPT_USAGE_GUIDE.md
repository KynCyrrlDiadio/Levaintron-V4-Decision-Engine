# 📚 Market Demo Inventory Scripts - Usage Guide

## Overview
This guide explains when to use each inventory management script and how they work together.

---

## 📁 Configuration File

### `config.py` - Centralized Settings
**Purpose:** Single source of truth for all shared constants

**What it stores:**
- `CURRENT_BASELINE_DATE` - Latest physical count date (update when you do new count)
- `STORE_ID` - Market Demo store number
- `SHELF_LIFE_DAYS` - Product expiration period
- `DEFAULT_DAYS_BACK` - Default age of products at baseline
- `DB_PATH` - Database file path

**When to update:**
- After completing a new physical count (update `CURRENT_BASELINE_DATE`)
- If shelf life changes (update `SHELF_LIFE_DAYS`)

**How to use:**
```python
from config import CURRENT_BASELINE_DATE, STORE_ID, SHELF_LIFE_DAYS
```

---

## 🔄 Complete Reset Tools

### `reset_inventory_workflow.py` - The Nuclear Option
**Purpose:** Complete fresh start - wipe everything and start over

**When to use:**
- ✅ Starting completely fresh baseline
- ✅ Major inventory count (monthly/quarterly)
- ✅ Want to enter ALL products from scratch
- ✅ Database has errors and needs clean slate

**What it does:**
1. ✅ Backs up database
2. ✅ Wipes ALL transactional data (tokens, transactions, old counts)
3. ✅ Preserves product master data (156 products)
4. ✅ Interactive entry for ALL products
5. ✅ Generates tokens automatically

**How to use:**
```bash
python3 reset_inventory_workflow.py
```

**Example scenario:**
> "It's November 3rd, I'm doing my monthly physical count. I want to enter all 54 products fresh and start tracking from today."

**Don't use if:**
- ❌ You just want to add a few missing products
- ❌ You want to update counts for specific items
- ❌ You already have a good baseline

---

## 🔧 Incremental Update Tools

### `add_physical_count.py` - The Surgical Option
**Purpose:** Add or update counts for specific products WITHOUT wiping database

**When to use:**
- ✅ Forgot to count some products during baseline
- ✅ Want to add missing products to existing baseline
- ✅ Update counts for specific items
- ✅ Incremental additions without full reset

**What it does:**
1. ✅ Shows products missing from current baseline
2. ✅ Lets you add counts for those products
3. ✅ Preserves ALL existing data
4. ✅ No token generation (run generate_tokens.py after)

**How to use:**
```bash
python3 add_physical_count.py
```

**Example scenario:**
> "I did my Nov 3 count but forgot 5 products. I want to add those without re-entering all 54 products."

**Don't use if:**
- ❌ You want a completely fresh start (use reset_inventory_workflow.py)
- ❌ You want to change existing counts (manually update database or use reset)

---

## 🎫 Token Generation Tools

### `generate_tokens.py` - Create FIFO Tokens
**Purpose:** Generate individual product tokens from physical count data

**When to use:**
- ✅ After using `add_physical_count.py` (it doesn't generate tokens)
- ✅ After manually adding counts to database
- ✅ When tokens are missing or incorrect
- ✅ Want to regenerate tokens with different shelf life

**What it does:**
1. ✅ Reads physical count data from database
2. ✅ Creates 1 token per unit (FIFO tracking)
3. ✅ Sets arrival/expiration dates
4. ✅ Uses config.py defaults (smart!)

**How to use:**
```bash
python3 generate_tokens.py
# Press Enter to use defaults from config.py
# Or specify custom baseline date
```

**Example scenario:**
> "I used add_physical_count.py to add missing products. Now I need to generate tokens for those new counts."

**Don't use if:**
- ❌ Already used reset_inventory_workflow.py (it generates tokens automatically)

---

## 🔍 Query & Verification Tools

### `view_inventory.py` - See Current Stock
**Purpose:** View current inventory levels by product

**When to use:**
- ✅ Quick check of stock levels
- ✅ Verify token generation worked
- ✅ See what's in stock

**How to use:**
```bash
python3 view_inventory.py
```

---

### `query_inventory.py` - Advanced Queries
**Purpose:** Run custom queries on inventory database

**When to use:**
- ✅ Need specific data analysis
- ✅ Custom reports
- ✅ Debugging

**How to use:**
```bash
python3 query_inventory.py
```

---

## 📊 Decision Tree: Which Script Should I Use?

```
Do you want to start completely fresh?
├─ YES → reset_inventory_workflow.py
│   └─ Wipes everything, enter all products, generates tokens automatically
│
└─ NO → Do you have physical count data already?
    ├─ YES → Do you need to add missing products?
    │   ├─ YES → add_physical_count.py
    │   │   └─ Then run: generate_tokens.py
    │   │
    │   └─ NO → Do you have tokens generated?
    │       ├─ YES → You're all set! Use view_inventory.py to check
    │       └─ NO → generate_tokens.py
    │
    └─ NO → reset_inventory_workflow.py
        └─ Start fresh with new physical count
```

---

## 💡 Common Workflows

### Workflow 1: Monthly Physical Count (Complete Reset)
```bash
# Step 1: Complete reset and new baseline
python3 reset_inventory_workflow.py
# Enter all product counts interactively
# Tokens generated automatically ✅

# Step 2: Verify
python3 view_inventory.py
```

### Workflow 2: Adding Missing Products to Existing Baseline
```bash
# Step 1: Add missing products (doesn't touch existing data)
python3 add_physical_count.py
# Enter counts for missing products only

# Step 2: Generate tokens for new products
python3 generate_tokens.py
# Press Enter to use config.py defaults

# Step 3: Verify
python3 view_inventory.py
```

### Workflow 3: Regenerate Tokens (Wrong Shelf Life)
```bash
# Step 1: Update config.py
# Edit SHELF_LIFE_DAYS to correct value

# Step 2: Clear old tokens
sqlite3 market_demo_inventory.db "DELETE FROM product_tokens"

# Step 3: Regenerate with correct shelf life
python3 generate_tokens.py
# Uses updated config.py automatically

# Step 4: Verify
python3 view_inventory.py
```

---

## 🎯 Quick Reference

| Script | Wipes Data? | Generates Tokens? | When to Use |
|--------|------------|-------------------|-------------|
| `reset_inventory_workflow.py` | ✅ Yes | ✅ Yes | Fresh start, monthly count |
| `add_physical_count.py` | ❌ No | ❌ No | Add missing products |
| `generate_tokens.py` | ❌ No | ✅ Yes | After add_physical_count.py |
| `view_inventory.py` | ❌ No | ❌ No | Check current stock |
| `query_inventory.py` | ❌ No | ❌ No | Custom queries |

---

## ⚙️ Configuration Updates

### When You Do a New Physical Count

1. **Update config.py:**
```python
CURRENT_BASELINE_DATE = '2025-11-03'  # Change to new date
BASELINE_DESCRIPTION = 'Nov 3, 2025 physical count (53 products, 516 units)'
```

2. **All scripts automatically use new baseline:**
- `generate_tokens.py` → Uses new baseline date by default
- `add_physical_count.py` → Knows which products are missing
- `reset_inventory_workflow.py` → Suggests new baseline date

3. **One place to update = No hardcoded dates everywhere!** 🎉

---

## 🚨 Important Notes

### ✅ DO:
- Update `config.py` after each major physical count
- Use `reset_inventory_workflow.py` for complete resets
- Use `add_physical_count.py` for incremental additions
- Run `generate_tokens.py` after `add_physical_count.py`

### ❌ DON'T:
- Mix up reset vs incremental workflows
- Forget to generate tokens after add_physical_count.py
- Hardcode dates in scripts (use config.py!)
- Skip backups before major changes

---

## 📞 Need Help?

**Check current configuration:**
```bash
python3 config.py
```

**Verify database status:**
```bash
sqlite3 market_demo_inventory.db "
SELECT 'Physical Counts' as table_name, COUNT(*) FROM physical_counts
UNION ALL SELECT 'Product Tokens', COUNT(*) FROM product_tokens
UNION ALL SELECT 'In Stock', COUNT(*) FROM product_tokens WHERE status='in_stock'
"
```

---

**Last Updated:** November 5, 2025
