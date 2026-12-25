import json
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .ollama_client import Failure, discover, generate
from .prompt_templates import OPTIONS, plan

ROOT = Path(__file__).resolve().parents[1] / "runs"


def run(mode, model, root=ROOT):
    start = time.monotonic()
    jobs = plan(mode)
    folder = root / ("run_" + uuid4().hex)
    folder.mkdir(parents=True)
    print(folder, flush=True)
    manifest = dict(run_id=folder.name, started=datetime.now(timezone.utc).isoformat(),
                    mode=mode, source="local", model=model, digest=None, options=OPTIONS,
                    stream=False, concurrency=1, timeout_s=180, max_retries=1,
                    suite="controlled-v2", template="pilot-v1", dataset="pilot-eight",
                    planned=len(jobs))
    counts = dict(completed=0, valid=0, invalid=0, failed=0, state="interrupted")

    def save(name, data):
        (folder / name).write_text(json.dumps(data, indent=2), encoding="utf8")

    save("manifest.json", manifest)
    with (folder / "observations.jsonl").open("x", encoding="utf8") as observations, \
         (folder / "errors.jsonl").open("x", encoding="utf8") as errors:
        try:
            manifest["digest"] = discover(model)[model]
            save("manifest.json", manifest)
            for job in jobs:
                row = dict(**job, **generate(model, job))
                observations.write(json.dumps(row) + "\n")
                observations.flush()
                counts[row["status"]] += 1
                counts["completed"] += 1
                if row["status"] != "valid":
                    errors.write(json.dumps(dict(id=row["id"], reason=row["reason"])) + "\n")
                    errors.flush()
                print(f"[{counts['completed']:02}/{len(jobs)}] {row['id']} {row['status']} "
                      f"{row['latency_s']}s invalid={counts['invalid']} failed={counts['failed']} "
                      f"elapsed={time.monotonic()-start:.2f}s", flush=True)
            counts["state"] = "complete" if not counts["failed"] else "with_failures"
        except Failure as exc:
            counts.update(state="failed", reason=str(exc))
            errors.write(json.dumps({"reason": str(exc)}) + "\n")
        finally:
            counts["elapsed_s"] = round(time.monotonic() - start, 4)
            save("summary.json", counts)
    print(counts)
    return counts
