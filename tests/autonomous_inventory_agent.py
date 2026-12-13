#!/usr/bin/env python3
"""
Autonomous Ordering Agent - AI Decision Engine
Fully autonomous grocery ordering system using a local Ollama model (default qwen3.8:27b) + real-time inventory
"""

import sys
import os

sys.path.insert(0,
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uuid
from datetime import datetime
from Application_env.ai_orchestrator.agent_tools import DatabaseTools, OrderTools, CatalogTools
from Application_env.ai_orchestrator.orchestrator import QwenOrchestrator as Orchestrator
from Application_env.ai_orchestrator.database_crumbs.Autonomous_Inventory.config import get_database

# ai_decision_tools / enhanced_generate_tokens live in Autonomous_Inventory and use flat imports
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                'Application_env', 'ai_orchestrator', 'database_crumbs', 'Autonomous_Inventory'))
from ai_decision_tools import get_inventory_tools_for_groq
import json
from Application_env.ai_orchestrator.database_crumbs.Autonomous_Inventory.config import generate_baseline_id
from enhanced_generate_tokens import generate_tokens_from_physical_count
from Application_env.ai_orchestrator.mlp_decision_tools import get_mlp_tools_for_agent
from Application_env.ai_orchestrator.mlp_powered_ordering import register_mlp_ordering_tools

class ConfirmationRequired(Exception):
    """Raised when a tool requires user confirmation"""
    pass

def require_confirmation(tool_name, params, tool_func):
    """Wrapper that requires user confirmation before executing sensitive tools"""

    # Auto-correct obviously wrong dates (Qwen sometimes hallucinates 2023 dates)
    if 'count_date' in params:
        date_str = str(params['count_date'])
        # If it's a date from the past (before 2025), default to today
        if date_str.startswith('202') and date_str < '2025':
            print(f"⚠️  Auto-correcting old date {date_str} to 'today'")
            params['count_date'] = 'today'

    print(f"\n⚠️  CONFIRMATION REQUIRED")
    print(f"Tool: {tool_name}")
    print(f"Parameters: {json.dumps(params, indent=2)}")
    confirm = input("Execute this action? (yes/no): ").strip().lower()
    if confirm in ['yes', 'y']:
        return tool_func(**params)
    else:
        return {"success": False, "cancelled": True, "message": "Action cancelled by user"}


# Model shortcuts for --model. Timings: 4-tool order flow on this box, 2026-12-03.
MODEL_ALIASES = {
    'fast': 'hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q2_K_XL',  # 10 GB, fits one 16 GB GPU, ~16 s
    'quality': 'qwen3.8:27b',                             # Q4_K_M 17 GB, spills to CPU on one GPU, ~25 s
    'tiny': 'qwen2.5:7b-instruct',                        # ~4 s, but got the delivery date wrong in testing
}

# Tools that write to the real HUB grid. Blocked unless the agent is started with --live.
HUB_DIRECT_WRITE_TOOLS = ('place_order_on_hub', 'place_order_by_units', 'submit_pending_orders')
# MLP pipeline tools write to HUB unless dry_run=True; forced to dry_run without --live.
HUB_DRY_RUNNABLE_TOOLS = ('mlp_pipeline_run', 'mlp_auto_order', 'mlp_batch_order')


