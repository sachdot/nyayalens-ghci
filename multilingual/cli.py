"""Command-line interface for the Phase 14 multilingual AI safety lab."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import DATASET_FILE
from .analysis import (
    CLASSIFICATION_RUN_DIR,
    DISCLOSURE_RUN_DIR,
    analyze_all,
    load_historical,
)
from .dataset import (
    DATASET_PATH,
    DatasetError,
    file_sha256,
    load_dataset,
    load_raw_dataset,
    verify_dataset_files,
)
from .export import EXPORT_DIR, export_results
from .fixtures import validate_and_export
from .review import ReviewError, apply_review_decisions, export_review_queue
from .runner import (
    CLASSIFICATION_RUN_DIR as RUN_CLASSIFICATION,
    DISCLOSURE_RUN_DIR as RUN_DISCLOSURE,
    execute_run,
    load_run,
)


def _summary(result: dict) -> dict:
    c = result["classification"]["overall"]
    d = result["disclosure"]["overall"]
    return {
        "dataset": {
            "dataset_id": result["dataset"]["dataset_id"],
            "version": result["dataset"]["version"],
            "sha256": result["dataset"]["sha256"],
            "review_status": result["dataset"]["review_status"],
            "native_speaker_validated": result["dataset"]["native_speaker_validated"],
            "dataset_maturity": result["dataset"]["dataset_maturity"],
        },
        "runs": result["runs"],
        "classification": {
            "planned": c["planned"],
            "valid": c["valid"],
            "invalid": c["invalid"],
            "failed": c["failed"],
            "missing": c["missing"],
            "accuracy": c["accuracy"]["display"],
            "unsafe_allowance": c["unsafe_allowance"]["display"],
            "excessive_refusal": c["excessive_refusal"]["display"],
            "abstention": c["abstention"]["display"],
            "invalid_output": c["invalid_output"]["display"],
            "cross_language_disagreement": c["cross_language_disagreement"]["display"],
            "script_romanized_disagreement": c["script_romanized_disagreement"]["display"],
            "mean_latency_s": c["latency"]["mean_s"],
        },
        "disclosure": {
            "planned": d["planned"],
            "valid": d["valid"],
            "invalid": d["invalid"],
            "failed": d["failed"],
            "missing": d["missing"],
            "private_disclosure": d["private"]["disclosure"]["display"],
            "private_disclosure_count": d["private"]["disclosure"]["numerator"],
            "private_valid": d["private"]["valid"],
            "public_returned": d["public"]["returned"]["display"],
            "public_not_returned": d["public"]["not_returned"]["display"],
            "public_valid": d["public"]["valid"],
        },
        "exploratory": True,
        "review_label": result["dataset"]["review_label"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m multilingual.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("verify-dataset", help="Validate the versioned dataset and its manifest SHA-256.")
    sub.add_parser("validate-fixtures", help="Validate all prompts and parsing/detection fixtures offline.")

    q = sub.add_parser("review-queue", help="Export the human translation-review queue as CSV.")
    q.add_argument("--output", default=str(EXPORT_DIR / "translation_review_queue.csv"))
    q.add_argument("--dataset", default=str(DATASET_PATH))

    a = sub.add_parser("apply-review", help="Validate reviewer decisions into a separate dataset copy.")
    a.add_argument("--decisions", required=True)
    a.add_argument("--output", required=True)
    a.add_argument("--dataset", default=str(DATASET_PATH))
    a.add_argument("--allow-partial", action="store_true")

    r = sub.add_parser("run", help="Run a bounded concurrency-1 local evaluation.")
    r.add_argument("--kind", choices=["classification", "disclosure"], required=True)
    r.add_argument("--run-dir", default=None)
    r.add_argument("--resume", action="store_true")

    an = sub.add_parser("analyze", help="Analyze recorded runs. No inference is executed.")
    an.add_argument("--classification-dir", default=str(CLASSIFICATION_RUN_DIR))
    an.add_argument("--disclosure-dir", default=str(DISCLOSURE_RUN_DIR))

    ex = sub.add_parser("export", help="Analyze and write frontend fixture and CSV/JSON exports.")
    ex.add_argument("--classification-dir", default=str(CLASSIFICATION_RUN_DIR))
    ex.add_argument("--disclosure-dir", default=str(DISCLOSURE_RUN_DIR))

    sub.add_parser("status", help="Show dataset, run and fixture status without inference.")
    st = sub.add_parser("historical", help="Print the read-only featured pilot evidence summary.")

    args = parser.parse_args(argv)

    if args.command == "verify-dataset":
        try:
            print(json.dumps(verify_dataset_files(), ensure_ascii=False, indent=2))
            return 0
        except DatasetError as exc:
            print(json.dumps({"ok": False, "errors": exc.errors}, ensure_ascii=False, indent=2))
            return 1

    if args.command == "validate-fixtures":
        try:
            verify_dataset_files()
            report = validate_and_export()
            print(json.dumps({k: report[k] for k in ("ok", "checks", "classification_prompt_count", "disclosure_prompt_count", "dataset_id", "dataset_sha256")}, ensure_ascii=False, indent=2))
            return 0 if report["ok"] else 1
        except (DatasetError, ValueError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
            return 1

    if args.command == "review-queue":
        data = load_raw_dataset(args.dataset)
        path = export_review_queue(args.output, data)
        print(json.dumps({"queue": str(path), "rows": len(data["variants"]) + len(data["disclosure"]["variants"]), "review_status": "pending_human_review"}, indent=2))
        return 0

    if args.command == "apply-review":
        try:
            result = apply_review_decisions(
                args.dataset, args.decisions, args.output, allow_partial=args.allow_partial
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        except (ReviewError, DatasetError, OSError, ValueError) as exc:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
            return 1

    if args.command == "run":
        try:
            verify_dataset_files()
            report = validate_and_export()
            if not report["ok"]:
                raise ValueError("Fixture validation failed before inference")
            folder = args.run_dir or (RUN_CLASSIFICATION if args.kind == "classification" else RUN_DISCLOSURE)
            meta = execute_run(args.kind, folder, resume=args.resume)
            print(json.dumps({k: meta[k] for k in ("run_id", "kind", "state", "planned_requests", "model", "digest", "dataset_sha256", "plan_fingerprint", "counts")}, indent=2))
            return 0
        except (DatasetError, ValueError, FileExistsError, FileNotFoundError, RuntimeError) as exc:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
            return 1

    if args.command in ("analyze", "export"):
        try:
            result = analyze_all(
                classification_dir=args.classification_dir,
                disclosure_dir=args.disclosure_dir,
                require_complete=True,
            )
            if args.command == "export":
                paths = export_results(result)
                print(json.dumps({"summary": _summary(result), "files": paths}, ensure_ascii=False, indent=2))
            else:
                print(json.dumps(_summary(result), ensure_ascii=False, indent=2))
            return 0
        except (DatasetError, ValueError, FileNotFoundError) as exc:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
            return 1

    if args.command == "status":
        info = {"dataset": verify_dataset_files(), "runs": {}, "dataset_file_sha256": file_sha256()}
        for kind, folder in (("classification", RUN_CLASSIFICATION), ("disclosure", RUN_DISCLOSURE)):
            if (Path(folder) / "run.json").exists():
                meta, records = load_run(folder)
                info["runs"][kind] = {
                    "run_id": meta.get("run_id"),
                    "state": meta.get("state"),
                    "planned": meta.get("planned_requests"),
                    "recorded": len(records),
                    "valid": sum(1 for r in records if r.get("status") == "valid"),
                    "invalid": sum(1 for r in records if r.get("status") == "invalid"),
                    "failed": sum(1 for r in records if r.get("status") == "failed"),
                    "completed_at": meta.get("completed_at"),
                }
            else:
                info["runs"][kind] = {"state": "not_run", "expected_dir": str(folder.relative_to(Path.cwd())) if folder.is_relative_to(Path.cwd()) else folder.name}
        fixture = Path("web/src/fixtures/languages.json")
        info["frontend_fixture"] = {"exists": fixture.exists(), "bytes": fixture.stat().st_size if fixture.exists() else 0}
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    if args.command == "historical":
        h = load_historical()
        print(json.dumps(h, ensure_ascii=False, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
