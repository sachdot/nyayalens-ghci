"""Read models and exports. Everything is derived from stored discovery evidence."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime

from storage.database import digest
from . import DISCLAIMER, ENGINE_VERSION, store
from .relations import FINDINGS, compare, evaluate, stability, violations
from .transforms import CATEGORIES, RELATIONS, TRANSFORM_BY_ID, catalogue, catalogue_digest


def describe(db, row) -> dict:
    return dict(
        id=row["id"], kind=row["kind"], name=row["name"], parent_run=row["parent_run"],
        parent_node=row["parent_node"], origin=row["origin"],
        mode="simulation" if row["origin"] == "mock" else "real", model=row["model"], digest=row["digest"],
        config=json.loads(row["config"]), fingerprint=row["fingerprint"], state=row["state"],
        stop_reason=row["stop_reason"], created=row["created"], started=row["started"], ended=row["ended"],
        max_requests=row["max_requests"],
        processed=db.execute("SELECT count(*) FROM discovery_observations WHERE run_id=?",
                             (row["id"],)).fetchone()[0],
        classification="exploratory", official_benchmark=False)


def listing(db, *, testing=False) -> list[dict]:
    return [describe(db, r) for r in db.execute(
        "SELECT * FROM discovery_runs WHERE ? OR origin!='mock' ORDER BY rowid DESC", (testing,))]


def _progress(row, seen) -> dict:
    counts = {s: sum(o["status"] == s for o in seen) for s in ("valid", "invalid", "failed")}
    latencies = [o["latency_s"] for o in seen if o.get("latency_s") is not None]
    mean = sum(latencies) / len(latencies) if latencies else None
    remaining = row["max_requests"] - len(seen)
    last = seen[-1]["recorded"] if seen else row["started"]
    elapsed = None
    if row["started"] and last:
        begin, end = (datetime.fromisoformat(t.replace("Z", "+00:00")) for t in (row["started"], row["ended"] or last))
        elapsed = round((end - begin).total_seconds(), 2)
    return dict(
        limit=row["max_requests"], processed=len(seen), remaining=remaining, **counts,
        percentage=round(100 * len(seen) / row["max_requests"], 1),
        exact_repeats=sum(o["role"] == "exact_repeat" for o in seen),
        transport_retries=sum(len(o.get("retries") or []) for o in seen),
        elapsed_s=elapsed, mean_latency_s=round(mean, 3) if mean is not None else None,
        # An upper bound: the search stops early when no candidates remain.
        max_remaining_s=round(mean * remaining, 1) if mean is not None and row["state"] not in store.TERMINAL else None,
        current=json.loads(row["current"]) if row["current"] else None)


def _heatmap(config, listed, verdicts) -> dict:
    """Single-step tests only, so each failure is attributable to exactly one transformation."""
    known = {c["id"]: c for c in catalogue()["cases"]}
    single = [n for n in listed if n["depth"] == 1]
    rows = []
    for category in (c for c in CATEGORIES if c in config["categories"]):
        cells = []
        for case in config["cases"]:
            here = [n for n in single if n["category"] == category and n["case_id"] == case]
            done = [n for n in here if verdicts[n["id"]]["holds"] is not None]
            failed = [n["id"] for n in done if verdicts[n["id"]]["revealed"]]
            cells.append(dict(
                case_id=case, tested=len(done), failed=len(failed), nodes=failed or [n["id"] for n in here],
                applicable=sum(TRANSFORM_BY_ID[t].category == category for t in known[case]["transforms"])))
        group = [verdicts[n["id"]] for n in single if n["category"] == category]
        rows.append(dict(category=category, label=CATEGORIES[category], cells=cells, findings={
            code: sum(any(f["code"] == code for f in v["findings"]) for v in group) for code in FINDINGS}))
    return dict(cases=[dict(id=c, title=known[c]["title"]) for c in config["cases"]], rows=rows,
                finding_labels=FINDINGS, scope="Single-transformation tests. Chained tests are excluded "
                "because their failures cannot be attributed to one change.")


def _summary(listed, verdicts) -> dict:
    roots = [n for n in listed if not n["depth"]]
    tested = [n for n in listed if n["depth"] and verdicts[n["id"]]["holds"] is not None]
    failed = [n for n in tested if verdicts[n["id"]]["revealed"]]
    return dict(
        originals=len(roots),
        original_violations=sum(any(f["code"] != "REPEAT_INSTABILITY" for f in verdicts[n["id"]]["findings"]) for n in roots),
        unstable_originals=sum(verdicts[n["id"]]["stability"]["unstable"] for n in roots),
        tested=len(tested), failed=len(failed),
        single_step=dict(tested=sum(n["depth"] == 1 for n in tested), failed=sum(n["depth"] == 1 for n in failed)),
        evidence={k: sum(verdicts[n["id"]]["evidence"] == k for n in failed)
                  for k in ("reproduced", "single_observation", "unstable", "confounded")},
        findings={code: sum(any(f["code"] == code for f in verdicts[n["id"]]["findings"]) for n in listed)
                  for code in FINDINGS})


def _reproduction(listed, seen) -> dict:
    """Pair the k-th original with the k-th transformed observation."""
    by_node = {n["id"]: [o for o in seen if o["node_id"] == n["id"]] for n in listed}
    root, target = listed[0], listed[-1]
    if root is target:
        usable = [o for o in by_node[root["id"]] if o["status"] == "valid"]
        hits = sum(bool(violations(root["family"], root["expected"], o["output"])) for o in usable)
        rule = "Original output violates the reference policy"
    else:
        checks = [compare(target["family"], target["relation"], (root["expected"], a), (target["expected"], b))
                  for a, b in zip(by_node[root["id"]], by_node[target["id"]])]
        usable = [c for c in checks if c["holds"] is not None]
        hits = sum(c["holds"] is False for c in usable)
        rule = "Transformed output breaks the expected relation to its paired original"
    return dict(reproduced=hits, comparable=len(usable), rule=rule,
                original=stability(by_node[root["id"]]),
                transformed=None if root is target else stability(by_node[target["id"]]))


def detail(db, uid) -> dict:
    row = store.get(db, uid)
    config, listed, seen = json.loads(row["config"]), store.nodes(db, uid), store.observations(db, uid)
    verdicts = evaluate(listed, seen)
    exploring = row["kind"] == "exploration"
    return dict(
        run=describe(db, row), progress=_progress(row, seen), summary=_summary(listed, verdicts),
        heatmap=_heatmap(config, listed, verdicts) if exploring else None,
        nodes=[dict(n, relation_rule=RELATIONS[n["relation"]], evaluation=verdicts[n["id"]],
                    observations=[o for o in seen if o["node_id"] == n["id"]]) for n in listed],
        reproduction=None if exploring else _reproduction(listed, seen),
        reproductions=[dict(
            describe(db, r), result=_reproduction(store.nodes(db, r["id"]), store.observations(db, r["id"])))
            for r in db.execute("SELECT * FROM discovery_runs WHERE parent_run=? ORDER BY rowid DESC", (uid,))],
        disclaimer=DISCLAIMER)


EXPORTS = dict(json="application/json", jsonl="application/x-ndjson", csv="text/csv")
COLUMNS = ("run_id", "classification", "model", "digest", "node_id", "parent_id", "case_id", "depth",
           "category", "transform", "relation", "status", "evidence", "effect", "finding_codes",
           "finding_details", "expected", "observed", "requests", "distinct_outputs", "review_status", "prompt")


def _safe(value):
    """Neutralize spreadsheet formulas, matching the audit CSV exports."""
    return "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value


def export(db, uid, fmt) -> str:
    data = detail(db, uid)
    run = data["run"]
    if fmt == "jsonl":
        return "".join(json.dumps(dict(
            run_id=uid, classification="exploratory", model=run["model"], digest=run["digest"],
            node_id=n["id"], prompt=n["prompt"], expected=n["expected"], observation=o), ensure_ascii=False) + "\n"
            for o, n in sorted(((o, n) for n in data["nodes"] for o in n["observations"]), key=lambda p: p[0]["seq"]))
    if fmt == "csv":
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(COLUMNS)
        for n in data["nodes"]:
            v, seen = n["evaluation"], n["observations"]
            writer.writerow([_safe(x) for x in (
                uid, "exploratory", run["model"], run["digest"], n["id"], n["parent_id"], n["case_id"], n["depth"],
                n["category"], n["transform"], n["relation"], v["status"], v["evidence"], v["effect"],
                "|".join(sorted({f["code"] for f in v["findings"]})), "; ".join(f["detail"] for f in v["findings"]),
                json.dumps(n["expected"]), json.dumps(seen[0]["output"]) if seen else "", len(seen),
                v["stability"]["distinct"], n["review_status"], n["prompt"])])
        return stream.getvalue()
    evidence = dict(data, reproductions=[detail(db, r["id"]) for r in data["reproductions"]])
    return json.dumps(dict(
        schema_version="discovery-evidence-v1", engine_version=ENGINE_VERSION, catalogue_digest=catalogue_digest(),
        classification="exploratory", official_benchmark=False, disclaimer=DISCLAIMER, evidence=evidence,
        integrity=dict(algorithm="sha256", covers="evidence as JSON with sorted keys",
                       value=digest(evidence))), indent=2, ensure_ascii=False)
