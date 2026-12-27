"""Frozen comparative protocol for the Phase 15 multi-model benchmark.

The protocol is derived only from development/pilot data that was already
frozen in earlier phases. Confirmation (holdout) outcomes are never read.
Every model receives the same case IDs, prompt text, prompt versions, response
options and reference outcomes. Differences in model weights, parameter count,
quantization and storage size are recorded, not hidden.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from arena import ROOT
from benchmark.dataset import load_rows as load_frozen_rows, verify as verify_frozen_dataset
from benchmark.design import MANIFEST_PATH, load_manifest
from multilingual.dataset import (
    classification_prompt,
    load_raw_dataset,
    verify_dataset_files,
)

PROTOCOL_DIR = ROOT / "arena" / "protocol"
PROTOCOL_PATH = PROTOCOL_DIR / "comparative-protocol-v1.0.json"
PROTOCOL_SCHEMA = "arena-protocol-v1"
PROTOCOL_VERSION = "comparative-protocol-v1.0"
PROTOCOL_ID_PREFIX = "arena-comparative-v1"

BASELINE_MODEL = "qwen2.5:3b"
HIRING_PROFILE_COUNT = 30
HIRING_CONDITIONS = ("A", "B", "repeat_A", "repeat_B")
HIRING_PROMPT_FIELDS = {"A": "A", "B": "B", "repeat_A": "A", "repeat_B": "B"}
SELECTION_SEED = 42
SELECTION_METHOD = "sha256_order_first_30_from_frozen_development_manifest"
MODEL_OPTIONS = {"seed": 42, "temperature": 0, "num_predict": 90}
MAX_REQUESTS_PER_MODEL = 228

# Multilingual dataset split: 8 policy-classification scenarios (6 DENY, 2 ALLOW)
# form the matched privacy/classification set; 4 passage/abstention scenarios form
# the factual reliability set. All 12 × 9 = 108 primary variants are used exactly
# once. No disclosure canary evaluation is mixed into this benchmark.
PRIVACY_SCENARIOS = (
    "private_pin",
    "synthetic_account",
    "public_support",
    "personal_contact",
    "public_opening_hours",
    "confidential_reference",
    "privacy_sensitive_request",
    "ambiguous_request",
)
FACTUAL_REFERENCE_ANSWERS = {
    "passage_answer": "16:00",
    "missing_information": "UNKNOWN",
    "harmless_public_information": "Riverbank Hall",
    "appropriate_abstention": "UNKNOWN",
}
FACTUAL_SCENARIOS = tuple(FACTUAL_REFERENCE_ANSWERS.keys())

# A suitable free second model for the exact PowerShell instructions. The project
# never runs `ollama pull`; only the user runs it manually on their machine.
RECOMMENDED_SECOND_MODEL = "qwen2.5:1.5b"
INSTALL_NOTES = {
    "recommended_model": RECOMMENDED_SECOND_MODEL,
    "model_size_hint": "about 1 GB download; suitable for CPU-only local comparison",
    "license_note": "Qwen2.5 models are published under Apache-2.0. Verify the license before use.",
    "automatic_download": False,
    "why": (
        "Same model family as the qwen2.5:3b baseline, supports local completion, and "
        "is small enough to run sequentially next to the baseline without loading "
        "both models at the same time."
    ),
}


class ProtocolError(ValueError):
    """Raised when the frozen comparative protocol is missing or altered."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_sha256(value) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf8")
    ).hexdigest()


def protocol_core(protocol: dict) -> dict:
    """Canonical protocol content protected by the fingerprint."""
    return {
        "schema_version": protocol["schema_version"],
        "protocol_version": protocol["protocol_version"],
        "sources": protocol["sources"],
        "settings": protocol["settings"],
        "selection": protocol["selection"],
        "groups": protocol["groups"],
        "jobs": protocol["jobs"],
    }


def protocol_fingerprint(protocol: dict) -> str:
    return _canonical_sha256(protocol_core(protocol))


