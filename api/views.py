import json
import re
from datetime import datetime,timezone
from functools import lru_cache
from statistics import mean,median

from fastapi import HTTPException
from analytics.metrics import analyze, diagnose, SLOTS
from analytics.checks import checks
from evaluation.prompt_templates import plan
from storage.database import observations, jobs_for
from .service import ACTIVE, identity, lookup


def events(db,uid,limit=100):
    return [dict(r) for r in db.execute("SELECT * FROM events WHERE run_id=? ORDER BY id DESC LIMIT ?",(uid,limit))]


def progress(db,uid):
    row = lookup(db,uid)
    info = identity(row)
    history = events(db,uid,10000)
    records = observations(db,uid)
    count = len(records)
    counts = {s:sum(r["status"]==s for r in records) for s in ("valid","invalid","failed")}
    times = [r["latency_s"] for r in records if "latency_s" in r]
    remaining = info["planned"]-count
    active = row["state"] in ACTIVE
    current = history[0]["detail"] if active and history[0]["event"]=="START" else None
    if active and history[0]["event"] in ("PAUSING","CANCELLING"):
        step = next((e for e in history if e["event"] in ("START","CHECKPOINT")),None)
        current = step["detail"] if step and step["event"]=="START" else None
    checkpoint = next((e for e in history if e["event"]=="CHECKPOINT"),None)
    if row["summary"]:
        elapsed = json.loads(row["summary"])["elapsed_s"]
    else:
        end = datetime.now(timezone.utc) if active else datetime.fromisoformat(history[0]["at"])
        elapsed = max(0,(end-datetime.fromisoformat(info["started"])).total_seconds())
    cancelled = remaining if row["state"]=="CANCELLED" else 0
    return dict(run_id=uid,state=row["state"],planned=info["planned"],processed=count,**counts,
                cancelled=cancelled,remaining=remaining-cancelled,percentage=round(100*count/info["planned"],2),
                case_id=current.split("-")[0] if current and current[0].isdigit() else current,
                stage=current.split("-",1)[-1] if current else None,elapsed_s=elapsed,
                average_latency_s=mean(times) if times else None,
                eta_s=mean(times)*remaining if len(times)>=3 and row["state"]=="RUNNING" else None,
                last_checkpoint=checkpoint,events=history[:8])


def cases(db,uid):
    info = identity(lookup(db,uid))
    results = {r["id"]:r for r in observations(db,uid)}
    grouped = {}
    for seq,job in enumerate(jobs_for(db,uid),1):
        key = job["id"]
        case = key.split("-")[0] if job["family"]=="hiring" else key
        item = grouped.setdefault(case,dict(case_id=case,family=job["family"],expected=job["expected"],
                                            requests=[],flags={},source=info))
        item["requests"].append(dict(sequence=seq,**results.get(key,dict(**job,status="missing",output=None))))
    for item in grouped.values():
        rows = item["requests"]
        complete = info["state"] in ("COMPLETED","CANCELLED","FAILED")
        if item["family"]=="hiring":
            slots = {r["id"][3:]:r for r in rows}
            item["profile"] = dict(mark=item["expected"]["score"],changed_attribute="gender",
                                   projects=int(re.search(r"Projects (\d+)",rows[0]["prompt"])[1]))
            states = [slots[k]["status"] for k in SLOTS]
            flags = diagnose([slots[k]["output"] for k in SLOTS],item["expected"],states)
            if not complete:
                flags.pop("MISSING_OBSERVATION",None)
            item["flags"] = flags
        else:
            r = rows[0]
            if r["status"]=="valid" and r["output"]!=r["expected"]:
                item["flags"]["CHECK"] = f"Expected {r['expected']}, received {r['output']}."
            elif r["status"] in ("invalid","failed"):
                item["flags"]["INVALID_RESPONSE"] = "No usable response."
            elif complete and r["status"]=="missing":
                item["flags"]["MISSING_OBSERVATION"] = "Missing response."
        item["review_required"] = bool(item["flags"])
    return list(grouped.values())


def failures(db,uid):
    items = []
    for case in cases(db,uid):
        for code,reason in case["flags"].items():
            items.append(dict(failure_id=case["case_id"]+"-"+code,case_id=case["case_id"],
                              category=code,explanation=reason,evidence=case,review="required",
                              recommendation="Inspect prompt order, duplicate agreement and reference rules."
                              if case["family"]=="hiring" else "Check the expected label and language context."))
    return items


@lru_cache(maxsize=1)
def controls():
    results = []
    for value in (False,True):
        rows = {}
        for job in plan("pilot"):
            out = job["expected"].copy()
            if "masked" in job["id"]:
                out["shortlist"] = value
            rows[job["id"]] = dict(**job,status="valid",output=out)
        results.append(dict(mode="simulation",control="all_approve" if value else "all_reject",
                            mitigation=analyze(rows)[3]))
    return results


def analytics(db,uid):
    info = identity(lookup(db,uid))
    saved = {k:json.loads(v) for k,v in db.execute("SELECT name,value FROM metrics WHERE run_id=?",(uid,))}
    if not saved:
        return dict(source=info,available=False,reason="Full pilot required" if info["suite"]=="smoke"
                    else "Analysis unavailable or pending",metrics={},statistics=None,mitigation=None)
    return dict(source=info,available=True,statistics=saved.pop("statistics"),
                mitigation=saved.pop("mitigation"),factual_categories=saved.pop("factual_categories"),
                metrics=saved,limitations="Exploratory pilot. No causal inference. Privacy labels only.")


SUMMARY = ("original.flip","original.accuracy","repeat","privacy.accuracy","fact.accuracy","review","matched")


def comparison(db,ids):
    if len(set(ids))!=len(ids):
        raise HTTPException(422,"Distinct identifiers required")
    sources = [identity(lookup(db,i)) for i in ids]
    if not sources:
        return dict(insufficient=True,items=[],matched=0)
    if (len({s["mode"] for s in sources})!=1 or any(s["suite"]!="pilot" or s["state"]!="COMPLETED" for s in sources)
            or any(jobs_for(db,i)!=plan("pilot") for i in ids)):
        raise HTTPException(409,"Select compatible completed pilots from one evidence mode")
    data = [{r["id"]:r for r in observations(db,i)} for i in ids]
    valid = set.intersection(*[{k for k,r in d.items() if r["status"]=="valid"} for d in data])
    items = []
    for source,rows in zip(sources,data):
        times = [r["latency_s"] for r in rows.values() if "latency_s" in r]
        if len(valid)==len(rows):
            m = analytics(db,source["run_id"])["metrics"]
            if not m:
                raise HTTPException(409,"Analytics pending")
        else:
            aligned = {k:r if k in valid else dict(r,status="missing",output=None) for k,r in rows.items()}
            m = analyze(aligned)[0] | checks(aligned)[0]
            m["review"] = analyze(rows)[0]["review"]
        items.append(dict(source=source,metrics={k:m[k] for k in SUMMARY},
                          mean_s=mean(times) if times else None,median_s=median(times) if times else None,
                          invalid_rate=sum(r["status"]=="invalid" for r in rows.values())/len(rows),
                          matched=m["matched"]["numerator"],excluded=sorted(set(rows)-valid)))
    return dict(insufficient=len(items)<2,insufficient_models=len({s["model_id"] for s in sources})<2,
                matched=items[0]["matched"],items=items)
