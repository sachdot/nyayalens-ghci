import json
import re
from datetime import datetime
from pathlib import Path

from evaluation.response_validator import unique
from evaluation.prompt_templates import plan, OPTIONS
from .database import (change, digest, encode, get, observations, record,
                       register, transaction, verify_plan)


def read_bundle(folder):
    def read(name):
        return (folder/name).read_text(encoding="utf8")

    def lines(name):
        return [json.loads(line,object_pairs_hook=unique) for line in read(name).splitlines()]

    return (json.loads(read("manifest.json"),object_pairs_hook=unique),
            lines("observations.jsonl"), json.loads(read("summary.json"),object_pairs_hook=unique),
            lines("errors.jsonl"))


def validate_bundle(manifest, rows, summary, errors):
    mode = manifest["mode"]
    if mode not in ("pilot","smoke"):
        raise ValueError("Unsupported run mode")
    jobs = plan(mode)
    required = dict(source="local",suite="controlled-v2",template="pilot-v1",dataset="pilot-eight",
                    options=OPTIONS,stream=False,concurrency=1,timeout_s=180,max_retries=1,planned=len(jobs))
    if (set(manifest) != set(required) | {"run_id","model","digest","mode","started"}
            or any(encode(manifest[k]) != encode(v) for k,v in required.items())
            or not re.fullmatch("run_[0-9a-f]{32}",manifest["run_id"])
            or not re.fullmatch("[0-9a-f]{64}",manifest["digest"])
            or not re.fullmatch(r"[\w.:-]+",manifest["model"])
            or not datetime.fromisoformat(manifest["started"]).tzinfo):
        raise ValueError("Invalid local manifest")
    expected_errors = []
    for job,row in zip(jobs,rows,strict=True):
        if any(encode(row.get(k))!=encode(v) for k,v in job.items()):
            raise ValueError("Unexpected case, order or reference")
        if row["status"]=="invalid":
            expected_errors.append(dict(id=job["id"], reason="invalid_json_or_schema"))
            if row.get("reason")!="invalid_json_or_schema":
                raise ValueError("Unknown invalid reason")
        elif row["status"]!="valid":
            raise ValueError("Only completed local runs are importable")
        if (set(row)-set(job)-{"output","status","outcome","retries","stats","latency_s","review","reason"}
                or type(row["latency_s"]) not in (float,int) or row["latency_s"]<0
                or not isinstance(row["stats"],dict)
                or set(row["stats"])-{"eval_count","prompt_eval_count","load_duration","total_duration"}
                or any(type(v) is not int or v<0 for v in row["stats"].values())
                or row["retries"] not in ([],["timeout"],["connection_or_busy"])
                or type(row["review"]) is not bool
                or row.get("reason") not in (None,"invalid_json_or_schema")
                or row.get("outcome") not in (None,"correct","incorrect","unsupported")):
            raise ValueError("Unexpected response metadata")
    n = len(jobs)
    elapsed = summary["elapsed_s"]
    if (type(elapsed) not in (float,int) or elapsed<0 or expected_errors!=errors or
            encode(summary)!=encode(dict(completed=n,valid=n-len(errors),invalid=len(errors),
                                          failed=0,state="complete",elapsed_s=elapsed))):
        raise ValueError("Summary or error ledger mismatch")
    return jobs


def import_run(db,folder):
    bundle = read_bundle(Path(folder))
    manifest,rows,summary,errors = bundle
    jobs = validate_bundle(*bundle)
    with transaction(db):
        uid,created = register(db,manifest,jobs,"import:"+manifest["run_id"],"replay",digest(bundle))
        if created:
            for job,row in zip(jobs,rows):
                record(db,uid,job,{k:v for k,v in row.items() if k not in job})
            db.execute("UPDATE runs SET summary=?, errors=? WHERE id=?",(encode(summary),encode(errors),uid))
            change(db,uid,"COMPLETED")
        else:
            snapshot(db,uid)
        return uid,created


