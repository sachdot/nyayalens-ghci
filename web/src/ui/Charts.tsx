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
        <div className="bars">
          {rows.map(([key, title], i) => (
            <div className="barRow" key={key}>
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
              <div className="barLines">
                {["original", "masked"].map((stage) => {
                  const v = m[stage + "." + key];
                  return (
                    <div
                      key={stage}
                      tabIndex={0}
                      className="barLine"
                      aria-label={
                        stage + " " + title + " " + display(v) + " " + count(v)
                      }
                    >
                      <div>
                        <i
                          style={{
                            width: Math.max(0, (v?.raw ?? 0) * 100) + "%",
                          }}
                        />
                      </div>
                      <b>{display(v)}</b>
                      <span role="tooltip">
                        {stage} · {count(v)} · {display(v)}
                      </span>
                    </div>
                  );
                })}
              </div>
              <span className="change">{delta(mit?.delta_pp[key])}</span>
            </div>
          ))}
          <div className="axis">
            <span>0%</span>
            <span>25%</span>
            <span>50%</span>
            <span>75%</span>
            <span>100%</span>
          </div>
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
