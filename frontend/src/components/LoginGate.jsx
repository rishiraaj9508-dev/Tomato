import React, { useState } from "react";
import { api } from "../api";

export default function LoginGate({ onLogin }) {
  const [mode, setMode]       = useState("login");
  const [email, setEmail]     = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole]       = useState("customer");
  const [loading, setLoading] = useState(false);
  const [error, setError]     = useState("");

  async function submit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      if (mode === "register") {
        await api.register(email, password, role);
      }
      const { access_token } = await api.login(email, password);
      const user = await api.me(access_token);
      onLogin(access_token, user);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-gate">
      <div className="login-card">
        <div className="wordmark">
          <svg width="28" height="28" viewBox="0 0 28 28" fill="none" aria-hidden="true">
            <circle cx="14" cy="17" r="10" fill="#B91C1C" />
            <path d="M14 7 Q17 2 21 4 Q17 6 17 9" stroke="#166534" strokeWidth="1.8" fill="none" />
            <path d="M14 7 Q11 2 7 4 Q11 6 11 9" stroke="#166534" strokeWidth="1.8" fill="none" />
          </svg>
          <div>
            <h1>Tomato Live</h1>
            <small>DISPATCH FLOOR</small>
          </div>
        </div>

        <div className="login-tabs">
          <button
            type="button"
            className={`login-tab ${mode === "login" ? "active" : ""}`}
            onClick={() => { setMode("login"); setError(""); }}
          >
            Sign In
          </button>
          <button
            type="button"
            className={`login-tab ${mode === "register" ? "active" : ""}`}
            onClick={() => { setMode("register"); setError(""); }}
          >
            Register
          </button>
        </div>

        {error && <div className="error-bar">{error}</div>}

        <form onSubmit={submit}>
          <div className="form-row">
            <label>Email</label>
            <input
              type="email"
              required
              autoFocus
              value={email}
              onChange={e => setEmail(e.target.value)}
              placeholder="user@example.com"
            />
          </div>
          <div className="form-row">
            <label>Password</label>
            <input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={e => setPassword(e.target.value)}
              placeholder="Min 8 characters"
            />
          </div>
          {mode === "register" && (
            <div className="form-row">
              <label>Role</label>
              <select value={role} onChange={e => setRole(e.target.value)}>
                <option value="customer">Customer</option>
                <option value="restaurant">Restaurant</option>
                <option value="rider">Rider</option>
              </select>
            </div>
          )}
          <button type="submit" disabled={loading} style={{ width: "100%", marginTop: 4 }}>
            {loading ? "WAIT..." : mode === "login" ? "SIGN IN" : "CREATE ACCOUNT"}
          </button>
        </form>

        <div style={{ marginTop: 16, fontSize: 10, color: "var(--ink-3)", fontFamily: "var(--font-mono)", lineHeight: 1.8 }}>
          TEST LOGINS:<br />
          admin@example.com / Mait@2005<br />
          Or register a new customer / rider / restaurant.
        </div>
      </div>
    </div>
  );
}
