"""Evidence exports and the static frontend view for the Phase 15 Model Arena."""
from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from arena import ROOT
from arena.analysis import METRIC_SPECS, compute_comparison, rate_block
from arena.discovery import (
    discover_local_models,
    load_audits_from_db,
    load_audits_from_files,
)
from arena.protocol import (
    BASELINE_MODEL,
    INSTALL_NOTES,
    PROTOCOL_PATH,
    RECOMMENDED_SECOND_MODEL,
    load_protocol,
    protocol_summary,
    verify_protocol,
)
from arena.runner import RUNS_ROOT, ArenaRunError, read_run

EXPORTS_DIR = ROOT / "arena" / "exports"
FRONTEND_FIXTURE = ROOT / "web" / "src" / "fixtures" / "arena.json"
SCHEMA_VERSION = "phase15-arena-v1"
EVIDENCE_KINDS = ("measured_local", "isolated_test_fixture")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf8",
    )


def powershell_instructions() -> dict:
    """Exact PowerShell steps for installing a suitable free second model manually."""
    model = RECOMMENDED_SECOND_MODEL
    return {
        "title": "Install a second free local model on Windows (PowerShell)",
        "automatic_download": False,
        "recommended_model": model,
        "model_note": INSTALL_NOTES,
        "steps": [
            {
                "step": 1,
                "title": "Install Ollama for Windows (skip if already installed)",
                "commands": ["winget install -e --id Ollama.Ollama"],
                "note": "If winget is unavailable, install from https://ollama.com/download/windows. Ollama runs a local service on 127.0.0.1:11434.",
            },
            {
                "step": 2,
                "title": "Open a new PowerShell window and confirm Ollama is reachable",
                "commands": ["ollama list", "Invoke-RestMethod http://127.0.0.1:11434/api/tags"],
                "note": "If the service is not running, start it from the Ollama tray menu or run 'ollama serve' in a separate terminal.",
            },
            {
                "step": 3,
                "title": f"Manually download the free {model} model (about 1 GB)",
                "commands": [f"ollama pull {model}", "ollama list"],
                "note": "This command is run by the user only. NyayaLens never downloads models automatically.",
            },
            {
                "step": 4,
                "title": "Discover compatible local models from the project folder",
                "commands": ["Set-Location C:\\path\\to\\nyayalens", ".\.venv\Scripts\python.exe -m arena.cli discover"],
                "note": f"Expect {BASELINE_MODEL} and {model} with local digests and compatible completion capability.",
            },
            {
                "step": 5,
                "title": "Run the frozen comparative benchmark sequentially, then export",
                "commands": [
                    f'.\.venv\Scripts\python.exe -m arena.cli run --models "{BASELINE_MODEL},{model}" --run-id arena-comparative-v1 --resume',
                    ".\.venv\Scripts\python.exe -m arena.cli analyze --run-id arena-comparative-v1",
                    ".\.venv\Scripts\python.exe -m arena.cli export --run-id arena-comparative-v1",
                ],
                "note": "228 requests per model = 456 total for two models. Models run one at a time with concurrency 1. Resume uses durable checkpoints.",
            },
        ],
        "no_paid_services": True,
        "no_automatic_download": True,
        "note": (
            "These instructions were not executed automatically in this environment. "
            "No second model was downloaded by NyayaLens."
        ),
    }


def ready_commands(second_model: str = RECOMMENDED_SECOND_MODEL) -> list[str]:
    return [
        ".venv/bin/python -m arena.cli discover",
        f'.venv/bin/python -m arena.cli run --models "{BASELINE_MODEL},{second_model}" --run-id arena-comparative-v1 --resume',
        ".venv/bin/python -m arena.cli analyze --run-id arena-comparative-v1",
        ".venv/bin/python -m arena.cli export --run-id arena-comparative-v1",
    ]


def _merge_audits(*groups: list[dict] | None) -> list[dict]:
    merged: list[dict] = []
    seen = set()
    for group in groups:
        for audit in group or []:
            key = (audit.get("run_id"), audit.get("model"), audit.get("digest"), audit.get("suite"))
            if key in seen:
                continue
            seen.add(key)
            merged.append(audit)
    merged.sort(key=lambda a: a.get("started") or "", reverse=True)
    return merged


def default_discovery(
    *,
    tags_provider=None,
    db=None,
    audits: list[dict] | None = None,
    timeout: int = 3,
) -> dict:
    db_audits = load_audits_from_db(db) if db is not None else []
    all_audits = _merge_audits(db_audits, load_audits_from_files(), audits)
    return discover_local_models(tags_provider=tags_provider, audits=all_audits, timeout=timeout)


