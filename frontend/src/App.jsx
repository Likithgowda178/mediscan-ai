import { lazy, Suspense } from "react";
import { Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth.jsx";
import Login from "./pages/Login.jsx";
import Analyze from "./pages/Analyze.jsx";
import Models from "./pages/Models.jsx";

// These two pages use the chart library, so they load only when first opened.
const Results = lazy(() => import("./pages/Results.jsx"));
const History = lazy(() => import("./pages/History.jsx"));

function Protected({ children }) {
  const { user, ready } = useAuth();
  const loc = useLocation();
  if (!ready) return <div className="page center muted">Loading…</div>;
  if (!user) return <Navigate to="/login" state={{ from: loc.pathname }} replace />;
  return children;
}

function Logo() {
  return (
    <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="var(--brand)" />
      <path d="M6 17h5l2-6 4 12 3-8 2 2h4" stroke="#fff" strokeWidth="2.4" fill="none"
        strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function App() {
  const { user, logout } = useAuth();
  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <Logo />
          <div>
            <strong>MediScan AI</strong>
            <span className="tagline">Safety-first liver health information</span>
          </div>
        </div>
        {user && (
          <nav className="nav">
            <NavLink to="/analyze">New analysis</NavLink>
            <NavLink to="/history">History &amp; trends</NavLink>
            <NavLink to="/models">Models</NavLink>
            <span className="nav-user" title={user.email}>{user.name}</span>
            <button className="btn ghost small" onClick={logout}>Log out</button>
          </nav>
        )}
      </header>
      <main>
        <Suspense fallback={<div className="page center muted">Loading…</div>}>
        <Routes>
          <Route path="/login" element={user ? <Navigate to="/analyze" replace /> : <Login />} />
          <Route path="/analyze" element={<Protected><Analyze /></Protected>} />
          <Route path="/results/:id" element={<Protected><Results /></Protected>} />
          <Route path="/history" element={<Protected><History /></Protected>} />
          <Route path="/models" element={<Protected><Models /></Protected>} />
          <Route path="*" element={<Navigate to={user ? "/analyze" : "/login"} replace />} />
        </Routes>
        </Suspense>
      </main>
      <footer className="footer">
        MediScan AI is an informational mini-project, not a medical device. It does not diagnose or
        recommend treatment. Always consult a qualified healthcare professional.
      </footer>
    </div>
  );
}
