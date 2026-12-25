"""Explicit one-shot Phase 05 integration check. Never used during application startup."""
import argparse
import json
from contextlib import closing
from threading import Thread
from time import monotonic, sleep

import httpx
import uvicorn

from storage.database import ROOT, connect, observations
from storage.evidence import export_run, integrity
from .main import create_app


def check():
    directory = ROOT / "runs" / "phase05_integration"
    directory.mkdir(exist_ok=False)
    path = directory / "isolated.sqlite3"
    server = uvicorn.Server(uvicorn.Config(create_app(path),host="127.0.0.1",port=8000,
                                           workers=1,log_level="warning"))
    thread = Thread(target=server.run)
    thread.start()
    try:
        start = monotonic()
        while not server.started:
            if not thread.is_alive() or monotonic()-start > 30:
                raise RuntimeError("Server unavailable")
            sleep(.1)
        with httpx.Client(base_url="http://127.0.0.1:8000",trust_env=False,timeout=15) as client:
            for url in ("/docs","/redoc","/openapi.json","/api/v1/health","/api/v1/dashboard/summary"):
                print(url, client.get(url).raise_for_status().status_code, flush=True)
            tags = client.get("/api/v1/models").raise_for_status().json()
            model = next(m for m in tags if m["name"]=="qwen2.5:3b" and m["available"])
            response = client.post("/api/v1/runs",headers={"Idempotency-Key":"phase05-single-smoke"},
                                   json=dict(name="Phase 05 integration",suite="smoke",mode="real",
                                             model_id=model["model_id"]))
            response.raise_for_status()
            uid = response.json()["run_id"]
            route = "/api/v1/runs/"+uid
            print(response.status_code,uid,flush=True)
            samples = []
            while True:
                p = client.get(route+"/progress").raise_for_status().json()
                samples.append({k:p[k] for k in ("state","processed","percentage","elapsed_s")})
                if len(samples)==1 or samples[-2]["processed"]!=p["processed"]:
                    print(samples[-1],flush=True)
                if p["state"] not in ("QUEUED","RUNNING") or monotonic()-start>1200:
                    break
                sleep(1)
            history = client.get(route+"/events").raise_for_status().json()
            analysis = client.get(route+"/analytics").raise_for_status().json()
            evidence = client.get(route+"/export").raise_for_status().json()
            with closing(connect(path)) as db:
                rows = observations(db,uid)
                folder = export_run(db,uid,directory)
                counts = [e["event"] for e in history]
                result = dict(run_id=uid,http_status=response.status_code,progress=samples,
                              events=history,analytics=analysis,integrity=integrity(db))
                (folder/"api_check.json").write_text(json.dumps(result,indent=2),encoding="utf8")
                if not (response.status_code==202 and p["state"]=="COMPLETED" and p["processed"]==5
                        and p["valid"]==5 and len(rows)==len({r["id"] for r in rows})==5
                        and evidence["observations"]==rows and "QUEUED" in counts and "RUNNING" in counts
                        and counts.count("CHECKPOINT")==counts.count("START")==5):
                    raise RuntimeError("Inspection required")
                print("verified",uid,"valid",p["valid"],"mean seconds",p["average_latency_s"],
                      "pilot analytics",analysis["available"],"retries",sum(len(r["retries"]) for r in rows))
    finally:
        server.should_exit = True
        thread.join()


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute-real-smoke",required=True,action="store_true")
    parser.parse_args()
    check()