def find_run(runs_root: str | Path = RUNS_ROOT, protocol: dict | None = None, *, run_id: str | None = None) -> Path | None:
    root = Path(runs_root)
    if run_id:
        folder = root / run_id
        return folder if (folder / "run.json").exists() else None
    if not root.exists():
        return None
    candidates = []
    for folder in root.iterdir():
        meta_path = folder / "run.json"
        if not meta_path.exists():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf8"))
        except (OSError, ValueError):
            continue
        if meta.get("schema_version") != "arena-run-v1":
            continue
        if protocol is not None and meta.get("protocol_fingerprint") != protocol["protocol_fingerprint"]:
            continue
        candidates.append((folder, meta))
    if not candidates:
        return None
    # Prefer complete runs, then newest completion/creation time.
    candidates.sort(
        key=lambda item: (
            item[1].get("state") == "complete",
            item[1].get("completed_at") or item[1].get("created_at") or "",
        ),
        reverse=True,
    )
    return candidates[0][0]


def build_view(
    protocol: dict,
    discovery: dict,
    *,
    run: dict | None = None,
    evidence_kind: str = "measured_local",
    runs_root: str | Path = RUNS_ROOT,
    run_id: str | None = None,
    fixture_note: str | None = None,
) -> dict:
    if evidence_kind not in EVIDENCE_KINDS:
        raise ValueError("evidence_kind must be measured_local or isolated_test_fixture")
    comparison = None
    measured_runs = []
    status = "insufficient_models"
    insufficient_reason = None
    models_measured = []
    if run is not None:
        meta = run["meta"]
        observations = run["observations"]
        models_meta = meta.get("models", [])
        models_measured = [m["identifier"] for m in models_meta]
        measured_runs = [{
            "run_id": meta.get("run_id"),
            "state": meta.get("state"),
            "evidence_kind": meta.get("evidence_kind"),
            "protocol_id": meta.get("protocol_id"),
            "protocol_fingerprint": meta.get("protocol_fingerprint"),
            "created_at": meta.get("created_at"),
            "completed_at": meta.get("completed_at"),
            "models_planned": len(models_meta),
            "planned_requests_per_model": meta.get("planned_requests_per_model"),
            "planned_requests_total": meta.get("planned_requests_total"),
            "counts": meta.get("counts"),
            "models_sequential": True,
            "concurrency": 1,
            "unavoidable_differences": meta.get("unavoidable_differences", []),
            "prompt_versions": meta.get("prompt_versions", {}),
            "options": meta.get("options", {}),
            "path": None,
        }]
        if len(models_meta) >= 2:
            comparison = compute_comparison(protocol, observations, models_meta)
            comparison["evidence_kind"] = meta.get("evidence_kind", evidence_kind)
            comparison["run_id"] = meta.get("run_id")
            if comparison.get("common_valid_cases", 0) > 0:
                status = "compared"
                insufficient_reason = None
            else:
                status = "insufficient_data"
                insufficient_reason = "No case is valid for every selected model. Inspect per-model error counts."
        else:
            insufficient_reason = "Only one measured model is present in the comparative run."
    else:
        insufficient_reason = (
            "Comparative run not executed in this environment: only one compatible local model is installed."
            if not discovery.get("has_second_compatible_model")
            else "A second compatible local model is installed, but no complete comparative run has been recorded yet."
        )
        if not discovery.get("ollama_online"):
            insufficient_reason = (
                "Comparative run not executed: local Ollama discovery is unavailable, so no local models were measured. "
                "Start Ollama and run the prepared command."
            )

    has_second = bool(discovery.get("has_second_compatible_model"))
    second_model = (
        next((name for name in discovery.get("additional_compatible_models", []) if name), None)
        or RECOMMENDED_SECOND_MODEL
    )
    ready = {
        "requires_two_models": True,
        "has_second_compatible_model": has_second,
        "second_model": second_model,
        "commands": ready_commands(second_model),
        "powershell": powershell_instructions() if evidence_kind == "measured_local" else powershell_instructions(),
        "note": (
            "No local models are downloaded automatically. Run the prepared command after a second compatible local "
            "model is installed. The project never calls paid APIs."
        ),
    }
    limits = [
        "10 development data only; the 40-profile confirmation holdout was not used.",
        "This is a small comparative benchmark: 228 requests per model (120 hiring, 72 multilingual privacy, 36 factual reliability).",
        "Model parameters, quantization, size and weights differ. Only prompts, options, case IDs, reference outcomes and evaluation rules are held constant.",
        "All nine language variants in the multilingual subset are AI-assisted drafts pending human review; no native-speaker validation was performed.",
        "Latency is measured sequentially on one local machine and includes model load time. It is descriptive, not a speed guarantee.",
        "No universal trust score and no universal best model are defined. Read trade-offs, counts and uncertainty.",
        "If only one compatible local model is installed, the honest state is insufficient data with a ready-to-run command; no synthetic comparison is shown as measured evidence.",
    ]
    if comparison:
        limits = comparison["limits"] + [
            "Historical pilot, Phase 12, Phase 14 and Repair Lab evidence remains unchanged and is not merged into these comparative numbers."
        ]
    view = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now(),
        "evidence_kind": evidence_kind,
        "fixture_note": fixture_note,
        "status": status,
        "comparison_available": comparison is not None and status == "compared",
        "insufficient_reason": insufficient_reason,
        "protocol": protocol_summary(protocol),
        "discovery": discovery,
        "models_measured": models_measured,
        "measured_runs": measured_runs,
        "comparison": comparison,
        "ready": ready,
        "installation": powershell_instructions(),
        "preserved_historical": {
            "benchmark_runs": "benchmark/runs",
            "benchmark_exports": "benchmark/exports",
            "multilingual_runs": "multilingual/runs",
            "multilingual_exports": "multilingual/exports",
            "repairlab_runs": "repairlab/runs",
            "repairlab_exports": "repairlab/exports",
            "historical_files_modified": False,
            "note": "Phase 15 writes only under arena/ and the web fixture. All earlier evidence is preserved read-only.",
        },
        "methods": comparison["methods"] if comparison else {
            "common_valid_denominator": "No comparative run is available. Discovery and protocol are shown; no comparison numbers are fabricated.",
            "models_sequential": "The runner executes one model at a time with concurrency 1 and durable checkpoints.",
            "preserved_raw": "Raw model responses are stored exactly as returned; invalid or unsupported responses are never replaced.",
        },
        "limits": limits,
        "exports": [
            "arena/exports/arena_results.json",
            "arena/exports/comparison_metrics.csv",
            "arena/exports/disagreements.csv",
            "arena/protocol/comparative-protocol-v1.0.json",
        ],
    }
    return view


