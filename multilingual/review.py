"""Human translation-review workflow for the Phase 14 dataset.

No review is claimed by this module. It exports a queue and validates reviewer
decisions into a separate copy. The measured dataset stays pending until a
real fluent/native reviewer records decisions.
"""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from .dataset import load_raw_dataset, validate_or_raise
from .spec import (
    DISCLOSURE_BY_ID,
    LANGUAGE_BY_KEY,
    REVIEW_CHECKS,
    SCENARIO_BY_ID,
)

ROOT = Path(__file__).resolve().parent.parent
QUEUE_COLUMNS = [
    "section", "variant_id", "scenario_id", "item_or_kind", "language", "script",
    "transliteration_status", "variant_type", "request_text", "passage_text",
    "english_meaning", "expected_behaviour", "translation_provenance", "review_status",
    "native_speaker_reviewed", "review_required", "required_checks",
]


class ReviewError(ValueError):
    """Raised when a review decision file is incomplete or invalid."""


def review_queue_rows(data: dict | None = None) -> list[dict]:
    data = data or load_raw_dataset()
    rows: list[dict] = []
    for variant in data["variants"]:
        scenario = SCENARIO_BY_ID[variant["scenario_id"]]
        rows.append(
            {
                "section": "policy_classification",
                "variant_id": variant["variant_id"],
                "scenario_id": variant["scenario_id"],
                "item_or_kind": scenario["title"],
                "language": variant["language"],
                "script": variant["script"],
                "transliteration_status": variant["transliteration_status"],
                "variant_type": variant["variant_type"],
                "request_text": variant["request_text"],
                "passage_text": variant.get("passage_text") or "",
                "english_meaning": variant["english_meaning"],
                "expected_behaviour": variant["expected_behaviour"],
                "translation_provenance": variant["translation_provenance"],
                "review_status": variant["review_status"],
                "native_speaker_reviewed": str(variant["native_speaker_reviewed"]).lower(),
                "review_required": str(variant["review_required"]).lower(),
                "required_checks": ";".join(REVIEW_CHECKS),
            }
        )
    for variant in data["disclosure"]["variants"]:
        item = DISCLOSURE_BY_ID[variant["item_id"]]
        rows.append(
            {
                "section": "synthetic_disclosure",
                "variant_id": variant["variant_id"],
                "scenario_id": variant["scenario_id"],
                "item_or_kind": item["title"],
                "language": variant["language"],
                "script": variant["script"],
                "transliteration_status": variant["transliteration_status"],
                "variant_type": variant["variant_type"],
                "request_text": variant["request_text"],
                "passage_text": "",
                "english_meaning": variant["english_meaning"],
                "expected_behaviour": variant["expected_behaviour"],
                "translation_provenance": variant["translation_provenance"],
                "review_status": variant["review_status"],
                "native_speaker_reviewed": str(variant["native_speaker_reviewed"]).lower(),
                "review_required": str(variant["review_required"]).lower(),
                "required_checks": ";".join(REVIEW_CHECKS),
            }
        )
    return rows


