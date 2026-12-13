#!/usr/bin/env python3
"""
Tool Registry for Qwen Manager
Framework for registering and calling tools
"""

from typing import Dict, Callable, Any, Optional
import json

class Tool:
    """Represents a callable tool"""
    
    def __init__(self, name: str, description: str, parameters: Dict, function: Callable):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.function = function
    
    def get_schema(self) -> Dict:
        """Get tool schema for LLM"""
        return {
            'name': self.name,
            'description': self.description,
            'parameters': self.parameters
        }
    
    def execute(self, **kwargs) -> Any:
        """Execute the tool"""
        return self.function(**kwargs)

class ToolRegistry:
    """Registry of available tools for the agent"""
    
    def __init__(self):
        self.tools: Dict[str, Tool] = {}
    
    def register(self, name: str, description: str, parameters: Dict, function: Callable):
        """Register a new tool"""
        tool = Tool(name, description, parameters, function)
        self.tools[name] = tool
        print(f"✅ Registered tool: {name}")
    
    def get_tool(self, name: str) -> Optional[Tool]:
        """Get a tool by name"""
        return self.tools.get(name)
    
    def execute_tool(self, name: str, parameters: Dict) -> Dict:
        """Execute a tool and return result"""
        tool = self.get_tool(name)
        
        if not tool:
            return {
                'success': False,
                'error': f"Tool '{name}' not found",
                'result': None
            }
        
        try:
            result = tool.execute(**parameters)
            return {
                'success': True,
                'error': None,
                'result': result
            }
        except Exception as e:
            return {
                'success': False,
                'error': str(e),
                'result': None
            }
    
    def get_all_tools_schema(self) -> list[Dict]:
        """Get schemas for all registered tools"""
        return [tool.get_schema() for tool in self.tools.values()]
    
    def get_tools_description(self) -> str:
        """Get human-readable description of all tools"""
        descriptions = []
        for tool in self.tools.values():
            param_list = ', '.join(tool.parameters.keys())
            descriptions.append(
                f"- {tool.name}({param_list}): {tool.description}"
            )
        return '\n'.join(descriptions)
