// A flag always has a shape and a word, so colour never carries the meaning alone.
export const FLAGS = {
  HIGH: { label: "High", tone: "high", path: "M8 13V3M3.5 7.5 8 3l4.5 4.5" },
  LOW: { label: "Low", tone: "low", path: "M8 3v10M3.5 8.5 8 13l4.5-4.5" },
  WITHIN: { label: "Within range", tone: "within", path: "M3 8.5 6.5 12 13 4.5" },
  MISSING: { label: "Not in the report", tone: "none", path: "M4 8h8" },
  UNREADABLE: { label: "Could not be read", tone: "none", path: "M5.5 6a2.5 2.5 0 1 1 3.5 2.3C8.3 8.6 8 9 8 10M8 13v.01" },
  UNSUPPORTED_UNIT: { label: "Unknown unit", tone: "none", path: "M8 3v6.5M8 13v.01" },
  NO_REFERENCE: { label: "No range to compare", tone: "none", path: "M4 8h8" },
};

export default function FlagBadge({ flag }) {
  const { label, tone, path } = FLAGS[flag];
  return (
    <span className={`flag ${tone}`}>
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d={path} /></svg>
      {label}
    </span>
  );
}
