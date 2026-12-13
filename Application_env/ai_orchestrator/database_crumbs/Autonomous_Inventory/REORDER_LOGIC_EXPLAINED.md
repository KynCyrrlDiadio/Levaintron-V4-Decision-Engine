# 🎯 Reorder Point & Reorder Quantity - Complete Explanation


### The Formula:
```python
reorder_point = tray_factor × 2
reorder_quantity = tray_factor × 2
```

**Meaning:** 
- **Reorder when 2 trays left in stock**
- **Order 2 trays worth of units**

---

## 📊 Mock up Examples Explained

From your query:

| Product | Tray Factor | Reorder Point | Reorder Quantity | Meaning |
|---------|------------|---------------|------------------|---------|
| MOCK UP BAKERY STYLE WHITE 540G | 9 | 18 | 18 | 9 × 2 = 18 |
| MOCK UP 100% WW 510G | 9 | 18 | 18 | 9 × 2 = 18 |
| MOCK UP BREAD WHITE 510G | 9 | 18 | 18 | 9 × 2 = 18 |
| MOCK UP COUNTRY SOURDOUGH | 8 | 16 | 16 | 8 × 2 = 16 |
| MOCK UP COUNTRY MULTIGRAIN | 8 | 16 | 16 | 8 × 2 = 16 |
| MOCK UP CLASSIC HB 8PK | 6 | 12 | 12 | 6 × 2 = 12 |
| MOCK UP CLASSIC SAUSAGE 6PK | 9 | 18 | 18 | 9 × 2 = 18 |

**Notice the pattern:**
- Products with **tray_factor = 9** → reorder_point = **18**
- Products with **tray_factor = 8** → reorder_point = **16**
- Products with **tray_factor = 6** → reorder_point = **12**

---

## 🤔 What Do These Values Mean?

### **Reorder Point** - The Trigger 🚨

**Definition:** Stock level that triggers an automatic order

**Your Understanding:**
> "When inventory dips below reorder_point, the AI decides to place an order"

**Example:**
```python
# MOCK UP BAKERY STYLE WHITE (tray_factor = 9)
reorder_point = 18  # Trigger when <= 18 units in stock

if current_stock <= 18:
    print("🚨 REORDER ALERT! Stock below 18 units")
    place_order(quantity=18)  # Order 2 trays (18 units)
```

**Why 2 trays?**
- Safety buffer: Always keep ~2 trays minimum
- Accounts for delivery time (1-2 days)
- Prevents stockouts during transit

---

### **Reorder Quantity** - How Much to Order 📦

**Definition:** Number of units to order when reorder_point is hit

**Your Understanding:**
> "AI orders the reorder_quantity amount when triggered"

**Example:**
```python
# MOCK UP CLASSIC HB 8PK (tray_factor = 6)
reorder_quantity = 12  # Order 2 trays (12 units)

# When stock hits 12 or below:
if current_stock <= reorder_point:
    order_units = reorder_quantity  # 12 units
    order_trays = order_units / tray_factor  # 12 / 6 = 2 trays
```

**Why same as reorder_point?**
- Simple logic: Order enough to get back to 2 trays
- Predictable: Always order exactly 2 trays
- Could be different (we can make it order 3-4 trays if you want)

---

## ⚠️ **CRITICAL DISCOVERY: These Values Aren't Being Used Yet!**

### Current Status:

**❌ NOT IMPLEMENTED** - The AI decision engine doesn't currently check `reorder_point` or `reorder_quantity`!

### What the AI Currently Does:

Looking at `ai_decision_tools.py` line 166-230:

```python
def calculate_reorder_recommendation(self, product_id: str, 
                                    target_days_coverage: int = 7) -> Dict:
    """
    Calculate if product needs reordering
    """
    # Current logic uses:
    # - estimated_daily_sales = 2
    # - days_of_coverage = total_units / estimated_daily_sales
    # - target_days_coverage = 7 days
    
    # DOES NOT USE:
    # - reorder_point from database ❌
    # - reorder_quantity from database ❌
```

**Current AI Logic:**
```python
if total_units == 0:
    urgency = 'CRITICAL'
    recommended_qty = 7 days × 2 units/day = 14 units

elif expiring_soon > 50% of stock:
    urgency = 'HIGH'
    recommended_qty = 7 days × 2 units/day = 14 units

elif days_of_coverage < 3.5 days:
    urgency = 'MEDIUM'
    recommended_qty = (7 - days_of_coverage) × 2 units/day
```

**Notice:**
- Uses hardcoded `estimated_daily_sales = 2`
- Uses hardcoded `target_days_coverage = 7`
- **Ignores your carefully calculated reorder_point and reorder_quantity!**

---

## 🔧 Two Different Ordering Strategies

### Strategy 1: **Simple Tray-Based (Your reorder_point/quantity)** ✅ Simple

**Pros:**
- ✅ Simple to understand
- ✅ Based on physical tray sizes
- ✅ Always order consistent amounts
- ✅ Easy to manage shelf space

**Logic:**
```python
if current_stock <= reorder_point:  # 18 units
    order = reorder_quantity  # 18 units (2 trays)
```

**Example:**
- Product: MOCK UP BAKERY STYLE (tray_factor=9)
- Current stock: 20 units → No order ✅
- Current stock: 17 units → Order 18 units (2 trays) 🚨

---

### Strategy 2: **Dynamic Days-Coverage (Current AI)** 🧠 Smart

**Pros:**
- ✅ Considers sales velocity
- ✅ Adjusts for fast/slow sellers
- ✅ Prevents both stockouts and overstocking
- ✅ Smarter for real-world scenarios

