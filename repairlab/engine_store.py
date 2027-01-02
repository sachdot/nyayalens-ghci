"""Sources, persistence, worker step and read models for automated repair."""
from __future__ import annotations

import json
from uuid import uuid4

from discovery import DISCLAIMER, minimize, minimize_store, store
from evaluation.prompt_templates import OPTIONS
from storage.database import digest, encode, transaction
from . import engine

TABLE = "repairs"
LIMITS = dict(repeats=10, guard_repeats=3, max_requests=1000, default_repeats=3,
              default_guard_repeats=1, default_requests=240)
NOTE = ("Development evidence on synthetic inputs. It is not a benchmark or confirmation result "
        "and does not show that a repair works in general.")


def get(db, uid):
    return store.get(db, uid, TABLE)


def load_source(db, ref, *, testing=False) -> dict:
    """Resolve a minimization, discovery test case or audit case into one frozen failing input."""
    if ref["type"] == "minimization":
        row = minimize_store.get(db, ref["id"])
        if row["origin"] == "mock" and not testing or row["kind"] != "minimize":
            raise LookupError("Minimization not found")
        data = minimize_store.detail(db, ref["id"])
        if not data["outcome"]["verified"]:
            raise minimize.Unsupported("Repair needs a verified failure. This minimization did not verify one.")
        source = json.loads(row["source"])
        prompts, expected = data["minimized"]["prompts"], data["minimized"]["expected"]
        origin, model, sha, title = row["origin"], row["model"], row["digest"], source["title"]
    else:
        if ref["type"] == "discovery":
            run = db.execute("SELECT origin FROM discovery_runs WHERE id=?", (ref["run"],)).fetchone()
            if not run or run["origin"] == "mock" and not testing:
                raise LookupError("Discovery run not found")
            source = minimize_store.discovery_source(db, ref["run"], ref["case"])
        else:
            source = minimize_store.audit_source(db, ref["run"], ref["case"], testing=testing)
        full, reason = minimize.render(source, minimize.units(source))
        if reason:
            raise minimize.Unsupported(reason)
        prompts, expected = full["prompts"], full["expected"]
        origin, model, sha, title = source["origin"], source["model"], source["digest"], source["title"]
    return dict(ref=ref, title=title, family=source["family"], relation=source["relation"], prompts=prompts,
                expected=expected, codes=source["target"]["codes"], origin=origin, model=model, digest=sha,
                draft_language=source["draft_language"])


def preview(source, config) -> dict:
    recommendations = engine.recommend(source)
    chosen = config.get("strategies") or [r["key"] for r in recommendations if r["recommended"]]
    return dict(
        source=source, recommendations=recommendations, selected=chosen, limits=LIMITS,
        cost=engine.plan_cost(source, chosen, config["repeats"], config["guard_repeats"]),
        previews={r["key"]: engine.diff(source, r["key"]) for r in recommendations},
        guards={stage: len(engine.guard_cases(source, stage)) for stage in ("selection", "verification")},
        minimum_trials=engine.MIN_TRIALS)


def _fingerprint(model, sha, config, source):
    return digest([engine.ENGINE_VERSION, model, sha, config, source,
                   {s: [engine.guard_cases(source, "selection"), engine.guard_cases(source, "verification"),
                        engine.diff(source, s)] for s in config["strategies"]}])


def _verify(row):
    config, source = json.loads(row["config"]), json.loads(row["source"])
    if _fingerprint(row["model"], row["digest"], config, source) != row["fingerprint"]:
        raise ValueError("The repair engine changed after this run was created")
    return config, source


def control(db, uid, action):
    store.control(db, uid, action, TABLE, _verify)


