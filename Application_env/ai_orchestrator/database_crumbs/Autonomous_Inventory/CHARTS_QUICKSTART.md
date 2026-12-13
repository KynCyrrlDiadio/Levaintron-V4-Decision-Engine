# Return Charts - Quick Start

## Generate All Charts at Once

```bash
cd autonomous_inventory

# After you have 2+ weeks of data, run all 4 charts:
python3 return_tracker_cli.py plot-volume --product-id 500103 --days 30
python3 return_tracker_cli.py plot-reason --product-id 500103 --days 30
python3 return_tracker_cli.py plot-weekday --product-id 500103 --days 30
python3 return_tracker_cli.py plot-batch-age --product-id 500103 --days 30
```

**Charts saved to:** `./charts/`

---

## What Each Chart Tells You

### 1. **plot-volume** - Like Candlestick Volume 📊
- **Shows:** Daily returns with trend line
- **Color coding:** Green (<10) | Orange (10-15) | Red (>15)
- **Use for:** Spot overstock periods, predict next spike
- **Crypto analogy:** Volume bars with trend line

### 2. **plot-reason** - Stacked Composition 📈
- **Shows:** What's driving returns (expired, damaged, customer, overstock)
- **Color stacks:** Red=Expired, Orange=Damaged, Teal=Customer, Yellow=Overstock
- **Use for:** See which problem is dominating
- **Action:** High expired stack? Reduce delivery quantities

### 3. **plot-weekday** - Cyclical Pattern 📅
- **Shows:** Which days have most returns (Mon-Fri)
- **Red bar:** Peak problem day
- **Blue bar:** Best performing day
- **Use for:** Time deliveries differently, avoid problem days
- **Action:** Thursday spike? Don't deliver Wed or Thu

### 4. **plot-batch-age** - Correlation Scatter 🔍
- **Shows:** Do older batches get returned more?
- **X-axis:** Batch age (0-13 days)
- **Y-axis:** Units returned
- **Trend line:** Upward = old batches problematic, Flat = age neutral
- **Use for:** Decide shelf-life strategy
- **Action:** Sharp upward slope? Reduce quantities or improve storage

---

## Weekly Workflow

```bash
# Every Friday after returns arrive:
cd autonomous_inventory

# 1. Generate all charts
python3 return_tracker_cli.py plot-volume --product-id 500103 --days 30
python3 return_tracker_cli.py plot-reason --product-id 500103 --days 30
python3 return_tracker_cli.py plot-weekday --product-id 500103 --days 30
python3 return_tracker_cli.py plot-batch-age --product-id 500103 --days 30

# 2. View charts in ./charts/ folder
ls -lah charts/

# 3. Screenshot or send charts to your team/AI
```

---

## Using Trend Lines Like Crypto Trading

Apply your crypto trading knowledge:

**Volume Trend Line (plot-volume):**
```
If trend line going DOWN → Good! Sales improving
If trend line going UP → Bad! Overstock rising
If trend line FLAT → Stable, but need optimization
```

**Batch Age Correlation (plot-batch-age):**
```
Upward slope (like bull run) → Older = More returns (problem)
Downward slope (like bear) → Older = Fewer returns (good distribution)
Flat line → Age doesn't matter, find other reasons
```

**Day Pattern (plot-weekday):**
```
High variance = Strong weekly cycle (use to time deliveries)
Low variance = Random returns (focus on other factors)
```

---

## Next Steps: Fibonacci Extensions

Once you have 4+ weeks of data with clear trends:

1. **Export the trend line data** from charts
2. **Apply Fibonacci ratios:**
   - 23.6%, 38.2%, 50%, 61.8%, 78.6% retracements
   - Project when waste will hit 5-10% target
3. **Set resistance levels:**
   - Support = 5% returns (minimum acceptable)
   - Resistance = 15% returns (maximum before reducing orders)

---

## Files Generated

```
charts/
├── returns_volume_500103_YYYYMMDD.png       (Volume + trend line)
├── returns_by_reason_500103_YYYYMMDD.png    (Stacked area by reason)
├── returns_by_day_500103_YYYYMMDD.png       (Day-of-week bars)
└── batch_age_vs_returns_500103_YYYYMMDD.png (Scatter + correlation)
```

All charts include:
- ✅ Title with product ID and date range
- ✅ Axis labels (what do they measure?)
- ✅ Trend lines or visual indicators
- ✅ Legend explaining colors/patterns
- ✅ Grid for easy reading
