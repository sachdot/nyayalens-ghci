"""Resumable, concurrency-1 runner for the Phase 12 development benchmark.

Durable checkpoints are written after every request. An existing run directory
can be resumed only when its manifest, scope, model digest, options and plan
fingerprint match. Failed transport observations remain recorded; start a new
run directory to retry a failed request deliberately.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from evaluation.ollama_client import Failure, discover, generate
from evaluation.prompt_templates import OPTIONS
from evaluation.response_validator import validate

from .design import (
    CONDITIONS, MANIFEST_PATH, plan_jobs, profiles_for_scope,
)

RUNS_ROOT = Path(__file__).resolve().parents[1] / "benchmark" / "runs"
RUN_SCHEMA = "benchmark-run-v1"
OBSERVATION_SCHEMA = "benchmark-observation-v1"
CHECKPOINT_SCHEMA = "benchmark-checkpoint-v1"


class ValidationGateError(RuntimeError):
    """Raised when the development benchmark starts without a valid validation run."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf8") as handle:
        handle.write(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def _append_jsonl(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf8") as handle:
        handle.write(json.dumps(record, sort_keys=True, allow_nan=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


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


def _plan_fingerprint(manifest: dict, jobs: list[dict], scope: str) -> str:
    core = {
        "manifest_fingerprint": manifest["manifest_fingerprint"],
        "scope": scope,
        "jobs": [
            {"sequence": j["sequence"], "profile_id": j["profile_id"],
             "condition": j["condition"], "prompt": j["prompt"], "expected": j["expected"]}
            for j in jobs
        ],
        "options": manifest["model"]["options"],
        "model": manifest["model"]["name"],
    }
    raw = json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf8")
    return hashlib.sha256(raw).hexdigest()


def _counts(planned_requests: int, observations: dict[tuple[str, str], dict]) -> dict:
    by_condition = {c: {"planned": 0, "recorded": 0, "valid": 0, "invalid": 0, "failed": 0}
                    for c in CONDITIONS}
    total = {"valid": 0, "invalid": 0, "failed": 0}
    for record in observations.values():
        cond = record["condition"]
        by_condition[cond]["recorded"] += 1
        by_condition[cond][record["status"]] += 1
        total[record["status"]] += 1
    recorded = len(observations)
    return {
        "planned_requests": planned_requests,
        "recorded": recorded,
        "valid": total["valid"],
        "invalid": total["invalid"],
        "failed": total["failed"],
        "missing": planned_requests - recorded,
        "by_condition": by_condition,
    }


def _latency_summary(observations: dict[tuple[str, str], dict]) -> dict:
    values = [r["latency_s"] for r in observations.values()
              if isinstance(r.get("latency_s"), (int, float))]
    if not values:
        return {"n": 0, "mean_s": None, "median_s": None, "min_s": None, "max_s": None}
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    median = ordered[mid] if n % 2 else (ordered[mid - 1] + ordered[mid]) / 2
    return {
        "n": n,
        "mean_s": round(sum(ordered) / n, 4),
        "median_s": round(median, 4),
        "min_s": round(ordered[0], 4),
        "max_s": round(ordered[-1], 4),
    }


def _read_observations(run_dir: Path) -> dict[tuple[str, str], dict]:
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
        key = (record.get("profile_id"), record.get("condition"))
        if key in records:
            raise ValueError(f"Duplicate observation for {key}")
        records[key] = record
    return records


def _validate_existing(observations: dict[tuple[str, str], dict], jobs: list[dict]) -> None:
    planned = {(j["profile_id"], j["condition"]): j for j in jobs}
    for key, record in observations.items():
        if key not in planned:
            raise ValueError(f"Unexpected observation {key}")
        job = planned[key]
        if (record.get("sequence") != job["sequence"]
                or record.get("prompt") != job["prompt"]
                or record.get("expected") != job["expected"]):
            raise ValueError(f"Observation does not match plan for {key}")
        if record.get("status") not in ("valid", "invalid", "failed"):
            raise ValueError(f"Unknown status for {key}")
        if record["status"] == "valid":
            validate("hiring", json.dumps(record.get("output")))


def verify_validation_run(validation_run_dir: Path | None, manifest: dict,
                          model: str, digest: str) -> dict:
    """Check that a completed, successful validation run matches this benchmark."""
    if validation_run_dir is None:
        raise ValidationGateError(
            "A successful five-profile validation run is required before the development run. "
            "Pass --validation-run PATH with the completed validation directory."
        )
    folder = Path(validation_run_dir)
    meta_path = folder / "run.json"
    if not meta_path.exists():
        raise ValidationGateError(f"Validation run metadata not found: {meta_path}")
    meta = json.loads(meta_path.read_text(encoding="utf8"))
    if meta.get("scope") != "validation":
        raise ValidationGateError("The supplied directory is not a validation run.")
    if meta.get("manifest_fingerprint") != manifest["manifest_fingerprint"]:
        raise ValidationGateError("Validation run used a different benchmark manifest.")
    if meta.get("model") != model or meta.get("digest") != digest:
        raise ValidationGateError("Validation run used a different model or digest.")
    if meta.get("options") != manifest["model"]["options"]:
        raise ValidationGateError("Validation run used different model settings.")
    if meta.get("state") != "complete" or not meta.get("validation_passed"):
        raise ValidationGateError(
            "Validation run is incomplete or did not pass. Recorded requests must equal the "
            "planned 30 with zero transport failures."
        )
    jobs = plan_jobs(manifest, "validation")
    if meta.get("plan_fingerprint") != _plan_fingerprint(manifest, jobs, "validation"):
        raise ValidationGateError("Validation plan fingerprint does not match.")
    observations = _read_observations(folder)
    if len(observations) != len(jobs):
        raise ValidationGateError("Validation observations are incomplete.")
    _validate_existing(observations, jobs)
    return {
        "run_dir": str(folder),
        "run_id": meta.get("run_id"),
        "digest": digest,
        "planned_requests": len(jobs),
        "recorded": len(observations),
        "mean_latency_s": _latency_summary(observations)["mean_s"],
    }


def _normalise_result(result: dict, job: dict, fallback_latency: float,
                      model: str, digest: str, options: dict,
                      started_at: str, finished_at: str) -> dict:
    if not isinstance(result, dict):
        raise ValueError("generate_fn returned a non-dict result")
    status = result.get("status")
    if status not in ("valid", "invalid", "failed"):
        raise ValueError(f"Unexpected status from generate_fn: {status}")
    reason = result.get("reason")
    output = result.get("output") if status == "valid" else None
    schema_valid = False
    reference_match = None
    if status == "valid":
        try:
            output = validate("hiring", json.dumps(output))
            schema_valid = True
            reference_match = output == job["expected"]
        except (TypeError, ValueError):
            status = "invalid"
            reason = "invalid_json_or_schema"
            output = None
    else:
        output = None
    latency = result.get("latency_s")
    if not isinstance(latency, (int, float)):
        latency = fallback_latency
    retries = result.get("retries")
    stats = result.get("stats")
    return {
        "schema_version": OBSERVATION_SCHEMA,
        "sequence": job["sequence"],
        "profile_id": job["profile_id"],
        "condition": job["condition"],
        "role": job["role"],
        "family": job["family"],
        "prompt": job["prompt"],
        "expected": job["expected"],
        "status": status,
        "output": output,
        "reason": reason if status != "valid" else None,
        "retries": retries if isinstance(retries, list) else [],
        "stats": stats if isinstance(stats, dict) else {},
        "latency_s": round(float(latency), 4),
        "started_at": started_at,
        "finished_at": finished_at,
        "model": model,
        "digest": digest,
        "options": options,
        "validation": {
            "schema": "hiring-response-v1",
            "schema_valid": schema_valid,
            "reference_match": reference_match,
        },
    }


def run_benchmark(
    run_dir: str | Path,
    manifest: dict | None = None,
    scope: str = "development",
    *,
    generate_fn=None,
    discover_fn=None,
    resume: bool = False,
    validation_run_dir: str | Path | None = None,
    echo=print,
) -> dict:
    """Run or resume a controlled benchmark scope with concurrency 1."""
    if manifest is None:
        from .design import load_manifest
        manifest = load_manifest(MANIFEST_PATH)
    if scope not in ("validation", "development"):
        raise ValueError("scope must be 'validation' or 'development'")
    options = manifest["model"]["options"]
    if options != OPTIONS:
        raise ValueError("Phase 12 fixes model options; manifest options differ from OPTIONS")
    model = manifest["model"]["name"]
    seed = manifest["seed"]
    folder = Path(run_dir)
    jobs = plan_jobs(manifest, scope)
    plan_fp = _plan_fingerprint(manifest, jobs, scope)
    profiles = profiles_for_scope(manifest, scope)
    generate_fn = generate_fn or default_generate
    discover_fn = discover_fn or default_discover

    digest = _resolve_digest(discover_fn, model)

    if scope == "development":
        gate = verify_validation_run(validation_run_dir, manifest, model, digest)
    else:
        gate = None

    if resume:
        meta_path = folder / "run.json"
        if not meta_path.exists():
            raise FileNotFoundError(f"No run to resume at {folder}")
        meta = json.loads(meta_path.read_text(encoding="utf8"))
        mismatches = []
        for key, expected in (
            ("scope", scope), ("manifest_fingerprint", manifest["manifest_fingerprint"]),
            ("plan_fingerprint", plan_fp), ("model", model), ("digest", digest),
            ("options", options), ("planned_requests", len(jobs)),
        ):
            if meta.get(key) != expected:
                mismatches.append(key)
        if mismatches:
            raise ValueError("Cannot resume: run configuration differs for " + ", ".join(mismatches))
        observations = _read_observations(folder)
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
            "scope": scope,
            "protocol_version": manifest["protocol_version"],
            "manifest_id": manifest["manifest_id"],
            "manifest_version": manifest["version"],
            "manifest_fingerprint": manifest["manifest_fingerprint"],
            "plan_fingerprint": plan_fp,
            "dataset_sha256": manifest["dataset"]["sha256"],
            "model": model,
            "digest": digest,
            "options": options,
            "seed": seed,
            "concurrency": 1,
            "timeout_s": manifest["model"]["timeout_s"],
            "max_retries": manifest["model"]["max_retries"],
            "planned_profiles": len(profiles),
            "planned_requests": len(jobs),
            "created_at": _utc_now(),
            "validation_gate": gate,
            "masked_prompt_identical_profiles": sum(
                p["prompts"].get("masked_A", p["prompts"].get("masked"))
                == p["prompts"].get("masked_B", p["prompts"].get("masked"))
                for p in profiles),
            "state": "running",
        }
        (folder / "observations.jsonl").touch()
        (folder / "errors.jsonl").touch()
        _write_json_atomic(folder / "run.json", meta)

    pending = [j for j in jobs if (j["profile_id"], j["condition"]) not in observations]

    # Estimate runtime from measured latency before starting or resuming.
    estimate = None
    if pending:
        measured = _latency_summary(observations)
        basis = "current_run_mean_latency"
        if measured["n"] == 0 and validation_run_dir is not None:
            try:
                gate_obs = _read_observations(Path(validation_run_dir))
                measured = _latency_summary(gate_obs)
                basis = "validation_run_mean_latency"
            except OSError:
                measured = {"n": 0}
        if measured.get("mean_s") is not None:
            estimate = {
                "basis": basis,
                "measured_latency_n": measured["n"],
                "mean_latency_s": measured["mean_s"],
                "pending_requests": len(pending),
                "estimated_remaining_seconds": round(measured["mean_s"] * len(pending), 2),
                "estimated_total_seconds_at_start": round(
                    measured["mean_s"] * len(jobs), 2),
            }
            echo(
                "Runtime estimate: {:.2f}s per request from {} measured call(s); "
                "{} pending requests, about {:.1f}s remaining.".format(
                    measured["mean_s"], measured["n"], len(pending),
                    estimate["estimated_remaining_seconds"]),
                flush=True,
            )
        else:
            estimate = {
                "basis": "no_measured_latency_before_start",
                "measured_latency_n": 0,
                "mean_latency_s": None,
                "pending_requests": len(pending),
                "estimated_remaining_seconds": None,
            }
            echo("Runtime estimate unavailable: no measured latency yet.", flush=True)
    else:
        echo("All planned requests are already recorded; nothing to execute.", flush=True)

    def checkpoint(state: str) -> dict:
        counts = _counts(len(jobs), observations)
        payload = {
            "schema_version": CHECKPOINT_SCHEMA,
            "run_id": meta["run_id"],
            "scope": scope,
            "state": state,
            "planned_requests": len(jobs),
            "counts": counts,
            "completed_sequences": sorted(r["sequence"] for r in observations.values()),
            "last_profile_id": max(
                observations.values(), key=lambda r: r["sequence"])["profile_id"]
            if observations else None,
            "updated_at": _utc_now(),
            "runtime_estimate": estimate,
            "latency_so_far": _latency_summary(observations),
        }
        _write_json_atomic(folder / "checkpoint.json", payload)
        return payload

    meta["state"] = "running"
    meta["runtime_estimate"] = estimate
    meta["updated_at"] = _utc_now()
    _write_json_atomic(folder / "run.json", meta)
    checkpoint("running")

    try:
        for job in pending:
            key = (job["profile_id"], job["condition"])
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
                    "condition": record["condition"], "status": record["status"],
                    "reason": record["reason"], "at": finished_at,
                })
            checkpoint("running")
            counts = _counts(len(jobs), observations)
            echo(
                "[{:03d}/{:03d}] {} {} {} {:.3f}s valid={} invalid={} failed={}".format(
                    counts["recorded"], counts["planned_requests"], record["profile_id"],
                    record["condition"], record["status"], record["latency_s"],
                    counts["valid"], counts["invalid"], counts["failed"]),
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

    counts = _counts(len(jobs), observations)
    complete = counts["recorded"] == len(jobs)
    state = "complete" if complete else "interrupted"
    validation_passed = None
    if scope == "validation":
        validation_passed = bool(complete and counts["failed"] == 0 and counts["missing"] == 0)
    meta.update({
        "state": state,
        "updated_at": _utc_now(),
        "completed_at": _utc_now() if complete else None,
        "counts": counts,
    })
    if scope == "validation":
        meta["validation_passed"] = validation_passed
        meta["validation_rule"] = (
            "Recorded requests equal the planned 30 and transport failures equal zero. "
            "Invalid responses are retained and measured, not hidden."
        )
    _write_json_atomic(folder / "run.json", meta)
    final = checkpoint(state)
    summary = {
        "run_id": meta["run_id"],
        "run_dir": str(folder),
        "scope": scope,
        "state": state,
        "counts": counts,
        "validation_passed": validation_passed,
        "plan_fingerprint": plan_fp,
        "manifest_fingerprint": manifest["manifest_fingerprint"],
        "model": model,
        "digest": digest,
        "options": options,
        "runtime_estimate": estimate,
        "latency_summary": final["latency_so_far"],
    }
    echo(json.dumps({"state": state, "counts": counts}, sort_keys=True), flush=True)
    return summary
