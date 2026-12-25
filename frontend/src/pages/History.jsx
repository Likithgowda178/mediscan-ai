import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api.js";
import FlagBadge from "../components/FlagBadge.jsx";
import Loading from "../components/Loading.jsx";
import TypeIcon from "../components/TypeIcon.jsx";
import { AXIS } from "../components/chart.js";
import { TYPES, dateText, rangeText, typeId, unitText } from "../labels.js";

const CHANGE = {
  increasing: "went up", decreasing: "went down", stable: "stayed about the same",
};

function TrendTip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="tip">
      <b>{p.value} {unitText(p.unit)}</b>
      <FlagBadge flag={p.flag} />
      <span>{dateText(p.date)}{p.date_source === "upload" && " (day it was added)"}</span>
      <span>Range {rangeText(p.reference_low, p.reference_high)}</span>
    </div>
  );
}

const Dot = ({ cx, cy, payload }) => cx == null ? null
  : <circle cx={cx} cy={cy} r={6} className={`dot ${payload.flag.toLowerCase()}`} />;

function Trends() {
  const [markers, setMarkers] = useState([]);
  const [key, setKey] = useState("");
  const [trend, setTrend] = useState(null);

  useEffect(() => {
    api.trendMarkers().then((found) => {
      const repeated = found.filter((m) => m.count > 1);
      setMarkers(repeated);
      const first = repeated.find((m) => m.latest_flag !== "WITHIN") ?? repeated[0];
      if (first) setKey(first.key);
    }).catch(() => {});
  }, []);
  useEffect(() => {
    if (key) api.trend(key).then(setTrend).catch(() => {});
  }, [key]);

  if (!markers.length) return <p className="quiet">Add two reports of the same type to see how a value changes over time.</p>;
  if (!trend) return null;
  const last = trend.points.at(-1);
  const first = trend.points[0];
  return (
    <div className="trend">
      <div>
        <label>
          Value
          <select value={key} onChange={(e) => setKey(e.target.value)}>
            {markers.map((m) => <option key={m.key} value={m.key}>{m.name} ({m.count} reports)</option>)}
          </select>
        </label>
        <p className="trend-words">
          {trend.name} {CHANGE[trend.direction]}, from {first.value} to <b>{last.value}{unitText(last.unit) && ` ${last.unit}`}</b>.
        </p>
        <p className="quiet">{trend.note}</p>
      </div>
      <figure>
        <ResponsiveContainer width="100%" height={270}>
          <LineChart data={trend.points} margin={{ top: 12, right: 16, bottom: 0, left: -6 }}>
            <CartesianGrid stroke="var(--line)" vertical={false} />
            {(last.reference_low != null || last.reference_high != null) && (
              <ReferenceArea y1={last.reference_low ?? 0} y2={last.reference_high ?? undefined} fill="var(--range)"
                fillOpacity={1} ifOverflow="extendDomain" />
            )}
            <XAxis dataKey="date" tickFormatter={dateText} minTickGap={24} padding={{ left: 28, right: 28 }} {...AXIS} />
            <YAxis domain={["auto", "auto"]} {...AXIS} />
            <Tooltip content={<TrendTip />} cursor={{ stroke: "var(--ink-2)" }} />
            <Line dataKey="value" stroke="var(--ink)" strokeWidth={2} dot={<Dot />} activeDot={{ r: 8 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
        <figcaption className="quiet">The shaded band is the range on your latest report.</figcaption>
      </figure>
    </div>
  );
}

function Entry({ item, onDelete }) {
  const [asking, setAsking] = useState(false);
  const type = typeId(item.category, item.modality);
  return (
    <li className="entry">
      <Link to={`/results/${item.id}`}>
        <TypeIcon type={type} />
        <span><b>{TYPES[type]}</b><small>{item.headline}</small></span>
        <span className="entry-date">{dateText(item.created_at)}<small>{item.original_names[0]}{item.original_names.length > 1 && ` and ${item.original_names.length - 1} more`}</small></span>
      </Link>
      {asking ? (
        <span className="entry-ask">
          Delete for good?
          <button className="link" onClick={() => onDelete(item.id)}>Delete</button>
          <button className="link" onClick={() => setAsking(false)}>Keep</button>
        </span>
      ) : <button className="link entry-ask" aria-label={`Delete ${TYPES[type]} from ${dateText(item.created_at)}`} onClick={() => setAsking(true)}>Delete</button>}
    </li>
  );
}

export default function History() {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");

  const load = () => api.list().then(setItems).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  async function remove(id) {
    try {
      await api.remove(id);
      await load();
    } catch (e) {
      setError(e.message);
    }
  }

  if (!items) return error ? <div className="page"><p className="alert">{error}</p></div> : <Loading>Opening your history</Loading>;
  if (!items.length) {
    return (
      <div className="page">
        <h1>Nothing here yet</h1>
        <p className="lead">Your reports and scans are kept here, so you can open them again and see how values change.</p>
        <Link className="button main" to="/analyze">Add your first report</Link>
      </div>
    );
  }
  return (
    <div className="page">
      <h1>Your history</h1>
      {error && <p className="alert">{error}</p>}
      <section>
        <h2>How your values changed</h2>
        <Trends key={items.length} />
      </section>
      <section>
        <h2>Reports and scans</h2>
        <ul className="entries">{items.map((item) => <Entry key={item.id} item={item} onDelete={remove} />)}</ul>
      </section>
    </div>
  );
}
