# Autonomous Decision-Making Resolution Specialist Agent
**Course:** Agentic AI — Build an Agent That Uses Tools  
**Objective:** Autonomous agent that reads database records, evaluates exchange eligibility, prompts the user for exchange when stock is available, and automatically initiates a refund when an item is out of stock or cannot be exchanged.

---

## 🌟 Architecture Overview

This project implements an end-to-end autonomous agent following the **ReAct (Reasoning + Acting)** paradigm across five distinct engineering steps:

```
                  +-----------------------------------+
                  |         User Terminal Input       |
                  +-----------------+-----------------+
                                    |
                                    v
                       +-------------------------+
                       |    Conversation State   |
                       |    (Ordered History)    |
                       +------------+------------+
                                    |
                                    v
+-----------------------------------------------------------------------+
|                         Agentic State Loop                            |
|                                                                       |
|  1. Thought: Model analyzes history & available Tool Schemas          |
|  2. Action: Model emits structured Tool Call request                   |
|  3. Dispatch: Safe Dispatcher authorizes and executes function        |
|  4. Observation: Tool returns structured payload back into state      |
|  5. Guardrails: Max iterations check (<=6) & argument validation      |
+-----------------------------------+-----------------------------------+
                                    |
                     +--------------+--------------+
                     |                             |
                     v                             v
           [If Stock > 0 Units]           [If Stock == 0 Units]
        Prompt User: "The item is        Automatically invoke
        available to be exchanged.       `process_refund` and
        Do you want to exchange?"        `send_notification`
```

---

## 📂 Project Structure

| File | Purpose | Step Aligned |
| :--- | :--- | :--- |
| **`database.py`** | Creates SQLite temporary database & seeds initial orders, inventory, and refunds. | Database & Storage |
| **`tools.py`** | Defines 4 isolated deterministic tool functions and their declarative OpenAPI/JSON schemas. | **Step 1 & Step 2** |
| **`dispatcher.py`** | Whitelist registry, execution gatekeeper, argument validator, and error handler. | **Step 3** |
| **`agent.py`** | ReAct state cycle, state feedback, loop ceiling guardrail, and interactive terminal UI. | **Step 4 & Step 5** |
| **`test_agent.py`** | Automated verification test suite covering all acceptance criteria. | Testing & Evals |

---

## 🛠️ Step-by-Step Implementation Details

### Step 1: Design the Functional Tools (`tools.py`)
Four isolated, deterministic Python functions returning structured dictionaries:
1. `lookup_order(order_id)`: Fetches customer details, purchased item, and eligibility status from SQLite.
2. `check_inventory(item_id)`: Checks real-time warehouse inventory counts and availability.
3. `process_refund(order_id, reason)`: Issues a unique financial refund reference (`REF-XXXXX`), records it in the database, and prevents duplicate refunds.
4. `send_notification(customer_email, message)`: Simulates customer notification dispatch.

### Step 2: Formulate Declarative Tool Contracts (`tools.py`)
Each tool is described using standard OpenAPI JSON schemas specifying:
- Semantic tool name and descriptive purpose.
- Typed input parameters (e.g. `order_id` as string).
- Required argument fields.

### Step 3: Implement Tool Registration and Safe Dispatch (`dispatcher.py`)
The `SafeToolDispatcher` acts as a security gatekeeper:
- **Registry Whitelist**: Only approved tools can be executed.
- **Authorization Check**: Rejects unknown tools with `UNAUTHORIZED_TOOL` error.
- **Error Boundary**: Catches `TypeError` (malformed parameters) and unexpected runtime exceptions, returning structured error payloads to the agent.

### Step 4 & 5: Construct the Agentic State Loop & Guardrails (`agent.py`)
- **State Initialization**: Stores user prompts, assistant thoughts, tool calls, and tool responses.
- **Autonomous Reasoning Engine**: Supports both OpenAI's API (if `OPENAI_API_KEY` is provided) and a built-in deterministic ReAct engine for offline/local execution with **zero external dependencies**.
- **Execution Ceiling Guardrail**: Limits the loop to a maximum of 6 iterations to prevent infinite loops.
- **Graceful Error Recovery**: If an order does not exist, the agent communicates the issue helpfully and asks the user to verify.

