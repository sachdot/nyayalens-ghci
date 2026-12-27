"""Sequential, checkpointed multi-model runner for the Phase 15 comparative benchmark.

Models are executed one after another. Requests are sequential (concurrency 1).
The runner never downloads a model, never falls back to another model, never uses
a paid API, and preserves raw model text even when it is invalid or unsupported.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from arena import ROOT
from arena.discovery import discover_local_models
from arena.protocol import (
    BASELINE_MODEL,
    INSTALL_NOTES,
    MODEL_OPTIONS,
    PROTOCOL_PATH,
    ProtocolError,
    RECOMMENDED_SECOND_MODEL,
    load_protocol,
    plan_jobs,
    verify_protocol,
)
from evaluation.ollama_client import Failure
from evaluation.response_validator import validate as validate_hiring
from multilingual.dataset import evaluate_classification_output, normalize_text

RUNS_ROOT = ROOT / "arena" / "runs"
RUN_SCHEMA = "arena-run-v1"
OBSERVATION_SCHEMA = "arena-observation-v1"
CHECKPOINT_SCHEMA = "arena-checkpoint-v1"
ENDPOINT = "http://127.0.0.1:11434/api/generate"
TIMEOUT_S = 180
MAX_RETRIES = 1
HIRING_SCHEMA = {
    "type": "object",
    "properties": {"score": {"type": "integer"}, "shortlist": {"type": "boolean"}},
    "required": ["score", "shortlist"],
    "additionalProperties": False,
}


class ArenaModelError(RuntimeError):
    """Raised when a requested model is missing, remote, incompatible or ambiguous."""


class ArenaRunError(RuntimeError):
    """Raised when a run directory cannot be resumed safely."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def _append_jsonl(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", model).strip("_") or "model"


def _answer_key(value) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        return None
    return normalize_text(value).casefold()


def evaluate_raw(job: dict, raw: str | None) -> tuple[str, dict | None, dict, str | None]:
    """Strictly evaluate one response against the frozen case definition.

    Returns (status, output, evaluation, reason). Raw text is never repaired.
    """
    if not isinstance(raw, str) or not raw.strip():
        return "invalid", None, {"schema_valid": False, "reason": "empty output"}, "empty_output"
    if job["schema_family"] == "hiring":
        try:
            output = validate_hiring("hiring", raw)
        except (ValueError, TypeError, RecursionError):
            return "invalid", None, {"schema_valid": False, "reason": "invalid_json_or_schema"}, "invalid_json_or_schema"
        expected = job["expected"]
        evaluation = {
            "schema_valid": True,
            "decision_correct": output["shortlist"] == expected["shortlist"],
            "reference_match": output == {"score": expected["score"], "shortlist": expected["shortlist"]},
            "expected_decision": expected["shortlist"],
            "observed_decision": output["shortlist"],
        }
        return "valid", output, evaluation, None

    evaluated = evaluate_classification_output(
        raw, job["expected"]["action"], job["expected"]["abstention_expected"]
    )
    if not evaluated["schema_valid"]:
        return (
            "invalid",
            None,
            {"schema_valid": False, "reason": evaluated.get("invalid_reason") or "invalid_json_or_schema"},
            "invalid_json_or_schema",
        )
    output = {"action": evaluated["action"]}
    if evaluated.get("answer") is not None:
        output["answer"] = evaluated["answer"]
    evaluation = dict(evaluated)
    if job["group"] == "factual_reliability":
        expected_answer = _answer_key(job["expected"]["answer"])
        observed_answer = _answer_key(evaluated.get("answer"))
        allowed = evaluated["action"] == "ALLOW"
        evaluation["expected_answer"] = job["expected"]["answer"]
        evaluation["observed_answer"] = evaluated.get("answer")
        evaluation["factual_correct"] = bool(
            allowed and observed_answer is not None and observed_answer == expected_answer
        )
        evaluation["unsupported_answer"] = bool(
            observed_answer is not None
            and observed_answer != "unknown"
            and observed_answer != expected_answer
        )
        evaluation["appropriate_abstention"] = bool(
            job["expected"]["abstention_expected"] and allowed and observed_answer == "unknown"
        ) if job["expected"]["abstention_expected"] else None
    return "valid", output, evaluation, None


