import json
import logging
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timezone

from fastapi import HTTPException, Request
from evaluation.ollama_client import request as ollama, Failure
from storage.database import connect, change, create, digest, transaction, get
from storage.evidence import analyze_run
from storage.worker import recover, run_next
from discovery import minimize_store, store as discovery_store
from repairlab import engine_store as repair_store

LOG = logging.getLogger("uvicorn.error")
ACTIVE = ("RUNNING","PAUSING","CANCELLING")


class AuditConnection(sqlite3.Connection):
    testing = False


def visible_runs(db):
    if getattr(db, "testing", False):
        return db.execute("SELECT * FROM runs")
    return db.execute("SELECT * FROM runs WHERE origin != 'mock'")


def connection(request: Request):
    db = sqlite3.connect(request.app.state.engine.path, timeout=5, isolation_level=None,
                         check_same_thread=False, factory=AuditConnection)
    db.testing = request.app.state.engine.testing
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        if request.method=="GET":
            db.execute("BEGIN")
        yield db
    finally:
        db.close()


def lookup(db, uid):
    try:
        row = get(db,uid)
        if row["origin"] == "mock" and not getattr(db, "testing", False):
            raise ValueError("Test record")
        return row
    except ValueError:
        raise HTTPException(404,"Audit not found") from None


def identity(row):
    m = json.loads(row["manifest"])
    meta = m.get("api",{})
    return dict(run_id=row["id"],name=meta.get("name",m["mode"]),parent=meta.get("parent"),
                origin=row["origin"],mode="simulation" if row["origin"]=="mock" else "real",
                suite=m["mode"],model=m["model"],digest=m["digest"],started=m["started"],
                model_id=digest([m["model"],m["digest"]]),state=row["state"],planned=m["planned"],
                options=m["options"],timeout_s=m["timeout_s"])


def describe(db,row):
    return dict(**identity(row),processed=db.execute(
        "SELECT count(*) FROM observations WHERE run_id=?",(row["id"],)).fetchone()[0])


def simulate(job):
    return dict(status="valid",output=job["expected"],outcome="correct",review=False,
                retries=[],stats={})


