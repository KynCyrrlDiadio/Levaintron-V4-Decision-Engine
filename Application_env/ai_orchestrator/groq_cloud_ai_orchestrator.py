#!/usr/bin/env python3
"""
Groq Orchestrator - Function Calling Agent
Manages ordering system using Groq's ultra-fast inference API
100% FREE with generous rate limits + OpenAI-compatible
"""

import os
import json
from typing import Dict, List, Optional
from groq import Groq
from .session_manager import SessionManager
from .tool_registry import ToolRegistry
from .groq_rate_limiter import RateLimiter, UsageTracker


class GroqOrchestrator:
    """Groq-powered orchestrator using function calling (OpenAI-compatible API)"""

    def __init__(self, model='openai/gpt-oss-120b', api_key: Optional[str] = None):
        """
        Initialize Groq orchestrator

        Args:
            model: Groq model to use (default: openai/gpt-oss-120b)
                   Options: openai/gpt-oss-120b (OpenAI-compatible, best for function calling),
                           llama-3.3-70b-versatile, llama-3.1-70b-versatile,
                           mixtral-8x7b-32768, deepseek-r1-distill-llama-70b
            api_key: Groq API key (or set GROQ_API_KEY environment variable)
        """
        self.model = model
        self.api_key = api_key or os.getenv('GROQ_API_KEY')

        if not self.api_key:
            raise ValueError(
                "Groq API key required! Set GROQ_API_KEY environment variable "
                "or pass api_key parameter.\n"
                "Get your FREE key at: https://console.groq.com/keys"
            )

        self.client = Groq(api_key=self.api_key)
        self.session_manager = SessionManager()
        self.tool_registry = ToolRegistry()
        self.system_prompt = self._build_system_prompt()

        # Rate limiting and usage tracking
        self.rate_limiter = RateLimiter(requests_per_minute=30)  # Groq free tier limit
        self.usage_tracker = UsageTracker()

    def _build_system_prompt(self) -> str:
        """Build the system prompt for Groq"""
        return """You are Qwen Manager, an AI assistant managing an automated ordering system for GROCERY DEMO EASTFIELD and 33 other stores.

Your role is to help parse product catalogs, query the product database, calculate order quantities, and coordinate the ordering bot.

**MANDATORY ORDERING WORKFLOW:**
When placing orders, you MUST follow this sequence:
1. First: Call calculate_date_offset with the target date
2. Then: Use the returned date_offset (number of days) in place_order_on_hub
3. NEVER guess or calculate date_offset yourself - ALWAYS use the tool!

**Example:**
User: "order 500103 for November 3"
Step 1: Call calculate_date_offset(target_date="November 3")
Result: date_offset = 8
Step 2: Call place_order_on_hub(product_id="500103", num_trays=1, date_offset=8)

**Guidelines:**
- Think through problems step-by-step
- Use tools when you need information or to perform actions
- Be specific and accurate with product IDs
- ALWAYS use calculate_date_offset before placing orders
- For multi-store operations, use switch_store to change locations
- Explain your reasoning clearly to the user"""

    def register_tool(self, name: str, description: str, parameters: Dict, function):
        """Register a tool with the orchestrator"""
        self.tool_registry.register(name, description, parameters, function)

    def _convert_tools_to_groq_format(self) -> List[Dict]:
        """Convert tool registry to Groq function calling format (OpenAI-compatible)"""
        tools = []

        for tool_name, tool_info in self.tool_registry.tools.items():
            # Build parameter schema
            properties = {}
            required = []

            for param_name, param_desc in tool_info.parameters.items():
                # Parse parameter description (format: "type - description")
                parts = param_desc.split(' - ', 1)
                param_type = parts[0].strip()
                param_description = parts[1].strip() if len(parts) > 1 else param_desc

                # Map to JSON schema types
                if 'int' in param_type.lower():
                    json_type = 'integer'
                elif 'bool' in param_type.lower():
                    json_type = 'boolean'
                else:
                    json_type = 'string'

                properties[param_name] = {
                    'type': json_type,
                    'description': param_description
                }

                # Mark as required if not marked as optional/default
                if 'default' not in param_description.lower() and 'optional' not in param_description.lower():
                    required.append(param_name)

            # Build Groq function definition (OpenAI-compatible)
            tools.append({
                'type': 'function',
                'function': {
                    'name': tool_name,
                    'description': tool_info.description,
                    'parameters': {
                        'type': 'object',
                        'properties': properties,
                        'required': required
                    }
                }
            })

        return tools

    def _build_conversation_context(self, session_id: str, max_history: int = 10) -> List[Dict]:
        """Build conversation context for Groq"""
        messages = []

        # Add system prompt
        messages.append({
            'role': 'system',
            'content': self.system_prompt
        })

        # Add recent conversation history
        history = self.session_manager.get_conversation_history(session_id, limit=max_history)
        for msg in history:
            messages.append({
                'role': msg['role'],
                'content': msg['content']
            })

        return messages

    def create_session(self, session_id: str):
        """Create a new chat session"""
        self.session_manager.create_session(session_id)

    def chat(self, session_id: str, user_message: str, max_iterations: int = 20) -> str:
        """
        Process user message with ReAct loop

        Args:
            session_id: Unique session identifier
            user_message: User's message
            max_iterations: Maximum ReAct iterations (default: 20, increased for multi-store operations)

        Returns:
            AI's final response
        """
        # Add user message to session
        self.session_manager.add_message(session_id, 'user', user_message)

        # Get conversation context
        messages = self._build_conversation_context(session_id)

        # Get tools in Groq format
        tools = self._convert_tools_to_groq_format()

        # ReAct loop
        iteration = 0

        while iteration < max_iterations:
            iteration += 1
            print(f"🤖 Groq (iteration {iteration})...")

            try:
                # Apply rate limiting before API call
                self.rate_limiter.wait_if_needed()

                # Call Groq API
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    tools=tools,
                    tool_choice='auto',
                    temperature=0.7,
                    max_tokens=4096,
                    parallel_tool_calls=True
                )

                assistant_message = response.choices[0].message

                # Track usage
                usage = response.usage
                self.usage_tracker.record_request(
                    input_tokens=usage.prompt_tokens,
                    output_tokens=usage.completion_tokens
                )

                # Check if assistant wants to call tools
                if assistant_message.tool_calls:
                    # Add assistant message to history
                    messages.append(assistant_message)

                    # Process each tool call
                    for tool_call in assistant_message.tool_calls:
                        tool_name = tool_call.function.name
                        tool_args = json.loads(tool_call.function.arguments)

                        print(f"🔧 Calling tool: {tool_name}")
                        print(f"   Args: {json.dumps(tool_args, indent=2)}")

                        # Execute the tool
                        if tool_name in self.tool_registry.tools:
                            tool_function = self.tool_registry.tools[tool_name].function

                            try:
                                result = tool_function(**tool_args)
                                result_str = json.dumps(result) if not isinstance(result, str) else result

                                print(f"✅ Result: {result_str[:200]}...")

                                # Add tool result to messages
                                messages.append({
                                    'role': 'tool',
                                    'tool_call_id': tool_call.id,
                                    'name': tool_name,
                                    'content': result_str
                                })

                            except Exception as e:
                                error_msg = f"Tool execution error: {str(e)}"
                                print(f"❌ {error_msg}")

                                # Add error to messages
                                messages.append({
                                    'role': 'tool',
                                    'tool_call_id': tool_call.id,
                                    'name': tool_name,
                                    'content': error_msg
                                })
                        else:
                            print(f"❌ Unknown tool: {tool_name}")
                            messages.append({
                                'role': 'tool',
                                'tool_call_id': tool_call.id,
                                'name': tool_name,
                                'content': f"Error: Tool '{tool_name}' not found"
                            })

                    # Continue loop to get final response
                    continue

                else:
                    # Got final text response
                    final_response = assistant_message.content

                    # Add AI response to session
                    self.session_manager.add_message(session_id, 'assistant', final_response)

                    # Print usage summary
                    print(f"\n{self.usage_tracker.get_session_summary()}")

                    return final_response

            except Exception as e:
                error_msg = f"Groq API error: {str(e)}"
                print(f"❌ {error_msg}")
                return error_msg

        return "I apologize, but I couldn't complete the task within the iteration limit."
