"""
Generate training data for Levaintron LLM
Includes reasoning examples for chain-of-thought learning
"""

import os
import random
from pathlib import Path

# Training data templates with reasoning
REASONING_TEMPLATES = [
    # Bread ordering reasoning
    """<think>
Current stock is {stock} loaves. Daily sales average is {sales} loaves.
Days of inventory = {stock} / {sales} = {days:.1f} days.
Target range is 7-15 loaves.
{reasoning}
</think>
<answer>Order {order} loaves.</answer>""",

    # Stock analysis
    """<question>Why did the MLP order {order} loaves on {day}?</question>
<think>
Let me analyze the situation:
- Stock level was {stock} loaves
- Expected sales: {sales} loaves/day
- Weather: {weather}
- Day type: {day_type}
{analysis}
</think>
<answer>The MLP ordered {order} loaves because {explanation}.</answer>""",

    # Waste analysis
    """<question>What caused the {returns} loaf return on {date}?</question>
<think>
Looking at the inventory history:
- Batch received: {batch_date}
- Age at return: {age} days (shelf life: 12 days)
- Stock at time: {stock} loaves
- Sales during period: {sales} loaves
{analysis}
</think>
<answer>{explanation}</answer>""",

    # Seasonal patterns
    """<question>How do sales patterns differ between {season1} and {season2}?</question>
<think>
Analyzing seasonal data:
{season1} characteristics:
- Average daily sales: {sales1} loaves
- Delivery frequency: {freq1}
- Typical stock range: {range1}

{season2} characteristics:
- Average daily sales: {sales2} loaves  
- Delivery frequency: {freq2}
- Typical stock range: {range2}
</think>
<answer>{comparison}</answer>""",

    # Decision explanation
    """<context>
Date: {date}
Current stock: {stock} loaves
Day of week: {dow}
Weather: {weather}
Recent sales: {recent_sales}
</context>
<think>
Step 1: Calculate days of inventory
Days = {stock} / avg_daily_sales = {days:.1f} days

Step 2: Check thresholds
{threshold_check}

Step 3: Consider external factors
{factors}

Step 4: Make decision
{decision_logic}
</think>
<decision>Order {order} loaves</decision>""",
]

# Domain knowledge snippets
DOMAIN_KNOWLEDGE = [
    "Packaged sandwich bread has a 12-day shelf life from production.",
    "Orders have a 4-day lead time - they cannot be modified once baked.",
    "FIFO (First In, First Out) selling ensures oldest bread sells first.",
    "Summer months typically see 1-2 loaves/day sales.",
    "Winter holidays can spike sales to 3-4 loaves/day.",
    "Weekend sales are generally higher than weekdays.",
    "Rainy weather slightly reduces foot traffic and sales.",
    "Target stock range is 7-15 loaves to balance availability and waste.",
    "Stock above 20 triggers order stop to prevent overstocking.",
    "Stock below 5 triggers emergency maximum order of 10 loaves.",
    "The MLP neural network has 3,107 parameters.",
    "MLP outputs three discrete actions: 0, 5, or 10 loaves.",
    "Inference time is microseconds, enabling real-time decisions.",
    "Return rate below 5% is considered excellent for 12-day bread.",
    "Stockout rate below 2% indicates good availability.",
]

# Conversation patterns
CONVERSATIONS = [
    ("What's the current stock level?", "The current stock is {stock} loaves."),
    ("When was the last delivery?", "The last delivery was {days} days ago on {date}."),
    ("How many loaves did we sell today?", "Today's sales were {sales} loaves."),
    ("What's our waste rate this month?", "This month's waste rate is {rate:.1f}%, with {returns} loaves returned."),
    ("Should I order more bread?", "Based on current stock of {stock} and sales trends, {recommendation}."),
    ("Why is stock so low?", "Stock dropped to {stock} due to {reason}."),
    ("When is the next delivery?", "The next scheduled delivery is in {days} days on {date}."),
    ("How's the MLP performing?", "The MLP is performing well with {rate:.1f}% waste rate over {period}."),
]


def generate_order_reasoning():
    """Generate ordering decision with reasoning."""
    stock = random.randint(1, 25)
    sales = random.uniform(1.0, 3.0)
    days = stock / sales

    if stock < 5:
        order = 10
        reasoning = "Stock is critically low. Must order maximum."
    elif stock > 20:
        order = 0
        reasoning = "Stock is too high. Skip this order to prevent waste."
    elif days < 4:
        order = 10
        reasoning = "Days of inventory is low. Order maximum."
    elif days < 7:
        order = 5
        reasoning = "Stock is adequate but could use replenishment."
    elif days > 12:
        order = 0
        reasoning = "Plenty of inventory. No order needed."
    else:
        order = 5
        reasoning = "Moderate stock levels. Standard order."

    return REASONING_TEMPLATES[0].format(
        stock=stock, sales=f"{sales:.1f}", days=days,
        reasoning=reasoning, order=order
    )


def generate_analysis():
    """Generate stock analysis with thinking."""
    stock = random.randint(5, 20)
    sales = random.randint(1, 3)
    order = random.choice([0, 5, 10])
    day = random.choice(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])
    weather = random.choice(["sunny", "cloudy", "rainy", "cold"])
    day_type = random.choice(["weekday", "weekend", "holiday"])

    if order == 10:
        analysis = "- Stock was below optimal range\n- High demand expected"
        explanation = "stock levels were low and demand was expected to be strong"
    elif order == 0:
        analysis = "- Stock was adequate\n- No immediate replenishment needed"
        explanation = "existing inventory was sufficient for expected demand"
    else:
        analysis = "- Stock was moderate\n- Standard replenishment recommended"
        explanation = "a standard order maintains optimal inventory levels"

    return REASONING_TEMPLATES[1].format(
        order=order, day=day, stock=stock, sales=sales,
        weather=weather, day_type=day_type, analysis=analysis, explanation=explanation
    )


def generate_training_corpus(num_samples: int = 5000) -> str:
    """Generate full training corpus."""
    corpus = []

    # Add domain knowledge
    corpus.extend(DOMAIN_KNOWLEDGE * 20)  # Repeat for emphasis

    # Generate reasoning examples
    for _ in range(num_samples // 3):
        corpus.append(generate_order_reasoning())

    for _ in range(num_samples // 3):
        corpus.append(generate_analysis())

    # Add conversations
    for q, a in CONVERSATIONS * 50:
        stock = random.randint(5, 20)
        sales = random.randint(1, 3)
        returns = random.randint(0, 3)
        rate = random.uniform(0.1, 5.0)

        filled_q = q
        filled_a = a.format(
            stock=stock, sales=sales, returns=returns, rate=rate,
            days=random.randint(1, 7), date="2025-01-15",
            recommendation="I recommend ordering 5 loaves" if stock < 10 else "stock is adequate",
            reason="higher than expected weekend sales", period="the past 30 days"
        )
        corpus.append(f"User: {filled_q}\nAssistant: {filled_a}")

    # Shuffle
    random.shuffle(corpus)

    return "\n\n".join(corpus)


def main():
    # Use script's directory for data folder
    script_dir = Path(__file__).parent
    output_dir = script_dir / "data"
    output_dir.mkdir(parents=True, exist_ok=True)

    output_file = output_dir / "training_corpus.txt"

    print("Generating training corpus...")
    corpus = generate_training_corpus(5000)

    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(corpus)

    print(f"Generated {len(corpus):,} characters")
    print(f"Saved to: {output_file}")

    # Preview
    print("\n--- Sample ---")
    print(corpus[:1000])
    print("...")


if __name__ == "__main__":
    main()
