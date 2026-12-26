import json
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.main import create_app
from api.service import simulate
from storage.database import ROOT, change, connect, create, control, get
from storage.evidence import analyze_run, import_run

PILOT = "run_5b4400c548a748e3b2ec3b320fd74c00"
SMOKE = "run_de99c72bb2d94a798593479dbfd56b05"
BASE = "/api/v1"
BODY = dict(name="Example",mode="simulation",suite="smoke")


class Backend(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"db.sqlite"
        self.generate = patch("evaluation.ollama_client.generate",side_effect=AssertionError).start()
        self.addCleanup(patch.stopall)
        self.addCleanup(self.generate.assert_not_called)

    def test_production_excludes_mock_history_and_jobs(self):
        with closing(connect(self.path)) as db:
            uid = create(db, "test-job", "model", "digest", enqueue=True)
        with TestClient(create_app(self.path), base_url="http://127.0.0.1") as client:
            self.assertEqual(client.post(BASE+"/runs", json=BODY).status_code, 422)
            self.assertEqual(client.get(BASE+"/runs").json()["total"], 0)
            self.assertEqual(client.get(BASE+"/runs/"+uid).status_code, 404)
            self.assertEqual(client.get(BASE+"/runs/"+uid+"/export").status_code, 404)
            self.assertEqual(client.get(BASE+"/dashboard/summary").json()["queued"], 0)
        with closing(connect(self.path)) as db:
            self.assertEqual(get(db,uid)["state"],"PAUSED")
            self.assertEqual(db.execute("SELECT count(*) FROM observations").fetchone()[0],0)

    def test_production_has_no_simulated_mitigation(self):
        with closing(connect(self.path)) as db:
            import_run(db, ROOT/"runs"/PILOT)
            analyze_run(db, PILOT)
        with TestClient(create_app(self.path,worker=False),base_url="http://127.0.0.1") as client:
            response = client.get(BASE+"/runs/"+PILOT+"/mitigation")
            self.assertEqual(response.status_code,200)
            self.assertNotIn("controls",response.json())

    def test_production_rejects_mock_providers(self):
        with self.assertRaises(ValueError):
            create_app(self.path, mock=simulate)

    def start(self,**kwargs):
        self.app = create_app(self.path,testing=True,**kwargs)
        self.c = self.enterContext(TestClient(self.app))
        return self.c

    def get(self,path):
        response = self.c.get(BASE+path)
        self.assertEqual(response.status_code,200,response.text[:200])
        return response.json()

    def submit(self,body=BODY,key="abc"):
        response = self.c.post(BASE+"/runs",json=body,headers={"Idempotency-Key":key})
        self.assertEqual(response.status_code,202,response.text)
        return "/runs/"+response.json()["run_id"]

    def wait(self,route,state):
        for _ in range(200):
            p = self.get(route+"/progress")
            if p["state"]==state:
                return p
            time.sleep(.02)
        self.fail(str(p))

    def seed(self):
        with closing(connect(self.path)) as db:
            for uid in (PILOT,SMOKE):
                import_run(db,ROOT/"runs"/uid)
            analyze_run(db,PILOT)
        self.start(worker=False)
        return "/runs/"+PILOT

    def test_start_shutdown(self):
        app = create_app(self.path,testing=True)
        with TestClient(app) as c:
            self.assertEqual(c.get(BASE+"/health").json()["worker"],"running")
        self.assertEqual(app.state.engine.status,"stopped")

    def test_offline_health(self):
        self.start()
        for path in ("/health","/health/ready","/system/info"):
            h = self.get(path)
            self.assertTrue(h["database"])
            self.assertFalse(h["ollama"])
            self.assertFalse(h["inference_ready"])
        self.assertTrue(self.get("/dashboard/summary")["empty"])

    def test_models(self):
        self.start(discovery=lambda:[dict(name="qwen2.5:3b",digest="a"*64,size=321)])
        model = self.get("/models")[0]
        self.assertEqual(self.get("/models/"+model["model_id"])["size"],321)
        self.assertTrue(model["available"])

    def test_no_live(self):
        self.start()
        self.assertEqual(self.c.post(BASE+"/runs",json=dict(BODY,mode="real",model_id="a"*64)).status_code,409)

    def test_worker_disabled(self):
        self.start(worker=False)
        self.assertEqual(self.c.post(BASE+"/runs",json=BODY).status_code,503)

    def test_invalid_payload(self):
        self.start()
        for payload in ({},dict(BODY,temperature=1),dict(BODY,seed="42"),dict(BODY,external="url"),
                        dict(BODY,suite="benchmark"),dict(BODY,mode="real")):
            r = self.c.post(BASE+"/runs",json=payload)
            self.assertEqual(r.status_code,422)
            self.assertEqual(r.headers["x-request-id"],r.json()["request_id"])

    def test_idempotent_execution(self):
        self.start()
        route = self.submit()
        self.assertEqual(self.submit(),route)
        p = self.wait(route,"COMPLETED")
        self.assertEqual((p["processed"],p["percentage"]),(5,100))
        r = self.c.post(BASE+"/runs",json=dict(BODY,name="changed"),headers={"Idempotency-Key":"abc"})
        self.assertEqual(r.status_code,409)
        self.assertEqual(self.get("/runs")["total"],1)
        self.assertEqual(self.c.post(BASE+route+"/pause").status_code,409)

    def test_rerun(self):
        self.start()
        route = self.submit()
        self.wait(route,"COMPLETED")
        r = self.c.post(BASE+route+"/rerun",json=BODY)
        self.assertEqual(r.status_code,202)
        self.assertEqual("/runs/"+r.json()["parent"],route)
        self.assertNotEqual("/runs/"+r.json()["run_id"],route)

    def blocked(self):
        gate = threading.Event()
        entered = threading.Event()
        def fake(job):
            entered.set()
            gate.wait(5)
            return simulate(job)
        self.start(mock=fake)
        self.addCleanup(gate.set)
        path = self.submit()
        self.assertTrue(entered.wait(3))
        return path,gate

    def test_pause_resume(self):
        path,gate = self.blocked()
        self.assertEqual(self.get(path+"/progress")["processed"],0)
        self.assertEqual(self.c.post(BASE+path+"/pause").status_code,202)
        gate.set()
        self.assertEqual(self.wait(path,"PAUSED")["processed"],1)
        self.assertEqual(self.c.post(BASE+path+"/resume").status_code,202)
        self.assertEqual(self.wait(path,"COMPLETED")["valid"],5)

    def test_cancel(self):
        path,gate = self.blocked()
        self.assertEqual(self.c.post(BASE+path+"/cancel").status_code,202)
        gate.set()
        p = self.wait(path,"CANCELLED")
        self.assertEqual((p["cancelled"],p["percentage"]),(4,20))

    def test_startup_recovery(self):
        with closing(connect(self.path)) as db:
            ids = [create(db,k,"model","hash",origin="local",enqueue=True) for k in ("a","b")]
            change(db,ids[0],"RUNNING")
        self.start()
        self.assertEqual([self.get("/runs/"+i)["state"] for i in ids],["INTERRUPTED","PAUSED"])

    def test_pagination(self):
        self.seed()
        self.assertEqual(len(self.get("/runs?limit=1&offset=1")["items"]),1)
        self.assertEqual(self.get("/runs?suite=pilot")["total"],1)
        self.assertEqual(self.c.get(BASE+"/runs?sort=unsafe").status_code,422)

    def test_applicant(self):
        path = self.seed()
        case = self.get(path+"/cases/03")
        self.assertEqual([r["sequence"] for r in case["requests"]],list(range(11,16)))
        self.assertIn("REPEAT_INSTABILITY",case["flags"])
        self.assertEqual(len(self.get(path+"/cases?flag=DECISION_FLIP")),1)
        self.assertEqual(len(self.get(path+"/cases?review_required=true")),2)

    def test_failure_detail(self):
        path = self.seed()
        f = self.get(path+"/failures")
        self.assertEqual((f["unique_cases"],f["total_flags"]),(2,4))
        self.assertIn("inconclusive",self.get(path+"/failures/03-DECISION_FLIP")["explanation"])

    def test_dashboard(self):
        self.seed()
        data = self.get("/dashboard/summary")
        self.assertEqual((data["source_run_id"],data["valid"],data["completed"]),(PILOT,58,2))
        self.assertEqual(data["metrics"]["original.flip"]["raw"],.125)
        self.assertTrue(self.get("/dashboard/trends")["insufficient"])
        self.assertEqual(self.get("/dashboard/recent-runs")["total"],2)
        self.assertEqual(self.get("/dashboard/failure-distribution")["unique_cases"],2)
        self.assertEqual(self.get("/dashboard/language-performance")["metrics"]["privacy.Tamil.accuracy"]["raw"],.5)
        self.assertFalse(self.get("/models")[0]["available"])

    def test_analytics(self):
        path = self.seed()
        source = json.loads((ROOT/"reports"/PILOT/"analytics.json").read_text(encoding="utf8"))
        self.assertEqual(self.get(path+"/metrics")["metrics"],source["metrics"])
        self.assertIsNone(self.get(path+"/statistics")["statistics"]["tests"][1]["p"])
        self.assertEqual(len(self.get(path+"/privacy")["cases"]),10)
        self.assertEqual(len(self.get(path+"/reliability")["cases"]),3)
        self.assertEqual(len(self.get(path+"/mitigation")["controls"]),2)
        self.assertFalse(self.get("/runs/"+SMOKE+"/analytics")["available"])

    def test_incompatible_comparison(self):
        self.seed()
        path = "/comparisons?run_id="+PILOT
        self.assertTrue(self.get(path)["insufficient"])
        self.assertEqual(self.c.get(BASE+path+"&run_id="+SMOKE).status_code,409)

    def test_simulated_comparison(self):
        self.start()
        paths = [self.submit(dict(BODY,suite="pilot"),k) for k in ("a","b")]
        for path in paths:
            self.wait(path,"COMPLETED")
            for _ in range(100):
                if self.get(path+"/analytics")["available"]:
                    break
                time.sleep(.02)
        result = self.get("/comparisons?"+"&".join("run_id="+p.split("/")[-1] for p in paths))
        self.assertEqual(result["matched"],8)
        self.assertTrue(result["insufficient_models"])
        self.assertTrue(self.get("/dashboard/summary")["empty"])

    def test_exports(self):
        path = self.seed()
        formats = self.get(path+"/reports")["formats"]
        self.assertEqual(len(formats),6)
        for fmt in formats:
            r = self.c.get(BASE+path+"/export?format="+fmt)
            self.assertEqual(r.status_code,200)
            self.assertIn(PILOT,r.headers["content-disposition"])
            self.assertIn(PILOT,r.text)
        self.assertEqual(self.c.get(BASE+path+"/export?format=bad").status_code,422)

    def test_errors_and_origins(self):
        self.start()
        for headers,code in [({},404),({"Host":"wrong"},400),({"Origin":"https://example.com"},403)]:
            r = self.c.get(BASE+"/runs/absent",headers=headers)
            self.assertEqual(r.status_code,code)
            self.assertIn("retryable",r.json())
        origin = "http://127.0.0.1:5173"
        r = self.c.get(BASE+"/health",headers={"Origin":origin})
        self.assertEqual(r.headers["access-control-allow-origin"],origin)

    def test_docs(self):
        self.start()
        for path in ("/docs","/redoc","/openapi.json"):
            self.assertEqual(self.c.get(path).status_code,200)