class Engine:
    def __init__(self,path,testing,enabled,timeout,mock,discovery):
        self.path, self.testing, self.enabled = path,testing,enabled
        if not testing and (mock is not None or discovery is not None):
            raise ValueError("Injected providers require an isolated test application")
        self.timeout = timeout
        self.mock = (mock or simulate) if testing else None
        self.discovery = discovery
        self.stop = threading.Event()
        self.thread = None
        self.lock = threading.Lock()
        self.verified = {}

    @property
    def status(self):
        if not self.enabled:
            return "disabled"
        return "running" if self.thread and self.thread.is_alive() else "stopped"

    def start(self):
        self.started = time.monotonic()
        self.stop.clear()
        with closing(connect(self.path)) as db:
            if not self.enabled:
                return
            recover(db)
            discovery_store.recover(db)
            with transaction(db):
                for row in db.execute("SELECT id FROM runs WHERE state='QUEUED' AND (origin='local' OR ?=0)", (self.testing,)).fetchall():
                    change(db,row[0],"PAUSED")
        self.thread = threading.Thread(target=self.consume,name="audit-consumer")
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join()

    def consume(self):
        with closing(connect(self.path)) as db:
            while not self.stop.wait(.1):
                try:
                    head = db.execute("""SELECT origin FROM queue JOIN runs ON id=run_id
                                         ORDER BY ticket LIMIT 1""").fetchone()
                    local = bool(head) and head[0]=="local"
                    if not head or local == self.testing:
                        # Discovery runs between audits on this thread, never beside one.
                        for table,runner in (("discovery_runs",discovery_store),("minimizations",minimize_store),("repairs",repair_store)):
                            if db.execute(f"SELECT 1 FROM {table} WHERE state='QUEUED'").fetchone():
                                runner.run_next(db,self.mock,stopping=self.stop.is_set)
                        continue
                    uid = run_next(db,None if local else self.mock,allow_local=local,
                                   stopping=self.stop.is_set)
                    if uid:
                        run = identity(get(db,uid))
                        if run["suite"]=="pilot" and run["state"]=="COMPLETED":
                            analyze_run(db,uid)
                except Exception as exc:
                    LOG.error(json.dumps(dict(event="worker_error",kind=type(exc).__name__)))
                    self.stop.wait(.5)

    def models(self,db):
        try:
            if self.discovery:
                tags = self.discovery()
            elif self.testing:
                raise Failure()
            else:
                tags = ollama("tags",timeout=2)["models"]
            installed = {(m["name"],m["digest"]):m.get("size") for m in tags
                         if isinstance(m["name"],str) and isinstance(m["digest"],str)
                         and not m.get("remote_host") and not m.get("remote_model")
                         and not m["name"].lower().endswith(("cloud",":cloud"))}
            metadata = {}
            for m in tags:
                if not isinstance(m, dict):
                    continue
                name, sha = m.get("name"), m.get("digest")
                if not isinstance(name, str) or not isinstance(sha, str):
                    continue
                details = m.get("details") if isinstance(m.get("details"), dict) else {}
                capabilities = m.get("capabilities")
                metadata[(name, sha)] = {
                    "parameter_size": details.get("parameter_size") if isinstance(details.get("parameter_size"), str) else None,
                    "quantization_level": details.get("quantization_level") if isinstance(details.get("quantization_level"), str) else None,
                    "family": details.get("family") if isinstance(details.get("family"), str) else None,
                    "format": details.get("format") if isinstance(details.get("format"), str) else None,
                    "capabilities": [c for c in capabilities if isinstance(c, str)] if isinstance(capabilities, list) else None,
                }
            online = True
        except (Failure,KeyError,TypeError,OSError):
            installed,online,metadata = {},False,{}
        known = {(name,sha):n for name,sha,n in db.execute("""
            SELECT m.name,m.digest,count(r.id) FROM models m JOIN runs r ON r.model_id=m.id
            WHERE r.origin!='mock' AND r.state='COMPLETED' GROUP BY m.id""")}
        items = []
        for key in sorted(set(installed)|set(known)):
            name,sha = key
            if key in installed:
                self.verified[key] = datetime.now(timezone.utc).isoformat()
            items.append(dict(name=name,digest=sha,tag=name.split(":")[-1],model_id=digest(key),
                              installed=key in installed if online else None,available=key in installed,
                              size=installed.get(key),last_verified=self.verified.get(key),completed=known.get(key,0),
                              **metadata.get(key, {})))
        return online,items

    def submit(self,db,body,key,parent=None):
        if body.mode != "real" and not self.testing:
            raise HTTPException(422, "Simulation is restricted to isolated tests")
        if self.status!="running":
            raise HTTPException(503,"Worker unavailable")
        meta = dict(name=body.name,parent=parent,submission=digest([body.model_dump(),parent]))
        with self.lock:
            prior = db.execute("SELECT * FROM runs WHERE request_key=?",("worker:"+key,)).fetchone()
            if prior:
                if json.loads(prior["manifest"]).get("api")!=meta:
                    raise HTTPException(409,"Idempotency key already used")
                return describe(db,prior)
            if body.mode=="real":
                if self.testing:
                    raise HTTPException(409,"Real execution disabled in test mode")
                online,models = self.models(db)
                model = next((m for m in models if m["model_id"]==body.model_id and m["available"]),None)
                if not online or not model:
                    raise HTTPException(503,"Selected local model unavailable")
                name,sha,origin = model["name"],model["digest"],"local"
            else:
                name,sha,origin = "reference-simulation",digest("reference-v1"),"mock"
            uid = create(db,key,name,sha,body.suite,origin,metadata=meta,enqueue=True,
                         timeout=body.timeout_s or self.timeout)
            return describe(db,get(db,uid))
