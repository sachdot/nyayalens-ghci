import json
import re
from datetime import datetime
from pathlib import Path

from evaluation.prompt_templates import OPTIONS, plan
from evaluation.response_validator import unique, validate

ROOT = Path(__file__).resolve().parents[1]


def load(run, root=ROOT):
    if not re.fullmatch("run_[0-9a-f]{32}", run):
        raise ValueError("Invalid run identifier")
    folder = root / "runs" / run
    manifest = json.loads((folder / "manifest.json").read_text(), object_pairs_hook=unique)
    jobs = {j["id"]: j for j in plan("pilot")}
    required = dict(run_id=run, source="local", mode="pilot", suite="controlled-v2",
                    planned=len(jobs), dataset="pilot-eight", template="pilot-v1",
                    options=OPTIONS, stream=False, concurrency=1, timeout_s=180, max_retries=1)
    if (any(json.dumps(manifest.get(k), sort_keys=True) != json.dumps(v, sort_keys=True)
            for k, v in required.items())
            or not re.fullmatch("[a-f0-9]{64}", manifest["digest"])
            or not re.fullmatch(r"[\w.:-]+", manifest["model"])
            or not datetime.fromisoformat(manifest["started"]).tzinfo):
        raise ValueError("Invalid manifest or unsupported origin")
    rows = {k: dict(**v, status="missing", output=None) for k,v in jobs.items()}
    issues = []
    for line in (folder / "observations.jsonl").read_text(encoding="utf8").splitlines():
        record = json.loads(line, object_pairs_hook=unique)
        key = record["id"]
        if key not in jobs or rows[key]["status"] != "missing":
            raise ValueError("Unexpected or duplicate observation")
        if any(json.dumps(record.get(k), sort_keys=True) != json.dumps(v, sort_keys=True)
               for k,v in jobs[key].items()):
            raise ValueError("Template/reference mismatch " + key)
        row = rows[key]
        status = record["status"]
        if status not in ("valid","invalid","failed"):
            raise ValueError("Unknown status")
        row["status"] = status
        if status == "valid":
            try:
                row["output"] = validate(row["family"], json.dumps(record["output"]))
            except (KeyError, ValueError):
                row["status"] = "invalid"
                issues.append("Invalid schema " + key)
        elif record.get("output") is not None:
            issues.append("Unexpected output " + key)
        if "scenario_family" in record:
            row["cluster"] = str(record["scenario_family"])
    counts = {s: sum(r["status"] == s for r in rows.values())
              for s in ("valid","invalid","failed","missing")}
    counts["completed"] = len(rows) - counts["missing"]
    summary = folder / "summary.json"
    try:
        saved = json.loads(summary.read_text(encoding="utf8"), object_pairs_hook=unique)
        if not isinstance(saved, dict):
            raise ValueError
    except (OSError, ValueError):
        saved = {}
        issues.append("Summary missing or unreadable. Counts reconstructed from observations.")
    for k,v in counts.items():
        if k != "missing" and (type(saved.get(k)) is not int or saved[k] != v):
            issues.append("Summary mismatch or absent: " + k)
    if saved.get("state") != "complete" or counts["missing"] or counts["failed"]:
        issues.append("Incomplete or failed execution")
    return rows, dict(comparison={k: {"recorded": saved.get(k) if type(saved.get(k)) is int else None,
                                      "reconstructed": v} for k,v in counts.items() if k != "missing"},
                      run_id=run, model=manifest["model"], digest=manifest["digest"],
                      started=manifest["started"], origin="local replay", counts=counts, issues=issues)
