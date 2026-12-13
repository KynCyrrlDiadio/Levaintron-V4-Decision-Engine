#!/usr/bin/env python3
"""
Autonomous Ordering Agent - AI Decision Engine
Fully autonomous grocery ordering system using Groq AI + real-time inventory
"""

import sys
import os
from pathlib import Path

# Add Application_env directory to path (grandparent of this file)
app_env_dir = Path(__file__).resolve().parent.parent.parent
if str(app_env_dir) not in sys.path:
    sys.path.insert(0, str(app_env_dir))

# Import from qwen_manager module (uses __init__.py)
#from qwen_manager import GroqOrchestrator, DatabaseTools, OrderTools
from ..Orchestrator import
from .Application_env.qwen_manager import OrderTools

# Import from current directory
from ai_decision_tools import get_inventory_tools_for_groq
import json


class AutonomousOrderingAgent:
    """Autonomous AI agent that makes ordering decisions independently"""

    def __init__(self, store_id='70012004', store_name='MARKET DEMO'):
        """
        Initialize autonomous agent

        Args:
            store_id: Store identifier (default: Market Demo)
            store_name: Store name for display
        """
        self.store_id = store_id
        self.store_name = store_name

        print(f"\n🤖 Initializing Autonomous Ordering Agent for {store_name}...")

        # Initialize Groq orchestrator
        self.orchestrator = Orchestrator
        #self.orchestrator = GroqOrchestrator(model='openai/gpt-oss-120b')

        # Initialize DatabaseTools (uses PostgreSQL via get_database())
        db_tools = DatabaseTools()
        order_tools = OrderTools(db_tools)

        # Register date/time tools
        self.orchestrator.register_tool(
            'get_current_date',
            'Get current date and time',
            {},
            db_tools.get_current_date
        )

        self.orchestrator.register_tool(
            'calculate_date_offset',
            'Calculate days from today to a target date',
            {'target_date': 'str - Target date (e.g., "November 5", "Nov 8", "2025-11-05")'},
            db_tools.calculate_date_offset
        )

        # Register product database tools
        self.orchestrator.register_tool(
            'query_product',
            'Look up product information by ID',
            {'product_id': 'str - Product ID to look up'},
            db_tools.query_product
        )

        self.orchestrator.register_tool(
            'search_products',
            'Search for products by name',
            {
                'search_term': 'str - Search term to find products',
                'limit': 'int - Maximum results to return (default: 10)'
            },
            db_tools.search_products
        )

        # Register inventory analysis tools
        inventory_tools = get_inventory_tools_for_groq()

        for tool_name, tool_info in inventory_tools.items():
            self.orchestrator.register_tool(
                tool_name,
                tool_info['description'],
                tool_info['parameters'],
                tool_info['function']
            )

        # Register ordering tools
        self.orchestrator.register_tool(
            'calculate_order',
            'Calculate order quantity for a product',
            {
                'product_id': 'str - Product ID',
                'num_trays': 'float - Number of trays to order (default: 1)'
            },
            order_tools.calculate_order
        )

        self.orchestrator.register_tool(
            'place_order_on_hub',
            'Place an order on orderhub.example (tray factor mode)',
            {
                'product_id': 'str - Product ID to order',
                'num_trays': 'float - Number of trays to order',
                'date_offset': 'int - Days from today for delivery (0=today, 1=tomorrow, etc.)'
            },
            order_tools.place_order_on_hub
        )

        self.orchestrator.register_tool(
            'place_order_by_units',
            'Place an order by individual units (exact quantity mode, bypasses tray factors)',
            {
                'product_id': 'str - Product ID to order',
                'num_units': 'int - Exact number of units to order',
                'date_offset': 'int - Days from today for delivery (0=today, 1=tomorrow, etc.)'
            },
            order_tools.place_order_by_units
        )

        # Register store management tool
        self.orchestrator.register_tool(
            'switch_store',
            'Switch to a different store for ordering',
            {
                'store_identifier': 'str - Store ID or name (e.g., "70012004" for Market Demo)'
            },
            order_tools.switch_store
        )

        # Register scraper tool
        self.orchestrator.register_tool(
            'scrape_committed_orders',
            'Scrape committed/greyed orders from orderhub.example for a product (read future committed sales)',
            {
                'product_id': 'str - Product ID to scrape (e.g., "500103")',
                'store_id': 'str - Store ID (default: "70012004" = Market Demo)',
                'days_filter': 'str - Comma-separated day names (default: "Thursday,Friday"), examples: "Monday,Tuesday" or "Friday" or "" for all'
            },
            order_tools.scrape_committed_orders
        )

        # Create agent session
        self.session_id = f"autonomous_{store_id}"
        self.orchestrator.create_session(self.session_id)

        # Initialize AI identity with a system-level message
        identity_prompt = f"""SYSTEM INITIALIZATION: You are the Autonomous Ordering Agent powered by Groq AI for {self.store_name} (Store ID: {self.store_id}).

Your role: Make intelligent ordering decisions based on real-time inventory data (1,200+ tokenized products with FIFO expiration tracking).

Decision criteria: CRITICAL (out of stock), HIGH (>50% expiring in 3 days), MEDIUM (<3.5 days coverage), LOW (<7 days coverage).

When asked who you are, respond: "I'm the Autonomous Ordering Agent powered by Groq AI for {self.store_name}."

Acknowledge this initialization with: "Ready. Autonomous Ordering Agent for {self.store_name} online." """

        # Send initialization message (AI will internalize its identity)
        self.orchestrator.chat(self.session_id, identity_prompt)

        print(f"✅ Agent initialized with {len(self.orchestrator.tool_registry.tools)} tools")

    def run_daily_analysis(self) -> str:
        """
        Run daily autonomous inventory analysis and ordering

        Returns:
            AI's analysis and recommendations
        """
        print("\n" + "=" * 70)
        print(f"🔍 DAILY AUTONOMOUS ANALYSIS - {self.store_name}")
        print("=" * 70)

        prompt = f"""Today's task: Perform autonomous inventory analysis and ordering for {self.store_name}.

**Your Mission:**
1. Get the ordering summary to see what needs to be ordered today
2. Analyze products by urgency (CRITICAL, HIGH, MEDIUM, LOW)
3. For each CRITICAL or HIGH priority product:
   - Check current stock levels
   - Review expiration dates (FIFO priority)
   - Calculate recommended order quantity
4. Provide a clear ordering plan with specific products and quantities

**Decision Criteria:**
- CRITICAL: Out of stock → Order immediately
- HIGH: >50% of stock expiring in 3 days → Order fresh stock
- MEDIUM/LOW: Consider ordering if coverage < 7 days

**Output Format:**
- Priority-ranked list of products to order
- Recommended quantities for each
- Reasoning for each decision
- Total units to order today

Start by calling get_ordering_summary to see the current situation."""

        response = self.orchestrator.chat(self.session_id, prompt)

        return response

    def analyze_specific_product(self, product_id: str) -> str:
        """
        Get AI analysis for a specific product

        Args:
            product_id: Product to analyze

        Returns:
            AI's analysis
        """
        prompt = f"""Analyze product {product_id} and tell me:
1. Current stock level
2. Expiration dates breakdown
3. Whether we should order more
4. If yes, how much to order

Use the inventory tools to get real-time data."""

        response = self.orchestrator.chat(self.session_id, prompt)
        return response

    def get_expiring_products_report(self, days: int = 3) -> str:
        """
        Get report on products expiring soon

        Args:
            days: Days threshold (default: 3)

        Returns:
            AI's report
        """
        prompt = f"""Generate a report on products expiring in the next {days} days.

For each product:
- Product name and ID
- How many units are expiring
- When they expire
- Recommendation on what to do

Use get_expiring_products with days_threshold={days}."""

        response = self.orchestrator.chat(self.session_id, prompt)
        return response

    def interactive_mode(self):
        """Run agent in interactive Q&A mode"""
        print("\n" + "=" * 70)
        print(f"💬 AUTONOMOUS AGENT - INTERACTIVE MODE ({self.store_name})")
        print("=" * 70)
        print("\nAsk me anything about inventory, ordering, or let me run autonomous analysis.")
        print("Commands:")
        print("  • 'analyze' - Run daily autonomous analysis")
        print("  • 'expiring' - Show products expiring soon")
        print("  • 'quit' - Exit")
        print("=" * 70)

        while True:
            user_input = input("\n🧑 You: ").strip()

            if user_input.lower() in ['quit', 'exit', 'q']:
                print("\n👋 Shutting down autonomous agent...")
                break

            if user_input.lower() == 'analyze':
                response = self.run_daily_analysis()
            elif user_input.lower() == 'expiring':
                response = self.get_expiring_products_report()
            else:
                response = self.orchestrator.chat(self.session_id, user_input)

            print(f"\n🤖 AI Agent: {response}")


