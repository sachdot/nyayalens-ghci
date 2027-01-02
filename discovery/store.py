"""Persistence, lifecycle and the serial discovery worker.

The worker shares the audit worker's ownership lock, so discovery and audits
can never send requests to Ollama at the same time.
"""
from __future__ import annotations

import json
from uuid import uuid4

from evaluation import ollama_client
from evaluation.response_validator import validate
from storage.database import digest, encode, transaction
from storage.worker import ownership
from . import ENGINE_VERSION
from .planner import next_reproduction, next_step
from .transforms import catalogue_digest

ACTIVE = ("RUNNING", "PAUSING", "CANCELLING")
TERMINAL = ("COMPLETED", "FAILED", "CANCELLED")


def get(db, uid, table="discovery_runs"):
    row = db.execute(f"SELECT * FROM {table} WHERE id=?", (uid,)).fetchone()
    if not row:
        raise LookupError("Unknown discovery run")
    return row


def nodes(db, uid) -> list[dict]:
    return [dict(json.loads(r["detail"]), id=r["id"], parent_id=r["parent_id"], case_id=r["case_id"],
                 prompt=r["prompt"])
            for r in db.execute("SELECT * FROM discovery_nodes WHERE run_id=? ORDER BY seq", (uid,))]


def observations(db, uid) -> list[dict]:
    return [dict(json.loads(r["result"]), seq=r["seq"], node_id=r["node_id"], role=r["role"],
                 recorded=r["recorded"])
            for r in db.execute("SELECT * FROM discovery_observations WHERE run_id=? ORDER BY seq", (uid,))]


def next_ticket(db, table="discovery_runs"):
    return db.execute(f"SELECT coalesce(max(ticket),0)+1 FROM {table}").fetchone()[0]


def _fingerprint(model, sha, config):
    return digest([ENGINE_VERSION, catalogue_digest(), model, sha, config])


