import { useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api.js";
import ConfidenceMeter from "./ConfidenceMeter.jsx";

const MOD_LABEL = { ultrasound: "Ultrasound", ct: "CT Scan", mri: "MRI Scan" };
const pretty = (s) => s.replace(/_/g, " ");

// FR12: the analysed slice next to its occlusion-sensitivity overlay.
function HighlightView({ analysisId, hl }) {
  const [src, setSrc] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let url;
    api.highlight(analysisId)
      .then((blob) => { url = URL.createObjectURL(blob); setSrc(url); })
      .catch((e) => setError(e.message));
    return () => url && URL.revokeObjectURL(url);
  }, [analysisId]);

  return (
    <figure className="highlight">
      <figcaption>
        <strong>Visual highlight · what the model reacted to</strong>
        <span className="muted small"> · {hl.method} · target “{pretty(hl.target_class)}”</span>
      </figcaption>
      {error && <div className="alert error">{error}</div>}
      {!src && !error && <div className="muted center pad">Loading highlight…</div>}
      {src && (
        <>
          <img src={src} alt={`Analysed slice and highlight map for ${pretty(hl.target_class)}`} />
          <div className="highlight-legend">
            <span>Analysed slice</span>
            <span>Overlay: <i className="hl-scale" /> low → high influence</span>
          </div>
        </>
      )}
      <p className="muted small">{hl.note}</p>
    </figure>
  );
}

export default function ImagingCard({ img, analysisId }) {
  const slices = img.input_summary.per_slice_positive_prob;
  const positive = img.class_labels[1];
  return (
    <section className="card">
      <div className="section-head">
        <h2>Imaging model output · {img.pipeline || MOD_LABEL[img.modality]}</h2>
        <span className="tag">AI model · separate from lab flags</span>
        {img.experimental && <span className="tag warn">Experimental</span>}
        {img.model_status === "demo_baseline" && <span className="tag danger">Demo baseline</span>}
      </div>
      {img.model_status === "demo_baseline" && (
        <div className="alert danger">
          <b>Demo mode.</b> No trained weights were found for this modality, so an untrained image-statistics
          heuristic produced this output. It is not a model prediction and has no clinical meaning.
        </div>
      )}
      <div className="imaging-grid">
        <div>
          <div className="prediction">
            <span className="muted">Predicted class</span>
            <strong>{pretty(img.predicted_class)}</strong>
            <span className="muted small">{img.model_name}</span>
          </div>
          <ConfidenceMeter value={img.confidence} threshold={img.confidence_threshold} unfamiliar={img.unfamiliar} />
          <div className="prob-list">
            {Object.entries(img.probabilities).map(([k, v]) => (
              <div key={k} className="prob-row">
                <span>{pretty(k)}</span>
                <div className="prob-track"><div className="prob-fill" style={{ width: `${v * 100}%` }} /></div>
                <b>{(v * 100).toFixed(1)}%</b>
              </div>
            ))}
          </div>
        </div>
        <div>
          <h3>Preprocessing applied</h3>
          <ol className="steps">{img.preprocessing.map((s) => <li key={s}>{s}</li>)}</ol>
        </div>
      </div>

      {slices && slices.length > 1 && (
        <figure className="mini-chart">
          <figcaption>
            <strong>Per-slice probability of “{pretty(positive)}”</strong>
            <span className="muted"> · {slices.length} slices · combined by {img.input_summary.aggregation}</span>
          </figcaption>
          <ResponsiveContainer width="100%" height={170}>
            <LineChart data={slices.map((p, i) => ({ slice: i + 1, p }))} margin={{ top: 8, right: 16, bottom: 0, left: -10 }}>
              <CartesianGrid stroke="#e7e7e7" vertical={false} />
              <XAxis dataKey="slice" tick={{ fontSize: 11, fill: "#666" }} stroke="#c2c2c2" />
              <YAxis domain={[0, 1]} tickFormatter={(v) => `${v * 100}%`} tick={{ fontSize: 11, fill: "#666" }} stroke="#c2c2c2" />
              <ReferenceLine y={0.5} stroke="#c2c2c2" strokeDasharray="4 4" />
              <Tooltip formatter={(v) => `${(v * 100).toFixed(1)}%`} labelFormatter={(l) => `Slice ${l}`} />
              <Line type="monotone" dataKey="p" name={pretty(positive)} stroke="#257de0" strokeWidth={2}
                dot={{ r: 4, strokeWidth: 2, stroke: "#fff", fill: "#257de0" }} activeDot={{ r: 6 }} />
            </LineChart>
          </ResponsiveContainer>
        </figure>
      )}

      {img.highlight && analysisId && <HighlightView analysisId={analysisId} hl={img.highlight} />}

      <ul className="warning-list">{img.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
    </section>
  );
}
