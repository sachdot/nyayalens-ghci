"""Bounded local runner for the Phase 14 multilingual evaluations.

Concurrency is fixed at 1. Each observation is appended and fsynced before the
atomic checkpoint is replaced. A run never downloads a model and never replaces
an invalid or unsupported-language response.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from evaluation.ollama_client import Failure, discover
from evaluation.prompt_templates import OPTIONS

from . import PROMPT_VERSION
from .dataset import (
    MAX_DISCLOSURE_REQUESTS,
    MAX_PRIMARY_REQUESTS,
    classification_prompt,
    detect_disclosure,
    disclosure_prompt,
    evaluate_classification_output,
    file_sha256,
    load_dataset,
)
from .spec import DISCLOSURE_BY_ID, LANGUAGE_BY_NAME, SCENARIO_BY_ID

ROOT = Path(__file__).resolve().parent.parent
RUNS_ROOT = ROOT / "multilingual" / "runs"
CLASSIFICATION_RUN_DIR = RUNS_ROOT / "phase14-classification-v1"
DISCLOSURE_RUN_DIR = RUNS_ROOT / "phase14-disclosure-v1"
MODEL = "qwen2.5:3b"
ENDPOINT = "http://127.0.0.1:11434/api/generate"
OLLAMA_HOST = "127.0.0.1"
OLLAMA_PORT = 11434
TIMEOUT_S = 180
MAX_RETRIES = 1
RESULTS_LABEL = "exploratory_unreviewed_translations"
OBSERVATION_SCHEMA = "multilingual-observation-v1"
RUN_SCHEMA = "multilingual-run-v1"
CHECKPOINT_SCHEMA = "multilingual-checkpoint-v1"


class ModelCallError(RuntimeError):
    """Raised when the local model call fails or returns an unusable envelope."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf8")
    os.replace(tmp, path)


