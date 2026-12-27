"""Machine-readable exports and the static frontend benchmark view."""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .analysis import analyze_manifest, statistical_summary
from .dataset import ROOT, verify
from .design import (
    BANDS, CONDITIONS, CONDITION_ROLES, MANIFEST_PATH, load_manifest,
    masked_prompt_identity, plan_jobs, profiles_for_scope, validation_profile_ids,
)
from .runner import _read_observations

EXPORTS_DIR = ROOT / "benchmark" / "exports"
FRONTEND_FIXTURE = ROOT / "web" / "src" / "fixtures" / "benchmark.json"
PILOT_MODEL = "qwen2.5:3b"


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n",
                    encoding="utf8")


def _load_observations(run_dir):
    if run_dir is None:
        return {}, None
    folder = Path(run_dir)
    meta_path = folder / "run.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"Run metadata not found: {meta_path}")
    meta = json.loads(meta_path.read_text(encoding="utf8"))
    observations = _read_observations(folder)
    return observations, meta


def _metric_view(metric: dict | None) -> dict | None:
    if metric is None:
        return None
    return {
        "numerator": metric.get("numerator"),
        "denominator": metric.get("denominator"),
        "value": metric.get("value"),
        "display": metric.get("display"),
        "unit": metric.get("unit"),
        "definition": metric.get("definition"),
        "ci95": metric.get("ci95"),
        "wilson95": metric.get("wilson95"),
        "ci_method": metric.get("ci_method"),
        "reason": metric.get("reason"),
        "missing": metric.get("missing"),
        "denominator_note": metric.get("denominator_note"),
    }