**Logic:**
```python
daily_sales = calculate_from_history()  # e.g., 3 units/day
days_coverage = current_stock / daily_sales  # e.g., 20 units / 3 = 6.7 days

if days_coverage < 7:  # Want 7 days minimum
    shortfall = (7 - 6.7) × 3 = 0.9 units
    order = 9 units  # Round to tray (tray_factor=9)
```

**Example:**
- Product: MOCK UP BAKERY STYLE
- Current stock: 20 units
- Daily sales: 3 units/day
- Days coverage: 20 / 3 = 6.7 days
- Target: 7 days
- Order: (7 - 6.7) × 3 = 1 unit → Round to 9 units (1 tray)

---

## 🎯 Which Strategy Should We Use?

### Option A: **Use Your Reorder Point/Quantity** (Database Values)

**Good for:**
- Simple, predictable ordering
- When you want consistent tray amounts
- When sales are relatively stable

**Requires:**
- Update AI to check `reorder_point` from database
- Use `reorder_quantity` for order size

---

### Option B: **Use Current AI Logic** (Days Coverage)

**Good for:**
- Smart, adaptive ordering
- Products with varying sales rates
- Minimizing waste and stockouts

**Requires:**
- Get real sales data (currently hardcoded at 2 units/day)
- Calculate actual daily velocity per product

---

### Option C: **Hybrid Approach** 🏆 BEST

**Combine both strategies:**

```python
# Get product settings
reorder_point = product['reorder_point']  # 18
reorder_quantity = product['reorder_quantity']  # 18
tray_factor = product['tray_factor']  # 9

# Calculate dynamic needs
daily_sales = get_actual_sales_velocity(product_id)  # e.g., 3 units/day
days_coverage = current_stock / daily_sales

# Decision logic
if current_stock == 0:
    order = reorder_quantity  # 18 units (emergency)

elif current_stock <= reorder_point:
    # Below threshold, but calculate smart amount
    shortfall_days = target_days_coverage - days_coverage  # 7 - 5 = 2 days
    shortfall_units = shortfall_days * daily_sales  # 2 × 3 = 6 units
    
    # Round to nearest tray
    trays_needed = ceil(shortfall_units / tray_factor)  # ceil(6/9) = 1 tray
    order = trays_needed * tray_factor  # 1 × 9 = 9 units

else:
    order = 0  # Above reorder point, no action
```

**Benefits:**
- ✅ Uses your reorder_point as trigger (respects 2-tray buffer)
- ✅ Uses smart calculation for order size
- ✅ Always orders in tray multiples
- ✅ Adapts to actual sales velocity

---

## 💡 Recommendations

### 1️⃣ **Implement Hybrid Strategy** (Best of Both Worlds)

Add this to `ai_decision_tools.py`:

```python
def calculate_smart_reorder(self, product_id: str) -> Dict:
    """
    Use reorder_point as trigger, smart calculation for quantity
    """
    # Get product settings from database
    product = get_product(product_id)
    reorder_point = product['reorder_point']
    tray_factor = product['tray_factor']
    
    # Get current stock
    current_stock = count_in_stock_tokens(product_id)
    
    # Trigger check
    if current_stock <= reorder_point:
        # Calculate smart order size
        daily_sales = get_sales_velocity(product_id)
        target_coverage = 7  # days
        
        shortfall = (target_coverage * daily_sales) - current_stock
        trays = ceil(shortfall / tray_factor)
        order_qty = trays * tray_factor
        
        return {
            'should_order': True,
            'order_quantity': order_qty,
            'reason': f'Stock ({current_stock}) below reorder point ({reorder_point})'
        }
    
    return {'should_order': False}
```

---

### 2️⃣ **Get Real Sales Data**

Currently hardcoded:
```python
estimated_daily_sales = 2  # ❌ Guess
```

Need to calculate from FIFO tokens:
```python
# Count tokens sold in last 7 days
sales_last_week = count_sold_tokens(product_id, days=7)
daily_sales = sales_last_week / 7  # Real velocity
```

---

### 3️⃣ **Make Reorder Values Configurable**

Allow adjustment per product:
```python
# Some products sell faster - need higher buffer
UPDATE products SET reorder_point = 27 WHERE product_id = '510050';  # 3 trays instead of 2

# Some products sell slower - lower buffer
UPDATE products SET reorder_point = 9 WHERE product_id = '500106';  # 1.5 trays
```

---

## 🚀 Next Steps

**Want me to:**

1. ✅ **Implement hybrid reorder logic** that uses your reorder_point values?
2. ✅ **Calculate real sales velocity** from FIFO token data?
3. ✅ **Add reorder_point checking** to autonomous_agent.py?
4. ✅ **Create dashboard** showing which products hit reorder_point?

Let me know and I'll implement it! 🛠️

---

## 📊 Summary

| Concept | Current Value | What It Means | Currently Used? |
|---------|--------------|---------------|-----------------|
| **reorder_point** | tray_factor × 2 | Trigger when stock ≤ this | ❌ No |
| **reorder_quantity** | tray_factor × 2 | Order this many units | ❌ No |
| **tray_factor** | Varies (6-9) | Units per tray | ✅ Yes |
| **AI logic** | Days coverage | Smart calculation | ✅ Yes |

**Your understanding was correct** - but the feature isn't implemented yet!

---

**Last Updated:** November 5, 2025  
**Database:** market_demo_inventory.db (156 products)  
**Store:** MARKET DEMO #70012004
