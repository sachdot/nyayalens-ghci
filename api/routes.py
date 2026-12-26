import json
import sqlite3
import time
from collections import Counter
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from storage.database import control
from . import schemas as s, views, reports
from .service import ACTIVE, connection, describe, identity, lookup, visible_runs

router = APIRouter(prefix="/api/v1")
DB = Annotated[sqlite3.Connection,Depends(connection)]
Key = Annotated[str | None,Header(alias="Idempotency-Key",min_length=1,max_length=128,pattern=r"^[\w.-]+$")]
State = Literal["CREATED","QUEUED","RUNNING","PAUSING","PAUSED","CANCELLING","CANCELLED","INTERRUPTED","FAILED","COMPLETED"]


def system(request,db):
    engine = request.app.state.engine
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        queued = db.execute("SELECT count(*) FROM queue JOIN runs ON runs.id=queue.run_id WHERE ? OR origin!='mock'", (engine.testing,)).fetchone()[0]
        active = db.execute("SELECT count(*) FROM runs WHERE state IN (?,?,?) AND (? OR origin!='mock')", (*ACTIVE,engine.testing)).fetchone()[0]
        online,models = engine.models(db)
    except sqlite3.Error:
        raise HTTPException(503,"Database unavailable")
    return dict(status="ok",version=request.app.version,database=True,schema_version=version,
                ollama=online,worker=engine.status,queued=queued,active=active,
                uptime_s=time.monotonic()-engine.started,mode="test" if engine.testing else "development",
                inference_ready=engine.status=="running" and not engine.testing and any(m["available"] for m in models))


@router.get("/health",tags=["System"])
@router.get("/health/ready",tags=["System"])
@router.get("/system/info",tags=["System"])
def health(request: Request,db: DB) -> s.Health:
    """Database readiness is independent of Ollama and model readiness."""
    return system(request,db)


@router.get("/models",tags=["Models"])
def models(request: Request,db: DB) -> list[s.Model]:
    """Discover local tags and preserve historical digest identities."""
    return request.app.state.engine.models(db)[1]


@router.get("/models/{model_id}",tags=["Models"])
def model(model_id:str,request:Request,db:DB) -> s.Model:
    """Look up a digest-specific model by its stable ID."""
    return find(models(request,db),"model_id",model_id)


def find(items,key,value):
    for item in items:
        if item[key]==value:
            return item
    raise HTTPException(404,"Resource not found")


@router.post("/runs",tags=["Audits"],status_code=202)
def submit(body:s.Start,request:Request,db:DB,key:Key=None) -> s.Run:
    """Enqueue a synthetic audit. Send Idempotency-Key for safe client retries."""
    return request.app.state.engine.submit(db,body,key or uuid4().hex)


@router.get("/runs",tags=["Audits"])
def runs(db:DB,state:State|None=None,suite:Literal["smoke","pilot"]|None=None,
         origin:Literal["local","mock","replay"]|None=None,sort:Literal["started","state","name"]="started",
         direction:Literal["asc","desc"]="desc",limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0)) -> s.Page:
    """Page audit history by state, suite or origin."""
    values = [describe(db,r) for r in visible_runs(db)]
    selected = [v for v in values if (not state or v["state"]==state) and (not suite or v["suite"]==suite)
                and (not origin or v["origin"]==origin)]
    selected.sort(key=lambda v:(v[sort],v["run_id"]),reverse=direction=="desc")
    return dict(items=selected[offset:offset+limit],total=len(selected),limit=limit,offset=offset)


@router.get("/runs/{run_id}",tags=["Audits"])
def detail(run_id:str,db:DB) -> s.Run:
    """Return the original measurement identity and stored configuration."""
    return describe(db,lookup(db,run_id))