def main():
    """Main entry point for autonomous agent"""

    print("""
╔══════════════════════════════════════════════════════════════════╗
║                                                                  ║
║         🤖 AUTONOMOUS ORDERING AGENT - AI DECISION ENGINE        ║
║                                                                  ║
║     Intelligent grocery ordering using Groq AI + FIFO inventory  ║
║                                                                  ║
╚══════════════════════════════════════════════════════════════════╝
""")

    # Check for Groq API key
    if not os.getenv('GROQ_API_KEY'):
        print("❌ ERROR: GROQ_API_KEY environment variable not set!")
        print("\nGet your FREE API key at: https://console.groq.com/keys")
        print("Then set it: export GROQ_API_KEY='your_key_here'")
        return

    # Initialize agent
    agent = AutonomousOrderingAgent(
        store_id='70012004',
        store_name='MARKET DEMO'
    )

    # Check command line args
    if len(sys.argv) > 1:
        command = sys.argv[1].lower()

        if command == 'analyze':
            print("\n🚀 Running autonomous daily analysis...\n")
            result = agent.run_daily_analysis()
            print(f"\n{result}")

        elif command == 'expiring':
            days = int(sys.argv[2]) if len(sys.argv) > 2 else 3
            print(f"\n🚀 Checking products expiring in {days} days...\n")
            result = agent.get_expiring_products_report(days)
            print(f"\n{result}")

        elif command.isdigit():
            # Analyze specific product
            product_id = command
            print(f"\n🚀 Analyzing product {product_id}...\n")
            result = agent.analyze_specific_product(product_id)
            print(f"\n{result}")

        else:
            print(f"❌ Unknown command: {command}")
            print("\nUsage:")
            print("  python3 autonomous_agent.py analyze    - Run daily analysis")
            print("  python3 autonomous_agent.py expiring   - Show expiring products")
            print("  python3 autonomous_agent.py <product>  - Analyze specific product")
            print("  python3 autonomous_agent.py            - Interactive mode")

    else:
        # Interactive mode
        agent.interactive_mode()


if __name__ == '__main__':
    main()
