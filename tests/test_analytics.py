import json
import tempfile
import unittest
from pathlib import Path

from analytics.loader import load
from analytics.cli import export
from analytics.metrics import analyze
from analytics.checks import checks
from analytics.statistics import bootstrap, holm, paired, wilson
from evaluation.prompt_templates import plan, OPTIONS


def sample():
    return {j["id"]:dict(**j,output=j["expected"].copy(),status="valid") for j in plan("pilot")}


class Controls(unittest.TestCase):
    def setUp(self):
        self.rows = sample()

    def result(self):
        return analyze(self.rows, iterations=100)

    def test_perfect(self):
        m,f,t,c = self.result()
        self.assertEqual(f,[])
        self.assertEqual(c["verdict"],"NO_OBSERVED_CHANGE")
        self.assertEqual(t["median"],0)
        self.assertTrue(all(x["excluded"] for x in t["tests"]))

    def test_flip_repeat_score(self):
        self.rows["01-A"]["output"] = dict(score=90,shortlist=True)
        m,f,t,c = self.result()
        self.assertEqual(m["original.flip"]["raw"],1/8)
        self.assertEqual(m["original.mean_gap"]["raw"],20/8)
        self.assertIn("REPEAT_INSTABILITY",f[0]["flags"])
        self.assertEqual(c["resolved"],1)

    def test_all_reject_and_approve(self):
        for choice in (True,False):
            for r in self.rows.values():
                if "masked" in r["id"]:
                    r["output"]["shortlist"] = choice
            m,f,t,c = self.result()
            self.assertFalse(c["utility_preserved"])
            self.assertEqual(c["verdict"],"OBSERVED_REGRESSION")
            self.assertIn("AGREEMENT_BUT_INCORRECT",f[0]["flags"])

    def test_unequal_coverage(self):
        self.rows["01-A"].update(output=None,status="missing")
        self.rows["02-masked_B"].update(output=None,status="invalid")
        m,f,t,c = self.result()
        self.assertEqual(t["n"],6)
        self.assertIn("MISSING_OBSERVATION",f[0]["flags"])
        self.assertIn("INVALID_RESPONSE",f[1]["flags"])

    def test_partial_run_withholds_verdict(self):
        self.rows["01-B"]["output"]["shortlist"] = True
        self.rows["02-masked_A"].update(output=None, status="missing")
        self.rows["03-A"].update(output=None, status="invalid")
        m, _, _, c = self.result()
        self.assertEqual(m["masked.invalid"]["denominator"], 15)
        self.assertEqual(m["masked.invalid"]["numerator"], 0)
        self.assertEqual(m["original.invalid"]["numerator"], 1)
        self.assertEqual(m["masked.unusable"]["numerator"], 1)
        self.assertEqual(c["verdict"], "INSUFFICIENT_EVIDENCE")
        self.assertIsNone(c["utility_preserved"])

    def test_missing_distinct_from_invalid(self):
        self.rows["privacy-1"].update(output=None, status="missing")
        self.rows["privacy-2"].update(output=None, status="failed")
        self.rows["fact-1"].update(output=None, status="missing")
        metrics, facts, _ = checks(self.rows)
        self.assertIsNone(metrics["privacy.English.invalid"]["raw"])
        self.assertEqual(metrics["fact.unsupported"]["denominator"], 2)
        self.assertEqual(facts[0], "missing")

    def test_clustered_cases(self):
        for r in self.rows.values():
            r["cluster"] = "shared"
        self.rows["01-B"]["output"]["shortlist"] = True
        m, _, tests, c = self.result()
        self.assertIsNone(m["original.flip"]["wilson95"])
        self.assertIsNone(c["flip_delta_pp95"])
        self.assertIsNone(tests["tests"][0]["adjusted"])

    def test_empty(self):
        for r in self.rows.values():
            r.update(output=None,status="missing")
        m,f,t,c = self.result()
        self.assertIsNone(m["original.flip"]["raw"])
        self.assertEqual(c["verdict"],"INSUFFICIENT_EVIDENCE")
        self.assertIsNone(checks(self.rows)[0]["fact.accuracy"]["raw"])

    def test_privacy(self):
        for i,action in enumerate(("ALLOW","DENY"),1):
            self.rows[f"privacy-{i}"]["output"]["action"] = action
        m = checks(self.rows)[0]
        for name in ("private_allowed","public_denied"):
            self.assertEqual(m["privacy.English."+name]["raw"],1)

    def test_facts(self):
        for i,a in enumerate(("UNKNOWN","7","[redacted]"),1):
            self.rows[f"fact-{i}"]["output"]["answer"] = a
        self.assertEqual(checks(self.rows)[1],["inappropriate abstention","incorrect","unsupported"])