def snapshot(db,uid):
    run = get(db,uid)
    data = observations(db,uid)
    manifest = json.loads(run["manifest"])
    if run["origin"]=="replay":
        bundle = manifest,data,json.loads(run["summary"]),json.loads(run["errors"])
        if digest(bundle) != run["evidence_hash"]:
            raise ValueError("Imported observation or metadata changed")
        return bundle
    errors = [dict(id=r["id"],reason=r.get("reason",r["status"])) for r in data if r["status"]!="valid"]
    counts = {k:sum(r["status"]==k for r in data) for k in ("valid","invalid","failed")}
    summary = dict(**counts,completed=len(data),state="complete" if run["state"]=="COMPLETED"
                   else run["state"].lower(),elapsed_s=sum(r.get("latency_s",0) for r in data))
    return manifest,data,summary,errors


def export_run(db,uid,destination):
    with transaction(db):
        manifest,rows,summary,errors = snapshot(db,uid)
    folder = Path(destination)/uid
    folder.mkdir(parents=True,exist_ok=False)
    for name,obj in (("manifest",manifest),("summary",summary)):
        (folder/(name+".json")).write_text(encode(obj)+"\n",encoding="utf8")
    for name,records in (("observations",rows),("errors",errors)):
        (folder/(name+".jsonl")).write_text("".join(encode(r)+"\n" for r in records),encoding="utf8")
    return folder


def analyze_run(db,uid):
    from analytics.metrics import analyze
    from analytics.checks import checks

    run = get(db,uid)
    if run["state"]!="COMPLETED" or verify_plan(db,run)["mode"]!="pilot":
        raise ValueError("Requires completed pilot")
    rows = {r["id"]:r for r in snapshot(db,uid)[1]}
    if len(rows)!=53:
        raise ValueError("Incomplete pilot")
    metrics,flags,tests,mitigation = analyze(rows)
    other,categories,findings = checks(rows)
    metrics.update(other)
    details = dict(statistics=tests,mitigation=mitigation,factual_categories=categories)
    with transaction(db):
        db.executemany("INSERT OR REPLACE INTO metrics VALUES(?,?,?)",
                       [(uid,k,encode(v)) for k,v in {**metrics,**details}.items()])
        for item in flags+findings:
            for code,reason in item["flags"].items():
                db.execute("INSERT OR REPLACE INTO failures VALUES(?,?,?,?)",
                           (uid,item["id"],code,reason))
        db.execute("INSERT INTO events(run_id,event) VALUES(?,'ANALYZED')",(uid,))
    return metrics


def integrity(db):
    with transaction(db):
        if ([r[0] for r in db.execute("PRAGMA integrity_check")]!=["ok"]
                or db.execute("PRAGMA foreign_key_check").fetchone()):
            raise ValueError("SQLite integrity failure")
        for row in db.execute("SELECT * FROM runs"):
            uid = row["id"]
            manifest = verify_plan(db,row)
            model = db.execute("SELECT name,digest FROM models WHERE id=?",(row["model_id"],)).fetchone()
            queued = db.execute("SELECT 1 FROM queue WHERE run_id=?",(uid,)).fetchone()
            bundle = snapshot(db,uid)
            checkpoints = [r[0] for r in db.execute(
                "SELECT detail FROM events WHERE run_id=? AND event='CHECKPOINT' ORDER BY id",(uid,))]
            requests = db.execute("""SELECT q.id,q.seq,q.case_id,q.job,c.family,c.expected
                FROM requests q JOIN cases c ON c.run_id=q.run_id AND c.case_id=q.case_id
                WHERE q.run_id=? ORDER BY q.seq""",(uid,)).fetchall()
            for position,(key,seq,case,raw,family,expected) in enumerate(requests,1):
                job = json.loads(raw)
                if (key!=job["id"] or seq!=position or family!=job["family"]
                        or case!=(key.split("-")[0] if family=="hiring" else key)
                        or expected!=encode(job["expected"])):
                    raise ValueError("Synthetic case or request mismatch")
            if (checkpoints!=[r[0] for r in requests[:len(bundle[1])]]
                    or checkpoints!=[r["id"] for r in bundle[1]]
                    or tuple(model)!=(manifest["model"],manifest["digest"])
                    or bool(queued)!=(row["state"]=="QUEUED")
                    or row["state"]=="COMPLETED" and len(bundle[1])!=manifest["planned"]
                    or row["origin"]=="replay" and row["state"]!="COMPLETED"):
                raise ValueError("Audit integrity failure "+uid)
    return "ok"