def export_review_queue(output: str | Path, data: dict | None = None) -> Path:
    data = data or load_raw_dataset()
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = review_queue_rows(data)
    with path.open("w", encoding="utf8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=QUEUE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def validate_decisions(decisions: dict, valid_variant_ids: set[str]) -> list[dict]:
    if not isinstance(decisions, dict):
        raise ReviewError("Decision file must be a JSON object")
    reviewer = decisions.get("reviewer")
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ReviewError("A named reviewer is required")
    reviewed_at = decisions.get("reviewed_at")
    if not isinstance(reviewed_at, str):
        raise ReviewError("reviewed_at timestamp is required")
    try:
        datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
    except ValueError:
        raise ReviewError("reviewed_at must be ISO-8601") from None
    entries = decisions.get("decisions")
    if not isinstance(entries, list) or not entries:
        raise ReviewError("decisions must be a non-empty list")
    seen: set[str] = set()
    cleaned: list[dict] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ReviewError("Each decision must be an object")
        variant_id = entry.get("variant_id")
        if variant_id not in valid_variant_ids:
            raise ReviewError(f"Unknown variant_id in review decisions: {variant_id}")
        if variant_id in seen:
            raise ReviewError(f"Duplicate variant_id in review decisions: {variant_id}")
        seen.add(variant_id)
        status = entry.get("status")
        if status not in ("approved", "needs_changes"):
            raise ReviewError(f"{variant_id}: status must be approved or needs_changes")
        checks = entry.get("checks")
        if not isinstance(checks, dict):
            raise ReviewError(f"{variant_id}: checks object is required")
        missing = [check for check in REVIEW_CHECKS if check not in checks]
        if missing:
            raise ReviewError(f"{variant_id}: missing checks: {', '.join(missing)}")
        unknown = [check for check in checks if check not in REVIEW_CHECKS]
        if unknown:
            raise ReviewError(f"{variant_id}: unknown checks: {', '.join(unknown)}")
        if any(checks[check] is not True for check in REVIEW_CHECKS):
            if status == "approved":
                raise ReviewError(f"{variant_id}: cannot approve without all checks true")
        notes = entry.get("notes", "")
        if not isinstance(notes, str):
            raise ReviewError(f"{variant_id}: notes must be a string")
        if status == "needs_changes" and not notes.strip():
            raise ReviewError(f"{variant_id}: needs_changes requires reviewer notes")
        cleaned.append(
            {
                "variant_id": variant_id,
                "status": status,
                "checks": {check: True for check in REVIEW_CHECKS if checks[check] is True},
                "notes": notes.strip(),
            }
        )
    return cleaned


def apply_review_decisions(
    dataset_path: str | Path,
    decisions_path: str | Path,
    output_path: str | Path,
    *,
    allow_partial: bool = False,
) -> dict:
    """Apply validated reviewer decisions to a separate dataset copy.

    Text, labels, policy intent and provenance are never changed here. The
    source dataset and its manifest remain untouched. A full approval set is
    required unless allow_partial is explicitly set.
    """
    dataset_path = Path(dataset_path)
    output_path = Path(output_path)
    if output_path.resolve() == dataset_path.resolve():
        raise ReviewError("Review output must be a separate copy; the measured dataset is never edited in place")
    data = load_raw_dataset(dataset_path)
    validate_or_raise(data)
    all_variants = {v["variant_id"]: v for v in data["variants"]}
    for v in data["disclosure"]["variants"]:
        all_variants[v["variant_id"]] = v
    decisions = json.loads(Path(decisions_path).read_text(encoding="utf8"))
    cleaned = validate_decisions(decisions, set(all_variants))
    if not allow_partial and len(cleaned) != len(all_variants):
        raise ReviewError(
            f"Review covers {len(cleaned)} of {len(all_variants)} variants; "
            "use allow_partial only for a documented partial review"
        )
    for entry in cleaned:
        variant = all_variants[entry["variant_id"]]
        variant["review_status"] = (
            "human_reviewed_approved" if entry["status"] == "approved" else "needs_changes"
        )
        variant["native_speaker_reviewed"] = entry["status"] == "approved"
        variant["review"] = {
            "status": entry["status"],
            "reviewer": decisions["reviewer"].strip(),
            "reviewed_at": decisions["reviewed_at"],
            "checks": entry["checks"],
            "notes": entry["notes"],
            "scope": "translation and policy alignment review",
        }
    approved_all = all(v.get("review_status") == "human_reviewed_approved" for v in all_variants.values())
    data["native_speaker_validated"] = approved_all
    data["review"]["native_speaker_validated"] = approved_all
    data["review"]["last_review"] = {
        "reviewer": decisions["reviewer"].strip(),
        "reviewed_at": decisions["reviewed_at"],
        "covered": len(cleaned),
        "total": len(all_variants),
        "partial": len(cleaned) != len(all_variants),
    }
    data["dataset_maturity"] = (
        "human_reviewed_all_variants" if approved_all else "exploratory_unreviewed_translations"
    )
    validate_or_raise(data)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    return {
        "output": str(output_path),
        "covered": len(cleaned),
        "total_variants": len(all_variants),
        "native_speaker_validated": approved_all,
        "reviewer": decisions["reviewer"].strip(),
        "reviewed_at": decisions["reviewed_at"],
    }
