import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api } from "../api.js";
import { FLAG_META } from "../components/FlagBadge.jsx";

import { typeLabel } from "../labels.js";
const DIRECTION = { increasing: "↗ Increasing", decreasing: "↘ Decreasing", stable: "→ Stable",
  insufficient_data: "Need at least 2 reports" };
const FLAG_FILL = { LOW: "#257de0", WITHIN: "#0aac23", HIGH: "#dc3c3d" };

function TrendTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  const m = FLAG_META[p.flag];
  return (
    <div className="chart-tip">
      <b>{p.date}{p.date_source === "upload" ? " (upload date)" : ""}</b>
      <span>{p.value} {p.unit}</span>
      <span className="muted">Range {p.reference_low ?? "—"}–{p.reference_high ?? "—"}</span>
      <span>{m.icon} {m.label}</span>
    </div>
  );
}

function FlagDot({ cx, cy, payload }) {
  if (cx == null) return null;
  return <circle cx={cx} cy={cy} r={5} fill={FLAG_FILL[payload.flag]} stroke="#fff" strokeWidth={2} />;
}

function Trends() {
  const [markers, setMarkers] = useState([]);
  const [key, setKey] = useState("");
  const [trend, setTrend] = useState(null);

  useEffect(() => {
    api.trendMarkers().then((m) => {
      setMarkers(m);
      const first = m.find((x) => x.count > 1) || m[0];
      if (first) setKey(first.key);
    });
  }, []);
  useEffect(() => {
    if (key) api.trend(key).then(setTrend);
  }, [key]);

  if (!markers.length) {
    return <p className="muted">Upload lab reports to see biomarker trends over time.</p>;
  }
  const last = trend?.points.at(-1);
  return (
    <div>
      <div className="filter-row">
        <label>
          Biomarker
          <select value={key} onChange={(e) => setKey(e.target.value)}>
            {markers.map((m) => <option key={m.key} value={m.key}>{m.name} ({m.count} report{m.count > 1 ? "s" : ""})</option>)}
          </select>
        </label>
        {trend && <span className="trend-dir">{DIRECTION[trend.direction]}</span>}
      </div>
      {trend && trend.points.length > 0 && (
        <figure className="mini-chart">
          <figcaption>
            <strong>{trend.name} across reports ({last.unit})</strong>
            <span className="muted"> · shaded band = latest reference range · dot colour = rule-based flag</span>
          </figcaption>
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={trend.points} margin={{ top: 10, right: 20, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="#e7e7e7" vertical={false} />
              {last.reference_low != null || last.reference_high != null ? (
                <ReferenceArea y1={last.reference_low ?? 0} y2={last.reference_high ?? undefined}
                  fill="#0aac23" fillOpacity={0.08} stroke="none" ifOverflow="extendDomain" />
              ) : null}
              <XAxis dataKey="date" tick={{ fontSize: 11, fill: "#666" }} stroke="#c2c2c2" />
              <YAxis tick={{ fontSize: 11, fill: "#666" }} stroke="#c2c2c2" width={48} />
              <Tooltip content={<TrendTooltip />} cursor={{ stroke: "#c2c2c2" }} />
              <Line type="monotone" dataKey="value" stroke="#666" strokeWidth={2} dot={<FlagDot />}
                activeDot={{ r: 7 }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
          <p className="muted small">
            {trend.note}
            {trend.points.some((p) => p.date_source === "upload")
              && " No readable date was found on some reports, so their upload date is used."}
          </p>
        </figure>
      )}
    </div>
  );
}

export default function History() {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");

  const load = () => api.list().then(setItems).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  async function remove(id) {
    if (!window.confirm("Delete this analysis and its uploaded file? This cannot be undone.")) return;
    await api.remove(id);
    load();
  }

  return (
    <div className="page">
      <h1>History &amp; trends</h1>
      <section className="card">
        <h2>Biomarker trends</h2>
        <Trends key={items?.length} />
      </section>
      <section className="card">
        <h2>Past analyses</h2>
        {error && <div className="alert error">{error}</div>}
        {items && items.length === 0 && (
          <p className="muted">No analyses yet. <Link to="/analyze">Start one</Link>.</p>
        )}
        {items && items.length > 0 && (
          <div className="table-wrap">
            <table className="lab-table">
              <thead><tr><th>Date</th><th>Type</th><th>File</th><th>Summary</th><th /></tr></thead>
              <tbody>
                {items.map((h) => (
                  <tr key={h.id}>
                    <td>{new Date(h.created_at).toLocaleString()}</td>
                    <td>{typeLabel(h.category, h.modality)}</td>
                    <td className="ellipsis">{h.original_names.join(", ")}</td>
                    <td>{h.headline}</td>
                    <td className="row-actions">
                      <Link className="btn small" to={`/results/${h.id}`}>Open</Link>
                      <button className="btn ghost small" onClick={() => remove(h.id)}>Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
