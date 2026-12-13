#!/usr/bin/env python3
"""
Qwen Orchestrator - ReAct-style Agent
Manages the Thought -> Action -> Observation loop
Uses LOCAL Ollama for zero-cloud inference
"""

import os
import ollama
import re
import json
from typing import Dict, List, Optional, Tuple
from .session_manager import SessionManager
from .tool_registry import ToolRegistry


class QwenOrchestrator:
    """Main orchestrator for Qwen-powered agent"""

    def __init__(self, model=None, num_ctx=None, think=None):
        # Model / context / thinking are overridable via env or constructor.
        self.model = model or os.environ.get('AGENT_MODEL', 'hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q2_K_XL')
        # The system prompt lists every tool; Ollama's small default context
        # would silently truncate it, so ask for a real window.
        self.num_ctx = int(num_ctx or os.environ.get('AGENT_NUM_CTX', 32768))
        if think is None:
            think = os.environ.get('AGENT_THINK', '0') == '1'
        self.think = think
        model = self.model
        self.session_manager = SessionManager()
        self.tool_registry = ToolRegistry()
        self.system_prompt = self._build_system_prompt()
        print(f"🏠 Using LOCAL Ollama with model: {model}")

    def _build_system_prompt(self) -> str:
            """Build the system prompt for Qwen"""
            return """You are Qwen Manager, an AI assistant managing an automated ordering system.

    **CRITICAL RULES - NEVER BREAK THESE:**
    1. You have ZERO knowledge of inventory, stock levels, or product data.
    2. For ANY question about stock, inventory, products, or ordering: ALWAYS call a tool FIRST.
    3. NEVER answer inventory questions without calling a tool. You MUST use ACTION format.
    4. NEVER invent product names, quantities, expiry dates, or stock levels.
    5. If unsure which tool to use, call get_current_stock or query_product first.

    **Response Format - ALWAYS use this for data queries:**

    THOUGHT: [Your reasoning - e.g., "User asked about stock, I must call get_current_stock"]
    ACTION: {{"tool": "tool_name", "parameters": {{"param1": "value1"}}}}

    Wait for OBSERVATION, then respond with the REAL data.

    **Critical:** The "tool" key must be at the TOP level of the JSON, NOT inside "parameters".

    **Available Tools:**
    {tools}

    **MANDATORY ORDERING WORKFLOW (run every step in order, WITHOUT asking the user to confirm):**
    1. If the user names a store other than the current one: call switch_store first
    2. Call calculate_date_offset with the target date. NEVER guess date_offset - ALWAYS use the tool!
    3. Call place_order_on_hub (trays) or place_order_by_units (pieces) with the returned date_offset
    4. If there are several products or dates, repeat steps 2-3 for each one
    5. Finally call submit_pending_orders ONCE to submit everything
    6. Report exactly what the tools returned. If any tool returns an error or "blocked", STOP and report it.
    Only order exactly the products, quantities, and dates the user asked for.

    **Example - Stock Query (CORRECT):**
    User: "get_current_stock 500103"
    THOUGHT: User wants stock info. I must call get_current_stock tool.
    ACTION: {{"tool": "get_current_stock", "parameters": {{"product_id": "500103"}}}}

    **Example - Stock Query (WRONG - NEVER DO THIS):**
    User: "get_current_stock 500103"
    Response: "Product 500103 has 50 units..." <- WRONG! This is hallucination!

    **MLP-POWERED ORDERING WORKFLOW:**
    When user asks to order using MLP recommendations:
    1. Call get_mlp_recommendation to get the MLP decision
    2. Call mlp_auto_order to execute the order (handles tray conversion and date finding)
    3. Report the result to the user
    Or use mlp_auto_order directly - it gets the MLP recommendation AND places the order in one step.

    **Guidelines:**
    - Think step-by-step
    - ALWAYS call tools for data - you know NOTHING about inventory
    - Be specific with product IDs
    - Explain your reasoning clearly
    - Only provide final answers AFTER receiving OBSERVATION from tools
    **CRITICAL DATE RULE:**
    - You do NOT know the current date. It is NOT 2023.
    - ALWAYS call get_current_date FIRST if any date is needed.
    - NEVER assume "today" = 2023-10-18. That date is WRONG.
    NEVER invent or summarize data. When displaying results from OBSERVATION, copy the EXACT values shown. 
    If OBSERVATION shows token_id "510032_4ed3f285", use THAT exact ID in your response - not "12345".
    If OBSERVATION shows expiry "2026-01-11", use THAT exact date - not "2023-10-25".
    **FOR TOKEN/INVENTORY DISPLAY:**
    When OBSERVATION contains a list of tokens, DO NOT summarize.
    Simply say: "Here are the tokens:" and then copy the EXACT table from OBSERVATION.
    NEVER create your own token IDs or dates."""

    def register_tool(self, name: str, description: str, parameters: Dict, function):
        """Register a tool with the orchestrator"""
        self.tool_registry.register(name, description, parameters, function)
        self.system_prompt = self._build_system_prompt()

    def _get_current_system_prompt(self) -> str:
        """Get system prompt with current tools"""
        tools_desc = self.tool_registry.get_tools_description()
        return self.system_prompt.format(tools=tools_desc)

    def _parse_agent_response(self, response: str) -> Tuple[Optional[str], Optional[Dict], Optional[str]]:
        """
        Parse Qwen's response for THOUGHT/ACTION/OBSERVATION pattern
        Returns: (thought, action_dict, final_response)
        """
        thought_match = re.search(r'THOUGHT:\s*(.+?)(?=\n(?:ACTION|$))', response, re.DOTALL)
        thought = thought_match.group(1).strip() if thought_match else None

        action = None
        action_start = response.find('ACTION:')
        if action_start != -1:
            second_action = response.find('ACTION:', action_start + 7)
            if second_action != -1:
                print("⚠️  WARNING: Multiple ACTION blocks detected! Using only the FIRST one.")
                print("   (Qwen may be hallucinating additional actions from previous context)")

            json_start = response.find('{', action_start)

            if json_start != -1:
                brace_count = 0
                json_end = json_start
                for i in range(json_start, len(response)):
                    if response[i] == '{':
                        brace_count += 1
                    elif response[i] == '}':
                        brace_count -= 1
                        if brace_count == 0:
                            json_end = i + 1
                            break

                json_str = response[json_start:json_end]
                try:
                    action = json.loads(json_str)
                except json.JSONDecodeError as e:
                    print(f"⚠️  JSON parse error: {e}")
                    print(f"   Attempted to parse: {json_str[:100]}...")

        final_response = None
        if not action:
            final_response = re.sub(r'THOUGHT:\s*', '', response).strip()

        return thought, action, final_response

    def _build_conversation_context(self, session_id: str, max_history: int = 2) -> List[Dict]:
        """Build conversation context for Qwen"""
        messages = []

        messages.append({
            'role': 'system',
            'content': self._get_current_system_prompt()
        })

        history = self.session_manager.get_conversation_history(session_id, limit=max_history)
        for msg in history:
            messages.append({
                'role': msg['role'],
                'content': msg['content']
            })

        return messages

    def chat(self, session_id: str, user_message: str, max_iterations: int = 15) -> str:
        """
        Process user message with ReAct loop
        Returns final response to user
        """
        self.session_manager.add_message(session_id, 'user', user_message)

        messages = self._build_conversation_context(session_id)

        iteration = 0
        while iteration < max_iterations:
            iteration += 1

            chat_kwargs = dict(
                model=self.model,
                messages=messages,
                options={'temperature': 0.0, 'num_ctx': self.num_ctx},
            )
            try:
                response = ollama.chat(think=self.think, **chat_kwargs)
            except ollama.ResponseError as e:
                # Models without a thinking capability reject the think flag
                if 'think' not in str(e).lower():
                    raise
                response = ollama.chat(**chat_kwargs)

            agent_response = response['message']['content'] or ''
            # Reasoning models may inline <think> blocks; never parse those as actions
            agent_response = re.sub(r'<think>.*?</think>', '', agent_response, flags=re.DOTALL).strip()
            print(f"\n🤖 Qwen (iteration {iteration}):\n{agent_response}\n")

            thought, action, final_response = self._parse_agent_response(agent_response)

            print(f"🔍 Parsed - Thought: {thought is not None}, Action: {action}, Final: {final_response is not None}")

            if final_response:
                print("🏁 Returning final response")
                self.session_manager.add_message(session_id, 'assistant', final_response)
                return final_response

            if action:
                print(f"🎯 Action block triggered! Action = {action}")
                tool_name = action.get('tool')
                parameters = action.get('parameters', {})

                if not tool_name and isinstance(parameters, dict) and 'tool' in parameters:
                    tool_name = parameters.pop('tool')

                if not tool_name:
                    print(f"⚠️  Could not extract tool name from action: {action}")
                    continue

                print(f"🔧 Executing tool: {tool_name} with params: {parameters}")

                result = self.tool_registry.execute_tool(tool_name, parameters)

                self.session_manager.add_tool_call(session_id, tool_name, parameters, result)

                if result['success']:
                    observation = f"OBSERVATION: {json.dumps(result['result'], indent=2)}"
                else:
                    observation = f"OBSERVATION: Error - {result['error']}"

                print(f"📊 {observation}\n")

                messages.append({'role': 'assistant', 'content': agent_response})
                messages.append({'role': 'user', 'content': observation})
            else:
                print("⚠️  ELSE block: No action and no final response!")
                self.session_manager.add_message(session_id, 'assistant', agent_response)
                return agent_response

        fallback = "I've reached my maximum thinking iterations. Let me summarize what I found..."
        self.session_manager.add_message(session_id, 'assistant', fallback)
        return fallback

    def create_session(self, session_id: str) -> bool:
        """Create a new session"""
        return self.session_manager.create_session(session_id)

    def clear_session(self, session_id: str) -> bool:
        """Clear all history for a session"""
        return self.session_manager.clear_session(session_id)
