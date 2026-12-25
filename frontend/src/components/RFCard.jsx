import ConfidenceMeter from "./ConfidenceMeter.jsx";

const FEATURE_LABEL = {
  age: "Age", sex_male: "Sex (male=1)", total_bilirubin: "Total bilirubin", direct_bilirubin: "Direct bilirubin",
  alp: "ALP", alt: "ALT", ast: "AST", total_protein: "Total protein", albumin: "Albumin", ag_ratio: "A/G ratio",
};

export default function RFCard({ rf }) {
  return (
    <section className="card">
      <div className="section-head">
        <h2>Structured-marker model (Random Forest)</h2>
        <span className="tag warn">Experimental</span>
        <span className="tag">Separate from lab flags</span>
      </div>
      {!rf.available ? (
        <div className="alert info">Not run: {rf.reason}</div>
      ) : (
        <div className="imaging-grid">
          <div>
            <p className="muted small">
              Predicts the public dataset's own label: <i>{rf.target_label}</i>. Trained on: {rf.trained_on}.
            </p>
            <div className="prediction">
              <span className="muted">Probability of the dataset's “liver patient” class</span>
              <strong>{(rf.probability * 100).toFixed(0)}%</strong>
              <span className="muted small">{(rf.vote_share * 100).toFixed(0)}% of trees voted for that class</span>
            </div>
            <ConfidenceMeter value={Math.max(rf.probability, 1 - rf.probability)} threshold={rf.confidence_threshold}
              label="Model confidence" />
          </div>
          <div>
            <h3>Most influential features (training)</h3>
            <div className="prob-list">
              {rf.top_feature_importance.map((f) => (
                <div key={f.feature} className="prob-row">
                  <span>{FEATURE_LABEL[f.feature] || f.feature}</span>
                  <div className="prob-track">
                    <div className="prob-fill" style={{ width: `${(f.importance / rf.top_feature_importance[0].importance) * 100}%` }} />
                  </div>
                  <b>{f.importance.toFixed(3)}</b>
                </div>
              ))}
            </div>
            <p className="muted small">
              Inputs used: {Object.entries(rf.features_used).map(([k, v]) => `${FEATURE_LABEL[k] || k} ${v}`).join(" · ")}
            </p>
          </div>
        </div>
      )}
      {rf.warnings?.length > 0 && <ul className="warning-list">{rf.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
    </section>
  );
}
