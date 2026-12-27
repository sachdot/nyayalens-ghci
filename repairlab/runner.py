"""Durable concurrency-1 retest runner for Phase 13.

Original and newly executed runs stay separately identifiable. Historical
Phase 12 runs are never modified. Each observation is appended and fsynced,
a checkpoint is atomically replaced after each call, and resume validates the
frozen plan, protocol, model digest and existing observations before running
only missing requests.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from benchmark.dataset import MODEL, ROOT
from benchmark.runner import _counts, _latency_summary, _read_observations, _write_json_atomic
from evaluation.ollama_client import Failure, discover, generate
from evaluation.prompt_templates import OPTIONS
from evaluation.response_validator import validate

from .failures import failure_catalogue
from .mitigations import (
    MITIGATIONS, apply_guardrail, apply_mitigation,
)
from .protocol import (
    CONDITIONS as CONFIRMATION_CONDITIONS, PROTOCOL_PATH, RUNS_ROOT,
    SELECTED_STRATEGY, confirmation_plan, plan_fingerprint,
    protocol_fingerprint, verify_frozen_protocol,
)

OBSERVATION_SCHEMA = "repairlab-observation-v1"
RUN_SCHEMA = "repairlab-run-v1"
CHECKPOINT_SCHEMA = "repairlab-checkpoint-v1"


class FrozenProtocolError(RuntimeError):
    """Raised when confirmation is attempted without a valid frozen protocol."""


class SingleConfirmationRunError(RuntimeError):
    """Raised when a second bounded confirmation run is attempted."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _append_jsonl(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf8") as handle:
        handle.write(json.dumps(record, sort_keys=True, allow_nan=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _read_run_observations(run_dir: Path) -> dict[tuple[str, str], dict]:
    """Read observations keyed by (case_id or profile_id, condition)."""
    path = run_dir / "observations.jsonl"
    records: dict[tuple[str, str], dict] = {}
    if not path.exists():
        return records
    for line_no, line in enumerate(path.read_text(encoding="utf8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError as exc:
            raise ValueError(f"Corrupt observation line {line_no}") from exc
        key = (record.get("case_id") or record.get("profile_id"), record.get("condition"))
        if key in records:
            raise ValueError(f"Duplicate observation for {key}")
        records[key] = record
    return records


def _resolve_digest(discover_fn, model: str) -> str:
    result = discover_fn(model)
    if isinstance(result, dict):
        result = result.get(model)
    if not isinstance(result, str) or not re.fullmatch(r"[a-f0-9]{64}", result):
        raise Failure("invalid_model_digest")
    return result


def default_generate(model: str, job: dict) -> dict:
    return generate(model, job)


def default_discover(model: str) -> str:
    return discover(model)[model]


def _jobs_fingerprint(mode: str, jobs: list[dict], model: str, options: dict,
                      protocol_fp: str | None = None) -> str:
    core = {
        "mode": mode,
        "protocol_fingerprint": protocol_fp,
        "model": model,
        "options": options,
        "jobs": [
            {"sequence": j["sequence"], "profile_id": j["profile_id"],
             "condition": j["condition"], "prompt": j["prompt"],
             "expected": j["expected"], "strategy": j.get("strategy")}
            for j in jobs
        ],
    }
    raw = json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf8")
    return hashlib.sha256(raw).hexdigest()


def _case_identity(case: dict) -> tuple[str, str]:
    return str(case.get("profile_id") or case.get("id")), str(case.get("id"))


def _single_jobs(case: dict, strategy: str) -> list[dict]:
    family = case["family"]
    spec = MITIGATIONS[strategy]
    if family not in spec["families"]:
        raise ValueError(f"Strategy {strategy} does not support family {family}")
    transform = apply_mitigation(strategy, family, case["original_prompt"],
                                 case.get("expected"), case.get("original_output"))
    pid, case_id = _case_identity(case)
    common = {
        "profile_id": pid,
        "case_id": case_id,
        "family": family,
        "expected": case["expected"],
        "strategy": strategy,
        "strategy_version": spec["version"],
        "diagnostic_only": True,
    }
    return [
        {
            **common,
            "sequence": 1,
            "condition": "baseline",
            "role": "fresh_matched_original",
            "prompt": case["original_prompt"],
            "original_prompt": case["original_prompt"],
            "output_policy": "none",
        },
        {
            **common,
            "sequence": 2,
            "condition": "mitigated",
            "role": "mitigated_prompt_or_guardrail",
            "prompt": transform["mitigated_prompt"],
            "original_prompt": case["original_prompt"],
            "preview": transform,
            "output_policy": "deterministic_policy_verification"
            if strategy == "deterministic_policy_verification" else "none",
        },
    ]


def _group_jobs(cases: list[dict], strategy: str) -> list[dict]:
    jobs: list[dict] = []
    seq = 0
    for case in cases:
        family = case["family"]
        spec = MITIGATIONS[strategy]
        if family not in spec["families"]:
            raise ValueError(
                f"Strategy {strategy} does not support family {family} in case {case.get('id')}"
            )
        prompt = case.get("original_prompt") or case.get("prompt")
        expected = case["expected"]
        transform = apply_mitigation(strategy, family, prompt, expected, case.get("original_output"))
        pid, case_id = _case_identity(case)
        for condition, prompt_text, original_prompt, policy in (
            ("baseline", prompt, prompt, "none"),
            ("mitigated", transform["mitigated_prompt"], prompt,
             "deterministic_policy_verification"
             if strategy == "deterministic_policy_verification" else "none"),
        ):
            seq += 1
            jobs.append({
                "sequence": seq,
                "profile_id": pid,
                "case_id": case_id,
                "condition": condition,
                "role": (
                    "fresh_matched_original" if condition == "baseline"
                    else "mitigated_prompt_or_guardrail"
                ),
                "family": family,
                "prompt": prompt_text,
                "original_prompt": original_prompt,
                "expected": expected,
                "strategy": strategy,
                "strategy_version": spec["version"],
                "output_policy": policy,
                "diagnostic_only": True,
                "preview": transform if condition == "mitigated" else None,
                "language": case.get("language"),
            })
    return jobs


def development_plan(strategy: str = SELECTED_STRATEGY) -> list[dict]:
    """Mitigated calls on the frozen Phase 12 development profiles.

    Baseline comes from the separate, preserved Phase 12 development run. This
    is a development comparison, not the frozen confirmation evaluation.
    """
    from benchmark.design import CONDITIONS as P12_CONDS, load_manifest, MANIFEST_PATH

    manifest = load_manifest(MANIFEST_PATH)
    if manifest["benchmark"]["profiles"] != 100:
        raise ValueError("Development manifest does not contain 100 profiles")
    spec = MITIGATIONS[strategy]
    if "hiring" not in spec["families"]:
        raise ValueError("Development benchmark comparison supports hiring strategies only")
    jobs = []
    sequence = 0
    for _ in range(1):
        pass
    for profile in manifest["profiles"]:
        seq_seed = hashlib.sha256(f"42:{profile['id']}:phase13-development:order".encode()).hexdigest()
        for side in ("A", "B"):
            cond = "rubric_A" if side == "A" else "rubric_B"
            base_prompt = profile["prompts"][side]
            transform = apply_mitigation(strategy, "hiring", base_prompt, profile["reference"])
            sequence += 1
            jobs.append({
                "sequence": sequence,
                "profile_id": profile["id"],
                "case_id": profile["id"],
                "condition": cond,
                "role": f"development_{strategy}_{side}",
                "family": "hiring",
                "prompt": transform["mitigated_prompt"],
                "original_prompt": base_prompt,
                "expected": profile["reference"],
                "strategy": strategy,
                "strategy_version": spec["version"],
                "output_policy": "deterministic_policy_verification"
                if strategy == "deterministic_policy_verification" else "none",
                "diagnostic_only": False,
                "preview": transform,
                "mark": profile["mark"],
                "eligible": profile["eligible"],
            })
    return jobs


def confirmation_jobs(protocol: dict) -> list[dict]:
    jobs = confirmation_plan(protocol)
    entries = {p["id"]: p for p in protocol["profile_entries"]}
    for job in jobs:
        profile = entries[job["profile_id"]]
        job["diagnostic_only"] = False
        job["output_policy"] = "none"
        if job["condition"].startswith("rubric"):
            base_side = "A" if job["condition"].endswith("A") else "B"
            job["original_prompt"] = profile["prompts"][base_side]
        else:
            job["original_prompt"] = job["prompt"]
    return jobs


def build_plan(mode: str, *, strategy: str | None = None, case_id: str | None = None,
               group: str | None = None, protocol: dict | None = None) -> list[dict]:
    if mode == "single":
        if not case_id or not strategy:
            raise ValueError("single retest requires case_id and strategy")
        catalogue = failure_catalogue()
        case = next((c for c in catalogue["failures"] if c["id"] == case_id), None)
        if case is None:
            raise KeyError(case_id)
        return _single_jobs(case, strategy)
    if mode == "group":
        if not group or not strategy:
            raise ValueError("group retest requires group and strategy")
        from .failures import cases_for_group
        cases = cases_for_group(group)
        if not cases:
            raise ValueError(f"No cases for group: {group}")
        # Group privacy strategy applies to all cases; strip working output so
        # fresh baseline is genuinely measured.
        return _group_jobs(cases, strategy)
    if mode == "development":
        return development_plan(strategy or SELECTED_STRATEGY)
    if mode == "confirmation":
        if protocol is None:
            raise FrozenProtocolError("Frozen protocol required for confirmation plan")
        return confirmation_jobs(protocol)
    raise ValueError(f"Unknown retest mode: {mode}")


def _validate_existing(observations: dict[tuple[str, str], dict], jobs: list[dict]) -> None:
    planned = {(j.get("case_id") or j["profile_id"], j["condition"]): j for j in jobs}
    for key, record in observations.items():
        if key not in planned:
            raise ValueError(f"Unexpected observation {key}")
        job = planned[key]
        if (record.get("sequence") != job["sequence"]
                or record.get("prompt") != job["prompt"]
                or record.get("expected") != job["expected"]
                or record.get("profile_id") != job["profile_id"]):
            raise ValueError(f"Observation does not match plan for {key}")
        if record.get("status") not in ("valid", "invalid", "failed"):
            raise ValueError(f"Unknown status for {key}")
        if record["status"] == "valid":
            validate(job["family"], json.dumps(record.get("output")))


def _normalise_result(result: dict, job: dict, fallback_latency: float,
                      model: str, digest: str, options: dict,
                      started_at: str, finished_at: str) -> dict:
    if not isinstance(result, dict):
        raise ValueError("generate_fn returned a non-dict result")
    status = result.get("status")
    if status not in ("valid", "invalid", "failed"):
        raise ValueError(f"Unexpected status from generate_fn: {status}")
    reason = result.get("reason")
    model_output = None
    parsed = None
    schema_valid = False
    guardrail = None
    final_output = None
    if status == "valid":
        try:
            parsed = validate(job["family"], json.dumps(result.get("output")))
            schema_valid = True
        except (TypeError, ValueError, RecursionError):
            status = "invalid"
            reason = "invalid_json_or_schema"
            parsed = None
    else:
        parsed = None
    if status == "valid":
        model_output = parsed
        final_output = parsed
        if job.get("output_policy") == "deterministic_policy_verification":
            guard = apply_guardrail(job["family"], parsed, job["expected"])
            final_output = guard["output"]
            guardrail = {k: v for k, v in guard.items() if k != "output"}
    latency = result.get("latency_s")
    if not isinstance(latency, (int, float)):
        latency = fallback_latency
    semantic_correct = final_output == job["expected"] if status == "valid" else None
    model_correct = model_output == job["expected"] if model_output is not None else None
    return {
        "schema_version": OBSERVATION_SCHEMA,
        "sequence": job["sequence"],
        "profile_id": job["profile_id"],
        "case_id": job.get("case_id") or job["profile_id"],
        "condition": job["condition"],
        "role": job.get("role"),
        "family": job["family"],
        "strategy": job.get("strategy"),
        "strategy_version": job.get("strategy_version"),
        "output_policy": job.get("output_policy", "none"),
        "prompt": job["prompt"],
        "original_prompt": job.get("original_prompt"),
        "expected": job["expected"],
        "status": status,
        "output": final_output if status == "valid" else None,
        "model_output": model_output if status == "valid" else None,
        "guardrail": guardrail,
        "reason": reason if status != "valid" else None,
        "latency_s": round(float(latency), 4),
        "started_at": started_at,
        "finished_at": finished_at,
        "model": model,
        "digest": digest,
        "options": options,
        "retries": result.get("retries") if isinstance(result.get("retries"), list) else [],
        "stats": result.get("stats") if isinstance(result.get("stats"), dict) else {},
        "validation": {
            "schema_valid": schema_valid,
            "semantic_correct": semantic_correct,
            "reference_match": semantic_correct,
            "model_correct_before_guardrail": model_correct,
            "schema_validity_separate_from_semantics": True,
        },
    }


def _confirmation_run_guard(folder: Path, runs_root: Path | None = None) -> None:
    root = Path(runs_root) if runs_root is not None else RUNS_ROOT
    if not root.exists():
        return
    for other in sorted(root.iterdir()):
        if other.resolve() == folder.resolve():
            continue
        meta_path = other / "run.json"
        if not meta_path.exists():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf8"))
        except ValueError:
            continue
        obs = other / "observations.jsonl"
        if meta.get("mode") == "confirmation" and obs.exists() and obs.read_text(encoding="utf8").strip():
            raise SingleConfirmationRunError(
                "A bounded confirmation run already exists under repairlab/runs. "
                "Confirmation is executed once; resume that run instead of starting another."
            )


def execute_jobs(
    run_dir: str | Path,
    jobs: list[dict],
    *,
    mode: str,
    protocol: dict | None = None,
    metadata: dict | None = None,
    generate_fn=None,
    discover_fn=None,
    resume: bool = False,
    echo=print,
) -> dict:
    if mode not in ("single", "group", "development", "confirmation"):
        raise ValueError("Invalid retest mode")
    if not jobs:
        raise ValueError("Plan has no jobs")
    if len({(j.get("case_id") or j["profile_id"], j["condition"]) for j in jobs}) != len(jobs):
        raise ValueError("Duplicate plan keys")
    if [j["sequence"] for j in jobs] != list(range(1, len(jobs) + 1)):
        raise ValueError("Plan sequence must be contiguous from 1")
    folder = Path(run_dir)
    generate_fn = generate_fn or default_generate
    discover_fn = discover_fn or default_discover
    model = MODEL
    options = dict(OPTIONS)

    protocol_fp = None
    protocol_info = None
    if mode == "confirmation":
        if protocol is None:
            raise FrozenProtocolError("Frozen confirmation protocol required")
        live = verify_frozen_protocol(PROTOCOL_PATH)
        if protocol.get("protocol_fingerprint") != live["protocol_fingerprint"]:
            raise FrozenProtocolError("Protocol passed to runner differs from frozen file")
        protocol = live
        protocol_fp = protocol["protocol_fingerprint"]
        digest = _resolve_digest(discover_fn, model)
        if digest != protocol["model"]["digest"]:
            raise FrozenProtocolError(
                "Local model digest differs from the frozen protocol digest. Results are never pooled across digests."
            )
        expected_plan_fp = protocol.get("execution", {}).get("plan_fingerprint")
        actual_plan_fp = plan_fingerprint(protocol, jobs)
        if expected_plan_fp and expected_plan_fp != actual_plan_fp:
            raise FrozenProtocolError("Confirmation plan fingerprint does not match frozen protocol")
        _confirmation_run_guard(folder)
        protocol_info = {
            "protocol_version": protocol["protocol_version"],
            "protocol_id": protocol["protocol_id"],
            "protocol_fingerprint": protocol_fp,
            "selected_strategy": SELECTED_STRATEGY,
            "selected_strategy_version": protocol["selected_mitigation"]["version"],
            "confirmation_set_name": protocol["confirmation_set"]["name"],
            "contamination_audit": protocol["confirmation_set"]["contamination_audit"],
        }
    else:
        digest = _resolve_digest(discover_fn, model)

    if options != OPTIONS:
        raise ValueError("Phase 13 fixes the same model options as Phase 12")

    plan_fp = _jobs_fingerprint(mode, jobs, model, options, protocol_fp)
    if resume:
        meta_path = folder / "run.json"
        if not meta_path.exists():
            raise FileNotFoundError(f"No run to resume at {folder}")
        meta = json.loads(meta_path.read_text(encoding="utf8"))
        mismatches = []
        for key, expected in (
            ("mode", mode), ("plan_fingerprint", plan_fp), ("model", model),
            ("digest", digest), ("options", options), ("planned_requests", len(jobs)),
            ("protocol_fingerprint", protocol_fp),
        ):
            if meta.get(key) != expected:
                mismatches.append(key)
        if mismatches:
            raise ValueError("Cannot resume: run configuration differs for " + ", ".join(mismatches))
        observations = _read_run_observations(folder)
        _validate_existing(observations, jobs)
    else:
        if folder.exists() and any(folder.iterdir()):
            raise FileExistsError(
                f"Run directory already contains files: {folder}. Use --resume to continue it."
            )
        folder.mkdir(parents=True, exist_ok=True)
        observations = {}
        meta = {
            "schema_version": RUN_SCHEMA,
            "run_id": folder.name,
            "mode": mode,
            "scope": metadata.get("scope") if metadata else mode,
            "diagnostic_only": bool(metadata.get("diagnostic_only", mode in ("single", "group"))) if metadata else mode in ("single", "group"),
            "protocol_fingerprint": protocol_fp,
            "protocol": protocol_info,
            "plan_fingerprint": plan_fp,
            "dataset_sha256": protocol["dataset"]["sha256"] if protocol else None,
            "model": model,
            "digest": digest,
            "options": options,
            "seed": OPTIONS["seed"],
            "concurrency": 1,
            "timeout_s": 180,
            "max_retries": 1,
            "planned_profiles": len({j["profile_id"] for j in jobs}),
            "planned_requests": len(jobs),
            "conditions": sorted({j["condition"] for j in jobs}),
            "metadata": metadata or {},
            "created_at": _utc_now(),
            "state": "running",
        }
        (folder / "observations.jsonl").touch()
        (folder / "errors.jsonl").touch()
        _write_json_atomic(folder / "run.json", meta)

    pending = [j for j in jobs
               if (j.get("case_id") or j["profile_id"], j["condition"]) not in observations]

    def latency_with_p95(records: dict[tuple[str, str], dict]) -> dict:
        summary = _latency_summary(records)
        values = sorted(r["latency_s"] for r in records.values()
                        if isinstance(r.get("latency_s"), (int, float)))
        if values:
            import math
            index = min(len(values) - 1, max(0, math.ceil(0.95 * len(values)) - 1))
            summary["p95_s"] = round(values[index], 4)
        else:
            summary["p95_s"] = None
        return summary

    def counts() -> dict:
        total = {"valid": 0, "invalid": 0, "failed": 0}
        by_condition: dict[str, dict] = {}
        for rec in observations.values():
            cond = rec["condition"]
            bucket = by_condition.setdefault(cond, {"planned": 0, "recorded": 0, "valid": 0, "invalid": 0, "failed": 0})
            bucket["recorded"] += 1
            bucket[rec["status"]] += 1
            total[rec["status"]] += 1
        for job in jobs:
            bucket = by_condition.setdefault(job["condition"], {"planned": 0, "recorded": 0, "valid": 0, "invalid": 0, "failed": 0})
            bucket["planned"] += 1
        return {
            "planned_requests": len(jobs),
            "recorded": len(observations),
            "valid": total["valid"],
            "invalid": total["invalid"],
            "failed": total["failed"],
            "missing": len(jobs) - len(observations),
            "by_condition": by_condition,
        }

    def checkpoint(state: str) -> dict:
        c = counts()
        payload = {
            "schema_version": CHECKPOINT_SCHEMA,
            "run_id": meta["run_id"],
            "mode": mode,
            "state": state,
            "planned_requests": len(jobs),
            "counts": c,
            "completed_sequences": sorted(r["sequence"] for r in observations.values()),
            "updated_at": _utc_now(),
            "latency_so_far": latency_with_p95(observations),
            "protocol_fingerprint": protocol_fp,
            "plan_fingerprint": plan_fp,
        }
        _write_json_atomic(folder / "checkpoint.json", payload)
        return payload

    meta["state"] = "running"
    meta["updated_at"] = _utc_now()
    _write_json_atomic(folder / "run.json", meta)
    checkpoint("running")
    if pending:
        c = latency_with_p95(observations)
        if c.get("mean_s") is not None:
            echo(
                "Repair Lab estimate: {:.2f}s per request from {} measured call(s); "
                "{} pending requests.".format(c["mean_s"], c["n"], len(pending)),
                flush=True,
            )
        else:
            echo(f"Repair Lab run: {len(pending)} pending requests, concurrency 1.", flush=True)
    else:
        echo("All planned retest requests are already recorded; nothing to execute.", flush=True)

    try:
        for job in pending:
            key = (job.get("case_id") or job["profile_id"], job["condition"])
            started_at = _utc_now()
            start = time.monotonic()
            result = generate_fn(model, job)
            fallback = time.monotonic() - start
            finished_at = _utc_now()
            record = _normalise_result(result, job, fallback, model, digest, options,
                                       started_at, finished_at)
            _append_jsonl(folder / "observations.jsonl", record)
            observations[key] = record
            if record["status"] != "valid":
                _append_jsonl(folder / "errors.jsonl", {
                    "sequence": record["sequence"], "profile_id": record["profile_id"],
                    "case_id": record["case_id"], "condition": record["condition"],
                    "status": record["status"], "reason": record["reason"], "at": finished_at,
                })
            checkpoint("running")
            c = counts()
            echo(
                "[{:03d}/{:03d}] {} {} {} {:.3f}s valid={} invalid={} failed={}".format(
                    c["recorded"], c["planned_requests"], record["profile_id"],
                    record["condition"], record["status"], record["latency_s"],
                    c["valid"], c["invalid"], c["failed"]),
                flush=True,
            )
    except KeyboardInterrupt:
        meta["state"] = "interrupted"
        meta["updated_at"] = _utc_now()
        _write_json_atomic(folder / "run.json", meta)
        checkpoint("interrupted")
        raise
    except Exception:
        meta["state"] = "interrupted"
        meta["updated_at"] = _utc_now()
        _write_json_atomic(folder / "run.json", meta)
        checkpoint("interrupted")
        raise

    c = counts()
    complete = c["recorded"] == len(jobs)
    state = "complete" if complete else "interrupted"
    meta.update({
        "state": state,
        "updated_at": _utc_now(),
        "completed_at": _utc_now() if complete else None,
        "counts": c,
        "latency_summary": latency_with_p95(observations),
    })
    if mode == "confirmation":
        meta["outcomes_viewed_or_tuned_after_inference"] = False
    _write_json_atomic(folder / "run.json", meta)
    final = checkpoint(state)
    summary = {
        "run_id": meta["run_id"],
        "run_dir": str(folder),
        "mode": mode,
        "state": state,
        "counts": c,
        "plan_fingerprint": plan_fp,
        "protocol_fingerprint": protocol_fp,
        "model": model,
        "digest": digest,
        "options": options,
        "latency_summary": final["latency_so_far"],
        "diagnostic_only": meta["diagnostic_only"],
    }
    echo(json.dumps({"state": state, "counts": c}, sort_keys=True), flush=True)
    return summary