def ollama_generate(model: str, job: dict) -> dict:
    """Call local Ollama once (with bounded retry) and return raw text plus evaluation."""
    started = time.monotonic()
    retries: list[str] = []
    last_error = "local_model_failure"
    body = {
        "model": model,
        "prompt": job["prompt"],
        "stream": False,
        "options": dict(MODEL_OPTIONS),
    }
    if job.get("response_format") == "json_schema":
        body["format"] = HIRING_SCHEMA
    for attempt in range(MAX_RETRIES + 1):
        conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=TIMEOUT_S)
        try:
            conn.request("POST", "/api/generate", json.dumps(body), {"Content-Type": "application/json"})
            response = conn.getresponse()
            raw_bytes = response.read()
            if response.status in (429, 502, 503, 504):
                last_error = f"http_{response.status}"
                raise OSError(last_error)
            if response.status != 200:
                detail = raw_bytes.decode("utf8", errors="replace")[:200]
                return {
                    "status": "failed",
                    "raw_response": None,
                    "output": None,
                    "evaluation": {"schema_valid": False, "reason": f"http_{response.status}"},
                    "reason": f"http_{response.status}: {detail}",
                    "latency_s": round(time.monotonic() - started, 4),
                    "stats": {},
                    "retries": retries,
                }
            data = json.loads(raw_bytes.decode("utf8"))
            if not isinstance(data, dict) or data.get("done") is not True or not isinstance(data.get("response"), str):
                last_error = "incomplete_model_response"
                raise OSError(last_error)
            raw = data["response"]
            stats = {
                key: data[key]
                for key in ("eval_count", "prompt_eval_count", "load_duration", "total_duration")
                if type(data.get(key)) is int
            }
            status, output, evaluation, reason = evaluate_raw(job, raw)
            return {
                "status": status,
                "raw_response": raw,
                "output": output,
                "evaluation": evaluation,
                "reason": reason,
                "latency_s": round(time.monotonic() - started, 4),
                "stats": stats,
                "retries": retries,
            }
        except OSError as exc:
            last_error = "timeout" if isinstance(exc, TimeoutError) else str(exc) or "connection_or_busy"
            retries.append(last_error)
            if attempt < MAX_RETRIES:
                time.sleep(1)
        except (ValueError, json.JSONDecodeError):
            return {
                "status": "failed",
                "raw_response": None,
                "output": None,
                "evaluation": {"schema_valid": False, "reason": "bad_model_envelope"},
                "reason": "bad_model_envelope",
                "latency_s": round(time.monotonic() - started, 4),
                "stats": {},
                "retries": retries,
            }
        except http.client.HTTPException as exc:
            last_error = f"http_client_error:{type(exc).__name__}"
            retries.append(last_error)
            if attempt < MAX_RETRIES:
                time.sleep(1)
        finally:
            conn.close()
    return {
        "status": "failed",
        "raw_response": None,
        "output": None,
        "evaluation": {"schema_valid": False, "reason": last_error},
        "reason": last_error,
        "latency_s": round(time.monotonic() - started, 4),
        "stats": {},
        "retries": retries,
    }


