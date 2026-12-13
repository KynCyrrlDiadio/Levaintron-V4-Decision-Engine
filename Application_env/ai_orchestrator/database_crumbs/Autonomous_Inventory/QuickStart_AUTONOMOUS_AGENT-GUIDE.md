# 🤖 Autonomous AI Ordering Agent - Quick Start Guide

## Overview
The Autonomous Ordering Agent is an AI-powered system that independently analyzes inventory and makes ordering decisions using:
- **Groq AI** (ultra-fast, 120B parameter model)
- **Real-time FIFO inventory** (1,200+ tokens tracked)
- **Expiration tracking** (automatic FIFO priority)
- **Intelligent decision-making** (based on stock levels, expiration dates, and sales patterns)

---

## 🚀 Setup (One-Time)

### 1. Get Groq API Key (FREE)
```bash
# Visit: https://console.groq.com/keys
# Create account (free)
# Generate API key
```

### 2. Set Environment Variable
```bash
export GROQ_API_KEY='your_key_here'

# Or add to ~/.bashrc for permanent setup:
echo 'export GROQ_API_KEY="your_key_here"' >> ~/.bashrc
source ~/.bashrc
```

### 3. Verify Setup
```bash
cd ~/OrderHub-Ordering-Bot/Application_env/qwen_manager/Market_Demo_autonomous_inventory

python3 autonomous_agent.py
```

---

## 📊 Usage Modes

### **Mode 1: Daily Autonomous Analysis** (Recommended)
AI analyzes entire inventory and recommends what to order:

```bash
python3 autonomous_agent.py analyze
```

**What it does:**
- ✅ Scans all 39 products in inventory
- ✅ Identifies CRITICAL (out of stock) products
- ✅ Detects HIGH priority (expiring soon) products
- ✅ Calculates recommended order quantities
- ✅ Provides priority-ranked ordering plan

**Example Output:**
```
🔍 DAILY AUTONOMOUS ANALYSIS - MARKET DEMO
======================================================================

📊 ORDERING SUMMARY:
   Total Products: 39
   Needs Ordering: 12
   Critical: 2
   High Priority: 5
   Medium Priority: 3
   Low Priority: 2

🚨 CRITICAL - OUT OF STOCK:
   • Product 123456: Order 24 units immediately

⚠️  HIGH PRIORITY - EXPIRING SOON:
   • Product 500103: 18 units in stock, 12 expiring in 2 days
   • Product 510032: 20 units in stock, 15 expiring in 3 days
```

---

### **Mode 2: Expiring Products Report**
Check what's expiring soon:

```bash
# Default: 3 days ahead
python3 autonomous_agent.py expiring

# Custom: 7 days ahead
python3 autonomous_agent.py expiring 7
```

---

### **Mode 3: Analyze Specific Product**
Deep dive on a single product:

```bash
python3 autonomous_agent.py 500103
```

**What it shows:**
- Current stock level
- Expiration dates breakdown (FIFO order)
- Days of coverage remaining
- Reorder recommendation with quantity

---

### **Mode 4: Interactive Chat**
Talk to the AI agent in real-time:

```bash
python3 autonomous_agent.py
```

**Example Conversation:**
```
🧑 You: What products are running low?
🤖 AI Agent: Analyzing inventory... I found 5 products below target levels...

🧑 You: Should I order product 500103?
🤖 AI Agent: Yes! Product 500103 has 18 units with 12 expiring in 2 days...

🧑 You: analyze
🤖 AI Agent: Running full autonomous analysis... [detailed report]

🧑 You: quit
👋 Shutting down autonomous agent...
```

---

## 🧠 How the AI Makes Decisions

### **Priority Levels:**

#### 🚨 **CRITICAL** (Order Immediately)
- Product is OUT OF STOCK (0 units)
- System recommends: 24+ units (7 days coverage)

#### ⚠️ **HIGH** (Order Today)
- >50% of stock expiring within 3 days
- Need fresh inventory to avoid waste
- System recommends: Fresh stock for 7 days coverage

#### 🟡 **MEDIUM** (Order Soon)
- Stock coverage < 3.5 days (below 50% of 7-day target)
- Not urgent, but approaching reorder point

#### 🟢 **LOW** (Monitor)
- Stock coverage 3.5-7 days
- Below target, but not urgent

#### ✅ **SUFFICIENT** (No Action Needed)
- Stock coverage > 7 days
- Healthy inventory levels

---

## 📈 AI Decision Logic

```python
# Pseudocode for AI decision-making

IF total_units == 0:
    → CRITICAL: Order immediately (24 units)

ELIF expiring_soon > 50% of stock:
    → HIGH: Order fresh stock (7 days coverage)

ELIF days_coverage < 3.5 days:
    → MEDIUM: Order to reach target (7 days)

ELIF days_coverage < 7 days:
    → LOW: Order to reach target (7 days)

ELSE:
    → SUFFICIENT: No order needed
```

---

## 🛠️ Advanced Features