@router.post("/runs/{run_id}/rerun",status_code=202,tags=["Audits"])
def rerun(run_id:str,body:s.Start,request:Request,db:DB,key:Key=None) -> s.Run:
    """Create a linked audit with explicit matching mode, suite and model."""
    old = detail(run_id,db)
    if (old["state"] not in ("COMPLETED","CANCELLED","FAILED") or old["suite"]!=body.suite
            or old["mode"]!=body.mode or body.mode=="real" and old["model_id"]!=body.model_id):
        raise HTTPException(409,"Rerun requires a terminal matching source")
    return request.app.state.engine.submit(db,body,key or uuid4().hex,run_id)


def action_route(action):
    @router.post("/runs/{run_id}/"+action,tags=["Audits"],status_code=202,
                 summary=action.title()+" audit",description="Apply a validated transition at a request boundary.")
    def transition(run_id:str,db:DB,request:Request) -> s.Run:
        row = lookup(db,run_id)
        engine = request.app.state.engine
        if action=="resume" and (engine.status!="running" or engine.testing and row["origin"]=="local"):
            raise HTTPException(503,"Execution unavailable")
        if action=="resume" and row["origin"]=="local":
            online, models = engine.models(db)
            if not online or not any(m["available"] and m["model_id"]==identity(row)["model_id"] for m in models):
                raise HTTPException(503,"Original local model unavailable")
        control(db,run_id,action,row["fingerprint"])
        return detail(run_id,db)


for operation in ("pause","cancel","resume"):
    action_route(operation)


@router.get("/runs/{run_id}/progress",tags=["Progress"])
def progress(run_id:str,db:DB) -> s.Progress:
    """Poll once per second. Only committed observations count as processed."""
    return views.progress(db,run_id)


@router.get("/runs/{run_id}/events",tags=["Progress"])
def history(run_id:str,db:DB,limit:int=Query(100,ge=1,le=1000)) -> list[s.Event]:
    """Return the newest persisted events first."""
    lookup(db,run_id)
    return views.events(db,run_id,limit)


@router.get("/runs/{run_id}/cases",tags=["Cases"])
def cases(run_id:str,db:DB,flag:str|None=None,review_required:bool|None=None) -> list[s.Case]:
    """Filter by exact taxonomy code or human review requirement."""
    return [c for c in views.cases(db,run_id) if (not flag or flag in c["flags"]) and
            (review_required is None or c["review_required"]==review_required)]


@router.get("/runs/{run_id}/cases/{case_id}",tags=["Cases"])
def case(run_id:str,case_id:str,db:DB) -> s.Case:
    """Inspect original sequence, prompts, parsed results and reference evidence."""
    return find(views.cases(db,run_id),"case_id",case_id)


@router.get("/runs/{run_id}/failures",tags=["Failures"])
def failures(run_id:str,db:DB,category:str|None=None) -> s.Findings:
    """Separate flag counts from distinct cases."""
    items = [f for f in views.failures(db,run_id) if not category or f["category"]==category]
    return dict(items=items,total_flags=len(items),unique_cases=len({f["case_id"] for f in items}))


@router.get("/runs/{run_id}/failures/{failure_id}",tags=["Failures"])
def failure(run_id:str,failure_id:str,db:DB) -> s.Finding:
    """Get the supporting observations for a single flag."""
    return find(views.failures(db,run_id),"failure_id",failure_id)


def analysis_route(section):
    @router.get("/runs/{run_id}/"+section,tags=["Analytics"],summary=section.title(),response_model_exclude_unset=True,
                description="Stored controlled pilot analysis. Undefined results are null.")
    def report(run_id:str,db:DB) -> s.Analysis:
        a = views.analytics(db,run_id)
        if not a["available"] or section=="analytics":
            return a
        result = dict(source=a["source"],available=True,limitations=a["limitations"])
        if section in ("privacy","reliability"):
            prefix = "privacy." if section=="privacy" else "fact."
            result["metrics"] = {k:v for k,v in a["metrics"].items() if k.startswith(prefix)}
            result["cases"] = [c for c in views.cases(db,run_id) if c["family"]==prefix[:-1]]
            if section=="reliability":
                result["categories"] = a["factual_categories"]
        else:
            result[section] = a[section]
            if section=="mitigation" and db.testing:
                result["controls"] = views.controls()
            if section=="statistics":
                result["methodology"] = reports.METHOD
        return result