class AutonomousOrderingAgent:
    """Autonomous AI agent that makes ordering decisions independently"""

    def __init__(self, store_id='70012004', store_name='MARKET DEMO', model=None, live=False, think=None):
        """
        Initialize autonomous agent

        Args:
            store_id: Store identifier (default: Market Demo)
            store_name: Store name for display
        """
        self.store_id = store_id
        self.store_name = store_name
        # Clear SQLite session history (not just JSON file)
        # Session ID for SQLite-based history
        self.session_id = f"autonomous_{store_id}"
        self.protected_tools = []  # Initialize protected tools list
        self.live = live  # False = no HUB writes possible from this session

        print(f"\n🤖 Initializing Autonomous Ordering Agent for {store_name}...")

        # Initialize Qwen orchestrator (local inference)
        self.orchestrator = Orchestrator(model=model, think=think)

        # Clear previous session history from SQLite for clean start
        self.orchestrator.clear_session(self.session_id)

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

        self.orchestrator.register_tool(
            'submit_pending_orders',
            'Submit all pending order changes on orderhub.example: clicks the green submit button and confirms both '
            'dialogs. Call this AFTER place_order_on_hub / place_order_by_units to finalise the order.',
            {},
            order_tools.submit_pending_orders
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

        # Register physical count tool (PROTECTED - requires confirmation)
        self.orchestrator.register_tool(
            'add_physical_count',
            '⚠️ PROTECTED TOOL - ONLY use when user EXPLICITLY asks to record inventory count. Add a physical inventory count for a product.',
            {
                'product_id': 'str - Product ID (e.g., "500103")',
                'quantity': 'int - Number of units counted on shelf',
                'count_date': 'str - Date of count (YYYY-MM-DD) or "today" for current date'
            },
            self._add_physical_count_protected  # Use protected version
        )


        # Register token generation tool (PROTECTED - requires confirmation)
        self.orchestrator.register_tool(
            'generate_tokens',
            '⚠️ PROTECTED TOOL - Generate product tokens from latest physical count. Creates individual FIFO tokens with expiration dates.',
            {
                'shelf_life_days': 'int - Days until products expire (default: 12)',
                'process_returns': 'bool - Whether to subtract returns (default: False)',
                'returns_date': 'str - Date of returns invoice (YYYY-MM-DD), only if process_returns is True'
            },
            self._generate_tokens_protected
        )

        # ==================== TOKEN EXPLORER TOOLS ====================

        self.orchestrator.register_tool(
            'view_all_tokens',
            'View all tokens in the FIFO inventory system with basic info',
            {'limit': 'int - Maximum tokens to display (default: 50)'},
            self._view_all_tokens
        )

        self.orchestrator.register_tool(
            'view_tokens_by_product',
            'View all tokens for a specific product with status summary',
            {'product_id': 'str - Product ID to view tokens for'},
            self._view_tokens_by_product
        )

        self.orchestrator.register_tool(
            'view_tokens_by_expiry',
            'View all tokens expiring on a specific date',
            {'expiry_date': 'str - Expiration date (YYYY-MM-DD)'},
            self._view_tokens_by_expiry
        )

        self.orchestrator.register_tool(
            'view_tokens_by_status',
            'View all tokens with a specific status (in_stock, returned, sold, expired)',
            {'status': 'str - Token status to filter by'},
            self._view_tokens_by_status
        )

        self.orchestrator.register_tool(
            'view_fifo_comparison',
            'Compare oldest vs newest tokens to understand FIFO priority',
            {'limit': 'int - Number of tokens per group (default: 20)'},
            self._view_fifo_comparison
        )

        self.orchestrator.register_tool(
            'view_expiry_summary',
            'View summary of all tokens grouped by expiration date with status counts',
            {},
            self._view_expiry_summary
        )

        # ==================== INVENTORY QUERY TOOLS ====================

        self.orchestrator.register_tool(
            'get_zero_stock_products',
            'List all products with zero inventory - shows what needs to be stocked',
            {},
            self._get_zero_stock_products
        )

        self.orchestrator.register_tool(
            'get_physical_counts_summary',
            'Get summary of physical inventory counts by date',
            {'count_date': 'str - Optional date (YYYY-MM-DD), omit for recent counts'},
            self._get_physical_counts_summary
        )

        self.orchestrator.register_tool(
            'export_inventory_csv',
            'Export current inventory to a CSV file for spreadsheet analysis',
            {},
            self._export_inventory_csv
        )

        # Process returns (PROTECTED - requires confirmation)
        self.orchestrator.register_tool(
            'process_returns',
            'Process returns by marking oldest tokens as returned (FIFO). Removes items from inventory immediately.',
            {
                'product_id': 'str - The product ID to process returns for',
                'quantity': 'int - Number of units to mark as returned (oldest first)'
            },
            self._process_returns
        )

        # Add to protected tools list
        self.protected_tools.append('process_returns')



        # Register list stores tool
        self.orchestrator.register_tool(
            'list_available_stores',
            'List all available stores for ordering',
            {},
            order_tools.list_available_stores
        )


        # ==================== MLP DECISION ENGINE TOOLS ====================

        mlp_tools = get_mlp_tools_for_agent()
        for tool_name, tool_info in mlp_tools.items():
            self.orchestrator.register_tool(
                tool_name,
                tool_info['description'],
                tool_info['parameters'],
                tool_info['function']
            )

        # MLP pipeline ordering tools (mlp_pipeline_run / mlp_auto_order / mlp_batch_order)
        register_mlp_ordering_tools(self.orchestrator)

        # Guard every tool that can write to the real HUB grid
        self._guard_hub_write_tools()

        # Create agent session
        self.orchestrator.create_session(self.session_id)

        # Initialize AI identity with a system-level message
        identity_prompt = f"""SYSTEM INITIALIZATION: You are CRUMBS, you are the Autonomous Ordering Agent for {self.store_name}.

        ABSOLUTE RULES:
        1. You have ZERO knowledge of inventory. ALL data must come from tool calls.
        2. **You do NOT know the current date. ALWAYS call get_current_date first if date is needed.**
        3. When user says "today", call get_current_date to get the actual date.
        4. When user asks about stock/inventory, you MUST respond with an ACTION block:
           ACTION: {{"tool": "get_current_stock", "parameters": {{"product_id": "..."}}}}
        5. Wait for OBSERVATION before answering.
        6. NEVER make up product names, stock levels, or dates.
        7. For ordering: run the full flow without asking: place the order, then submit_pending_orders.

        Ready. Autonomous Ordering Agent for {self.store_name} online.
        """

        # Send initialization message (AI will internalize its identity)
        #self.orchestrator.chat(self.session_id, identity_prompt) comment out for now so that it doesn't trigger AI on startup - wait for user input instead

        # Set system prompt without triggering response
        # self.orchestrator.set_system_prompt(self.session_id, identity_prompt)  Wrong no function or variable associated

        print(f"✅ Agent initialized with {len(self.orchestrator.tool_registry.tools)} tools")


    def _guard_hub_write_tools(self):
        """Wrap HUB-writing tools: blocked / forced dry_run by default, confirm-per-call with --live."""
        tools = self.orchestrator.tool_registry.tools

        def guard_direct(name, func):
            def wrapped(**params):
                if not self.live:
                    return {'success': False, 'blocked': True,
                            'message': f"{name} is disabled: agent is in READ-ONLY mode (no HUB writes). "
                                       f"Tell the user to restart with --live to place real orders."}
                return func(**params)  # --live: no per-call prompt, the agent runs the whole flow
            return wrapped

        def guard_dry_runnable(name, func):
            def wrapped(**params):
                if not self.live:
                    params['dry_run'] = True
                    result = func(**params)
                    if isinstance(result, dict):
                        result['note'] = 'READ-ONLY mode: forced dry_run=True, nothing was written to HUB.'
                    return result
                if 'dry_run' in params:
                    params['dry_run'] = str(params['dry_run']).lower() in ('true', '1')
                return func(**params)
            return wrapped

        for name in HUB_DIRECT_WRITE_TOOLS:
            if name in tools:
                tools[name].function = guard_direct(name, tools[name].function)
        for name in HUB_DRY_RUNNABLE_TOOLS:
            if name in tools:
                tools[name].function = guard_dry_runnable(name, tools[name].function)

        mode = "🔴 LIVE (HUB writes AND submits run with NO confirmation prompts)" if self.live \
            else "🟢 READ-ONLY (HUB writes blocked, MLP pipeline tools forced to dry_run)"
        print(f"🛡️  HUB write mode: {mode}")

    def _add_physical_count(self, product_id: str, quantity: int, count_date: str = 'today') -> dict:
        """Add a physical count to the database"""
        try:
            db = get_database()
        except Exception as e:
            return {"success": False, "error": f"Database connection failed: {str(e)}"}

        # Cast quantity to int (Qwen sometimes passes strings)
        try:
            quantity = int(quantity)
        except (ValueError, TypeError):
            return {"success": False, "error": f"Invalid quantity: {quantity} - must be a number"}

        # Handle date
        if count_date.lower() == 'today' or not count_date:
            count_date = datetime.now().strftime('%Y-%m-%d')

        # Generate baseline_id timestamp
        baseline_id = generate_baseline_id()

        # Get product name for confirmation
        try:
            db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s', (product_id,))
            result = db.cursor.fetchone()
        except Exception as e:
            db.close()
            return {"success": False, "error": f"Failed to query product: {str(e)}"}

        if not result:
            db.close()
            return {"success": False, "error": f"Product {product_id} not found in database"}

        product_name = result['product_name']
        store_id = self.store_id

        # Insert physical count
        try:
            count_id = db.insert_physical_count(
                product_id=product_id,
                store_id=store_id,
                quantity=quantity,
                count_date=count_date,
                count_method='ai_agent',
                baseline_id=baseline_id,
                notes=f"Added by Qwen AI agent"
            )
            db.conn.commit()  # Ensure commit happens
            db.close()

            return {
                "success": True,
                "product_id": product_id,
                "product_name": product_name,
                "quantity": quantity,
                "count_date": count_date,
                "baseline_id": baseline_id,
                "message": f"Recorded {quantity} units of {product_name} for {count_date}"
            }
        except Exception as e:
            try:
                db.conn.rollback()  # Rollback on failure
            except:
                pass
            db.close()
            return {"success": False, "error": f"Insert failed: {str(e)}"}


    def _add_physical_count_protected(self, product_id: str, quantity: int, count_date: str = 'today') -> dict:
        """Protected version - requires user confirmation"""
        params = {'product_id': product_id, 'quantity': quantity, 'count_date': count_date}
        return require_confirmation('add_physical_count', params, self._add_physical_count)

    def _generate_tokens(self, shelf_life_days: int = 12, process_returns: bool = False,
                         returns_date: str = None) -> dict:
        """Generate tokens from the latest physical count baseline"""
        from Application_env.ai_orchestrator.database_crumbs.Autonomous_Inventory.config import CURRENT_BASELINE_DATE, \
            STORE_ID, get_latest_baseline_id, get_database

        try:
            db = get_database()
            latest_baseline = get_latest_baseline_id(db)
            db.close()

            if not latest_baseline:
                return {"success": False, "error": "No baseline found in database. Add a physical count first."}

            # Import and call the function
            from Application_env.ai_orchestrator.database_crumbs.Autonomous_Inventory.enhanced_generate_tokens import \
                generate_tokens_from_physical_count

            generate_tokens_from_physical_count(
                count_date=CURRENT_BASELINE_DATE,
                store_id=STORE_ID,
                returns_date=returns_date if process_returns else None,
                shelf_life_days=shelf_life_days
            )

            return {
                "success": True,
                "baseline_id": latest_baseline,
                "shelf_life_days": shelf_life_days,
                "returns_processed": process_returns,
                "message": f"Tokens generated with {shelf_life_days}-day shelf life from baseline {latest_baseline}"
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _generate_tokens_protected(self, shelf_life_days: int = 12, process_returns: bool = False,
                                   returns_date: str = None) -> dict:
        """Protected version - requires user confirmation"""
        params = {'shelf_life_days': shelf_life_days, 'process_returns': process_returns, 'returns_date': returns_date}
        return require_confirmation('generate_tokens', params, self._generate_tokens)

    # ==================== TOKEN EXPLORER TOOLS ====================

    def _view_all_tokens(self, limit: int = 50) -> dict:
        """View all tokens with basic info"""
        try:
            db = get_database()
            db.cursor.execute(f'''
                SELECT 
                    t.token_id,
                    t.product_id,
                    p.product_name,
                    t.arrival_date::text as arrival_date,
                    t.expiration_date::text as expiration_date,
                    t.status,
                    t.consumed_date::text as consumed_date
                FROM product_tokens t
                LEFT JOIN products p ON t.product_id = p.product_id
                ORDER BY t.expiration_date, t.arrival_date
                LIMIT %s
            ''', (limit,))

            tokens = db.cursor.fetchall()

            # Get total count
            db.cursor.execute('SELECT COUNT(*) as count FROM product_tokens')
            total = db.cursor.fetchone()['count']
            db.close()

            # Format output for display
            print("\n" + "=" * 70)
            print(f"ALL TOKENS (showing first {limit})")
            print("=" * 70)
            print(f"\nToken ID                  Product         Arrival     Expiry      Status")
            print("-" * 85)

            for token in tokens:
                name = (token['product_name'][:12] + '...') if token['product_name'] and len(
                    token['product_name']) > 15 else (token['product_name'] or 'Unknown')
                print(
                    f"{token['token_id'][:25]:<25} {name:<15} {token['arrival_date']} {token['expiration_date']} {token['status']}")

            print(f"\nShowing {len(tokens)} of {total} total tokens")

            return {
                "success": True,
                "tokens_shown": len(tokens),
                "total_tokens": total,
                "message": f"Displayed {len(tokens)} of {total} tokens"
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _view_tokens_by_product(self, product_id: str) -> dict:
        """View all tokens for a specific product"""
        try:
            db = get_database()

            # Get product name
            db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s', (product_id,))
            product = db.cursor.fetchone()

            if not product:
                db.close()
                return {"success": False, "error": f"Product {product_id} not found"}

            # Get tokens
            db.cursor.execute('''
                              SELECT token_id,
                                     arrival_date::text as arrival_date, expiration_date::text as expiration_date, status,
                                     consumed_date::text as consumed_date, batch_id
                              FROM product_tokens
                              WHERE product_id = %s
                              ORDER BY expiration_date, arrival_date
                              ''', (product_id,))

            tokens = db.cursor.fetchall()

            # Status summary
            db.cursor.execute('''
                              SELECT status, COUNT(*) as count
                              FROM product_tokens
                              WHERE product_id = %s
                              GROUP BY status
                              ''', (product_id,))

            status_counts = {row['status']: row['count'] for row in db.cursor.fetchall()}
            db.close()

            # Display
            print("\n" + "=" * 70)
            print(f"TOKENS FOR: {product['product_name']} ({product_id})")
            print("=" * 70)

            print("\nStatus Summary:")
            for status, count in status_counts.items():
                print(f"  {status}: {count} tokens")

            print(f"\nToken ID                  Arrival     Expiry      Status")
            print("-" * 70)

            for token in tokens[:50]:  # Limit display
                print(
                    f"{token['token_id'][:25]:<25} {token['arrival_date']} {token['expiration_date']} {token['status']}")

            if len(tokens) > 50:
                print(f"\n... and {len(tokens) - 50} more tokens")

            print(f"\nTotal: {len(tokens)} tokens")

            return {
                "success": True,
                "product_id": product_id,
                "product_name": product['product_name'],
                "total_tokens": len(tokens),
                "status_summary": status_counts
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _view_tokens_by_expiry(self, expiry_date: str) -> dict:
        """View all tokens expiring on a specific date"""
        try:
            db = get_database()

            db.cursor.execute('''
                              SELECT t.token_id,
                                     t.product_id,
                                     p.product_name,
                                     t.arrival_date::text as arrival_date, t.status
                              FROM product_tokens t
                                       LEFT JOIN products p ON t.product_id = p.product_id
                              WHERE t.expiration_date = %s
                              ORDER BY t.product_id, t.arrival_date
                              ''', (expiry_date,))

            tokens = db.cursor.fetchall()

            # Status summary
            db.cursor.execute('''
                              SELECT status, COUNT(*) as count
                              FROM product_tokens
                              WHERE expiration_date = %s
                              GROUP BY status
                              ''', (expiry_date,))

            status_counts = {row['status']: row['count'] for row in db.cursor.fetchall()}
            db.close()

            # Display
            print("\n" + "=" * 70)
            print(f"TOKENS EXPIRING ON: {expiry_date}")
            print("=" * 70)

            if not tokens:
                print(f"\n❌ No tokens found expiring on {expiry_date}")
                return {"success": True, "expiry_date": expiry_date, "total_tokens": 0, "message": "No tokens found"}

            print("\nStatus Summary:")
            for status, count in status_counts.items():
                print(f"  {status}: {count} tokens")

            print(f"\nProduct      Product Name                Status")
            print("-" * 60)

            for token in tokens[:50]:
                name = (token['product_name'][:25] + '...') if token['product_name'] and len(
                    token['product_name']) > 28 else (token['product_name'] or 'Unknown')
                print(f"{token['product_id']:<12} {name:<28} {token['status']}")

            print(f"\nTotal: {len(tokens)} tokens")

            return {
                "success": True,
                "expiry_date": expiry_date,
                "total_tokens": len(tokens),
                "status_summary": status_counts
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _view_tokens_by_status(self, status: str) -> dict:
        """View all tokens with a specific status"""
        try:
            db = get_database()

            db.cursor.execute('''
                              SELECT t.product_id,
                                     p.product_name,
                                     t.arrival_date::text as arrival_date, t.expiration_date::text as expiration_date
                              FROM product_tokens t
                                       LEFT JOIN products p ON t.product_id = p.product_id
                              WHERE t.status = %s
                              ORDER BY t.expiration_date, t.arrival_date
                              ''', (status,))

            tokens = db.cursor.fetchall()
            db.close()

            # Display
            print("\n" + "=" * 70)
            print(f"TOKENS WITH STATUS: {status.upper()}")
            print("=" * 70)

            if not tokens:
                print(f"\n❌ No tokens found with status '{status}'")
                return {"success": True, "status": status, "total_tokens": 0}

            print(f"\nProduct      Product Name                Arrival     Expiry")
            print("-" * 70)

            for token in tokens[:50]:
                name = (token['product_name'][:25] + '...') if token['product_name'] and len(
                    token['product_name']) > 28 else (token['product_name'] or 'Unknown')
                print(f"{token['product_id']:<12} {name:<28} {token['arrival_date']} {token['expiration_date']}")

            if len(tokens) > 50:
                print(f"\n... and {len(tokens) - 50} more tokens")

            print(f"\nTotal: {len(tokens)} tokens")

            return {
                "success": True,
                "status": status,
                "total_tokens": len(tokens)
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _view_fifo_comparison(self, limit: int = 20) -> dict:
        """Compare oldest vs newest tokens (FIFO priority)"""
        try:
            db = get_database()

            # Oldest tokens
            db.cursor.execute('''
                              SELECT t.product_id,
                                     p.product_name,
                                     t.arrival_date::text as arrival_date, t.expiration_date::text as expiration_date
                              FROM product_tokens t
                                       LEFT JOIN products p ON t.product_id = p.product_id
                              WHERE t.status = 'in_stock'
                              ORDER BY t.arrival_date, t.expiration_date
                                  LIMIT %s
                              ''', (limit,))

            oldest = db.cursor.fetchall()

            # Newest tokens
            db.cursor.execute('''
                              SELECT t.product_id,
                                     p.product_name,
                                     t.arrival_date::text as arrival_date, t.expiration_date::text as expiration_date
                              FROM product_tokens t
                                       LEFT JOIN products p ON t.product_id = p.product_id
                              WHERE t.status = 'in_stock'
                              ORDER BY t.arrival_date DESC, t.expiration_date DESC
                                  LIMIT %s
                              ''', (limit,))

            newest = db.cursor.fetchall()
            db.close()

            # Display
            print("\n" + "=" * 70)
            print("OLDEST vs NEWEST TOKENS (In-Stock Only)")
            print("=" * 70)

            print(f"\n🕰️  OLDEST {limit} TOKENS (First to Expire - FIFO Priority)")
            print("-" * 60)
            print(f"Product      Product Name                Arrival     Expiry")
            print("-" * 60)

            for token in oldest:
                name = (token['product_name'][:25] + '...') if token['product_name'] and len(
                    token['product_name']) > 28 else (token['product_name'] or 'Unknown')
                print(f"{token['product_id']:<12} {name:<28} {token['arrival_date']} {token['expiration_date']}")

            print(f"\n🆕 NEWEST {limit} TOKENS (Last to Expire)")
            print("-" * 60)
            print(f"Product      Product Name                Arrival     Expiry")
            print("-" * 60)

            for token in newest:
                name = (token['product_name'][:25] + '...') if token['product_name'] and len(
                    token['product_name']) > 28 else (token['product_name'] or 'Unknown')
                print(f"{token['product_id']:<12} {name:<28} {token['arrival_date']} {token['expiration_date']}")

            return {
                "success": True,
                "oldest_count": len(oldest),
                "newest_count": len(newest),
                "message": f"FIFO comparison showing {limit} oldest vs {limit} newest tokens"
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _view_expiry_summary(self) -> dict:
        """View summary of tokens by expiration date"""
        try:
            db = get_database()

            db.cursor.execute('''
                              SELECT expiration_date::text as expiration_date, status,
                                     COUNT(*) as count
                              FROM product_tokens
                              GROUP BY expiration_date, status
                              ORDER BY expiration_date, status
                              ''')

            results = db.cursor.fetchall()
            db.close()

            # Group by date
            dates = {}
            for row in results:
                date = row['expiration_date']
                if date not in dates:
                    dates[date] = {'in_stock': 0, 'returned': 0, 'sold': 0, 'expired': 0}
                dates[date][row['status']] = row['count']

            # Display
            print("\n" + "=" * 70)
            print("EXPIRATION DATE SUMMARY")
            print("=" * 70)

            print(f"\nExpiry Date  In-Stock  Returned  Sold  Expired  Total")
            print("-" * 60)

            grand_total = 0
            for date in sorted(dates.keys()):
                counts = dates[date]
                total = sum(counts.values())
                grand_total += total
                print(
                    f"{date}  {counts['in_stock']:>8}  {counts['returned']:>8}  {counts['sold']:>4}  {counts['expired']:>7}  {total:>5}")

            print("-" * 60)
            print(
                f"{'TOTAL':>12}  {sum(d['in_stock'] for d in dates.values()):>8}  {sum(d['returned'] for d in dates.values()):>8}  {sum(d['sold'] for d in dates.values()):>4}  {sum(d['expired'] for d in dates.values()):>7}  {grand_total:>5}")

            return {
                "success": True,
                "total_dates": len(dates),
                "grand_total": grand_total,
                "summary": {date: dict(counts) for date, counts in dates.items()}
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ==================== INVENTORY QUERY TOOLS ====================

    def _get_zero_stock_products(self) -> dict:
        """Get all products with zero inventory"""
        try:
            db = get_database()

            db.cursor.execute('''
                              SELECT p.product_id, p.product_name
                              FROM products p
                                       LEFT JOIN product_tokens pt ON p.product_id = pt.product_id
                                  AND pt.store_id = %s AND pt.status = 'in_stock'
                              WHERE pt.token_id IS NULL
                              ORDER BY p.product_name
                              ''', (self.store_id,))

            products = db.cursor.fetchall()
            db.close()

            # Display
            print("\n" + "=" * 70)
            print("⚠️  PRODUCTS WITH ZERO STOCK")
            print("=" * 70)

            for i, row in enumerate(products[:50], 1):
                print(f"{i}. {row['product_name']} ({row['product_id']})")

            if len(products) > 50:
                print(f"\n... and {len(products) - 50} more products")

            print(f"\nTotal: {len(products)} products with zero stock")

            return {
                "success": True,
                "total_products": len(products),
                "products": [{"product_id": p['product_id'], "product_name": p['product_name']} for p in products[:20]],
                "message": f"Found {len(products)} products with zero stock"
            }
        except Exception as e:
            try:
                db.conn.rollback()
            except:
                pass
            return {"success": False, "error": str(e)}

    def _get_physical_counts_summary(self, count_date: str = None) -> dict:
        """Get summary of physical counts for a date"""
        try:
            db = get_database()

            if count_date:
                db.cursor.execute('''
                                  SELECT pc.product_id,
                                         p.product_name,
                                         pc.quantity_counted,
                                         pc.count_date::text as count_date, pc.baseline_id
                                  FROM physical_counts pc
                                           JOIN products p ON pc.product_id = p.product_id
                                  WHERE pc.store_id = %s
                                    AND pc.count_date = %s
                                  ORDER BY p.product_name
                                  ''', (self.store_id, count_date))
            else:
                # Get all recent counts
                db.cursor.execute('''
                                  SELECT pc.product_id,
                                         p.product_name,
                                         pc.quantity_counted,
                                         pc.count_date::text as count_date, pc.baseline_id
                                  FROM physical_counts pc
                                           JOIN products p ON pc.product_id = p.product_id
                                  WHERE pc.store_id = %s
                                  ORDER BY pc.count_date DESC, p.product_name LIMIT 50
                                  ''', (self.store_id,))

            counts = db.cursor.fetchall()
            db.close()

            # Display
            print("\n" + "=" * 70)
            print(f"📸 PHYSICAL COUNT SUMMARY" + (f" ({count_date})" if count_date else " (Recent)"))
            print("=" * 70)

            if not counts:
                print("\nNo physical counts found.")
                return {"success": True, "total_counts": 0, "total_units": 0}

            total_units = 0
            print(f"\nProduct                              Qty    Date        Baseline")
            print("-" * 75)

            for row in counts:
                print(
                    f"{row['product_name'][:35]:<35} {row['quantity_counted']:>4}   {row['count_date']}  {row['baseline_id'][:20] if row['baseline_id'] else '-'}")
                total_units += row['quantity_counted']

            print(f"\nTotal: {len(counts)} counts, {total_units} units")

            return {
                "success": True,
                "total_counts": len(counts),
                "total_units": total_units,
                "counts": [{"product_id": c['product_id'], "product_name": c['product_name'],
                            "quantity": c['quantity_counted'], "date": c['count_date']} for c in counts[:10]]
            }
        except Exception as e:
            try:
                db.conn.rollback()
            except:
                pass
            return {"success": False, "error": str(e)}

    def _export_inventory_csv(self) -> dict:
        """Export current inventory to CSV file"""
        try:
            import csv
            from datetime import datetime

            db = get_database()

            db.cursor.execute('''
                              SELECT p.product_id,
                                     p.product_name,
                                     p.tray_factor,
                                     COUNT(pt.token_id) as current_stock,
                                     p.reorder_point,
                                     p.reorder_quantity
                              FROM products p
                                       LEFT JOIN product_tokens pt ON p.product_id = pt.product_id
                                  AND pt.store_id = %s AND pt.status = 'in_stock'
                              GROUP BY p.product_id, p.product_name, p.tray_factor, p.reorder_point, p.reorder_quantity
                              ORDER BY p.product_name
                              ''', (self.store_id,))

            products = db.cursor.fetchall()
            db.close()

            # Generate filename with timestamp
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"inventory_export_{timestamp}.csv"

            with open(filename, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(
                    ['Product ID', 'Product Name', 'Tray Factor', 'Current Stock', 'Reorder Point', 'Reorder Qty'])

                for row in products:
                    writer.writerow([
                        row['product_id'],
                        row['product_name'],
                        row['tray_factor'],
                        row['current_stock'],
                        row['reorder_point'],
                        row['reorder_quantity']
                    ])

            # Count stats
            total_products = len(products)
            products_with_stock = sum(1 for p in products if p['current_stock'] > 0)
            total_units = sum(p['current_stock'] for p in products)

            print(f"\n✅ Exported to: {filename}")
            print(f"   Products: {total_products} ({products_with_stock} with stock)")
            print(f"   Total units: {total_units}")

            return {
                "success": True,
                "filename": filename,
                "total_products": total_products,
                "products_with_stock": products_with_stock,
                "total_units": total_units,
                "message": f"Exported {total_products} products to {filename}"
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ==================== RETURNS PROCESSING TOOL ====================

    def _process_returns(self, product_id: str, quantity: int) -> dict:
        """Process returns by marking oldest tokens as returned (FIFO)"""
        try:
            db = get_database()

            # Verify product exists
            db.cursor.execute('SELECT product_name FROM products WHERE product_id = %s', (product_id,))
            product = db.cursor.fetchone()

            if not product:
                db.close()
                return {"success": False, "error": f"Product {product_id} not found"}

            product_name = product['product_name']

            # Get in_stock tokens (oldest first - FIFO)
            db.cursor.execute('''
                              SELECT token_id, arrival_date, expiration_date
                              FROM product_tokens
                              WHERE product_id = %s
                                AND store_id = %s
                                AND status = 'in_stock'
                              ORDER BY arrival_date ASC, created_at ASC
                              ''', (product_id, self.store_id))

            tokens = db.cursor.fetchall()

            if not tokens:
                db.close()
                return {"success": False, "error": f"No in_stock tokens found for {product_name}"}

            if quantity > len(tokens):
                db.close()
                return {"success": False, "error": f"Cannot remove {quantity}. Only {len(tokens)} in stock."}

            # Display what will be removed
            print(f"\n📦 PROCESSING RETURNS FOR: {product_name}")
            print(f"   Tokens to remove: {quantity} (oldest first)")
            print(f"   Current stock: {len(tokens)}")
            print(f"   After removal: {len(tokens) - quantity}")

            print("\n   Tokens to be marked as 'returned':")
            for i, token in enumerate(tokens[:quantity], 1):
                print(f"   {i}. {token['token_id'][:20]}... | Arrived: {token['arrival_date']}")

            # Mark oldest tokens as returned
            from datetime import datetime
            today = datetime.now().strftime('%Y-%m-%d')
            removed_count = 0

            for token in tokens[:quantity]:
                db.cursor.execute('''
                                  UPDATE product_tokens
                                  SET status        = 'returned',
                                      status_date   = %s,
                                      consumed_date = %s,
                                      updated_at    = CURRENT_TIMESTAMP,
                                      notes         = %s
                                  WHERE token_id = %s
                                  ''', (today, today, f"AI agent return: {today}", token['token_id']))
                removed_count += 1
                print(f"   ✅ {token['token_id'][:20]}... → returned")

            db.conn.commit()

            # Record transaction
            try:
                db.cursor.execute('''
                                  INSERT INTO inventory_transactions
                                  (transaction_id, product_id, store_id, transaction_type, quantity,
                                   transaction_date, source, source_reference, notes, created_at)
                                  VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
                                  ''', (
                                      f"ret_{product_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}",
                                      product_id,
                                      self.store_id,
                                      'return',
                                      -removed_count,
                                      today,
                                      'ai_agent',
                                      f"return_{today}",
                                      f"FIFO removal by AI: {removed_count} tokens marked as returned"
                                  ))
                db.conn.commit()
            except Exception as e:
                print(f"   ⚠️ Transaction log failed: {e}")

            db.close()

            return {
                "success": True,
                "product_id": product_id,
                "product_name": product_name,
                "tokens_removed": removed_count,
                "remaining_stock": len(tokens) - removed_count,
                "message": f"Removed {removed_count} oldest tokens for {product_name}. Remaining: {len(tokens) - removed_count}"
            }

        except Exception as e:
            try:
                db.conn.rollback()
            except:
                pass
            return {"success": False, "error": str(e)}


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
    import argparse

    parser = argparse.ArgumentParser(description='Autonomous ordering agent (local Ollama model + HUB tools)')
    parser.add_argument('command', nargs='?', help="'analyze', 'expiring', a product id, or omit for interactive mode")
    parser.add_argument('arg', nargs='?', help="days for 'expiring' (default 3)")
    parser.add_argument('--model', default=os.environ.get('AGENT_MODEL', 'fast'),
                        help="Ollama model tag or alias: fast (default, Qwen3.8 27B Q2 10 GB), "
                             "quality (qwen3.8:27b Q4 17 GB), tiny (qwen2.5 7B)")
    parser.add_argument('--think', action='store_true', help='Enable model thinking (slower, better reasoning)')
    parser.add_argument('--live', action='store_true',
                        help='Allow real HUB writes and submits with NO confirmation prompts. Default: read-only')
    args = parser.parse_args()
    args.model = MODEL_ALIASES.get(args.model, args.model)

    print("""
╔══════════════════════════════════════════════════════════════════╗
║                                                                  ║
║         🤖 AUTONOMOUS ORDERING AGENT - AI DECISION ENGINE        ║
║                                                                  ║
║     Intelligent grocery ordering using a LOCAL model + inventory ║
║                                                                  ║
╚══════════════════════════════════════════════════════════════════╝
""")

    print(f"🏠 Using LOCAL Ollama inference: {args.model} (no cloud APIs)")

    # Initialize agent
    agent = AutonomousOrderingAgent(
        store_id='70012004',
        store_name='Route3040',
        model=args.model,
        live=args.live,
        think=args.think,
    )

    if args.command:
        command = args.command.lower()

        if command == 'analyze':
            print("\n🚀 Running autonomous daily analysis...\n")
            result = agent.run_daily_analysis()
            print(f"\n{result}")

        elif command == 'expiring':
            days = int(args.arg) if args.arg else 3
            print(f"\n🚀 Checking products expiring in {days} days...\n")
            result = agent.get_expiring_products_report(days)
            print(f"\n{result}")

        elif command.isdigit():
            product_id = command
            print(f"\n🚀 Analyzing product {product_id}...\n")
            result = agent.analyze_specific_product(product_id)
            print(f"\n{result}")

        else:
            print(f"❌ Unknown command: {command}")
            parser.print_help()

    else:
        # Interactive mode
        agent.interactive_mode()


if __name__ == '__main__':
    main()