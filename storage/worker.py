"""Single serial consumer. Only an explicit local run can reach Ollama."""
import json
import sqlite3
from contextlib import contextmanager, closing

from evaluation import ollama_client
from .database import change, get, transaction, record, verify_plan


@contextmanager
def ownership(db):
    # A second SQLite file lets control transactions run during a model call.
    path = db.execute("PRAGMA database_list").fetchone()[2]
    if not path:
        raise ValueError("Worker requires a persistent database")
    with closing(sqlite3.connect(path+".worker", timeout=0)) as guard:
        try:
            guard.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            raise RuntimeError("Worker lock unavailable") from exc
        yield


def _recover(db):
    with transaction(db):
        active = db.execute("SELECT id,state FROM runs WHERE state IN ('RUNNING','PAUSING','CANCELLING')").fetchall()
        for uid,state in active:
            change(db,uid,{"RUNNING":"INTERRUPTED","PAUSING":"PAUSED","CANCELLING":"CANCELLED"}[state])
        return len(active)


def recover(db):
    with ownership(db):
        return _recover(db)


def run_next(db, mock=None, *, allow_local=False, stopping=None):
    """Process one FIFO audit. Pause/cancel take effect between calls."""
    with ownership(db):
        _recover(db)
        with transaction(db):
            head = db.execute("SELECT run_id FROM queue ORDER BY ticket LIMIT 1").fetchone()
            if not head:
                return None
            uid = head[0]
            row = get(db,uid)
            local = row["origin"]=="local"
            if (local and (not allow_local or mock is not None)) or (not local and mock is None):
                raise ValueError("Worker type does not match queue head")
            if stopping and stopping():
                return None
            change(db,uid,"RUNNING")
        try:
            config = verify_plan(db,row)
            model = config["model"]
            if local and ollama_client.discover(model)[model]!=config["digest"]:
                raise ValueError("Selected model digest changed")
            while True:
                with transaction(db):
                    state = get(db,uid)["state"]
                    if state=="RUNNING" and stopping and stopping():
                        change(db,uid,"INTERRUPTED")
                        return uid
                    if state in ("PAUSING","CANCELLING"):
                        change(db,uid,"PAUSED" if state=="PAUSING" else "CANCELLED")
                        return uid
                    pending = db.execute("""SELECT job FROM requests q WHERE run_id=? AND NOT EXISTS
                        (SELECT 1 FROM observations o WHERE o.run_id=q.run_id AND o.request_id=q.id)
                        ORDER BY seq LIMIT 1""",(uid,)).fetchone()
                    if not pending:
                        change(db,uid,"COMPLETED")
                        return uid
                    job = json.loads(pending[0])
                    db.execute("INSERT INTO events(run_id,event,detail) VALUES(?,'START',?)",(uid,job["id"]))
                result = ollama_client.generate(model,job,config['timeout_s']) if local else mock(job)
                with transaction(db):
                    record(db,uid,job,result)
                    if result["status"]=="failed":
                        change(db,uid,"FAILED")
                        return uid
        except Exception as exc:
            with transaction(db):
                db.execute("INSERT INTO failures VALUES(?,?,?,?)",
                           (uid,"worker","EXECUTION_ERROR",type(exc).__name__))
                change(db,uid,"FAILED")
            raise
