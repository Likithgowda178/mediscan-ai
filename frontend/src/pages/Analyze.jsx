import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api.js";
import Disclaimer from "../components/Disclaimer.jsx";

const extOf = (name) => (name.match(/\.[^.]+$/)?.[0] || "").toLowerCase();

function StepHeader({ n, title, done, locked }) {
  return (
    <div className={`step-header ${done ? "done" : ""} ${locked ? "locked" : ""}`}>
      <span className="step-num">{done ? "✓" : n}</span>
      <h2>{title}</h2>
      {locked && <span className="lock-note">Complete the previous step first</span>}
    </div>
  );
}

export default function Analyze() {
  const nav = useNavigate();
  const fileInput = useRef(null);
  const [meta, setMeta] = useState(null);
  const [optionId, setOptionId] = useState(null);
  const [age, setAge] = useState("");
  const [sex, setSex] = useState("");
  const [mriSeq, setMriSeq] = useState("auto");
  const [files, setFiles] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);

  useEffect(() => {
    api.meta().then(setMeta).catch((e) => setError(e.message));
  }, []);

  // Each of the five options maps to exactly one pipeline: (category, modality) on the API.
  const opt = meta?.options.find((o) => o.id === optionId);
  const category = opt?.category ?? null;
  const modality = opt?.modality ?? null;
  const selectionDone = !!opt;
  const allowed = useMemo(() => opt?.extensions || [], [opt]);
  const multi = !!opt?.multi_file;

  function choose(id) {
    setOptionId(id);
    setFiles([]);
    setError("");
  }

  function accept(list) {
    setError("");
    const arr = Array.from(list || []);
    if (!arr.length) return;
    if (!selectionDone) {
      setError("Choose the report or scan type before uploading.");
      return;
    }
    const bad = arr.filter((f) => !allowed.includes(extOf(f.name)));
    if (bad.length) {
      setError(`Rejected: ${bad.map((f) => f.name).join(", ")} — allowed for this selection: ${allowed.join(", ")}`);
      return;
    }
    if (arr.length > 1 && (!multi || arr.some((f) => extOf(f.name) !== ".dcm"))) {
      setError(multi ? "Multiple files are accepted only as a DICOM (.dcm) series." : "Please upload one file.");
      return;
    }
    setFiles(arr);
  }

  async function submit() {
    setBusy(true);
    setError("");
    const form = new FormData();
    form.append("category", category);
    if (modality) form.append("modality", modality);
    if (age) form.append("age", age);
    if (sex) form.append("sex", sex);
    if (modality === "mri" && mriSeq !== "auto") form.append("mri_sequence", mriSeq);
    files.forEach((f) => form.append("files", f));
    try {
      const a = await api.analyze(form);
      nav(`/results/${a.id}`);
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  }

  if (!meta) return <div className="page center muted">{error || "Loading…"}</div>;

  return (
    <div className="page narrow">
      <h1>New analysis</h1>
      <p className="muted">
        Selection comes first: tell MediScan what you are uploading, then upload. Uploads stay locked until
        you have chosen.
      </p>

      <section className="card step">
        <StepHeader n={1} title="What are you uploading?" done={selectionDone} />
        <div className="choice-grid five">
          {meta.options.map((o) => (
            <button key={o.id} className={`choice ${optionId === o.id ? "selected" : ""}`} onClick={() => choose(o.id)}
              aria-pressed={optionId === o.id}>
              <span className="choice-kicker">{o.pipeline} · {o.kind}</span>
              <strong>{o.label}</strong>
              <span>{o.description}</span>
              <span className="exts">{o.extensions.join(" ")}{o.multi_file ? " · DICOM series OK" : ""}</span>
              {o.experimental && <span className="tag warn">Experimental</span>}
            </button>
          ))}
        </div>
        {opt && <p className="muted small method-note">Pipeline: {opt.method}</p>}
      </section>

      {selectionDone && (
        <section className="card step">
          <StepHeader n={2} title="Optional details" done />
          <div className="detail-grid">
            {category !== "imaging" && (
              <label>
                Sex
                <select value={sex} onChange={(e) => setSex(e.target.value)}>
                  <option value="">Prefer not to say</option>
                  <option value="female">Female</option>
                  <option value="male">Male</option>
                </select>
                <small className="muted">Used only for sex-specific default ranges when the report prints none.</small>
              </label>
            )}
            {category === "lft" && (
              <label>
                Age
                <input type="number" min="1" max="120" value={age} onChange={(e) => setAge(e.target.value)} />
                <small className="muted">Needed for the experimental structured-marker (Random Forest) model.</small>
              </label>
            )}
            {modality === "mri" && (
              <label>
                MRI sequence
                <select value={mriSeq} onChange={(e) => setMriSeq(e.target.value)}>
                  <option value="auto">Auto-detect from DICOM</option>
                  <option value="T1">T1</option>
                  <option value="T2">T2</option>
                </select>
              </label>
            )}
            {category === "imaging" && modality !== "mri" && (
              <p className="muted">No extra details are needed for this modality.</p>
            )}
          </div>
        </section>
      )}

      <section className={`card step ${selectionDone ? "" : "is-locked"}`}>
        <StepHeader n={3} title="Upload" locked={!selectionDone} />
        <div
          className={`dropzone ${drag ? "drag" : ""} ${selectionDone ? "" : "disabled"}`}
          onDragOver={(e) => { e.preventDefault(); if (selectionDone) setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); accept(e.dataTransfer.files); }}
          onClick={() => selectionDone && fileInput.current?.click()}
          role="button"
          tabIndex={selectionDone ? 0 : -1}
          aria-disabled={!selectionDone}
          onKeyDown={(e) => e.key === "Enter" && selectionDone && fileInput.current?.click()}
        >
          {selectionDone ? (
            <>
              <strong>Drop {multi ? "file(s)" : "a file"} here or click to browse</strong>
              <span className="muted">Accepted for {opt?.label}: {allowed.join(", ")}</span>
            </>
          ) : (
            <>
              <strong>🔒 Upload locked</strong>
              <span className="muted">Select one of the five report or scan types above.</span>
            </>
          )}
          <input ref={fileInput} type="file" hidden multiple={multi} accept={allowed.join(",")}
            disabled={!selectionDone} onChange={(e) => { accept(e.target.files); e.target.value = ""; }} />
        </div>
        {files.length > 0 && (
          <ul className="file-list">
            {files.slice(0, 6).map((f) => (
              <li key={f.name}>{f.name} <span className="muted">({(f.size / 1024).toFixed(0)} KB)</span></li>
            ))}
            {files.length > 6 && <li className="muted">…and {files.length - 6} more</li>}
          </ul>
        )}
        {error && <div className="alert error">{error}</div>}
        <button className="btn primary block" disabled={!files.length || busy} onClick={submit}>
          {busy ? "Analysing… (OCR and models can take a moment)" : "Analyse"}
        </button>
      </section>

      <Disclaimer text={meta.disclaimer} />
    </div>
  );
}
