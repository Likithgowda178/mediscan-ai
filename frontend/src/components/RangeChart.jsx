import { useState } from "react";
import { FLAG_META } from "./FlagBadge.jsx";

// "Where does each value sit relative to its reference range?"
// Each row: the grey band is the reference range (lower→upper bound), the dot is the value.
// Positions are relative per test, so different units can share one chart honestly.
const BAND_START = 25; // % of track
const BAND_WIDTH = 50;

function position(r) {
  const lo = r.reference_low ?? 0;
  const hi = r.reference_high;
  if (hi == null || hi === lo) {
    // lower bound only: put the bound at the band start, scale by the bound itself
    const p = lo ? (r.value - lo) / lo : 0;
    return BAND_START + Math.max(-1, Math.min(2, p)) * BAND_WIDTH;
  }
  const p = (r.value - lo) / (hi - lo);
  return BAND_START + p * BAND_WIDTH;
}

export default function RangeChart({ results, onSelect, selectedKey }) {
  const [hover, setHover] = useState(null);
  const rows = results.filter((r) => ["LOW", "WITHIN", "HIGH"].includes(r.flag) && r.value != null);
  if (!rows.length) return null;

  return (
    <figure className="range-chart">
      <figcaption>
        <strong>Value position within each reference range</strong>
        <span className="muted"> · grey band = reference range from report (or default); dot = your value</span>
      </figcaption>
      <div className="rc-axis" aria-hidden="true">
        <span style={{ left: `${BAND_START}%` }}>lower bound</span>
        <span style={{ left: `${BAND_START + BAND_WIDTH}%` }}>upper bound</span>
      </div>
      <ul>
        {rows.map((r) => {
          const raw = position(r);
          const x = Math.max(1.5, Math.min(98.5, raw));
          const clipped = raw !== x;
          const m = FLAG_META[r.flag];
          return (
            <li key={r.key} className={selectedKey === r.key ? "selected" : ""}>
              <button className="rc-label" onClick={() => onSelect?.(r.key)} title="Show in original report">
                {r.name}
              </button>
              <div className="rc-track"
                onMouseEnter={() => setHover(r.key)} onMouseLeave={() => setHover(null)}
                onClick={() => onSelect?.(r.key)}>
                <div className="rc-band" style={{ left: `${BAND_START}%`, width: `${BAND_WIDTH}%` }} />
                <div className={`rc-dot ${m.cls}`} style={{ left: `${x}%` }}>
                  {clipped && <span className="rc-clip">{raw > x ? "›" : "‹"}</span>}
                </div>
                {hover === r.key && (
                  <div className="rc-tip" style={{ left: `${Math.min(x, 70)}%` }}>
                    <strong>{r.name}</strong>
                    <span>{r.value} {r.unit}</span>
                    <span className="muted">
                      Range {r.reference_low ?? "—"}–{r.reference_high ?? "—"} ({r.reference_source})
                    </span>
                    <span>{m.icon} {m.label}</span>
                  </div>
                )}
              </div>
              <span className={`rc-value ${m.cls}`}>
                <span aria-hidden="true">{m.icon}</span> {r.value} <small>{r.unit}</small>
              </span>
            </li>
          );
        })}
      </ul>
      <div className="legend">
        <span><i className="dot low" /> ↓ Low</span>
        <span><i className="dot within" /> ✓ Within</span>
        <span><i className="dot high" /> ↑ High</span>
        <span className="muted">‹ › = beyond chart edge</span>
      </div>
    </figure>
  );
}
