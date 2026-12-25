import { useEffect, useState } from "react";

// After a quiet period the online server needs a few seconds to start, so say so instead of just waiting.
export default function Loading({ children = "Loading" }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 3500);
    return () => clearTimeout(timer);
  }, []);
  return (
    <div className="page loading" role="status">
      <ReadingPage />
      <p>{children}</p>
      {slow && <p className="quiet">The server is waking up. This takes a few seconds after a quiet period.</p>}
    </div>
  );
}

// A page whose lines are marked one after another: what MediScan does while you wait.
export function ReadingPage() {
  return (
    <div className="reading" aria-hidden="true">
      {[78, 62, 84, 55, 70].map((width, i) => <i key={i} style={{ width: `${width}%`, "--n": i }} />)}
    </div>
  );
}
