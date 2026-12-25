import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import SampleReport from "../components/SampleReport.jsx";

export default function Login() {
  const { login, register } = useAuth();
  const nav = useNavigate();
  const from = useLocation().state?.from;
  const [isNew, setIsNew] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const change = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (isNew) await register(form.name, form.email, form.password);
      else await login(form.email, form.password);
      nav(from || "/analyze", { replace: true });
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <div className="page welcome">
      <div className="welcome-words">
        <h1>Read your liver report line by line</h1>
        <p className="lead">
          Add a blood test, liver function test or scan. MediScan finds each value on the page, compares it with the
          printed range and explains it in plain words.
        </p>
      </div>
      <SampleReport />
      <form className="sign-in" onSubmit={submit}>
        <h2>{isNew ? "Create your account" : "Log in"}</h2>
        {isNew && (
          <label>Name<input value={form.name} onChange={change("name")} required maxLength={80} autoComplete="name" /></label>
        )}
        <label>Email<input type="email" value={form.email} onChange={change("email")} required autoComplete="email" /></label>
        <label>
          Password
          <span className="password">
            <input type={showPassword ? "text" : "password"} value={form.password} onChange={change("password")} required
              minLength={isNew ? 8 : undefined} autoComplete={isNew ? "new-password" : "current-password"} />
            <button type="button" onClick={() => setShowPassword(!showPassword)}>{showPassword ? "Hide" : "Show"}</button>
          </span>
          {isNew && <small>At least 8 characters.</small>}
        </label>
        {error && <p className="alert" role="alert">{error}</p>}
        <button className="button main" disabled={busy}>
          {busy ? "One moment" : isNew ? "Create account" : "Log in"}
        </button>
        <p>
          {isNew ? "Already have an account?" : "New here?"}{" "}
          <button type="button" className="link" onClick={() => { setIsNew(!isNew); setError(""); }}>
            {isNew ? "Log in" : "Create an account"}
          </button>
        </p>
        {isNew && (
          <p className="quiet">
            This is a student project. Reports are kept in your account until you delete them, so cover names and
            numbers you do not want to store.
          </p>
        )}
      </form>
    </div>
  );
}