---

## 🚀 Setup & Execution Guide

### Prerequisites
- Python 3.8+ (No external pip packages required; utilizes Python standard libraries `sqlite3`, `json`, `urllib`).

### 1. Initialize the Database
Run `database.py` to create and seed the SQLite database:
```bash
python3 database.py
```

### 2. Run the Interactive Terminal Agent
Launch the agent terminal CLI:
```bash
python3 agent.py
```

You can now chat directly with the agent! Try the following sample prompts:

#### Case A: Item in Stock -> Exchange Available
```
👤 Customer: I received damaged headphones for order ORD-1001. Can I exchange them?
```
* **Agent Behavior:**
  1. Calls `lookup_order('ORD-1001')` -> detects `ITEM-101` and status `ELIGIBLE`.
  2. Calls `check_inventory('ITEM-101')` -> finds 5 units in stock.
  3. Prompts the customer:
     > *"The item is available to be exchanged. Do you want to exchange? (yes/no)"*
  4. If you reply `yes`: Confirms replacement and dispatches email confirmation.
  5. If you reply `no`: Processes a full refund instead.

#### Case B: Item Out of Stock -> Automatic Refund
```
👤 Customer: My keyboard for order ORD-1002 is not working, I want to exchange it.
```
* **Agent Behavior:**
  1. Calls `lookup_order('ORD-1002')` -> detects `ITEM-202`.
  2. Calls `check_inventory('ITEM-202')` -> finds 0 units in stock.
  3. Recognizes item cannot be exchanged and automatically triggers `process_refund`.
  4. Calls `send_notification` and provides the customer with refund transaction reference `REF-XXXXX`.

#### Case C: Invalid Order -> Error Handling
```
👤 Customer: Can you help me with order ORD-9999?
```
* **Agent Behavior:**
  1. Calls `lookup_order('ORD-9999')` -> receives structured `ORDER_NOT_FOUND` error.
  2. Politely informs the customer the order was not found and asks them to verify their order number.

---

## 🧪 Running Automated Tests

To run the automated acceptance test suite verifying all acceptance criteria:
```bash
python3 test_agent.py
```

Expected output:
```
======================================================================
RUNNING COMPREHENSIVE AGENTIC ACCEPTANCE SUITE
======================================================================
[*] Database initialized successfully at 'resolution_agent.db'.

[TEST 1] In-Stock Item (ORD-1001) - Must detect stock > 0 and prompt for exchange
✓ Test 1 Passed: Agent investigated order & inventory, identified stock, and prompted user.
✓ Test 1 Follow-up Passed: Agent confirmed exchange and dispatched notification.

[TEST 1B] In-Stock Item (ORD-1001) - Customer declines exchange, opts for refund
✓ Test 1B Passed: Customer declined exchange and agent processed refund.

[TEST 2] Out-of-Stock Item (ORD-1002) - Must automatically trigger refund
✓ Test 2 Passed: Out-of-stock item automatically triggered financial refund.

[TEST 2B] Ineligible Item (ORD-1003) - Final Sale cannot be exchanged
✓ Test 2B Passed: Ineligible item properly resolved.

[TEST 3] Invalid Order ID (ORD-9999) - Must handle gracefully without crashing
✓ Test 3 Passed: Agent gracefully handled invalid order.

[TEST 4] Dispatcher Gatekeeper - Unauthorized Tool Execution
✓ Test 4 Passed: Safe dispatcher rejected unauthorized tool.

[TEST 5] Dispatcher Argument Validation - Malformed arguments
✓ Test 5 Passed: Malformed arguments caught safely.

======================================================================
🎉 ALL ACCEPTANCE CRITERIA TESTS PASSED SUCCESSFULLY!
======================================================================
```
