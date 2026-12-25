// Horizontal meter with a visible threshold tick. Confidence is a model score, not certainty.
export default function ConfidenceMeter({ value, threshold, label = "Confidence", unfamiliar = false }) {
  const low = unfamiliar || value < threshold;
  return (
    <div className="meter" aria-label={`${label} ${(value * 100).toFixed(0)}%, threshold ${(threshold * 100).toFixed(0)}%`}>
      <div className="meter-head">
        <span>{label}</span>
        <b>{(value * 100).toFixed(0)}%</b>
        {low && <span className="flag warn">! {unfamiliar ? "Unfamiliar image" : "Below threshold"}</span>}
      </div>
      <div className="meter-track">
        <div className={`meter-fill ${low ? "low" : ""}`} style={{ width: `${value * 100}%` }} />
        <div className="meter-threshold" style={{ left: `${threshold * 100}%` }} />
      </div>
      <div className="meter-scale">
        <span>0%</span>
        <span style={{ left: `${threshold * 100}%` }}>threshold {(threshold * 100).toFixed(0)}%</span>
        <span>100%</span>
      </div>
    </div>
  );
}
