// A short list of labelled bars. `max` is the value of a full bar.
export default function Bars({ rows, max, format }) {
  return (
    <dl className="bars">
      {rows.map((r) => (
        <div key={r.label}>
          <dt>{r.label}</dt>
          <dd><span className="bar"><i style={{ width: `${(r.value / max) * 100}%` }} /></span>{format(r.value)}</dd>
        </div>
      ))}
    </dl>
  );
}
