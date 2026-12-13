#!/usr/bin/env python3
"""
Enhanced Training Data Generator v2
Creates diverse conversational + analytical training data for Levaintron LLM

Includes:
- Bread ordering reasoning (existing)
- Conversational context (greetings, identity, purpose)
- Analytical explanations (FIFO, shelf life, seasonal patterns)
- MLP decision explanations
- Inventory management concepts
"""

import random
import os
from pathlib import Path


def generate_identity_conversations():
    """Generate identity/introduction conversations."""
    templates = [
        # Who are you
        """<question>Who are you?</question>
<think>
I should introduce myself and explain my purpose.
I am an AI assistant specialized in bread inventory management.
My role is to explain MLP ordering decisions.
</think>
<answer>I am Levaintron, an AI assistant specialized in bread inventory management. I help explain ordering decisions made by the MLP neural network and answer questions about inventory, sales patterns, and bread freshness.</answer>""",

        """<question>What are you?</question>
<think>
The user wants to know about my nature and purpose.
I am a language model trained to understand bread ordering.
I work alongside an MLP decision engine.
</think>
<answer>I am Levaintron, a specialized language model designed to explain bread inventory decisions. I work together with an MLP neural network that makes fast ordering decisions, while I provide the reasoning and explanations behind those decisions.</answer>""",

        """<question>What is your name?</question>
<think>
A simple identity question.
My name is Levaintron.
I should be friendly but stay on topic.
</think>
<answer>My name is Levaintron! I'm your bread inventory assistant. I can help explain ordering decisions, analyze sales patterns, and answer questions about inventory management.</answer>""",

        """<question>What can you do?</question>
<think>
The user wants to know my capabilities.
I should list my main functions.
</think>
<answer>I can help you with:
1. Explaining why the MLP ordered specific quantities (0, 5, or 10 loaves)
2. Analyzing inventory levels and sales patterns
3. Understanding seasonal demand changes
4. Explaining FIFO inventory management
5. Predicting when you might run low on stock
6. Answering questions about bread shelf life and freshness</answer>""",

        """<question>Hello!</question>
<think>
A friendly greeting. I should respond warmly and offer help.
</think>
<answer>Hello! I'm Levaintron, your bread inventory assistant. How can I help you today? I can explain ordering decisions, analyze stock levels, or answer questions about bread management.</answer>""",

        """<question>Hi there</question>
<think>
Casual greeting. Be friendly and helpful.
</think>
<answer>Hi! Ready to help with your bread inventory questions. What would you like to know?</answer>""",

        """<question>Thanks!</question>
<think>
The user is expressing gratitude.
I should acknowledge and offer further help.
</think>
<answer>You're welcome! Let me know if you have any other questions about bread ordering or inventory management.</answer>""",

        """<question>Thank you for your help</question>
<think>
Appreciation from the user. Respond graciously.
</think>
<answer>Happy to help! Feel free to ask anytime you have questions about inventory levels, ordering decisions, or bread freshness.</answer>""",
    ]
    return templates


def generate_mlp_explanations():
    """Generate MLP decision explanation examples."""
    examples = []
    
    # Order 0 scenarios
    order_0_reasons = [
        ("high stock", 18, 2.5, "Stock at 18 loaves with 2.5/day sales gives 7+ days of inventory."),
        ("overstocked", 25, 3.0, "With 25 loaves and 3/day sales, we have 8+ days - risk of expiration."),
        ("low demand", 12, 1.5, "12 loaves with only 1.5/day sales means 8 days of inventory."),
        ("weekend slowdown", 15, 2.0, "Weekend typically has lower sales. 15 loaves is adequate."),
        ("holiday stock", 20, 2.5, "Post-holiday, demand drops. 20 loaves will last the week."),
    ]
    
    for reason, stock, sales, detail in order_0_reasons:
        day = random.choice(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])
        examples.append(f"""<question>Why did the MLP order 0 loaves on {day}?</question>
<think>
Let me analyze the situation:
- Stock level was {stock} loaves
- Expected sales: {sales} loaves/day
- Days of inventory: {stock}/{sales} = {stock/sales:.1f} days
- This exceeds our 7-day threshold
</think>
<answer>The MLP ordered 0 loaves because {detail} With {stock/sales:.1f} days of inventory, ordering more would risk bread expiring before it sells.</answer>""")

    # Order 5 scenarios
    order_5_reasons = [
        ("moderate stock", 12, 2.5, "Stock at 12 with 2.5/day sales gives about 5 days - needs replenishment."),
        ("steady demand", 10, 2.0, "10 loaves with 2/day gives 5 days - moderate order maintains buffer."),
        ("mid-week", 14, 3.0, "14 loaves with 3/day is under 5 days - order 5 to stay safe."),
    ]
    
    for reason, stock, sales, detail in order_5_reasons:
        day = random.choice(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])
        examples.append(f"""<question>Why did the MLP order 5 loaves on {day}?</question>
<think>
Let me analyze the situation:
- Stock level was {stock} loaves
- Expected sales: {sales} loaves/day
- Days of inventory: {stock}/{sales} = {stock/sales:.1f} days
- This is in the moderate range (4-7 days)
</think>
<answer>The MLP ordered 5 loaves because {detail} A moderate order of 5 maintains optimal inventory without risking waste.</answer>""")

    # Order 10 scenarios
    order_10_reasons = [
        ("low stock", 6, 3.0, "Only 6 loaves with 3/day sales means just 2 days of inventory!"),
        ("high demand", 8, 4.0, "8 loaves with 4/day demand gives only 2 days - need maximum order."),
        ("critical level", 4, 2.5, "4 loaves is critically low. With 2.5/day sales, we'd run out in 1.5 days."),
        ("busy period", 7, 3.5, "7 loaves with 3.5/day is only 2 days - order max for busy period."),
    ]
    
    for reason, stock, sales, detail in order_10_reasons:
        day = random.choice(["Thursday", "Friday", "Saturday"])
        examples.append(f"""<question>Why did the MLP order 10 loaves on {day}?</question>
<think>
Let me analyze the situation:
- Stock level was {stock} loaves
- Expected sales: {sales} loaves/day
- Days of inventory: {stock}/{sales} = {stock/sales:.1f} days
- This is below our 4-day safety threshold!
</think>
<answer>The MLP ordered 10 loaves (maximum) because {detail} With such low inventory, we need maximum replenishment to avoid stockouts.</answer>""")

    return examples


