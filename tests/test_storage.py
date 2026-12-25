import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from storage.cli import KEYS
from storage.database import ROOT, connect, control, create, get, observations, transaction
from storage.evidence import analyze_run, export_run, import_run, integrity, read_bundle
from storage.worker import recover, run_next

PILOT = "run_5b4400c548a748e3b2ec3b320fd74c00"
SMOKE = "run_de99c72bb2d94a798593479dbfd56b05"


def correct(job):
    return dict(status="valid",output=job["expected"])


class Storage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder/"test.sqlite3"
        self.db = connect(self.path)
        self.addCleanup(self.db.close)

    def queued(self,key="key",mode="smoke"):
        uid = create(self.db,key,"mock","abc",mode)
        control(self.db,uid,"enqueue")
        return uid

    def state(self,uid):
        return get(self.db,uid)["state"]

    def test_migration_reopen_and_foreign_key(self):
        with closing(connect(self.path)) as second:
            self.assertEqual(second.execute("PRAGMA user_version").fetchone()[0],2)
            with self.assertRaises(sqlite3.IntegrityError):
                second.execute("INSERT INTO queue(run_id) VALUES('absent')")
        self.assertEqual(integrity(self.db),"ok")

    def test_rollback(self):
        with self.assertRaises(RuntimeError):
            with transaction(self.db):
                self.db.execute("INSERT INTO models(name,digest) VALUES('x','y')")
                raise RuntimeError
        self.assertIsNone(self.db.execute("SELECT * FROM models").fetchone())

    def test_submission_keys_and_models(self):
        uid = self.queued()
        self.assertEqual(create(self.db,"key","mock","abc","smoke"),uid)
        with self.assertRaises(ValueError):
            create(self.db,"key","mock","changed","smoke")
        create(self.db,"other","mock","changed","smoke")
        self.assertEqual(self.db.execute("SELECT count(*) FROM models").fetchone()[0],2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM queue").fetchone()[0],1)

    def test_fifo(self):
        a,b = self.queued("a"),self.queued("b")
        self.assertEqual(run_next(self.db,correct),a)
        self.assertEqual(run_next(self.db,correct),b)
        self.assertIsNone(run_next(self.db,correct))
        self.assertEqual(self.state(b),"COMPLETED")

    def test_invalid_transition(self):
        uid = self.queued()
        with self.assertRaises(ValueError):
            control(self.db,uid,"enqueue")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE runs SET state='COMPLETED'")
        control(self.db,uid,"cancel")
        self.assertEqual(self.state(uid),"CANCELLED")
        with self.assertRaises(ValueError):
            control(self.db,uid,"resume")
        self.assertIsNone(run_next(self.db,correct))

    def test_pause_and_resume(self):
        uid = self.queued()
        with closing(connect(self.path)) as second:
            def pause(job):
                control(second,uid,"pause")
                self.assertEqual(self.state(uid),"PAUSING")
                return correct(job)
            run_next(self.db,pause)
        self.assertEqual(self.state(uid),"PAUSED")
        self.assertEqual(len(observations(self.db,uid)),1)
        with self.assertRaises(ValueError):
            control(self.db,uid,"resume","different")
        control(self.db,uid,"resume",get(self.db,uid)["fingerprint"])
        run_next(self.db,correct)
        self.assertEqual(len(observations(self.db,uid)),5)

    def test_changed_jobs_block_resume(self):
        uid = self.queued()
        control(self.db,uid,"pause")
        self.db.execute("UPDATE requests SET job='{}' WHERE seq=1")
        with self.assertRaises(ValueError):
            control(self.db,uid,"resume",get(self.db,uid)["fingerprint"])

    def test_running_cancel(self):
        uid = self.queued()
        def stop(job):
            control(self.db,uid,"cancel")
            self.assertEqual(self.state(uid),"CANCELLING")
            return correct(job)
        run_next(self.db,stop)
        self.assertEqual(self.state(uid),"CANCELLED")
        self.assertEqual(len(observations(self.db,uid)),1)

    def test_single_worker(self):
        uid = self.queued()
        with closing(connect(self.path)) as second:
            def compete(job):
                with self.assertRaises(RuntimeError):
                    run_next(second,correct)
                with self.assertRaises(RuntimeError):
                    recover(second)
                return correct(job)
            run_next(self.db,compete)
        self.assertEqual(self.state(uid),"COMPLETED")

    def test_failed_request(self):
        uid = self.queued()
        run_next(self.db,lambda job: dict(status="failed",output=None,reason="timeout"))
        self.assertEqual(self.state(uid),"FAILED")
        self.assertEqual(self.db.execute("SELECT detail FROM failures").fetchone()[0],"timeout")
        self.assertEqual(len(observations(self.db,uid)),1)

    def test_bad_worker_response(self):
        uid = self.queued()
        with self.assertRaises(ValueError):
            run_next(self.db,lambda job: dict(status="valid",output=dict(score=True,shortlist=True)))
        self.assertEqual(self.state(uid),"FAILED")
        self.assertEqual(observations(self.db,uid),[])

    def test_real_and_mock_separation(self):
        uid = create(self.db,"x","model","digest",origin="local")
        control(self.db,uid,"enqueue")
        with self.assertRaises(ValueError):
            run_next(self.db,correct)
        with self.assertRaises(ValueError):
            run_next(self.db)
        self.assertEqual(self.state(uid),"QUEUED")

    def test_process_crash_after_ten(self):
        uid = self.queued(mode="pilot")
        child = """
import os, sys
from storage.database import connect
from storage.worker import run_next
db = connect(sys.argv[1])
def mock(job):
    if db.execute('SELECT count(*) FROM observations').fetchone()[0] == 10:
        os._exit(73)
    return dict(status='valid',output=job['expected'])
run_next(db,mock)
"""
        result = subprocess.run([sys.executable,"-B","-c",child,str(self.path)],cwd=ROOT,timeout=30)
        self.assertEqual(result.returncode,73)
        first = observations(self.db,uid)
        self.assertEqual(len(first),10)
        self.assertEqual(self.state(uid),"RUNNING")
        with closing(connect(self.path)) as restarted:
            self.assertEqual(recover(restarted),1)
            self.assertEqual(self.state(uid),"INTERRUPTED")
            control(restarted,uid,"resume",get(restarted,uid)["fingerprint"])
            seen = []
            def remaining(job):
                seen.append(job["id"])
                return correct(job)
            run_next(restarted,remaining)
        rows = observations(self.db,uid)
        self.assertEqual(rows[:10],first)
        self.assertEqual(len(seen),43)
        self.assertEqual(seen,[r["id"] for r in rows[10:]])
        self.assertEqual(len({r["id"] for r in rows}),53)
        self.assertEqual(self.state(uid),"COMPLETED")
        self.assertEqual(self.db.execute("SELECT count(*) FROM events WHERE event='CHECKPOINT'").fetchone()[0],53)
        self.assertEqual(integrity(self.db),"ok")
        print("Mock crash verified: 10 durable + 43 resumed = 53 unique, 53 checkpoints")

    def test_import_twice(self):
        for uid in (PILOT,SMOKE):
            folder = ROOT/"runs"/uid
            self.assertEqual(import_run(self.db,folder),(uid,True))
            self.assertEqual(import_run(self.db,folder),(uid,False))
        self.assertEqual(self.db.execute("SELECT count(*) FROM observations").fetchone()[0],58)
        self.assertEqual(integrity(self.db),"ok")

    def test_export_roundtrip_no_overwrite(self):
        folder = ROOT/"runs"/PILOT
        import_run(self.db,folder)
        copy = export_run(self.db,PILOT,self.folder)
        self.assertEqual(read_bundle(folder),read_bundle(copy))
        self.assertFalse(import_run(self.db,copy)[1])
        with self.assertRaises(FileExistsError):
            export_run(self.db,PILOT,self.folder)

    def test_import_corrupt_last_row_rollback(self):
        import_run(self.db,ROOT/"runs"/SMOKE)
        folder = export_run(self.db,SMOKE,self.folder)
        file = folder/"observations.jsonl"
        rows = read_bundle(folder)[1]
        rows[-1]["output"]["score"] = True
        file.write_text("\n".join(map(json.dumps,rows)))
        with closing(connect(self.folder/"empty.db")) as empty:
            with self.assertRaises(ValueError):
                import_run(empty,folder)
            self.assertEqual(empty.execute("SELECT count(*) FROM runs").fetchone()[0],0)
        with self.assertRaises(ValueError):
            import_run(self.db,folder)

    def test_logical_integrity(self):
        import_run(self.db,ROOT/"runs"/SMOKE)
        self.db.execute("UPDATE observations SET result='{}'")
        with self.assertRaises(ValueError):
            integrity(self.db)

    def test_analytics_reconciliation(self):
        import_run(self.db,ROOT/"runs"/PILOT)
        expected = json.loads((ROOT/"reports"/PILOT/"analytics.json").read_text(encoding="utf8"))
        metrics = analyze_run(self.db,PILOT)
        for key in KEYS:
            self.assertEqual(metrics[key],expected["metrics"][key])
        analyze_run(self.db,PILOT)
        saved = dict(self.db.execute("SELECT name,value FROM metrics"))
        self.assertEqual(json.loads(saved["statistics"]),expected["statistics"])
        self.assertEqual(json.loads(saved["mitigation"]),expected["mitigation"])
        self.assertIn("REPEAT_INSTABILITY",dict(self.db.execute("SELECT code,detail FROM failures")))

    def test_checkpoint_history_integrity(self):
        uid = self.queued()
        run_next(self.db,correct)
        self.db.execute("DELETE FROM events WHERE event='CHECKPOINT' AND run_id=?",(uid,))
        with self.assertRaises(ValueError):
            integrity(self.db)

    def test_observation_guard(self):
        uid = self.queued()
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO observations(run_id,request_id,result) VALUES(?,?,?)",
                            (uid,"01-A","{}"))

    def test_case_integrity(self):
        self.queued()
        self.db.execute("UPDATE cases SET expected='{}'")
        with self.assertRaises(ValueError):
            integrity(self.db)
