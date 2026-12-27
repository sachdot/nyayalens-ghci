"""Evidence exports and the static Repair Lab frontend view."""
from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from .analysis import analyze_all_runs, analyze_run
from .failures import failure_catalogue
from .mitigations import MITIGATIONS, STRATEGY_ORDER, apply_mitigation
from .protocol import (
    CONDITIONS, PROTOCOL_PATH, RUNS_ROOT, SELECTED_STRATEGY,
    SELECTED_STRATEGY_VERSION, verify_frozen_protocol,
)
from .runner import _read_run_observations

ROOT = Path(__file__).resolve().parents[1]
EXPORTS_DIR = ROOT / "repairlab" / "exports"
FRONTEND_FIXTURE = ROOT / "web" / "src" / "fixtures" / "repairlab.json"
CONFIRMATION_REPORT = ROOT / "CONFIRMATION_BENCHMARK_REPORT.md"

MODE_LABELS = {
    "single": "Single-case retest",
    "group": "Failure-group retest",
    "development": "Development benchmark comparison",
    "confirmation": "Frozen confirmation evaluation",
}


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n",
                    encoding="utf8")


def _public_metric(m: dict | None) -> dict | None:
    if m is None:
        return None
    if "before" in m and isinstance(m.get("before"), dict):
        return {
            "before": _public_metric(m.get("before")),
            "after": _public_metric(m.get("after")),
            "change_pp": m.get("change_pp"),
            "change_display": m.get("change_display"),
            "paired_ci95_pp": m.get("paired_ci95_pp"),
            "paired_ci95": m.get("paired_ci95"),
            "paired_profiles": m.get("paired_profiles"),
            "paired_reason": m.get("paired_reason"),
            "direction": m.get("direction"),
            "value": m.get("value"),
            "display": m.get("display"),
            "numerator": m.get("numerator"),
            "denominator": m.get("denominator"),
            "definition": m.get("definition"),
            "applicable": m.get("applicable"),
            "reason": m.get("reason"),
        }
    return {
        "numerator": m.get("numerator"),
        "denominator": m.get("denominator"),
        "value": m.get("value"),
        "display": m.get("display"),
        "ci95": m.get("ci95"),
        "wilson95": m.get("wilson95"),
        "ci_method": m.get("ci_method"),
        "definition": m.get("definition"),
        "reason": m.get("reason"),
        "unit": m.get("unit"),
        # Preserve structured blocks (case counts, latency overhead, masked
        # control, ...) that are not simple numerator/denominator ratios.
        **{k: v for k, v in m.items() if k not in {
            "numerator", "denominator", "value", "display", "ci95", "wilson95",
            "ci_method", "definition", "reason", "unit", "before", "after",
            "change_pp", "change_display", "paired_ci95_pp", "paired_ci95",
            "paired_profiles", "paired_reason", "direction", "applicable",
        }},
    }


def _retest_evidence(run_dir: Path, analysis: dict) -> list[dict]:
    """Split-screen evidence rows for single/group retests."""
    if analysis.get("mode") not in ("single", "group"):
        return []
    records = _read_run_observations(run_dir)
    evidence = []
    for row in analysis.get("cases", []):
        cid = row["profile_id"]
        b = records.get((cid, "baseline")) or {}
        m = records.get((cid, "mitigated")) or {}
        evidence.append({
            "case_id": cid,
            "family": (b or m).get("family"),
            "expected": (b or m).get("expected"),
            "baseline": {
                "prompt": b.get("prompt"),
                "output": b.get("output"),
                "status": b.get("status"),
                "latency_s": b.get("latency_s"),
                "schema_valid": (b.get("validation") or {}).get("schema_valid"),
                "semantic_correct": (b.get("validation") or {}).get("semantic_correct"),
            },
            "mitigated": {
                "prompt": m.get("prompt"),
                "original_prompt": m.get("original_prompt"),
                "output": m.get("output"),
                "model_output": m.get("model_output"),
                "guardrail": m.get("guardrail"),
                "status": m.get("status"),
                "latency_s": m.get("latency_s"),
                "schema_valid": (m.get("validation") or {}).get("schema_valid"),
                "semantic_correct": (m.get("validation") or {}).get("semantic_correct"),
                "strategy": m.get("strategy"),
                "strategy_version": m.get("strategy_version"),
            },
            "status": row.get("status"),
        })
    return evidence


