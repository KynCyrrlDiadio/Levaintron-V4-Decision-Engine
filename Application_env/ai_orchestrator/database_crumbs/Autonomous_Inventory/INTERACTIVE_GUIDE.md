# Observer Interactive Terminal - Quick Start

## Launch the Interactive Menu

```bash
cd autonomous_inventory
python3 observer_interactive.py
```

## What You Get

A user-friendly menu system that asks you questions instead of requiring CLI flags:

```
======================================================================
  🍞 ORDER HUB - PRODUCT OBSERVER
======================================================================

Current Product: 500103 (Bread)

MAIN MENU:
  1️⃣  Record Delivery
  2️⃣  Record Returns
  3️⃣  View Active Batches
  4️⃣  Record Return Event (with reason)
  5️⃣  Update Batch Return Date
  6️⃣  Generate Observer Report
  7️⃣  Generate Return Report
  8️⃣  Generate Return Charts
  9️⃣  Exit

Select option (1-9):
```

## Menu Options

### 1️⃣ Record Delivery
```
Enter Product ID (default 500103): 500103
Enter delivery date (YYYY-MM-DD): 2025-11-27
Enter quantity: 50

Day of Week:
  1. Monday
  2. Tuesday
  3. Wednesday
  4. Thursday
  5. Friday
Select day (1-5, or press Enter to skip): 4

🔄 ACTUAL RETURN DATE
(This varies by factory - input the actual date you'll receive returns)
Enter actual return date (YYYY-MM-DD): 2025-12-07
```

**Result:** Creates a batch with actual return date (NOT auto-calculated)

### 2️⃣ Record Returns
```
Enter Product ID (default 500103): 500103
Enter return date (Day 10) (YYYY-MM-DD): 2025-12-06
Enter quantity returned: 12
```

**Result:** Processes returns, calculates inferred sales

### 3️⃣ View Active Batches
Shows all current batches with:
- Batch ID
- Quantity delivered
- Status (active/partial_returned)
- Days in market

### 4️⃣ Record Return Event (with reason)
```
Enter Product ID (default 500103): 500103
Enter batch ID: 500103-2025-11-27
Enter return date (YYYY-MM-DD): 2025-12-06
Enter quantity returned: 12

Return Reason:
  1. expired
  2. damaged
  3. customer_return
  4. overstock
  5. quality_issue
  6. other
Select reason (1-6): 1

Enter additional details (optional): Batch from Thursday delivery, older units
```

### 5️⃣ Update Batch Return Date
```
Enter Product ID (default 500103): 500103
Enter batch ID to update: 500103-2025-11-27

Current Batch Info:
  Batch ID: 500103-2025-11-27
  Delivery Date: 2025-11-27
  Expected Returns: 2025-12-07
  Current Actual Returns: (not set)

Enter new actual return date (YYYY-MM-DD): 2025-12-09
```

**Result:** Updates the actual return date for a batch (if factory changes it!)

### 6️⃣ Generate Observer Report
Shows:
- Total batches, delivered, returned
- Inferred retail sales
- Waste percentage
- Active batches
- Smart alerts

### 6️⃣ Generate Return Report
Analyzes patterns:
- Total returns by reason (expired, damaged, etc.)
- Day-of-week trends
- Batch age analysis

### 7️⃣ Generate Return Charts
Creates 4 charts in `./charts/`:
- Volume over time (with trend line)
- Returns by reason (stacked area)
- Day-of-week pattern (bars)
- Batch age correlation (scatter)

### 9️⃣ Exit
Close the program

## Daily Workflow

**Monday-Friday (when delivering):**
1. Run `python3 observer_interactive.py`
2. Select `1` (Record Delivery)
3. Input: 500103, date, quantity, day, **actual return date**
4. Exit

**If factory notifies of return date change:**
1. Run `python3 observer_interactive.py`
2. Select `5` (Update Batch Return Date)
3. Input: batch ID, new return date
4. Exit

**Day 10 (when returns arrive):**
1. Run `python3 observer_interactive.py`
2. Select `4` (Record Return Event) OR `2` (Record Returns)
3. Input values as prompted
4. Exit

**Friday (end of week review):**
1. Run `python3 observer_interactive.py`
2. Select `6` (Observer Report) to see weekly stats
3. Select `8` (Generate Charts) to create visual trends
4. Select `7` (Return Report) to see detailed analysis
5. Exit

## Tips

- **Default Product ID:** Always 500103, just press Enter to use it
- **Date Format:** Always YYYY-MM-DD (e.g., 2025-11-27)
- **Quantity:** Any positive number
- **Day Selection:** Pick from menu (1-5) or skip
- **Charts:** Generated to `./charts/` folder for viewing/sharing

## No More CLI Flags! 

Compare old vs new:

**Old (CLI):**
```bash
python3 observer_cli.py delivery --product-id 500103 --delivery-date 2025-11-27 --quantity 50 --day Thursday
```

**New (Interactive):**
```bash
python3 observer_interactive.py
# Then just answer the prompts!
```

Much easier! 🎯
