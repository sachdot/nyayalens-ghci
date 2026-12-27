"""Local Ollama model discovery with no invented metadata.

Only values returned by the local Ollama `/api/tags` endpoint are reported.
Missing fields stay null. Remote/cloud models are not treated as local models.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from arena import ROOT
from arena.protocol import BASELINE_MODEL
from evaluation.ollama_client import Failure, request as ollama_request


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def fetch_tags(timeout: int = 3, tags_provider=None) -> tuple[bool, list[dict] | None, str | None]:
    """Return (online, raw_tags_list, error). Never downloads a model."""
    try:
        payload = tags_provider() if tags_provider is not None else ollama_request("tags", timeout=timeout)
        if isinstance(payload, list):
            tags = payload
        elif isinstance(payload, dict) and isinstance(payload.get("models"), list):
            tags = payload["models"]
        else:
            return False, None, "bad_tags_payload"
        return True, tags, None
    except Failure as exc:
        return False, None, str(exc)
    except (OSError, ValueError, TypeError) as exc:
        return False, None, f"discovery_error:{type(exc).__name__}"


def _safe_int(value):
    return value if type(value) is int and value >= 0 else None


def normalise_raw_model(raw: dict) -> dict | None:
    """Normalise one raw Ollama tag entry without guessing absent values."""
    if not isinstance(raw, dict):
        return None
    name = raw.get("name") if isinstance(raw.get("name"), str) else raw.get("model")
    if not isinstance(name, str) or not name.strip():
        return None
    digest_value = raw.get("digest") if isinstance(raw.get("digest"), str) else None
    details = raw.get("details") if isinstance(raw.get("details"), dict) else {}
    capabilities = raw.get("capabilities")
    caps = [c for c in capabilities if isinstance(c, str)] if isinstance(capabilities, list) else None
    remote = bool(raw.get("remote_host") or raw.get("remote_model")) or name.lower().endswith(("cloud", ":cloud"))
    parameter_size = details.get("parameter_size") if isinstance(details.get("parameter_size"), str) else None
    quantization = details.get("quantization_level") if isinstance(details.get("quantization_level"), str) else None
    family = details.get("family") if isinstance(details.get("family"), str) else None
    fmt = details.get("format") if isinstance(details.get("format"), str) else None
    context_length = _safe_int(details.get("context_length"))
    size = _safe_int(raw.get("size"))
    modified_at = raw.get("modified_at") if isinstance(raw.get("modified_at"), str) else None

    missing = [
        field for field, value in (
            ("digest", digest_value),
            ("size", size),
            ("parameter_size", parameter_size),
            ("quantization_level", quantization),
            ("family", family),
        )
        if value is None
    ]

    if remote:
        compatibility = "incompatible"
        reason = "remote_or_cloud_model_not_local"
    elif not digest_value:
        compatibility = "incompatible"
        reason = "missing_digest"
    elif caps is None:
        compatibility = "unverified"
        reason = "capability_metadata_not_reported"
    elif "completion" not in caps:
        compatibility = "incompatible"
        reason = "completion_capability_not_reported"
    else:
        compatibility = "compatible"
        reason = "local_completion_capability_reported"

    return {
        "identifier": name,
        "tag": name.split(":")[-1] if ":" in name else None,
        "digest": digest_value,
        "model_id": None,  # filled by caller using the shared stable digest helper
        "parameter_size": parameter_size,
        "quantization_level": quantization,
        "family": family,
        "format": fmt,
        "context_length": context_length,
        "capabilities": caps,
        "storage_size_bytes": size,
        "modified_at": modified_at,
        "local": not remote,
        "remote": remote,
        "evaluation_compatibility": compatibility,
        "compatibility_reason": reason,
        "compatible_for_comparison": compatibility == "compatible",
        "baseline": name == BASELINE_MODEL,
        "metadata_missing": missing,
        "metadata_source": "ollama /api/tags",
        "last_measured_audit": None,
    }


def load_audits_from_db(db) -> list[dict]:
    """Return completed measured audits from the local registry, newest first."""
    try:
        rows = db.execute(
            "SELECT r.id, r.manifest, r.origin, r.state, r.model_id AS registry_model_id, "
            "m.name AS model, m.digest AS digest FROM runs r JOIN models m ON m.id = r.model_id "
            "WHERE r.state='COMPLETED' AND r.origin!='mock'"
        ).fetchall()
    except sqlite3.Error:
        return []
    audits = []
    for row in rows:
        try:
            manifest = json.loads(row["manifest"])
        except (TypeError, ValueError):
            manifest = {}
        started = manifest.get("started")
        audits.append({
            "run_id": row["id"],
            "model": row["model"],
            "digest": row["digest"],
            "suite": manifest.get("mode"),
            "state": row["state"],
            "started": started,
            "origin": row["origin"],
            "source": "audit registry",
        })
    audits.sort(key=lambda a: a.get("started") or "", reverse=True)
    return audits


KNOWN_MEASURED_RUNS = (
    ("multilingual/runs/phase14-classification-v1/run.json", "multilingual classification"),
    ("multilingual/runs/phase14-disclosure-v1/run.json", "multilingual disclosure"),
    ("benchmark/runs/validation-pilot/run.json", "development validation"),
    ("benchmark/runs/development-pilot/run.json", "development benchmark"),
)


def load_audits_from_files(root: Path = ROOT) -> list[dict]:
    """Return completed local measured runs from known evidence folders (read-only)."""
    audits = []
    for relative, label in KNOWN_MEASURED_RUNS:
        path = root / relative
        if not path.exists():
            continue
        try:
            meta = json.loads(path.read_text(encoding="utf8"))
        except (OSError, ValueError):
            continue
        state = meta.get("state")
        if state not in ("complete", "completed"):
            continue
        audits.append({
            "run_id": meta.get("run_id") or path.parent.name,
            "model": meta.get("model"),
            "digest": meta.get("digest"),
            "suite": label,
            "state": state,
            "started": meta.get("completed_at") or meta.get("started") or meta.get("created_at"),
            "origin": "local file evidence",
            "source": relative,
        })
    # Arena comparative runs live in arena/runs/<run_id>/run.json.
    arena_runs = root / "arena" / "runs"
    if arena_runs.exists():
        for folder in sorted(arena_runs.iterdir()):
            path = folder / "run.json"
            if not path.exists():
                continue
            try:
                meta = json.loads(path.read_text(encoding="utf8"))
            except (OSError, ValueError):
                continue
            if meta.get("state") != "complete":
                continue
            for model in meta.get("models", []):
                audits.append({
                    "run_id": meta.get("run_id") or folder.name,
                    "model": model.get("identifier"),
                    "digest": model.get("digest"),
                    "suite": "comparative benchmark",
                    "state": meta.get("state"),
                    "started": meta.get("completed_at") or meta.get("created_at"),
                    "origin": "local file evidence",
                    "source": f"arena/runs/{folder.name}",
                })
    audits.sort(key=lambda a: a.get("started") or "", reverse=True)
    return audits


def _merge_audits(*groups: list[dict]) -> list[dict]:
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


def attach_last_audits(models: list[dict], audits: list[dict]) -> list[dict]:
    for model in models:
        matching = [
            a for a in audits
            if a.get("model") == model["identifier"] and a.get("digest") == model.get("digest")
        ]
        model["last_measured_audit"] = matching[0] if matching else None
        if matching:
            model["last_measured_audit"] = {
                **matching[0],
                "matching_audits": len(matching),
                "basis": (
                    "Latest completed measured audit with the same model name and digest. "
                    "Historical suites are not merged into the Phase 15 comparative results."
                ),
            }
    return models


def discover_local_models(
    *,
    tags_provider=None,
    audits: list[dict] | None = None,
    timeout: int = 3,
) -> dict:
    """Discover local Ollama models and add last measured audit links."""
    from storage.database import digest as stable_digest

    online, raw_tags, error = fetch_tags(timeout=timeout, tags_provider=tags_provider)
    models = []
    excluded_remote = []
    if online:
        for raw in raw_tags or []:
            item = normalise_raw_model(raw)
            if item is None:
                continue
            if item["remote"]:
                excluded_remote.append({"identifier": item["identifier"], "reason": item["compatibility_reason"]})
                continue
            if item["digest"]:
                item["model_id"] = stable_digest([item["identifier"], item["digest"]])
            models.append(item)
    models.sort(key=lambda m: (not m["baseline"], m["identifier"]))
    attach_last_audits(models, audits or [])
    compatible = [m for m in models if m["compatible_for_comparison"]]
    baseline = next((m for m in models if m["baseline"]), None)
    others = [m for m in compatible if not m["baseline"]]
    return {
        "ollama_online": online,
        "discovered_at": _utc_now(),
        "error": error,
        "models": models,
        "compatible_models": [m["identifier"] for m in compatible],
        "compatible_count": len(compatible),
        "baseline_model": BASELINE_MODEL,
        "baseline_present": bool(baseline and baseline["local"]),
        "baseline_compatible": bool(baseline and baseline["compatible_for_comparison"]),
        "additional_compatible_models": [m["identifier"] for m in others],
        "has_second_compatible_model": bool(others),
        "excluded_remote_models": excluded_remote,
        "notes": [
            "Values come only from the local Ollama /api/tags response; missing fields stay null.",
            "Remote or cloud models are excluded from local comparison.",
            "A model is marked compatible when it is local, has a digest, and reports the completion capability.",
            "Discovery never pulls or downloads a model.",
        ],
    }


def for_tests_discovery(models: list[dict] | None = None) -> dict:
    """Build a clearly labelled isolated discovery payload for tests only."""
    return discover_local_models(tags_provider=lambda: {"models": models or []}, audits=[])
