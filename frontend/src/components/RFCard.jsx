import { FEATURES } from "../labels.js";
import Bars from "./Bars.jsx";
import ConfidenceMeter from "./ConfidenceMeter.jsx";

export default function RFCard({ rf, note }) {
  if (!rf.available) {
    return (
      <section className="model">
        <h2>Experimental pattern check</h2>
        <p>{note}</p>
      </section>
    );
  }
  const inputs = Object.entries(rf.features_used).map(([k, v]) => `${FEATURES[k]} ${k === "sex_male" ? (v ? "male" : "female") : v}`);
  return (
    <section className="model">
      <div className="model-columns">
        <div>
          <h2>Experimental pattern check</h2>
          <p>{note}</p>
          <ConfidenceMeter value={Math.max(rf.probability, 1 - rf.probability)} threshold={rf.confidence_threshold} />
          <ul className="cautions">{rf.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </div>
        <div>
          <h3>What this model looks at most</h3>
          <Bars max={rf.top_feature_importance[0].importance} format={(v) => v.toFixed(3)}
            rows={rf.top_feature_importance.map((f) => ({ label: FEATURES[f.feature], value: f.importance }))} />
          <p className="quiet">It used: {inputs.join(", ")}. It was trained on {rf.trained_on.replace("ILPD file:", "the file")}.</p>
        </div>
      </div>
    </section>
  );
}