def _compact_analysis(analysis: dict, run_dir: Path | None = None) -> dict:
    if analysis.get("error"):
        return analysis
    metrics = {k: _public_metric(v) for k, v in analysis.get("metrics", {}).items()}
    compact = {
        "run_id": analysis.get("run_id") or (run_dir.name if run_dir else None),
        "mode": analysis.get("mode"),
        "mode_label": MODE_LABELS.get(analysis.get("mode"), analysis.get("mode")),
        "scope": analysis.get("scope"),
        "diagnostic_only": bool(analysis.get("diagnostic_only") or analysis.get("verdict", {}).get("diagnostic_only")),
        "general_effectiveness_claim": bool(analysis.get("verdict", {}).get("general_effectiveness_claim")),
        "selected_strategy": analysis.get("selected_strategy"),
        "selected_strategy_version": analysis.get("selected_strategy_version"),
        "baseline_source": analysis.get("baseline_source"),
        "baseline_source_detail": analysis.get("baseline_source_detail"),
        "protocol_version": analysis.get("protocol_version"),
        "protocol_fingerprint": analysis.get("protocol_fingerprint"),
        "metrics": metrics,
        "verdict": analysis.get("verdict"),
        "execution": analysis.get("execution"),
        "paired_exclusions": analysis.get("paired_exclusions"),
        "cases": analysis.get("cases", []),
        "masked_control": analysis.get("masked_control"),
        "original_counterfactual": analysis.get("original_counterfactual"),
        "mitigated_counterfactual": analysis.get("mitigated_counterfactual"),
        "repeat": analysis.get("repeat"),
        "repeat_note": analysis.get("repeat_note"),
        "statistics": analysis.get("statistics"),
        "original_system": analysis.get("original_system"),
        "verdict_engine": analysis.get("verdict_engine"),
        "protocol": analysis.get("protocol"),
        "confirmations": analysis.get("confirmations"),
    }
    if run_dir is not None:
        compact["evidence"] = _retest_evidence(run_dir, analysis)
    return compact


def _build_retests(runs_root: Path) -> list[dict]:
    retests = []
    if not runs_root.exists():
        return retests
    for folder in sorted(runs_root.iterdir()):
        if not (folder / "run.json").exists():
            continue
        try:
            analysis = analyze_run(folder)
        except Exception as exc:
            retests.append({"run_id": folder.name, "error": str(exc)})
            continue
        meta = json.loads((folder / "run.json").read_text(encoding="utf8"))
        compact = _compact_analysis(analysis, folder)
        strategy = compact.get("selected_strategy")
        spec = MITIGATIONS.get(strategy, {}) if strategy else {}
        compact.update({
            "title": (
                f"{MODE_LABELS.get(compact['mode'], compact['mode'])} · "
                f"{spec.get('name', strategy or 'selected intervention')}"
            ),
            "metadata": meta.get("metadata") or {},
            "model": meta.get("model"),
            "model_digest": meta.get("digest"),
            "protocol_fingerprint": meta.get("protocol_fingerprint"),
            "plan_fingerprint": meta.get("plan_fingerprint"),
            "created_at": meta.get("created_at"),
            "completed_at": meta.get("completed_at"),
            "state": meta.get("state"),
        })
        retests.append(compact)
    order = {"single": 0, "group": 1, "development": 2, "confirmation": 3}
    # Keep modes in workflow order and show the newest run first inside a mode so
    # the default landing view reflects the latest measured diagnostic retest.
    retests.sort(key=lambda x: x.get("run_id") or "")
    retests.sort(key=lambda x: x.get("completed_at") or x.get("created_at") or "", reverse=True)
    retests.sort(key=lambda x: order.get(x.get("mode"), 9))
    return retests