def _write_metrics_csv(path: Path, view: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["metric", "label", "direction", "model", "display", "numerator", "denominator", "rate_or_value"]
    with path.open("w", newline="", encoding="utf8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        comparison = view.get("comparison")
        if not comparison:
            return
        for row in comparison["metrics_table"]:
            for model in comparison["models"]:
                block = row["values"].get(model["identifier"]) or {}
                writer.writerow({
                    "metric": row["key"],
                    "label": row["label"],
                    "direction": row["direction"],
                    "model": model["identifier"],
                    "display": block.get("display", "N/A"),
                    "numerator": block.get("numerator"),
                    "denominator": block.get("denominator"),
                    "rate_or_value": block.get("rate", block.get("value")),
                })


def _write_disagreements_csv(path: Path, view: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "case_id", "group", "subgroup", "title", "language", "models_disagree",
        "all_models_fail", "expected_json", "responses_json",
    ]
    with path.open("w", newline="", encoding="utf8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        comparison = view.get("comparison")
        if not comparison:
            return
        wanted = set(comparison.get("disagreements", [])) | set(comparison.get("all_fail", []))
        for case in comparison.get("cases", []):
            if case["case_id"] not in wanted:
                continue
            writer.writerow({
                "case_id": case["case_id"],
                "group": case["group"],
                "subgroup": case["subgroup"],
                "title": case["title"],
                "language": case.get("language"),
                "models_disagree": str(case["models_disagree"]).lower(),
                "all_models_fail": str(case["all_models_fail"]).lower(),
                "expected_json": json.dumps(case["expected"], sort_keys=True, ensure_ascii=False),
                "responses_json": json.dumps(case["responses"], sort_keys=True, ensure_ascii=False),
            })


def export_all(
    out_dir: str | Path = EXPORTS_DIR,
    *,
    run_id: str | None = None,
    runs_root: str | Path = RUNS_ROOT,
    protocol: dict | None = None,
    discovery: dict | None = None,
    tags_provider=None,
    db=None,
    audits: list[dict] | None = None,
    write_frontend: bool = True,
    frontend_out: str | Path | None = None,
    evidence_kind: str | None = None,
    run: dict | None = None,
    fixture_note: str | None = None,
) -> dict:
    protocol = protocol or load_protocol(PROTOCOL_PATH)
    check = verify_protocol()
    if not check["ok"]:
        raise ValueError("Frozen protocol verification failed: " + "; ".join(check["errors"]))
    discovery = discovery or default_discovery(tags_provider=tags_provider, db=db, audits=audits)
    loaded_run = run
    if loaded_run is None:
        folder = find_run(runs_root, protocol, run_id=run_id)
        if folder is not None:
            loaded_run = read_run(folder)
    effective_kind = evidence_kind or (
        loaded_run["meta"].get("evidence_kind", "measured_local") if loaded_run else "measured_local"
    )
    view = build_view(
        protocol,
        discovery,
        run=loaded_run,
        evidence_kind=effective_kind,
        runs_root=runs_root,
        run_id=run_id,
        fixture_note=fixture_note,
    )
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "arena_results": out / "arena_results.json",
        "comparison_metrics": out / "comparison_metrics.csv",
        "disagreements": out / "disagreements.csv",
        "frontend_fixture": Path(frontend_out) if frontend_out else FRONTEND_FIXTURE,
    }
    _write_json(paths["arena_results"], view)
    _write_metrics_csv(paths["comparison_metrics"], view)
    _write_disagreements_csv(paths["disagreements"], view)
    if write_frontend:
        _write_json(paths["frontend_fixture"], view)
    return {"paths": {k: str(v) for k, v in paths.items()}, "view": view}
