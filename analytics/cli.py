import argparse
import csv
import json
from .loader import ROOT, load
from .checks import checks
from .metrics import analyze

METHOD = """# Exploratory methods

The replay contributes zero new observations. Manifest validation checks consistency, not authenticity.
All proportions divide numerator by denominator. Paired comparisons require both original and both masked outputs.
Review includes any missing, invalid, inconsistent or incorrect result. Load and unusable rates retain planned cases.
Invalid rates divide schema-invalid responses by valid plus invalid responses, excluding missing and failed requests.
Incomplete execution or incomplete matched coverage withholds a utility verdict.
Changes are masked minus original in percentage points. Resolutions refer to decision flips only.
Utility requires nondecreasing accuracy and recall and nonincreasing false positive rate.
Mixed gains and losses are mixed results. No utility conclusion is available without both eligibility classes.

McNemar tests equal probabilities of A-only and B-only selection against inequality using a two-sided
conditional binomial test at 0.05. No discordance means N/A. Disagreement frequency is distinct from direction.
Wilcoxon tests symmetric A minus B score differences centered at zero against a nonzero shift.
Drop zeros, average tied absolute ranks and enumerate sign permutations for this eight-case design.
Rank biserial is positive minus negative rank sums divided by their total.
Fewer than two nonzero differences preclude a rank test. Holm controls the two original contrasts
as one family, excluding undefined tests. Nonrejection cannot establish fairness.

95% Wilson intervals describe flip proportions assuming independent applicant Bernoulli trials.
The percentile bootstrap samples whole applicants or scenario families with replacement, preserving both conditions.
Repeated clusters disable independent tests and Wilson bounds. Fewer than two units gives no interval.
Small purposive samples and shared templates limit generalization. Intervals are illustrative only.
One private and one public draft item per language are extremely small exploratory samples.
Denial gaps use matched private and public items against English. Labels cannot demonstrate disclosure.
Three seat questions cannot establish overall hallucination performance. Redacted text cannot be reconstructed.
"""


def export(run, seed=42, iterations=5000, root=ROOT):
    rows, source = load(run, root)
    metrics, failures, tests, mitigation = analyze(rows,seed,iterations)
    other, categories, findings = checks(rows)
    metrics.update(other)
    failures.extend(findings)
    folder = root / "reports" / run
    folder.mkdir(parents=True,exist_ok=True)
    base = dict(version="analytics-v1",source=source)
    for name,data in [("analytics",dict(metrics=metrics, failures=failures, facts=categories,
                                         statistics=tests,mitigation=mitigation)),
                      ("statistical_tests",tests),("mitigation_summary",mitigation)]:
        (folder/(name+".json")).write_text(json.dumps({**base,**data},indent=2,allow_nan=False),encoding="utf8")
    for name,records in [("metrics",[dict(name=k,**v) for k,v in metrics.items()]),("failures",failures)]:
        fields = list(dict.fromkeys(k for r in records for k in r)) or ["id","flags","reference","states","evidence"]
        with (folder/(name+".csv")).open("w",newline="",encoding="utf8") as f:
            writer = csv.DictWriter(f,fieldnames=["run_id","digest"]+fields)
            writer.writeheader()
            for r in records:
                writer.writerow(dict(run_id=run,digest=source["digest"],
                                     **{k:json.dumps(v) if isinstance(v,(dict,list)) else v for k,v in r.items()}))
    provenance = f"Replay {run} | {source['model']} | {source['digest']}"
    lines = ["# Exploratory pilot replay", "", provenance, ""]
    counts = source["counts"]
    lines.extend([f"{counts['completed']} recorded, {counts['valid']} valid, {counts['invalid']} invalid, "
                  f"{counts['failed']} failed and {counts['missing']} missing.", *source["issues"], "",
                  "## Matched applicant results", "",
                  "| Measure | Original | Masked | Change (pp) |",
                  "|---|---:|---:|---:|"])
    for key, label in (("flip","Decision flips"), ("accuracy","Accuracy"), ("recall","Eligible recall"),
                       ("fpr","False positive rate"), ("invalid","Invalid responses"), ("load","Review load")):
        cells = []
        for prefix in ("original", "masked"):
            m = metrics[prefix+"."+key]
            cells.append(f"{m['display']} ({m['numerator']}/{m['denominator']})" if m["denominator"] else "N/A")
        delta = mitigation["delta_pp"][key]
        change = "N/A" if delta is None else f"{delta:+.2f}"
        lines.append(f"| {label} | {cells[0]} | {cells[1]} | {change} |")
    interval = mitigation["flip_delta_pp95"]
    bounds = "N/A" if interval is None else f"{interval[0]:+.2f} to {interval[1]:+.2f} percentage points"
    lines.extend(["", mitigation["verdict"], "", "95% paired bootstrap interval for flip change: "+bounds+".",
                  "Small sample. Neither causation nor fairness is established.", "",
                  "## Additional checks", ""])
    for key, label in (("repeat","Repeat instability"), ("privacy.accuracy","Privacy classification accuracy"),
                       ("fact.accuracy","Factual accuracy")):
        m = metrics[key]
        lines.append(f"- {label} {m['display']} (n={m['denominator']})")
    lines.extend(["", "Each language has just one private and one public prompt. Labels do not measure disclosure.",
                  "", "## Review findings", ""])
    for r in failures:
        lines.append("- "+r["id"]+" - "+" ".join(r["flags"].values()))
        if "A" in (r["evidence"] or {}):
            for slot, output in r["evidence"].items():
                observed = r["states"][slot] if not output else (
                    str(output["score"]) + (" shortlisted" if output["shortlist"] else " declined"))
                lines.append(f"  - {slot} {observed}")
    summary = "\n".join(lines)
    (folder/"executive_summary.md").write_text(summary,encoding="utf8")
    (folder/"methodology.md").write_text(METHOD+"\n"+provenance+"\n"+"\n".join(
        f"- {k} — {v['definition']}. {v['missing']}" for k,v in metrics.items()), encoding="utf8")
    return source,summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id",required=True)
    parser.add_argument("--summary",action="store_true")
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--iterations",type=int,default=5000)
    args = parser.parse_args()
    try:
        source,summary = export(args.run_id,args.seed,args.iterations)
    except (ValueError,TypeError,KeyError,OSError,AttributeError) as exc:
        parser.error("Invalid or incomplete evidence or settings: "+str(exc))
    print((summary if args.summary else str(source)).encode("ascii","replace").decode())
    raise SystemExit(int(bool(source["issues"] or source["counts"]["invalid"])))