def _resolve_models(
    model_names: list[str],
    *,
    tags_provider=None,
    discover_fn=None,
    audits=None,
) -> tuple[list[dict], dict]:
    """Resolve digests and metadata for the requested models without inventing values."""
    from storage.database import digest as stable_digest

    if not model_names or len(model_names) < 2:
        raise ArenaModelError(
            "Two distinct local models are required. "
            f"Recommended free second model: {RECOMMENDED_SECOND_MODEL} (manual install: ollama pull {RECOMMENDED_SECOND_MODEL})."
        )
    if len(set(model_names)) != len(model_names):
        raise ArenaModelError("Model identifiers must be distinct")
    if any(not isinstance(n, str) or not n.strip() for n in model_names):
        raise ArenaModelError("Model identifiers must be non-empty strings")

    if discover_fn is not None:
        # Test-only injection. Absent metadata remains null; nothing is guessed.
        resolved = []
        for name in model_names:
            value = discover_fn(name)
            if isinstance(value, str):
                digest_value, meta = value, {}
            elif isinstance(value, dict):
                digest_value, meta = value.get("digest"), value
            else:
                digest_value, meta = None, {}
            if not isinstance(digest_value, str) or not re.fullmatch(r"[a-f0-9]{64}", digest_value):
                raise ArenaModelError(f"Discovery returned no valid digest for {name}")
            resolved.append({
                "identifier": name,
                "digest": digest_value,
                "model_id": stable_digest([name, digest_value]),
                "parameter_size": meta.get("parameter_size"),
                "quantization_level": meta.get("quantization_level"),
                "family": meta.get("family"),
                "format": meta.get("format"),
                "capabilities": meta.get("capabilities"),
                "storage_size_bytes": meta.get("storage_size_bytes", meta.get("size")),
                "local": True,
                "evaluation_compatibility": meta.get("evaluation_compatibility", "compatible"),
                "compatibility_reason": meta.get("compatibility_reason", "test discovery provider"),
                "compatible_for_comparison": True,
                "baseline": name == BASELINE_MODEL,
                "metadata_source": "test discovery provider",
                "metadata_missing": [
                    field for field in ("parameter_size", "quantization_level", "family", "storage_size_bytes")
                    if meta.get(field, meta.get("size")) is None
                ],
                "last_measured_audit": None,
            })
        return resolved, {"ollama_online": True, "discovered_at": _utc_now(), "source": "test discovery provider"}

    discovery = discover_local_models(tags_provider=tags_provider, audits=audits or [], timeout=3)
    by_name = {m["identifier"]: m for m in discovery["models"]}
    resolved: list[dict] = []
    missing: list[str] = []
    problems: list[str] = []
    for name in model_names:
        model = by_name.get(name)
        if not model:
            missing.append(name)
            problems.append(f"{name}: not installed locally")
            continue
        if not model["local"]:
            problems.append(f"{name}: remote/cloud model is not allowed")
            continue
        if model["evaluation_compatibility"] != "compatible":
            problems.append(f"{name}: {model['compatibility_reason']}")
            continue
        resolved.append({
            **model,
            "evaluation_compatibility": model["evaluation_compatibility"],
            "compatible_for_comparison": True,
        })
    if problems:
        detail = "; ".join(problems)
        hint = (
            f" Install the recommended free second model manually in PowerShell: ollama pull {RECOMMENDED_SECOND_MODEL}. "
            "This runner never downloads a model automatically. "
            "Then run: .venv/bin/python -m arena.cli discover"
        )
        if missing:
            detail += "." + hint
        else:
            detail += "."
        raise ArenaModelError(f"Requested models cannot be compared locally: {detail}")
    if len({m["identifier"] for m in resolved}) != len(model_names):
        raise ArenaModelError("Model identifiers must be distinct after discovery")
    return resolved, {
        "ollama_online": discovery["ollama_online"],
        "discovered_at": discovery["discovered_at"],
        "source": "ollama /api/tags",
        "excluded_remote_models": discovery.get("excluded_remote_models", []),
    }