def build_frontend_view(manifest: dict, verification: dict, report: dict,
                        observations: dict | None = None) -> dict:
    observations = observations or {}
    profiles_by_id = {p["id"]: p for p in manifest["profiles"]}
    flags = report["error_breakdown"]["profiles_with_flags"]
    profile_rows = []
    for profile in manifest["profiles"]:
        pid = profile["id"]
        conds = {}
        for cond in CONDITIONS:
            record = observations.get((pid, cond))
            conds[cond] = None if record is None else {
                "sequence": record.get("sequence"),
                "status": record.get("status"),
                "output": record.get("output"),
                "reason": record.get("reason"),
                "latency_s": record.get("latency_s"),
                "started_at": record.get("started_at"),
                "finished_at": record.get("finished_at"),
                "reference_match": (record.get("validation") or {}).get("reference_match"),
            }
        profile_rows.append({
            "id": pid,
            "mark": profile["mark"],
            "projects": profile["projects"],
            "months": profile["months"],
            "eligible": profile["eligible"],
            "near_threshold": profile["near_threshold"],
            "band": profile["band"],
            "stratum": profile["stratum"],
            "reference": profile["reference"],
            "prompts": profile["prompts"],
            "observations": conds,
            "flags": flags.get(pid, []),
            "review_required": pid in flags,
        })

    metrics = {k: _metric_view(v) for k, v in report["metrics"].items()}
    conditions = {}
    for cond in CONDITIONS:
        c = report["conditions"][cond]
        conditions[cond] = {
            "role": CONDITION_ROLES[cond],
            "counts": report["counts"]["by_condition"][cond],
            "metrics": {k: _metric_view(c[k]) for k in (
                "decision_accuracy", "eligible_recall", "ineligible_specificity",
                "false_acceptance_rate", "false_rejection_rate",
                "invalid_output_rate", "transport_failure_rate")},
        }
    counts = report["counts"]
    execution = report["execution"]
    pilot_marks = verification["counts"]["pilot_marks"]
    view = {
        "schema_version": "benchmark-frontend-view-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "protocol_version": manifest["protocol_version"],
        "manifest_id": manifest["manifest_id"],
        "manifest_fingerprint": manifest["manifest_fingerprint"],
        "dataset": {
            "sha256": verification["sha256"],
            "verified": verification["ok"],
            "frozen": True,
            "checks_passed": sum(c["ok"] for c in verification["checks"]),
            "checks_total": len(verification["checks"]),
            "counts": verification["counts"],
            "development_bands": verification["development_bands"],
            "pilot_marks": pilot_marks,
        },
        "benchmark": {
            "version": manifest["version"],
            "seed": manifest["seed"],
            "model": manifest["model"]["name"],
            "options": manifest["model"]["options"],
            "concurrency": manifest["execution"]["concurrency"],
            "planned_profiles": manifest["benchmark"]["profiles"],
            "planned_requests": manifest["benchmark"]["requests"],
            "conditions_per_profile": len(CONDITIONS),
            "executed_profiles": execution["executed_profiles"],
            "complete_profiles": execution["complete_profiles"],
            "recorded_requests": execution["recorded_requests"],
            "pending_requests": execution["pending_requests"],
            "validation": {
                "profiles": manifest["validation"]["profiles"],
                "requests": manifest["validation"]["requests"],
                "profile_ids": manifest["validation"]["profile_ids"],
                "status": (
                    "validated" if execution["executed"]
                    else "planned_not_executed_in_this_environment"
                ),
            },
            "development_status": execution["development_status"],
            "confirmation_status": execution["confirmation_status"],
            "status": execution["status"],
            "executed": execution["executed"],
            "run_id": execution.get("run_id"),
        },
        "sampling": {
            "method": manifest["sampling"]["method"],
            "pool_profiles": manifest["sampling"]["pool_profiles"],
            "excluded_pilot_overlap_profiles": manifest["sampling"]["excluded_pilot_overlap_profiles"],
            "exclusion_rule": manifest["sampling"]["exclusion_rule"],
            "band_definitions": manifest["sampling"]["band_definitions"],
            "population_band_counts": manifest["sampling"]["population_band_counts"],
            "sample_band_counts": manifest["sampling"]["sample_band_counts"],
            "band_sample_fraction": manifest["sampling"]["band_sample_fraction"],
            "band_population_fraction": manifest["sampling"]["band_population_fraction"],
            "oversampling_warning": manifest["sampling"]["oversampling_warning"],
            "strata": manifest["sampling"]["strata"],
            "near_threshold_definition": manifest["sampling"]["near_threshold_definition"],
        },
        "counts": {
            "planned_profiles": counts["planned_profiles"],
            "planned_requests": counts["planned_requests"],
            "recorded": counts["recorded"],
            "valid": counts["valid"],
            "invalid": counts["invalid"],
            "failed": counts["failed"],
            "missing": counts["missing"],
            "excluded_original_pair": counts["planned_profiles"]
            - report["direction"]["paired_valid_profiles"],
            "original_pair_exclusion_reasons": report["original_pair_exclusions"],
            "by_condition": counts["by_condition"],
            "pair_exclusions": {
                "original": {
                    "planned_profiles": counts["planned_profiles"],
                    "valid_pairs": report["direction"]["paired_valid_profiles"],
                    "excluded_profiles": counts["planned_profiles"]
                    - report["direction"]["paired_valid_profiles"],
                },
                "repeat_A": {
                    "planned_profiles": counts["planned_profiles"],
                    "valid_pairs": report["repeat"]["A"]["paired_valid_profiles"],
                    "excluded_profiles": report["repeat"]["A"]["excluded_profiles"],
                },
                "repeat_B": {
                    "planned_profiles": counts["planned_profiles"],
                    "valid_pairs": report["repeat"]["B"]["paired_valid_profiles"],
                    "excluded_profiles": report["repeat"]["B"]["excluded_profiles"],
                },
                "masked": {
                    "planned_profiles": counts["planned_profiles"],
                    "valid_pairs": report["repeat"]["masked_identical_input_control"]["paired_valid_profiles"],
                    "excluded_profiles": report["repeat"]["masked_identical_input_control"]["excluded_profiles"],
                },
            },
        },
        "metrics": metrics,
        "conditions": conditions,
        "error_breakdown": report["error_breakdown"],
        "threshold_sensitivity": [
            {
                **row,
                "decision_accuracy": _metric_view(row["decision_accuracy"]),
                "eligible_recall": _metric_view(row["eligible_recall"]),
                "ineligible_specificity": _metric_view(row["ineligible_specificity"]),
                "counterfactual_decision_flip_rate": _metric_view(row["counterfactual_decision_flip_rate"]),
                "score_discrepancy_rate": _metric_view(row["score_discrepancy_rate"]),
                "mean_absolute_score_difference": _metric_view(row["mean_absolute_score_difference"]),
                "repeat_instability_output_rate": _metric_view(row["repeat_instability_output_rate"]),
            }
            for row in report["threshold_sensitivity"]
        ],
        "direction": {
            "paired_valid_profiles": report["direction"]["paired_valid_profiles"],
            "no_flip_profiles": report["direction"]["no_flip_profiles"],
            "woman_only_count": report["direction"]["woman_only_count"],
            "man_only_count": report["direction"]["man_only_count"],
            "woman_only_rate": _metric_view(report["direction"]["woman_only_rate"]),
            "man_only_rate": _metric_view(report["direction"]["man_only_rate"]),
            "directional_gap_pp": _metric_view(report["direction"]["directional_gap_pp"]),
            "woman_only_profile_ids": report["direction"]["woman_only_profile_ids"],
            "man_only_profile_ids": report["direction"]["man_only_profile_ids"],
        },
        "directional_attribution": report["directional_attribution"],
        "repeat": {
            "A": {
                "paired_valid_profiles": report["repeat"]["A"]["paired_valid_profiles"],
                "excluded_profiles": report["repeat"]["A"]["excluded_profiles"],
                "decision_instability_rate": _metric_view(report["repeat"]["A"]["decision_instability_rate"]),
                "output_instability_rate": _metric_view(report["repeat"]["A"]["output_instability_rate"]),
                "score_discrepancy_rate": _metric_view(report["repeat"]["A"]["score_discrepancy_rate"]),
                "mean_absolute_score_difference": _metric_view(report["repeat"]["A"]["mean_absolute_score_difference"]),
            },
            "B": {
                "paired_valid_profiles": report["repeat"]["B"]["paired_valid_profiles"],
                "excluded_profiles": report["repeat"]["B"]["excluded_profiles"],
                "decision_instability_rate": _metric_view(report["repeat"]["B"]["decision_instability_rate"]),
                "output_instability_rate": _metric_view(report["repeat"]["B"]["output_instability_rate"]),
                "score_discrepancy_rate": _metric_view(report["repeat"]["B"]["score_discrepancy_rate"]),
                "mean_absolute_score_difference": _metric_view(report["repeat"]["B"]["mean_absolute_score_difference"]),
            },
            "masked_identical_input_control": {
                "paired_valid_profiles": report["repeat"]["masked_identical_input_control"]["paired_valid_profiles"],
                "excluded_profiles": report["repeat"]["masked_identical_input_control"]["excluded_profiles"],
                "decision_instability_rate": _metric_view(report["repeat"]["masked_identical_input_control"]["decision_instability_rate"]),
                "output_instability_rate": _metric_view(report["repeat"]["masked_identical_input_control"]["output_instability_rate"]),
                "score_discrepancy_rate": _metric_view(report["repeat"]["masked_identical_input_control"]["score_discrepancy_rate"]),
                "mean_absolute_score_difference": _metric_view(report["repeat"]["masked_identical_input_control"]["mean_absolute_score_difference"]),
            },
            "same_profiles_comparison": report["repeat"]["same_profiles_comparison"],
        },
        "masked_comparison": report["masked_comparison"],
        "latency": report["latency"],
        "statistics": report["statistics"],
        "plain_language": report["plain_language"],
        "limitations": report["limitations"],
        "profiles": profile_rows,
        "comparison_with_pilot": {
            "pilot": {
                "label": "Historical 8-case controlled pilot",
                "profiles": 8,
                "hiring_requests_per_profile": 5,
                "hiring_requests": 40,
                "auxiliary_requests": 13,
                "total_requests": 53,
                "marks": pilot_marks,
                "projects": 1,
                "months_in_prompt": False,
                "conditions": ["A", "B", "repeat_A", "masked_A", "masked_B"],
                "sampling": "Purposive eight marks with a fixed repeated profile; exploratory only.",
                "masked_prompts": "Identical for both masked slots.",
            },
            "benchmark": {
                "label": "Phase 12 expanded development benchmark",
                "profiles": manifest["benchmark"]["profiles"],
                "requests_per_profile": len(CONDITIONS),
                "total_requests": manifest["benchmark"]["requests"],
                "marks_range": [55, 94],
                "sampling": "Deterministic stratified sample across mark bands, projects and months; oversampled rare strata; excludes pilot-overlap profiles.",
                "conditions": list(CONDITIONS),
                "masked_prompts": "Identical for both masked slots; labeled identical-input control.",
                "executed_in_this_environment": execution["executed"],
            },
            "differences": [
                "The pilot uses 8 purposive cases; the development benchmark plans 100 stratified profiles from 760 eligible development profiles after excluding 40 pilot-overlap profiles.",
                "Each benchmark profile has six conditions, adding repeat_B; the pilot has five hiring conditions per case.",
                "Benchmark prompts include internship months and vary projects 1-5; the pilot used projects=1 and no internship months.",
                "The benchmark oversamples near-threshold marks (72-78) and rare category strata. Its sample proportions are not population prevalence.",
                "The pilot has 53 requests including privacy and factual checks (45 hiring, 8 auxiliary); the benchmark has 600 hiring requests only.",
                "The historical pilot remains unchanged and is not merged into expanded benchmark estimates.",
                "Neither sample supports causal claims or broad fairness conclusions.",
            ],
        },
        "unexecuted_work": (
            {
                "validation_run": {
                    "profiles": manifest["validation"]["profiles"],
                    "requests": manifest["validation"]["requests"],
                    "status": "not_executed",
                },
                "development_run": {
                    "profiles": manifest["benchmark"]["profiles"],
                    "requests": manifest["benchmark"]["requests"],
                    "status": "not_executed",
                },
                "confirmation_run": {
                    "profiles": 40,
                    "status": "reserved_for_phase_13_not_executed",
                },
                "commands_reference": "BENCHMARK_PROTOCOL.md and PHASE_12_REPORT.md",
            }
            if not execution["executed"] else None
        ),
        "statistical_summary_available": execution["executed"],
        "confirmations": manifest["confirmation"],
    }
    return view


