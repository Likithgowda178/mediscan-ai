import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { percent } from "../labels.js";
import { AXIS } from "./chart.js";

// The model's score for every analysed slice of a CT or MRI series.
export default function SliceChart({ scores, label }) {
  return (
    <ResponsiveContainer width="100%" height={180}>
      <LineChart data={scores.map((score, i) => ({ slice: i + 1, score }))} margin={{ top: 8, right: 12, bottom: 0, left: -8 }}>
        <CartesianGrid stroke="var(--line)" vertical={false} />
        <XAxis dataKey="slice" {...AXIS} />
        <YAxis domain={[0, 1]} ticks={[0, 0.5, 1]} tickFormatter={(v) => percent(v)} {...AXIS} />
        <ReferenceLine y={0.5} stroke="var(--ink-2)" strokeDasharray="3 4" />
        <Tooltip formatter={(v) => [percent(v, 1), label]} labelFormatter={(n) => `Slice ${n}`} />
        <Line dataKey="score" stroke="var(--ink)" strokeWidth={2} isAnimationActive={false}
          dot={{ r: 4, stroke: "var(--paper)", strokeWidth: 2, fill: "var(--ink)" }} activeDot={{ r: 6 }} />
      </LineChart>
    </ResponsiveContainer>
  );
}
