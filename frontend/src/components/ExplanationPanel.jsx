import FlagBadge from "./FlagBadge.jsx";

export default function ExplanationPanel({ exp }) {
  return (
    <section className="card explanation">
      <div className="section-head">
        <h2>Plain-language explanation</h2>
        <span className={`tag ${exp.source === "gemini" ? "ai" : ""}`}>
          {exp.source === "gemini" ? `AI-written (${exp.model})` : "Template (deterministic)"}
        </span>
        {exp.safety_filtered && <span className="tag warn">AI output blocked by safety filter</span>}
      </div>
      <p className="muted small">
        This text only explains results that were already checked. It cannot change a flag or a model output.
      </p>
      <p className="summary">{exp.summary}</p>
      {exp.items.length > 0 && (
        <ul className="explain-list">
          {exp.items.map((it) => (
            <li key={it.key}>
              <div className="explain-head"><b>{it.name}</b>{it.flag && <FlagBadge flag={it.flag} />}</div>
              <p>{it.text}</p>
            </li>
          ))}
        </ul>
      )}
      {exp.imaging_note && <p className="note-block"><b>Imaging:</b> {exp.imaging_note}</p>}
      {exp.ml_note && <p className="note-block"><b>Structured-marker model:</b> {exp.ml_note}</p>}
      {exp.notes?.length > 0 && <p className="muted small">{exp.notes.join(" ")}</p>}
    </section>
  );
}
