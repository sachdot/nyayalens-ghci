"""Temporal activity wrappers for the NyayaLens Repair Lab single-case retest.

Each wrapper imports the existing project function inside its body so this
module can be imported without the application dependencies. Inputs and
results are plain dicts or strings. No secrets, hashes or tokens are stored in
inputs or results; the model digest is the local Ollama content digest only.
"""
from __future__ import annotations

from temporalio import activity

MODEL = "qwen2.5:3b"


@activity.defn
def load_case(payload: dict) -> dict:
    from repairlab.failures import get_case

    return get_case(payload["case_id"])


@activity.defn
def build_plan(payload: dict) -> dict:
    from repairlab.runner import build_plan as build_retest_plan

    jobs = build_retest_plan(
        "single",
        strategy=payload["strategy"],
        case_id=payload["case_id"],
    )
    return {"jobs": jobs}


@activity.defn
def resolve_model_digest(model: str) -> str:
    from repairlab.runner import default_discover

    return default_discover(model)


@activity.defn
def generate_response(payload: dict) -> dict:
    from repairlab.runner import default_generate

    return default_generate(payload["model"], payload["job"])


@activity.defn
def normalise_result(payload: dict) -> dict:
    from datetime import datetime, timezone

    from evaluation.prompt_templates import OPTIONS
    from repairlab.runner import _normalise_result

    result = payload["result"]
    latency = result.get("latency_s") if isinstance(result, dict) else None
    fallback_latency = float(latency) if isinstance(latency, (int, float)) else 0.0
    now = datetime.now(timezone.utc).isoformat()
    return _normalise_result(
        result,
        payload["job"],
        fallback_latency,
        payload["model"],
        payload["digest"],
        dict(OPTIONS),
        payload.get("started_at", now),
        payload.get("finished_at", now),
    )
