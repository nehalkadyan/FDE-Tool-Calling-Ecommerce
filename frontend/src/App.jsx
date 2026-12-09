import React, { useState } from "react";

const SAMPLE_ORDERS = [
  { id: "ORD-1001", label: "ORD-1001 (In Stock)" },
  { id: "ORD-1002", label: "ORD-1002 (Out of Stock)" },
  { id: "ORD-1003", label: "ORD-1003 (Final Sale)" },
  { id: "ORD-9999", label: "ORD-9999 (Invalid)" },
];

function createSessionId() {
  return typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : `sess_${Date.now()}`;
}

export default function App() {
  const [sessionId, setSessionId] = useState(createSessionId);
  const [selectedOrderId, setSelectedOrderId] = useState("");
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [lastFailedMessage, setLastFailedMessage] = useState(null);
  const [errorBanner, setErrorBanner] = useState(null);

  const [messages, setMessages] = useState([
    {
      role: "assistant",
      text: "Hi! I'm your E-Commerce Resolution Assistant. Tell me your Order ID (e.g. ORD-1002) or select one above and describe what happened.",
      toolsUsed: [],
      data: null,
      suggestedActions: [],
    },
  ]);

  async function sendMessage(textToSend, isRetry = false) {
    const trimmed = (textToSend || "").trim();
    if (!trimmed || isLoading) return;

    setErrorBanner(null);
    setLastFailedMessage(null);

    if (!isRetry) {
      setMessages((prev) => [...prev, { role: "user", text: trimmed }]);
      setInput("");
    }

    setIsLoading(true);
    try {
      const res = await fetch("/api/support/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          sessionId,
          message: trimmed,
          orderId: selectedOrderId || null,
        }),
      });

      const payload = await res.json();

      if (!res.ok) {
        const detail = payload?.detail || payload;
        const msg = detail?.reply || "Request failed. Please try again.";
        setErrorBanner(msg);
        setLastFailedMessage(trimmed);
        return;
      }

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: payload?.reply || "No response received.",
          status: payload?.status,
          toolsUsed: payload?.toolsUsed ?? [],
          data: payload?.data ?? null,
          suggestedActions: payload?.suggestedActions ?? [],
        },
      ]);
    } catch {
      setErrorBanner("Cannot reach the support server. Is FastAPI running on port 8000?");
      setLastFailedMessage(trimmed);
    } finally {
      setIsLoading(false);
    }
  }

  async function handleReset() {
    if (isLoading) return;
    setIsLoading(true);
    setErrorBanner(null);
    setLastFailedMessage(null);
    try {
      await fetch("/api/support/reset", { method: "POST" });
      setSessionId(createSessionId());
      setSelectedOrderId("");
      setMessages([
        {
          role: "assistant",
          text: "Session & database reset. How can I help with your order today?",
          toolsUsed: [],
          data: null,
          suggestedActions: [],
        },
      ]);
    } catch {
      setErrorBanner("Failed to reset demo state.");
    } finally {
      setIsLoading(false);
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    sendMessage(input);
  }

  return (
    <div className="app-shell">
      <header className="header">
        <div>
          <h1>FDE AI Tool Call - Dummy Agent</h1>
          <p>Session: {sessionId.slice(0, 8)} • Powered by ResolutionAgent</p>
        </div>
        <button className="reset-btn" onClick={handleReset} disabled={isLoading}>
          Reset Demo
        </button>
      </header>

      <div className="context-bar">
        <span className="context-label">App Context (Optional):</span>
        {SAMPLE_ORDERS.map((ord) => (
          <button
            key={ord.id}
            type="button"
            className={`order-pill ${selectedOrderId === ord.id ? "active" : ""}`}
            onClick={() =>
              setSelectedOrderId((prev) => (prev === ord.id ? "" : ord.id))
            }
          >
            {ord.label}
          </button>
        ))}
      </div>

      <main className="messages">
        {messages.map((msg, idx) => {
          const isLatest = idx === messages.length - 1;
          return (
            <div key={idx} className={`msg-row ${msg.role}`}>
              <div className="bubble">{msg.text}</div>

              {msg.toolsUsed?.length > 0 && (
                <div className="tools-strip">
                  {msg.toolsUsed.map((tool, tIdx) => (
                    <span
                      key={tIdx}
                      className={`tool-badge ${tool.status === "error" ? "error" : ""}`}
                    >
                      {tool.status === "error" ? "✕" : "✓"} {tool.name}
                    </span>
                  ))}
                </div>
              )}

              {msg.data?.refund_id && (
                <div className="receipt-card">
                  <strong>Refund Receipt</strong>
                  <div>Reference: {msg.data.refund_id}</div>
                  <div>Order: {msg.data.order_id}</div>
                  <div>Amount: ${Number(msg.data.amount || 0).toFixed(2)}</div>
                </div>
              )}

              {isLatest && msg.suggestedActions?.length > 0 && (
                <div className="actions-row">
                  {msg.suggestedActions.map((action, aIdx) => (
                    <button
                      key={aIdx}
                      type="button"
                      className="action-btn"
                      disabled={isLoading}
                      onClick={() => sendMessage(action.value)}
                    >
                      {action.label}
                    </button>
                  ))}
                </div>
              )}
            </div>
          );
        })}

        {isLoading && (
          <div className="loading-bubble">
            Checking order records and warehouse inventory...
          </div>
        )}
      </main>

      {errorBanner && (
        <div className="error-banner">
          <span>{errorBanner}</span>
          {lastFailedMessage && (
            <button
              type="button"
              className="retry-btn"
              onClick={() => sendMessage(lastFailedMessage, true)}
            >
              Retry
            </button>
          )}
        </div>
      )}

      <form className="composer" onSubmit={handleSubmit}>
        <input
          type="text"
          value={input}
          disabled={isLoading}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Describe your issue (e.g. 'My headphones for ORD-1001 are damaged')"
        />
        <button type="submit" disabled={isLoading || !input.trim()}>
          {isLoading ? "Sending..." : "Send"}
        </button>
      </form>
    </div>
  );
}
