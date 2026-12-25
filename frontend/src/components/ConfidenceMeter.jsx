import { percent } from "../labels.js";

// How sure the model is, with a line at the score it needs. This is the model's own score, not certainty.
export default function ConfidenceMeter({ value, threshold, unfamiliar = false, demo = false }) {
  const low = demo || unfamiliar || value < threshold;
  return (
    <div className="meter">
      <p>
        <strong>{percent(value)}</strong> sure of its answer.{" "}
        {demo ? "This score comes from a demo formula, so it says nothing about the scan."
          : unfamiliar ? "The image is unlike the scans it was trained on, so this score cannot be trusted."
          : low ? `It needs ${percent(threshold)}, so treat this as inconclusive.`
            : `It needs at least ${percent(threshold)}.`}
      </p>
      <div className="meter-track" aria-hidden="true">
        <div className={low ? "low" : ""} style={{ width: percent(value) }} />
        <i style={{ left: percent(threshold) }} />
      </div>
    </div>
  );
}
