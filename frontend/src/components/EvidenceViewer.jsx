import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";

// The original report page, with the line of the selected value marked like with a highlighter.
export default function EvidenceViewer({ analysisId, result, pages }) {
  const page = result?.page || 1;
  const frame = useRef(null);
  const [view, setView] = useState(null);     // { src, width, height } in the pixels that bbox uses
  const [error, setError] = useState("");

  useEffect(() => {
    let src;
    let current = true;
    setView(null);
    setError("");
    api.evidence(analysisId, page).then(({ blob, width }) => {
      if (!current) return;
      src = URL.createObjectURL(blob);
      const img = new Image();
      img.onload = () => setView({ src, width, height: (width * img.naturalHeight) / img.naturalWidth });
      img.src = src;
    }).catch((e) => current && setError(e.message));
    return () => {
      current = false;
      if (src) URL.revokeObjectURL(src);
    };
  }, [analysisId, page]);

  const box = view && result?.bbox;
  useEffect(() => {
    if (!box) return;
    const el = frame.current;
    const mark = el.querySelector(".mark");
    el.scrollTo({ left: mark.offsetLeft - 12, top: mark.offsetTop - el.clientHeight / 2.5, behavior: "smooth" });
  }, [box]);

  return (
    <figure className="evidence">
      <div className="evidence-frame" ref={frame} tabIndex={0} aria-label={`Page ${page} of your report`}>
        {error && <p className="alert">{error}</p>}
        {!view && !error && <p className="quiet evidence-wait">Opening your report</p>}
        {view && (
          <div className="evidence-page">
            <img src={view.src} alt={`Page ${page} of the uploaded report`} />
            {box && (
              <span key={result.key} className="mark" style={{
                left: `${(box[0] / view.width) * 100 - 0.8}%`,
                top: `${(box[1] / view.height) * 100 - 0.45}%`,
                width: `${((box[2] - box[0]) / view.width) * 100 + 1.6}%`,
                height: `${((box[3] - box[1]) / view.height) * 100 + 0.9}%`,
              }} />
            )}
          </div>
        )}
      </div>
      <figcaption className="quiet">
        {result?.bbox ? `${result.name} on your report` : "Your report"}{pages > 1 && `, page ${page} of ${pages}`}
      </figcaption>
    </figure>
  );
}
