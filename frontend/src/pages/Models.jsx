import { useEffect, useState } from "react";
import { api } from "../api.js";

const STATUS = { trained: "Trained weights loaded", demo_baseline: "Demo baseline (no trained weights)" };

function Confusion({ cm, labels }) {
  return (
    <table className="confusion">
      <thead><tr><th>true ↓ / predicted →</th>{labels.map((l) => <th key={l}>{l}</th>)}</tr></thead>
      <tbody>
        {cm.map((row, i) => (
          <tr key={labels[i]}><th>{labels[i]}</th>{row.map((v, j) => <td key={j} className={i === j ? "diag" : ""}>{v}</td>)}</tr>
        ))}
      </tbody>
    </table>
  );
}

export default function Models() {
  const [health, setHealth] = useState(null);
  const [rf, setRf] = useState(null);
  useEffect(() => {
    api.health().then(setHealth);
    api.rfMetrics().then(setRf);
  }, []);
  if (!health) return <div className="page center muted">Loading…</div>;
  const t = rf?.metrics?.test;
  const cv = rf?.metrics?.cross_validation;
  const pct = (v) => `${(v * 100).toFixed(1)}%`;

  return (
    <div className="page narrow">
      <h1>Models &amp; system status</h1>
      <section className="card">
        <h2>Components</h2>
        <table className="lab-table">
          <tbody>
            <tr><th>Database</th><td>{health.database.backend} · {health.database.reachable ? "reachable" : "unreachable"}</td></tr>
            <tr><th>OCR engines</th><td>{health.ocr_engines.length ? health.ocr_engines.join(", ")
              : "none installed. Digital PDFs still work; scanned PDFs and images need Tesseract or EasyOCR"}</td></tr>
            <tr><th>Gemini explanations</th><td>{health.gemini_configured ? "configured" : "not configured, so template explanations are used"}</td></tr>
            {Object.entries(health.imaging_models).map(([m, s]) => (
              <tr key={m}><th>Imaging: {m}</th><td>{STATUS[s]}</td></tr>
            ))}
            <tr><th>Random Forest</th><td>{health.random_forest.available ? `available · ${health.random_forest.trained_on}` : "not trained"}</td></tr>
          </tbody>
        </table>
      </section>

      {rf?.available && t && (
        <section className="card">
          <h2>Random Forest: held-out test evaluation</h2>
          <p className="muted small">Trained on: {rf.trained_on}. Split {JSON.stringify(rf.metrics.split)}.</p>
          <div className="stat-row">
            {["accuracy", "precision", "recall", "f1", "roc_auc"].map((k) => (
              <div className="stat" key={k}><span>{k.replace("_", "-").toUpperCase()}</span><b>{t[k] ?? "—"}</b></div>
            ))}
          </div>
          {cv && (
            <p className="muted small">
              This is one split of a small dataset. Over {cv.folds * cv.repeats} cross-validation runs the accuracy
              is {pct(cv.accuracy.mean)} ± {pct(cv.accuracy.std)} and the ROC-AUC {cv.roc_auc.mean.toFixed(2)}.
              Always answering “liver patient” would give {pct(cv.majority_class_accuracy)}.
            </p>
          )}
          <h3>Confusion matrix (test, n={t.n})</h3>
          <Confusion cm={t.confusion_matrix} labels={t.confusion_matrix_labels} />
          <h3>Feature importance</h3>
          <div className="prob-list">
            {rf.feature_importance.map((f) => (
              <div className="prob-row" key={f.feature}>
                <span>{f.feature}</span>
                <div className="prob-track"><div className="prob-fill"
                  style={{ width: `${(f.importance / rf.feature_importance[0].importance) * 100}%` }} /></div>
                <b>{f.importance.toFixed(3)}</b>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
