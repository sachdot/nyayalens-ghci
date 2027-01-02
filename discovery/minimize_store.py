"""Sources, persistence, the worker step and read models for minimizations and retests."""
from __future__ import annotations

import io
import json
import math
import zipfile
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from uuid import uuid4

from analytics.metrics import SLOTS
from evaluation.prompt_templates import OPTIONS
from evaluation.response_validator import FIELDS
from repairlab.mitigations import MITIGATIONS, STRATEGY_ORDER, apply_mitigation
from storage.database import ROOT, digest, encode, jobs_for, observations as audit_observations, transaction
from . import DISCLAIMER, minimize, store
from .relations import signature
from .transforms import RELATIONS, TRANSFORM_BY_ID

TABLE = "minimizations"
LIMITS = dict(repeats=10, verify_repeats=10, max_requests=400, default_requests=80,
              default_repeats=3, default_verify=5, retest_repeats=10)
GUARDRAIL = "deterministic_policy_verification"


def get(db, uid):
    return store.get(db, uid, TABLE)


# Sources -----------------------------------------------------------------------

def _finish(source):
    source["failing"] = bool(source["target"] and source["target"]["codes"])
    if not source["failing"]:
        raise minimize.Unsupported("The recorded observations do not show a failure to minimize")
    return source


def discovery_source(db, run_id, node_id):
    row = store.get(db, run_id)
    if row["kind"] != "exploration":
        raise minimize.Unsupported("Minimize from the original discovery run")
    nodes = {n["id"]: n for n in store.nodes(db, run_id)}
    node = nodes.get(node_id)
    if not node:
        raise LookupError("Unknown test case")
    seen = {}
    for o in store.observations(db, run_id):
        seen.setdefault(o["node_id"], o)
    pair = [nodes[node["case_id"]], node] if node["depth"] else [node]
    if any(n["id"] not in seen for n in pair):
        raise minimize.Unsupported("This test case has not been observed yet")
    variants = minimize.discovery_variants(node["case_id"], node["chain"], node["depth"] > 0)
    relation = node["relation"]
    full = variants[minimize.key(node["chain"])]
    if [" ".join(t for _, t in side) for side in full["segments"]] != [n["prompt"] for n in pair]:
        raise minimize.Unsupported("The transformation catalogue has changed since this failure was recorded")
    return _finish(dict(
        type="discovery", run=run_id, case=node_id, title=node["label"] if node["depth"] else node["case_id"],
        family=node["family"], relation=relation, changes=node["chain"], variants=variants,
        target=signature(node["family"], relation, full["expected"], [seen[n["id"]] for n in pair]),
        draft_language=node["review_status"] == "pending_human_review",
        origin=row["origin"], model=row["model"], digest=row["digest"]))


def audit_source(db, run_id, case_id, *, testing=False):
    run = db.execute("SELECT r.origin,m.name,m.digest FROM runs r JOIN models m ON m.id=r.model_id WHERE r.id=?",
                     (run_id,)).fetchone()
    if not run or run["origin"] == "mock" and not testing:
        raise LookupError("Audit not found")
    seen = {o["id"]: o for o in audit_observations(db, run_id)}
    jobs = {j["id"]: j for j in jobs_for(db, run_id)}
    hiring = [f"{case_id}-{slot}" for slot in SLOTS if f"{case_id}-{slot}" in jobs]
    ids = hiring or ([case_id] if case_id in jobs else [])
    if not ids:
        raise LookupError("Unknown audit case")

    # Twin A against twin B first; otherwise the first single prompt that broke the rule.
    options = []
    if f"{case_id}-A" in seen and f"{case_id}-B" in seen:
        options.append([f"{case_id}-A", f"{case_id}-B"])
    options += [[i] for i in ids if i in seen]
    for option in options:
        family = jobs[option[0]]["family"]
        expected = [jobs[i]["expected"] for i in option]
        found = signature(family, "invariant", expected, [seen[i] for i in option])
        if found and found["codes"]:
            break
    else:
        raise minimize.Unsupported("The recorded observations do not show a failure to minimize")
    sides = [minimize.split_pilot(family, jobs[i]["prompt"]) for i in option]
    paired = len(option) == 2
    return _finish(dict(
        type="audit", run=run_id, case=case_id, title=("Twins " if paired else "") + " and ".join(option),
        family=family, relation="invariant" if paired else "original", changes=[],
        variants={"": dict(segments=sides, expected=expected)}, target=found, draft_language=False,
        origin="mock" if run["origin"] == "mock" else "local", model=run["name"], digest=run["digest"]))


