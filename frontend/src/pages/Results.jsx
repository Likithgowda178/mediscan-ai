import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, downloadBlob } from "../api.js";
import Disclaimer from "../components/Disclaimer.jsx";
import ExplanationPanel from "../components/ExplanationPanel.jsx";
import ImagingCard from "../components/ImagingCard.jsx";
import LabResults from "../components/LabResults.jsx";
import Loading from "../components/Loading.jsx";
import RFCard from "../components/RFCard.jsx";
import { TYPES, dateText, typeId } from "../labels.js";

const ANSWERS = {
  normal: "The model sees a normal-looking liver",
  fatty_liver: "The model sees signs it links to fatty liver",
  no_lesion_detected: "The model sees no lesion-like area",
  lesion_suspected: "The model sees an area it links to lesions",
  liver_not_in_slice: "The model finds no liver in these slices",
  liver_in_slice: "The model finds the liver in these slices",
};

// The one thing to know first, as a sentence.
function headline({ lab, imaging }) {
  if (lab) {
    const { HIGH, LOW, WITHIN } = lab.summary;
    const outside = HIGH + LOW;
    const checked = outside + WITHIN;
    if (!checked) return "None of the values could be checked";
    if (!outside) return checked === 1 ? "The one checked value is within its range" : `All ${checked} checked values are within their range`;
    return `${outside} of ${checked} checked values ${outside === 1 ? "is" : "are"} outside the range`;
  }
  if (imaging.model_status === "demo_baseline") return "Demo result, not from a trained model";
  if (imaging.low_confidence) return "Inconclusive: the model is not sure about this scan";
  return ANSWERS[imaging.predicted_class] ?? "The model has an answer";
}

export default function Results() {
  const { id } = useParams();
  const [a, setA] = useState(null);
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState(false);

  useEffect(() => {
    setA(null);
    api.get(id).then(setA).catch((e) => setError(e.message));
  }, [id]);

  async function exportPdf() {
    setExporting(true);
    setError("");
    try {
      downloadBlob(await api.exportPdf(id), `mediscan_${id.slice(0, 8)}.pdf`);
    } catch (e) {
      setError(e.message);
    } finally {
      setExporting(false);
    }
  }

  if (!a && error) return <div className="page"><p className="alert">{error}</p><Link to="/history">Go to your history</Link></div>;
  if (!a) return <Loading>Opening your results</Loading>;

  const { age, sex } = a.patient_context;
  const files = a.file.original_names;
  const about = [TYPES[typeId(a.category, a.modality)], files.length > 1 ? `${files.length} files` : files[0],
    a.lab?.report_date ? `report dated ${a.lab.report_date}` : `added ${dateText(a.created_at)}`, age && `age ${age}`, sex];

  return (
    <div className="page results">
      <header className="results-head">
        <div>
          <h1>{headline(a)}</h1>
          <p className="quiet">{about.filter(Boolean).join(", ")}</p>
        </div>
        <button className="button" onClick={exportPdf} disabled={exporting}>
          {exporting ? "Preparing PDF" : "Download PDF"}
        </button>
      </header>
      {error && <p className="alert">{error}</p>}
      <ExplanationPanel exp={a.explanation} />
      {a.warnings.length > 0 && <ul className="cautions">{a.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
      {a.lab && <LabResults analysis={a} />}
      {a.imaging && <ImagingCard img={a.imaging} note={a.explanation.imaging_note} analysisId={a.id} />}
      {a.rf_prediction && <RFCard rf={a.rf_prediction} note={a.explanation.ml_note} />}
      <Disclaimer text={a.disclaimer} />
      <p className="results-next"><Link className="button main" to="/analyze">Add another report or scan</Link></p>
    </div>
  );
}
