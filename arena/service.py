"""Live Model Arena view for the local API.

The view uses local Ollama discovery (read-only /api/tags) and already stored
comparative runs. It never executes inference on a GET request.
"""
from __future__ import annotations

from arena.discovery import discover_local_models, load_audits_from_db, load_audits_from_files
from arena.export import _merge_audits, build_view, find_run
from arena.protocol import PROTOCOL_PATH, ProtocolError, load_protocol
from arena.runner import RUNS_ROOT, read_run


def live_view(db, engine) -> dict:
    try:
        protocol = load_protocol(PROTOCOL_PATH)
    except ProtocolError:
        return {
            "schema_version": "phase15-arena-v1",
            "status": "protocol_missing",
            "comparison_available": False,
            "insufficient_reason": "Frozen comparative protocol is missing. Run .venv/bin/python -m arena.cli freeze-protocol.",
        }
    audits = _merge_audits(
        load_audits_from_db(db) if db is not None else [],
        load_audits_from_files(),
    )
    if getattr(engine, "testing", False):
        # Isolated tests never contact real Ollama. Use the injected discovery if present.
        tags_provider = engine.discovery if getattr(engine, "discovery", None) is not None else (lambda: [])
        discovery = discover_local_models(tags_provider=tags_provider, audits=audits)
    else:
        discovery = discover_local_models(audits=audits, timeout=2)
    folder = find_run(RUNS_ROOT, protocol)
    run = read_run(folder) if folder is not None else None
    return build_view(protocol, discovery, run=run, evidence_kind="measured_local")
