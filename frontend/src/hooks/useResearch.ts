import { useCallback, useEffect, useRef, useState } from "react";
import {
  API_URL,
  reportExpiredSession,
  type ResearchResult,
} from "../types/research";

const errorDetail = (data: { detail?: unknown } | null) =>
  typeof data?.detail === "string"
    ? data.detail
    : "Research could not be completed. Please retry.";

export function useResearch(
  onComplete: (question: string, persona: string) => void,
) {
  const [result, setResult] = useState<ResearchResult | null>(null);
  const [logs, setLogs] = useState<string[]>([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [stopped, setStopped] = useState(false);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const controller = useRef<AbortController | null>(null);
  const runId = useRef(0);
  const onCompleteRef = useRef(onComplete);
  useEffect(() => {
    onCompleteRef.current = onComplete;
  }, [onComplete]);
  useEffect(() => () => controller.current?.abort(), []);

  const stop = useCallback(() => {
    runId.current += 1;
    controller.current?.abort();
    setRunning(false);
    setStopped(true);
  }, []);
  const reset = useCallback(() => {
    runId.current += 1;
    controller.current?.abort();
    setRunning(false);
    setResult(null);
    setLogs([]);
    setError("");
    setStopped(false);
  }, []);
  const run = async (question: string, persona: string) => {
    if (!question.trim() || question.length > 2000) {
      setError("Enter a research question between 1 and 2,000 characters.");
      return;
    }
    controller.current?.abort();
    const current = ++runId.current;
    const abort = new AbortController();
    controller.current = abort;
    const token = localStorage.getItem("auth_token");
    const headers: Record<string, string> = token
      ? { Authorization: `Bearer ${token}` }
      : {};
    setResult(null);
    setError("");
    setStopped(false);
    setLogs([]);
    setRunning(true);
    setStartedAt(Date.now());
    const accept = (data: ResearchResult) => {
      if (current !== runId.current) return;
      setResult(data);
      if (data.agent_log?.length) setLogs(data.agent_log);
      onCompleteRef.current(question, persona);
    };
    try {
      let terminal = false;
      try {
        const response = await fetch(
          `${API_URL}/query/stream?question=${encodeURIComponent(question)}&persona=${encodeURIComponent(persona)}`,
          { headers, signal: abort.signal },
        );
        if (response.status >= 400 && response.status < 500) {
          // The service refused this request; sending it again cannot succeed.
          terminal = true;
          reportExpiredSession(response.status);
          throw new Error(errorDetail(await response.json().catch(() => null)));
        }
        if (!response.ok || !response.body)
          throw new Error("Research stream unavailable");
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        const processEvent = (event: string) => {
          if (current !== runId.current) return;
          const dataLines = event
            .split("\n")
            .filter((line) => line.startsWith("data:"))
            .map((line) => line.slice(5).trim());
          if (!dataLines.length) return;
          const data = JSON.parse(dataLines.join("\n"));
          if (data.type === "log")
            setLogs((previous) => [...previous, data.message]);
          if (data.type === "result") {
            terminal = true;
            accept(data);
          }
          if (data.type === "error") {
            terminal = true;
            setError(
              data.message ||
                "This research run could not be completed. Please retry.",
            );
          }
        };
        while (true) {
          const { value, done } = await reader.read();
          buffer += decoder
            .decode(value || new Uint8Array(), { stream: !done })
            .replace(/\r\n/g, "\n");
          const events = buffer.split("\n\n");
          buffer = events.pop() || "";
          events.forEach(processEvent);
          if (done) break;
        }
        if (buffer.trim()) processEvent(buffer);
        if (!terminal)
          throw new Error("The stream ended before the brief was ready");
      } catch (streamError) {
        if (abort.signal.aborted || terminal) throw streamError;
        // Some proxies buffer SSE. The normal endpoint preserves the same result contract.
        setLogs((previous) => [
          ...previous,
          "Live updates interrupted. Waiting for the research result…",
        ]);
        const response = await fetch(`${API_URL}/query`, {
          method: "POST",
          headers: { ...headers, "Content-Type": "application/json" },
          body: JSON.stringify({ question, persona }),
          signal: abort.signal,
        });
        reportExpiredSession(response.status);
        const data = await response.json().catch(() => null);
        if (!response.ok || !data?.success) throw new Error(errorDetail(data));
        accept(data);
      }
    } catch (failure) {
      if (!abort.signal.aborted && current === runId.current)
        setError(
          failure instanceof Error
            ? failure.message
            : "Research could not be completed.",
        );
    } finally {
      if (current === runId.current) setRunning(false);
    }
  };
  return { result, logs, running, error, stopped, startedAt, run, stop, reset };
}