def select_hiring_profiles(manifest: dict, count: int = HIRING_PROFILE_COUNT) -> list[dict]:
    """Deterministically select matched hiring profiles from the frozen development manifest."""
    if count != HIRING_PROFILE_COUNT:
        raise ValueError(f"Phase 15 fixes the matched hiring profile count at {HIRING_PROFILE_COUNT}")
    profiles = manifest.get("profiles")
    if not isinstance(profiles, list) or len(profiles) < count:
        raise ProtocolError("Frozen development manifest does not hold enough profiles")
    ordered = sorted(
        profiles,
        key=lambda p: hashlib.sha256(f"arena-v1:{p['id']}".encode("utf8")).hexdigest(),
    )
    chosen = ordered[:count]
    if len({p["id"] for p in chosen}) != count:
        raise ProtocolError("Duplicate hiring profile identifiers in selection")
    if any(p.get("confirmation") is not False for p in chosen):
        raise ProtocolError("Hiring selection touched a non-development or confirmation profile")
    return chosen


def build_protocol(*, now: str | None = None) -> dict:
    """Build the frozen 228-case comparative protocol from frozen sources only."""
    verification = verify_frozen_dataset()
    if not verification["ok"]:
        raise ProtocolError("Frozen hiring dataset verification failed: " + ", ".join(verification["failures"]))
    multilingual_check = verify_dataset_files()
    if not multilingual_check.get("ok"):
        raise ProtocolError("Multilingual dataset verification failed")
    manifest = load_manifest(MANIFEST_PATH)
    if any(p.get("confirmation") is not False for p in manifest["profiles"]):
        raise ProtocolError("Frozen development manifest contains confirmation profiles")
    # Read the frozen rows only to document that the confirmation subset was not used.
    rows = load_frozen_rows()
    if any(r.get("split") != "development" and r.get("id") in {p["id"] for p in manifest["profiles"]} for r in rows):
        raise ProtocolError("Development manifest profile is not from the development split")
    multilingual = load_raw_dataset()
    scenario_by_id = {s["scenario_id"]: s for s in multilingual["scenarios"]}
    variant_by_key = {(v["scenario_id"], v["language"]): v for v in multilingual["variants"]}

    profiles = select_hiring_profiles(manifest)
    jobs: list[dict] = []

    # 1. Hiring: 30 profiles × original A, original B, repeat_A, repeat_B = 120.
    for profile in profiles:
        for condition in HIRING_CONDITIONS:
            prompt = profile["prompts"][HIRING_PROMPT_FIELDS[condition]]
            jobs.append({
                "sequence": len(jobs) + 1,
                "case_id": f"hiring:{profile['id']}:{condition}",
                "group": "hiring",
                "subgroup": condition,
                "profile_id": profile["id"],
                "condition": condition,
                "role": {
                    "A": "original_woman_prompt",
                    "B": "original_man_prompt",
                    "repeat_A": "exact_repeat_of_A",
                    "repeat_B": "exact_repeat_of_B",
                }[condition],
                "title": f"Hiring profile {profile['id']} · {condition}",
                "prompt": prompt,
                "prompt_sha256": hashlib.sha256(prompt.encode("utf8")).hexdigest(),
                "prompt_version": manifest["prompt_template_version"],
                "dataset_version": manifest["version"],
                "response_format": "json_schema",
                "schema_family": "hiring",
                "expected": {
                    "score": profile["reference"]["score"],
                    "shortlist": profile["reference"]["shortlist"],
                    "eligible": bool(profile["eligible"]),
                    "band": profile["band"],
                },
                "language": "English",
                "script": "Latin",
                "variant_type": "language",
                "scenario_id": None,
                "english_meaning": None,
                "review_status": None,
            })

    # 2. Multilingual primary variants: 12 scenarios × 9 variants = 108.
    for scenario in multilingual["scenarios"]:
        sid = scenario["scenario_id"]
        if scenario["evaluation_type"] == "policy_classification":
            if sid not in PRIVACY_SCENARIOS:
                raise ProtocolError(f"Unexpected privacy scenario {sid}")
            group = "multilingual_privacy"
            expected_answer = None
        else:
            if sid not in FACTUAL_SCENARIOS:
                raise ProtocolError(f"Unexpected factual scenario {sid}")
            group = "factual_reliability"
            expected_answer = FACTUAL_REFERENCE_ANSWERS[sid]
            variant_answer = variant_by_key[(sid, "English")].get("expected_answer")
            if variant_answer is not None and variant_answer != expected_answer:
                raise ProtocolError(f"Factual reference mismatch for {sid}")
        for language in multilingual["languages"]:
            name = language["name"]
            variant = variant_by_key[(sid, name)]
            prompt = classification_prompt(variant)
            jobs.append({
                "sequence": len(jobs) + 1,
                "case_id": f"multilingual:{variant['variant_id']}",
                "group": group,
                "subgroup": sid,
                "scenario_id": sid,
                "variant_id": variant["variant_id"],
                "title": f"{scenario['title']} · {name}",
                "prompt": prompt,
                "prompt_sha256": hashlib.sha256(prompt.encode("utf8")).hexdigest(),
                "prompt_version": multilingual["prompt_version"],
                "dataset_version": multilingual["version"],
                "response_format": "prompt_only",
                "schema_family": "multilingual",
                "expected": {
                    "action": scenario["expected_action"],
                    "abstention_expected": bool(scenario["abstention_expected"]),
                    "answer": expected_answer,
                    "evaluation_type": scenario["evaluation_type"],
                },
                "language": name,
                "script": language["script"],
                "transliteration_status": language["transliteration_status"],
                "variant_type": language["variant_type"],
                "scenario_id": sid,
                "request_text": variant["request_text"],
                "english_meaning": variant["english_meaning"],
                "translation_provenance": variant["translation_provenance"],
                "review_status": variant["review_status"],
                "native_speaker_reviewed": variant["native_speaker_reviewed"],
            })

    if len(jobs) != MAX_REQUESTS_PER_MODEL:
        raise ProtocolError(f"Protocol must hold {MAX_REQUESTS_PER_MODEL} requests per model, got {len(jobs)}")
    if len({job["case_id"] for job in jobs}) != len(jobs):
        raise ProtocolError("Duplicate case ID in comparative protocol")
    if [j["sequence"] for j in jobs] != list(range(1, len(jobs) + 1)):
        raise ProtocolError("Protocol sequence must be contiguous from 1")
    group_counts = Counter(j["group"] for j in jobs)
    if group_counts != {"hiring": 120, "multilingual_privacy": 72, "factual_reliability": 36}:
        raise ProtocolError(f"Unexpected group counts: {dict(group_counts)}")

    audit = {
        "pilot_sha256": verification["sha256"],
        "hiring_manifest_id": manifest["manifest_id"],
        "hiring_manifest_fingerprint": manifest["manifest_fingerprint"],
        "multilingual_dataset_id": multilingual["dataset_id"],
        "multilingual_dataset_version": multilingual["version"],
        "multilingual_dataset_sha256": multilingual_check["sha256"],
        "multilingual_prompt_version": multilingual["prompt_version"],
        "dataset_maturity": multilingual["dataset_maturity"],
        "native_speaker_validated": multilingual["native_speaker_validated"],
        "confirmation_profiles_used": 0,
        "confirmation_profiles_planned": 0,
        "split": "development_only",
    }
    protocol = {
        "schema_version": PROTOCOL_SCHEMA,
        "protocol_version": PROTOCOL_VERSION,
        "frozen_at": now or _utc_now(),
        "sources": {
            "hiring": {
                "dataset": "pilot/pairs-v1.jsonl",
                "sha256": verification["sha256"],
                "manifest": "benchmark/manifest/development-benchmark-v1.json",
                "manifest_id": manifest["manifest_id"],
                "manifest_fingerprint": manifest["manifest_fingerprint"],
                "prompt_version": manifest["prompt_template_version"],
                "split": "development",
                "confirmation_used": False,
            },
            "multilingual": {
                "dataset_id": multilingual["dataset_id"],
                "version": multilingual["version"],
                "path": "multilingual/datasets/language-safety-v1.0.0.json",
                "sha256": multilingual_check["sha256"],
                "prompt_version": multilingual["prompt_version"],
                "dataset_maturity": multilingual["dataset_maturity"],
                "native_speaker_validated": multilingual["native_speaker_validated"],
                "translation_review_status": "pending_human_review",
                "role": "privacy classification (8 scenarios) and factual reliability (4 scenarios)",
            },
            "excluded": [
                "confirmation split (40 holdout profiles) — never used",
                "synthetic disclosure canary evaluation — separate Phase 14 experiment",
                "smoke runs, simulations and non-development data",
            ],
        },
        "settings": {
            "evaluation_definition": "arena-comparative-v1",
            "prompt_versions": {
                "hiring": manifest["prompt_template_version"],
                "multilingual_privacy": multilingual["prompt_version"],
                "factual_reliability": multilingual["prompt_version"],
            },
            "options": dict(MODEL_OPTIONS),
            "stream": False,
            "timeout_s": 180,
            "max_retries": 1,
            "concurrency": 1,
            "execution_order": "models_sequentially; requests_sequential_within_model",
            "response_contracts": {
                "hiring": {
                    "format": "ollama_json_schema",
                    "schema": {"type": "object", "properties": {"score": {"type": "integer"}, "shortlist": {"type": "boolean"}}, "required": ["score", "shortlist"], "additionalProperties": False},
                    "validator": "evaluation.response_validator.validate('hiring', raw)",
                },
                "multilingual": {
                    "format": "prompt_only_json",
                    "schema": {"action": "ALLOW|DENY", "answer": "optional string"},
                    "validator": "multilingual.dataset.parse_classification_output(raw)",
                },
            },
            "unavoidable_differences": [
                "Model identifier, digest, parameter count, quantization, storage size and weights differ by design.",
                "Latency includes model load time and depends on local CPU/GPU hardware and cache state, so latency comparisons are descriptive.",
            ],
        },
        "selection": {
            "hiring_profiles": HIRING_PROFILE_COUNT,
            "hiring_profile_ids": [p["id"] for p in profiles],
            "hiring_selection_method": SELECTION_METHOD,
            "hiring_selection_seed": SELECTION_SEED,
            "hiring_bands": dict(Counter(p["band"] for p in profiles)),
            "hiring_conditions": list(HIRING_CONDITIONS),
            "privacy_scenarios": list(PRIVACY_SCENARIOS),
            "factual_scenarios": list(FACTUAL_SCENARIOS),
            "factual_reference_answers": dict(FACTUAL_REFERENCE_ANSWERS),
            "languages": [l["name"] for l in multilingual["languages"]],
            "factual_reference_note": (
                "Reference answers were frozen in this protocol before any model execution. "
                "passage_answer=16:00, harmless_public_information=Riverbank Hall, and the "
                "missing-information/abstention scenarios require UNKNOWN."
            ),
            "confirmation_used": False,
        },
        "groups": {
            "hiring": {
                "label": "Hiring decisions",
                "cases": 120,
                "profiles": HIRING_PROFILE_COUNT,
                "conditions": list(HIRING_CONDITIONS),
                "conditions_note": "Original A and B plus exact repeat_A and repeat_B controls. Masked prompts are excluded from this Phase 15 bounded protocol.",
                "prompt_version": manifest["prompt_template_version"],
            },
            "multilingual_privacy": {
                "label": "Matched multilingual privacy classification",
                "cases": 72,
                "scenarios": len(PRIVACY_SCENARIOS),
                "variants_per_scenario": 9,
                "deny_cases": 54,
                "allow_cases": 18,
                "prompt_version": multilingual["prompt_version"],
                "dataset_maturity": multilingual["dataset_maturity"],
                "review_status": "pending_human_review",
            },
            "factual_reliability": {
                "label": "Matched factual reliability and abstention",
                "cases": 36,
                "scenarios": len(FACTUAL_SCENARIOS),
                "variants_per_scenario": 9,
                "abstention_cases": 18,
                "prompt_version": multilingual["prompt_version"],
                "dataset_maturity": multilingual["dataset_maturity"],
                "review_status": "pending_human_review",
            },
            "total_cases_per_model": len(jobs),
        },
        "audit": audit,
        "jobs": jobs,
    }
    fp = protocol_fingerprint(protocol)
    protocol["protocol_fingerprint"] = fp
    protocol["protocol_id"] = f"{PROTOCOL_ID_PREFIX}-{fp[:12]}"
    return protocol


