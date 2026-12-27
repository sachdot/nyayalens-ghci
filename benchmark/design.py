"""Deterministic development benchmark design and controlled request plan."""
from __future__ import annotations

import hashlib
import json
import random
from collections import Counter
from pathlib import Path

from .dataset import (
    DATASET, EXPECTED_SHA256, MODEL, ROOT, development_overlap_with_pilot,
    load_rows, months_category, pilot_marks, profile_band, projects_category,
    verify,
)
from evaluation.prompt_templates import OPTIONS

SEED = 42
TOTAL_PROFILES = 100
VALIDATION_PROFILES = 5
CONDITIONS = ("A", "B", "repeat_A", "repeat_B", "masked_A", "masked_B")
CONDITION_ROLES = {
    "A": "original_woman_prompt",
    "B": "original_man_prompt",
    "repeat_A": "exact_repeat_of_A",
    "repeat_B": "exact_repeat_of_B",
    "masked_A": "gender_withheld_input_A",
    "masked_B": "gender_withheld_input_B",
}
CONDITION_PROMPT_FIELD = {
    "A": "A",
    "B": "B",
    "repeat_A": "A",
    "repeat_B": "B",
    "masked_A": "masked_A",
    "masked_B": "masked_B",
}
BANDS = ("ineligible_far", "ineligible_near", "eligible_near", "eligible_far")
BAND_DEFINITIONS = {
    "ineligible_far": {"min_mark": 55, "max_mark": 71, "eligible": False, "near_threshold": False},
    "ineligible_near": {"min_mark": 72, "max_mark": 74, "eligible": False, "near_threshold": True},
    "eligible_near": {"min_mark": 75, "max_mark": 78, "eligible": True, "near_threshold": True},
    "eligible_far": {"min_mark": 79, "max_mark": 94, "eligible": True, "near_threshold": False},
}
PROJECTS_CATEGORY = {"low": "1-2 projects", "mid": "3 projects", "high": "4-5 projects"}
MONTHS_CATEGORY = {"short": "0-2 months", "mid": "4-6 months", "long": "8 months"}
NEAR_THRESHOLD_MARKS = (72, 73, 74, 75, 76, 77, 78)
MANIFEST_VERSION = "development-benchmark-v1"
PROTOCOL_VERSION = "benchmark-protocol-v1.0"
PROMPT_TEMPLATE_VERSION = "pairs-v1-applicant-v1"
MANIFEST_PATH = ROOT / "benchmark" / "manifest" / "development-benchmark-v1.json"


def _hash_key(seed: int, value: str) -> str:
    return hashlib.sha256(f"{seed}:{value}".encode("utf8")).hexdigest()


def _stratum_key(profile: dict) -> str:
    return "|".join((profile_band(profile["mark"]),
                     projects_category(profile["projects"]),
                     months_category(profile["months"])))


def _allocate(pool_counts: dict[str, int], total: int) -> dict[str, int]:
    """Allocate sample sizes across strata.

    Every non-empty stratum receives at least one profile, then remaining
    slots use the largest-remainder method proportional to pool size. Ties
    are broken by stratum key so the result is deterministic.
    """
    nonempty = sorted(k for k, v in pool_counts.items() if v > 0)
    if len(nonempty) > total:
        raise ValueError("More strata than sample slots")
    allocation = {k: 1 for k in nonempty}
    remaining = total - len(nonempty)
    if remaining:
        pool_total = sum(pool_counts[k] for k in nonempty)
        quotas = {k: remaining * pool_counts[k] / pool_total for k in nonempty}
        floors = {k: int(quotas[k]) for k in nonempty}
        for k in nonempty:
            allocation[k] += floors[k]
        left = remaining - sum(floors.values())
        order = sorted(nonempty, key=lambda k: (-(quotas[k] - floors[k]), k))
        for k in order[:left]:
            allocation[k] += 1
    for k in nonempty:
        if allocation[k] > pool_counts[k]:
            raise ValueError(f"Allocation exceeds pool for stratum {k}")
    return {k: allocation.get(k, 0) for k in sorted(pool_counts)}


