// One label per analysis type, matching the five pipelines on the selection screen.
const TYPES = {
  blood_test: { label: "Blood Test", pipeline: 1 },
  lft: { label: "Liver Function Test", pipeline: 2 },
  ultrasound: { label: "Ultrasound", pipeline: 3 },
  ct: { label: "CT Scan", pipeline: 4 },
  mri: { label: "MRI Scan", pipeline: 5 },
};

const typeOf = (category, modality) => TYPES[category === "imaging" ? modality : category];

export function typeLabel(category, modality) {
  return typeOf(category, modality)?.label ?? category;
}

export function pipelineLabel(category, modality) {
  const t = typeOf(category, modality);
  return t ? `Pipeline ${t.pipeline} · ${t.label}` : category;
}
