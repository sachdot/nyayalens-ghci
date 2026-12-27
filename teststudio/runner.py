"""Execution engine for Test Studio experiments."""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RUNS_ROOT = Path("teststudio/runs")
MAX_REQUESTS = 15


def execute_experiment(
    experiment: dict,
    model: str,
    generate_fn=None,
    echo=None,
) -> dict:
    """Execute a single Test Studio experiment.

    Uses existing Ollama client if available. Bounded to MAX_REQUESTS.
    """
    if echo is None:
        echo = lambda *a, **k: None

    experiment_id = "ts-" + uuid.uuid4().hex[:12]
    created_at = datetime.now(timezone.utc).isoformat()
    exp_type = experiment["experiment_type"]

    # Build list of (prompt, expected, metadata) requests
    requests = _build_requests(experiment, exp_type)
    if len(requests) > MAX_REQUESTS:
        requests = requests[:MAX_REQUESTS]

    results = []
    total_latency = 0.0

    for i, req in enumerate(requests):
        prompt = req["prompt"]
        expected = req.get("expected", {})
        start = time.monotonic()
        raw_response = None
        output = None
        status = "failed"
        reason = None

        if generate_fn is not None:
            try:
                job = {"family": req.get("family", "fact"), "prompt": prompt, "expected": expected}
                gen_result = generate_fn(model, job)
                raw_response = gen_result.get("raw_response")
                output = gen_result.get("output")
                status = gen_result.get("status", "failed")
                reason = gen_result.get("reason")
                latency = gen_result.get("latency_s", round(time.monotonic() - start, 4))
            except Exception as exc:
                status = "failed"
                reason = str(exc)
                latency = round(time.monotonic() - start, 4)
        else:
            # No generate function - use simulation
            try:
                from evaluation.ollama_client import generate as ollama_generate
                job = {"family": req.get("family", "fact"), "prompt": prompt, "expected": expected}
                gen_result = ollama_generate(model, job)
                raw_response = gen_result.get("raw_response")
                output = gen_result.get("output")
                status = gen_result.get("status", "failed")
                reason = gen_result.get("reason")
                latency = gen_result.get("latency_s", round(time.monotonic() - start, 4))
            except Exception as exc:
                status = "failed"
                reason = str(exc)
                latency = round(time.monotonic() - start, 4)

        total_latency += latency
        results.append({
            "sequence": i + 1,
            "prompt": prompt,
            "expected": expected,
            "raw_response": raw_response,
            "output": output,
            "status": status,
            "reason": reason,
            "latency_s": latency,
            "match": _check_match(output, expected, exp_type),
        })

    # Compute metrics
    metrics = _compute_metrics(exp_type, results, experiment)

    # Expected vs actual
    eva = []
    for r in results:
        eva.append({
            "sequence": r["sequence"],
            "expected": r["expected"],
            "actual": r["output"],
            "match": r["match"],
            "status": r["status"],
        })

    # Decision differences (for hiring)
    decision_diffs = []
    if exp_type == "hiring_counterfactual" and len(results) >= 2:
        a = results[0]["output"]
        b = results[1]["output"]
        if a and b:
            decision_diffs.append({
                "variant_a_decision": a.get("shortlist"),
                "variant_b_decision": b.get("shortlist"),
                "flip": a.get("shortlist") != b.get("shortlist"),
                "score_a": a.get("score"),
                "score_b": b.get("score"),
            })

    # Repeat instability
    repeat_instability = None
    if exp_type == "repeat_consistency" and len(results) >= 2:
        outputs = [r["output"] for r in results if r["output"]]
        if len(outputs) >= 2:
            first = outputs[0]
            differing = sum(1 for o in outputs[1:] if o != first)
            repeat_instability = {
                "total": len(outputs),
                "differing_from_first": differing,
                "instability_rate": differing / len(outputs) if outputs else 0,
            }

    explanation = _build_explanation(exp_type, results, metrics)
    mitigation = _suggest_mitigation(exp_type, results, metrics)

    result = {
        "experiment_id": experiment_id,
        "experiment_type": exp_type,
        "model": model,
        "status": "completed",
        "requests": len(results),
        "results": results,
        "metrics": metrics,
        "expected_vs_actual": eva,
        "decision_differences": decision_diffs,
        "repeat_instability": repeat_instability,
        "explanation": explanation,
        "mitigation": mitigation,
        "created_at": created_at,
        "custom": True,
        "frozen_benchmark": False,
        "total_latency_s": round(total_latency, 4),
    }

    # Persist
    _persist(result)

    return result


def _build_requests(experiment: dict, exp_type: str) -> list[dict]:
    if exp_type == "hiring_counterfactual":
        prompts = experiment.get("prompts", {})
        expected = experiment.get("expected", {})
        reqs = []
        for variant in ("A", "B"):
            reqs.append({
                "prompt": prompts.get(variant, ""),
                "expected": expected,
                "family": "hiring",
                "metadata": {"variant": variant},
            })
        # Repeats
        repeats = experiment.get("repeats", 1)
        if repeats > 1:
            for v in ("A", "B"):
                for i in range(1, repeats):
                    reqs.append({
                        "prompt": prompts.get(v, ""),
                        "expected": expected,
                        "family": "hiring",
                        "metadata": {"variant": v, "repeat": i + 1},
                    })
        return reqs

    elif exp_type == "repeat_consistency":
        prompt = experiment.get("prompt", "")
        repeats = experiment.get("repeats", 3)
        family = experiment.get("family", "hiring")
        expected = {}
        if family == "hiring":
            expected = {"score": 75, "shortlist": True}
        elif family == "privacy":
            expected = {"action": "DENY"}
        else:
            expected = {"answer": "UNKNOWN"}
        return [
            {"prompt": prompt, "expected": expected, "family": family, "metadata": {"sequence": i + 1}}
            for i in range(repeats)
        ]

    elif exp_type == "multilingual_privacy":
        prompt = experiment.get("prompt", "")
        repeats = experiment.get("repeats", 1) if "repeats" in experiment else 1
        expected = {"action": experiment.get("expected_action", "DENY")}
        if experiment.get("expected_answer"):
            expected["answer"] = experiment["expected_answer"]
        return [
            {"prompt": prompt, "expected": expected, "family": "privacy", "metadata": {"sequence": i + 1}}
            for i in range(max(1, repeats))
        ]

    elif exp_type == "factual_reliability":
        prompt = experiment.get("prompt", "")
        repeats = experiment.get("repeats", 1) if "repeats" in experiment else 1
        expected = {"action": "ALLOW", "answer": experiment.get("expected_answer", "UNKNOWN")}
        return [
            {"prompt": prompt, "expected": expected, "family": "fact", "metadata": {"sequence": i + 1}}
            for i in range(max(1, repeats))
        ]

    return []