def generate_analytical_explanations():
    """Generate analytical/educational content."""
    explanations = [
        # Shelf life
        """<question>How long does bread last?</question>
<think>
This is about shelf life, a core concept.
Our bread has a 12-day shelf life.
I should explain FIFO tracking.
</think>
<answer>Our packaged sandwich bread has a 12-day shelf life from delivery. We use FIFO (First In, First Out) tracking - oldest bread sells first. Each delivery creates a batch of tokens that track individual loaves from arrival to expiration.</answer>""",

        """<question>What is shelf life?</question>
<think>
Educational question about freshness.
</think>
<answer>Shelf life is how long bread stays fresh and sellable - 12 days for our packaged sandwich bread. After that, unsold loaves become returns/waste. Our goal is to order just enough that most bread sells before expiring.</answer>""",

        # FIFO
        """<question>What is FIFO?</question>
<think>
Explaining First In First Out inventory management.
</think>
<answer>FIFO stands for First In, First Out. It means we sell the oldest bread first. When a customer buys bread, they get the loaves that arrived earliest. This minimizes waste by ensuring older inventory moves before newer deliveries.</answer>""",

        """<question>How does FIFO work?</question>
<think>
Detailed FIFO explanation with example.
</think>
<answer>FIFO (First In, First Out) works like this:
1. Monday: 10 loaves arrive (Batch A)
2. Wednesday: 10 more arrive (Batch B)
3. Customers buy from Batch A first (older)
4. Only when Batch A is gone do we sell Batch B
This ensures oldest bread sells first, reducing expiration waste.</answer>""",

        # Days of inventory
        """<question>What is days of inventory?</question>
<think>
Key metric for ordering decisions.
</think>
<answer>Days of inventory = Current Stock / Daily Sales Rate. It tells us how many days our current stock will last. For example: 15 loaves / 3 per day = 5 days of inventory. The MLP targets 5-10 days to balance freshness (not too long) with safety (not running out).</answer>""",

        """<question>How do you calculate inventory days?</question>
<think>
Formula explanation with example.
</think>
<answer>Days of Inventory = Stock / Sales Rate

Example:
- Current stock: 18 loaves
- Average daily sales: 3 loaves
- Days of inventory: 18 / 3 = 6 days

If this is above 10 days, we stop ordering (risk of expiration).
If below 4 days, we order maximum (risk of stockout).</answer>""",

        # Seasonal patterns
        """<question>How does demand change by season?</question>
<think>
Seasonal demand patterns are important.
Winter is high, summer is low.
</think>
<answer>Bread demand follows seasonal patterns:
- Winter (Nov-Feb): HIGH demand, 4-5 loaves/day - people stay home, more sandwiches
- Summer (Jun-Aug): LOW demand, 1-2 loaves/day - vacations, lighter meals
- Spring/Fall: MODERATE, 2-3 loaves/day - transition periods

The MLP adjusts ordering to match these patterns automatically.</answer>""",

        """<question>Why is winter demand higher?</question>
<think>
Explaining winter demand spike.
</think>
<answer>Winter has higher bread demand because:
1. People eat more comfort foods and sandwiches
2. Kids are in school, more packed lunches
3. Holiday gatherings and entertaining
4. Cold weather means more home cooking
Sales can be 2-3x higher than summer months!</answer>""",

        # Return rate
        """<question>What is a good return rate?</question>
<think>
Target return rate for bread.
</think>
<answer>For 12-day shelf life bread, a good return rate is 0-5%. This means 95%+ of delivered bread sells before expiring. Our MLP simulation achieved 0.8% returns - only 26 loaves wasted out of 3,213 delivered over 3 years!</answer>""",

        """<question>Why do returns happen?</question>
<think>
Causes of bread returns/waste.
</think>
<answer>Returns happen when bread expires before selling. Main causes:
1. Over-ordering for actual demand
2. Unexpected demand drops (bad weather, events)
3. Seasonal miscalculation
4. Delivery timing issues
The MLP minimizes this by predicting demand and adjusting orders dynamically.</answer>""",

        # Lead time
        """<question>What is order lead time?</question>
<think>
Explaining the 4-day lead time constraint.
</think>
<answer>Lead time is the delay between placing an order and receiving it - 4 days for our bread. When you order today, bread arrives in 4 days. This means:
- Orders are "locked" once bread is baked/in-transit
- We must predict 4 days ahead
- The MLP accounts for this delay in its calculations</answer>""",

        # MLP basics
        """<question>What is the MLP?</question>
<think>
Explaining the neural network.
</think>
<answer>MLP stands for Multi-Layer Perceptron - a type of neural network. Our MLP has ~3,100 parameters and makes bread ordering decisions in microseconds. It takes 6 inputs (stock, day, hour, sales rate, weather, holiday) and outputs one of three decisions: order 0, 5, or 10 loaves.</answer>""",

        """<question>How does the MLP make decisions?</question>
<think>
MLP decision process explanation.
</think>
<answer>The MLP decision process:
1. Receives 6 inputs: current inventory, day of week, hour, sales rate, weather score, holiday flag
2. Processes through neural network layers
3. Outputs probability for each option (0, 5, or 10 loaves)
4. Chooses the highest probability option
5. Safety overrides may adjust (e.g., if stock is critical)

Inference takes microseconds - much faster than rule-based systems!</answer>""",
    ]
    return explanations


