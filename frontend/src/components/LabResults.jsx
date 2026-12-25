import { useState, useSyncExternalStore } from "react";
import EvidenceViewer from "./EvidenceViewer.jsx";
import FlagBadge, { FLAGS } from "./FlagBadge.jsx";
import RangeChart from "./RangeChart.jsx";
import { percent, rangeText, readable, unitText } from "../labels.js";

const GROUPS = [
  { title: "Outside the range", flags: ["HIGH", "LOW"] },
  { title: "Within the range", flags: ["WITHIN"] },
  { title: "Not checked", flags: ["UNREADABLE", "UNSUPPORTED_UNIT", "NO_REFERENCE", "MISSING"] },
];

const wideScreen = window.matchMedia("(min-width: 960px)");
const useWideScreen = () => useSyncExternalStore(
  (changed) => { wideScreen.addEventListener("change", changed); return () => wideScreen.removeEventListener("change", changed); },
  () => wideScreen.matches);

function Details({ r, text }) {
  const facts = [
    ["Printed as", r.raw_value && `${r.raw_name ?? r.name} ${r.raw_value} ${r.raw_unit ?? ""}`],
    ["Range", r.reference_source !== "none"
      && `${rangeText(r.reference_low, r.reference_high)} ${unitText(r.unit)}, ${r.reference_source === "report" ? "printed on your report" : "MediScan's default for adults"}`],
    ["Unit", r.conversion_note],
    ["Reading", r.ocr_confidence != null && `${percent(r.ocr_confidence)} sure of the letters in this line`],
    ...r.notes.map((note) => ["Note", note]),
  ].filter(([, value]) => value);
  return (
    <>
      <p>{readable(text)}</p>
      {facts.length > 0 && (
        <dl className="facts">{facts.map(([k, v]) => <div key={k + v}><dt>{k}</dt><dd>{readable(v)}</dd></div>)}</dl>
      )}
    </>
  );
}

function Row({ r, text, open, onToggle, children }) {
  const { tone } = FLAGS[r.flag];
  const checked = tone !== "none";
  return (
    <li className={open ? "result open" : "result"}>
      <button onClick={onToggle} aria-expanded={open}>
        <span className="result-name">{r.name}</span>
        <span className="result-value">{r.value != null && <><b>{r.value}</b> {unitText(r.unit)}</>}</span>
        {checked ? <RangeChart result={r} tone={tone} limits={open} /> : <span />}
        <FlagBadge flag={r.flag} />
      </button>
      {open && <div className="result-more"><Details r={r} text={text} />{children}</div>}
    </li>
  );
}

export default function LabResults({ analysis }) {
  const { lab, explanation } = analysis;
  const groups = GROUPS.map((g) => ({ ...g, rows: lab.results.filter((r) => g.flags.includes(r.flag)) }))
    .filter((g) => g.rows.length);
  const [openKey, setOpenKey] = useState(groups[0].rows[0].key);
  const wide = useWideScreen();
  const open = lab.results.find((r) => r.key === openKey);
  const texts = Object.fromEntries(explanation.items.map((i) => [i.key, i.text]));
  const report = <EvidenceViewer analysisId={analysis.id} result={open} pages={lab.pages} />;

  return (
    <div className="lab">
      <div>
        {groups.map((g) => (
          <section key={g.title} className="result-group">
            <h2>{g.title} <span className="count">{g.rows.length}</span></h2>
            <ul>
              {g.rows.map((r) => (
                <Row key={r.key} r={r} text={texts[r.key]} open={r.key === openKey}
                  onToggle={() => setOpenKey(r.key === openKey ? null : r.key)}>
                  {!wide && r.bbox && report}
                </Row>
              ))}
            </ul>
          </section>
        ))}
        <p className="quiet">
          High, low and within range come from comparing each value with its range, using fixed rules. AI has no say in them.
        </p>
      </div>
      {wide && <div className="lab-report">{report}</div>}
    </div>
  );
}
