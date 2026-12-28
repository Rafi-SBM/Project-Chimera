import { useEffect, useRef, useState } from "react";
import { MessageSquare, ArrowUp, Loader2 } from "lucide-react";
import { BriefContent } from "./BriefContent";
import { Dialog } from "./workspace/Dialog";
import {
  API_URL,
  reportExpiredSession,
  type Brief,
  type Evidence,
} from "../types/research";
interface ChatMessage {
  type: "user" | "bot";
  text: string;
  timestamp: string;
}
export function ChatBot({
  context,
  searchQuery,
  identity = "guest",
}: {
  context: { brief: Brief; evidence: Evidence[] };
  searchQuery: string;
  identity?: string;
}) {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sessionId, setSessionId] = useState("");
  const [mode, setMode] = useState(
    "Answers use this brief and its source evidence.",
  );
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const storageKey = `chimera-chat:${identity}:${searchQuery}`;
  const bottomRef = useRef<HTMLDivElement>(null);
  const requestRef = useRef<AbortController | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const controller = new AbortController();
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey) || "null");
      if (saved?.sessionId) setSessionId(saved.sessionId);
      if (Array.isArray(saved?.messages))
        setMessages(
          saved.messages.filter(
            (message: ChatMessage) => typeof message.text === "string",
          ),
        );
      const token = localStorage.getItem("auth_token");
      if (saved?.sessionId && token) {
        fetch(
          `${API_URL}/api/chat/sessions/${encodeURIComponent(saved.sessionId)}`,
          {
            headers: { Authorization: `Bearer ${token}` },
            signal: controller.signal,
          },
        )
          .then(async (response) => {
            if (response.ok) {
              const data = await response.json();
              setMessages(
                data.messages.map(
                  (message: { role: string; content: string }) => ({
                    type: message.role === "user" ? "user" : "bot",
                    text: message.content,
                    timestamp: new Date().toISOString(),
                  }),
                ),
              );
            }
          })
          .catch(() => {});
      }
    } catch {
      localStorage.removeItem(storageKey);
    }
    return () => {
      controller.abort();
      requestRef.current?.abort();
    };
  }, [storageKey]);
  useEffect(() => {
    if (open)
      bottomRef.current?.scrollIntoView({
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
          ? "instant"
          : "smooth",
        block: "nearest",
      });
  }, [messages, loading, open]);
  const send = async (text = input) => {
    if (!text.trim() || loading) return;
    const user: ChatMessage = {
      type: "user",
      text,
      timestamp: new Date().toISOString(),
    };
    const previous = messages;
    setMessages([...previous, user]);
    setInput("");
    setLoading(true);
    setError("");
    const controller = new AbortController();
    requestRef.current = controller;
    try {
      const token = localStorage.getItem("auth_token");
      const response = await fetch(`${API_URL}/api/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          message: text,
          session_id: sessionId || undefined,
          history: previous
            .slice(-10)
            .map((message) => ({
              role: message.type === "user" ? "user" : "assistant",
              content: message.text,
            })),
          context,
        }),
        signal: controller.signal,
      });
      reportExpiredSession(response.status);
      const data = await response.json();
      if (!response.ok)
        throw new Error(
          typeof data.detail === "string"
            ? data.detail
            : "The response could not be loaded. Please retry.",
        );
      const bot: ChatMessage = {
        type: "bot",
        text: data.response || "No answer was returned.",
        timestamp: new Date().toISOString(),
      };
      setSessionId(data.session_id);
      setMessages([...previous, user, bot]);
      setMode(
        data.mode === "llm"
          ? "Source-grounded AI response · Not independently audited"
          : "Provider unavailable · Unverified context summary",
      );
      localStorage.setItem(
        storageKey,
        JSON.stringify({
          sessionId: data.session_id,
          messages: [...previous, user, bot].slice(-40),
        }),
      );
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(
          failure instanceof Error
            ? failure.message
            : "Could not connect. Please retry.",
        );
        setInput(text);
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
        setTimeout(() => inputRef.current?.focus(), 0);
      }
    }
  };
  return (
    <>
      <button
        className="chatbot-toggle"
        onClick={() => setOpen(true)}
        aria-label="Discuss this brief"
      >
        <MessageSquare size={17} />
        <span>Discuss this brief</span>
      </button>
      {open && (
        <Dialog
          title="Discuss the evidence"
          placement="drawer"
          onClose={() => setOpen(false)}
        >
          <div className="chatbot-window">
            <p className="chatbot-context">{searchQuery}</p>
            <p className="chatbot-mode">{mode}</p>
            <div
              className="chatbot-messages"
              role="log"
              aria-label="Research conversation"
              aria-live="polite"
            >
              {!messages.length && (
                <div className="chatbot-welcome">
                  <MessageSquare size={27} strokeWidth={1.4} />
                  <h3>Ask about this brief.</h3>
                  <p>
                    Ask about a finding, a study’s methods, or where the
                    evidence disagrees.
                  </p>
                </div>
              )}
              {messages.map((message, index) => (
                <div className={`chat-message ${message.type}`} key={index}>
                  <span className="chat-message-author">
                    {message.type === "user" ? "You" : "Chimera"}
                  </span>
                  <div className="message-content">
                    <BriefContent text={message.text} />
                  </div>
                </div>
              ))}
              {loading && (
                <div className="chatbot-thinking" role="status">
                  <Loader2 size={16} className="animate-spin" />
                  Reading the source context…
                </div>
              )}
              <div ref={bottomRef} />
            </div>
            {!messages.length && (
              <div className="chatbot-suggestions">
                {[
                  "What are the main limitations?",
                  "Explain the conflicting findings",
                  "Which sources support the consensus?",
                ].map((question) => (
                  <button key={question} onClick={() => void send(question)}>
                    {question}
                    <ArrowUp size={13} />
                  </button>
                ))}
              </div>
            )}
            {error && (
              <div className="notice notice-error" role="alert">
                {error}
              </div>
            )}
            <form
              className="chatbot-input"
              onSubmit={(event) => {
                event.preventDefault();
                void send();
              }}
            >
              <label className="sr-only" htmlFor="chat-question">
                Ask about the source evidence
              </label>
              <textarea
                id="chat-question"
                ref={inputRef}
                rows={2}
                placeholder="Ask about the evidence…"
                value={input}
                maxLength={2000}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    void send();
                  }
                }}
              />
              <button
                className="chat-send"
                disabled={loading || !input.trim()}
                aria-label="Send question"
                type="submit"
              >
                <ArrowUp size={19} />
              </button>
            </form>
            <p className="chatbot-disclaimer">
              AI answers can be incomplete. Check the original studies.
            </p>
          </div>
        </Dialog>
      )}
    </>
  );
}