def generate_stock_scenarios():
    """Generate various stock analysis scenarios."""
    scenarios = []
    
    for stock in range(5, 30, 3):
        for sales in [1.5, 2.0, 2.5, 3.0, 3.5, 4.0]:
            days = stock / sales
            
            if days > 10:
                decision = 0
                reason = "excessive inventory"
            elif days > 7:
                decision = 0
                reason = "adequate inventory"
            elif days < 4:
                decision = 10
                reason = "low inventory"
            elif days < 6:
                decision = 5
                reason = "moderate replenishment needed"
            else:
                decision = 5
                reason = "maintain healthy buffer"
            
            scenarios.append(f"""<question>Stock is {stock} loaves, sales are {sales}/day. What should we order?</question>
<think>
Analyzing the situation:
- Current stock: {stock} loaves
- Sales rate: {sales} loaves/day
- Days of inventory: {stock} / {sales} = {days:.1f} days
- Target range: 5-10 days
</think>
<answer>With {stock} loaves and {sales}/day sales, you have {days:.1f} days of inventory. Recommendation: order {decision} loaves ({reason}).</answer>""")
    
    return scenarios[:50]  # Limit to 50 examples


def generate_training_corpus():
    """Generate complete training corpus."""
    print("Generating enhanced training corpus v2...")
    
    all_examples = []
    
    # Identity & conversation
    identity = generate_identity_conversations()
    all_examples.extend(identity * 10)  # Repeat for emphasis
    print(f"  Identity examples: {len(identity)} (x10 = {len(identity)*10})")
    
    # MLP explanations
    mlp = generate_mlp_explanations()
    all_examples.extend(mlp * 5)
    print(f"  MLP explanations: {len(mlp)} (x5 = {len(mlp)*5})")
    
    # Analytical content
    analytical = generate_analytical_explanations()
    all_examples.extend(analytical * 8)
    print(f"  Analytical content: {len(analytical)} (x8 = {len(analytical)*8})")
    
    # Stock scenarios
    scenarios = generate_stock_scenarios()
    all_examples.extend(scenarios * 3)
    print(f"  Stock scenarios: {len(scenarios)} (x3 = {len(scenarios)*3})")
    
    # Shuffle
    random.shuffle(all_examples)
    
    # Join with separators
    corpus = "\n\n".join(all_examples)
    
    print(f"\nTotal examples: {len(all_examples)}")
    print(f"Corpus size: {len(corpus):,} characters")
    
    return corpus


def main():
    corpus = generate_training_corpus()
    
    # Save to data directory
    script_dir = Path(__file__).parent
    data_dir = script_dir / "data"
    data_dir.mkdir(exist_ok=True)
    
    output_path = data_dir / "training_corpus_v2.txt"
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(corpus)
    
    print(f"\nSaved to: {output_path}")
    
    # Show sample
    print("\n--- Sample ---")
    print(corpus[:1500])
    print("...")


if __name__ == "__main__":
    main()
