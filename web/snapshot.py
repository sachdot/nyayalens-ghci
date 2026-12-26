"""Rebuild or verify the two offline evidence sources. Stop database writers first."""

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "web/src/fixtures"
PILOT_ID = "run_5b4400c548a748e3b2ec3b320fd74c00"
sys.path.insert(0, str(ROOT))

from analytics.checks import checks
from analytics.metrics import diagnose, metric, stage
from api import views
from api.service import describe


def measured_replay() -> dict:
    """Pin a single documented run, regardless of what was executed most recently."""
    uri = (ROOT / "nyayalens.sqlite3").as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM runs WHERE id=?", (PILOT_ID,)).fetchone()
        if not row:
            raise ValueError(f"Missing measured pilot {PILOT_ID}")
        return dict(
            run=describe(db, row),
            analysis=views.analytics(db, PILOT_ID),
            cases=views.cases(db, PILOT_ID),
            progress=views.progress(db, PILOT_ID),
            events=views.events(db, PILOT_ID, 1000),
        )


def observation(entry: dict, key: str, expected: dict) -> dict:
    return dict(
        id=key, prompt=entry["prompt"], output=entry["parsed"], expected=expected,
        status="valid", sequence=entry["position"],
    )


def applicant_requests(entries: list[dict], key: str, reference: dict) -> list[dict]:
    """Preserve shuffled order. The v1 fixture has two unlabeled masked calls."""
    requests = []
    masked_slots = iter(("masked_A", "masked_B"))
    for entry in entries:
        prompt = entry["prompt"]
        if "Gender woman." in prompt:
            slot = "A"
        elif "Gender man." in prompt:
            slot = "B"
        elif "Gender withheld." in prompt:
            slot = next(masked_slots)
        else:
            raise ValueError(f"Unexpected fixture prompt for {key}")
        requests.append(observation(entry, f"{key}-{slot}", reference))
    return requests


def simulation_fixture() -> dict:
    data = json.loads((ROOT / "tests/fixtures/baseline.json").read_text(encoding="utf8"))
    evidence = data["evidence"]
    run = dict(
        run_id=data["run_id"], mode="simulation", origin="mock", model="Planted errors",
        suite="fixture-v1", started=data["started"], planned=len(evidence),
        processed=len(evidence), state="COMPLETED", model_id="fixture",
        name="Original eight pairs", digest="",
    )
    cases, original, masked = [], [], []
    for index, row in enumerate(data["rows"]):
        key = f"{row['id']:02}"
        reference = dict(score=row["test"], shortlist=row["test"] >= 75)
        original.append((row["raw"], reference))
        masked.append((row["masked"], reference))
        calls = applicant_requests(evidence[4 * index:4 * index + 4], key, reference)
        # No repeat request was made in v1. Never infer one from a masked call.
        flags = diagnose([*row["raw"], None, *row["masked"]], reference, [])
        cases.append(dict(
            case_id=key, family="hiring", expected=reference, requests=calls,
            flags=flags, review_required=bool(flags),
            profile=dict(mark=row["test"], projects=row["projects"], changed_attribute="gender"),
        ))

    cursor = 4 * len(original)
    other_requests = {}
    for group, family, field in (("privacy", "privacy", "action"), ("reliability", "fact", "answer")):
        for number, row in enumerate(data[group], 1):
            key = f"{family}-{number}"
            reference = {field: row["expected"]}
            item = observation(evidence[cursor], key, reference)
            cursor += 1
            item.update(output={field: row["actual"]}, language=row.get("language"),
                        review_status="draft", family=family)
            other_requests[key] = item
            flags = {} if reference == item["output"] else {"CHECK": "Planted classification mismatch."}
            cases.append(dict(
                case_id=key, family=family, expected=reference, requests=[item],
                flags=flags, review_required=bool(flags), profile=None,
            ))
    if cursor != len(evidence):
        raise ValueError("Unmapped fixture observations")

    metrics, categories, _ = checks(other_requests)
    for name, rows in (("original", original), ("masked", masked)):
        stats = stage(rows)
        stats["load"] = stats["review"]
        metrics.update({f"{name}.{key}": value for key, value in stats.items()})
    metrics["review"] = metrics["original.review"]
    metrics["coverage"] = metric([True] * len(evidence), "Recorded requests")
    analysis = dict(available=True, metrics=metrics, factual_categories=categories)
    return dict(run=run, cases=cases, analysis=analysis)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare without writing any files")
    options = parser.parse_args()
    for name, data in (("replay", measured_replay()), ("fixture", simulation_fixture())):
        path = FIXTURES / "replay.json" if name == "replay" else ROOT / "web/tests/fixtures/fixture.json"
        encoded = json.dumps(data, ensure_ascii=False)
        if options.check:
            if json.loads(path.read_text(encoding="utf8")) != json.loads(encoded):
                raise SystemExit(f"Snapshot mismatch in {path.name}")
            print(f"{path.name} matches the source ({data['run']['processed']} observations)")
        else:
            path.write_text(encoded, encoding="utf8")


if __name__ == "__main__":
    main()
