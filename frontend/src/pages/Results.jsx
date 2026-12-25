import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, downloadBlob } from "../api.js";
import Disclaimer from "../components/Disclaimer.jsx";
import ExplanationPanel from "../components/ExplanationPanel.jsx";
import ImagingCard from "../components/ImagingCard.jsx";
import LabResults from "../components/LabResults.jsx";
import RFCard from "../components/RFCard.jsx";

import { pipelineLabel } from "../labels.js";

export default function Results() {
  const { id } = useParams();
  const [a, setA] = useState(null);
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState(false);

  useEffect(() => {
    api.get(id).then(setA).catch((e) => setError(e.message));
  }, [id]);

  async function exportPdf() {
    setExporting(true);
    try {
      downloadBlob(await api.exportPdf(id), `mediscan_${id.slice(0, 8)}.pdf`);
    } catch (e) {
      setError(e.message);
    } finally {
      setExporting(false);
    }
  }

  if (error) return <div className="page narrow"><div className="alert error">{error}</div></div>;
  if (!a) return <div className="page center muted">Loading results…</div>;

  return (
    <div className="page">
      <div className="results-head">
        <div>
          <span className="choice-kicker">{pipelineLabel(a.category, a.modality)}</span>
          <h1>Results dashboard</h1>
          <p className="muted small">
            {new Date(a.created_at).toLocaleString()} · {a.file.original_names.join(", ")}
            {a.patient_context?.age ? ` · age ${a.patient_context.age}` : ""}
            {a.patient_context?.sex ? ` · ${a.patient_context.sex}` : ""}
          </p>
        </div>
        <div className="actions">
          <button className="btn primary" onClick={exportPdf} disabled={exporting}>
            {exporting ? "Preparing…" : "Download PDF report"}
          </button>
          <Link className="btn ghost" to="/analyze">New analysis</Link>
        </div>
      </div>

      <Disclaimer text={a.disclaimer} compact />

      {a.warnings.length > 0 && (
        <ul className="warning-list top">{a.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
      )}

      {a.lab && <LabResults analysis={a} />}
      {a.imaging && <ImagingCard img={a.imaging} analysisId={a.id} />}
      {a.rf_prediction && <RFCard rf={a.rf_prediction} />}
      <ExplanationPanel exp={a.explanation} />
      <Disclaimer text={a.disclaimer} />
    </div>
  );
}