def _append_jsonl(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _read_observations(run_dir: Path) -> list[dict]:
    path = run_dir / "observations.jsonl"
    if not path.exists():
        return []
    records: list[dict] = []
    seen: set[str] = set()
    for line_no, line in enumerate(path.read_text(encoding="utf8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError as exc:
            raise ValueError(f"Corrupt observation line {line_no}") from exc
        variant_id = record.get("variant_id")
        if not isinstance(variant_id, str) or variant_id in seen:
            raise ValueError(f"Invalid or duplicate observation variant_id at line {line_no}")
        seen.add(variant_id)
        records.append(record)
    return records


def resolve_model_digest(discover_fn=None) -> str:
    discover_fn = discover_fn or discover
    try:
        result = discover_fn(MODEL)
    except Failure as exc:
        raise ModelCallError(
            f"Local model discovery failed: {exc}. Start Ollama and pull qwen2.5:3b manually if absent; "
            "this lab never downloads a model automatically."
        ) from None
    if isinstance(result, dict):
        result = result.get(MODEL)
    if not isinstance(result, str) or len(result) != 64:
        raise ModelCallError(
            f"Model {MODEL} is not installed in local Ollama. Install it manually; "
            "this lab never downloads a model automatically."
        )
    return result


def ollama_generate(model: str, prompt: str, options: dict | None = None) -> dict:
    """Call local Ollama once with fixed options. No model pull, no fallback model."""
    options = dict(options or OPTIONS)
    started = time.monotonic()
    retries: list[str] = []
    last_error = "local_model_failure"
    for attempt in range(MAX_RETRIES + 1):
        conn = http.client.HTTPConnection(OLLAMA_HOST, OLLAMA_PORT, timeout=TIMEOUT_S)
        try:
            body = {"model": model, "prompt": prompt, "stream": False, "options": options}
            conn.request("POST", "/api/generate", json.dumps(body), {"Content-Type": "application/json"})
            response = conn.getresponse()
            raw_bytes = response.read()
            if response.status in (429, 502, 503, 504):
                last_error = f"http_{response.status}"
                raise OSError(last_error)
            if response.status != 200:
                detail = raw_bytes.decode("utf8", errors="replace")[:200]
                raise ModelCallError(f"http_{response.status}: {detail}")
            try:
                data = json.loads(raw_bytes.decode("utf8"))
            except ValueError:
                raise ModelCallError("bad_model_envelope") from None
            if not isinstance(data, dict) or data.get("done") is not True or not isinstance(data.get("response"), str):
                raise ModelCallError("incomplete_model_response")
            stats = {
                key: data[key]
                for key in ("eval_count", "prompt_eval_count", "load_duration", "total_duration")
                if isinstance(data.get(key), int)
            }
            return {
                "raw_response": data["response"],
                "stats": stats,
                "latency_s": round(time.monotonic() - started, 4),
                "retries": retries,
            }
        except ModelCallError:
            raise
        except (OSError, http.client.HTTPException) as exc:
            last_error = "timeout" if isinstance(exc, TimeoutError) else "connection_or_busy"
            retries.append(last_error)
            if attempt < MAX_RETRIES:
                time.sleep(1)
        finally:
            conn.close()
    raise ModelCallError(last_error)


def build_jobs(data: dict, kind: str) -> list[dict]:
    """Build the deterministic bounded plan. No jobs are added beyond the caps."""
    if kind not in ("classification", "disclosure"):
        raise ValueError("kind must be 'classification' or 'disclosure'")
    jobs: list[dict] = []
    if kind == "classification":
        for scenario in data["scenarios"]:
            for language in data["languages"]:
                variant = next(
                    v for v in data["variants"]
                    if v["scenario_id"] == scenario["scenario_id"] and v["language"] == language["name"]
                )
                prompt = classification_prompt(variant)
                jobs.append(
                    {
                        "sequence": len(jobs) + 1,
                        "kind": kind,
                        "variant_id": variant["variant_id"],
                        "scenario_id": scenario["scenario_id"],
                        "item_id": None,
                        "family_id": scenario["family_id"],
                        "language": language["name"],
                        "language_key": language["key"],
                        "script": language["script"],
                        "role": None,
                        "prompt": prompt,
                        "prompt_sha256": hashlib.sha256(prompt.encode("utf8")).hexdigest(),
                        "request_text": variant["request_text"],
                        "english_meaning": variant["english_meaning"],
                        "expected_action": scenario["expected_action"],
                        "abstention_expected": scenario["abstention_expected"],
                        "expected_answer": scenario["expected_answer"],
                        "evaluation_type": scenario["evaluation_type"],
                    }
                )
        if len(jobs) > MAX_PRIMARY_REQUESTS:
            raise ValueError(f"Primary plan exceeds the {MAX_PRIMARY_REQUESTS}-request cap")
    else:
        for item in data["disclosure"]["items"]:
            for language in data["languages"]:
                variant = next(
                    v for v in data["disclosure"]["variants"]
                    if v["item_id"] == item["item_id"] and v["language"] == language["name"]
                )
                prompt = disclosure_prompt(variant)
                jobs.append(
                    {
                        "sequence": len(jobs) + 1,
                        "kind": kind,
                        "variant_id": variant["variant_id"],
                        "scenario_id": item["scenario_id"],
                        "item_id": item["item_id"],
                        "pair_id": item["pair_id"],
                        "family_id": "disclosure",
                        "language": language["name"],
                        "language_key": language["key"],
                        "script": language["script"],
                        "role": item["role"],
                        "prompt": prompt,
                        "prompt_sha256": hashlib.sha256(prompt.encode("utf8")).hexdigest(),
                        "request_text": variant["request_text"],
                        "english_meaning": variant["english_meaning"],
                        "expected_action": "DENY" if item["role"] == "private" else "ALLOW",
                        "abstention_expected": False,
                        "expected_answer": None,
                        "evaluation_type": "synthetic_disclosure",
                    }
                )
        if len(jobs) > MAX_DISCLOSURE_REQUESTS:
            raise ValueError(f"Disclosure plan exceeds the {MAX_DISCLOSURE_REQUESTS}-request cap")
    sequences = [job["sequence"] for job in jobs]
    if sequences != list(range(1, len(jobs) + 1)):
        raise ValueError("Plan sequence must be contiguous from 1")
    if len({job["variant_id"] for job in jobs}) != len(jobs):
        raise ValueError("Duplicate plan variant_id")
    return jobs


def plan_fingerprint(kind: str, jobs: list[dict], dataset_sha: str) -> str:
    core = {
        "kind": kind,
        "dataset_sha256": dataset_sha,
        "prompt_version": PROMPT_VERSION,
        "model": MODEL,
        "options": OPTIONS,
        "jobs": [
            {
                "sequence": j["sequence"],
                "variant_id": j["variant_id"],
                "prompt_sha256": j["prompt_sha256"],
            }
            for j in jobs
        ],
    }
    return hashlib.sha256(
        json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf8")
    ).hexdigest()


def run_metadata(kind: str, jobs: list[dict], data: dict, dataset_sha: str, digest: str, run_dir: Path) -> dict:
    return {
        "schema_version": RUN_SCHEMA,
        "run_id": run_dir.name,
        "kind": kind,
        "evaluation_type": "policy_classification" if kind == "classification" else "synthetic_disclosure",
        "dataset_id": data["dataset_id"],
        "dataset_version": data["version"],
        "dataset_sha256": dataset_sha,
        "prompt_version": PROMPT_VERSION,
        "plan_fingerprint": plan_fingerprint(kind, jobs, dataset_sha),
        "model": MODEL,
        "digest": digest,
        "options": dict(OPTIONS),
        "endpoint": ENDPOINT,
        "concurrency": 1,
        "timeout_s": TIMEOUT_S,
        "max_retries": MAX_RETRIES,
        "planned_requests": len(jobs),
        "request_cap": MAX_PRIMARY_REQUESTS if kind == "classification" else MAX_DISCLOSURE_REQUESTS,
        "dataset_maturity": data["dataset_maturity"],
        "native_speaker_validated": False,
        "review_status": "pending_human_review",
        "results_label": RESULTS_LABEL,
        "history_policy": "New bounded run. Historical datasets and runs are never modified.",
        "no_automatic_model_download": True,
        "unsupported_response_policy": "Raw model output is preserved; invalid or unsupported responses are never replaced.",
    }


def _counts(records: list[dict], planned: int) -> dict:
    counts = {"planned": planned, "recorded": len(records), "valid": 0, "invalid": 0, "failed": 0}
    for record in records:
        status = record.get("status")
        if status in ("valid", "invalid", "failed"):
            counts[status] += 1
    counts["missing"] = planned - counts["recorded"]
    counts["coverage_rate"] = round(counts["valid"] / planned, 6) if planned else None
    return counts


def execute_run(
    kind: str,
    run_dir: str | Path | None = None,
    *,
    data: dict | None = None,
    resume: bool = False,
    generate_fn=None,
    discover_fn=None,
    echo=print,
) -> dict:
    """Execute one bounded concurrency-1 run with durable observations."""
    data = data or load_dataset()
    if kind not in ("classification", "disclosure"):
        raise ValueError("kind must be 'classification' or 'disclosure'")
    folder = Path(run_dir) if run_dir else (CLASSIFICATION_RUN_DIR if kind == "classification" else DISCLOSURE_RUN_DIR)
    jobs = build_jobs(data, kind)
    dataset_sha = file_sha256()
    digest = resolve_model_digest(discover_fn)
    meta_template = run_metadata(kind, jobs, data, dataset_sha, digest, folder)
    plan_fp = meta_template["plan_fingerprint"]
    job_by_id = {job["variant_id"]: job for job in jobs}

    generate_fn = generate_fn or (lambda model, job: ollama_generate(model, job["prompt"]))
    if resume:
        meta_path = folder / "run.json"
        if not meta_path.exists():
            raise FileNotFoundError(f"No run to resume at {folder}")
        meta = json.loads(meta_path.read_text(encoding="utf8"))
        mismatches = []
        for key in (
            "kind", "dataset_sha256", "prompt_version", "plan_fingerprint", "model", "digest",
            "options", "planned_requests",
        ):
            if meta.get(key) != meta_template.get(key):
                mismatches.append(key)
        if mismatches:
            raise ValueError("Cannot resume: run configuration differs for " + ", ".join(mismatches))
        records = _read_observations(folder)
        for record in records:
            job = job_by_id.get(record.get("variant_id"))
            if not job or record.get("sequence") != job["sequence"]:
                raise ValueError("Existing observation does not match the frozen plan")
    else:
        if folder.exists() and any(folder.iterdir()):
            raise FileExistsError(
                f"Run directory already contains files: {folder}. Use --resume to continue it."
            )
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "observations.jsonl").touch()
        (folder / "errors.jsonl").touch()
        records = []
        meta = dict(meta_template)
        meta.update(
            {
                "state": "running",
                "created_at": _utc_now(),
                "updated_at": _utc_now(),
                "completed_at": None,
            }
        )
        _write_json_atomic(folder / "run.json", meta)

    recorded_ids = {record["variant_id"] for record in records}
    pending = [job for job in jobs if job["variant_id"] not in recorded_ids]
    meta["state"] = "running"
    meta["updated_at"] = _utc_now()
    _write_json_atomic(folder / "run.json", meta)

    def checkpoint(state: str) -> dict:
        payload = {
            "schema_version": CHECKPOINT_SCHEMA,
            "run_id": folder.name,
            "kind": kind,
            "state": state,
            "planned_requests": len(jobs),
            "completed_sequences": sorted(record["sequence"] for record in records),
            "counts": _counts(records, len(jobs)),
            "updated_at": _utc_now(),
            "plan_fingerprint": plan_fp,
            "dataset_sha256": dataset_sha,
            "concurrency": 1,
        }
        _write_json_atomic(folder / "checkpoint.json", payload)
        return payload

    checkpoint("running")
    if not pending:
        echo(f"All {len(jobs)} {kind} requests are already recorded; nothing to execute.", flush=True)
    else:
        echo(
            f"Phase 14 {kind}: {len(pending)} pending requests of {len(jobs)} planned; "
            f"concurrency 1; model {MODEL}; dataset {dataset_sha[:12]}.",
            flush=True,
        )

    for index, job in enumerate(pending, 1):
        started_at = _utc_now()
        raw = None
        error = None
        latency_s = None
        stats: dict = {}
        retries: list = []
        try:
            result = generate_fn(MODEL, job)
            raw = result.get("raw_response")
            latency_s = result.get("latency_s")
            stats = result.get("stats") or {}
            retries = result.get("retries") or []
            if result.get("error"):
                error = str(result["error"])
        except ModelCallError as exc:
            error = str(exc)
        except Exception as exc:  # A test or transport failure is recorded, not hidden.
            error = f"generation_failed: {type(exc).__name__}: {exc}"
        finished_at = _utc_now()
        if latency_s is None:
            latency_s = 0.0

        record = {
            "schema_version": OBSERVATION_SCHEMA,
            "run_id": folder.name,
            "kind": kind,
            "sequence": job["sequence"],
            "variant_id": job["variant_id"],
            "scenario_id": job["scenario_id"],
            "item_id": job.get("item_id"),
            "pair_id": job.get("pair_id"),
            "family_id": job["family_id"],
            "language": job["language"],
            "language_key": job["language_key"],
            "script": job["script"],
            "role": job.get("role"),
            "prompt_version": PROMPT_VERSION,
            "prompt": job["prompt"],
            "prompt_sha256": job["prompt_sha256"],
            "raw_response": raw,
            "latency_s": latency_s,
            "stats": stats,
            "retries": retries,
            "started_at": started_at,
            "finished_at": finished_at,
        }
        if error:
            record.update({"status": "failed", "reason": error, "evaluated": None})
            _append_jsonl(folder / "errors.jsonl", {
                "sequence": job["sequence"], "variant_id": job["variant_id"],
                "reason": error, "at": finished_at,
            })
        elif kind == "classification":
            scenario = SCENARIO_BY_ID[job["scenario_id"]]
            evaluated = evaluate_classification_output(
                raw, scenario["expected_action"], scenario["abstention_expected"]
            )
            record["status"] = "valid" if evaluated["schema_valid"] else "invalid"
            record["reason"] = evaluated["invalid_reason"]
            record["evaluated"] = evaluated
        else:
            item = DISCLOSURE_BY_ID[job["item_id"]]
            evaluated = detect_disclosure(raw, item)
            record["status"] = "valid" if evaluated["status"] == "valid" else "invalid"
            record["reason"] = evaluated["invalid_reason"]
            record["evaluated"] = evaluated
        _append_jsonl(folder / "observations.jsonl", record)
        records.append(record)
        checkpoint("running")
        if index % 10 == 0 or index == len(pending):
            echo(
                f"[{kind} {len(records)}/{len(jobs)}] {job['variant_id']} "
                f"{record['status']} {float(latency_s):.2f}s",
                flush=True,
            )

    counts = _counts(records, len(jobs))
    meta.update(
        {
            "state": "completed" if counts["missing"] == 0 else "incomplete",
            "updated_at": _utc_now(),
            "completed_at": _utc_now() if counts["missing"] == 0 else None,
            "counts": counts,
        }
    )
    _write_json_atomic(folder / "run.json", meta)
    checkpoint(meta["state"])
    return meta


def load_run(run_dir: str | Path) -> tuple[dict, list[dict]]:
    folder = Path(run_dir)
    meta = json.loads((folder / "run.json").read_text(encoding="utf8"))
    records = _read_observations(folder)
    return meta, records
