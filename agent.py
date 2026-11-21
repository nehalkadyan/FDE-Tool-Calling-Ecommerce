"""
agent.py - The Autonomous Resolution Agent (Steps 4 & 5 + Terminal Interface).

This module implements:
- Step 4: The Agentic State Loop (The ReAct Cycle: Thought -> Action -> Observation -> Response).
- Step 5: Guardrails and Failure Handling (Max iterations ceiling, safe argument parsing, graceful error handling).
- Interactive Terminal Interface: Allows the user to interactively prompt the agent.
"""

import os
import sys
import json
import re
import urllib.request
import urllib.error
from typing import List, Dict, Any, Optional

from database import init_database
from tools import TOOLS_SCHEMA
from dispatcher import SafeToolDispatcher

# Maximum iterations allowed in the ReAct cycle to prevent infinite loops (Step 5 Guardrail)
MAX_ITERATIONS = 6


class ResolutionAgent:
    """
    Autonomous Decision-Making Resolution Specialist Agent.
    Manages conversation history, invokes tool schemas, handles state feedback,
    and executes conditional exchange/refund reasoning.
    """

    def __init__(self, api_key: Optional[str] = None, verbose: bool = True):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.verbose = verbose
        self.dispatcher = SafeToolDispatcher()
        # Conversation history maintains full state of user, assistant, and tool messages
        self.history: List[Dict[str, Any]] = []

        # System prompt establishing agent identity, policies, and behavior
        self.system_prompt = (
            "You are an autonomous customer resolution specialist for an e-commerce platform. "
            "When a customer reports an issue or requests an exchange/return:\n"
            "1. Read order records using lookup_order.\n"
            "2. If the order is not found, politely explain and ask the customer to verify the order ID.\n"
            "3. If found and eligible for exchange, inspect real-time warehouse inventory using check_inventory.\n"
            "4. Conditional Branching:\n"
            "   - If replacement stock > 0: Inform customer the item is available and prompt: 'The item is available to be exchanged. Do you want to exchange?'\n"
            "   - If replacement stock == 0 (or ineligible): Recognize the item cannot be exchanged, automatically trigger process_refund to initiate a financial refund, send a notification, and summarize the resolution.\n"
            "5. Always be polite, structured, and helpful."
        )

    def reset(self):
        """Resets the agent's conversation history."""
        self.history = []

    def _log(self, text: str):
        """Helper to print agent reasoning steps when verbose is enabled."""
        if self.verbose:
            print(text)

    # --------------------------------------------------------------------------
    # MODEL INVOCATION: REAL LLM (OpenAI) OR BUILT-IN REACT ENGINE
    # --------------------------------------------------------------------------
    def _call_model(self, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Step 4.2: Invokes the language model with conversation history & tool schemas.
        If an OPENAI_API_KEY is available, invokes OpenAI API.
        Otherwise, uses the built-in deterministic ReAct reasoning engine.
        """
        if self.api_key:
            return self._call_openai_api(messages)
        else:
            return self._call_builtin_react_engine(messages)

    def _call_openai_api(self, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Calls OpenAI Chat Completion API with tool schemas using standard library urllib."""
        url = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}"
        }

        formatted_messages = [{"role": "system", "content": self.system_prompt}]
        for msg in messages:
            formatted_messages.append(msg)

        payload = {
            "model": "gpt-4o-mini",
            "messages": formatted_messages,
            "tools": TOOLS_SCHEMA,
            "tool_choice": "auto",
            "temperature": 0.0
        }

        try:
            req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                choice = data["choices"][0]["message"]
                return {
                    "content": choice.get("content"),
                    "tool_calls": choice.get("tool_calls")
                }
        except Exception as e:
            self._log(f"[Warning] OpenAI API call failed ({e}). Falling back to built-in ReAct engine.")
            return self._call_builtin_react_engine(messages)

    def _call_builtin_react_engine(self, messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Built-in Autonomous ReAct Reasoning Engine.
        Inspects conversation state, previous tool executions, and user intents
        to decide the next step (Thought -> Tool Call OR Final Answer).
        """
        # 1. Identify last user message and active order ID
        last_user_message = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                last_user_message = m.get("content", "")
                break

        # Search for order ID in the user's message or existing history
        order_match = re.search(r"ORD-\d+", last_user_message, re.IGNORECASE)
        order_id = order_match.group(0).upper() if order_match else None

        # If not in latest user message, look back in conversation history
        if not order_id:
            for m in reversed(messages):
                text_content = str(m.get("content", ""))
                match = re.search(r"ORD-\d+", text_content, re.IGNORECASE)
                if match:
                    order_id = match.group(0).upper()
                    break

        # 2. Inspect state: what tools have been executed so far?
        executed_tools = {}
        order_lookup_result = None
        inventory_result = None
        refund_result = None
        notification_sent = False

        for m in messages:
            if m.get("role") == "tool":
                tool_name = m.get("name")
                try:
                    payload = json.loads(m.get("content", "{}"))
                except Exception:
                    payload = {}
                executed_tools[tool_name] = payload

                if tool_name == "lookup_order":
                    order_lookup_result = payload
                elif tool_name == "check_inventory":
                    inventory_result = payload
                elif tool_name == "process_refund":
                    refund_result = payload
                elif tool_name == "send_notification":
                    notification_sent = True

        # 3. Decision Logic (State Machine & Tool Chaining)

        # Case A: No order ID detected anywhere
        if not order_id:
            return {
                "content": "Please provide your Order ID (e.g., 'ORD-1001') so I can look up your order records and resolve your request.",
                "tool_calls": None
            }

        # Case B: Order has not been looked up yet -> Call lookup_order
        if "lookup_order" not in executed_tools:
            return {
                "content": f"I will look up the details and eligibility for order {order_id} in the database.",
                "tool_calls": [{
                    "id": f"call_lookup_{order_id}",
                    "type": "function",
                    "function": {
                        "name": "lookup_order",
                        "arguments": json.dumps({"order_id": order_id})
                    }
                }]
            }

        # Case C: Order lookup returned an error (e.g. order not found)
        if order_lookup_result and order_lookup_result.get("status") == "error":
            err_msg = order_lookup_result.get("message", f"Order {order_id} not found.")
            return {
                "content": f"I checked our records, but {err_msg} Could you please verify the number and provide the correct order ID?",
                "tool_calls": None
            }

        order_data = order_lookup_result.get("data", {})
        item_id = order_data.get("item_id")
        item_name = order_data.get("item_name")
        customer_email = order_data.get("customer_email")
        is_eligible = order_data.get("is_eligible_for_exchange", False)

        # ----------------------------------------------------------------------
        # State Priority 1: Refund Has Been Executed -> Notify & Summarize
        # ----------------------------------------------------------------------
        if refund_result:
            if not notification_sent:
                ref_data = refund_result.get("data", {})
                refund_id = ref_data.get("refund_id", "REF-UNKNOWN")
                amount = ref_data.get("amount", 0.0)
                notify_body = (
                    f"Your order {order_id} has been resolved. A refund of ${amount:.2f} has been processed "
                    f"to your original payment method under transaction reference {refund_id}."
                )
                return {
                    "content": f"Dispatching refund confirmation email to {customer_email}...",
                    "tool_calls": [{
                        "id": f"call_notify_refund_{order_id}",
                        "type": "function",
                        "function": {
                            "name": "send_notification",
                            "arguments": json.dumps({
                                "customer_email": customer_email,
                                "message": notify_body
                            })
                        }
                    }]
                }
            else:
                ref_data = refund_result.get("data", {})
                refund_id = ref_data.get("refund_id")
                amount = ref_data.get("amount")
                reason = ref_data.get("reason")
                return {
                    "content": (
                        f"Resolution Summary for Order {order_id}:\n"
                        f"• Item: {item_name}\n"
                        f"• Resolution: Refund Initiated ({reason})\n"
                        f"• Refund Amount: ${amount:.2f}\n"
                        f"• Transaction Reference: {refund_id}\n"
                        f"• Status: Credited back to original payment method.\n"
                        f"• Confirmation: An official receipt has been emailed to {customer_email}."
                    ),
                    "tool_calls": None
                }

        # ----------------------------------------------------------------------
        # State Priority 2: Exchange Confirmation Flow
        # ----------------------------------------------------------------------
        clean_user_input = last_user_message.strip().lower()
        is_affirmative = bool(re.search(r"\b(yes|yeah|yep|sure|please exchange|confirm)\b", clean_user_input))
        is_negative = bool(re.search(r"\b(no|nope|refund|cancel|return)\b", clean_user_input))

        # Check if exchange notification has already been dispatched
        if notification_sent and not refund_result:
            return {
                "content": (
                    f"Great! Your exchange for '{item_name}' under order {order_id} is fully confirmed. "
                    f"A replacement unit has been reserved from warehouse inventory, and an official "
                    f"confirmation has been sent to {customer_email}."
                ),
                "tool_calls": None
            }

        # If inventory was checked and replacement units are available
        if inventory_result and inventory_result.get("status") == "success":
            stock_count = inventory_result.get("data", {}).get("stock_count", 0)

            if stock_count > 0:
                # Customer confirmed they want the exchange
                if is_affirmative:
                    msg_body = f"Your exchange for '{item_name}' (Order {order_id}) has been confirmed! A replacement item has been reserved and will ship shortly."
                    return {
                        "content": "Confirming your exchange and dispatching confirmation email...",
                        "tool_calls": [{
                            "id": f"call_notify_{order_id}",
                            "type": "function",
                            "function": {
                                "name": "send_notification",
                                "arguments": json.dumps({
                                    "customer_email": customer_email,
                                    "message": msg_body
                                })
                            }
                        }]
                    }
                # Customer declined exchange -> trigger refund
                elif is_negative:
                    return {
                        "content": f"Understood. Since you prefer not to exchange, I will proceed to initiate a full refund for order {order_id}.",
                        "tool_calls": [{
                            "id": f"call_refund_declined_{order_id}",
                            "type": "function",
                            "function": {
                                "name": "process_refund",
                                "arguments": json.dumps({
                                    "order_id": order_id,
                                    "reason": "Customer opted for refund instead of exchange."
                                })
                            }
                        }]
                    }

        # ----------------------------------------------------------------------
        # State Priority 3: Inventory Check & Conditional Exchange / Refund
        # ----------------------------------------------------------------------
        if is_eligible:
            # Need to check warehouse stock
            if "check_inventory" not in executed_tools:
                return {
                    "content": f"Order {order_id} is eligible for exchange. Checking warehouse stock for {item_name} ({item_id}).",
                    "tool_calls": [{
                        "id": f"call_inventory_{item_id}",
                        "type": "function",
                        "function": {
                            "name": "check_inventory",
                            "arguments": json.dumps({"item_id": item_id})
                        }
                    }]
                }

            stock_count = inventory_result.get("data", {}).get("stock_count", 0)

            # Conditional Branch 1: Stock is available (> 0) -> Ask user to confirm
            if stock_count > 0:
                return {
                    "content": (
                        f"I have verified order {order_id} for '{item_name}'. "
                        f"The item is eligible for exchange and replacement units are currently in stock "
                        f"({stock_count} units available in warehouse).\n\n"
                        f"The item is available to be exchanged. Do you want to exchange? (yes/no)"
                    ),
                    "tool_calls": None
                }

            # Conditional Branch 2: Stock is 0 (Out of stock) -> Automatically initiate refund
            else:
                return {
                    "content": (
                        f"Replacement item '{item_name}' is currently out of stock (0 units available). "
                        f"Since a replacement cannot be provided, I will automatically initiate a financial refund."
                    ),
                    "tool_calls": [{
                        "id": f"call_refund_outofstock_{order_id}",
                        "type": "function",
                        "function": {
                            "name": "process_refund",
                            "arguments": json.dumps({
                                "order_id": order_id,
                                "reason": "Replacement item is out of stock in warehouse."
                            })
                        }
                    }]
                }

        else:
            # Order is NOT eligible for exchange -> Process refund / resolution
            return {
                "content": (
                    f"Order {order_id} has policy status '{order_data.get('eligibility_status')}'. "
                    f"This item is not eligible for exchange. Proceeding with refund evaluation."
                ),
                "tool_calls": [{
                    "id": f"call_refund_ineligible_{order_id}",
                    "type": "function",
                    "function": {
                        "name": "process_refund",
                        "arguments": json.dumps({
                            "order_id": order_id,
                            "reason": f"Order policy status: {order_data.get('eligibility_status')}."
                        })
                    }
                }]
            }

        # Default fallback
        return {
            "content": "Your request has been processed. Is there anything else I can assist you with?",
            "tool_calls": None
        }

    # --------------------------------------------------------------------------
    # STEP 4: THE AGENTIC STATE LOOP (THE REACT CYCLE) & STEP 5 GUARDRAILS
    # --------------------------------------------------------------------------
    def run(self, user_prompt: str) -> str:
        """
        Executes the ReAct cycle for a given user prompt:
        1. Appends user input to state history.
        2. Iterates: Model Invocation -> Tool Call Detection -> Execution -> Feedback.
        3. Enforces execution ceiling (Max iterations guardrail).
        4. Exits on final text answer.
        """
        # Step 4.1: State Initialization
        self.history.append({"role": "user", "content": user_prompt})

        iteration = 0
        while iteration < MAX_ITERATIONS:
            iteration += 1
            self._log(f"\n--- [ReAct Cycle - Turn {iteration}/{MAX_ITERATIONS}] ---")

            # Step 4.2: Model Invocation with Tools and conversation history
            model_response = self._call_model(self.history)
            content = model_response.get("content")
            tool_calls = model_response.get("tool_calls")

            if content:
                self._log(f"🤖 [Agent Thought / Message]: {content}")

            # Step 4.3: Tool Call Detection
            # If no tool calls requested, we have reached the final answer for this turn
            if not tool_calls:
                self.history.append({"role": "assistant", "content": content})
                return content or ""

            # If tool calls are present, record assistant message in history
            self.history.append({
                "role": "assistant",
                "content": content,
                "tool_calls": tool_calls
            })

            # Step 4.4: Execution and State Feedback Loop
            for tool_call in tool_calls:
                call_id = tool_call.get("id", "call_default")
                function_info = tool_call.get("function", {})
                tool_name = function_info.get("name")
                raw_arguments = function_info.get("arguments", "{}")

                # Step 5 Guardrail: Safe Argument Parsing
                if isinstance(raw_arguments, str):
                    try:
                        parsed_args = json.loads(raw_arguments)
                    except json.JSONDecodeError as parse_err:
                        self._log(f"⚠️ [Error]: Malformed JSON arguments for tool '{tool_name}': {parse_err}")
                        error_result = {
                            "status": "error",
                            "error_code": "JSON_PARSE_ERROR",
                            "message": f"Failed to parse arguments JSON: {str(parse_err)}"
                        }
                        self.history.append({
                            "role": "tool",
                            "tool_call_id": call_id,
                            "name": tool_name,
                            "content": json.dumps(error_result)
                        })
                        continue
                else:
                    parsed_args = raw_arguments

                self._log(f"⚙️ [Tool Action]: Invoking '{tool_name}' with args {parsed_args}")

                # Step 3 & Step 4: Execute via Safe Tool Dispatcher
                execution_result = self.dispatcher.execute(tool_name, parsed_args)
                self._log(f"📋 [Tool Observation]: {json.dumps(execution_result)}")

                # Step 4.5: Append execution result back into state history
                self.history.append({
                    "role": "tool",
                    "tool_call_id": call_id,
                    "name": tool_name,
                    "content": json.dumps(execution_result)
                })

            # Loop continues to next iteration so model can observe tool results

        # Step 5 Guardrail: Execution Ceiling Reached
        escalation_message = (
            "⚠️ [Guardrail Alert]: Maximum execution ceiling reached without final resolution. "
            "Safely halting execution and escalating this ticket to a human resolution specialist."
        )
        self._log(escalation_message)
        return escalation_message


# ==============================================================================
# TERMINAL USER INTERFACE
# ==============================================================================

def print_banner():
    """Prints the application startup banner and available sample orders."""
    print("=" * 72)
    print("      🤖 AUTONOMOUS RESOLUTION SPECIALIST AGENT (Agentic AI)     ")
    print("=" * 72)
    print("Available Test Orders in Temporary Database:")
    print("  1. ORD-1001: Headphones ($129.99) -> In Stock (5 units)   -> Can Exchange")
    print("  2. ORD-1002: Keyboard   ($89.50)  -> Out of Stock (0 units) -> Auto Refund")
    print("  3. ORD-1003: USB-C Cable ($19.99)  -> Final Sale             -> Refund/Policy")
    print("  4. ORD-9999: Non-existent order   -> Invalid Order          -> Graceful Error")
    print("-" * 72)
    print("Type your message below (or type 'exit' or 'quit' to end the session).")
    print("=" * 72)


def main():
    """Main terminal loop for interactive testing."""
    # Ensure database is initialized
    init_database()

    # Instantiate agent
    agent = ResolutionAgent(verbose=True)

    print_banner()

    while True:
        try:
            user_input = input("\n👤 Customer: ").strip()
            if not user_input:
                continue
            if user_input.lower() in ["exit", "quit", "q"]:
                print("\nThank you for using the Autonomous Resolution Agent. Goodbye!")
                break
            if user_input.lower() in ["reset", "clear"]:
                agent.reset()
                init_database()
                print("\n[Session & Database reset to initial state.]")
                continue

            # Run the agent ReAct loop
            response = agent.run(user_input)
            print(f"\n💬 Final Response to Customer:\n{response}")

        except (KeyboardInterrupt, EOFError):
            print("\nSession terminated.")
            break


if __name__ == "__main__":
    main()
