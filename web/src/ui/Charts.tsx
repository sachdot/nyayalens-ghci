import { useLocation } from "react-router-dom";
import { ArrowUpRight } from "lucide-react";

import { useState, lazy, Suspense } from "react";
import { delta, count, display } from "../api/contracts";
import { useData, Panel, Go } from "./shared";
export function Performance() {
  const {
      analysis: { metrics: m, mitigation: mit },
    } = useData(),
    location = useLocation();
  const [table, setTable] = useState(false);
  const rows = [
    ["accuracy", "Decision accuracy"],
    ["recall", "Eligible recall"],
    ["flip", "Decision flip rate"],
    ["load", "Human review rate"],
  ];
  return (
    <Panel
      title="Original vs. masked"
      side={
        location.pathname !== "/mitigation" && (
          <Go className="textlink" to="/mitigation">
            Mitigation Lab <ArrowUpRight />
          </Go>
        )
      }
      className="performance"
    >
      <div className="line legend">
        <span>
          <i />
          Original
        </span>
        <span>
          <i />
          Masked
        </span>
        <span className="grow" />
        <button
          className="quiet"
          aria-pressed={table}
          onClick={() => setTable(!table)}
        >
          {table ? "Chart" : "Table"}
        </button>
      </div>
      {!table && (
        <div className="dotPlot">
          {rows.map(([key, title], i) => {
            const stages = ["original", "masked"] as const;
            const values = stages.map((stage) => m[stage + "." + key]);
            const at = values.map((v) => (v?.raw == null ? null : v.raw * 100));
            return (
              <div className="dotRow" key={key}>
                <div>
                  {title}
                  <small>
                    {i < 2
                      ? "Higher is better"
                      : i === 2
                        ? "Lower if accurate"
                        : "Policy dependent"}
                  </small>
                </div>
                <div className="dotTrack" aria-hidden="true">
                  {at[0] != null && at[1] != null && at[0] !== at[1] && (
                    <span
                      className="dotLink"
                      style={{
                        left: Math.min(at[0], at[1]) + "%",
                        width: Math.abs(at[1] - at[0]) + "%",
                      }}
                    />
                  )}
                  {values.map(
                    (v, n) =>
                      v?.wilson95 && (
                        <span
                          key={"ci" + n}
                          className={"whisker " + stages[n]}
                          title={`95% interval ${Math.round(v.wilson95[0] * 100)}% to ${Math.round(v.wilson95[1] * 100)}%`}
                          style={{
                            left: v.wilson95[0] * 100 + "%",
                            width: (v.wilson95[1] - v.wilson95[0]) * 100 + "%",
                          }}
                        />
                      ),
                  )}
                  {at.map(
                    (x, n) =>
                      x != null && (
                        <span
                          key={n}
                          className={"dot " + stages[n]}
                          style={{ left: x + "%" }}
                          title={`${stages[n]} ${count(values[n])}`}
                        />
                      ),
                  )}
                </div>
                <div className="dotValues">
                  {values.map((v, n) => (
                    <span
                      key={n}
                      aria-label={
                        stages[n] + " " + title + " " + display(v) + " " + count(v)
                      }
                    >
                      {display(v)} ({count(v)})
                    </span>
                  ))}
                </div>
                <span className="change">{delta(mit?.delta_pp[key])}</span>
              </div>
            );
          })}
          <div className="dotAxis" aria-hidden="true">
            <div>
              <span>0%</span>
              <span>25%</span>
              <span>50%</span>
              <span>75%</span>
              <span>100%</span>
            </div>
          </div>
          <small>Bars through a dot show its 95% interval where one was computed.</small>
        </div>
      )}
      <div className={table ? "scroll" : "sr-only"}>
        <table>
          <caption>Performance comparison</caption>
          <thead>
            <tr>
              <th>Measure</th>
              <th>Original</th>
              <th>Masked</th>
              <th>Change</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([key, title]) => (
              <tr key={key}>
                <th>{title}</th>
                {["original", "masked"].map((s) => (
                  <td key={s}>
                    {display(m[s + "." + key])} · {count(m[s + "." + key])}
                  </td>
                ))}
                <td>{delta(mit?.delta_pp[key])}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <small>
        Matched pairs {count(m.matched)} · Invalid original / masked{" "}
        {display(m["original.invalid"])} / {display(m["masked.invalid"])}.{" "}
        {mit?.flip_delta_pp95
          ? "95% flip change interval " +
            mit.flip_delta_pp95.join(" to ") +
            " pp."
          : ""}{" "}
        Read review load alongside coverage and errors.
      </small>
    </Panel>
  );
}

const FlagChart = lazy(() => import("./Distribution"));
export function Distribution() {
  return (
    <Suspense
      fallback={
        <Panel title="Failure distribution">
          <div role="status" className="skeleton">
            Loading chart…
          </div>
        </Panel>
      }
    >
      <FlagChart />
    </Suspense>
  );
}
