import { useState } from "react";
import { Check, Loader2, ThumbsDown, ThumbsUp } from "lucide-react";
import { API_URL, reportExpiredSession } from "../../types/research";

export function BriefFeedback({
  traceId,
  question,
  persona,
}: {
  traceId: string;
  question: string;
  persona: string;
}) {
  const [score, setScore] = useState<number | null>(null);
  const [comment, setComment] = useState("");
  const [status, setStatus] = useState<"idle" | "saving" | "rated" | "noted">(
    "idle",
  );
  const [error, setError] = useState("");
  const save = async (value: number, note: string) => {
    const previous = score;
    setScore(value);
    setStatus("saving");
    setError("");
    try {
      const token = localStorage.getItem("auth_token");
      const response = await fetch(`${API_URL}/api/feedback`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          trace_id: traceId,
          score: value,
          comment: note.trim() || undefined,
          query: question,
          persona,
        }),
      });
      reportExpiredSession(response.status);
      if (!response.ok) {
        const data = await response.json().catch(() => null);
        throw new Error(
          typeof data?.detail === "string"
            ? data.detail
            : "Your feedback could not be saved. Please retry.",
        );
      }
      setStatus(note.trim() ? "noted" : "rated");
    } catch (failure) {
      setScore(previous);
      setStatus(previous === null ? "idle" : "rated");
      setError(
        failure instanceof Error
          ? failure.message
          : "Your feedback could not be saved. Please retry.",
      );
    }
  };
  const saving = status === "saving";
  return (
    <section className="brief-feedback" aria-label="Brief feedback">
      <div className="feedback-question">
        <h2>Was this brief useful?</h2>
        <div>
          {(
            [
              [1, "Useful", ThumbsUp],
              [0, "Not useful", ThumbsDown],
            ] as const
          ).map(([value, label, Icon]) => (
            <button
              key={label}
              type="button"
              className="button button-secondary"
              aria-pressed={score === value}
              disabled={saving}
              onClick={() => void save(value, comment)}
            >
              <Icon size={15} />
              {label}
            </button>
          ))}
        </div>
      </div>
      {score !== null && status !== "noted" && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void save(score, comment);
          }}
        >
          <label htmlFor="feedback-comment">
            {score === 1
              ? "What helped? (optional)"
              : "What was missing or wrong? (optional)"}
          </label>
          <textarea
            id="feedback-comment"
            rows={2}
            maxLength={2000}
            value={comment}
            onChange={(event) => setComment(event.target.value)}
          />
          <button
            className="button button-secondary"
            type="submit"
            disabled={saving || !comment.trim()}
          >
            {saving && <Loader2 size={15} className="animate-spin" />}
            Save note
          </button>
        </form>
      )}
      <p className="field-hint" role="status">
        {status === "rated" && (
          <>
            <Check size={13} /> Rating saved.
          </>
        )}
        {status === "noted" && (
          <>
            <Check size={13} /> Rating and note saved. Thank you.
          </>
        )}
      </p>
      {error && (
        <p className="notice notice-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