### **Inventory Analysis Tools** (Available to AI)
The AI agent can call these functions autonomously:

1. **`get_current_stock(product_id)`**
   - Total units in stock
   - Units expiring in next 3 days
   - Oldest and newest expiry dates

2. **`get_expiring_products(days_threshold)`**
   - All products with units expiring soon
   - Days until expiration
   - FIFO priority ranking

3. **`get_stock_by_expiry(product_id)`**
   - Stock breakdown by expiration date
   - FIFO priority for each batch
   - Days until expiry for each batch

4. **`calculate_reorder(product_id, target_days_coverage)`**
   - Analyzes if product needs reordering
   - Calculates recommended quantity
   - Provides urgency level and reasoning

5. **`get_all_products_status()`**
   - Complete inventory snapshot
   - All products ranked by urgency
   - Reorder recommendations for each

6. **`get_ordering_summary()`**
   - Daily ordering dashboard
   - Products grouped by priority
   - Quick overview of what needs attention

---

## 📊 Real-World Example Workflow

### **Morning Routine: Autonomous Analysis**
```bash
cd ~/OrderHub-Ordering-Bot/Application_env/qwen_manager/Market_Demo_autonomous_inventory

python3 autonomous_agent.py analyze
```

**AI Output:**
```
🔍 DAILY AUTONOMOUS ANALYSIS - MARKET DEMO
======================================================================

Based on real-time inventory analysis:

🚨 CRITICAL ACTIONS NEEDED:
   1. Product 510056 (MOCK UP MINI MUFFINS MM CHOC CHIP F5)
      Status: OUT OF STOCK
      Recommended Order: 24 units
      Reasoning: No inventory on hand

⚠️  HIGH PRIORITY (Order Today):
   2. Product 500103 (MOCK UP BREAD 100 PCT WW 675G)
      Current Stock: 18 units
      Expiring Soon: 12 units (in 2 days)
      Recommended Order: 14 units
      Reasoning: Refresh stock to avoid waste

   3. Product 510032 (MOCK UP SPROUTED POWER BRD SQIR OAT)
      Current Stock: 20 units
      Expiring Soon: 15 units (in 3 days)
      Recommended Order: 12 units
      Reasoning: 75% of stock expiring soon

📋 ORDERING PLAN FOR TODAY:
   Total Products to Order: 3
   Total Units: 50

   1. 510056 → 24 units (CRITICAL)
   2. 500103 → 14 units (HIGH)
   3. 510032 → 12 units (HIGH)
```

---

## 🎯 Integration with orderhub.example

### **Future: Autonomous Ordering Pipeline**
```bash
# Phase 1: AI Analysis (DONE)
python3 autonomous_agent.py analyze

# Phase 2: AI Places Orders (Coming Soon)
# AI will automatically call place_order_on_hub() for each recommendation
# Full autonomous operation with zero human intervention
```

---

## 💡 Tips & Best Practices

### **Daily Operations:**
1. Run `analyze` every morning before ordering
2. Follow AI recommendations by priority (CRITICAL → HIGH → MEDIUM)
3. Use interactive mode for ad-hoc questions

### **Inventory Accuracy:**
- Update physical counts regularly (use `add_physical_count.py`)
- Process invoices immediately (use `parse_invoice.py`)
- Keep product shelf lives accurate (use `update_product_shelf_life.py`)

### **AI Performance:**
- Groq is FREE with generous limits (1,000 requests/day)
- Ultra-fast responses (<1 second typically)
- Uses only ~2% of daily quota for full analysis

---

## 🔧 Troubleshooting

### **Error: "GROQ_API_KEY not set"**
```bash
export GROQ_API_KEY='your_key_here'
```

### **Error: "No module named 'inventory_database'"**
```bash
# Make sure you're in the correct directory:
cd ~/OrderHub-Ordering-Bot/Application_env/qwen_manager/Market_Demo_autonomous_inventory
```

### **Slow Response:**
- First run may be slower (loading models)
- Subsequent runs are much faster
- Check internet connection (Groq is cloud-based)

---

## 📚 Related Documentation

- **FIFO_SYSTEM_GUIDE.md** - Understanding token-based inventory
- **TOKEN_GENERATION_GUIDE.md** - Creating and managing tokens
- **view_tokens.py** - Interactive token explorer
- **edit_token_expiry.py** - Fine-tune expiration dates
- **update_product_shelf_life.py** - Set product-specific shelf lives

---

## 🚀 What's Next?

### **Phase 1: Analysis** (✅ COMPLETE)
- AI analyzes inventory
- Provides ordering recommendations
- Human reviews and places orders

### **Phase 2: Autonomous Ordering** (Coming Soon)
- AI places orders automatically
- Integrates with orderhub.example via Selenium
- Zero human intervention
- Full autonomous operation

### **Phase 3: Computer Vision** (Future)
- GPT-4 Vision counts products from photos
- Eliminates manual physical counts
- Fully autonomous end-to-end system

---

**Your autonomous grocery ordering future starts now! 🤖🚀**
