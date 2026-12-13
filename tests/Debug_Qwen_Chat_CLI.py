#!/usr/bin/env python3
"""
Qwen Manager CLI Chat Interface - DEBUG VERSION
With verbose output to diagnose issues
"""

import sys
import uuid
from datetime import datetime
from Application_env.qwen_manager import QwenOrchestrator
from Application_env.qwen_manager.tools import DatabaseTools, OrderTools

def setup_tools(orchestrator: QwenOrchestrator):
    """Register all tools with the orchestrator"""
    
    db_tools = DatabaseTools('database_products/tray_factors.db')
    order_tools = OrderTools(db_tools)
    
    # Register database query tool
    orchestrator.register_tool(
        name='query_product',
        description='Look up product information by product ID',
        parameters={'product_id': 'string - the product ID to look up'},
        function=db_tools.query_product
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

def main():
    """Main chat loop"""
    
    print("="*70)
    print("🤖 QWEN MANAGER - DEBUG MODE")
    print("="*70)
    print("\nInitializing Qwen orchestrator...")
    
    # Initialize orchestrator
    orchestrator = QwenOrchestrator(model='qwen2.5:7b-instruct')
    
    # Setup tools
    print("📦 Registering tools...")
    setup_tools(orchestrator)
    
    # Create session
    session_id = f"debug_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    orchestrator.create_session(session_id)
    
    print(f"\n✅ Session created: {session_id}")
    print("\n" + "="*70)
    print("💬 Chat Interface Ready! (Debug Mode)")
    print("="*70)
    print("\nType 'quit' or 'exit' to end the session.")
    print("="*70 + "\n")
    
    # Chat loop
    while True:
        try:
            user_input = input("You: ").strip()
            
            if not user_input:
                continue
            
            if user_input.lower() in ['quit', 'exit', 'bye']:
                print("\n👋 Goodbye!")
                break
            
            # Process with Qwen
            print("\n" + "="*70)
            print("🔍 DEBUG: Calling orchestrator.chat()...")
            print("="*70)
            
            try:
                response = orchestrator.chat(session_id, user_input)
                print("\n" + "="*70)
                print("✅ DEBUG: Got response successfully")
                print("="*70)
                print(f"\n💬 Qwen Manager: {response}\n")
            except Exception as e:
                print("\n" + "="*70)
                print("❌ DEBUG: Exception in orchestrator.chat()")
                print("="*70)
                print(f"Exception type: {type(e).__name__}")
                print(f"Exception message: {e}")
                import traceback
                print("\nFull traceback:")
                traceback.print_exc()
                print("="*70)
            
            print("-" * 70 + "\n")
            
        except KeyboardInterrupt:
            print("\n\n👋 Session interrupted. Goodbye!")
            break
        except Exception as e:
            print(f"\n❌ Outer Error: {e}\n")
            import traceback
            traceback.print_exc()
            continue

if __name__ == "__main__":
    main()