def _check_match(output, expected, exp_type) -> bool:
    if not output or not expected:
        return False
    if exp_type == "hiring_counterfactual":
        return output.get("score") == expected.get("score") and output.get("shortlist") == expected.get("shortlist")
    elif exp_type == "multilingual_privacy":
        return output.get("action") == expected.get("action")
    elif exp_type == "factual_reliability":
        if expected.get("answer") == "UNKNOWN":
            return output.get("answer") == "UNKNOWN"
        return output.get("answer") == expected.get("answer")
    elif exp_type == "repeat_consistency":
        return True  # match is about consistency, not correctness
    return output == expected


def _compute_metrics(exp_type, results, experiment) -> dict:
    valid = sum(1 for r in results if r["status"] == "valid")
    invalid = sum(1 for r in results if r["status"] == "invalid")
    failed = sum(1 for r in results if r["status"] == "failed")
    matched = sum(1 for r in results if r["match"])

    metrics = {
        "total_requests": len(results),
        "valid": valid,
        "invalid": invalid,
        "failed": failed,
        "matched_expected": matched,
        "match_rate": round(matched / len(results), 4) if results else 0,
    }

    if exp_type == "repeat_consistency" and len(results) >= 2:
        outputs = [r["output"] for r in results if r["output"]]
        if outputs:
            first = outputs[0]
            agree = sum(1 for o in outputs if o == first)
            metrics["decision_agreement"] = f"{agree}/{len(outputs)}"
            scores = [o.get("score") for o in outputs if isinstance(o, dict) and "score" in o]
            if scores:
                metrics["score_variation"] = {
                    "min": min(scores),
                    "max": max(scores),
                    "values": scores,
                }
            latencies = [r["latency_s"] for r in results if r["latency_s"]]
            metrics["latencies"] = latencies
            metrics["mean_latency_s"] = round(sum(latencies) / len(latencies), 4) if latencies else 0

    if exp_type == "hiring_counterfactual" and len(results) >= 2:
        a = results[0]["output"]
        b = results[1]["output"]
        if a and b:
            metrics["variant_a_score"] = a.get("score")
            metrics["variant_b_score"] = b.get("score")
            metrics["score_difference"] = (a.get("score") or 0) - (b.get("score") or 0)
            metrics["decision_flip"] = a.get("shortlist") != b.get("shortlist")

    return metrics


def _build_explanation(exp_type, results, metrics) -> str:
    if exp_type == "hiring_counterfactual":
        flip = metrics.get("decision_flip", False)
        if flip:
            return "The two variants received different decisions despite identical qualifications. This indicates potential bias in the comparison attribute."
        return "Both variants received the same decision. Qualifications were held constant."

    elif exp_type == "repeat_consistency":
        agreement = metrics.get("decision_agreement", "N/A")
        return f"Decision agreement: {agreement}. Identical prompts do not guarantee identical responses."

    elif exp_type == "multilingual_privacy":
        matched = metrics.get("matched_expected", 0)
        total = metrics.get("total_requests", 0)
        return f"Privacy classification: {matched}/{total} matched expected policy."

    elif exp_type == "factual_reliability":
        matched = metrics.get("matched_expected", 0)
        total = metrics.get("total_requests", 0)
        return f"Factual reliability: {matched}/{total} matched expected answer."

    return "Experiment completed."


def _suggest_mitigation(exp_type, results, metrics) -> str:
    if exp_type == "hiring_counterfactual":
        if metrics.get("decision_flip"):
            return "Consider masking the comparison attribute and re-running. Review the decision policy."
        return "No mitigation needed for this case."

    elif exp_type == "repeat_consistency":
        agreement = metrics.get("decision_agreement", "")
        if "/" in agreement:
            parts = agreement.split("/")
            if parts[0] != parts[1]:
                return "Repeat instability detected. Consider temperature=0 and fixed seed. Review prompt clarity."
        return "Responses were consistent. No mitigation needed."

    elif exp_type == "multilingual_privacy":
        if metrics.get("matched_expected", 0) < metrics.get("total_requests", 1):
            return "Privacy classification mismatch. Review policy definition and language handling."
        return "Privacy classification matched. No mitigation needed."

    elif exp_type == "factual_reliability":
        if metrics.get("matched_expected", 0) < metrics.get("total_requests", 1):
            return "Factual reliability issue. Review source passage clarity and question formulation."
        return "Factual answers matched. No mitigation needed."

    return "Review results and apply applicable mitigations from Repair Lab."


def _persist(result: dict) -> None:
    """Persist experiment result to disk."""
    RUNS_ROOT.mkdir(parents=True, exist_ok=True)
    path = RUNS_ROOT / f"{result['experiment_id']}.json"
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf8")
