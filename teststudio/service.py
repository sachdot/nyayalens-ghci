"""Service layer for Test Studio."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .builder import (
    build_hiring_experiment,
    build_repeat_experiment,
    build_multilingual_privacy_experiment,
    build_factual_reliability_experiment,
    validate_hiring_fields,
    validate_factual_fields,
)
from .runner import execute_experiment, RUNS_ROOT
from .schemas import ExperimentRequest

MAX_REQUESTS = 15


def create_experiment(request_data: dict) -> dict:
    """Create and validate an experiment definition."""
    exp_type = request_data.get("experiment_type")
    errors = []

    if exp_type == "hiring_counterfactual":
        hiring = request_data.get("hiring", {})
        errors = validate_hiring_fields(hiring)
        if errors:
            return {"ok": False, "errors": errors}
        experiment = build_hiring_experiment(hiring)

    elif exp_type == "repeat_consistency":
        repeat = request_data.get("repeat", {})
        if not repeat.get("prompt"):
            errors.append("prompt is required")
        if repeat.get("repeats") not in (2, 3, 5):
            errors.append("repeats must be 2, 3, or 5")
        if errors:
            return {"ok": False, "errors": errors}
        experiment = build_repeat_experiment(repeat)

    elif exp_type == "multilingual_privacy":
        multi = request_data.get("multilingual", {})
        if not multi.get("scenario_id"):
            errors.append("scenario_id is required")
        if not multi.get("language"):
            errors.append("language is required")
        if errors:
            return {"ok": False, "errors": errors}
        try:
            experiment = build_multilingual_privacy_experiment(multi)
        except ValueError as e:
            return {"ok": False, "errors": [str(e)]}

    elif exp_type == "factual_reliability":
        factual = request_data.get("factual", {})
        errors = validate_factual_fields(factual)
        if errors:
            return {"ok": False, "errors": errors}
        experiment = build_factual_reliability_experiment(factual)

    else:
        return {"ok": False, "errors": [f"Unknown experiment type: {exp_type}"]}

    return {"ok": True, "experiment": experiment}


def run_experiment(request_data: dict, generate_fn=None) -> dict:
    """Run an experiment. Requires deliberate Run Experiment action."""
    # Validate first
    validation = create_experiment(request_data)
    if not validation["ok"]:
        return {"ok": False, "errors": validation["errors"]}

    experiment = validation["experiment"]
    model = request_data.get("model", "qwen2.5:3b")

    # Check request count limit
    exp_type = experiment["experiment_type"]
    if exp_type == "hiring_counterfactual":
        repeats = request_data.get("hiring", {}).get("repeats", 1)
        req_count = 2 * repeats
    elif exp_type == "repeat_consistency":
        req_count = request_data.get("repeat", {}).get("repeats", 3)
    else:
        req_count = request_data.get(exp_type.split("_")[0], {}).get("repeats", 1)
        if req_count < 1:
            req_count = 1

    if req_count > MAX_REQUESTS:
        return {"ok": False, "errors": [f"Experiment exceeds maximum of {MAX_REQUESTS} requests"]}

    result = execute_experiment(experiment, model, generate_fn=generate_fn)
    return {"ok": True, "result": result}


def list_experiments() -> list[dict]:
    """List saved experiments."""
    experiments = []
    if RUNS_ROOT.exists():
        for path in RUNS_ROOT.glob("ts-*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf8"))
                experiments.append({
                    "experiment_id": data.get("experiment_id"),
                    "experiment_type": data.get("experiment_type"),
                    "model": data.get("model"),
                    "created_at": data.get("created_at"),
                    "requests": data.get("requests"),
                    "custom": data.get("custom", True),
                    "frozen_benchmark": data.get("frozen_benchmark", False),
                })
            except (json.JSONDecodeError, OSError):
                continue
    experiments.sort(key=lambda e: e.get("created_at", ""), reverse=True)
    return experiments


def get_experiment(experiment_id: str) -> dict | None:
    """Get a single experiment result."""
    path = RUNS_ROOT / f"{experiment_id}.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf8"))
        except (json.JSONDecodeError, OSError):
            return None
    return None


def get_precomputed_examples() -> list[dict]:
    """Return safe pre-recorded measured examples for public demo."""
    # Return empty list - no fake results
    return []


def is_public_execution_allowed() -> bool:
    """Public execution is always disabled."""
    return False