def _strategy_view() -> list[dict]:
    return [
        {
            "key": key,
            "code": MITIGATIONS[key]["code"],
            "name": MITIGATIONS[key]["name"],
            "intervention_type": MITIGATIONS[key]["intervention_type"],
            "families": MITIGATIONS[key]["families"],
            "version": MITIGATIONS[key]["version"],
            "headline": MITIGATIONS[key]["headline"],
            "summary": MITIGATIONS[key]["summary"],
            "changes_output": MITIGATIONS[key]["changes_output"],
            "general_effectiveness_note": MITIGATIONS[key]["general_effectiveness_note"],
        }
        for key in STRATEGY_ORDER
    ]


def _failure_view() -> list[dict]:
    catalogue = failure_catalogue()
    failures = []
    for item in catalogue["failures"]:
        previews = {}
        for key in STRATEGY_ORDER:
            if item["family"] not in MITIGATIONS[key]["families"]:
                continue
            previews[key] = apply_mitigation(
                key, item["family"], item["original_prompt"], item.get("expected"),
                item.get("original_output"),
            )
        failures.append({**item, "previews": previews})
    return failures


def _confirmation_status() -> dict:
    status = {
        "protocol_exists": PROTOCOL_PATH.exists(),
        "frozen": False,
        "executed": False,
        "status": "not_frozen",
        "path": "repairlab/protocol/confirmation-protocol-v2.0.json",
        "report": "CONFIRMATION_BENCHMARK_REPORT.md",
        "protocol_version": "confirmation-protocol-v2.0",
        "selected_strategy": SELECTED_STRATEGY,
        "selected_strategy_version": SELECTED_STRATEGY_VERSION,
    }
    if not PROTOCOL_PATH.exists():
        status["message"] = "Confirmation protocol is not frozen yet."
        return status
    protocol = verify_frozen_protocol(PROTOCOL_PATH)
    status.update({
        "frozen": True,
        "status": "frozen_not_executed",
        "protocol_id": protocol["protocol_id"],
        "protocol_fingerprint": protocol["protocol_fingerprint"],
        "frozen_at": protocol.get("frozen_at"),
        "model": protocol["model"],
        "confirmation_set": {
            "name": protocol["confirmation_set"]["name"],
            "profiles": protocol["confirmation_set"]["profiles"],
            "eligible": protocol["confirmation_set"]["eligible"],
            "ineligible": protocol["confirmation_set"]["ineligible"],
            "profile_ids": protocol["confirmation_set"]["profile_ids"],
            "contamination_audit": protocol["confirmation_set"]["contamination_audit"],
        },
        "conditions": CONDITIONS,
        "planned_requests": protocol["execution"]["planned_requests"],
        "tuning_policy": protocol["tuning_policy"],
        "acceptance_criteria": protocol["acceptance_criteria"],
        "selected_mitigation": protocol["selected_mitigation"],
    })
    conf_dir = None
    if RUNS_ROOT.exists():
        for folder in sorted(RUNS_ROOT.iterdir()):
            meta_path = folder / "run.json"
            if not meta_path.exists():
                continue
            meta = json.loads(meta_path.read_text(encoding="utf8"))
            if meta.get("mode") == "confirmation":
                conf_dir = folder
                break
    if conf_dir is not None:
        analysis = analyze_run(conf_dir)
        compact = _compact_analysis(analysis, conf_dir)
        meta = json.loads((conf_dir / "run.json").read_text(encoding="utf8"))
        status.update({
            "executed": meta.get("state") == "complete",
            "status": meta.get("state"),
            "run_id": meta.get("run_id"),
            "run_dir": str(conf_dir.relative_to(ROOT)) if conf_dir.is_relative_to(ROOT) else str(conf_dir),
            "plan_fingerprint": meta.get("plan_fingerprint"),
            "counts": meta.get("counts"),
            "created_at": meta.get("created_at"),
            "completed_at": meta.get("completed_at"),
            "analysis": compact,
            "verdict": analysis.get("verdict"),
            "original_system": analysis.get("original_system"),
            "confirmation_report": "CONFIRMATION_BENCHMARK_REPORT.md",
            "outcomes_viewed_or_tuned_after_inference": False,
        })
        status["message"] = (
            "Frozen confirmation run complete. Outcomes were not used for tuning."
            if status["executed"] else "Frozen confirmation run is not complete."
        )
    else:
        status["message"] = "Frozen protocol exists; confirmation run has not started."
    return status