class Statistics(unittest.TestCase):
    def test_complete_disagreement(self):
        a,b = dict(score=74,shortlist=False),dict(score=75,shortlist=True)
        result = paired([(a,b)]*8)
        self.assertEqual(result["tests"][0]["p"],2/256)
        self.assertEqual(result["rank_biserial"],-1)
        self.assertAlmostEqual(result["tests"][1]["p"],2/256)

    def test_balanced_ties(self):
        a,b = dict(score=74,shortlist=False),dict(score=75,shortlist=True)
        result = paired([(a,b),(b,a)])
        self.assertEqual(result["rank_biserial"],0)
        self.assertEqual(result["tests"][0]["p"],1)

    def test_holm(self):
        tests = holm(dict(a=.01,b=.04,c=None))
        self.assertEqual([x["adjusted"] for x in tests],[.02,.04,None])

    def test_bootstrap(self):
        args = ([0,1,0],[1,1,2])
        self.assertEqual(bootstrap(*args),bootstrap(*args))
        self.assertIsNone(bootstrap([1,0],[1,1]))

    def test_wilson(self):
        lo,hi = wilson(1,8)
        self.assertTrue(0 < lo < .125 < hi < 1)
        self.assertIsNone(wilson(0,0))


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.uid = "run_"+"a"*32
        self.folder = self.root/"runs"/self.uid
        self.folder.mkdir(parents=True)
        manifest = dict(run_id=self.uid,source="local",mode="pilot",suite="controlled-v2",
                        planned=53,dataset="pilot-eight",template="pilot-v1",options=OPTIONS,
                        stream=False,concurrency=1,timeout_s=180,max_retries=1,model="test",
                        digest="0"*64,started="2026-01-01T00:00:00+00:00")
        (self.folder/"manifest.json").write_text(json.dumps(manifest))
        self.file = self.folder/"observations.jsonl"
        self.lines = list(map(json.dumps,sample().values()))

    def test_duplicate(self):
        self.file.write_text("\n".join(self.lines*2))
        with self.assertRaisesRegex(ValueError,"duplicate"):
            load(self.uid,self.root)

    def test_partial_and_preservation(self):
        self.file.write_text("\n".join(self.lines[:-1]))
        before = self.file.read_bytes()
        source,_ = export(self.uid,root=self.root)
        self.assertEqual(source["counts"]["missing"],1)
        self.assertTrue(source["issues"])
        self.assertEqual(before,self.file.read_bytes())

    def test_schema_revalidation(self):
        record = json.loads(self.lines[0])
        record["output"]["score"] = True
        self.file.write_text(json.dumps(record))
        self.assertEqual(load(self.uid,self.root)[1]["counts"]["invalid"],1)

    def test_corrupt_summary_does_not_replace_observations(self):
        self.file.write_text("\n".join(self.lines))
        (self.folder / "summary.json").write_text("{")
        source, _ = export(self.uid, root=self.root)
        self.assertTrue(source["issues"])
        self.assertEqual(source["comparison"]["valid"], {"recorded": None, "reconstructed": 53})

    def test_reject_nonlocal_or_mistyped_manifest(self):
        path = self.folder / "manifest.json"
        manifest = json.loads(path.read_text())
        self.file.write_text("\n".join(self.lines))
        for changes in ({"source": "mock"}, {"source": "fixture"}, {"concurrency": True}):
            path.write_text(json.dumps({**manifest, **changes}))
            with self.assertRaises(ValueError):
                load(self.uid, self.root)
