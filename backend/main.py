"""
backend/main.py - Production-Hardened FastAPI Backend wrapping ResolutionAgent.

Implements Module 12 (Tasks 1-4) + Module 13 Hardening (Tasks 3-5, excluding auth):
- Environment-based configuration & secrets via config.py (.env).
- Strict Pydantic input validation (sessionId, message, orderId) & global error handlers.
- Request ID correlation middleware & structured request logging.
- Sliding-window rate limiting, session TTL/capacity eviction, and real DB /health check.
- Environment-gated /api/support/reset (disabled in production).
"""

import asyncio
import json
import logging
import re
import sys
import time
import uuid
from collections import OrderedDict, defaultdict, deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

# Ensure backend directory (where agent.py, tools.py, database.py, config.py live) is importable
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from agent import ResolutionAgent  # noqa: E402
from config import get_settings  # noqa: E402
from database import get_connection, init_database  # noqa: E402

# ------------------------------------------------------------------------------
# LOGGING & CONFIGURATION
# ------------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("resolution_api")

settings = get_settings()


# ------------------------------------------------------------------------------
# RESILIENCY UTILITIES: SESSION STORE (TTL + LRU) & RATE LIMITER
# ------------------------------------------------------------------------------
class SessionStore:
    """In-memory session store with TTL expiration and max-capacity eviction."""

    def __init__(self, ttl_seconds: int, max_sessions: int):
        self.ttl_seconds = ttl_seconds
        self.max_sessions = max_sessions
        self._store: OrderedDict[str, tuple[ResolutionAgent, float]] = OrderedDict()

    def _evict_expired(self, now: float) -> None:
        expired_keys = [
            sid for sid, (_, last_seen) in self._store.items()
            if (now - last_seen) > self.ttl_seconds
        ]
        for sid in expired_keys:
            del self._store[sid]

    def get_or_create(self, session_id: str) -> ResolutionAgent:
        now = time.monotonic()
        self._evict_expired(now)

        if session_id in self._store:
            agent, _ = self._store[session_id]
            self._store[session_id] = (agent, now)
            self._store.move_to_end(session_id)
            return agent

        if len(self._store) >= self.max_sessions:
            self._store.popitem(last=False)  # Evict least recently used session

        agent = ResolutionAgent(
            api_key=settings.OPENAI_API_KEY or None,
            verbose=False,
            model=settings.OPENAI_MODEL,
        )
        self._store[session_id] = (agent, now)
        return agent

    def clear(self) -> None:
        self._store.clear()

    def count(self) -> int:
        self._evict_expired(time.monotonic())
        return len(self._store)


