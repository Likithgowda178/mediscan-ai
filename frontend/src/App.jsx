import { lazy, Suspense, useEffect } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth.jsx";
import Loading from "./components/Loading.jsx";
import Analyze from "./pages/Analyze.jsx";
import Login from "./pages/Login.jsx";

// Loaded when first opened, so the first page appears sooner.
const Results = lazy(() => import("./pages/Results.jsx"));
const History = lazy(() => import("./pages/History.jsx"));
const Models = lazy(() => import("./pages/Models.jsx"));

function Protected({ children }) {
  const { user, ready } = useAuth();
  const { pathname } = useLocation();
  if (!ready) return <Loading />;
  return user ? children : <Navigate to="/login" state={{ from: pathname }} replace />;
}

export default function App() {
  const { user, logout } = useAuth();
  const { pathname } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);

  return (
    <div className="app">
      <header className="top">
        <Link to="/" className="wordmark">MediScan AI</Link>
        {user && (
          <>
            <nav>
              <NavLink to="/analyze">Read a report</NavLink>
              <NavLink to="/history">History</NavLink>
              <NavLink to="/models">Models</NavLink>
            </nav>
            <button className="link sign-out" onClick={logout} title={`Logged in as ${user.email}`}>Log out</button>
          </>
        )}
      </header>
      <main>
        <Suspense fallback={<Loading />}>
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
      <footer>
        MediScan AI is a student project for information only, not a medical device. Please take your results to a doctor.
      </footer>
    </div>
  );
}