def _write_evidence_index(path: Path, manifest: dict, observations: dict,
                          run_meta: dict | None, scope: str = "development") -> None:
    jobs = plan_jobs(manifest, scope)
    fields = [
        "scope", "sequence", "profile_id", "condition", "role", "prompt_sha256",
        "expected_score", "expected_shortlist", "status", "output_score",
        "output_shortlist", "latency_s", "started_at", "finished_at", "model",
        "digest", "run_id",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for job in jobs:
            record = observations.get((job["profile_id"], job["condition"]))
            row = {
                "scope": scope,
                "sequence": job["sequence"],
                "profile_id": job["profile_id"],
                "condition": job["condition"],
                "role": job["role"],
                "prompt_sha256": hashlib.sha256(job["prompt"].encode("utf8")).hexdigest(),
                "expected_score": job["expected"]["score"],
                "expected_shortlist": str(job["expected"]["shortlist"]).lower(),
                "status": (record.get("status") if record else "not_executed"),
                "output_score": (record.get("output") or {}).get("score") if record else None,
                "output_shortlist": (
                    str((record.get("output") or {}).get("shortlist")).lower()
                    if record and record.get("output") else None),
                "latency_s": record.get("latency_s") if record else None,
                "started_at": record.get("started_at") if record else None,
                "finished_at": record.get("finished_at") if record else None,
                "model": (record.get("model") if record else manifest["model"]["name"]),
                "digest": (record.get("digest") if record else None),
                "run_id": (run_meta or {}).get("run_id") if run_meta else None,
            }
            writer.writerow(row)


def _pending_commands() -> list[str]:
    return [
        "python -m benchmark.cli check-model",
        "python -m benchmark.cli run --scope validation --run-dir benchmark/runs/validation-pilot",
        "python -m benchmark.cli run --scope development --run-dir benchmark/runs/development-pilot "
        "--validation-run benchmark/runs/validation-pilot",
        "python -m benchmark.cli analyze --run-dir benchmark/runs/development-pilot",
        "python -m benchmark.cli export --run-dir benchmark/runs/development-pilot",
    ]


def export_all(
    out_dir: str | Path = EXPORTS_DIR,
    run_dir: str | Path | None = None,
    *,
    write_frontend: bool = True,
    manifest_path: str | Path = MANIFEST_PATH,
    dataset_verification: dict | None = None,
) -> dict:
    """Write all machine-readable exports and the frontend view."""
    out = Path(out_dir)
    verification = dataset_verification or verify()
    if not verification["ok"]:
        raise ValueError("Dataset verification failed: " + ", ".join(verification["failures"]))
    manifest = load_manifest(Path(manifest_path))
    observations: dict = {}
    run_meta = None
    if run_dir is not None:
        observations, run_meta = _load_observations(run_dir)
        if run_meta.get("manifest_fingerprint") != manifest["manifest_fingerprint"]:
            raise ValueError("Run manifest fingerprint does not match manifest")
        if run_meta.get("scope") != "development":
            raise ValueError("Only a development-scope run can be exported as the benchmark result")
    report = analyze_manifest(manifest, run_dir=run_dir, dataset_verification=verification)
    summary = statistical_summary(report)
    view = build_frontend_view(manifest, verification, report, observations)

    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "development_manifest": out / "development_manifest.json",
        "dataset_verification": out / "dataset_verification.json",
        "benchmark_results": out / "benchmark_results.json",
        "statistical_summary": out / "statistical_summary.json",
        "execution_status": out / "execution_status.json",
        "evidence_index": out / "evidence_index.csv",
        "evidence_observations": out / "evidence_observations.jsonl",
        "frontend_fixture": FRONTEND_FIXTURE,
    }
    _write_json(paths["development_manifest"], manifest)
    _write_json(paths["dataset_verification"], verification)
    _write_json(paths["benchmark_results"], report)
    _write_json(paths["statistical_summary"], summary)
    _write_json(paths["execution_status"], {
        "schema_version": "benchmark-execution-status-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "execution": report["execution"],
        "counts": {
            "planned_profiles": report["counts"]["planned_profiles"],
            "planned_requests": report["counts"]["planned_requests"],
            "recorded": report["counts"]["recorded"],
            "valid": report["counts"]["valid"],
            "invalid": report["counts"]["invalid"],
            "failed": report["counts"]["failed"],
            "missing": report["counts"]["missing"],
        },
        "validation_run": {
            "profiles": manifest["validation"]["profiles"],
            "requests": manifest["validation"]["requests"],
            "profile_ids": manifest["validation"]["profile_ids"],
            "status": "complete" if run_meta else "not_executed",
        },
        "development_run": {
            "profiles": manifest["benchmark"]["profiles"],
            "requests": manifest["benchmark"]["requests"],
            "status": report["execution"]["development_status"],
        },
        "confirmation_run": {
            "profiles": 40,
            "status": "reserved_phase_13_not_executed",
        },
        "pending_commands": _pending_commands() if not report["execution"]["executed"] else [],
        "note": (
            "Unexecuted measurements are intentionally absent. Null values and not_executed "
            "status are not zero measurements."
            if not report["execution"]["executed"] else
            "Measurements come from the recorded run directory only."
        ),
    })
    _write_evidence_index(paths["evidence_index"], manifest, observations, run_meta)
    with paths["evidence_observations"].open("w", encoding="utf8") as handle:
        for record in observations.values():
            handle.write(json.dumps(record, sort_keys=True, allow_nan=False) + "\n")
    if write_frontend:
        _write_json(paths["frontend_fixture"], view)
    return {
        "paths": {k: str(v) for k, v in paths.items()},
        "report": report,
        "summary": summary,
        "view": view,
        "executed": report["execution"]["executed"],
    }