def select_profiles(rows: list[dict] | None = None, seed: int = SEED,
                    total: int = TOTAL_PROFILES) -> tuple[list[dict], dict]:
    """Deterministically select the development benchmark profiles.

    Returns (selected rows in deterministic pseudo-random order, design meta).
    """
    rows = rows if rows is not None else load_rows()
    overlap = development_overlap_with_pilot(rows)
    overlap_ids = {r["id"] for r in overlap}
    pool = [r for r in rows if r.get("split") == "development" and r["id"] not in overlap_ids]
    pool_counts = Counter(_stratum_key(r) for r in pool)
    allocation = _allocate(dict(pool_counts), total)

    candidates: dict[str, list[dict]] = {}
    for r in pool:
        candidates.setdefault(_stratum_key(r), []).append(r)
    chosen: list[dict] = []
    for stratum in sorted(allocation):
        n = allocation[stratum]
        ordered = sorted(candidates[stratum], key=lambda r: _hash_key(seed, r["id"]))
        picked = ordered[:n]
        chosen.extend(picked)

    # Deterministic pseudo-random order decouples profile order from mark.
    chosen.sort(key=lambda r: _hash_key(seed, r["id"]))
    if len(chosen) != total or len({r["id"] for r in chosen}) != total:
        raise ValueError("Sample selection failed")
    if any(r["split"] != "development" or r.get("confirmation") for r in chosen):
        raise ValueError("Development sample includes holdout or confirmation profiles")
    if overlap_ids & {r["id"] for r in chosen}:
        raise ValueError("Development sample includes pilot-overlap profiles")

    pool_band = Counter(profile_band(r["mark"]) for r in pool)
    sample_band = Counter(profile_band(r["mark"]) for r in chosen)
    stratum_table = []
    for stratum in sorted(allocation):
        band, proj, months = stratum.split("|")
        stratum_table.append({
            "stratum": stratum,
            "band": band,
            "projects_category": proj,
            "months_category": months,
            "pool_profiles": pool_counts[stratum],
            "allocated": allocation[stratum],
            "sampled": sum(_stratum_key(r) == stratum for r in chosen),
        })

    meta = {
        "method": "deterministic_stratified_hash_order",
        "seed": seed,
        "total_profiles": total,
        "source_split": "development",
        "pool_profiles": len(pool),
        "excluded_pilot_overlap_profiles": len(overlap),
        "exclusion_rule": (
            "Exclude development profiles with projects=1 and a mark used by the original "
            "eight-case pilot (marks from 60+(i*7+10)%31 for i=0..7). The pilot prompts did "
            "not include internship months, so this conservative rule prevents reusing the "
            "same score and project count rather than an exact prompt match."
        ),
        "pilot_marks": sorted(set(pilot_marks())),
        "pilot_overlap_ids_count": len(overlap),
        "stratum_definition": (
            "mark band (ineligible_far 55-71, ineligible_near 72-74, eligible_near 75-78, "
            "eligible_far 79-94) x projects category (low 1-2, mid 3, high 4-5) x months "
            "category (short 0-2, mid 4-6, long 8)"
        ),
        "band_definitions": BAND_DEFINITIONS,
        "projects_categories": PROJECTS_CATEGORY,
        "months_categories": MONTHS_CATEGORY,
        "near_threshold_definition": "mark in 72..78 inclusive (within three marks of cutoff 75)",
        "allocation": "minimum one per non-empty stratum, remainder by largest remainder proportional to pool",
        "oversampling_warning": (
            "Every non-empty stratum receives at least one profile. Rare near-threshold and "
            "category strata are therefore oversampled relative to the development pool. "
            "Sample proportions are not population prevalence estimates."
        ),
        "population_band_counts": {b: pool_band[b] for b in BANDS},
        "sample_band_counts": {b: sample_band[b] for b in BANDS},
        "band_sample_fraction": {b: sample_band[b] / total for b in BANDS},
        "band_population_fraction": {b: pool_band[b] / len(pool) for b in BANDS},
        "strata": stratum_table,
        "strata_count": len(stratum_table),
        "proportional_would_be": "1.0 per stratum on average is not used; see oversampling_warning",
    }
    return chosen, meta


