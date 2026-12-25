export default function Disclaimer({ text }) {
  return <aside className="disclaimer" aria-label="Medical disclaimer"><strong>This is not a diagnosis.</strong> {text}</aside>;
}