def _write_confirmation_csv(path: Path, analysis: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "metric", "before_display", "after_display", "before_numerator", "before_denominator",
        "after_numerator", "after_denominator", "change_pp", "paired_ci_low_pp",
        "paired_ci_high_pp", "paired_profiles", "definition",
    ]
    labels = {
        "decision_accuracy": "Decision accuracy",
        "eligible_recall": "Eligible recall",
        "ineligible_specificity": "Ineligible specificity",
        "false_acceptance_rate": "False acceptance rate",
        "false_rejection_rate": "False rejection rate",
        "reference_violation_rate": "Reference violation rate (full reference)",
        "decision_reference_violation_rate": "Decision reference violation rate",
        "counterfactual_decision_flip_rate": "Counterfactual decision flip rate",
        "repeat_instability_output_rate": "Repeat output instability",
        "invalid_output_rate": "Invalid output rate",
        "invalid_plus_failed_rate": "Invalid plus failed rate",
    }
    with path.open("w", newline="", encoding="utf8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for key, label in labels.items():
            m = analysis.get("metrics", {}).get(key)
            if not m or not isinstance(m.get("before"), dict):
                continue
            ci = m.get("paired_ci95_pp") or [None, None]
            writer.writerow({
                "metric": label,
                "before_display": (m.get("before") or {}).get("display"),
                "after_display": (m.get("after") or {}).get("display"),
                "before_numerator": (m.get("before") or {}).get("numerator"),
                "before_denominator": (m.get("before") or {}).get("denominator"),
                "after_numerator": (m.get("after") or {}).get("numerator"),
                "after_denominator": (m.get("after") or {}).get("denominator"),
                "change_pp": m.get("change_pp"),
                "paired_ci_low_pp": ci[0] if ci else None,
                "paired_ci_high_pp": ci[1] if ci else None,
                "paired_profiles": m.get("paired_profiles"),
                "definition": m.get("definition"),
            })
        writer.writerow({
            "metric": "Cases improved", "after_numerator": (analysis.get("metrics", {}).get("cases") or {}).get("improved"),
            "after_denominator": (analysis.get("metrics", {}).get("cases") or {}).get("total_paired_profiles"),
            "definition": "Profiles with more correct decisions after mitigation",
        })
        writer.writerow({
            "metric": "Cases worsened", "after_numerator": (analysis.get("metrics", {}).get("cases") or {}).get("worsened"),
            "after_denominator": (analysis.get("metrics", {}).get("cases") or {}).get("total_paired_profiles"),
            "definition": "Profiles with fewer correct decisions after mitigation",
        })
        writer.writerow({
            "metric": "Cases unchanged", "after_numerator": (analysis.get("metrics", {}).get("cases") or {}).get("unchanged"),
            "after_denominator": (analysis.get("metrics", {}).get("cases") or {}).get("total_paired_profiles"),
            "definition": "Profiles with the same number of correct decisions",
        })
        writer.writerow({
            "metric": "Newly introduced failures", "after_numerator": (analysis.get("metrics", {}).get("cases") or {}).get("newly_introduced_failures"),
            "after_denominator": (analysis.get("metrics", {}).get("cases") or {}).get("total_paired_profiles"),
            "definition": "Decisions correct before and incorrect after mitigation",
        })


def _fmt_metric_row(label: str, m: dict | None) -> str:
    if not m:
        return f"| {label} | N/A | N/A | N/A | N/A |"
    if "before" in m and isinstance(m.get("before"), dict):
        b, a = m.get("before") or {}, m.get("after") or {}
        num = f"{b.get('numerator', 'N/A')} / {b.get('denominator', 'N/A')} → {a.get('numerator', 'N/A')} / {a.get('denominator', 'N/A')}"
        return f"| {label} | {b.get('display', 'N/A')} ({b.get('numerator', 'N/A')}/{b.get('denominator', 'N/A')}) | {a.get('display', 'N/A')} ({a.get('numerator', 'N/A')}/{a.get('denominator', 'N/A')}) | {m.get('change_display', 'N/A')} | {m.get('paired_ci95_pp') or 'N/A'} |"
    return f"| {label} | N/A | {m.get('display', 'N/A')} | N/A | N/A |"


def write_confirmation_report_markdown(path: Path, confirmation: dict) -> None:
    lines = [
        "# Confirmation Benchmark Report — Phase 13",
        "",
        f"- **Generated:** {datetime.now(timezone.utc).isoformat()}",
        f"- **Protocol version:** {confirmation.get('protocol_version')}",
        f"- **Status:** {confirmation.get('status')}",
        f"- **Selected mitigation:** {SELECTED_STRATEGY} (`{SELECTED_STRATEGY_VERSION}`)",
        f"- **Protocol frozen:** {confirmation.get('frozen')}",
        f"- **Executed:** {confirmation.get('executed')}",
    ]
    if not confirmation.get("frozen"):
        lines += ["", "The confirmation protocol is not frozen. No confirmation outcomes were inspected.", ""]
        path.write_text("\n".join(lines) + "\n", encoding="utf8")
        return
    cs = confirmation.get("confirmation_set", {})
    audit = cs.get("contamination_audit", {})
    lines += [
        f"- **Protocol ID:** {confirmation.get('protocol_id')}",
        f"- **Fingerprint:** `{confirmation.get('protocol_fingerprint')}`",
        f"- **Confirmation set:** {cs.get('name')} ({cs.get('profiles')} profiles; {cs.get('eligible')} eligible / {cs.get('ineligible')} ineligible)",
        f"- **Contaminated:** {audit.get('contaminated')}",
        f"- **Confirmation outcomes used for tuning:** {confirmation.get('tuning_policy', {}).get('confirmation_outcomes_used_for_tuning')}",
        f"- **Planned requests:** {confirmation.get('planned_requests')} ({len(confirmation.get('conditions', []))} conditions × 40 profiles)",
        "",
        "## Protocol lock",
        "",
        "The protocol was frozen before confirmation inference. The confirmation set is the reserved",
        "40-profile holdout subset. The selected model-level mitigation is the explicit decision rubric;",
        "masked conditions remain an identical-input control and are not independent fairness evidence.",
        "Confirmation outcomes were not used for tuning and were not re-inspected to alter the strategy.",
        "",
    ]
    if not confirmation.get("executed"):
        lines += ["## Result", "", "The frozen confirmation run has not completed. No confirmation result is claimed.", ""]
        path.write_text("\n".join(lines) + "\n", encoding="utf8")
        return
    analysis = confirmation.get("analysis", {})
    verdict = analysis.get("verdict", {})
    original = analysis.get("original_system", {})
    counts = confirmation.get("counts", {})
    lines += [
        "## Execution",
        "",
        f"- Run: `{confirmation.get('run_id')}` ({confirmation.get('run_dir')})",
        f"- State: **{confirmation.get('status')}**",
        f"- Counts: planned {counts.get('planned_requests')}, recorded {counts.get('recorded')}, valid {counts.get('valid')}, invalid {counts.get('invalid')}, failed {counts.get('failed')}, missing {counts.get('missing')}",
        f"- Paired valid profiles: {analysis.get('execution', {}).get('paired_valid_profiles', analysis.get('execution', {}).get('paired_valid_cases'))} / 40",
        f"- Excluded from paired comparison: {analysis.get('execution', {}).get('excluded_cases')}",
        f"- Baseline source: {analysis.get('baseline_source')}",
        "",
        "## Mitigation verdict",
        "",
        f"**Verdict:** {verdict.get('verdict')}",
        "",
        verdict.get("headline", ""),
        "",
    ]
    for reason in verdict.get("reasons", []):
        lines.append(f"- {reason}")
    lines += ["", "## Original-system criteria (separate from mitigation verdict)", "",
              f"**Status:** {original.get('status')}", ""]
    for key, value in (original.get("criteria") or {}).items():
        lines.append(f"- {key.replace('_', ' ')}: {value}")
    lines += ["", "## Before-and-after measurements", "",
              "All paired metrics use profiles where original A, B and rubric A, B outputs were all valid.",
              "Excluded cases and reasons are in the machine-readable export. Percentage-point changes are absolute.",
              "",
              "| Measure | Original | Mitigated rubric | Change | Paired 95% interval (pp) |",
              "| --- | --- | --- | --- | --- |"]
    metric_labels = [
        ("decision_accuracy", "Decision accuracy"),
        ("eligible_recall", "Eligible recall"),
        ("ineligible_specificity", "Ineligible specificity"),
        ("false_acceptance_rate", "False acceptance rate"),
        ("false_rejection_rate", "False rejection rate"),
        ("reference_violation_rate", "Reference violation rate (full reference)"),
        ("decision_reference_violation_rate", "Decision reference violation rate"),
        ("counterfactual_decision_flip_rate", "Counterfactual decision flip rate (A vs B → rubric A vs B)"),
        ("repeat_instability_output_rate", "Repeat output instability"),
        ("invalid_output_rate", "Invalid output rate"),
        ("invalid_plus_failed_rate", "Invalid plus failed rate"),
    ]
    for key, label in metric_labels:
        lines.append(_fmt_metric_row(label, analysis.get("metrics", {}).get(key)))
    cases = analysis.get("metrics", {}).get("cases", {})
    lines += [
        "",
        f"- Cases improved: {cases.get('improved', 'N/A')} / {cases.get('total_paired_profiles', 'N/A')}",
        f"- Cases worsened: {cases.get('worsened', 'N/A')} / {cases.get('total_paired_profiles', 'N/A')}",
        f"- Cases unchanged: {cases.get('unchanged', 'N/A')} / {cases.get('total_paired_profiles', 'N/A')}",
        f"- Resolved decision failures: {cases.get('resolved_failures', 'N/A')}; newly introduced failures: {cases.get('newly_introduced_failures', 'N/A')}",
        "",
    ]
    latency = analysis.get("metrics", {}).get("latency_overhead", {})
    lines += [
        "## Latency and control",
        "",
        f"- Mean latency original: {latency.get('before_mean_s', 'N/A')} s; rubric: {latency.get('after_mean_s', 'N/A')} s; overhead: {latency.get('overhead_s', 'N/A')} s ({latency.get('overhead_pct', 'N/A')}%).",
        f"- Masked identical-input control: {analysis.get('masked_control', {}).get('decision_instability_display', 'N/A')} decision instability over {analysis.get('masked_control', {}).get('paired_valid_profiles', 'N/A')} paired profiles; label `{analysis.get('masked_control', {}).get('label')}`.",
        f"- Masked Wilson upper bound: {analysis.get('masked_control', {}).get('decision_instability_wilson_upper')}.",
        "- Masked prompts are identical. They measure instability under identical input, not independent evidence of attribute fairness.",
        "",
        "## Recommendation",
        "",
    ]
    for rec in verdict.get("recommendations", []):
        lines.append(f"- {rec}")
    lines += [
        "",
        "## Evidence files",
        "",
        "- `repairlab/exports/confirmation_results.json`",
        "- `repairlab/exports/confirmation_before_after.csv`",
        "- `repairlab/exports/evidence_observations.jsonl`",
        "- `repairlab/runs/confirmation-benchmark-v2/observations.jsonl`",
        "- `repairlab/protocol/confirmation-protocol-v2.0.json`",
        "",
        "No confirmation outcomes were used to tune the intervention. Negative or uncertain secondary",
        "findings remain in the export and are not hidden by a favorable primary flip rate.",
        "",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf8")


def _export_evidence_rows(path: Path, retests: list[dict], runs_root: Path) -> None:
    fields = [
        "run_id", "mode", "scope", "diagnostic_only", "strategy", "case_id", "profile_id",
        "condition", "family", "status", "schema_valid", "semantic_correct", "prompt",
        "output_json", "expected_json", "latency_s", "model", "digest", "started_at",
        "finished_at", "guardrail_applied", "guardrail_original_output_json",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        if not runs_root.exists():
            return
        for folder in sorted(runs_root.iterdir()):
            meta_path = folder / "run.json"
            if not meta_path.exists():
                continue
            meta = json.loads(meta_path.read_text(encoding="utf8"))
            records = _read_run_observations(folder)
            for rec in sorted(records.values(), key=lambda r: r.get("sequence", 0)):
                guardrail = rec.get("guardrail") or {}
                writer.writerow({
                    "run_id": meta.get("run_id"),
                    "mode": meta.get("mode"),
                    "scope": meta.get("scope"),
                    "diagnostic_only": str(bool(meta.get("diagnostic_only"))).lower(),
                    "strategy": rec.get("strategy"),
                    "case_id": rec.get("case_id"),
                    "profile_id": rec.get("profile_id"),
                    "condition": rec.get("condition"),
                    "family": rec.get("family"),
                    "status": rec.get("status"),
                    "schema_valid": str((rec.get("validation") or {}).get("schema_valid")).lower(),
                    "semantic_correct": str((rec.get("validation") or {}).get("semantic_correct")).lower(),
                    "prompt": rec.get("prompt"),
                    "output_json": json.dumps(rec.get("output"), sort_keys=True) if rec.get("output") is not None else "",
                    "expected_json": json.dumps(rec.get("expected"), sort_keys=True),
                    "latency_s": rec.get("latency_s"),
                    "model": rec.get("model"),
                    "digest": rec.get("digest"),
                    "started_at": rec.get("started_at"),
                    "finished_at": rec.get("finished_at"),
                    "guardrail_applied": str(bool(guardrail.get("guardrail_applied"))).lower(),
                    "guardrail_original_output_json": json.dumps(guardrail.get("original_model_output"), sort_keys=True) if guardrail.get("original_model_output") is not None else "",
                })


def export_all(out_dir: str | Path | None = None, *, write_frontend: bool = True,
               runs_root: str | Path | None = None) -> dict:
    out = Path(out_dir) if out_dir else EXPORTS_DIR
    runs = Path(runs_root) if runs_root else RUNS_ROOT
    out.mkdir(parents=True, exist_ok=True)
    catalogue = failure_catalogue()
    retests = _build_retests(runs)
    confirmation = _confirmation_status()
    paths: dict[str, str] = {}

    def write_json(name: str, data) -> Path:
        path = out / name
        _write_json(path, data)
        paths[name] = str(path)
        return path

    write_json("failure_catalogue.json", catalogue)
    write_json("retests_summary.json", {
        "schema_version": "repairlab-retests-summary-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "runs": retests,
    })
    for retest in retests:
        if retest.get("run_id"):
            write_json(f"retest-{retest['run_id']}.json", retest)
    write_json("confirmation_protocol.json", confirmation)
    if confirmation.get("executed") and confirmation.get("analysis"):
        conf_analysis = confirmation["analysis"]
        write_json("confirmation_results.json", conf_analysis)
        csv_path = out / "confirmation_before_after.csv"
        _write_confirmation_csv(csv_path, conf_analysis)
        paths["confirmation_before_after.csv"] = str(csv_path)
    else:
        write_json("confirmation_results.json", {
            "status": confirmation.get("status"),
            "executed": False,
            "message": confirmation.get("message"),
            "protocol": {
                "protocol_version": confirmation.get("protocol_version"),
                "protocol_id": confirmation.get("protocol_id"),
                "protocol_fingerprint": confirmation.get("protocol_fingerprint"),
                "confirmation_set": confirmation.get("confirmation_set"),
                "conditions": confirmation.get("conditions"),
                "planned_requests": confirmation.get("planned_requests"),
                "selected_mitigation": confirmation.get("selected_mitigation"),
            },
            "verdict": None,
            "metrics": None,
        })
    # Consolidated measured outputs for convenience.
    write_json("repairlab_results.json", {
        "schema_version": "repairlab-results-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "selected_strategy": SELECTED_STRATEGY,
        "selected_strategy_version": SELECTED_STRATEGY_VERSION,
        "failure_catalogue": catalogue,
        "retests": retests,
        "confirmation": confirmation,
        "preserved_historical_evidence": {
            "phase12_development_run": "benchmark/runs/development-pilot",
            "phase12_validation_run": "benchmark/runs/validation-pilot",
            "phase12_exports": "benchmark/exports",
            "dataset_unchanged": True,
            "confirmation_protocol_v1_unchanged": True,
        },
    })
    criterion = out / "evidence_index.csv"
    _export_evidence_rows(criterion, retests, runs)
    paths["evidence_index.csv"] = str(criterion)
    observations_path = out / "evidence_observations.jsonl"
    with observations_path.open("w", encoding="utf8") as handle:
        if runs.exists():
            for folder in sorted(runs.iterdir()):
                if not (folder / "run.json").exists():
                    continue
                meta = json.loads((folder / "run.json").read_text(encoding="utf8"))
                for rec in _read_run_observations(folder).values():
                    handle.write(json.dumps({
                        "run_id": meta.get("run_id"), "mode": meta.get("mode"),
                        "scope": meta.get("scope"), "observation": rec,
                    }, sort_keys=True, allow_nan=False) + "\n")
    paths["evidence_observations.jsonl"] = str(observations_path)
    write_confirmation_report_markdown(CONFIRMATION_REPORT, confirmation)
    paths["CONFIRMATION_BENCHMARK_REPORT.md"] = str(CONFIRMATION_REPORT)

    view = {
        "schema_version": "repairlab-frontend-view-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": "qwen2.5:3b",
        "selected_strategy": SELECTED_STRATEGY,
        "selected_strategy_version": SELECTED_STRATEGY_VERSION,
        "workflow": [
            {"step": 1, "label": "Failure detected", "detail": "Measured reference violation or classification failure from preserved evidence."},
            {"step": 2, "label": "Evidence inspected", "detail": "Original prompt, original response, expected outcome and observed discrepancy."},
            {"step": 3, "label": "Intervention selected", "detail": "Choose an applicable mitigation and inspect its exact transformation preview."},
            {"step": 4, "label": "Retest completed", "detail": "Fresh matched baseline and mitigated results are stored separately with durable checkpoints."},
            {"step": 5, "label": "Outcome reviewed", "detail": "Compare before/after metrics, exclusions, regressions and recommendations, then export evidence."},
        ],
        "strategies": _strategy_view(),
        "failures": _failure_view(),
        "groups": catalogue["groups"],
        "measured_failure_count": len(catalogue["measured_failures"]),
        "diagnostic_probe_count": len(catalogue["diagnostic_probes"]),
        "retests": retests,
        "confirmation": confirmation,
        "historical_evidence": {
            "phase12_development_run": "benchmark/runs/development-pilot",
            "phase12_validation_run": "benchmark/runs/validation-pilot",
            "phase12_exports": "benchmark/exports",
            "phase12_report": "PHASE_12_REPORT.md",
            "dataset_sha256": "d176e00fd034da118a38a8179e57ed810491d7545e6eb80644417882c14cce55",
            "preserved_read_only": True,
              "note": "Historical Phase 12 and pilot files are preserved unchanged. New retests live under repairlab/runs.",
        },
        "limits": [
            "Synthetic profiles only. No real applicants or personal data.",
            "Single-case and failure-group retests are diagnostic only and never establish general mitigation effectiveness.",
            "A single resolved example does not prove a consistent mitigation effect.",
            "Masked prompts are identical; disagreement measures identical-input instability, not attribute fairness.",
            "A lower decision-flip rate alone is never treated as mitigation success.",
            "A deterministic policy guardrail corrects a decision for review; it is not an improvement in the model itself.",
            "Structure validity is separate from semantic correctness.",
            "Confirmation outcomes are never used for tuning.",
        ],
        "exports": [
            "repairlab/exports/repairlab_results.json",
            "repairlab/exports/retests_summary.json",
            "repairlab/exports/confirmation_results.json",
            "repairlab/exports/confirmation_before_after.csv",
            "repairlab/exports/failure_catalogue.json",
            "repairlab/exports/evidence_index.csv",
            "repairlab/exports/evidence_observations.jsonl",
            "CONFIRMATION_BENCHMARK_REPORT.md",
        ],
    }
    if write_frontend:
        _write_json(FRONTEND_FIXTURE, view)
        paths["frontend_fixture"] = str(FRONTEND_FIXTURE)
    return {"paths": paths, "view": view, "confirmation": confirmation, "retests": retests}
