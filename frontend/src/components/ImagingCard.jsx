import { lazy, Suspense, useEffect, useState } from "react";
import { api } from "../api.js";
import { percent, pretty } from "../labels.js";
import Bars from "./Bars.jsx";
import ConfidenceMeter from "./ConfidenceMeter.jsx";

const SliceChart = lazy(() => import("./SliceChart.jsx"));   // brings the chart library, only needed for a series

// Drag to uncover what the model reacted to. The file holds both pictures side by side: slice, 8 px gap, overlay.
function HighlightView({ analysisId, hl }) {
  const [src, setSrc] = useState(null);
  const [error, setError] = useState("");
  const [shown, setShown] = useState(55);
  useEffect(() => {
    let url;
    api.highlight(analysisId)
      .then((blob) => { url = URL.createObjectURL(blob); setSrc(url); })
      .catch((e) => setError(e.message));
    return () => url && URL.revokeObjectURL(url);
  }, [analysisId]);

  if (error) return <p className="alert">{error}</p>;
  return (
    <figure className="scan">
      <div className="scan-screen">
        {src && (
          <>
            <img src={src} alt="The analysed slice" />
            <div className="scan-overlay" style={{ clipPath: `inset(0 ${100 - shown}% 0 0)` }}>
              <img src={src} alt={`The same slice, coloured where the model reacted for ${pretty(hl.target_class)}`} />
            </div>
            <i className="scan-edge" style={{ left: `${shown}%` }} />
            <input type="range" min="0" max="100" value={shown} onChange={(e) => setShown(Number(e.target.value))}
              aria-label="How much of the picture shows what the model reacted to" />
          </>
        )}
      </div>
      <figcaption>
        <span className="scan-key"><i /> weak to strong reaction</span>
        <p className="quiet">Drag across the picture to compare. {hl.note}</p>
      </figcaption>
    </figure>
  );
}

export default function ImagingCard({ img, note, analysisId }) {
  const scores = img.input_summary.per_slice_positive_prob;
  const finding = pretty(img.class_labels[1]);
  const demo = img.model_status === "demo_baseline";
  return (
    <section className="model">
      <div className="model-columns">
        {img.highlight && <HighlightView analysisId={analysisId} hl={img.highlight} />}
        <div>
          <h2>{demo ? "What the demo formula answered" : "What the model answered"}</h2>
          <p className="model-answer">{pretty(img.predicted_class)}</p>
          <ConfidenceMeter value={img.confidence} threshold={img.confidence_threshold} unfamiliar={img.unfamiliar} demo={demo} />
          <Bars max={1} format={(v) => percent(v, 1)}
            rows={Object.entries(img.probabilities).map(([label, value]) => ({ label: pretty(label), value }))} />
          <h3>Before you rely on this</h3>
          <p>{note}</p>
          <ul className="cautions">{img.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </div>
      </div>
      {scores?.length > 1 && (
        <div className="model-section">
          <h3>Score for “{finding}” in each of the {scores.length} slices</h3>
          <Suspense fallback={<div style={{ height: 180 }} />}><SliceChart scores={scores} label={finding} /></Suspense>
        </div>
      )}
      <details className="model-section">
        <summary>How the image was prepared</summary>
        <ol>{img.preprocessing.map((s) => <li key={s}>{s}</li>)}</ol>
        <p className="quiet">{img.model_name}</p>
      </details>
    </section>
  );
}
