"""
dispatcher.py - Tool Registration and Safe Dispatch (Step 3).

This module provides:
- A centralized tool registry (whitelist).
- An execution gatekeeper that enforces authorization checks.
- Safe execution handling that catches malformed parameters or tool errors
  and returns structured error payloads rather than crashing.
"""

from typing import Callable, Dict, Any
from tools import lookup_order, check_inventory, process_refund, send_notification

class SafeToolDispatcher:
    """
    Centralized tool dispatch registry.
    Acts as an execution gatekeeper to validate, authorize, and run tool calls.
    """

    def __init__(self):
        # Whitelist registry mapping tool names to callable Python functions
        self._registry: Dict[str, Callable] = {}
        self._register_default_tools()

    def _register_default_tools(self):
        """Register the 4 core actions defined in Step 1."""
        self.register("lookup_order", lookup_order)
        self.register("check_inventory", check_inventory)
        self.register("process_refund", process_refund)
        self.register("send_notification", send_notification)

    def register(self, tool_name: str, func: Callable):
        """
        Adds a tool function to the authorized whitelist registry.
        """
        self._registry[tool_name] = func

    def is_authorized(self, tool_name: str) -> bool:
        """Checks if a tool is present in the authorized whitelist."""
        return tool_name in self._registry

    def execute(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execution Gatekeeper:
        1. Checks whether the tool is in the authorized registry whitelist.
        2. Safely executes the tool with provided arguments.
        3. Catches argument mismatches or execution exceptions.
        4. Returns a structured JSON-compatible response.
        """
        # Authorization Check
        if not self.is_authorized(tool_name):
            return {
                "status": "error",
                "error_code": "UNAUTHORIZED_TOOL",
                "message": f"Tool '{tool_name}' is not authorized or does not exist in the registry."
            }

        target_func = self._registry[tool_name]

        # Ensure arguments is a dictionary
        if not isinstance(arguments, dict):
            return {
                "status": "error",
                "error_code": "INVALID_ARGUMENTS",
                "message": f"Tool arguments must be a dictionary/object, received {type(arguments).__name__}."
            }

        # Safe Dispatch
        try:
            result = target_func(**arguments)
            return result
        except TypeError as type_err:
            # Handles parameter mismatches, missing required args, etc.
            return {
                "status": "error",
                "error_code": "ARGUMENT_MISMATCH",
                "message": f"Malformed arguments for tool '{tool_name}': {str(type_err)}"
            }
        except Exception as general_err:
            # Handles unexpected runtime exceptions gracefully
            return {
                "status": "error",
                "error_code": "EXECUTION_FAILURE",
                "message": f"Unexpected error executing tool '{tool_name}': {str(general_err)}"
            }
