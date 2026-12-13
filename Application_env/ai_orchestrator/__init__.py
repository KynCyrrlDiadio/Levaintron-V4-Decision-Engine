"""AI Orchestrator - Local Qwen Manager"""
from .session_manager import SessionManager
from .tool_registry import ToolRegistry, Tool
#from .orchestrator import QwenOrchestrator

__all__ = [
    'SessionManager',
    'ToolRegistry', 
    'Tool',
    'QwenOrchestrator',
]

def get_tools():
    """Lazy import to avoid circular dependency"""
    from .agent_tools import DatabaseTools, OrderTools, CatalogTools
    return DatabaseTools, OrderTools, CatalogTools
