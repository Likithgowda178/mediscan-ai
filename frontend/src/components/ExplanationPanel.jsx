// The short summary above the results. The text for each value is shown with that value (LabResults).
export default function ExplanationPanel({ exp }) {
  return (
    <section className="summary">
      <p>{exp.summary}</p>
      <p className="quiet">
        {exp.source === "gemini"
          ? `Written by Gemini (${exp.model}) from the checked results, then screened for unsafe wording.`
          : exp.safety_filtered
            ? "Gemini's text did not pass the safety check, so this is MediScan's standard wording."
            : "This is MediScan's standard wording, made from the checked results without AI."}
      </p>
    </section>
  );
}
