import { useEffect, useState } from "react";
import { api } from "../api.js";
import Bars from "../components/Bars.jsx";
import Loading from "../components/Loading.jsx";
import { FEATURES, TYPES, percent } from "../labels.js";

const SCORES = [["accuracy", "Accuracy"], ["precision", "Precision"], ["recall", "Recall"], ["f1", "F1 score"], ["roc_auc", "ROC-AUC"]];

function Confusion({ matrix }) {
  return (
    <table className="confusion">
      <thead><tr><td /><th>Model said “not a patient”</th><th>Model said “liver patient”</th></tr></thead>
      <tbody>
        {["Was not a patient", "Was a liver patient"].map((label, i) => (
          <tr key={label}><th>{label}</th>{matrix[i].map((n, j) => <td key={j} className={i === j ? "right" : ""}>{n}</td>)}</tr>
        ))}
      </tbody>
    </table>
  );
}

export default function Models() {
  const [health, setHealth] = useState(null);
  const [rf, setRf] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    Promise.all([api.health().then(setHealth), api.rfMetrics().then(setRf)]).catch((e) => setError(e.message));
  }, []);
  if (error) return <div className="page"><p className="alert">{error}</p></div>;
  if (!health || !rf) return <Loading />;

  const { test, cross_validation: cv } = rf.metrics ?? {};
  const parts = [
    ["Explanations", health.gemini_configured, health.gemini_configured ? "Gemini, screened by the safety filter"
      : "Standard wording, because no Gemini key is set"],
    ...Object.entries(health.imaging_models).map(([m, s]) => [TYPES[m], s === "trained",
      s === "trained" ? "Trained model, experimental" : "Demo only: no trained model yet"]),
    ["Pattern check", health.random_forest.available, health.random_forest.available
      ? `Random Forest, trained on ${health.random_forest.trained_on.replace("ILPD file:", "the ILPD table")}` : "No trained model"],
    ["Storage", health.database.reachable, health.database.backend === "mongodb"
      ? (health.database.reachable ? "MongoDB, connected" : "MongoDB cannot be reached") : "A folder on this computer"],
  ];

  return (
    <div className="page">
      <h1>What is behind the results</h1>
      <p className="lead">
        High, low and within range come from fixed rules, never from AI. The models below are experiments, and this page shows how
        often they are right.
      </p>
      <section>
        <h2>Running now</h2>
        <dl className="parts">
          {parts.map(([name, on, text]) => (
            <div key={name}><dt>{name}</dt><dd><i className={on ? "on" : ""} aria-hidden="true" />{text}</dd></div>
          ))}
        </dl>
      </section>
      {test && (
        <section className="model">
          <h2>How good is the pattern check?</h2>
          <p>
            On {test.n} records it had never seen, it was right {percent(test.accuracy)} of the time.
            {cv && ` Over ${cv.folds * cv.repeats} repeated tests the average is ${percent(cv.accuracy.mean, 1)}, while always
            answering “liver patient” would be right ${percent(cv.majority_class_accuracy, 1)} of the time. So it stays experimental.`}
          </p>
          <dl className="scores">
            {SCORES.map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{test[key].toFixed(2)}</dd></div>)}
          </dl>
          <div className="model-columns">
            <div>
              <h3>Right and wrong answers</h3>
              <Confusion matrix={test.confusion_matrix} />
            </div>
            <div>
              <h3>What it looks at most</h3>
              <Bars max={rf.feature_importance[0].importance} format={(v) => v.toFixed(3)}
                rows={rf.feature_importance.map((f) => ({ label: FEATURES[f.feature], value: f.importance }))} />
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
