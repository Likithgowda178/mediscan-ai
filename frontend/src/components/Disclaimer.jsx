export default function Disclaimer({ text, compact = false }) {
  return (
    <aside className={`disclaimer ${compact ? "compact" : ""}`} role="note" aria-label="Medical disclaimer">
      <strong>Not a diagnosis.</strong> {text}
    </aside>
  );
}
