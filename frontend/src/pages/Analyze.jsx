import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, MAX_UPLOAD_BYTES } from "../api.js";
import Disclaimer from "../components/Disclaimer.jsx";
import Loading, { ReadingPage } from "../components/Loading.jsx";
import TypeIcon from "../components/TypeIcon.jsx";
import { percent } from "../labels.js";

const SAMPLES = {
  blood_test: "blood_test_report.pdf",
  lft: "lft_report.pdf",
  ultrasound: "ultrasound_sample.png",
  ct: "ct_series.zip",
  mri: "mri_series.zip",
};
const GROUPS = [["Lab reports", (o) => o.category !== "imaging"], ["Scans", (o) => o.category === "imaging"]];

const extOf = (name) => (name.match(/\.[^.]+$/)?.[0] || "").toLowerCase();
const sizeText = (bytes) => (bytes < 1e6 ? `${Math.max(1, Math.round(bytes / 1e3))} KB` : `${(bytes / 1e6).toFixed(1)} MB`);
const accepts = (o) => (o.category !== "imaging" ? "A PDF, or a clear photo of the page"
  : o.multi_file ? "A DICOM series (.dcm files or one ZIP), or a single JPG or PNG slice" : "A JPG or PNG picture");

function problemWith(files, option) {
  const wrong = files.filter((f) => !option.extensions.includes(extOf(f.name)));
  if (wrong.length) return `${wrong[0].name} cannot be used here. ${accepts(option)} works.`;
  if (files.length > 1 && !option.multi_file) return "Please add one file at a time.";
  if (files.length > 1 && files.some((f) => extOf(f.name) !== ".dcm")) return "Several files only work together if all are .dcm files of one series.";
  if (files.reduce((sum, f) => sum + f.size, 0) > MAX_UPLOAD_BYTES) return "These files are too large together. The limit is 120 MB.";
  return "";
}

function Picker({ options, chosen, onChoose }) {
  return (
    <div className="picker">
      {GROUPS.map(([title, belongs]) => (
        <fieldset key={title}>
          <legend>{title}</legend>
          {options.filter(belongs).map((o) => (
            <label key={o.id} className="pick">
              <input type="radio" name="type" checked={chosen?.id === o.id} onChange={() => onChoose(o)} />
              <TypeIcon type={o.id} />
              <span><b>{o.label}</b><small>{o.description}</small></span>
            </label>
          ))}
        </fieldset>
      ))}
    </div>
  );
}

