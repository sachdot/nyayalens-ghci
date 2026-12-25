import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from evaluation.prompt_templates import OPTIONS, plan
from evaluation.response_validator import validate

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "nyayalens.sqlite3"
VERSION = 2


def encode(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def digest(obj):
    return hashlib.sha256(encode(obj).encode()).hexdigest()


def connect(path=DEFAULT):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    try:
        with transaction(db):
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > VERSION:
                raise ValueError("Unsupported database version")
            for number in range(version+1, VERSION+1):
                sql = Path(__file__).with_name(f"{number:03}.sql").read_text(encoding="utf8")
                statement = ""
                for line in sql.splitlines(True):
                    statement += line
                    if sqlite3.complete_statement(statement):
                        db.execute(statement)
                        statement = ""
                if statement.strip():
                    raise ValueError("Incomplete migration")
                db.execute(f"PRAGMA user_version={number}")
        return db
    except BaseException:
        db.close()
        raise


@contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def get(db, uid):
    row = db.execute("SELECT * FROM runs WHERE id=?", (uid,)).fetchone()
    if not row:
        raise ValueError("Unknown run")
    return row


def jobs_for(db, uid):
    return [json.loads(r[0]) for r in db.execute(
        "SELECT job FROM requests WHERE run_id=? ORDER BY seq", (uid,))]


def fingerprint(manifest, jobs):
    config = {k:v for k,v in manifest.items() if k not in ("started","run_id")}
    return digest([config, jobs])


def change(db, uid, state):
    db.execute("UPDATE runs SET state=? WHERE id=?", (state,uid))


def register(db, manifest, jobs, key, origin, evidence_hash=None):
    uid = manifest["run_id"]
    fp = fingerprint(manifest,jobs)
    prior = db.execute("SELECT * FROM runs WHERE request_key=? OR id=?", (key,uid)).fetchall()
    if prior:
        row = prior[0]
        if (len(prior)!=1 or row["request_key"]!=key or fp!=row["fingerprint"]
                or evidence_hash!=row["evidence_hash"] or row["origin"]!=origin):
            raise ValueError("Conflicting audit identity or fingerprint")
        return row["id"], False
    model = manifest["model"], manifest["digest"]
    db.execute("INSERT OR IGNORE INTO models(name,digest) VALUES(?,?)", model)
    mid = db.execute("SELECT id FROM models WHERE name=? AND digest=?", model).fetchone()[0]
    db.execute("""INSERT INTO runs(id,request_key,model_id,origin,manifest,fingerprint,evidence_hash)
                  VALUES(?,?,?,?,?,?,?)""", (uid,key,mid,origin,encode(manifest),fp,evidence_hash))
    db.execute("INSERT INTO events(run_id,event) VALUES(?,'CREATED')",(uid,))
    for seq,job in enumerate(jobs,1):
        case = job["id"].split("-")[0] if job["family"]=="hiring" else job["id"]
        db.execute("INSERT OR IGNORE INTO cases VALUES(?,?,?,?)",
                   (uid,case,job["family"],encode(job["expected"])))
        db.execute("INSERT INTO requests VALUES(?,?,?,?,?)",(uid,job["id"],case,seq,encode(job)))
    return uid, True


def create(db, key, model, model_digest, mode="pilot", origin="mock", *, metadata=None, enqueue=False, timeout=180):
    if not key or not model_digest or origin not in ("mock","local") or mode not in ("smoke","pilot"):
        raise ValueError("Invalid configuration")
    jobs = plan(mode)
    manifest = dict(run_id="run_"+uuid4().hex, started=datetime.now(timezone.utc).isoformat(),
                    mode=mode, source=origin, model=model, digest=model_digest, options=OPTIONS,
                    stream=False, concurrency=1, timeout_s=timeout, max_retries=1,
                    suite="controlled-v2", template="pilot-v1", dataset="pilot-eight", planned=len(jobs))
    if metadata is not None:
        manifest["api"] = metadata
    with transaction(db):
        uid, created = register(db,manifest,jobs,"worker:"+key,origin)
        if created and enqueue:
            change(db,uid,"QUEUED")
        return uid


def verify_plan(db, row):
    manifest = json.loads(row["manifest"])
    jobs = jobs_for(db,row["id"])
    if (manifest["run_id"] != row["id"] or manifest["planned"] != len(jobs)
            or fingerprint(manifest,jobs)!=row["fingerprint"] or jobs!=plan(manifest["mode"])
            or manifest["options"]!=OPTIONS):
        raise ValueError("Execution fingerprint changed")
    return manifest


def control(db, uid, action, expected=None):
    with transaction(db):
        row = get(db,uid)
        state = row["state"]
        if action=="enqueue" and state=="CREATED":
            target = "QUEUED"
        elif action=="resume" and state in ("PAUSED","INTERRUPTED"):
            verify_plan(db,row)
            if expected != row["fingerprint"]:
                raise ValueError("Resume fingerprint mismatch")
            target = "QUEUED"
        elif action=="pause" and state in ("QUEUED","RUNNING"):
            target = "PAUSED" if state=="QUEUED" else "PAUSING"
        elif action=="cancel" and state in ("CREATED","QUEUED","RUNNING","PAUSING","PAUSED","INTERRUPTED"):
            target = "CANCELLING" if state in ("RUNNING","PAUSING") else "CANCELLED"
        else:
            raise ValueError(f"Cannot {action} from {state}")
        change(db,uid,target)


def record(db,uid,job,result):
    status = result["status"]
    if status=="valid":
        if validate(job["family"],encode(result["output"])) != result["output"]:
            raise ValueError("Unredacted response")
    elif status not in ("invalid","failed") or result.get("output") is not None:
        raise ValueError("Invalid observation")
    db.execute("INSERT INTO observations(run_id,request_id,result) VALUES(?,?,?)",
               (uid,job["id"],encode(result)))
    if status!="valid" or result["output"]!=job["expected"]:
        code = "REFERENCE_VIOLATION" if status=="valid" else status.upper()
        db.execute("INSERT INTO failures VALUES(?,?,?,?)",
                   (uid,job["id"],code,result.get("reason",code)))


def observations(db,uid):
    return [{**json.loads(job),**json.loads(result)} for job,result in db.execute(
        """SELECT q.job,o.result FROM requests q JOIN observations o
           ON o.run_id=q.run_id AND o.request_id=q.id WHERE q.run_id=? ORDER BY q.seq""",(uid,))]