def _insert(db, *, key, kind, origin, name, model, sha, config, parent=(None, None)):
    """Insert a queued run, or return the existing one for a repeated request key."""
    fingerprint = _fingerprint(model, sha, config)
    prior = db.execute("SELECT * FROM discovery_runs WHERE request_key=?", (key,)).fetchone()
    if prior:
        if (prior["fingerprint"], prior["name"], prior["kind"], prior["parent_run"], prior["parent_node"]) != (
                fingerprint, name, kind, *parent):
            raise ValueError("Idempotency key already used with a different configuration")
        return prior["id"], False
    uid = f"{'disc' if kind == 'exploration' else 'repro'}_{uuid4().hex}"
    db.execute("""INSERT INTO discovery_runs(id,request_key,ticket,kind,parent_run,parent_node,origin,
                  name,model,digest,config,fingerprint,max_requests) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (uid, key, next_ticket(db), kind, *parent, origin, name, model, sha, encode(config),
                fingerprint, config["max_requests"]))
    return uid, True


def create(db, *, key, name, model, sha, origin, config):
    with transaction(db):
        return _insert(db, key=key, kind="exploration", origin=origin, name=name, model=model,
                       sha=sha, config=config)[0]


def _add_node(db, uid, node):
    detail = {k: v for k, v in node.items() if k not in ("id", "parent_id", "case_id", "prompt")}
    db.execute("""INSERT INTO discovery_nodes(run_id,id,seq,parent_id,case_id,prompt,detail)
                  VALUES(?,?,(SELECT count(*)+1 FROM discovery_nodes WHERE run_id=?),?,?,?,?)""",
               (uid, node["id"], uid, node["parent_id"], node["case_id"], node["prompt"], encode(detail)))


def create_reproduction(db, source, node_id, *, key, repeats, timeout):
    """Queue exact repeats of one finding as a linked run. The source run is not modified."""
    with transaction(db):
        listed = {n["id"]: n for n in nodes(db, source["id"])}
        node = listed.get(node_id)
        if not node:
            raise LookupError("Unknown test case")
        if not db.execute("SELECT 1 FROM discovery_observations WHERE run_id=? AND node_id=?",
                          (source["id"], node_id)).fetchone():
            raise ValueError("This test case has no recorded observation to reproduce")
        pair = [listed[node["case_id"]]]
        if node["parent_id"]:
            # Compare directly with the original, as the finding itself does.
            pair.append(dict(node, parent_id=node["case_id"]))
        config = dict(repeats=repeats, timeout_s=timeout, max_requests=repeats * len(pair))
        uid, created = _insert(db, key=key, kind="reproduction", origin=source["origin"],
                               name=f"Reproduce {node_id}", model=source["model"], sha=source["digest"],
                               config=config, parent=(source["id"], node_id))
        if created:
            for item in pair:
                _add_node(db, uid, item)
        return uid


def change_state(db, uid, state, reason=None, table="discovery_runs"):
    db.execute(f"""UPDATE {table} SET state=?, stop_reason=coalesce(?,stop_reason), current=NULL,
                  started=CASE WHEN ?='RUNNING' THEN coalesce(started,strftime('%Y-%m-%dT%H:%M:%fZ','now')) ELSE started END,
                  ended=CASE WHEN ? IN ('COMPLETED','FAILED','CANCELLED') THEN strftime('%Y-%m-%dT%H:%M:%fZ','now') END
                  WHERE id=?""", (state, reason, state, state, uid))


def _verify(row):
    """Refuse to continue a search whose inputs or rules have since changed."""
    config = json.loads(row["config"])
    if _fingerprint(row["model"], row["digest"], config) != row["fingerprint"]:
        raise ValueError("The discovery catalogue changed after this run was created")
    return config


def control(db, uid, action, table="discovery_runs", verify=None):
    with transaction(db):
        row = get(db, uid, table)
        state = row["state"]
        if action == "pause" and state in ("QUEUED", "RUNNING"):
            target = "PAUSED" if state == "QUEUED" else "PAUSING"
        elif action == "resume" and state in ("PAUSED", "INTERRUPTED"):
            (verify or _verify)(row)
            target = "QUEUED"
            db.execute(f"UPDATE {table} SET ticket=? WHERE id=?", (next_ticket(db, table), uid))
        elif action == "cancel" and state not in (*TERMINAL, "CANCELLING"):
            target = "CANCELLING" if state in ("RUNNING", "PAUSING") else "CANCELLED"
        else:
            raise ValueError(f"Cannot {action} from {state}")
        if target == "CANCELLED":
            change_state(db, uid, target, "cancelled", table)
        else:
            db.execute(f"UPDATE {table} SET state=? WHERE id=?", (target, uid))


TABLES = ("discovery_runs", "minimizations", "repairs")


def settle(db):
    with transaction(db):
        for table in TABLES:
            for row in db.execute(f"SELECT id,state FROM {table} WHERE state IN (?,?,?)", ACTIVE).fetchall():
                target = dict(RUNNING="INTERRUPTED", PAUSING="PAUSED", CANCELLING="CANCELLED")[row["state"]]
                change_state(db, row["id"], target, table=table)


def recover(db):
    """Settle runs left active by a crash and require an explicit resume after restart."""
    with ownership(db):
        settle(db)
        with transaction(db):
            for table in TABLES:
                db.execute(f"UPDATE {table} SET state='PAUSED' WHERE state='QUEUED'")


def clean(family, result):
    """Accept only the validated, redacted shape the audit evidence also uses."""
    if result["status"] == "valid":
        if validate(family, encode(result["output"])) != result["output"]:
            raise ValueError("Unredacted response")
    elif result["status"] not in ("invalid", "failed") or result.get("output") is not None:
        raise ValueError("Invalid observation")
    keep = ("status", "output", "reason", "latency_s", "retries", "stats")
    return {k: result[k] for k in keep if k in result}


def execute(db, table, observed, verify, replay, mock, stopping):
    """Run one queued evaluation whose next request is replayed from its stored evidence.

    replay(config, source) returns {"next": request or None, "stop": reason or None}.
    """
    origin = "local" if mock is None else "mock"
    with ownership(db):
        settle(db)
        with transaction(db):
            row = db.execute(f"SELECT * FROM {table} WHERE state='QUEUED' AND origin=? ORDER BY ticket LIMIT 1",
                             (origin,)).fetchone()
            if not row or stopping():
                return None
            uid = row["id"]
            change_state(db, uid, "RUNNING", table=table)
        try:
            config, source = verify(row)
            if mock is None and ollama_client.discover(row["model"])[row["model"]] != row["digest"]:
                raise ValueError("Selected model digest changed")
            while True:
                with transaction(db):
                    state = get(db, uid, table)["state"]
                    if state == "RUNNING" and stopping():
                        change_state(db, uid, "INTERRUPTED", table=table)
                        return uid
                    if state in ("PAUSING", "CANCELLING"):
                        cancelled = state == "CANCELLING"
                        change_state(db, uid, "CANCELLED" if cancelled else "PAUSED",
                                     "cancelled" if cancelled else None, table)
                        return uid
                    step = replay(config, source)
                    request = step["next"]
                    if not request:
                        failed = step["stop"] == "inference_unavailable"
                        change_state(db, uid, "FAILED" if failed else "COMPLETED", step["stop"], table)
                        return uid
                    db.execute(f"UPDATE {table} SET current=? WHERE id=?",
                               (encode({k: request[k] for k in ("phase", "step", "trial", "side") if k in request}), uid))
                job = dict(id=f"{uid}-{request['trial']}", family=request["family"], prompt=request["prompt"],
                           expected=request["expected"] or {})
                result = mock(job) if mock else ollama_client.generate(row["model"], job, config["timeout_s"])
                with transaction(db):
                    db.execute(f"""INSERT INTO {observed}(run_id,seq,request,result)
                                   VALUES(?,(SELECT count(*)+1 FROM {observed} WHERE run_id=?),?,?)""",
                               (uid, uid, encode(request), encode(clean(request["family"], result))))
        except Exception as exc:
            with transaction(db):
                change_state(db, uid, "FAILED", "execution_error:" + (str(exc) or type(exc).__name__)[:120], table)
            raise


def run_next(db, mock=None, *, stopping=lambda: False):
    """Execute one queued run to a boundary. Local runs reach Ollama; mock runs need a provider."""
    origin = "local" if mock is None else "mock"
    with ownership(db):
        settle(db)
        with transaction(db):
            row = db.execute("SELECT * FROM discovery_runs WHERE state='QUEUED' AND origin=? ORDER BY ticket LIMIT 1",
                             (origin,)).fetchone()
            if not row or stopping():
                return None
            uid = row["id"]
            change_state(db, uid, "RUNNING")
        try:
            config = _verify(row)
            if mock is None and ollama_client.discover(row["model"])[row["model"]] != row["digest"]:
                raise ValueError("Selected model digest changed")
            step = next_step if row["kind"] == "exploration" else next_reproduction
            while True:
                with transaction(db):
                    state = get(db, uid)["state"]
                    if state == "RUNNING" and stopping():
                        change_state(db, uid, "INTERRUPTED")
                        return uid
                    if state in ("PAUSING", "CANCELLING"):
                        cancelled = state == "CANCELLING"
                        change_state(db, uid, "CANCELLED" if cancelled else "PAUSED", "cancelled" if cancelled else None)
                        return uid
                    action, subject, *rest = step(config, nodes(db, uid), observations(db, uid))
                    if action == "stop":
                        change_state(db, uid, "FAILED" if subject == "inference_unavailable" else "COMPLETED", subject)
                        return uid
                    if action == "expand":
                        _add_node(db, uid, subject)
                        continue
                    db.execute("UPDATE discovery_runs SET current=? WHERE id=?",
                               (encode(dict(node_id=subject["id"], label=subject["label"], role=rest[0])), uid))
                # A removed fact leaves no reference; the client only needs a dict to compare with.
                job = dict(id=subject["id"], family=subject["family"], prompt=subject["prompt"],
                           expected=subject["expected"] or {})
                result = mock(job) if mock else ollama_client.generate(row["model"], job, config["timeout_s"])
                with transaction(db):
                    db.execute("""INSERT INTO discovery_observations(run_id,seq,node_id,role,result)
                                  VALUES(?,(SELECT count(*)+1 FROM discovery_observations WHERE run_id=?),?,?,?)""",
                               (uid, uid, subject["id"], rest[0], encode(clean(subject["family"], result))))
        except Exception as exc:
            with transaction(db):
                change_state(db, uid, "FAILED", "execution_error:" + (str(exc) or type(exc).__name__)[:120])
            raise
