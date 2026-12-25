import { useState } from "react";
import EvidenceViewer from "./EvidenceViewer.jsx";
import FlagBadge from "./FlagBadge.jsx";
import RangeChart from "./RangeChart.jsx";

const fmtRange = (r) => {
  if (r.reference_low == null && r.reference_high == null) return "—";
  if (r.reference_low == null) return `≤ ${r.reference_high}`;
  if (r.reference_high == null) return `≥ ${r.reference_low}`;
  return `${r.reference_low} – ${r.reference_high}`;
};

export default function LabResults({ analysis }) {
  const lab = analysis.lab;
  const [selected, setSelected] = useState(lab.results.find((r) => r.bbox)?.key || null);
  const sel = lab.results.find((r) => r.key === selected);
  const s = lab.summary;

  return (
    <section className="card">
      <div className="section-head">
        <h2>Rule-based results</h2>
        <span className="tag">Deterministic · not AI</span>
      </div>
      <p className="muted small">
        Extraction: {lab.extraction_method} · {lab.pages} page(s)
        {lab.report_date ? ` · report date ${lab.report_date}` : ""}. Flags come only from comparing each value
        with its reference range.
      </p>
      <div className="stat-row">
        <div className="stat high"><span>↑ High</span><b>{s.HIGH}</b></div>
        <div className="stat low"><span>↓ Low</span><b>{s.LOW}</b></div>
        <div className="stat within"><span>✓ Within</span><b>{s.WITHIN}</b></div>
        <div className="stat muted"><span>Not assessed</span>
          <b>{s.MISSING + s.UNREADABLE + s.UNSUPPORTED_UNIT + s.NO_REFERENCE}</b></div>
      </div>

      <div className="lab-grid">
        <RangeChart results={lab.results} onSelect={setSelected} selectedKey={selected} />
        <EvidenceViewer analysisId={analysis.id} result={sel} pages={lab.pages} />
      </div>

      <div className="table-wrap">
        <table className="lab-table">
          <thead>
            <tr><th>Test</th><th>As printed</th><th>Standardized</th><th>Reference</th><th>Flag</th><th>Notes</th></tr>
          </thead>
          <tbody>
            {lab.results.map((r) => (
              <tr key={r.key} className={selected === r.key ? "selected" : ""} onClick={() => setSelected(r.key)}>
                <td><b>{r.name}</b></td>
                <td className="mono">{r.raw_value ?? "—"} {r.raw_unit ?? ""}</td>
                <td className="mono">{r.value ?? "—"} {r.value != null ? r.unit : ""}</td>
                <td className="mono">
                  {fmtRange(r)}
                  {r.reference_source !== "none" && (
                    <span className={`src ${r.reference_source}`}>{r.reference_source === "report" ? "report" : "default"}</span>
                  )}
                </td>
                <td><FlagBadge flag={r.flag} /></td>
                <td className="notes">
                  {r.conversion_note && <div>{r.conversion_note}</div>}
                  {r.notes.map((n) => <div key={n}>{n}</div>)}
                  {r.ocr_confidence != null && <div>OCR confidence {(r.ocr_confidence * 100).toFixed(0)}%</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
