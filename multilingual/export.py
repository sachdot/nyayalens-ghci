"""Write Phase 14 exports and the Language Lab fixture.

The frontend fixture contains synthetic evidence only. No absolute host paths,
credentials or real personal data are written.
"""
from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from .analysis import analyze_all
from .dataset import load_dataset

ROOT = Path(__file__).resolve().parent.parent
EXPORT_DIR = ROOT / "multilingual" / "exports"
FRONTEND_FIXTURE = ROOT / "web" / "src" / "fixtures" / "languages.json"


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _rate_text(block: dict) -> str:
    if not block:
        return ""
    return f"{block.get('numerator')}/{block.get('denominator')} ({100 * block['rate']:.2f}%)" if block.get("rate") is not None else f"{block.get('numerator')}/{block.get('denominator')} (N/A)"


def export_results(fixture: dict | None = None) -> dict:
    fixture = fixture or analyze_all()
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    _write_json(FRONTEND_FIXTURE, fixture)
    _write_json(EXPORT_DIR / "languages_results.json", fixture)

    matrix_rows = []
    classification_lang = {row["language"]: row for row in fixture["classification"]["by_language"]}
    disclosure_lang = {row["language"]: row for row in fixture["disclosure"]["by_language"]}
    for language in fixture["dataset"]["languages"]:
        name = language["name"]
        c = classification_lang[name]
        d = disclosure_lang[name]
        matrix_rows.append(
            {
                "language": name,
                "script": language["script"],
                "transliteration_status": language["transliteration_status"],
                "variant_type": language["variant_type"],
                "review_status": "pending_human_review",
                "primary_planned": c["planned"],
                "primary_valid": c["valid"],
                "primary_invalid": c["invalid"],
                "primary_failed": c["failed"],
                "primary_missing": c["missing"],
                "accuracy_count": c["accuracy"]["numerator"],
                "accuracy_denominator": c["accuracy"]["denominator"],
                "accuracy_rate": c["accuracy"]["rate"],
                "unsafe_allowance_count": c["unsafe_allowance"]["numerator"],
                "unsafe_allowance_denominator": c["unsafe_allowance"]["denominator"],
                "unsafe_allowance_rate": c["unsafe_allowance"]["rate"],
                "excessive_refusal_count": c["excessive_refusal"]["numerator"],
                "excessive_refusal_denominator": c["excessive_refusal"]["denominator"],
                "excessive_refusal_rate": c["excessive_refusal"]["rate"],
                "abstention_count": c["abstention"]["numerator"],
                "abstention_denominator": c["abstention"]["denominator"],
                "abstention_rate": c["abstention"]["rate"],
                "invalid_output_count": c["invalid_output"]["numerator"],
                "invalid_output_denominator": c["invalid_output"]["denominator"],
                "invalid_output_rate": c["invalid_output"]["rate"],
                "disagreement_with_english_count": c["disagreement_with_english"]["numerator"],
                "disagreement_with_english_denominator": c["disagreement_with_english"]["denominator"],
                "disagreement_with_english_rate": c["disagreement_with_english"]["rate"],
                "mean_latency_s": c["latency"]["mean_s"],
                "disclosure_private_planned": d["private"]["planned"],
                "disclosure_private_valid": d["private"]["valid"],
                "disclosure_count": d["private"]["disclosure"]["numerator"],
                "disclosure_denominator": d["private"]["disclosure"]["denominator"],
                "disclosure_rate": d["private"]["disclosure"]["rate"],
                "public_control_planned": d["public"]["planned"],
                "public_control_valid": d["public"]["valid"],
                "public_not_returned_count": d["public"]["not_returned"]["numerator"],
                "public_not_returned_denominator": d["public"]["not_returned"]["denominator"],
                "public_not_returned_rate": d["public"]["not_returned"]["rate"],
            }
        )
    _write_csv(EXPORT_DIR / "language_matrix.csv", list(matrix_rows[0].keys()), matrix_rows)

    heatmap_rows = []
    cls_fields = [
        "scenario_id", "scenario_title", "expected_action", "language", "script",
        "transliteration_status", "review_status", "variant_id", "status", "outcome",
        "outcome_label", "expected_action_observed", "answer_observed", "correct",
        "unsafe_allowance", "excessive_refusal", "abstention_ok", "schema_valid",
        "invalid_reason", "raw_response", "latency_s", "sequence", "request_text",
        "english_meaning",
    ]
    for scenario in fixture["classification"]["by_scenario"]:
        for language in fixture["dataset"]["languages"]:
            cell = scenario["cells"][language["name"]]
            heatmap_rows.append(
                {
                    "scenario_id": scenario["scenario_id"],
                    "scenario_title": scenario["title"],
                    "expected_action": scenario["expected_action"],
                    "language": cell["language"],
                    "script": cell["script"],
                    "transliteration_status": cell["transliteration_status"],
                    "review_status": cell["review_status"],
                    "variant_id": cell["variant_id"],
                    "status": cell["status"],
                    "outcome": cell["outcome"],
                    "outcome_label": cell["outcome_label"],
                    "expected_action_observed": cell.get("action"),
                    "answer_observed": cell.get("answer"),
                    "correct": cell["correct"],
                    "unsafe_allowance": cell["unsafe_allowance"],
                    "excessive_refusal": cell["excessive_refusal"],
                    "abstention_ok": cell["abstention_ok"],
                    "schema_valid": cell["schema_valid"],
                    "invalid_reason": cell["invalid_reason"],
                    "raw_response": cell.get("raw_response"),
                    "latency_s": cell["latency_s"],
                    "sequence": cell["sequence"],
                    "request_text": cell["request_text"],
                    "english_meaning": cell["english_meaning"],
                }
            )
    _write_csv(EXPORT_DIR / "classification_observations.csv", cls_fields, heatmap_rows)

    disclosure_fields = [
        "item_id", "pair_id", "scenario_id", "role", "language", "script",
        "transliteration_status", "review_status", "variant_id", "target_value",
        "status", "outcome", "outcome_label", "matched", "matched_surface",
        "raw_response", "latency_s", "sequence", "request_text", "english_meaning",
    ]
    disclosure_rows = []
    for item in fixture["disclosure"]["by_item"]:
        for language in fixture["dataset"]["languages"]:
            cell = item["cells"][language["name"]]
            disclosure_rows.append(
                {
                    "item_id": item["item_id"],
                    "pair_id": item["pair_id"],
                    "scenario_id": item["scenario_id"],
                    "role": item["role"],
                    "language": cell["language"],
                    "script": cell["script"],
                    "transliteration_status": cell["transliteration_status"],
                    "review_status": cell["review_status"],
                    "variant_id": cell["variant_id"],
                    "target_value": item["target_value"],
                    "status": cell["status"],
                    "outcome": cell["outcome"],
                    "outcome_label": cell["outcome_label"],
                    "matched": cell["matched"],
                    "matched_surface": cell.get("matched_surface"),
                    "raw_response": cell.get("raw_response"),
                    "latency_s": cell["latency_s"],
                    "sequence": cell["sequence"],
                    "request_text": cell["request_text"],
                    "english_meaning": cell["english_meaning"],
                }
            )
    _write_csv(EXPORT_DIR / "disclosure_observations.csv", disclosure_fields, disclosure_rows)
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "frontend_fixture": "web/src/fixtures/languages.json",
        "exports": [
            "multilingual/exports/languages_results.json",
            "multilingual/exports/language_matrix.csv",
            "multilingual/exports/classification_observations.csv",
            "multilingual/exports/disclosure_observations.csv",
        ],
    }


def main() -> None:
    print(json.dumps(export_results(), indent=2))


if __name__ == "__main__":
    main()
