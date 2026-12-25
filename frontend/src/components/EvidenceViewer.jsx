import { useEffect, useState } from "react";
import { api } from "../api.js";

// Shows the original report page with the selected value's row highlighted.
// Bounding boxes are stored in the evidence image's own pixel frame.
export default function EvidenceViewer({ analysisId, result, pages }) {
  const page = result?.page || 1;
  const [src, setSrc] = useState(null);
  const [size, setSize] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let url;
    setSrc(null);
    setError("");
    api.evidence(analysisId, page)
      .then((blob) => { url = URL.createObjectURL(blob); setSrc(url); })
      .catch((e) => setError(e.message));
    return () => url && URL.revokeObjectURL(url);
  }, [analysisId, page]);

  const box = result?.bbox;
  return (
    <div className="evidence">
      <div className="evidence-head">
        <strong>Evidence: original report</strong>
        <span className="muted">
          {result ? (box ? `${result.name} · page ${page} of ${pages}` : `${result.name} has no location (not found in report)`)
            : "Select a test to highlight where it was read from"}
        </span>
      </div>
      {error && <div className="alert error">{error}</div>}
      {!src && !error && <div className="muted center pad">Loading page…</div>}
      {src && (
        <div className="evidence-frame">
          <div className="evidence-inner">
          <img src={src} alt={`Report page ${page}`}
            onLoad={(e) => setSize({ w: e.target.naturalWidth, h: e.target.naturalHeight })} />
          {box && size && (
            <div className="evidence-box" style={{
              left: `${(box[0] / size.w) * 100 - 0.6}%`,
              top: `${(box[1] / size.h) * 100 - 0.4}%`,
              width: `${((box[2] - box[0]) / size.w) * 100 + 1.2}%`,
              height: `${((box[3] - box[1]) / size.h) * 100 + 0.8}%`,
            }} ref={(el) => {
              const frame = el?.closest(".evidence-frame");
              if (frame) frame.scrollTo({ top: Math.max(0, el.offsetTop - 160), behavior: "smooth" });
            }} />
          )}
          </div>
        </div>
      )}
    </div>
  );
}
