// Flags always carry an icon + text label, so colour never carries meaning alone.
export const FLAG_META = {
  LOW: { icon: "↓", label: "Low", cls: "low" },
  WITHIN: { icon: "✓", label: "Within range", cls: "within" },
  HIGH: { icon: "↑", label: "High", cls: "high" },
  MISSING: { icon: "∅", label: "Missing", cls: "muted" },
  UNREADABLE: { icon: "?", label: "Unreadable", cls: "warn" },
  UNSUPPORTED_UNIT: { icon: "!", label: "Unsupported unit", cls: "warn" },
  NO_REFERENCE: { icon: "–", label: "No reference", cls: "muted" },
};

export default function FlagBadge({ flag }) {
  const m = FLAG_META[flag] || { icon: "", label: flag, cls: "muted" };
  return (
    <span className={`flag ${m.cls}`} title={flag}>
      <span aria-hidden="true">{m.icon}</span> {m.label}
    </span>
  );
}
