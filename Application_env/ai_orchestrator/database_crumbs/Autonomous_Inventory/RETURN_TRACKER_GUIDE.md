# Return Tracker - Track the Inverse of Sales

## Why Track Returns?

Instead of tracking customer sales directly (which you don't have access to), track what customers DON'T buy—the **returns**. This is the inverse equation:

```
Inferred Retail Sales = Total Delivered - Total Returned
```

By analyzing **why** products are returned, you understand **how** customers are buying.

---

## Return Reason Codes

Categorize every return:

| Code | Meaning | Action |
|------|---------|--------|
| `expired` | Product past expiration | Adjust delivery amounts or dating |
| `damaged` | Quality issue during distribution | Check handling/storage |
| `customer_return` | Customer put it back | Analyze preferences/placement |
| `overstock` | Too many on shelf | Reduce delivery quantities |
| `quality_issue` | Product defect/freshness | Check supplier batch |
| `other` | Uncategorized | Tag for investigation |

---

## CLI Commands

### Record a Return Event

```bash
python3 return_tracker_cli.py record \
  --product-id 500103 \
  --batch-id 500103-2025-11-24 \
  --return-date 2025-12-03 \
  --quantity 12 \
  --reason expired \
  --detail "Batch 1 from Nov 24 delivery, 10 days old, some units unsold"
```

### 📊 Chart Commands - Like Crypto Trading Volume!

#### Plot Returns Volume Over Time (Trend Line)
```bash
python3 return_tracker_cli.py plot-volume \
  --product-id 500103 \
  --days 30
```
**Output:** Chart saved to `charts/returns_volume_500103_YYYYMMDD.png`
- Bar chart with volume
- Trend line (like candlestick wick)
- Color-coded: Red (>15 units), Orange (10-15), Green (<10)

#### Plot Returns by Reason (Stacked Area)
```bash
python3 return_tracker_cli.py plot-reason \
  --product-id 500103 \
  --days 30
```
**Output:** Stacked area chart showing composition over time
- Expired (Red), Damaged (Orange), Customer Return (Teal), Overstock (Yellow)
- See which reason is dominating

#### Plot Day-of-Week Pattern
```bash
python3 return_tracker_cli.py plot-weekday \
  --product-id 500103 \
  --days 30
```
**Output:** Bar chart showing which days have highest returns
- Red bar = peak day, Blue = lowest, Sky blue = in-between
- Identify cyclical patterns (e.g., Thursdays always spike)

#### Plot Batch Age vs Returns (Scatter + Trend)
```bash
python3 return_tracker_cli.py plot-batch-age \
  --product-id 500103 \
  --days 30
```
**Output:** Scatter plot with correlation trend line
- X-axis: Batch age (days), Y-axis: Units returned
- Shows if older batches get more returns
- Color gradient: Younger batches (green) → Older batches (red)

**Output:**
```json
{
  "success": true,
  "batch_age_days": 10,
  "quantity_returned": 12,
  "reason": "expired",
  "message": "Recorded return: 12 units (expired), batch age 10 days"
}
```

### Analyze Daily Return Patterns

See what happened on a specific date:

```bash
python3 return_tracker_cli.py patterns \
  --product-id 500103 \
  --date 2025-12-03
```

**Output:**
```json
{
  "success": true,
  "observation_date": "2025-12-03",
  "day_of_week": "Tuesday",
  "total_returned": 12,
  "reason_breakdown": [
    {
      "reason": "expired",
      "quantity": 8,
      "events": 2
    },
    {
      "reason": "overstock",
      "quantity": 4,
      "events": 1
    }
  ],
  "batches_affected": 2,
  "average_batch_age_days": 9.5
}
```

### Generate Comprehensive Return Report

Analyze trends over 30 days (or custom period):

```bash
python3 return_tracker_cli.py report \
  --product-id 500103 \
  --days 30
```

**Output:**
```json
{
  "success": true,
  "period": "2025-11-04 to 2025-12-04",
  "statistics": {
    "total_returns": 85,
    "unique_batches": 8,
    "avg_batch_age_days": 8.3,
    "total_events": 12,
    "avg_per_event": 7.1
  },
  "reason_breakdown": [
    {
      "reason": "expired",
      "quantity": 45,
      "events": 6
    },
    {
      "reason": "overstock",
      "quantity": 25,
      "events": 3
    },
    {
      "reason": "damaged",
      "quantity": 15,
      "events": 3
    }
  ],
  "day_of_week_trends": [
    {
      "day": "Thursday",
      "total_returned": 32
    },
    {
      "day": "Friday",
      "total_returned": 28
    },
    {
      "day": "Monday",
      "total_returned": 18
    }
  ]
}
```

---

## Workflow Integration

### With Observer System

**Observer** tracks high-level: Deliveries - Returns = Inferred Sales

**Return Tracker** tracks WHY: Broken down by reason, batch age, day of week

Use together:

```bash
# Day 0: Record delivery
python3 observer_cli.py delivery --product-id 500103 --delivery-date 2025-11-24 --quantity 50

# Day 10: Record returns with detail
python3 return_tracker_cli.py record \
  --product-id 500103 \
  --batch-id 500103-2025-11-24 \
  --return-date 2025-12-03 \
  --quantity 12 \
  --reason expired

# Update observer with returns
python3 observer_cli.py returns --product-id 500103 --return-date 2025-12-03 --quantity 12

# Generate both reports
python3 observer_cli.py report --product-id 500103
python3 return_tracker_cli.py report --product-id 500103 --days 30
```

---

## Key Insights from Return Tracking

### Pattern 1: High Expired Returns
```
If Thursday returns show mostly "expired":
└─ Means Monday delivery was overordered
└─ Action: Reduce Monday orders by 10-15%
```

### Pattern 2: Damage Spikes on Specific Batch Age
```
If all "damaged" returns are at 5-6 days old:
└─ Means product storage/handling issue at store
└─ Action: Check shelf conditions or supplier batch quality
```

### Pattern 3: Customer Returns on Specific Day
```
If Friday returns spike with "customer_return":
└─ Means customers picking unsold/undesirable items
└─ Action: Check shelf placement or investigate product appeal
```

### Pattern 4: Overstock vs Expired Mix
```
If returns are 40% expired + 30% overstock:
└─ Means delivery quantities are still 30-40% too high
└─ Action: Reduce delivery targets
```

---

## Monthly Analysis Process

1. **Week 1-4:** Record returns daily with detailed reasons
2. **Generate Charts:** Run all 4 chart commands to see patterns
3. **Analyze Visually:** Look for trends like crypto traders do
   - Use trend lines to predict future returns
   - Find seasonal patterns (day-of-week spikes)
   - Spot batch age correlation
4. **Apply Fibonacci/Trend Analysis:** (Advanced)
   - Use chart trend line to project when waste will hit target
   - Set support/resistance levels for acceptable returns
5. **Adjust Delivery:** Based on visual patterns
   - High Thursday returns? Reduce Tuesday deliveries
   - High expired returns at Day 8? Reduce quantities
   - Customer returns spike Friday? Investigate shelf placement
6. **Repeat:** Monitor next cycle and compare charts

**Target:** Move from current waste to **5-10% returns** (never zero).

## Advanced: Using Trend Lines Like Crypto

If you're familiar with crypto trading, you can apply similar analysis:

**Volume Chart (plot-volume):**
```
Chart shows returning units over time
├─ Trend line = average trajectory
├─ Above trend = overstock period
├─ Below trend = high sales (good!)
└─ Use to predict next spike
```

**Batch Age Correlation (plot-batch-age):**
```
Scatter plot of batch age vs returns
├─ Upward slope = older batches get returned more
├─ Flat slope = age doesn't matter
└─ Use to adjust shelf-life strategy
```

**Day Pattern (plot-weekday):**
```
Bar chart showing cyclical pattern
├─ High bar = consistent problem day
├─ Use to time next delivery differently
└─ Apply Fibonacci retracement to project recovery
```