def create(db, source, config, *, key):
    known = {r["key"]: r for r in engine.recommend(source)}
    chosen = config.get("strategies") or [k for k, r in known.items() if r["recommended"]]
    if not chosen or set(chosen) - set(known):
        raise minimize.Unsupported("Choose at least one strategy that applies to this failure")
    config = dict(config, strategies=[s for s in engine.STRATEGIES if s in chosen])
    cost = engine.plan_cost(source, config["strategies"], config["repeats"], config["guard_repeats"])
    if config["max_requests"] < cost["total"]:
        raise minimize.Unsupported(f"This evaluation can need {cost['total']} requests. Raise the limit, "
                                   "lower the repeats or choose fewer strategies.")
    fingerprint = _fingerprint(source["model"], source["digest"], config, source)
    with transaction(db):
        prior = db.execute("SELECT id,fingerprint FROM repairs WHERE request_key=?", (key,)).fetchone()
        if prior:
            if prior["fingerprint"] != fingerprint:
                raise ValueError("Idempotency key already used with a different configuration")
            return prior["id"]
        uid = "fix_" + uuid4().hex
        db.execute("""INSERT INTO repairs(id,request_key,ticket,source_ref,origin,model,digest,config,source,
                      fingerprint,max_requests) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                   (uid, key, store.next_ticket(db, TABLE), encode(source["ref"]), source["origin"], source["model"],
                    source["digest"], encode(config), encode(source), fingerprint, config["max_requests"]))
        return uid


def observations(db, uid) -> list[dict]:
    return [dict(json.loads(r["request"]), **json.loads(r["result"]), seq=r["seq"], recorded=r["recorded"])
            for r in db.execute("SELECT * FROM repair_observations WHERE run_id=? ORDER BY seq", (uid,))]


def run_next(db, mock=None, *, stopping=lambda: False):
    def replay(config, source):
        uid = db.execute("SELECT id FROM repairs WHERE state IN (?,?,?)", store.ACTIVE).fetchone()[0]
        return engine.evaluate(source, config, observations(db, uid))

    return store.execute(db, TABLE, "repair_observations", _verify, replay, mock, stopping)


def describe(db, row) -> dict:
    source = json.loads(row["source"])
    return dict(
        id=row["id"], source_ref=json.loads(row["source_ref"]), title=source["title"], family=source["family"],
        mode="simulation" if row["origin"] == "mock" else "real", model=row["model"], digest=row["digest"],
        config=json.loads(row["config"]), state=row["state"], stop_reason=row["stop_reason"], created=row["created"],
        max_requests=row["max_requests"],
        processed=db.execute("SELECT count(*) FROM repair_observations WHERE run_id=?", (row["id"],)).fetchone()[0],
        current=json.loads(row["current"]) if row["current"] else None, official_benchmark=False)


def listing(db, *, testing=False) -> list[dict]:
    return [describe(db, r) for r in db.execute(
        "SELECT * FROM repairs WHERE ? OR origin!='mock' ORDER BY rowid DESC", (testing,))]


def applied(db, uid) -> tuple[str | None, list[dict]]:
    history = [dict(action=r["action"], strategy=r["strategy"], at=r["at"]) for r in db.execute(
        "SELECT * FROM repair_decisions WHERE run_id=? ORDER BY id", (uid,))]
    return (history[-1]["strategy"] if history and history[-1]["action"] == "apply" else None), history


def detail(db, uid) -> dict:
    row = get(db, uid)
    config, source = json.loads(row["config"]), json.loads(row["source"])
    seen = observations(db, uid)
    state = engine.evaluate(source, config, seen)
    finished = row["state"] in store.TERMINAL
    if row["state"] != "COMPLETED":
        state = dict(state, stop=None)
    result = engine.conclude(source, state, config["strategies"])
    for r in [*result["selection"], *result["verification"]]:
        k, n = r["target_after"], r["target_trials"]
        r["target_after_wilson95"] = minimize_store._wilson(k, n)
        r["target_before_wilson95"] = minimize_store._wilson(r["target_before"], n)
    if not finished:
        result.update(verdict="Pending", reason="The evaluation is still running.", recommended=None)
    current, history = applied(db, uid)
    return dict(
        run=describe(db, row), source=source, result=result,
        strategies=[dict(key=k, **{f: engine.STRATEGIES[k][f] for f in ("name", "kind", "version", "summary")},
                         changes=engine.diff(source, k)) for k in config["strategies"]],
        # Model responses exactly as received, with any external control shown beside them.
        responses=_responses(source, config, state),
        uncertainty=_uncertainty(source, config, state, result) if finished else [],
        applied=current, history=history,
        inference=dict(sent=len(seen), limit=row["max_requests"],
                       selection=sum(o["phase"] == "selection" for o in seen),
                       verification=sum(o["phase"] == "verification" for o in seen),
                       no_response=sum(o["status"] == "failed" for o in seen)),
        note=NOTE, disclaimer=DISCLAIMER)


def _responses(source, config, state) -> dict:
    trials = [t for t in state["stages"].get("selection", {}).get("trials", []) if t["case"] == "target"]
    case = engine.target_case(source)
    result = {}
    for name in config["strategies"]:
        rows = []
        for trial in trials:
            base = trial["arms"].get("baseline", [])
            external = engine.STRATEGIES[name]["kind"] == engine.EXTERNAL
            raw = base if external else trial["arms"].get(name, [])
            if len(base) != len(case["prompts"]) or len(raw) != len(case["prompts"]):
                continue
            after, withheld = (engine.apply_external(name, source, case, raw) if external
                               else (raw, [False] * len(raw)))
            rows.append(dict(trial=trial["trial"], before=[o.get("output") for o in base],
                             model_after=[o.get("output") for o in raw],
                             after=[o.get("output") for o in after], withheld=withheld))
        result[name] = rows
    return result


def _uncertainty(source, config, state, result) -> list[str]:
    notes = [
        f"The failing input was tried {config['repeats']} time(s) per arm at temperature 0 with a fixed seed. "
        "These repeats are correlated.",
        "Regression testing covers a small set of authored inputs. An untested input could still break.",
        "The repair was measured on one failing input. Whether it generalizes is not established.",
    ]
    if config["guard_repeats"] == 1:
        notes.append("Each regression input was tried once, so intermittent regressions can be missed.")
    if any(r["identical_inputs"] for r in result["selection"]):
        notes.append("A masking strategy makes both prompts identical. Agreement between them is then repeat "
                     "consistency, not evidence of fairness.")
    if any(r["latency_overhead_s"] is not None for r in result["selection"]):
        notes.append("Latency overhead comes from a few local requests and is affected by other load.")
    if any(r["excluded"] for r in result["selection"]):
        notes.append("Trials with a missing response were excluded from both arms.")
    if state["stop"] != "evaluation_complete":
        notes.append("The run ended early, so no repair is recommended.")
    if not state["verify"] and state["stop"] == "evaluation_complete":
        notes.append("Nothing improved on the selection inputs, so no verification was run.")
    if source["draft_language"]:
        notes.append("The prompt contains a draft translation that a fluent speaker has not reviewed.")
    return notes


def decide(db, uid, action, strategy=None) -> None:
    """Record which configuration is in use. No model or prompt is changed by this."""
    row = get(db, uid)
    config = json.loads(row["config"])
    with transaction(db):
        current, _ = applied(db, uid)
        if action == "apply":
            if row["state"] != "COMPLETED" or strategy not in config["strategies"]:
                raise ValueError("Apply a strategy evaluated by a completed run")
        elif current is None:
            raise ValueError("The original configuration is already in use")
        db.execute("INSERT INTO repair_decisions(run_id,action,strategy) VALUES(?,?,?)",
                   (uid, action, strategy if action == "apply" else None))


def export(db, uid) -> str:
    """The configuration in use (or the original), with the evidence behind it."""
    data = detail(db, uid)
    run, result, chosen = data["run"], data["result"], data["applied"]
    if run["state"] not in store.TERMINAL:
        raise ValueError("Export is available once the evaluation has finished")
    spec = engine.STRATEGIES.get(chosen)
    measured = {r["key"]: r for r in result["selection"]}
    checked = {r["key"]: r for r in result["verification"]}
    body = dict(
        schema_version="repair-configuration-v1", engine_version=engine.ENGINE_VERSION, repair_id=uid,
        classification="development", official_benchmark=False, note=NOTE,
        model=run["model"], digest=run["digest"], options=OPTIONS, mode=run["mode"],
        configuration=dict(
            strategy=chosen, name=spec["name"] if spec else "Original configuration",
            version=spec["version"] if spec else None,
            kind=spec["kind"] if spec else None,
            instruction=(spec["instruction"] if spec else None),
            prompts=[c["repaired"] for c in engine.diff(data["source"], chosen)] if spec else data["source"]["prompts"]),
        original_prompts=data["source"]["prompts"],
        verdict=dict(overall=result["verdict"], reason=result["reason"], recommended=result["recommended"],
                     selected=measured.get(chosen), verification=checked.get(chosen)),
        verified=chosen is not None and chosen == result["recommended"],
        uncertainty=data["uncertainty"], history=data["history"])
    return json.dumps(dict(body, integrity=dict(algorithm="sha256", covers="every other field, keys sorted",
                                                value=digest(body))), indent=2, ensure_ascii=False)
