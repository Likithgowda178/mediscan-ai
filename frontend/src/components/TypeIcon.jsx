// Small drawings of the five things a person can upload.
const DRAWINGS = {
  blood_test: (
    <>
      <path className="tint" d="M15 20h10v10a5 5 0 0 1-10 0z" />
      <path d="M15 11v19a5 5 0 0 0 10 0V11M12.5 6h15v5h-15zM15 20h10" />
    </>
  ),
  lft: (
    <>
      <path className="tint" d="M5 18c0-6 7-9.5 16-9.5 8 0 14 1.5 14 5.5 0 5-8 5-11 9-2.5 3.5-4 8.5-9.5 8.5C8 31.5 5 25 5 18z" />
      <path d="M5 18c0-6 7-9.5 16-9.5 8 0 14 1.5 14 5.5 0 5-8 5-11 9-2.5 3.5-4 8.5-9.5 8.5C8 31.5 5 25 5 18zM23 9c.5 4-1 8-4 11" />
    </>
  ),
  ultrasound: (
    <>
      <path className="tint" d="M16 8h8l10 19c-8 7-20 7-28 0z" />
      <path d="M16 8h8l10 19c-8 7-20 7-28 0zM13 14c4.5 2 9.5 2 14 0M9.5 20.5c7 3.5 14 3.5 21 0" />
    </>
  ),
  ct: (
    <>
      <circle className="tint" cx="20" cy="19" r="14" />
      <circle className="hole" cx="20" cy="19" r="7.5" />
      <path d="M34 19a14 14 0 1 1-28 0 14 14 0 0 1 28 0zM27.5 19a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0zM9 36h22M16 23h8" />
    </>
  ),
  mri: (
    <>
      <path className="tint" d="M20 5l15 7.5L20 20 5 12.5z" />
      <path d="M20 5l15 7.5L20 20 5 12.5zM5 20l15 7.5L35 20M5 27.5L20 35l15-7.5" />
    </>
  ),
};

export default function TypeIcon({ type, size = 40 }) {
  return (
    <svg className="type-icon" width={size} height={size} viewBox="0 0 40 40" aria-hidden="true">{DRAWINGS[type]}</svg>
  );
}
