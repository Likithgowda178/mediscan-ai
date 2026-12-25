import { useState } from "react";
import FlagBadge, { FLAGS } from "./FlagBadge.jsx";
import RangeChart from "./RangeChart.jsx";

const LINES = [
  { name: "Total bilirubin", value: 1.8, unit: "mg/dL", reference_low: 0.2, reference_high: 1.2, flag: "HIGH",
    text: "Bilirubin is a yellow substance made when red blood cells break down. This value is above the printed range." },
  { name: "ALT (SGPT)", value: 78, unit: "U/L", reference_low: null, reference_high: 56, flag: "HIGH",
    text: "ALT is an enzyme found mostly in liver cells. This value is above the printed range." },
  { name: "ALP", value: 132, unit: "U/L", reference_low: 44, reference_high: 147, flag: "WITHIN",
    text: "ALP is an enzyme found in the liver and bones. This value is within the printed range." },
  { name: "Albumin", value: 3.1, unit: "g/dL", reference_low: 3.5, reference_high: 5.5, flag: "LOW",
    text: "Albumin is the main protein the liver makes. This value is below the printed range." },
];

// A small made-up report on the first page. Touching a line shows what MediScan does with it.
export default function SampleReport() {
  const [chosen, setChosen] = useState(1);
  const line = LINES[chosen];
  return (
    <figure className="sample">
      <div className="sample-paper">
        <p className="sample-title"><b>Liver function test</b><span>Sample report</span></p>
        <table>
          <thead><tr><th>Test</th><th>Result</th><th>Range</th></tr></thead>
          <tbody>
            {LINES.map((l, i) => (
              <tr key={l.name} className={i === chosen ? "chosen" : ""} onClick={() => setChosen(i)}>
                <td><button aria-pressed={i === chosen}>{l.name}</button></td>
                <td>{l.value} {l.unit}</td>
                <td>{l.reference_low == null ? `< ${l.reference_high}` : `${l.reference_low} - ${l.reference_high}`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <figcaption aria-live="polite">
        <p><strong>{line.name}</strong> <FlagBadge flag={line.flag} /></p>
        <RangeChart result={line} tone={FLAGS[line.flag].tone} limits />
        <p>{line.text}</p>
        <p className="quiet">Touch another line on the report to read it.</p>
      </figcaption>
    </figure>
  );
}
