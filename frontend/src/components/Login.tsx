import { useState } from "react";
import { ArrowRight, Loader2 } from "lucide-react";
import { API_URL } from "../types/research";

export function Login({
  onLoginSuccess,
}: {
  onLoginSuccess: (token: string, email: string) => void;
}) {
  const [isLogin, setIsLogin] = useState(true);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      const response = await fetch(
        `${API_URL}${isLogin ? "/auth/login" : "/auth/register"}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email, password }),
        },
      );
      const data = await response.json();
      if (!response.ok)
        throw new Error(
          Array.isArray(data.detail)
            ? data.detail
                .map((item: { msg: string }) =>
                  item.msg.replace("Value error, ", ""),
                )
                .join(". ")
            : data.detail || "Could not sign in. Please retry.",
        );
      localStorage.setItem("auth_token", data.access_token);
      localStorage.setItem("user_email", email);
      onLoginSuccess(data.access_token, email);
    } catch (failure) {
      setError(
        failure instanceof Error ? failure.message : "Could not sign in.",
      );
    } finally {
      setLoading(false);
    }
  };
  return (
    <div className="account-form">
      <p className="muted">
        Save your research history and continue conversations across sessions.
      </p>
      <div className="segmented-control" aria-label="Account access">
        <button
          aria-pressed={isLogin}
          onClick={() => {
            setIsLogin(true);
            setError("");
          }}
        >
          Sign in
        </button>
        <button
          aria-pressed={!isLogin}
          onClick={() => {
            setIsLogin(false);
            setError("");
          }}
        >
          Create account
        </button>
      </div>
      <form onSubmit={handleSubmit} className="form-stack">
        <label htmlFor="account-email">
          Email address
          <input
            id="account-email"
            type="email"
            autoComplete="email"
            placeholder="you@institution.edu"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </label>
        <label htmlFor="account-password">
          Password
          <input
            id="account-password"
            type="password"
            required
            minLength={isLogin ? 1 : 12}
            maxLength={128}
            autoComplete={isLogin ? "current-password" : "new-password"}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        {!isLogin && (
          <p className="field-hint">
            At least 12 characters, with uppercase, lowercase, and a number.
          </p>
        )}
        {error && (
          <p className="notice notice-error" role="alert">
            {error}
          </p>
        )}
        <button
          className="button button-primary"
          disabled={loading}
          type="submit"
        >
          {loading ? (
            <Loader2 size={17} className="animate-spin" />
          ) : (
            <ArrowRight size={17} />
          )}
          {loading ? "Please wait…" : isLogin ? "Sign in" : "Create account"}
        </button>
      </form>
      <p className="field-hint account-note">
        You can also use the workspace as a guest. Guest history is saved in
        this browser.
      </p>
    </div>
  );
}
