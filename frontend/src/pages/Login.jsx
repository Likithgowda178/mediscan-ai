import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth.jsx";

export default function Login() {
  const { login, register } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (mode === "login") await login(form.email, form.password);
      else await register(form.name, form.email, form.password);
      nav(loc.state?.from || "/analyze", { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page auth-page">
      <section className="auth-intro">
        <h1>Understand your liver reports — safely.</h1>
        <p>
          MediScan AI reads Blood Test and Liver Function Test reports and liver imaging, then explains the
          results in plain language.
        </p>
        <ul className="checklist">
          <li><b>You choose</b> the report type first. Nothing is auto-guessed.</li>
          <li><b>Rules, not AI,</b> decide whether a value is LOW, WITHIN or HIGH.</li>
          <li><b>AI only explains</b> already-checked results, and never diagnoses or prescribes.</li>
          <li><b>Model outputs</b> always show their confidence and experimental status.</li>
        </ul>
      </section>
      <form className="card auth-card" onSubmit={submit}>
        <div className="tabs">
          <button type="button" className={mode === "login" ? "active" : ""} onClick={() => setMode("login")}>
            Log in
          </button>
          <button type="button" className={mode === "register" ? "active" : ""} onClick={() => setMode("register")}>
            Create account
          </button>
        </div>
        {mode === "register" && (
          <label>Full name<input value={form.name} onChange={set("name")} required maxLength={80} /></label>
        )}
        <label>Email<input type="email" value={form.email} onChange={set("email")} required autoComplete="email" /></label>
        <label>
          Password
          <input type="password" value={form.password} onChange={set("password")} required minLength={8}
            autoComplete={mode === "login" ? "current-password" : "new-password"} />
          {mode === "register" && <small className="muted">At least 8 characters.</small>}
        </label>
        {error && <div className="alert error">{error}</div>}
        <button className="btn primary block" disabled={busy}>
          {busy ? "Please wait…" : mode === "login" ? "Log in" : "Create account"}
        </button>
      </form>
    </div>
  );
}
