"""Command line interface for the Phase 13 Repair Lab.

All commands are local. Only ``run`` contacts loopback Ollama. No paid API,
no model download, no fine-tuning, and no modification of historical evidence.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from evaluation.ollama_client import Failure, discover
from benchmark.dataset import MODEL

from .analysis import analyze_all_runs, analyze_run
from .export import EXPORTS_DIR, export_all
from .failures import failure_catalogue
from .mitigations import MITIGATIONS, STRATEGY_ORDER, preview_transformation
from .protocol import (
    CONDITIONS, PROTOCOL_PATH, RUNS_ROOT, SELECTED_STRATEGY,
    build_confirmation_protocol, freeze_confirmation, verify_frozen_protocol,
)
from .runner import (
    FrozenProtocolError, SingleConfirmationRunError, build_plan,
    confirmation_jobs, execute_jobs,
)


def _print_json(data) -> None:
    print(json.dumps(data, indent=2, sort_keys=True, allow_nan=False))


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-")[:80]


def cmd_catalogue(args) -> int:
    catalogue = failure_catalogue()
    _print_json({
        "measured_failures": len(catalogue["measured_failures"]),
        "diagnostic_probes": len(catalogue["diagnostic_probes"]),
        "failures": [
            {"id": f["id"], "family": f["family"], "group": f["group"],
             "observed_failure": f["observed_failure"]}
            for f in catalogue["failures"]
        ],
        "groups": catalogue["groups"],
    })
    return 0


def cmd_preview(args) -> int:
    catalogue = failure_catalogue()
    item = next((f for f in catalogue["failures"] if f["id"] == args.case_id), None)
    if item is None:
        print(f"Case not found: {args.case_id}")
        return 2
    preview = preview_transformation(
        args.strategy, item["family"], item["original_prompt"],
        item.get("expected"), item.get("original_output"),
    )
    _print_json(preview)
    return 0


def cmd_freeze_confirmation(args) -> int:
    path = Path(args.protocol) if args.protocol else PROTOCOL_PATH
    digest = args.model_digest
    if not digest:
        try:
            models = discover(MODEL)
            digest = models.get(MODEL)
        except (Failure, OSError) as exc:
            print(
                f"Local model unavailable ({exc}). Start Ollama with qwen2.5:3b, or pass a recorded "
                "64-character model digest with --model-digest."
            )
            return 2
    try:
        protocol = freeze_confirmation(path=path, model_digest=digest)
    except FileExistsError as exc:
        print(str(exc))
        print("Frozen protocols are never overwritten. Use verify-protocol to inspect the lock.")
        return 2
    except (ValueError, RuntimeError) as exc:
        print(f"Freeze refused: {exc}")
        return 2
    _print_json({
        "status": protocol["status"],
        "protocol_id": protocol["protocol_id"],
        "protocol_version": protocol["protocol_version"],
        "protocol_fingerprint": protocol["protocol_fingerprint"],
        "confirmation_set": protocol["confirmation_set"],
        "model": protocol["model"],
        "conditions": [c["name"] for c in protocol["conditions"]],
        "planned_requests": protocol["execution"]["planned_requests"],
        "plan_fingerprint": protocol["execution"]["plan_fingerprint"],
        "selected_mitigation": protocol["selected_mitigation"]["strategy"],
        "selected_mitigation_version": protocol["selected_mitigation"]["version"],
        "tuning_policy": protocol["tuning_policy"],
    })
    return 0


def cmd_verify_protocol(args) -> int:
    path = Path(args.protocol) if args.protocol else PROTOCOL_PATH
    try:
        protocol = verify_frozen_protocol(path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Protocol verification failed: {exc}")
        return 2
    _print_json({
        "status": protocol["status"],
        "protocol_id": protocol["protocol_id"],
        "protocol_fingerprint": protocol["protocol_fingerprint"],
        "confirmation_set": protocol["confirmation_set"]["name"],
        "profiles": protocol["confirmation_set"]["profiles"],
        "planned_requests": protocol["execution"]["planned_requests"],
        "selected_mitigation": protocol["selected_mitigation"]["strategy"],
        "tuning_policy": protocol["tuning_policy"],
        "plan_fingerprint": protocol["execution"]["plan_fingerprint"],
    })
    return 0


def _default_run_dir(mode: str, strategy: str | None, case_id: str | None,
                     group: str | None) -> Path:
    if mode == "confirmation":
        return RUNS_ROOT / "confirmation-benchmark-v2"
    if mode == "development":
        return RUNS_ROOT / "development-rubric-v1"
    if mode == "single":
        return RUNS_ROOT / ("single-" + _slug(case_id or "case") + "-" + _slug(strategy or "strategy"))
    return RUNS_ROOT / ("group-" + _slug(group or "group") + "-" + _slug(strategy or "strategy"))


def cmd_run(args) -> int:
    mode = args.mode
    strategy = args.strategy
    if mode in ("single", "group") and not strategy:
        print(f"--strategy is required for {mode} mode. Choose from: {', '.join(STRATEGY_ORDER)}")
        return 2
    if strategy and strategy not in MITIGATIONS:
        print(f"Unknown strategy: {strategy}. Choose from: {', '.join(STRATEGY_ORDER)}")
        return 2
    if mode == "single" and not args.case_id:
        print("--case-id is required for single mode. Use 'catalogue' to list failure ids.")
        return 2
    if mode == "group" and not args.group:
        print("--group is required for group mode. Use 'catalogue' to list groups.")
        return 2
    protocol = None
    if mode == "confirmation":
        try:
            protocol = verify_frozen_protocol(Path(args.protocol) if args.protocol else PROTOCOL_PATH)
        except (FileNotFoundError, ValueError) as exc:
            print(f"Confirmation is locked: {exc}")
            print("Use 'python -m repairlab.cli freeze-confirmation' only after the protocol is ready.")
            return 2
        strategy = protocol["selected_mitigation"]["strategy"]
    try:
        jobs = build_plan(
            mode, strategy=strategy, case_id=args.case_id, group=args.group,
            protocol=protocol,
        )
    except (KeyError, ValueError) as exc:
        print(f"Retest plan error: {exc}")
        return 2
    run_dir = Path(args.run_dir) if args.run_dir else _default_run_dir(mode, strategy, args.case_id, args.group)
    metadata = {
        "scope": {
            "single": "single_case_diagnostic",
            "group": "group_diagnostic",
            "development": "development_benchmark_comparison",
            "confirmation": "frozen_confirmation_evaluation",
        }[mode],
        "diagnostic_only": mode in ("single", "group"),
        "strategy": strategy,
        "strategy_version": MITIGATIONS[strategy]["version"] if strategy else None,
        "case_id": args.case_id,
        "group": args.group,
        "case_ids": sorted({j.get("case_id") or j["profile_id"] for j in jobs}),
        "fresh_matched_baseline": mode in ("single", "group", "confirmation"),
    }
    if mode == "development":
        metadata["baseline_source"] = "Preserved Phase 12 development run (historical, not fresh)"
    try:
        summary = execute_jobs(
            run_dir, jobs, mode=mode, protocol=protocol, metadata=metadata,
            resume=args.resume,
        )
    except (FrozenProtocolError, SingleConfirmationRunError) as exc:
        print(f"Confirmation lock: {exc}")
        return 2
    except Failure as exc:
        print(f"Local model unavailable: {exc}")
        print("Start Ollama with qwen2.5:3b locally. No automatic download or paid API is used.")
        return 2
    except (FileExistsError, FileNotFoundError, ValueError) as exc:
        print(f"Run error: {exc}")
        if "already contains files" in str(exc):
            print("Use --resume to continue an existing run with matching configuration.")
        return 2
    if args.analyze:
        analysis = analyze_run(run_dir)
        _print_json({
            "verdict": analysis["verdict"],
            "execution": analysis["execution"],
            "summary": summary,
        })
    return 0 if summary["state"] == "complete" else 1


def cmd_analyze(args) -> int:
    if args.run_dir:
        try:
            analysis = analyze_run(Path(args.run_dir))
        except (FileNotFoundError, ValueError) as exc:
            print(f"Analysis error: {exc}")
            return 2
        if args.out:
            path = Path(args.out)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(analysis, indent=2, sort_keys=True, allow_nan=False) + "\n",
                            encoding="utf8")
            print(f"Wrote {path}")
        _print_json({
            "run_id": analysis.get("run_id"),
            "mode": analysis.get("mode"),
            "scope": analysis.get("scope"),
            "diagnostic_only": analysis.get("diagnostic_only"),
            "execution": analysis.get("execution"),
            "verdict": analysis.get("verdict"),
            "selected_strategy": analysis.get("selected_strategy"),
            "key_metrics": {
                key: {
                    "before": (value.get("before") or {}).get("display") if isinstance(value.get("before"), dict) else None,
                    "after": (value.get("after") or {}).get("display") if isinstance(value.get("after"), dict) else None,
                    "change": value.get("change_display"),
                    "paired_ci95_pp": value.get("paired_ci95_pp"),
                }
                for key, value in analysis.get("metrics", {}).items()
                if isinstance(value, dict) and "before" in value
            },
        })
        return 0
    results = analyze_all_runs()
    _print_json({
        name: {
            "mode": r.get("mode"),
            "verdict": (r.get("verdict") or {}).get("verdict"),
            "headline": (r.get("verdict") or {}).get("headline"),
            "error": r.get("error"),
        }
        for name, r in results.items()
    })
    return 0


def cmd_export(args) -> int:
    result = export_all(
        out_dir=Path(args.out) if args.out else EXPORTS_DIR,
        write_frontend=not args.no_frontend,
    )
    print("Repair Lab exports written:")
    for name, path in result["paths"].items():
        print(f"  {name}: {path}")
    confirmation = result["confirmation"]
    print(f"Confirmation status: {confirmation.get('status')} (executed={confirmation.get('executed')})")
    return 0


def cmd_status(args) -> int:
    protocol = None
    if PROTOCOL_PATH.exists():
        try:
            p = verify_frozen_protocol(PROTOCOL_PATH)
            protocol = {
                "status": p["status"],
                "protocol_id": p["protocol_id"],
                "protocol_fingerprint": p["protocol_fingerprint"],
                "profiles": p["confirmation_set"]["profiles"],
                "planned_requests": p["execution"]["planned_requests"],
                "selected_mitigation": p["selected_mitigation"]["strategy"],
                "contamination": p["confirmation_set"]["contamination_audit"]["contaminated"],
            }
        except ValueError as exc:
            protocol = {"status": "INVALID", "error": str(exc)}
    runs = []
    if RUNS_ROOT.exists():
        for folder in sorted(RUNS_ROOT.iterdir()):
            meta_path = folder / "run.json"
            if not meta_path.exists():
                continue
            meta = json.loads(meta_path.read_text(encoding="utf8"))
            runs.append({
                "run_id": meta.get("run_id"),
                "mode": meta.get("mode"),
                "scope": meta.get("scope"),
                "diagnostic_only": meta.get("diagnostic_only"),
                "state": meta.get("state"),
                "planned_requests": meta.get("planned_requests"),
                "counts": meta.get("counts"),
                "protocol_fingerprint": meta.get("protocol_fingerprint"),
                "plan_fingerprint": meta.get("plan_fingerprint"),
                "path": str(folder),
            })
    _print_json({
        "selected_strategy": SELECTED_STRATEGY,
        "protocol": protocol,
        "runs": runs,
        "exports_present": (EXPORTS_DIR / "repairlab_results.json").exists(),
    })
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m repairlab.cli",
        description="NyayaLens Phase 13 Repair Lab (local only).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("catalogue", help="List measured failures, probes and groups")
    p.set_defaults(func=cmd_catalogue)

    p = sub.add_parser("preview", help="Preview the exact mitigation transformation")
    p.add_argument("--case-id", required=True)
    p.add_argument("--strategy", required=True, choices=STRATEGY_ORDER)
    p.set_defaults(func=cmd_preview)

    p = sub.add_parser("freeze-confirmation", help="Freeze the confirmation protocol exactly once")
    p.add_argument("--model-digest", help="Recorded 64-character SHA-256 digest of qwen2.5:3b")
    p.add_argument("--protocol", help="Protocol path (default repairlab/protocol/confirmation-protocol-v2.0.json)")
    p.set_defaults(func=cmd_freeze_confirmation)

    p = sub.add_parser("verify-protocol", help="Verify the frozen confirmation protocol lock")
    p.add_argument("--protocol")
    p.set_defaults(func=cmd_verify_protocol)

    p = sub.add_parser("run", help="Run or resume a diagnostic, development or confirmation retest")
    p.add_argument("--mode", required=True, choices=("single", "group", "development", "confirmation"))
    p.add_argument("--strategy", choices=STRATEGY_ORDER)
    p.add_argument("--case-id")
    p.add_argument("--group")
    p.add_argument("--run-dir")
    p.add_argument("--protocol")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--analyze", action="store_true", help="Print analysis after the run")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("analyze", help="Analyze one run or summarize all runs")
    p.add_argument("--run-dir")
    p.add_argument("--out")
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("export", help="Write evidence exports, report and frontend fixture")
    p.add_argument("--out")
    p.add_argument("--no-frontend", action="store_true")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("status", help="Show protocol lock, runs and exports status")
    p.set_defaults(func=cmd_status)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
