#!/usr/bin/env python3
"""
AI Manager CLI Chat Interface
Interactive chat with AI (Qwen or OpenAI) as the ordering system manager
"""

import sys
import os

sys.path.insert(0,
os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uuid
from datetime import datetime
from Application_env.ai_orchestrator.agent_tools import DatabaseTools, OrderTools, CatalogTools
# ============================================================
# CONFIGURATION: Choose your LLM backend
# ============================================================
LLM_BACKEND = os.getenv('LLM_BACKEND', 'qwen').lower()  # 'qwen', 'openai', 'gemini', or 'groq'

# Model selection
QWEN_MODEL = 'qwen2.5:7b-instruct'  # Local Ollama model
OPENAI_MODEL = 'gpt-4o-mini'  # Options: gpt-4o-mini, gpt-4o, gpt-3.5-turbo
GEMINI_MODEL = 'gemini-2.0-flash-exp'  # Options: gemini-2.0-flash-exp, gemini-1.5-flash, gemini-1.5-pro
GROQ_MODEL = 'openai/gpt-oss-120b'  # Options: openai/gpt-oss-120b (OpenAI-compatible), llama-3.3-70b-versatile, mixtral-8x7b-32768

# ============================================================

if LLM_BACKEND == 'openai':
    from Application_env.ai_orchestrator import GroqOrchestrator as Orchestrator
elif LLM_BACKEND == 'gemini':
    from Application_env.ai_orchestrator import GroqOrchestrator as Orchestrator
elif LLM_BACKEND == 'groq':
    from Application_env.ai_orchestrator import GroqOrchestrator as Orchestrator
else:
    from Application_env.ai_orchestrator import QwenOrchestrator as Orchestrator


def setup_tools(orchestrator):
    """Register all tools with the orchestrator"""

    db_tools = DatabaseTools()
    order_tools = OrderTools(db_tools)
    catalog_tools = CatalogTools()  # New: For working with parsed catalogs

    # Register current date tool
    orchestrator.register_tool(
        name='get_current_date',
        description='Get today\'s current date and day of week.',
        parameters={},
        function=db_tools.get_current_date
    )

    # Register date offset calculation tool
    orchestrator.register_tool(
        name='calculate_date_offset',
        description='Calculate the number of days from today to a target date. Use this BEFORE placing orders to get the correct date_offset.',
        parameters={'target_date': 'string - target date like "October 30", "Nov 8", or "2025-10-30"'},
        function=db_tools.calculate_date_offset
    )

    # Register database query tool
    orchestrator.register_tool(
        name='query_product',
        description='Look up product information by product ID',
        parameters={'product_id': 'string - the product ID to look up'},
        function=db_tools.query_product
    )

    # Register product search tool
    orchestrator.register_tool(
        name='search_products',
        description='Search for products by name (partial match)',
        parameters={'search_term': 'string - text to search for', 'limit': 'int - max results (default 10)'},
        function=db_tools.search_products
    )

    # Register database stats tool
    orchestrator.register_tool(
        name='get_database_stats',
        description='Get statistics about the product database',
        parameters={},
        function=db_tools.get_database_stats
    )

    # Register order calculation tool
    orchestrator.register_tool(
        name='calculate_order',
        description='Calculate order quantity based on tray factor',
        parameters={'product_id': 'string - product ID', 'num_trays': 'int - number of trays to order (default 1)'},
        function=order_tools.calculate_order
    )

    # Register catalog preview tool
    orchestrator.register_tool(
        name='preview_catalog_orders',
        description='Preview orders for an entire catalog JSON file',
        parameters={'catalog_path': 'string - path to catalog JSON file',
                    'num_trays': 'int - trays per product (default 1)'},
        function=order_tools.preview_catalog_orders
    )

    # Register orderhub.example placement tool (tray-based)
    orchestrator.register_tool(
        name='place_order_on_hub',
        description='Place an order on orderhub.example for a specific product using TRAY FACTORS. Uses Selenium to navigate and edit ADJ cells. IMPORTANT: date_offset MUST be an integer representing days from today.',
        parameters={
            'product_id': 'string - product SKU/ID',
            'num_trays': 'int - number of trays to order (default 1, converts to units using tray factor)',
            'date_offset': 'int - MUST BE INTEGER - days from today (0=today, 1=tomorrow, 2=in 2 days, 3=in 3 days, etc. Default 0). Calculate the number of days between today and the target date.'
        },
        function=order_tools.place_order_on_hub
    )

    # Register individual unit ordering tool (bypasses tray factors)
    orchestrator.register_tool(
        name='place_order_by_units',
        description='Place an order on orderhub.example using INDIVIDUAL UNITS (pieces), bypassing tray factor calculations. Use this when you need exact quantities that do not match tray factors. IMPORTANT: date_offset MUST be an integer.',
        parameters={
            'product_id': 'string - product SKU/ID',
            'num_units': 'int - exact number of individual units/pieces to order (e.g., 15 pieces)',
            'date_offset': 'int - MUST BE INTEGER - days from today (0=today, 1=tomorrow, etc. Default 0)'
        },
        function=order_tools.place_order_by_units
    )

    # Register store listing tool
    orchestrator.register_tool(
        name='list_available_stores',
        description='List all available stores with their IDs and names. Use this when the user wants to see which stores are available for ordering.',
        parameters={},
        function=order_tools.list_available_stores
    )

    # Register store switching tool
    orchestrator.register_tool(
        name='switch_store',
        description='Switch to a different store in orderhub.example. Can accept either store ID (e.g., "70012001") or store name (e.g., "GROCERY DEMO EASTFIELD" or "MARKET DEMO"). Use list_available_stores to see all options.',
        parameters={
            'store_identifier': 'string - either store ID or store name (partial matches work, e.g., "MARKET DEMO" or "Burger Joint NORTHFIELD")'
        },
        function=order_tools.switch_store
    )

    # ============================================================
    # CATALOG TOOLS - For working with parsed PDF catalogs
    # ============================================================

    # Register catalog loading tool
    orchestrator.register_tool(
        name='load_catalog',
        description='Load a parsed catalog JSON file (created by parse_catalog_local.py). This allows you to access catalog data for ordering decisions.',
        parameters={
            'catalog_path': 'string - path to the parsed catalog JSON file (e.g., "catalog_parsed_20251029_123456.json")'
        },
        function=catalog_tools.load_catalog
    )

    # Register catalog products listing tool
    orchestrator.register_tool(
        name='get_catalog_products',
        description='Get products from the loaded catalog. Can filter by banner and limit results.',
        parameters={
            'banner': 'string - optional store banner to filter by (e.g., "GROCERY DEMO", "MARKET DEMO")',
            'limit': 'int - maximum number of products to return (default 50)'
        },
        function=catalog_tools.get_catalog_products
    )

    # Register catalog search tool
    orchestrator.register_tool(
        name='search_catalog_products',
        description='Search catalog products by feature name or product ID.',
        parameters={
            'search_term': 'string - text to search for in product names or IDs'
        },
        function=catalog_tools.search_catalog_products
    )

    # Register catalog info tool
    orchestrator.register_tool(
        name='get_catalog_info',
        description='Get metadata and statistics about the currently loaded catalog (total products, SKUs, banners, date ranges).',
        parameters={},
        function=catalog_tools.get_catalog_info
    )


def main():
    """Main chat loop"""

    print("=" * 70)
    print("🤖 AI MANAGER - Automated Ordering System")
    print("=" * 70)

    # Display backend selection
    if LLM_BACKEND == 'openai':
        print(f"\n⚡ Backend: OpenAI ({OPENAI_MODEL})")
        print("💨 Fast mode - 10-20x faster responses!")
        try:
            orchestrator = Orchestrator(model=OPENAI_MODEL)
        except ValueError as e:
            print(f"\n❌ Error: {e}")
            print("\nTo use OpenAI backend, set your API key:")
            print("  export OPENAI_API_KEY='sk-...'")
            print("\nOr switch to Groq (free & fast):")
            print("  export LLM_BACKEND='groq'")
            print("\nOr switch to local Qwen:")
            print("  export LLM_BACKEND='qwen'")
            return
    elif LLM_BACKEND == 'gemini':
        print(f"\n🌟 Backend: Google Gemini ({GEMINI_MODEL})")
        print("🆓 100% FREE - 1M requests/day!")
        print("⚡ Lightning fast responses!")
        try:
            orchestrator = Orchestrator(model=GEMINI_MODEL)
        except ValueError as e:
            print(f"\n❌ Error: {e}")
            print("\nTo use Gemini backend, set your API key:")
            print("  export GOOGLE_API_KEY='your-key-here'")
            print("\nGet your FREE API key at: https://ai.google.dev/")
            print("\nOr switch to Groq (free & fast):")
            print("  export LLM_BACKEND='groq'")
            return
    elif LLM_BACKEND == 'groq':
        print(f"\n⚡ Backend: Groq ({GROQ_MODEL})")
        print("🆓 100% FREE - Ultra-fast inference!")
        print("🚀 Industry-leading speed!")
        try:
            orchestrator = Orchestrator(model=GROQ_MODEL)
            # Show daily usage summary (Groq has built-in usage tracking)
            if hasattr(orchestrator, 'usage_tracker'):
                print(f"\n{orchestrator.usage_tracker.get_daily_summary()}")
        except ValueError as e:
            print(f"\n❌ Error: {e}")
            print("\nTo use Groq backend, set your API key:")
            print("  export GROQ_API_KEY='gsk_...'")
            print("\nGet your FREE API key at: https://console.groq.com/keys")
            print("\nOr switch to local Qwen:")
            print("  export LLM_BACKEND='qwen'")
            return
    else:
        print(f"\n🏠 Backend: Local Qwen ({QWEN_MODEL})")
        print("🔒 Privacy mode - no internet required")
        orchestrator = Orchestrator(model=QWEN_MODEL)

    # Setup tools
    print("📦 Registering tools...")
    setup_tools(orchestrator)

    # Create session
    session_id = f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    orchestrator.create_session(session_id)

    print(f"\n✅ Session created: {session_id}")
    print("\n" + "=" * 70)
    print("💬 Chat Interface Ready!")
    print("=" * 70)
    print("\nYou can ask the AI to:")
    print("  - Look up product information")
    print("  - Search for products")
    print("  - Calculate order quantities")
    print("  - Place orders on orderhub.example")
    print("  - Switch between 34 stores")
    print("  - Calculate date offsets")
    print("\nType 'quit' or 'exit' to end the session.")
    print("=" * 70 + "\n")

    # Chat loop
    while True:
        try:
            user_input = input("You: ").strip()

            if not user_input:
                continue

            if user_input.lower() in ['quit', 'exit', 'bye']:
                print("\n👋 Goodbye!")
                break

            # Process with AI
            print()  # Blank line for readability
            response = orchestrator.chat(session_id, user_input)

            print(f"\n💬 AI Manager: {response}\n")
            print("-" * 70 + "\n")

        except KeyboardInterrupt:
            print("\n\n👋 Session interrupted. Goodbye!")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}\n")
            continue


if __name__ == "__main__":
    main()
