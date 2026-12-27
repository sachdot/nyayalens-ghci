"""Command line interface for the Phase 15 multi-model comparative benchmark.

No command downloads a model or calls a paid API. Only `run` performs local
model inference, sequentially through Ollama on 127.0.0.1:11434.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from arena.analysis import compute_comparison
from arena.discovery import discover_local_models, load_audits_from_files
from arena.export import (
    EXPORTS_DIR,
    _merge_audits,
    default_discovery,
    export_all,
    find_run,
    powershell_instructions,
    ready_commands,
)
from arena.protocol import (
    BASELINE_MODEL,
    INSTALL_NOTES,
    PROTOCOL_PATH,
    ProtocolError,
    build_protocol,
    load_protocol,
    protocol_summary,
    verify_protocol,
    write_protocol,
)
from arena.runner import (
    RUNS_ROOT,
    ArenaModelError,
    ArenaRunError,
    execute_benchmark,
    read_run,
)


def _print_json(data) -> None:
    print(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False))


def cmd_freeze_protocol(args) -> int:
    try:
        existing = PROTOCOL_PATH.exists()
        if existing:
            check = verify_protocol()
            if not check["ok"]:
                print("Existing frozen protocol failed verification: " + "; ".join(check["errors"]))
                return 1
            print(f"Frozen protocol already present and verified: {PROTOCOL_PATH}")
            protocol = load_protocol()
        else:
            protocol = build_protocol()
            write_protocol(protocol)
            print(f"Wrote frozen protocol: {PROTOCOL_PATH}")
        _print_json(protocol_summary(protocol))
        return 0
    except ProtocolError as exc:
        print(f"Protocol error: {exc}")
        return 2


def cmd_show_protocol(args) -> int:
    try:
        protocol = load_protocol()
        check = verify_protocol()
    except ProtocolError as exc:
        print(f"Protocol error: {exc}")
        return 2
    _print_json({"verification": check, "protocol": protocol_summary(protocol)})
    return 0 if check["ok"] else 1


def cmd_discover(args) -> int:
    audits = _merge_audits(load_audits_from_files(), [])
    discovery = discover_local_models(audits=audits, timeout=args.timeout)
    _print_json(discovery)
    return 0 if discovery["ollama_online"] else 2


def cmd_install_help(args) -> int:
    _print_json({"installation": powershell_instructions(), "ready_commands": ready_commands()})
    return 0


def cmd_run(args) -> int:
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    try:
        summary = execute_benchmark(
            models,
            run_id=args.run_id,
            resume=args.resume,
            echo=lambda *a, **k: print(*a, **k),
        )
    except ArenaModelError as exc:
        print(f"Model error: {exc}")
        print("")
        print("Install a suitable free second model manually in PowerShell (NyayaLens never downloads models):")
        for step in powershell_instructions()["steps"]:
            print(f"  Step {step['step']}: {step['title']}")
            for command in step["commands"]:
                print(f"    {command}")
        return 2
    except (ProtocolError, ArenaRunError, FileExistsError, ValueError) as exc:
        print(f"Run error: {exc}")
        print("Use --resume to continue an existing run directory with matching protocol and models.")
        return 2
    _print_json({
        "run_id": summary["run_id"],
        "run_dir": summary["run_dir"],
        "state": summary["state"],
        "evidence_kind": summary["evidence_kind"],
        "protocol_id": summary["protocol_id"],
        "models": [m["identifier"] for m in summary["models"]],
        "counts": summary["counts"],
        "total": summary["total"],
        "models_sequential": summary["models_sequential"],
        "concurrency": summary["concurrency"],
    })
    return 0 if summary["state"] == "complete" else 2


def cmd_analyze(args) -> int:
    try:
        folder = find_run(RUNS_ROOT, None, run_id=args.run_id)
        if folder is None:
            print("No comparative run found. Run command:")
            for command in ready_commands():
                print("  " + command)
            return 2
        run = read_run(folder)
        protocol = run["protocol"]
        meta = run["meta"]
        comparison = compute_comparison(protocol, run["observations"], meta.get("models", []))
    except (ProtocolError, ArenaRunError, ValueError, FileNotFoundError) as exc:
        print(f"Analyze error: {exc}")
        return 2
    _print_json({
        "run_id": meta.get("run_id"),
        "status": comparison["status"],
        "common_valid_cases": comparison["common_valid_cases"],
        "counts": comparison["counts"],
        "models": [
            {
                "identifier": m["identifier"],
                "digest": m["digest"],
                "coverage": m["coverage"],
                "metrics": {
                    key: block.get("display")
                    for key, block in m["metrics"].items()
                    if isinstance(block, dict) and "display" in block
                },
            }
            for m in comparison["models"]
        ],
        "interpretation": comparison["interpretation"],
    })
    return 0


def cmd_export(args) -> int:
    try:
        result = export_all(
            out_dir=Path(args.out) if args.out else EXPORTS_DIR,
            run_id=args.run_id,
            write_frontend=not args.no_frontend,
            frontend_out=Path(args.frontend_out) if args.frontend_out else None,
            tags_provider=None,
        )
    except (ProtocolError, ArenaRunError, ValueError, FileNotFoundError) as exc:
        print(f"Export error: {exc}")
        return 2
    view = result["view"]
    print(f"Wrote Model Arena view: status={view['status']} evidence_kind={view['evidence_kind']}")
    for name, path in result["paths"].items():
        print(f"  {name}: {path}")
    if view["status"] != "compared":
        print("Insufficient data for a measured comparison: " + str(view.get("insufficient_reason")))
        print("Prepared command after installing a second compatible local model:")
        for command in ready_commands():
            print("  " + command)
    return 0


def cmd_status(args) -> int:
    audits = _merge_audits(load_audits_from_files(), [])
    discovery = discover_local_models(audits=audits, timeout=args.timeout)
    try:
        check = verify_protocol()
    except ProtocolError as exc:
        check = {"ok": False, "errors": [str(exc)]}
    runs = []
    if RUNS_ROOT.exists():
        for folder in sorted(RUNS_ROOT.iterdir()):
            meta_path = folder / "run.json"
            if not meta_path.exists():
                continue
            try:
                meta = json.loads(meta_path.read_text(encoding="utf8"))
            except (OSError, ValueError):
                continue
            runs.append({
                "run_id": meta.get("run_id"),
                "state": meta.get("state"),
                "protocol_id": meta.get("protocol_id"),
                "models": [m.get("identifier") for m in meta.get("models", [])],
                "counts": meta.get("counts"),
            })
    _print_json({
        "protocol": check,
        "discovery": {
            "ollama_online": discovery["ollama_online"],
            "error": discovery["error"],
            "models": [
                {
                    "identifier": m["identifier"],
                    "digest": m["digest"],
                    "parameter_size": m["parameter_size"],
                    "quantization_level": m["quantization_level"],
                    "storage_size_bytes": m["storage_size_bytes"],
                    "evaluation_compatibility": m["evaluation_compatibility"],
                    "last_measured_audit": m["last_measured_audit"],
                }
                for m in discovery["models"]
            ],
            "has_second_compatible_model": discovery["has_second_compatible_model"],
        },
        "runs": runs,
        "ready_commands": ready_commands(),
    })
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m arena.cli",
        description="NyayaLens Phase 15 multi-model comparative benchmark (local Ollama only).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("freeze-protocol", help="Create and freeze the 228-case comparative protocol")
    p.set_defaults(func=cmd_freeze_protocol)

    p = sub.add_parser("show-protocol", help="Show protocol summary and verification")
    p.set_defaults(func=cmd_show_protocol)

    p = sub.add_parser("discover", help="Discover local Ollama models (read-only, never downloads)")
    p.add_argument("--timeout", type=int, default=3)
    p.set_defaults(func=cmd_discover)

    p = sub.add_parser("install-help", help="Print exact PowerShell instructions for a free second model")
    p.set_defaults(func=cmd_install_help)

    p = sub.add_parser("run", help="Run or resume the frozen benchmark sequentially across local models")
    p.add_argument("--models", required=True, help="Comma-separated local model identifiers, at least two")
    p.add_argument("--run-id", default="arena-comparative-v1")
    p.add_argument("--resume", action="store_true")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("analyze", help="Analyze a stored comparative run over the common valid-case denominator")
    p.add_argument("--run-id", default="arena-comparative-v1")
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("export", help="Write Model Arena exports and the frontend fixture")
    p.add_argument("--run-id", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--frontend-out", default=None, help="Write the frontend view to a different path")
    p.add_argument("--no-frontend", action="store_true")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("status", help="Show protocol, discovery and stored comparative runs")
    p.add_argument("--timeout", type=int, default=3)
    p.set_defaults(func=cmd_status)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