function DropArea({ option, files, onFiles }) {
  const [over, setOver] = useState(false);
  return (
    <label className={`drop ${over ? "over" : ""} ${files.length ? "filled" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); onFiles(e.dataTransfer.files); }}>
      <input type="file" multiple={option.multi_file} accept={option.extensions.join(",")}
        onChange={(e) => { onFiles(e.target.files); e.target.value = ""; }} />
      {files.length ? (
        <>
          <b>{files.length > 1 ? `${files.length} files` : files[0].name}</b>
          <span className="quiet">{sizeText(files.reduce((sum, f) => sum + f.size, 0))}. Choose again to replace.</span>
        </>
      ) : (
        <>
          <b>Choose a file or drop it here</b>
          <span className="quiet">{accepts(option)}</span>
        </>
      )}
    </label>
  );
}

export default function Analyze() {
  const nav = useNavigate();
  const panel = useRef(null);
  const [meta, setMeta] = useState(null);
  const [option, setOption] = useState(null);
  const [files, setFiles] = useState([]);
  const [details, setDetails] = useState({ age: "", sex: "", mri_sequence: "" });
  const [error, setError] = useState("");
  const [sent, setSent] = useState(null);   // null: not started, 0 to 1: share uploaded

  useEffect(() => {
    api.meta().then(setMeta).catch((e) => setError(e.message));
  }, []);

  const change = (key) => (e) => setDetails({ ...details, [key]: e.target.value });

  function choose(o) {
    setOption(o);
    setFiles([]);
    setError("");
    // On a phone the next step is below the list, so bring it into view.
    if (window.innerWidth < 900) setTimeout(() => panel.current?.scrollIntoView({ behavior: "smooth" }), 50);
  }

  function add(list) {
    const chosen = Array.from(list);
    if (!chosen.length) return;
    const problem = problemWith(chosen, option);
    setError(problem);
    if (!problem) setFiles(chosen);
  }

  async function useSample() {
    try {
      const name = SAMPLES[option.id];
      const res = await fetch(`/samples/${name}`);
      if (!res.ok) throw new Error();
      add([new File([await res.blob()], name)]);
    } catch {
      setError("The sample could not be loaded. Please try again.");
    }
  }

  async function submit(e) {
    e.preventDefault();
    setError("");
    setSent(0);
    const { age, sex, mri_sequence } = details;
    const fields = { category: option.category, modality: option.modality };
    if (option.category !== "imaging") fields.sex = sex;
    if (option.id === "lft") fields.age = age;
    if (option.id === "mri") fields.mri_sequence = mri_sequence;
    try {
      const a = await api.analyze(fields, files, setSent);
      nav(`/results/${a.id}`);
    } catch (err) {
      setError(err.message);
      setSent(null);
    }
  }

  if (!meta) return error ? <div className="page"><p className="alert">{error}</p></div> : <Loading />;

  if (sent != null) {
    return (
      <div className="page loading" role="status">
        <ReadingPage />
        <h1>{sent < 1 ? `Sending your file, ${percent(sent)}` : option.category === "imaging" ? "Looking at your scan" : "Reading your report"}</h1>
        <p className="quiet">
          {option.category === "imaging" ? "The slices are prepared, scored and compared. This can take up to a minute."
            : "Each value is read and compared with its range. A photo takes a little longer than a PDF."}
        </p>
      </div>
    );
  }

  return (
    <div className="page">
      <h1>What do you want to read?</h1>
      <p className="lead">Choose the type first. MediScan never guesses it, because each type is checked in its own way.</p>
      <div className="analyze">
        <Picker options={meta.options} chosen={option} onChoose={choose} />
        <div className="add" ref={panel}>
          {!option ? (
            <div className="add-empty">
              <h2>What happens next</h2>
              <ol>
                <li>You choose a type and add the file.</li>
                <li>Every value is read, compared with its range and marked on your own page.</li>
                <li>You get a plain explanation to take to your doctor.</li>
              </ol>
              <p className="quiet">No file at hand? Each type has a sample to try.</p>
            </div>
          ) : (
            <form onSubmit={submit}>
              <h2>{option.label}</h2>
              <DropArea option={option} files={files} onFiles={add} />
              <p className="quiet">
                No file at hand? <button type="button" className="link" onClick={useSample}>Use a sample</button>
                {option.id === "ultrasound" && " from the Byra et al. 2018 dataset (CC BY 4.0)"}
              </p>
              {error && <p className="alert" role="alert">{error}</p>}
              <div className="fields">
                {option.category !== "imaging" && (
                  <label>
                    Sex <span className="quiet">(optional)</span>
                    <select value={details.sex} onChange={change("sex")}>
                      <option value="">Not given</option>
                      <option value="female">Female</option>
                      <option value="male">Male</option>
                    </select>
                    <small>Some ranges differ for women and men. It is only used if your report prints no range{option.id === "lft" && ", and for the pattern check"}.</small>
                  </label>
                )}
                {option.id === "lft" && (
                  <label>
                    Age <span className="quiet">(optional)</span>
                    <input type="number" inputMode="numeric" min="1" max="120" value={details.age} onChange={change("age")} />
                    <small>Only needed for the experimental pattern check.</small>
                  </label>
                )}
                {option.id === "mri" && (
                  <label>
                    MRI sequence
                    <select value={details.mri_sequence} onChange={change("mri_sequence")}>
                      <option value="">Find out from the file</option>
                      <option value="T1">T1</option>
                      <option value="T2">T2</option>
                    </select>
                  </label>
                )}
              </div>
              <button className="button main" disabled={!files.length}>
                {option.category === "imaging" ? "Analyse scan" : "Read report"}
              </button>
              {option.experimental && (
                <p className="quiet">
                  {option.demo ? "There is no trained model for this type of scan yet, so the result is only a demo."
                    : "The result comes from an experimental model, which is often wrong."}
                </p>
              )}
              <p className="quiet">This runs {option.pipeline.toLowerCase()}: {option.method}.</p>
            </form>
          )}
        </div>
      </div>
      <Disclaimer text={meta.disclaimer} />
    </div>
  );
}
