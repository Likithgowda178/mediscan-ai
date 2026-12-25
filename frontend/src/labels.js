// Words and number formats used on more than one page.
export const TYPES = {
  blood_test: "Blood test",
  lft: "Liver function test",
  ultrasound: "Ultrasound",
  ct: "CT scan",
  mri: "MRI scan",
};

export const typeId = (category, modality) => (category === "imaging" ? modality : category);

export const FEATURES = {
  age: "Age", sex_male: "Sex", total_bilirubin: "Total bilirubin", direct_bilirubin: "Direct bilirubin",
  alp: "ALP", alt: "ALT", ast: "AST", total_protein: "Total protein", albumin: "Albumin", ag_ratio: "A/G ratio",
};

export const pretty = (s) => s.replace(/_/g, " ");
export const percent = (v, digits = 0) => `${(v * 100).toFixed(digits)}%`;

export const readable = (text) => text.replaceAll("10^3", "10³").replaceAll("10^6", "10⁶").replaceAll("/uL", "/µL");
export const unitText = (unit) => (unit === "ratio" ? "" : readable(unit ?? ""));

export function rangeText(low, high) {
  if (low == null && high == null) return "no range";
  if (low == null) return `up to ${high}`;
  if (high == null) return `${low} or more`;
  return `${low} to ${high}`;
}

export const dateText = (iso) =>
  new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
