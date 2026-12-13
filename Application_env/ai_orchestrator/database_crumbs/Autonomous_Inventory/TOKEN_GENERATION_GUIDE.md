# Token Generation System Guide

## Overview
The token generation system transforms aggregate inventory counts into individual product tokens, each with its own expiration date. This enables precise tracking of product freshness and autonomous ordering decisions.

## Core Concept
**Token** = One individual product unit with:
- Unique ID
- Arrival date
- Expiration date (~1.5 weeks / 10 days shelf life)
- Status (in_stock, sold, expired, returned)
- Batch ID

## Workflow

### Step 1: Import Returns Invoice (Oct 31)
```bash
python3 import_returns_invoice.py
```

**What it does:**
- Records expired/damaged products removed from inventory
- Creates negative transactions in the database
- These will be subtracted during token generation

**Example:**
```
Product ID: 500103
Quantity: 5
Date: 2025-10-31
→ Records 5 expired units to subtract from Oct 30 count
```

---

### Step 2: Generate Tokens from Oct 30 Physical Count
```bash
python3 generate_tokens.py
```

**What it does:**
- Reads Oct 30 physical count (39 products, 267 units)
- Checks for returns after Oct 30
- Adjusts quantities: `Net Inventory = Physical Count - Returns`
- Generates individual tokens for each unit
- Assigns expiration dates based on arrival + shelf life

**Example:**
```
Physical Count (Oct 30): 37 units of product 500103
Returns (Oct 31): -5 units (expired)
Net Inventory: 32 units
→ Generates 32 tokens with expiration dates
```

**Token Assignment:**
```
Token 1: Arrival 2025-10-30 → Expires 2025-11-09
Token 2: Arrival 2025-10-30 → Expires 2025-11-09
...
Token 32: Arrival 2025-10-30 → Expires 2025-11-09
```

---

### Step 3: Import Delivery Invoice (Oct 30 or Oct 31)
```bash
python3 import_delivery_invoice.py
```

**What it does:**
- Records new products arriving at store
- Creates positive transactions
- Automatically generates tokens for new arrivals
- Assigns fresh expiration dates

**Example:**
```
Delivery Date: 2025-10-30
Product ID: 500103
Quantity: 24 units
→ Generates 24 new tokens expiring 2025-11-09
```

---

## Smart Adjustments

### Returns Override Logic
When returns date is **after** count date:
```
Scenario:
- Oct 30 count: 37 units in stock
- Oct 31 returns: 5 units expired

System Logic:
1. Those 5 units were already counted on Oct 30
2. They expired between Oct 30-31
3. Subtract from baseline: 37 - 5 = 32 tokens
4. Generate only 32 tokens (not 37)
```

This ensures the system reflects **actual current inventory** after adjusting for post-count events.

---

## Database Impact

### Before Token Generation:
```
physical_counts table:
- 39 products
- 267 total units (aggregate)

product_tokens table:
- 0 tokens
```

### After Token Generation:
```
physical_counts table:
- 39 products (unchanged - baseline preserved)

product_tokens table:
- 267 individual tokens (one per unit)
- Each with expiration date
- Status: 'in_stock'
```

---

## Verification

### Check Token Count:
```bash
python3 view_inventory.py
```

Should show:
- Individual tokens with expiration dates
- Aggregate stock levels by product
- Expiring products (within 2 days)

### Query Database:
```bash
python3 query_inventory.py
```

Options:
- All products with stock
- Products with zero stock
- Physical count summary
- Export to CSV

---

## Use Cases

### Autonomous Ordering Decision:
```python
# AI Agent Logic:
1. Check tokens expiring in next 3 days
2. Calculate projected sales (from predictions)
3. Determine reorder quantity
4. Place order automatically

Example:
- Product 500103: 32 tokens
- 10 tokens expire Nov 3-5
- Predicted sales Nov 3-10: 25 units
- Decision: Order 20 units (2 trays) to maintain buffer
```

---

## Important Notes

1. **Baseline Preservation**: Physical count remains unchanged (historical record)
2. **Token Immutability**: Once generated, tokens track individual product lifecycle
3. **Returns Adjustment**: Post-count returns reduce token generation (not retroactive deletion)
4. **Batch Tracking**: All tokens from same delivery share batch_id for traceability

---

## Next Steps After Token Generation

1. ✅ Import Oct 30 delivery invoice (new arrivals)
2. ✅ Import Oct 31 delivery invoice (if any)
3. ✅ Verify total token count matches expected inventory
4. ✅ Build AI decision engine to analyze tokens and make ordering decisions

---

## Commands Summary

```bash
# Full workflow:
python3 import_returns_invoice.py      # Oct 31 expired products
python3 generate_tokens.py             # Generate from Oct 30 count
python3 import_delivery_invoice.py     # Oct 30/31 new deliveries
python3 view_inventory.py              # Verify everything
```