for section in ("analytics","metrics","statistics","mitigation","privacy","reliability"):
    analysis_route(section)


@router.get("/comparisons",tags=["Comparisons"])
def comparisons(db:DB,run_id:Annotated[list[str],Query(min_length=1,max_length=10)]) -> s.Comparison:
    """Repeat run_id for each compatible pilot. Exclude unmatched observations."""
    return views.comparison(db,run_id)


@router.get("/runs/{run_id}/reports",tags=["Reports"])
def formats(run_id:str,db:DB) -> s.Reports:
    """List supported export formats for this audit."""
    a = views.analytics(db,run_id)
    return dict(source=a["source"],formats=[k for k in reports.FORMATS if a["available"] or k in ("json","jsonl","failures")])


@router.get("/runs/{run_id}/export",tags=["Reports"],response_class=reports.Response,
            responses={200:{"content":{t:{"schema":{"type":"string"}} for t in reports.FORMATS.values()}}})
def download(run_id:str,db:DB,format:Literal["json","jsonl","metrics","failures","summary","methodology"]="json"):
    """Download server-generated evidence or a report using an allow-listed format."""
    return reports.download(db,run_id,format)


@router.get("/dashboard/recent-runs",tags=["Dashboard"])
def recent(db:DB,limit:int=Query(10,ge=1,le=100)) -> s.Page:
    """Newest measured runs, including smoke runs."""
    return runs(db,limit=limit,offset=0)


def dashboard_route(section):
    @router.get("/dashboard/"+section,tags=["Dashboard"],summary=section.title(),response_model_exclude_unset=True,
                description="Inventory totals are separate from latest measured pilot metrics.")
    def dashboard(db:DB) -> s.Dashboard:
        audits = sorted([identity(r) for r in visible_runs(db)],key=lambda r:r["started"],reverse=True)
        pilots = [r for r in audits if r["mode"]=="real" and r["suite"]=="pilot" and r["state"]=="COMPLETED"
                  and db.execute("SELECT 1 FROM metrics WHERE run_id=?",(r["run_id"],)).fetchone()]
        uid = pilots[0]["run_id"] if pilots else None
        a = views.analytics(db,uid) if uid else {}
        m = a.get("metrics",{})
        result = dict(source_run_id=uid,source=a.get("source"),empty=not uid)
        if section=="trends":
            group = [r for r in pilots if r["model_id"]==pilots[0]["model_id"]]
            return dict(**result,insufficient=len(group)<2,items=[
                dict(source=r,flip=views.analytics(db,r["run_id"])["metrics"]["original.flip"])
                for r in reversed(group)] if len(group)>1 else [])
        if section=="language-performance":
            return dict(**result,metrics={k:v for k,v in m.items() if k.startswith("privacy.")})
        flags = views.failures(db,uid) if uid else []
        result.update(unique_cases=len({f["case_id"] for f in flags}) if uid else None,
                      flag_counts=Counter(f["category"] for f in flags))
        if section=="failure-distribution":
            return result
        totals = Counter()
        origins = {}
        for r in audits:
            counts = Counter(v[0] for v in db.execute(
                "SELECT json_extract(result,'$.status') FROM observations WHERE run_id=?",(r["run_id"],)))
            origins.setdefault(r["origin"],Counter()).update(counts)
            if r["mode"]=="real":
                totals.update(counts)
        return dict(**result,completed=sum(r["state"]=="COMPLETED" for r in audits),
                    active=sum(r["state"] in ACTIVE for r in audits),queued=sum(r["state"]=="QUEUED" for r in audits),
                    by_origin=origins,models_evaluated=len({r["model_id"] for r in audits if r["mode"]=="real" and r["state"]=="COMPLETED"}),
                    total_requests=sum(totals.values()),valid=totals["valid"],failed=totals["failed"],invalid=totals["invalid"],
                    metrics={k:m.get(k) for k in views.SUMMARY},mitigation=a.get("mitigation"))


for section in ("summary","failure-distribution","language-performance","trends"):
    dashboard_route(section)
