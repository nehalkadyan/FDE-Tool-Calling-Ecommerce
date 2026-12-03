"""
tools.py - Functional Tools (Step 1) and Declarative Tool Schemas (Step 2).

This module contains:
- Step 1: Deterministic, isolated Python functions that interact with the database.
          Each function returns structured data with status indicators.
- Step 2: Declarative JSON schemas (tool contracts) that describe the tools
          to the Language Model / Agent.
"""

import uuid
from datetime import datetime
from database import get_connection

# ==============================================================================
# STEP 1: FUNCTIONAL TOOLS
# ==============================================================================

def lookup_order(order_id: str) -> dict:
    """
    Step 1.1: Order Lookup Action
    Queries the database for order records using the order identifier.

    Args:
        order_id (str): The unique order identifier (e.g., 'ORD-1001').

    Returns:
        dict: Structured dictionary containing success/error status and order details.
    """
    clean_id = str(order_id).strip().upper()
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT order_id, customer_name, customer_email, item_id, item_name,
               amount, order_status, eligibility_status
        FROM orders
        WHERE order_id = ?
    """, (clean_id,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        return {
            "status": "error",
            "error_code": "ORDER_NOT_FOUND",
            "message": f"Order '{clean_id}' was not found in the database. Please verify the order ID."
        }

    return {
        "status": "success",
        "data": {
            "order_id": row["order_id"],
            "customer_name": row["customer_name"],
            "customer_email": row["customer_email"],
            "item_id": row["item_id"],
            "item_name": row["item_name"],
            "amount": row["amount"],
            "order_status": row["order_status"],
            "eligibility_status": row["eligibility_status"],
            "is_eligible_for_exchange": row["eligibility_status"] == "ELIGIBLE"
        }
    }

# tool
def check_inventory(item_id: str) -> dict:
    """
    Step 1.2: Inventory Inspection Action
    Queries real-time warehouse stock counts for the requested item identifier.

    Args:
        item_id (str): The item identifier (e.g., 'ITEM-101').

    Returns:
        dict: Structured dictionary with stock counts and availability indicator.
    """
    clean_id = str(item_id).strip().upper()
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT item_id, item_name, stock_count
        FROM inventory
        WHERE item_id = ?
    """, (clean_id,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        return {
            "status": "error",
            "error_code": "ITEM_NOT_FOUND",
            "message": f"Item '{clean_id}' not found in warehouse inventory records."
        }

    stock_count = row["stock_count"]
    return {
        "status": "success",
        "data": {
            "item_id": row["item_id"],
            "item_name": row["item_name"],
            "stock_count": stock_count,
            "available_for_exchange": stock_count > 0
        }
    }

# tool
def process_refund(order_id: str, reason: str = "Exchange unavailable / customer request") -> dict:
    """
    Step 1.3: Refund Processing Action
    Issues a financial refund to the customer's original payment method and
    records the transaction in the database.

    Args:
        order_id (str): The order identifier to refund.
        reason (str): Justification for the refund.

    Returns:
        dict: Structured dictionary with refund transaction reference and amount.
    """
    clean_id = str(order_id).strip().upper()
    conn = get_connection()
    cursor = conn.cursor()

    # Step A: Validate order exists
    cursor.execute("SELECT order_id, customer_name, amount FROM orders WHERE order_id = ?", (clean_id,))
    order_row = cursor.fetchone()
    if not order_row:
        conn.close()
        return {
            "status": "error",
            "error_code": "ORDER_NOT_FOUND",
            "message": f"Cannot issue refund: Order '{clean_id}' does not exist."
        }

    # Step B: Check if already refunded to prevent duplicate refunds
    cursor.execute("SELECT refund_id, amount, created_at FROM refunds WHERE order_id = ?", (clean_id,))
    existing_refund = cursor.fetchone()
    if existing_refund:
        conn.close()
        return {
            "status": "error",
            "error_code": "ALREADY_REFUNDED",
            "message": f"Order '{clean_id}' was already refunded under transaction ID {existing_refund['refund_id']}."
        }

    # Step C: Record refund transaction
    refund_id = f"REF-{uuid.uuid4().hex[:8].upper()}"
    amount = order_row["amount"]
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    cursor.execute("""
        INSERT INTO refunds (refund_id, order_id, amount, reason, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (refund_id, clean_id, amount, reason, timestamp))

    conn.commit()
    conn.close()

    return {
        "status": "success",
        "data": {
            "refund_id": refund_id,
            "order_id": clean_id,
            "amount": amount,
            "reason": reason,
            "timestamp": timestamp,
            "message": f"Refund of ${amount:.2f} successfully processed to original payment method."
        }
    }

# tool
def send_notification(customer_email: str, message: str) -> dict:
    """
    Step 1.4: Customer Notification Action
    Dispatches an official confirmation message to the customer's email.

    Args:
        customer_email (str): Recipient email address.
        message (str): Text body summarizing the resolution.

    Returns:
        dict: Structured confirmation of dispatch.
    """
    clean_email = str(customer_email).strip().lower()
    if "@" not in clean_email or "." not in clean_email:
        return {
            "status": "error",
            "error_code": "INVALID_EMAIL",
            "message": f"Invalid email format: '{customer_email}'."
        }

    # Simulate dispatching email notification
    print(f"\n📨 [NOTIFICATION DISPATCHED]")
    print(f"   To: {clean_email}")
    print(f"   Message: {message}\n")

    return {
        "status": "success",
        "data": {
            "recipient": clean_email,
            "delivered": True,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "confirmation": "Customer resolution notification dispatched successfully."
        }
    }


# ==============================================================================
# STEP 2: DECLARATIVE TOOL CONTRACTS (SCHEMAS)
# ==============================================================================

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "lookup_order",
            "description": (
                "Access the database to look up order details, customer identity, "
                "purchased item ID and name, order status, and policy eligibility status."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "The unique order identifier (e.g., 'ORD-1001')."
                    }
                },
                "required": ["order_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "check_inventory",
            "description": (
                "Check real-time warehouse inventory to determine whether replacement units "
                "are available in stock for an item identifier."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "item_id": {
                        "type": "string",
                        "description": "The unique item identifier to check stock for (e.g., 'ITEM-101')."
                    }
                },
                "required": ["item_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "process_refund",
            "description": (
                "Automatically initiate a financial refund to the customer's original payment method "
                "when an item cannot be exchanged, replacement is out of stock, or order is ineligible."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "The order identifier to be refunded (e.g., 'ORD-1002')."
                    },
                    "reason": {
                        "type": "string",
                        "description": "The explicit reason for issuing the financial refund."
                    }
                },
                "required": ["order_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "send_notification",
            "description": (
                "Dispatch an official confirmation notification to the customer's email "
                "summarizing the final resolution."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_email": {
                        "type": "string",
                        "description": "The customer's email address."
                    },
                    "message": {
                        "type": "string",
                        "description": "Summary of the resolution to be delivered to the customer."
                    }
                },
                "required": ["customer_email", "message"]
            }
        }
    }
]