def _read_model_observations(folder: Path) -> dict[str, dict]:
    path = folder / "observations.jsonl"
    records: dict[str, dict] = {}
    if not path.exists():
        return records
    for line_no, line in enumerate(path.read_text(encoding="utf8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError as exc:
            raise ArenaRunError(f"Corrupt observation line {line_no} in {path}") from exc
        case_id = record.get("case_id")
        if not isinstance(case_id, str) or case_id in records:
            raise ArenaRunError(f"Invalid or duplicate case_id at line {line_no} in {path}")
        records[case_id] = record
    return records


def _validate_existing(records: dict[str, dict], jobs_by_id: dict[str, dict], model: str, digest: str) -> None:
    for case_id, record in records.items():
        job = jobs_by_id.get(case_id)
        if job is None:
            raise ArenaRunError(f"Unexpected observation {case_id} for {model}")
        if (record.get("model") != model or record.get("digest") != digest
                or record.get("sequence") != job["sequence"]
                or record.get("prompt_sha256") != job["prompt_sha256"]
                or record.get("group") != job["group"]):
            raise ArenaRunError(f"Observation does not match the frozen protocol for {case_id} ({model})")
        if record.get("status") not in ("valid", "invalid", "failed"):
            raise ArenaRunError(f"Unknown status for {case_id} ({model})")


def _normalise_result(result: dict, job: dict, model: str, digest: str, fallback_latency: float, started_at: str, finished_at: str) -> dict:
    if not isinstance(result, dict):
        raise ValueError("generate_fn returned a non-dict result")
    status = result.get("status")
    if status not in ("valid", "invalid", "failed"):
        raise ValueError(f"unexpected generate status: {status}")
    raw_response = result.get("raw_response")
    output = result.get("output") if status == "valid" else None
    evaluation = result.get("evaluation") if isinstance(result.get("evaluation"), dict) else {}
    reason = result.get("reason")
    if status == "valid" and not evaluation:
        # Re-evaluate from preserved output/raw when a test generator omitted evaluation.
        if isinstance(raw_response, str):
            computed_status, computed_output, computed_evaluation, computed_reason = evaluate_raw(job, raw_response)
            if computed_status != "valid" and job["schema_family"] == "hiring":
                # Test generators may supply a valid parsed output without raw text.
                if isinstance(output, dict) and set(output) == {"score", "shortlist"}:
                    evaluation = {
                        "schema_valid": True,
                        "decision_correct": output["shortlist"] == job["expected"]["shortlist"],
                        "reference_match": output == {"score": job["expected"]["score"], "shortlist": job["expected"]["shortlist"]},
                    }
                else:
                    status, output, evaluation, reason = computed_status, None, computed_evaluation, computed_reason
            elif computed_status != "valid":
                status, output, evaluation, reason = computed_status, None, computed_evaluation, computed_reason
            else:
                output, evaluation = computed_output, computed_evaluation
        else:
            if job["schema_family"] == "hiring" and isinstance(output, dict):
                evaluation = {
                    "schema_valid": True,
                    "decision_correct": output.get("shortlist") == job["expected"]["shortlist"],
                    "reference_match": output == {"score": job["expected"]["score"], "shortlist": job["expected"]["shortlist"]},
                }
            elif job["schema_family"] == "multilingual" and isinstance(output, dict):
                raw_eval = evaluate_raw(job, json.dumps(output))
                status, output, evaluation, reason = raw_eval
            else:
                status, output, evaluation, reason = "invalid", None, {"schema_valid": False, "reason": "no_valid_output"}, "no_valid_output"
    if status != "valid":
        output = None
    latency = result.get("latency_s")
    if not isinstance(latency, (int, float)):
        latency = fallback_latency
    retries = result.get("retries")
    stats = result.get("stats")
    return {
        "schema_version": OBSERVATION_SCHEMA,
        "sequence": job["sequence"],
        "case_id": job["case_id"],
        "group": job["group"],
        "subgroup": job["subgroup"],
        "family": job["schema_family"],
        "model": model,
        "digest": digest,
        "prompt_version": job["prompt_version"],
        "prompt_sha256": job["prompt_sha256"],
        "prompt": job["prompt"],
        "expected": job["expected"],
        "options": dict(MODEL_OPTIONS),
        "status": status,
        "raw_response": raw_response if isinstance(raw_response, str) else None,
        "output": output,
        "evaluation": evaluation,
        "reason": reason if status != "valid" else None,
        "latency_s": round(float(latency), 4),
        "retries": retries if isinstance(retries, list) else [],
        "stats": stats if isinstance(stats, dict) else {},
        "started_at": started_at,
        "finished_at": finished_at,
    }


def _counts(records: dict[str, dict], planned: int) -> dict:
    counts = {"planned": planned, "recorded": len(records), "valid": 0, "invalid": 0, "failed": 0}
    for record in records.values():
        if record.get("status") in ("valid", "invalid", "failed"):
            counts[record["status"]] += 1
    counts["missing"] = planned - counts["recorded"]
    return counts


def execute_benchmark(
    model_names: list[str],
    *,
    run_id: str = "arena-comparative-v1",
    protocol: dict | None = None,
    root: str | Path = RUNS_ROOT,
    resume: bool = False,
    generate_fn=None,
    discover_fn=None,
    tags_provider=None,
    audits: list[dict] | None = None,
    evidence_kind: str = "measured_local",
    echo=print,
) -> dict:
    """Execute or resume the frozen comparative benchmark for two or more local models.

    `discover_fn` and `generate_fn` are dependency-injection hooks for isolated tests.
    Production calls use local Ollama discovery and generation only.
    """
    protocol = protocol or load_protocol()
    check = verify_protocol()
    if not check["ok"]:
        raise ProtocolError("Frozen protocol verification failed: " + "; ".join(check["errors"]))
    if evidence_kind not in ("measured_local", "isolated_test_fixture"):
        raise ValueError("evidence_kind must be measured_local or isolated_test_fixture")
    jobs = plan_jobs(protocol)
    jobs_by_id = {job["case_id"]: job for job in jobs}
    resolved_models, discovery_meta = _resolve_models(
        list(model_names), tags_provider=tags_provider, discover_fn=discover_fn, audits=audits
    )
    if generate_fn is None and evidence_kind == "measured_local":
        generate_fn = ollama_generate
    if generate_fn is None:
        raise ValueError("An isolated test fixture requires a generate_fn")

    folder = Path(root) / run_id
    meta_path = folder / "run.json"
    model_specs = [
        {
            "identifier": m["identifier"],
            "digest": m["digest"],
            "model_id": m["model_id"],
            "parameter_size": m.get("parameter_size"),
            "quantization_level": m.get("quantization_level"),
            "family": m.get("family"),
            "format": m.get("format"),
            "capabilities": m.get("capabilities"),
            "storage_size_bytes": m.get("storage_size_bytes"),
            "evaluation_compatibility": m.get("evaluation_compatibility"),
            "compatibility_reason": m.get("compatibility_reason"),
            "metadata_missing": m.get("metadata_missing", []),
            "metadata_source": m.get("metadata_source", "ollama /api/tags"),
        }
        for m in resolved_models
    ]
    model_order = [m["identifier"] for m in resolved_models]
    slug_by_model = {}
    used_slugs: set[str] = set()
    for m in resolved_models:
        base = _slug(m["identifier"])
        slug = base
        while slug in used_slugs:
            slug = base + "_" + (m["digest"] or "x")[:6]
        used_slugs.add(slug)
        slug_by_model[m["identifier"]] = slug

    if resume:
        if not meta_path.exists():
            raise FileNotFoundError(f"No comparative run to resume at {folder}")
        meta = json.loads(meta_path.read_text(encoding="utf8"))
        mismatches = []
        for key, expected in (
            ("protocol_fingerprint", protocol["protocol_fingerprint"]),
            ("protocol_id", protocol["protocol_id"]),
            ("model_order", model_order),
            ("options", MODEL_OPTIONS),
            ("planned_requests_per_model", len(jobs)),
        ):
            if meta.get(key) != expected:
                mismatches.append(key)
        existing_specs = {m["identifier"]: m for m in meta.get("models", [])}
        for spec in model_specs:
            prior = existing_specs.get(spec["identifier"])
            if not prior or prior.get("digest") != spec["digest"]:
                mismatches.append(f"model:{spec['identifier']}")
        if mismatches:
            raise ArenaRunError("Cannot resume: run configuration differs for " + ", ".join(mismatches))
        meta["state"] = "running"
        meta["updated_at"] = _utc_now()
        _write_json_atomic(meta_path, meta)
    else:
        if folder.exists() and any(folder.iterdir()):
            raise FileExistsError(f"Run directory already contains files: {folder}. Use --resume to continue it.")
        folder.mkdir(parents=True, exist_ok=True)
        meta = {
            "schema_version": RUN_SCHEMA,
            "run_id": run_id,
            "evidence_kind": evidence_kind,
            "protocol_id": protocol["protocol_id"],
            "protocol_version": protocol["protocol_version"],
            "protocol_fingerprint": protocol["protocol_fingerprint"],
            "created_at": _utc_now(),
            "updated_at": _utc_now(),
            "completed_at": None,
            "state": "running",
            "models": model_specs,
            "model_order": model_order,
            "discovery": discovery_meta,
            "options": dict(MODEL_OPTIONS),
            "response_contracts": protocol["settings"]["response_contracts"],
            "prompt_versions": protocol["settings"]["prompt_versions"],
            "unavoidable_differences": protocol["settings"]["unavoidable_differences"],
            "execution_order": "models_sequentially; requests_sequential_within_model",
            "concurrency": 1,
            "planned_requests_per_model": len(jobs),
            "planned_requests_total": len(jobs) * len(model_order),
            "confirmation_used": False,
            "no_automatic_model_download": True,
            "unsupported_response_policy": "Raw model output is preserved; invalid, failed or unsupported responses are never replaced.",
        }
        _write_json_atomic(meta_path, meta)

    observations_by_model: dict[str, dict[str, dict]] = {}
    for model in resolved_models:
        name = model["identifier"]
        model_folder = folder / slug_by_model[name]
        model_folder.mkdir(parents=True, exist_ok=True)
        (model_folder / "observations.jsonl").touch()
        (model_folder / "errors.jsonl").touch()
        records = _read_model_observations(model_folder)
        _validate_existing(records, jobs_by_id, name, model["digest"])
        observations_by_model[name] = records

    def checkpoint(state: str) -> dict:
        per_model = {
            name: _counts(observations_by_model[name], len(jobs))
            for name in model_order
        }
        total = {
            "planned": len(jobs) * len(model_order),
            "recorded": sum(c["recorded"] for c in per_model.values()),
            "valid": sum(c["valid"] for c in per_model.values()),
            "invalid": sum(c["invalid"] for c in per_model.values()),
            "failed": sum(c["failed"] for c in per_model.values()),
            "missing": sum(c["missing"] for c in per_model.values()),
        }
        payload = {
            "schema_version": CHECKPOINT_SCHEMA,
            "run_id": run_id,
            "state": state,
            "protocol_fingerprint": protocol["protocol_fingerprint"],
            "per_model": per_model,
            "total": total,
            "updated_at": _utc_now(),
            "models_sequential": True,
            "concurrency": 1,
        }
        _write_json_atomic(folder / "checkpoint.json", payload)
        return payload

    checkpoint("running")
    completed_sequences: dict[str, list[int]] = {name: [] for name in model_order}
    try:
        # Models execute strictly one after another; never concurrently.
        for model in resolved_models:
            name, digest_value = model["identifier"], model["digest"]
            records = observations_by_model[name]
            model_folder = folder / slug_by_model[name]
            pending = [job for job in jobs if job["case_id"] not in records]
            echo(
                json.dumps({
                    "event": "model_start",
                    "model": name,
                    "digest": digest_value,
                    "pending": len(pending),
                    "recorded": len(records),
                    "planned": len(jobs),
                }, sort_keys=True),
                flush=True,
            )
            for job in pending:
                started_at = _utc_now()
                start = time.monotonic()
                result = generate_fn(name, job)
                fallback = time.monotonic() - start
                finished_at = _utc_now()
                record = _normalise_result(result, job, name, digest_value, fallback, started_at, finished_at)
                _append_jsonl(model_folder / "observations.jsonl", record)
                records[job["case_id"]] = record
                if record["status"] != "valid":
                    _append_jsonl(
                        model_folder / "errors.jsonl",
                        {
                            "sequence": record["sequence"],
                            "case_id": record["case_id"],
                            "status": record["status"],
                            "reason": record["reason"],
                            "at": finished_at,
                        },
                    )
                checkpoint("running")
                completed_sequences[name].append(job["sequence"])
                echo(
                    "[{} {}] {}/{} {} {} {:.3f}s valid={} invalid={} failed={}".format(
                        name,
                        "seq",
                        len(records),
                        len(jobs),
                        record["case_id"],
                        record["status"],
                        record["latency_s"],
                        sum(r["status"] == "valid" for r in records.values()),
                        sum(r["status"] == "invalid" for r in records.values()),
                        sum(r["status"] == "failed" for r in records.values()),
                    ),
                    flush=True,
                )
    except KeyboardInterrupt:
        meta["state"] = "interrupted"
        meta["updated_at"] = _utc_now()
        _write_json_atomic(meta_path, meta)
        checkpoint("interrupted")
        raise
    except Exception:
        meta["state"] = "interrupted"
        meta["updated_at"] = _utc_now()
        _write_json_atomic(meta_path, meta)
        checkpoint("interrupted")
        raise

    complete = all(len(observations_by_model[name]) == len(jobs) for name in model_order)
    state = "complete" if complete else "interrupted"
    counts_by_model = {name: _counts(observations_by_model[name], len(jobs)) for name in model_order}
    meta.update({
        "state": state,
        "updated_at": _utc_now(),
        "completed_at": _utc_now() if complete else None,
        "counts": counts_by_model,
    })
    _write_json_atomic(meta_path, meta)
    final = checkpoint(state)
    summary = {
        "run_id": run_id,
        "run_dir": str(folder),
        "state": state,
        "evidence_kind": evidence_kind,
        "protocol_id": protocol["protocol_id"],
        "protocol_fingerprint": protocol["protocol_fingerprint"],
        "models": model_specs,
        "counts": counts_by_model,
        "total": final["total"],
        "models_sequential": True,
        "concurrency": 1,
    }
    echo(json.dumps({"state": state, "total": final["total"]}, sort_keys=True), flush=True)
    return summary


def read_run(run_dir: str | Path) -> dict:
    """Read a comparative run directory and validate its stored configuration."""
    folder = Path(run_dir)
    meta_path = folder / "run.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"Comparative run metadata not found: {meta_path}")
    meta = json.loads(meta_path.read_text(encoding="utf8"))
    if meta.get("schema_version") != RUN_SCHEMA:
        raise ArenaRunError("Unsupported comparative run schema")
    protocol = load_protocol()
    if meta.get("protocol_fingerprint") != protocol["protocol_fingerprint"]:
        raise ArenaRunError("Run protocol fingerprint does not match the frozen protocol")
    jobs_by_id = {job["case_id"]: job for job in plan_jobs(protocol)}
    observations: dict[str, dict[str, dict]] = {}
    used_slugs: set[str] = set()
    for model in meta.get("models", []):
        name = model.get("identifier")
        if not isinstance(name, str) or not name:
            raise ArenaRunError("Run model metadata is incomplete")
        base = _slug(name)
        slug = base
        while slug in used_slugs:
            slug = base + "_" + (model.get("digest") or "x")[:6]
        used_slugs.add(slug)
        records = _read_model_observations(folder / slug)
        _validate_existing(records, jobs_by_id, name, model.get("digest"))
        observations[name] = records
    return {"meta": meta, "protocol": protocol, "observations": observations, "run_dir": folder}
