# AI Product Observer - Usage Guide

## Overview

The Observer tracks product 500103 (bread) using a token-based system that monitors:
- **Deliveries** (your wholesale sales to store)
- **Returns invoices** (store sends back, Day 10)
- **Inferred retail sales** = Deliveries - Returns

No need for real-time shelf counts—Observer calculates what's actually moving.

## 10-Day Batch Lifecycle

```
Day 0 (Mon):   Delivery → Create token batch (e.g., 500103-Nov1)
Days 1-9:      Sales → Tokens marked as "inferred_sold"
Day 10 (Thu):  Returns arrive → Apply credits, calculate retail sales
Day 11+:       Batch completed, move to next cycle
```

## Multi-Batch System

Multiple deliveries per week create overlapping batches:

```
Mon (Batch 1) → Day 0-10 tracking
Tue (Batch 2) → Day 0-10 tracking  
Thu (Batch 3) → Day 0-10 tracking
Fri (Batch 4) → Day 0-10 tracking
```

By Week 2 Thursday, Batch 1 hits Day 10 and receives returns.

## CLI Commands

### Record Delivery

When you deliver units to the store:

```bash
python3 observer_cli.py delivery \
  --product-id 500103 \
  --delivery-date 2025-11-01 \
  --quantity 50 \
  --day Monday
```

**Output:**
```json
{
  "success": true,
  "batch_id": "500103-2025-11-01",
  "quantity": 50,
  "tokens_created": 50,
  "expected_returns_date": "2025-11-10"
}
```

### Record Returns

When returns invoice arrives (10 days after delivery):

```bash
python3 observer_cli.py returns \
  --product-id 500103 \
  --return-date 2025-11-10 \
  --quantity 15
```

**Output:**
```json
{
  "success": true,
  "batch_id": "500103-2025-11-01",
  "delivery_date": "2025-11-01",
  "quantity_delivered": 50,
  "quantity_returned": 15,
  "inferred_retail_sales": 35,
  "waste_percentage": 30.0,
  "message": "Processed returns: 35 units inferred sold"
}
```

### View Active Batches

See all currently active batches:

```bash
python3 observer_cli.py batches --product-id 500103
```

**Output:**
```json
{
  "success": true,
  "active_batches": 3,
  "batches": [
    {
      "batch_id": "500103-2025-11-01",
      "delivery_date": "2025-11-01",
      "quantity_delivered": 50,
      "expected_returns_date": "2025-11-10",
      "status": "partial_returned",
      "days_in_market": 10
    },
    ...
  ]
}
```

### Generate Report

Get comprehensive observer report:

```bash
python3 observer_cli.py report --product-id 500103
```

**Output:**
```json
{
  "success": true,
  "product_id": "500103",
  "report_date": "2025-11-11",
  "statistics": {
    "total_batches": 4,
    "total_delivered": 200,
    "total_returned": 45,
    "inferred_retail_sales": 155,
    "waste_percentage": 22.5,
    "active_batches": 2,
    "day_10_plus_batches": 1
  },
  "alerts": [
    "🟡 Low waste: 22.5% (possible stockout signal)",
    "📦 2 active batches",
    "⏰ 1 batch at/past Day 10"
  ]
}
```

## Weekly Workflow

### Week 1

| Day | Action | Command |
|-----|--------|---------|
| Mon | Delivery arrives | `python3 observer_cli.py delivery --product-id 500103 --delivery-date 2025-11-01 --quantity 50 --day Monday` |
| Tue | Delivery arrives | `python3 observer_cli.py delivery --product-id 500103 --delivery-date 2025-11-02 --quantity 48 --day Tuesday` |
| Wed | No delivery | `python3 observer_cli.py report --product-id 500103` (check status) |
| Thu | Delivery arrives | `python3 observer_cli.py delivery --product-id 500103 --delivery-date 2025-11-04 --quantity 50 --day Thursday` |
| Fri | Delivery arrives | `python3 observer_cli.py delivery --product-id 500103 --delivery-date 2025-11-05 --quantity 52 --day Friday` |

### Week 2

| Day | Action | Command |
|-----|--------|---------|
| Mon | Delivery arrives | `python3 observer_cli.py delivery --product-id 500103 --delivery-date 2025-11-08 --quantity 50 --day Monday` |
| Tue | Delivery + returns from Mon Week 1 | `python3 observer_cli.py delivery ...` then `python3 observer_cli.py returns --return-date 2025-11-11 ...` |
| Wed | No delivery | `python3 observer_cli.py report --product-id 500103` |
| Thu | Delivery + returns from Tue Week 1 | `python3 observer_cli.py delivery ...` then `python3 observer_cli.py returns ...` |
| Fri | Delivery + returns from Thu Week 1 | `python3 observer_cli.py delivery ...` then `python3 observer_cli.py returns ...` |

## Alert System

Observer automatically flags issues:

- 🔴 **High Waste (>30%):** Too many returns—overstock or quality issue
- 🟡 **Low Waste (<5%):** Few returns—possible stockout signal
- 🟢 **Optimal Waste (5-30%):** Good balance
- 📦 **Active Batches:** Count of currently tracked batches
- ⏰ **Day 10+ Batches:** Approaching or past returns date

## Goals

Iteratively lower waste from current levels to **single digits** while maintaining positive returns (never zero—zero indicates shelf empty).

Optimal target: **5-10% waste rate** = healthy inventory with minimal loss.