class SlidingWindowRateLimiter:
    """Simple per-client sliding-window rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        window = self._hits[key]

        while window and (now - window[0]) > self.window_seconds:
            window.popleft()

        if len(window) >= self.max_requests:
            retry_after = max(1, int(self.window_seconds - (now - window[0])))
            return False, retry_after

        window.append(now)
        return True, 0


SESSIONS = SessionStore(
    ttl_seconds=settings.SESSION_TTL_SECONDS,
    max_sessions=settings.MAX_SESSIONS,
)
RATE_LIMITER = SlidingWindowRateLimiter(
    max_requests=settings.RATE_LIMIT_MAX_REQUESTS,
    window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
)


# ------------------------------------------------------------------------------
# APP & DATABASE INITIALIZATION
# ------------------------------------------------------------------------------
app = FastAPI(
    title="E-Commerce Resolution Agent API",
    version="1.1.0",
    description="Hardened FastAPI wrapper around ResolutionAgent.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-Request-ID"],
)

# Initialize SQLite without wiping existing refunds on server startup
init_database(db_path=settings.DB_PATH, force_reset=False)


# ------------------------------------------------------------------------------
# MIDDLEWARE & GLOBAL ERROR HANDLERS (TASK 4)
# ------------------------------------------------------------------------------
@app.middleware("http")
async def request_id_and_logging_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    start = time.perf_counter()

    response = await call_next(request)
    duration_ms = round((time.perf_counter() - start) * 1000, 2)

    response.headers["X-Request-ID"] = request_id
    logger.info(
        "request_id=%s method=%s path=%s status=%s duration_ms=%s",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", "unknown")
    return JSONResponse(
        status_code=422,
        content={
            "status": "error",
            "reply": "Invalid request input. Please check your message or order ID format.",
            "error": {"code": "VALIDATION_ERROR", "retryable": False},
            "requestId": request_id,
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", "unknown")
    logger.exception("Unhandled error request_id=%s", request_id)
    return JSONResponse(
        status_code=500,
        content={
            "status": "error",
            "reply": "An unexpected server error occurred. Please try again later.",
            "error": {"code": "INTERNAL_ERROR", "retryable": True},
            "requestId": request_id,
        },
    )


# ------------------------------------------------------------------------------
# TASK 1 & 4: STRICT API & JSON CONTRACT (PYDANTIC MODELS)
# ------------------------------------------------------------------------------
class ChatRequest(BaseModel):
    sessionId: str = Field(..., min_length=1, max_length=128)
    message: str = Field(..., min_length=1, max_length=2000)
    orderId: Optional[str] = Field(default=None, max_length=64)

    @field_validator("sessionId")
    @classmethod
    def validate_session_id(cls, v: str) -> str:
        cleaned = v.strip()
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", cleaned):
            raise ValueError("sessionId must contain only letters, numbers, '-' or '_'.")
        return cleaned

    @field_validator("message")
    @classmethod
    def must_not_be_blank(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty or whitespace only.")
        return cleaned

    @field_validator("orderId")
    @classmethod
    def validate_order_id(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        cleaned = v.strip().upper()
        if not re.fullmatch(r"ORD-\d+", cleaned):
            raise ValueError("orderId must match format ORD-XXXX.")
        return cleaned


class ToolUsage(BaseModel):
    name: str
    status: str


class SuggestedAction(BaseModel):
    label: str
    value: str


class ErrorInfo(BaseModel):
    code: str
    retryable: bool = False


class ChatResponse(BaseModel):
    sessionId: str
    status: str  # awaiting_confirmation | resolved | needs_info | escalated | error
    reply: str
    toolsUsed: List[ToolUsage] = []
    data: Optional[Dict[str, Any]] = None
    suggestedActions: List[SuggestedAction] = []
    error: Optional[ErrorInfo] = None


# ------------------------------------------------------------------------------
# HELPERS: EXTRACT TOOL METADATA & CLASSIFY WORKFLOW STATE
# ------------------------------------------------------------------------------
def extract_turn_metadata(history: List[Dict[str, Any]], start_idx: int) -> tuple[List[ToolUsage], Dict[str, Any]]:
    tools_used: List[ToolUsage] = []
    extracted_data: Dict[str, Any] = {}

    for msg in history[start_idx:]:
        if msg.get("role") == "tool":
            tool_name = msg.get("name", "unknown_tool")
            try:
                payload = json.loads(msg.get("content", "{}"))
            except json.JSONDecodeError:
                payload = {}

            tool_status = payload.get("status", "unknown")
            tools_used.append(ToolUsage(name=tool_name, status=tool_status))

            if tool_status == "success" and isinstance(payload.get("data"), dict):
                extracted_data.update(payload["data"])

    return tools_used, extracted_data


def classify_response(reply: str, tools_used: List[ToolUsage]) -> tuple[str, List[SuggestedAction], str]:
    clean_reply = (reply or "").strip()

    if not clean_reply:
        return (
            "error",
            [],
            "I couldn't generate a complete response. Please try rephrasing your request.",
        )

    if "Maximum execution ceiling reached" in clean_reply:
        return (
            "escalated",
            [],
            "I wasn't able to finish this automatically. Let me connect you with a human support specialist.",
        )

    lower = clean_reply.lower()

    if "do you want to exchange" in lower:
        return (
            "awaiting_confirmation",
            [
                SuggestedAction(label="Yes, exchange it", value="Yes, please proceed with the exchange."),
                SuggestedAction(label="No, refund me", value="No, I don't want to exchange, please refund me."),
            ],
            clean_reply,
        )

    if "not found" in lower or "provide your order id" in lower or "verify" in lower:
        return ("needs_info", [], clean_reply)

    return ("resolved", [], clean_reply)


# ------------------------------------------------------------------------------
# ENDPOINTS
# ------------------------------------------------------------------------------
@app.get("/health")
def health_check():
    """Verifies service liveness and SQLite database connectivity."""
    try:
        conn = get_connection(settings.DB_PATH)
        conn.execute("SELECT 1").fetchone()
        conn.close()
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "unhealthy", "database": "unreachable"},
        )
    return {
        "status": "ok",
        "environment": settings.APP_ENV,
        "database": "connected",
        "activeSessions": SESSIONS.count(),
    }


@app.post("/api/support/chat", response_model=ChatResponse)
async def support_chat(request: Request, req: ChatRequest):
    client_ip = request.client.host if request.client else "unknown"
    allowed, retry_after = RATE_LIMITER.check(client_ip)
    if not allowed:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry_after)},
            content={
                "sessionId": req.sessionId,
                "status": "error",
                "reply": f"Too many requests. Please wait {retry_after} seconds and try again.",
                "error": {"code": "RATE_LIMITED", "retryable": True},
            },
        )

    agent = SESSIONS.get_or_create(req.sessionId)

    prompt = req.message
    if req.orderId and req.orderId not in req.message.upper():
        prompt = f"[App Context: Customer is viewing Order {req.orderId}] {req.message}"

    history_start_idx = len(agent.history)

    try:
        raw_reply = await asyncio.wait_for(
            asyncio.to_thread(agent.run, prompt),
            timeout=settings.AGENT_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=504,
            detail={
                "sessionId": req.sessionId,
                "status": "error",
                "reply": "Our support assistant is taking too long to respond. Please retry.",
                "error": {"code": "AGENT_TIMEOUT", "retryable": True},
            },
        )

    tools_used, extracted_data = extract_turn_metadata(agent.history, history_start_idx)
    status, suggested_actions, final_reply = classify_response(raw_reply, tools_used)

    return ChatResponse(
        sessionId=req.sessionId,
        status=status,
        reply=final_reply,
        toolsUsed=tools_used,
        data=extracted_data or None,
        suggestedActions=suggested_actions,
        error=ErrorInfo(code="INCOMPLETE_RESPONSE", retryable=True) if status == "error" else None,
    )


@app.post("/api/support/reset")
def reset_demo_state():
    """Resets chat sessions and SQLite seed data (disabled in production)."""
    if not settings.is_reset_enabled:
        raise HTTPException(
            status_code=403,
            detail={
                "status": "error",
                "reply": "Demo reset is disabled in this environment.",
                "error": {"code": "FORBIDDEN_IN_PRODUCTION", "retryable": False},
            },
        )
    SESSIONS.clear()
    init_database(db_path=settings.DB_PATH, force_reset=True)
    return {"status": "reset_complete"}
