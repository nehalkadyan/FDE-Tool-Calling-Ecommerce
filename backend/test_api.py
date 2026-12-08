"""
backend/test_api.py - FastAPI & Resiliency Unit/Integration Tests for CI.

Tests Pydantic input validation, health check, chat endpoint classification,
rate limiting, and production-gated reset behavior without external test deps.
Compatible with both `python3 -m unittest` and `pytest`.
"""

import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402
from database import init_database  # noqa: E402


def _make_request(client_host: str = "127.0.0.1"):
    """Build a minimal Request-like object for calling FastAPI handlers directly."""
    return SimpleNamespace(client=SimpleNamespace(host=client_host))


class TestChatRequestValidation(unittest.TestCase):
    def test_valid_request_normalizes_order_id(self):
        req = main.ChatRequest(
            sessionId="student_session-1",
            message="  I want to return my headphones  ",
            orderId="ord-1001",
        )
        self.assertEqual(req.sessionId, "student_session-1")
        self.assertEqual(req.message, "I want to return my headphones")
        self.assertEqual(req.orderId, "ORD-1001")

    def test_rejects_invalid_session_id(self):
        with self.assertRaises(ValidationError):
            main.ChatRequest(sessionId="invalid session!", message="Hello")

    def test_rejects_blank_message(self):
        with self.assertRaises(ValidationError):
            main.ChatRequest(sessionId="sess-1", message="   ")

    def test_rejects_malformed_order_id(self):
        with self.assertRaises(ValidationError):
            main.ChatRequest(sessionId="sess-1", message="Help", orderId="ABC-999")


class TestResiliencyAndHelpers(unittest.TestCase):
    def test_sliding_window_rate_limiter_blocks_excess_requests(self):
        limiter = main.SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
        self.assertEqual(limiter.check("client-1"), (True, 0))
        self.assertEqual(limiter.check("client-1"), (True, 0))
        allowed, retry_after = limiter.check("client-1")
        self.assertFalse(allowed)
        self.assertGreaterEqual(retry_after, 1)

    def test_classify_response_edge_cases(self):
        status, actions, _ = main.classify_response("", [])
        self.assertEqual(status, "error")
        self.assertEqual(actions, [])

        status, _, _ = main.classify_response("Maximum execution ceiling reached.", [])
        self.assertEqual(status, "escalated")


class TestFastAPIEndpoints(unittest.TestCase):
    def setUp(self):
        main.SESSIONS.clear()
        main.RATE_LIMITER._hits.clear()
        init_database(db_path=main.settings.DB_PATH, force_reset=True)

    def test_health_check_returns_ok(self):
        result = main.health_check()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["database"], "connected")
        self.assertIn("activeSessions", result)

    def test_support_chat_in_stock_awaits_confirmation(self):
        req = main.ChatRequest(
            sessionId="ci-test-instock",
            message="I received a defective product for order ORD-1001 and would like to replace it.",
            orderId="ORD-1001",
        )
        res = asyncio.run(main.support_chat(_make_request("10.0.0.1"), req))
        self.assertEqual(res.status, "awaiting_confirmation")
        self.assertTrue(len(res.suggestedActions) >= 2)
        tool_names = [t.name for t in res.toolsUsed]
        self.assertIn("lookup_order", tool_names)
        self.assertIn("check_inventory", tool_names)

    def test_support_chat_out_of_stock_resolves_with_refund(self):
        req = main.ChatRequest(
            sessionId="ci-test-outofstock",
            message="Please help with order ORD-1002",
            orderId="ORD-1002",
        )
        res = asyncio.run(main.support_chat(_make_request("10.0.0.2"), req))
        self.assertEqual(res.status, "resolved")
        tool_names = [t.name for t in res.toolsUsed]
        self.assertIn("process_refund", tool_names)

    def test_reset_disabled_in_production(self):
        with patch.object(main.settings, "APP_ENV", "production"):
            with self.assertRaises(HTTPException) as ctx:
                main.reset_demo_state()
            self.assertEqual(ctx.exception.status_code, 403)
            self.assertEqual(ctx.exception.detail["error"]["code"], "FORBIDDEN_IN_PRODUCTION")

    def test_reset_works_in_development(self):
        with patch.object(main.settings, "APP_ENV", "development"):
            result = main.reset_demo_state()
            self.assertEqual(result, {"status": "reset_complete"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