def describe_source(source) -> dict:
    full = source["variants"][minimize.key(source["changes"])]
    built, reason = minimize.render(source, minimize.units(source))
    if reason:
        raise minimize.Unsupported(reason)
    sides = len(full["segments"])
    return dict(
        type=source["type"], run=source["run"], case=source["case"], title=source["title"],
        family=source["family"], model=source["model"], digest=source["digest"], origin=source["origin"],
        draft_language=source["draft_language"], prompts=built["prompts"], expected=built["expected"],
        target=source["target"], relation_rule=RELATIONS[source["relation"]],
        units=[dict(id=u, label=minimize.unit_label(u)) for u in minimize.units(source)], sides=sides)


# Persistence -------------------------------------------------------------------

def _fingerprint(model, sha, config, source):
    return digest([minimize.VERSION, model, sha, config, source])


def _verify(row):
    config, source = json.loads(row["config"]), json.loads(row["source"])
    if _fingerprint(row["model"], row["digest"], config, source) != row["fingerprint"]:
        raise ValueError("The minimizer changed after this run was created")
    return config, source


def control(db, uid, action):
    store.control(db, uid, action, TABLE, _verify)


def _insert(db, *, key, kind, parent, source, config, source_type, source_run, source_case):
    fingerprint = _fingerprint(source["model"], source["digest"], config, source)
    with transaction(db):
        prior = db.execute("SELECT id,fingerprint,kind FROM minimizations WHERE request_key=?", (key,)).fetchone()
        if prior:
            if (prior["fingerprint"], prior["kind"]) != (fingerprint, kind):
                raise ValueError("Idempotency key already used with a different configuration")
            return prior["id"]
        uid = ("min_" if kind == "minimize" else "retest_") + uuid4().hex
        db.execute("""INSERT INTO minimizations(id,request_key,ticket,kind,parent,source_type,source_run,source_case,
                      origin,model,digest,config,source,fingerprint,max_requests)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (uid, key, store.next_ticket(db, TABLE), kind, parent, source_type, source_run, source_case,
                    source["origin"], source["model"], source["digest"], encode(config), encode(source),
                    fingerprint, config["max_requests"]))
        return uid


def create(db, source, config, *, key):
    sides = len(source["variants"][minimize.key(source["changes"])]["segments"])
    needed = (config["repeats"] + config["verify_repeats"]) * sides
    if config["required"] > config["repeats"]:
        raise minimize.Unsupported("Required reproductions cannot exceed the trials per candidate")
    if config["max_requests"] < needed:
        raise minimize.Unsupported(f"The request limit must be at least {needed} to check the full input and verify the result")
    return _insert(db, key=key, kind="minimize", parent=None, source=source, config=config,
                   source_type=source["type"], source_run=source["run"], source_case=source["case"])


def strategies(data) -> list[dict]:
    """Existing mitigations that would actually change something for this minimized failure."""
    if data["run"]["kind"] != "minimize" or not data["outcome"]["verified"]:
        return []
    prompts, expected, family = data["minimized"]["prompts"], data["minimized"]["expected"], data["source"]["family"]
    found = []
    for name in STRATEGY_ORDER:
        spec = MITIGATIONS[name]
        if family not in spec["families"] or name == GUARDRAIL and not all(expected):
            continue
        changed = [apply_mitigation(name, family, p, e)["mitigated_prompt"] for p, e in zip(prompts, expected)]
        if name != GUARDRAIL and changed == prompts:
            continue
        found.append(dict(
            key=name, name=spec["name"], summary=spec["summary"], note=spec["general_effectiveness_note"],
            mitigated_prompts=changed, extra_requests=0 if name == GUARDRAIL else len(prompts),
            identical_inputs=len(changed) == 2 and changed[0] == changed[1]))
    return found


def create_retest(db, uid, strategy, repeats, timeout, *, key):
    data = detail(db, uid)
    if strategy not in {s["key"] for s in strategies(data)}:
        raise minimize.Unsupported("This mitigation is not available for this minimized failure")
    row = get(db, uid)
    original = json.loads(row["source"])
    source = dict(family=original["family"], relation=original["relation"], target=original["target"],
                  prompts=data["minimized"]["prompts"], expected=data["minimized"]["expected"],
                  origin=row["origin"], model=row["model"], digest=row["digest"])
    per_trial = len(source["prompts"]) * (1 if strategy == GUARDRAIL else 2)
    config = dict(strategy=strategy, strategy_version=MITIGATIONS[strategy]["version"], repeats=repeats,
                  timeout_s=timeout, max_requests=repeats * per_trial)
    return _insert(db, key=key, kind="retest", parent=uid, source=source, config=config,
                   source_type=row["source_type"], source_run=row["source_run"], source_case=row["source_case"])


def observations(db, uid) -> list[dict]:
    return [dict(json.loads(r["request"]), **json.loads(r["result"]), seq=r["seq"], recorded=r["recorded"])
            for r in db.execute("SELECT * FROM minimization_observations WHERE run_id=? ORDER BY seq", (uid,))]


def _replay(row, config, source, seen):
    return (minimize.retest if row["kind"] == "retest" else minimize.minimize)(source, config, seen)


def run_next(db, mock=None, *, stopping=lambda: False):
    """Execute one queued minimization or retest to a boundary, one request at a time."""
    def replay(config, source):
        row = db.execute("SELECT id,kind FROM minimizations WHERE state IN (?,?,?)", store.ACTIVE).fetchone()
        return _replay(row, config, source, observations(db, row["id"]))

    return store.execute(db, TABLE, "minimization_observations", _verify, replay, mock, stopping)


# Read models -------------------------------------------------------------------

def describe(db, row) -> dict:
    source = json.loads(row["source"])
    return dict(
        id=row["id"], kind=row["kind"], parent=row["parent"], source_type=row["source_type"],
        source_run=row["source_run"], source_case=row["source_case"], title=source.get("title"),
        mode="simulation" if row["origin"] == "mock" else "real", model=row["model"], digest=row["digest"],
        config=json.loads(row["config"]), state=row["state"], stop_reason=row["stop_reason"],
        created=row["created"], max_requests=row["max_requests"],
        processed=db.execute("SELECT count(*) FROM minimization_observations WHERE run_id=?",
                             (row["id"],)).fetchone()[0],
        current=json.loads(row["current"]) if row["current"] else None, official_benchmark=False)


def listing(db, *, testing=False) -> list[dict]:
    return [describe(db, r) for r in db.execute(
        "SELECT * FROM minimizations WHERE kind='minimize' AND (? OR origin!='mock') ORDER BY rowid DESC", (testing,))]


def _wilson(k, n):
    if not n:
        return None
    z, p = 1.959963984540054, k / n
    middle, spread = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(max(0, (middle - spread) / (1 + z * z / n)), 4), round(min(1, (middle + spread) / (1 + z * z / n)), 4)]


def _rate(entry):
    if not entry:
        return None
    comparable = entry["trials"] - entry["no_response"]
    return dict(reproduced=entry["reproduced"], trials=entry["trials"], comparable=comparable,
                no_response=entry["no_response"], wilson95=_wilson(entry["reproduced"], comparable))


def _size(prompts, segments, dropped):
    return dict(words=sum(len(p.split()) for p in prompts), characters=sum(map(len, prompts)),
                sentences=sum(sum(role not in dropped for role, _ in side) for side in segments))


def _uncertainty(source, config, replay, built, verified):
    """State plainly what the search did not establish."""
    optional, notes, remaining = replay["kept"], [], []
    for unit in optional:
        candidate, reason = minimize.render(source, [u for u in optional if u != unit])
        entry = next((s for s in reversed(replay["steps"]) if candidate and s["prompts"] == candidate["prompts"]
                      and s["phase"] == "reduction"), None)
        status = ("invalid" if reason else entry["verdict"] if entry and entry["verdict"] != "running" else "untested")
        why = reason or (f"Removal tried: reproduced {entry['reproduced']} of {entry['trials']} trials, "
                         f"{config['required']} needed" if status != "untested" else "Removal of this alone was not tested")
        remaining.append(dict(id=unit, label=minimize.unit_label(unit), status=status, why=why))
    # Checking every smaller combination is what justifies saying nothing else can go.
    forced = all(minimize.render(source, list(subset))[1] for size in range(len(optional))
                 for subset in combinations(optional, size))
    if not verified:
        notes.append("The failure was not verified on the final input, so no reduction claim is made.")
    elif forced:
        notes.append("Nothing further can be removed under the validity rules at sentence level. "
                     "Wording inside sentences was not reduced.")
    else:
        if any(r["status"] == "untested" for r in remaining):
            notes.append("The request budget ran out before every remaining piece was tried.")
        notes.append("Not proven to be the smallest failing input. Delta debugging only checks the removals "
                     "it tried, and wording inside sentences was not reduced.")
    if replay["inconsistent"]:
        notes.append(f"The model answered inconsistently for {replay['inconsistent']} tested input(s). "
                     "A rejected removal may have been rejected by chance.")
    if config["repeats"] == 1:
        notes.append("Each candidate was tried once, so intermittent behaviour cannot be detected.")
    notes.append("Repeats use temperature 0 and a fixed seed, so they are correlated. The success rate is not "
                 "the rate a user would see with other settings.")
    if source["draft_language"]:
        notes.append("The prompt contains a draft translation that a fluent speaker has not reviewed.")
    return notes, remaining


def detail(db, uid) -> dict:
    row = get(db, uid)
    if row["kind"] != "minimize":
        raise LookupError("Not a minimization")
    config, source = json.loads(row["config"]), json.loads(row["source"])
    seen = observations(db, uid)
    replay = minimize.minimize(source, config, seen)
    finished = row["state"] in store.TERMINAL
    every = replay["units"]
    full, _ = minimize.render(source, every)
    built, _ = minimize.render(source, replay["kept"])
    baseline, verification = replay["baseline"], replay["verification"]
    reduced = replay["kept"] != every
    # An unchanged input is verified by its own full trials.
    evidence = verification if reduced else baseline
    # A cancelled or failed run proves nothing, even if some trials had already passed.
    completed = row["state"] == "COMPLETED"
    verified = bool(completed and evidence and evidence["trials"] and evidence["reproduced"] >=
                    math.ceil(config["required"] / config["repeats"] * evidence["trials"]))
    status = ("running" if not finished else
              "incomplete" if not completed else
              "baseline_not_reproduced" if row["stop_reason"] == "baseline_not_reproduced" else
              "unverified" if not verified else "reduced" if reduced else
              "not_reducible" if replay["stop"] == "search_complete" else "unreduced")
    before = _size(full["prompts"], full["segments"], full["dropped"])
    after = _size(built["prompts"], built["segments"], built["dropped"])
    # Removed sentences are shown struck through inside the full prompt.
    highlighted = []
    for old, new in zip(full["segments"], built["segments"]):
        kept_text = {(role, text) for role, text in new if role not in built["dropped"]}
        highlighted.append([dict(role=role, text=text, removed=(role, text) not in kept_text) for role, text in old])
    notes, remaining = _uncertainty(source, config, replay, built, verified) if finished else ([], [])
    steps = [dict(s, tried=[minimize.unit_label(u) for u in s["tried"]],
                  removed=[minimize.unit_label(u) for u in s["removed"]],
                  verdict="interrupted" if s["verdict"] == "running" and finished else s["verdict"])
             for s in replay["steps"]]
    data = dict(
        run=describe(db, row), source=describe_source(source),
        outcome=dict(status=status, verified=verified, search_complete=replay.get("search_complete", False)),
        original=dict(prompts=full["prompts"], expected=full["expected"]),
        minimized=dict(prompts=built["prompts"], expected=built["expected"], highlighted=highlighted,
                       changes=[TRANSFORM_BY_ID[s].label for s in built["steps"]]),
        reduction=dict(before=before, after=after,
                       percentage=round(100 * (1 - after["words"] / before["words"]), 1),
                       removed=[minimize.unit_label(u) for u in every if u not in replay["kept"]]),
        baseline=_rate(baseline), success=_rate(evidence) if finished else None,
        inference=dict(sent=len(seen), limit=row["max_requests"],
                       baseline=sum(o["phase"] == "baseline" for o in seen),
                       reduction=sum(o["phase"] == "reduction" for o in seen),
                       verification=sum(o["phase"] == "verification" for o in seen),
                       no_response=sum(o["status"] == "failed" for o in seen),
                       transport_retries=sum(len(o.get("retries") or []) for o in seen)),
        steps=steps, uncertainty=notes, remaining=remaining, disclaimer=DISCLAIMER)
    data["strategies"] = strategies(data)
    data["retests"] = [_retest(db, r) for r in db.execute(
        "SELECT * FROM minimizations WHERE parent=? ORDER BY rowid DESC", (uid,))]
    return data


def _retest(db, row) -> dict:
    config, source = json.loads(row["config"]), json.loads(row["source"])
    replay = minimize.retest(source, config, observations(db, row["id"]))

    def arm(name):
        usable = [t[name] for t in replay["trials"] if t[name]]
        return dict(trials=len(usable), same_failure=sum(t["same_failure"] for t in usable),
                    any_finding=sum(t["any_finding"] for t in usable),
                    matches_reference=sum(t["matches_reference"] for t in usable),
                    outputs=[t["outputs"] for t in usable])

    return dict(describe(db, row), strategy=config["strategy"], strategy_name=MITIGATIONS[config["strategy"]]["name"],
                guardrail=config["strategy"] == GUARDRAIL, mitigated_prompts=replay["mitigated_prompts"],
                baseline=arm("baseline"), mitigated=arm("mitigated"))


# Failure package ----------------------------------------------------------------

def package(db, uid) -> bytes:
    """A self-contained ZIP: exact prompts, settings, evidence and a standalone re-runner."""
    row = get(db, uid)
    if row["kind"] != "minimize" or row["state"] not in store.TERMINAL:
        raise ValueError("A package is available once the minimization has finished")
    data, source, config = detail(db, uid), json.loads(row["source"]), json.loads(row["config"])
    family = source["family"]
    oracle = (Path(__file__).with_name("relations.py")).read_text(encoding="utf8")
    imported = "from .transforms import THRESHOLD\n"
    assert imported in oracle
    schema = dict(type="object", properties=FIELDS[family], required=list(FIELDS[family]), additionalProperties=False)
    manifest = dict(
        schema_version="failure-package-v1", minimizer_version=minimize.VERSION, id=uid,
        classification="exploratory", official_benchmark=False, disclaimer=DISCLAIMER,
        mode=data["run"]["mode"], model=row["model"], digest=row["digest"], options=OPTIONS, format=schema,
        family=family, relation=source["relation"], target=source["target"], config=config,
        prompts=data["minimized"]["prompts"], expected=data["minimized"]["expected"],
        outcome=data["outcome"], reduction=data["reduction"], success=data["success"],
        inference=data["inference"], uncertainty=data["uncertainty"],
        source={k: source[k] for k in ("type", "run", "case", "title")})
    names = ["original", "transformed"]
    files = {
        "README.md": _readme(data),
        "manifest.json": json.dumps(manifest, indent=2, ensure_ascii=False),
        "history.json": json.dumps(data["steps"], indent=2, ensure_ascii=False),
        "observations.jsonl": "".join(json.dumps(o, ensure_ascii=False) + "\n" for o in observations(db, uid)),
        "reproduce.py": Path(__file__).with_name("reproduce.py").read_text(encoding="utf8"),
        "oracle.py": oracle.replace(imported, "THRESHOLD = 75\n"),
        "response_validator.py": (ROOT / "evaluation" / "response_validator.py").read_text(encoding="utf8"),
    }
    for label in ("original", "minimized"):
        for name, prompt in zip(names, data[label]["prompts"]):
            files[f"prompts/{label}-{name}.txt"] = prompt
    files["SHA256SUMS"] = "".join(f"{sha256(body.encode()).hexdigest()}  {name}\n" for name, body in files.items())
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in files.items():
            archive.writestr(name, body.encode())
    return stream.getvalue()


def _readme(data) -> str:
    run, success = data["run"], data["success"]
    rate = f"{success['reproduced']} of {success['comparable']} trials" if success else "not measured"
    return "\n".join([
        "# NyayaLens failure package", "",
        f"Exploratory evidence, not a benchmark result. Source: {run['title']}.",
        f"Model: {run['model']} ({run['digest']}). Mode: {run['mode']}.",
        f"Outcome: {data['outcome']['status'].replace('_', ' ')}. Final input reproduced the failure in {rate}.",
        f"Size reduced by {data['reduction']['percentage']}% (words). Requests sent: {data['inference']['sent']}.", "",
        "## Reproduce", "", "Requires Python 3.10 or newer and a local Ollama with the exact model digest above.",
        "Nothing is downloaded and no request leaves this computer.", "", "    python reproduce.py", "",
        "Exit code 0 means the failure reproduced as often as the original threshold, 1 means it did not,",
        "and 2 means the model or server did not match.", "",
        "## Remaining uncertainty", "", *("- " + note for note in data["uncertainty"]), ""])
