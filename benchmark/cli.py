"""Command line interface for the Phase 12 benchmark.

All commands are local. No command downloads a model or calls a paid API.
Only ``run`` contacts the local Ollama endpoint on 127.0.0.1:11434.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from evaluation.ollama_client import Failure, discover

from .analysis import analyze_manifest
from .dataset import ROOT, verify
from .design import (
    MANIFEST_PATH, build_manifest, load_manifest, plan_jobs, profiles_for_scope,
    write_manifest,
)
from .export import EXPORTS_DIR, export_all
from .runner import (
    RUNS_ROOT, ValidationGateError, run_benchmark, verify_validation_run,
)

DEFAULT_RUNS = {
    "validation": RUNS_ROOT / "validation-pilot",
    "development": RUNS_ROOT / "development-pilot",
}


def _print_json(data) -> None:
    print(json.dumps(data, indent=2, sort_keys=True, allow_nan=False))


def cmd_verify(args) -> int:
    report = verify()
    if args.json:
        path = Path(args.json)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf8")
    _print_json({
        "ok": report["ok"],
        "failures": report["failures"],
        "sha256": report["sha256"],
        "counts": report["counts"],
        "development_bands": report["development_bands"],
        "checks": [{c["name"]: c["ok"]} for c in report["checks"]],
    })
    return 0 if report["ok"] else 1


def cmd_manifest(args) -> int:
    manifest = build_manifest(seed=args.seed)
    path = Path(args.out) if args.out else MANIFEST_PATH
    write_manifest(manifest, path)
    sampling = manifest["sampling"]
    print(f"Wrote {path}")
    _print_json({
        "manifest_id": manifest["manifest_id"],
        "manifest_fingerprint": manifest["manifest_fingerprint"],
        "profiles": len(manifest["profiles"]),
        "requests": manifest["benchmark"]["requests"],
        "validation_profile_ids": manifest["validation"]["profile_ids"],
        "pool_profiles": sampling["pool_profiles"],
        "excluded_pilot_overlap_profiles": sampling["excluded_pilot_overlap_profiles"],
        "strata_count": sampling["strata_count"],
        "sample_band_counts": sampling["sample_band_counts"],
        "population_band_counts": sampling["population_band_counts"],
        "sample_band_fraction": sampling["band_sample_fraction"],
        "population_band_fraction": sampling["band_population_fraction"],
    })
    return 0


def cmd_show_manifest(args) -> int:
    manifest = load_manifest(Path(args.path) if args.path else MANIFEST_PATH)
    _print_json({
        "manifest_id": manifest["manifest_id"],
        "version": manifest["version"],
        "protocol_version": manifest["protocol_version"],
        "manifest_fingerprint": manifest["manifest_fingerprint"],
        "dataset": manifest["dataset"],
        "seed": manifest["seed"],
        "profiles": len(manifest["profiles"]),
        "profiles_by_band": manifest["sampling"]["sample_band_counts"],
        "requests": manifest["benchmark"]["requests"],
        "validation_profile_ids": manifest["validation"]["profile_ids"],
        "confirmation": manifest["confirmation"],
        "model": manifest["model"],
    })
    return 0


def cmd_check_model(args) -> int:
    try:
        models = discover(args.model)
    except Failure as exc:
        print(f"Ollama or model unavailable: {exc}")
        print("Start Ollama with 'ollama serve' and install qwen2.5:3b on the local machine.")
        print("This tool does not download models. No paid API is used.")
        return 1
    print(f"Local model {args.model} available. Digest: {models[args.model]}")
    return 0


def cmd_run(args) -> int:
    manifest = load_manifest(MANIFEST_PATH)
    run_dir = Path(args.run_dir) if args.run_dir else DEFAULT_RUNS[args.scope]
    validation_dir = None
    if args.scope == "development":
        validation_dir = (Path(args.validation_run) if args.validation_run
                          else DEFAULT_RUNS["validation"])
    try:
        summary = run_benchmark(
            run_dir,
            manifest,
            scope=args.scope,
            resume=args.resume,
            validation_run_dir=validation_dir,
        )
    except ValidationGateError as exc:
        print(f"Validation gate: {exc}")
        print("Run the five-profile validation first:")
        print("  python -m benchmark.cli run --scope validation "
              "--run-dir benchmark/runs/validation-pilot")
        return 2
    except Failure as exc:
        print(f"Local model unavailable: {exc}")
        print("Start Ollama and install qwen2.5:3b locally. No automatic download occurs.")
        print("After starting Ollama, repeat the same resumable command.")
        return 2
    except (FileExistsError, FileNotFoundError, ValueError) as exc:
        print(f"Run error: {exc}")
        print("Use --resume to continue an existing run directory with matching configuration.")
        return 2
    if args.scope == "validation":
        return 0 if summary["validation_passed"] else 1
    return 0 if summary["state"] == "complete" and summary["counts"]["failed"] == 0 else 1


def cmd_analyze(args) -> int:
    manifest = load_manifest(MANIFEST_PATH)
    run_dir = Path(args.run_dir) if args.run_dir else None
    scope = args.scope
    if run_dir is not None and (run_dir / "run.json").exists():
        meta = json.loads((run_dir / "run.json").read_text(encoding="utf8"))
        if scope is None:
            scope = meta.get("scope", "development")
    scope = scope or "development"
    report = analyze_manifest(manifest, run_dir=run_dir, scope=scope)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
                        encoding="utf8")
        print(f"Wrote {path}")
    _print_json({
        "execution": report["execution"],
        "counts": {
            "planned_profiles": report["counts"]["planned_profiles"],
            "planned_requests": report["counts"]["planned_requests"],
            "recorded": report["counts"]["recorded"],
            "valid": report["counts"]["valid"],
            "invalid": report["counts"]["invalid"],
            "failed": report["counts"]["failed"],
            "missing": report["counts"]["missing"],
        },
        "metrics": {
            k: {
                "value": v["value"],
                "numerator": v["numerator"],
                "denominator": v["denominator"],
                "display": v["display"],
                "ci95": v["ci95"],
            }
            for k, v in report["metrics"].items()
        },
        "masked_comparison": {
            "label": report["masked_comparison"]["label"],
            "identical_prompt_pairs": report["masked_comparison"]["identical_prompt_pairs"],
            "profiles": report["masked_comparison"]["profiles"],
        },
        "plain_language": report["plain_language"],
    })
    return 0


def cmd_export(args) -> int:
    result = export_all(
        out_dir=Path(args.out) if args.out else EXPORTS_DIR,
        run_dir=Path(args.run_dir) if args.run_dir else None,
        write_frontend=not args.no_frontend,
    )
    print(f"Exported benchmark status: {'executed' if result['executed'] else 'not_executed'}")
    for name, path in result["paths"].items():
        print(f"  {name}: {path}")
    if not result["executed"]:
        print("No inference measurements were present. Exports contain planned evidence only.")
    return 0


def cmd_status(args) -> int:
    manifest_path = MANIFEST_PATH
    data = {
        "manifest": None,
        "dataset_ok": verify()["ok"],
        "runs": [],
        "exports_present": (EXPORTS_DIR / "execution_status.json").exists(),
    }
    if manifest_path.exists():
        manifest = load_manifest(manifest_path)
        data["manifest"] = {
            "manifest_id": manifest["manifest_id"],
            "profiles": len(manifest["profiles"]),
            "planned_requests": manifest["benchmark"]["requests"],
            "validation_requests": manifest["validation"]["requests"],
        }
    if RUNS_ROOT.exists():
        for folder in sorted(RUNS_ROOT.iterdir()):
            meta_path = folder / "run.json"
            if not meta_path.exists():
                continue
            meta = json.loads(meta_path.read_text(encoding="utf8"))
            data["runs"].append({
                "run_id": meta.get("run_id"),
                "scope": meta.get("scope"),
                "state": meta.get("state"),
                "planned_requests": meta.get("planned_requests"),
                "validation_passed": meta.get("validation_passed"),
                "counts": meta.get("counts"),
                "path": str(folder),
            })
    _print_json(data)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.cli",
        description="NyayaLens Phase 12 expanded scientific benchmark (local only).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("verify-dataset", help="Verify the frozen dataset without changing it")
    p.add_argument("--json", help="Also write the verification report to this path")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("manifest", help="Build and write the deterministic development manifest")
    p.add_argument("--out", help="Manifest output path")
    p.add_argument("--seed", type=int, default=42)
    p.set_defaults(func=cmd_manifest)

    p = sub.add_parser("show-manifest", help="Print manifest summary")
    p.add_argument("--path", help="Manifest path")
    p.set_defaults(func=cmd_show_manifest)

    p = sub.add_parser("check-model", help="Check local Ollama availability (read-only)")
    p.add_argument("--model", default="qwen2.5:3b")
    p.set_defaults(func=cmd_check_model)

    p = sub.add_parser("run", help="Run or resume a validation or development benchmark")
    p.add_argument("--scope", choices=("validation", "development"), required=True)
    p.add_argument("--run-dir", help="Run directory (defaults to benchmark/runs/<scope>-pilot)")
    p.add_argument("--resume", action="store_true", help="Resume a matching interrupted run")
    p.add_argument("--validation-run", help="Completed validation run directory (development scope)")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("analyze", help="Analyze a run directory or report unexecuted status")
    p.add_argument("--run-dir", help="Completed or partial run directory")
    p.add_argument("--out", help="Write the full analysis report JSON here")
    p.add_argument("--scope", choices=("development", "validation"))
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("export", help="Write machine-readable exports and frontend fixture")
    p.add_argument("--run-dir", help="Development run directory; omit for planned-only exports")
    p.add_argument("--out", help="Export directory")
    p.add_argument("--no-frontend", action="store_true", help="Do not update the web fixture")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("status", help="Show manifest, run and export status")
    p.set_defaults(func=cmd_status)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
