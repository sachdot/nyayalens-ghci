import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  ResponsiveContainer,
  LabelList,
} from "recharts";
import { ArrowUpRight } from "lucide-react";
import { label } from "../api/contracts";
import { useData, Panel, Go } from "./shared";
export default function Distribution() {
  const { cases } = useData();
  const keys = cases.flatMap((c) => Object.keys(c.flags));
  const series = [...new Set(keys)].map((k) => ({
    name:
      k === "CHECK" &&
      cases.filter((c) => c.flags.CHECK).every((c) => c.family === "privacy")
        ? "Privacy mismatch"
        : label(k),
    value: keys.filter((x) => x === k).length,
  }));
  const n = cases.filter((c) => c.review_required).length;
  return (
    <Panel
      title="Failure distribution"
      side={
        <Go to="/failures" className="textlink">
          Explore <ArrowUpRight />
        </Go>
      }
    >
      <p>
        {n} unique cases · {keys.length} overlapping flags
      </p>
      {series.length > 0 && (
        <div className="chart" style={{ height: series.length * 40 + 28 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={series}
              layout="vertical"
              margin={{ left: 0, right: 30 }}
            >
              <XAxis
                type="number"
                allowDecimals={false}
                hide
                domain={[0, Math.max(n, 1)]}
              />
              <YAxis
                type="category"
                width={146}
                tick={{ fill: "var(--secondary)", fontSize: 13 }}
                axisLine={false}
                tickLine={false}
                dataKey="name"
              />
              <Bar
                dataKey="value"
                isAnimationActive={false}
                fill="var(--coral)"
                radius={4}
                barSize={12}
              >
                <LabelList
                  dataKey="value"
                  position="right"
                  fill="var(--text)"
                />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
          <span className="sr-only">
            {series.map((r) => r.name + " " + r.value).join(", ")}
          </span>
        </div>
      )}
      <small>
        One case can trigger several flags. Bars count affected cases per
        category.
      </small>
    </Panel>
  );
}
