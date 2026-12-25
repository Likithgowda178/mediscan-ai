// Where one value sits compared with its reference range. The band is the range and the dot is the value.
// Every test uses the same picture, so values with different units can be compared at a glance.
const BAND_START = 27;   // % of the track
const BAND_WIDTH = 46;
const SIDE = 23;         // room for values outside the range, on each side

// Outside the range the scale gets tighter and tighter, so even a very high value stays on the track.
const beyond = (distance) => SIDE * (1 - Math.exp(-1.2 * distance));

function position({ value, reference_low, reference_high }) {
  const low = reference_low ?? 0;
  const width = (reference_high ?? 2 * low) - low || 1;   // with only a lower limit, the range is drawn up to twice it
  const share = (value - low) / width;
  if (share < 0) return BAND_START - beyond(-share);
  if (share > 1) return BAND_START + BAND_WIDTH + beyond(share - 1);
  return BAND_START + share * BAND_WIDTH;
}

export default function RangeChart({ result, tone, limits = false }) {
  return (
    <div className={`range ${limits ? "with-limits" : ""}`} aria-hidden="true">
      <div className="range-band" style={{ left: `${BAND_START}%`, width: `${BAND_WIDTH}%` }} />
      <div className={`range-dot ${tone}`} style={{ left: `${position(result)}%` }} />
      {limits && result.reference_low != null && <span style={{ left: `${BAND_START}%` }}>{result.reference_low}</span>}
      {limits && result.reference_high != null && (
        <span style={{ left: `${BAND_START + BAND_WIDTH}%` }}>{result.reference_high}</span>
      )}
    </div>
  );
}