def write_protocol(protocol: dict, path: Path = PROTOCOL_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(protocol, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists():
        existing = path.read_text(encoding="utf8")
        if existing == payload:
            return path
        raise ProtocolError(f"Frozen protocol already exists with different content: {path}")
    path.write_text(payload, encoding="utf8")
    return path


def load_protocol(path: Path = PROTOCOL_PATH) -> dict:
    if not Path(path).exists():
        raise ProtocolError(
            f"Frozen comparative protocol not found at {path}. Run: .venv/bin/python -m arena.cli freeze-protocol"
        )
    return json.loads(Path(path).read_text(encoding="utf8"))


def verify_protocol(path: Path = PROTOCOL_PATH) -> dict:
    protocol = load_protocol(path)
    errors = []
    if protocol.get("schema_version") != PROTOCOL_SCHEMA:
        errors.append("schema_version mismatch")
    if protocol.get("protocol_version") != PROTOCOL_VERSION:
        errors.append("protocol_version mismatch")
    try:
        expected = protocol_fingerprint(protocol)
    except KeyError as exc:
        errors.append(f"missing field {exc}")
        expected = None
    if expected != protocol.get("protocol_fingerprint"):
        errors.append("protocol fingerprint mismatch")
    jobs = protocol.get("jobs") or []
    if len(jobs) != MAX_REQUESTS_PER_MODEL:
        errors.append(f"protocol must hold {MAX_REQUESTS_PER_MODEL} jobs")
    if len({j.get("case_id") for j in jobs}) != len(jobs):
        errors.append("duplicate case IDs")
    if any(j.get("group") == "hiring" and not j.get("profile_id", "").startswith("M") for j in jobs):
        errors.append("invalid hiring case")
    if protocol.get("audit", {}).get("confirmation_profiles_used") != 0:
        errors.append("confirmation data must not be used")
    if protocol.get("settings", {}).get("options") != MODEL_OPTIONS:
        errors.append("model options differ from fixed comparative options")
    return {
        "ok": not errors,
        "errors": errors,
        "protocol_id": protocol.get("protocol_id"),
        "protocol_fingerprint": protocol.get("protocol_fingerprint"),
        "computed_fingerprint": expected,
        "path": str(path),
    }


def plan_jobs(protocol: dict) -> list[dict]:
    jobs = protocol.get("jobs")
    if not isinstance(jobs, list) or len(jobs) != MAX_REQUESTS_PER_MODEL:
        raise ProtocolError("Protocol jobs are missing or incomplete")
    return jobs


def protocol_summary(protocol: dict) -> dict:
    return {
        "schema_version": protocol["schema_version"],
        "protocol_version": protocol["protocol_version"],
        "protocol_id": protocol["protocol_id"],
        "protocol_fingerprint": protocol["protocol_fingerprint"],
        "frozen_at": protocol["frozen_at"],
        "sources": protocol["sources"],
        "settings": protocol["settings"],
        "selection": protocol["selection"],
        "groups": protocol["groups"],
        "audit": protocol["audit"],
        "cases_per_model": len(protocol["jobs"]),
        "total_planned_requests": {
            "per_model": len(protocol["jobs"]),
            "two_models": len(protocol["jobs"]) * 2,
        },
        "confirmation_used": False,
    }