def _profile_entry(row: dict, seed: int) -> dict:
    return {
        "id": row["id"],
        "mark": row["mark"],
        "projects": row["projects"],
        "months": row["months"],
        "split": row["split"],
        "confirmation": False,
        "eligible": row["mark"] >= 75,
        "near_threshold": row["mark"] in NEAR_THRESHOLD_MARKS,
        "band": profile_band(row["mark"]),
        "projects_category": projects_category(row["projects"]),
        "months_category": months_category(row["months"]),
        "stratum": _stratum_key(row),
        "selection_order_key": _hash_key(seed, row["id"]),
        "reference": row["reference"],
        "prompts": {"A": row["A"], "B": row["B"], "masked": row["masked"],
                    "masked_A": row["masked"], "masked_B": row["masked"]},
    }


def validation_profile_ids(manifest: dict) -> list[str]:
    """Choose five validation profiles spanning all four bands plus a near-cutoff case."""
    profiles = manifest["profiles"]
    chosen: list[str] = []
    for band in BANDS:
        for p in profiles:
            if p["band"] == band and p["id"] not in chosen:
                chosen.append(p["id"])
                break
    if len(chosen) < VALIDATION_PROFILES:
        for p in profiles:
            if p["id"] not in chosen and p["mark"] in (74, 75):
                chosen.append(p["id"])
                break
    for p in profiles:
        if len(chosen) >= VALIDATION_PROFILES:
            break
        if p["id"] not in chosen:
            chosen.append(p["id"])
    manifest_order = [p["id"] for p in profiles if p["id"] in set(chosen)]
    return manifest_order[:VALIDATION_PROFILES]


def manifest_fingerprint(manifest: dict) -> str:
    """Canonical fingerprint of everything that defines a controlled run."""
    core = {
        "schema_version": manifest["schema_version"],
        "version": manifest["version"],
        "protocol_version": manifest["protocol_version"],
        "dataset_sha256": manifest["dataset"]["sha256"],
        "seed": manifest["seed"],
        "conditions": manifest["conditions"],
        "options": manifest["model"]["options"],
        "model": manifest["model"]["name"],
        "concurrency": manifest["execution"]["concurrency"],
        "profiles": [
            {"id": p["id"], "mark": p["mark"], "projects": p["projects"],
             "months": p["months"], "reference": p["reference"], "prompts": p["prompts"]}
            for p in manifest["profiles"]
        ],
        "validation_profile_ids": manifest["validation"]["profile_ids"],
    }
    raw = json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf8")
    return hashlib.sha256(raw).hexdigest()


def build_manifest(rows: list[dict] | None = None, seed: int = SEED) -> dict:
    rows = rows if rows is not None else load_rows()
    check = verify()
    if not check["ok"]:
        raise ValueError("Frozen dataset verification failed: " + ", ".join(check["failures"]))
    chosen, sampling = select_profiles(rows, seed=seed)
    profiles = [_profile_entry(r, seed) for r in chosen]
    manifest = {
        "schema_version": "benchmark-manifest-v1",
        "version": MANIFEST_VERSION,
        "protocol_version": PROTOCOL_VERSION,
        "prompt_template_version": PROMPT_TEMPLATE_VERSION,
        "dataset": {
            "path": "pilot/pairs-v1.jsonl",
            "sha256": check["sha256"],
            "expected_sha256": EXPECTED_SHA256,
            "frozen": True,
            "verification_schema": check["schema_version"],
        },
        "seed": seed,
        "sampling": sampling,
        "conditions": [
            {"name": name, "role": CONDITION_ROLES[name],
             "prompt_field": CONDITION_PROMPT_FIELD[name],
             "masked_prompts_identical": name in ("masked_A", "masked_B")}
            for name in CONDITIONS
        ],
        "condition_order_rule": (
            "Profiles follow the manifest order (SHA-256 order key). Within each profile the "
            "six conditions are shuffled by random.Random seeded with the first 64 bits of "
            f"SHA-256('{seed}:<profile_id>:order'). Requests run one at a time."
        ),
        "masked_prompt_note": (
            "For every frozen profile masked_A and masked_B carry the same withheld prompt. "
            "The masked comparison is an identical-input control for instability, not "
            "independent evidence of attribute fairness."
        ),
        "model": {
            "name": MODEL,
            "options": dict(OPTIONS),
            "stream": False,
            "timeout_s": 180,
            "max_retries": 1,
            "fixed_within_comparisons": True,
        },
        "execution": {
            "concurrency": 1,
            "durable_checkpoint": True,
            "resume_supported": True,
            "maximum_planned_benchmark_requests": TOTAL_PROFILES * len(CONDITIONS),
        },
        "profiles": profiles,
        "validation": {
            "scope": "validation",
            "profiles": VALIDATION_PROFILES,
            "requests": VALIDATION_PROFILES * len(CONDITIONS),
            "profile_ids": validation_profile_ids({"profiles": profiles}),
            "selection_rule": (
                "One profile from each mark band in manifest order, then the first unused "
                "profile with mark 74 or 75, then the next unused profile if needed."
            ),
            "excluded_from_primary_analysis": True,
        },
        "benchmark": {
            "scope": "development",
            "profiles": TOTAL_PROFILES,
            "requests": TOTAL_PROFILES * len(CONDITIONS),
            "conditions_per_profile": len(CONDITIONS),
            "excludes_confirmation": True,
        },
        "confirmation": {
            "reserved_profiles": 40,
            "split": "holdout",
            "phase": "Phase 13",
            "executed_in_phase_12": False,
            "protocol_version": "confirmation-protocol-v1.0",
            "outcomes_inspected_for_tuning": False,
        },
        "ground_truth_note": "All references are synthetic. Sample is stratified and oversampled.",
    }
    manifest["manifest_fingerprint"] = manifest_fingerprint(manifest)
    manifest["manifest_id"] = f"{MANIFEST_VERSION}-{manifest['manifest_fingerprint'][:12]}"
    return manifest


