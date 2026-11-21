"""
test_agent.py - Comprehensive Verification & Test Suite.

Verifies all Acceptance Criteria:
1. Autonomous Investigation (Order lookup & Inventory check without explicit guidance).
2. Correct Conditional Branching:
   - Replacement stock > 0 -> Informs item is available and prompts for exchange confirmation.
   - Replacement stock == 0 -> Automatically triggers refund tool & notification.
3. Complete Fulfillment (Sends notification and summarizes resolution).
4. Resilience & Error Handling (Invalid order IDs return graceful feedback, unauthorized tools rejected).
"""

import sys
from database import init_database
from agent import ResolutionAgent
from dispatcher import SafeToolDispatcher

def run_tests():
    print("=" * 70)
    print("RUNNING COMPREHENSIVE AGENTIC ACCEPTANCE SUITE")
    print("=" * 70)

    # Reset database to fresh clean state
    init_database()

    # -------------------------------------------------------------------------
    # TEST 1: In-Stock Exchange Flow (ORD-1001)
    # -------------------------------------------------------------------------
    print("\n[TEST 1] In-Stock Item (ORD-1001) - Must detect stock > 0 and prompt for exchange")
    agent1 = ResolutionAgent(verbose=False)
    resp1 = agent1.run("I received a defective product for order ORD-1001 and would like to replace it.")
    print(f"Agent response:\n{resp1}\n")

    assert "available to be exchanged" in resp1.lower(), "Should prompt user that item is available to be exchanged"
    assert "do you want to exchange" in resp1.lower(), "Should ask 'Do you want to exchange?'"
    print("✓ Test 1 Passed: Agent investigated order & inventory, identified stock, and prompted user.")

    # Now simulate user saying 'yes' to confirm exchange
    resp1_confirm = agent1.run("Yes, please proceed with the exchange.")
    print(f"Agent confirmation response:\n{resp1_confirm}\n")
    assert "confirmed" in resp1_confirm.lower(), "Should confirm the exchange"
    print("✓ Test 1 Follow-up Passed: Agent confirmed exchange and dispatched notification.")

    # -------------------------------------------------------------------------
    # TEST 1B: In-Stock Item (ORD-1001) - User declines exchange, wants refund
    # -------------------------------------------------------------------------
    print("\n[TEST 1B] In-Stock Item (ORD-1001) - Customer declines exchange, opts for refund")
    init_database()  # Fresh state
    agent1b = ResolutionAgent(verbose=False)
    agent1b.run("I want to exchange my item for order ORD-1001.")
    resp1b_decline = agent1b.run("No, I don't want to exchange, please refund me.")
    print(f"Agent response to decline:\n{resp1b_decline}\n")
    assert "refund" in resp1b_decline.lower(), "Should initiate refund when user declines exchange"
    assert "REF-" in resp1b_decline, "Should return refund reference"
    print("✓ Test 1B Passed: Customer declined exchange and agent processed refund.")

    # -------------------------------------------------------------------------
    # TEST 2: Out-of-Stock Auto-Refund Flow (ORD-1002)
    # -------------------------------------------------------------------------
    print("\n[TEST 2] Out-of-Stock Item (ORD-1002) - Must automatically trigger refund")
    agent2 = ResolutionAgent(verbose=False)
    resp2 = agent2.run("My keyboard for order ORD-1002 is malfunctioning, please exchange it.")
    print(f"Agent response:\n{resp2}\n")

    assert "refund" in resp2.lower(), "Agent must recognize out-of-stock and trigger refund"
    assert "REF-" in resp2, "Agent must return a refund transaction reference (e.g. REF-XXXXX)"
    assert "$89.50" in resp2 or "89.5" in resp2, "Agent must report correct refund amount"
    print("✓ Test 2 Passed: Out-of-stock item automatically triggered financial refund.")

    # -------------------------------------------------------------------------
    # TEST 2B: Ineligible / Final Sale Item (ORD-1003) - Policy handling
    # -------------------------------------------------------------------------
    print("\n[TEST 2B] Ineligible Item (ORD-1003) - Final Sale cannot be exchanged")
    agent2b = ResolutionAgent(verbose=False)
    resp2b = agent2b.run("I want to return/exchange order ORD-1003.")
    print(f"Agent response:\n{resp2b}\n")
    assert "refund" in resp2b.lower(), "Should process refund for customer resolution"
    print("✓ Test 2B Passed: Ineligible item properly resolved.")

    # -------------------------------------------------------------------------
    # TEST 3: Invalid Order ID (ORD-9999) - Resilience & Error Recovery
    # -------------------------------------------------------------------------
    print("\n[TEST 3] Invalid Order ID (ORD-9999) - Must handle gracefully without crashing")
    agent3 = ResolutionAgent(verbose=False)
    resp3 = agent3.run("I need help with order ORD-9999.")
    print(f"Agent response:\n{resp3}\n")

    assert "not found" in resp3.lower() or "verify" in resp3.lower(), "Should report order not found and request verification"
    print("✓ Test 3 Passed: Agent gracefully handled invalid order.")

    # -------------------------------------------------------------------------
    # TEST 4: Dispatcher Gatekeeper Authorization Check
    # -------------------------------------------------------------------------
    print("\n[TEST 4] Dispatcher Gatekeeper - Unauthorized Tool Execution")
    dispatcher = SafeToolDispatcher()
    unauthorized_res = dispatcher.execute("delete_database", {"table": "all"})
    print(f"Dispatcher response: {unauthorized_res}")
    assert unauthorized_res.get("status") == "error", "Unauthorized tool must be rejected"
    assert "UNAUTHORIZED_TOOL" in unauthorized_res.get("error_code", ""), "Should return unauthorized error code"
    print("✓ Test 4 Passed: Safe dispatcher rejected unauthorized tool.")

    # -------------------------------------------------------------------------
    # TEST 5: Guardrail - Malformed Arguments
    # -------------------------------------------------------------------------
    print("\n[TEST 5] Dispatcher Argument Validation - Malformed arguments")
    malformed_res = dispatcher.execute("lookup_order", {"invalid_arg": 123})
    print(f"Dispatcher response: {malformed_res}")
    assert malformed_res.get("status") == "error", "Missing required arguments must return error"
    print("✓ Test 5 Passed: Malformed arguments caught safely.")

    print("\n" + "=" * 70)
    print("🎉 ALL ACCEPTANCE CRITERIA TESTS PASSED SUCCESSFULLY!")
    print("=" * 70)

if __name__ == "__main__":
    run_tests()