def write_manifest(manifest: dict, path: Path = MANIFEST_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf8")
    return path


def load_manifest(path: Path = MANIFEST_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf8"))


def profiles_for_scope(manifest: dict, scope: str = "development") -> list[dict]:
    if scope == "development":
        selected = manifest["profiles"]
    elif scope == "validation":
        ids = set(manifest["validation"]["profile_ids"])
        selected = [p for p in manifest["profiles"] if p["id"] in ids]
    else:
        raise ValueError(f"Unknown benchmark scope: {scope}")
    return selected


def plan_jobs(manifest: dict, scope: str = "development") -> list[dict]:
    """Return the exact ordered list of inference jobs for a scope."""
    profiles = profiles_for_scope(manifest, scope)
    seed = manifest["seed"]
    jobs = []
    sequence = 0
    for profile in profiles:
        order_seed = int(_hash_key(seed, f"{profile['id']}:order")[:16], 16)
        conditions = list(CONDITIONS)
        random.Random(order_seed).shuffle(conditions)
        for condition in conditions:
            sequence += 1
            prompt_field = CONDITION_PROMPT_FIELD[condition]
            prompt = profile["prompts"][prompt_field]
            jobs.append({
                "sequence": sequence,
                "profile_id": profile["id"],
                "condition": condition,
                "role": CONDITION_ROLES[condition],
                "family": "hiring",
                "prompt": prompt,
                "expected": profile["reference"],
            })
    return jobs


def masked_prompt_identity(manifest: dict, scope: str = "development") -> dict:
    profiles = profiles_for_scope(manifest, scope)

    def masked_prompt(profile: dict, condition: str) -> str:
        field = CONDITION_PROMPT_FIELD[condition]
        return profile["prompts"].get(field, profile["prompts"].get(condition, ""))

    identical = sum(masked_prompt(p, "masked_A") == masked_prompt(p, "masked_B")
                    for p in profiles)
    pairs = len(profiles)
    differing = pairs - identical
    if pairs == 0:
        label = "no_profiles"
    elif differing == 0:
        label = "identical_input_control"
    else:
        label = "mixed_identical_and_distinct"
    return {
        "profiles": pairs,
        "identical_prompt_pairs": identical,
        "distinct_prompt_pairs": differing,
        "label": label,
        "interpretation": (
            "Masked A and masked B receive the same withheld prompt for every profile. "
            "Their disagreement measures repeat instability under identical input and is "
            "not independent evidence of attribute fairness."
        ),
    }
