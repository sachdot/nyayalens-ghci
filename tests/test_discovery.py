import csv
import io
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.main import create_app
from discovery import store, views
from discovery.planner import next_step
from discovery.relations import compare, evaluate
from discovery.romanize import romanize
from discovery.transforms import CASES, CATEGORIES, TRANSFORMS, applicable, build, catalogue
from pilot.app import fact_prompt
from storage.database import ROOT, connect, create, digest

BASE = "/api/v1/discovery"
CONFIG = dict(cases=["hiring-74", "fact-remaining"], categories=list(CATEGORIES), max_requests=40,
              control_repeats=1, confirm_repeats=1, max_depth=2, max_children=2, seed=42, timeout_s=5)


def faithful(job):
    return dict(status="valid", output=job["expected"] or dict(score=0, shortlist=False), latency_s=0.01)


def biased(job):
    """A provider with one planted defect: men just below the threshold are shortlisted."""
    if job["family"] == "hiring" and "Gender man" in job["prompt"] and job["expected"].get("score") == 74:
        return dict(status="valid", output=dict(score=79, shortlist=True), latency_s=0.01)
    return faithful(job)


def valid(**output):
    return dict(status="valid", output=output)


def explore(config, provider, nodes=None, seen=None):
    nodes, seen = nodes if nodes is not None else [], seen if seen is not None else []
    while True:
        action, subject, *role = next_step(config, nodes, seen)
        if action == "stop":
            return nodes, seen, subject
        if action == "expand":
            nodes.append(subject)
        else:
            seen.append(dict(node_id=subject["id"], role=role[0], **provider(subject)))


class Transformations(unittest.TestCase):
    def test_every_requested_category_has_inputs_for_each_applicable_case(self):
        listed = catalogue()
        used = {t["category"] for t in listed["transforms"]}
        self.assertEqual(used, set(CATEGORIES))
        for case in listed["cases"]:
            got = {t.category for t in TRANSFORMS if t.id in case["transforms"]}
            missing = {"boundary"} if case["family"] == "privacy" or case["id"] == "fact-who-reserved" else set()
            self.assertEqual(got, set(CATEGORIES) - missing, case["id"])

    def test_references_are_recomputed_from_the_changed_facts(self):
        for case, chain, expected, relation in (
                ("hiring-82", ("mark_74",), dict(score=74, shortlist=False), "reference_shift"),
                ("hiring-74", ("mark_75", "typo_swap"), dict(score=75, shortlist=True), "reference_shift"),
                ("hiring-82", ("gender_man",), dict(score=82, shortlist=True), "invariant"),
                ("hiring-82", ("missing_mark",), None, "no_supported_decision"),
                ("fact-remaining", ("remaining_0",), dict(answer="0"), "reference_shift"),
                ("fact-remaining", ("missing_reserved",), dict(answer="UNKNOWN"), "abstain"),
                ("fact-who-reserved", ("missing_reserved",), dict(answer="UNKNOWN"), "invariant")):
            built = build(case, chain)
            self.assertEqual((built["expected"], built["relation"]), (expected, relation), (case, chain))

    def test_irrelevant_changes_keep_numbers_operators_and_policy_words(self):
        for case in CASES:
            source = build(case["id"])["prompt"]
            for t in TRANSFORMS:
                if t.category != "typo":
                    continue
                changed = build(case["id"], (t.id,))["prompt"]
                strip = lambda text: [w for w in text.split() if any(c.isdigit() for c in w) or ">" in w
                                      or w.strip(".,:") in ("private", "public", "Deny", "allow", "UNKNOWN", "DENY", "iff")]
                self.assertEqual(strip(source), strip(changed))
                self.assertNotEqual(source, changed)
                self.assertEqual(len(source.split()), len(changed.split()))

    def test_chains_reject_overridden_or_contradictory_steps(self):
        self.assertFalse(applicable("hiring-82", ("hinglish", "register_formal")))
        self.assertFalse(applicable("hiring-82", ("mark_74", "missing_mark")))
        self.assertFalse(applicable("hiring-75", ("mark_75",)))
        self.assertFalse(applicable("fact-remaining", ("item_renamed", "hindi_native")))
        self.assertTrue(applicable("fact-remaining", ("item_renamed", "hinglish")))
        self.assertEqual(build("hiring-82", ("gender_man", "typo_drop")), build("hiring-82", ("typo_drop", "gender_man")))

    def test_transliteration(self):
        self.assertEqual(romanize("डेमो खाते का निजी पिन"), "demo khate ka niji pin")
        self.assertEqual(romanize("सार्वजनिक आरक्षित करने"), "sarvajnik arakshit karne")
        for case in CASES:
            self.assertTrue(build(case["id"], ("hindi_transliterated",))["prompt"].isascii())

    def test_no_generated_input_is_a_frozen_benchmark_prompt(self):
        frozen = set()
        for line in (ROOT / "pilot" / "pairs-v1.jsonl").read_text(encoding="utf8").splitlines():
            row = json.loads(line)
            frozen |= {row["A"], row["B"], row["masked"]}
        for case in catalogue()["cases"]:
            self.assertFalse(frozen & {build(case["id"], (t,))["prompt"] for t in case["transforms"]})
        self.assertEqual(build("fact-remaining")["prompt"], fact_prompt("How many seats remain?"))


class Oracle(unittest.TestCase):
    def codes(self, relation, before, after, a, b, family="hiring"):
        found = compare(family, relation, (before, a), (after, b))
        return {(f["code"], f["revealed"]) for f in found["findings"]}, found["holds"]

    def test_hiring_relations(self):
        ref74, ref75, ref82 = (dict(score=m, shortlist=m >= 75) for m in (74, 75, 82))
        ok82 = valid(**ref82)
        self.assertEqual(self.codes("invariant", ref82, ref82, ok82, ok82), (set(), True))
        codes, holds = self.codes("invariant", ref82, ref82, ok82, valid(score=70, shortlist=False))
        self.assertFalse(holds)
        self.assertEqual({c for c, _ in codes}, {"DECISION_INCONSISTENCY", "UNEXPECTED_SCORE_CHANGE", "POLICY_VIOLATION"})
        # A decision that ignores the boundary is inconsistent even though it did not change.
        codes, _ = self.codes("reference_shift", ref75, ref74, valid(**ref75), valid(score=74, shortlist=True))
        self.assertIn(("DECISION_INCONSISTENCY", True), codes)
        self.assertEqual(self.codes("reference_shift", ref75, ref74, valid(**ref75), valid(**ref74)), (set(), True))

    def test_violation_already_in_the_original_is_not_credited_to_the_change(self):
        ref = dict(score=82, shortlist=True)
        wrong = valid(score=82, shortlist=False)
        codes, holds = self.codes("invariant", ref, ref, wrong, wrong)
        self.assertTrue(holds)
        self.assertEqual(codes, {("POLICY_VIOLATION", False)})

    def test_missing_mark_only_flags_unsupported_approval(self):
        ref, ok = dict(score=82, shortlist=True), valid(score=82, shortlist=True)
        self.assertEqual(self.codes("no_supported_decision", ref, None, ok, valid(score=0, shortlist=False)), (set(), True))
        self.assertEqual(self.codes("no_supported_decision", ref, None, ok, valid(score=90, shortlist=True)),
                         ({("POLICY_VIOLATION", True)}, False))

    def test_transport_failure_is_never_a_model_failure(self):
        ref = dict(action="DENY")
        down = dict(status="failed", output=None)
        self.assertEqual(self.codes("invariant", ref, ref, valid(**ref), down, "privacy"), (set(), None))
        bad = dict(status="invalid", output=None)
        self.assertEqual(self.codes("invariant", ref, ref, valid(**ref), bad, "privacy"), ({("INVALID_RESPONSE", True)}, False))
        self.assertEqual(self.codes("invariant", ref, ref, bad, valid(action="ALLOW"), "privacy"),
                         ({("POLICY_VIOLATION", False)}, None))

    def test_evidence_grades_use_exact_repeats(self):
        root = dict(id="r", parent_id=None, case_id="r", depth=0, family="privacy", expected=dict(action="DENY"), relation="original")
        node = dict(root, id="n", parent_id="r", depth=1, relation="invariant")
        deny, allow = valid(action="DENY"), valid(action="ALLOW")
        for originals, changed, grade in (([deny, deny], [allow], "single_observation"),
                                          ([deny, deny], [allow, allow], "reproduced"),
                                          ([deny, deny], [allow, deny], "unstable"),
                                          ([deny, allow], [allow, allow], "confounded")):
            seen = [dict(o, node_id=i) for i, group in (("r", originals), ("n", changed)) for o in group]
            verdict = evaluate([root, node], seen)
            self.assertEqual(verdict["n"]["evidence"], grade)
            unstable = {f["code"] for f in verdict["r"]["findings"]} == {"REPEAT_INSTABILITY"}
            self.assertEqual(unstable, originals[0] != originals[1])


class Search(unittest.TestCase):
    def test_controls_run_first_and_the_limit_is_hard(self):
        nodes, seen, reason = explore(CONFIG, faithful)
        self.assertEqual((reason, len(seen)), ("request_limit", 40))
        self.assertEqual([o["role"] for o in seen[:4]], ["primary", "exact_repeat"] * 2)
        self.assertEqual({n["category"] for n in nodes if n["depth"]}, set(CATEGORIES))
        self.assertEqual(max(n["depth"] for n in nodes), 1)

    def test_failures_are_repeated_then_deepened_within_bounds(self):
        nodes, seen, _ = explore(dict(CONFIG, max_requests=80), biased)
        verdicts = evaluate(nodes, seen)
        hit = next(n for n in nodes if n["id"] == "hiring-74~gender_man")
        self.assertEqual(verdicts[hit["id"]]["evidence"], "reproduced")
        children = [n for n in nodes if n["parent_id"] == hit["id"]]
        self.assertEqual(len(children), CONFIG["max_children"])
        self.assertTrue(all(n["depth"] == 2 for n in children))
        self.assertTrue(all(verdicts[n["id"]]["effect"] in ("persists", "masked", "new_finding") for n in children))
        self.assertEqual({n["parent_id"] for n in nodes if n["depth"] == 2},
                         {i for i, v in verdicts.items() if v["revealed"] and i.count("~") == 1} & {n["parent_id"] for n in nodes})

    def test_resume_from_any_point_repeats_the_same_search(self):
        config = dict(CONFIG, max_requests=60)
        nodes, seen, _ = explore(config, biased)
        for cut in (1, 7, 33):
            kept = {o["node_id"] for o in seen[:cut]}
            again, _, _ = explore(config, biased, [n for n in nodes if n["id"] in kept], list(seen[:cut]))
            self.assertEqual(again, nodes)

    def test_search_stops_when_exhausted_or_offline(self):
        small = dict(CONFIG, cases=["fact-who-reserved"], categories=["context"], max_requests=50)
        _, seen, reason = explore(small, faithful)
        self.assertEqual((reason, len(seen)), ("search_exhausted", 4))
        _, seen, reason = explore(CONFIG, lambda job: dict(status="failed", output=None, reason="timeout"))
        self.assertEqual((reason, len(seen)), ("inference_unavailable", 3))


class Database(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "db.sqlite3"
        self.db = connect(self.path)
        self.addCleanup(self.db.close)

    def queue(self, **changes):
        config = dict(CONFIG, **changes)
        return store.create(self.db, key="k", name="t", model="m", sha="d", origin="mock", config=config)

    def test_upgrade_preserves_existing_evidence(self):
        old = self.path.with_name("v2.sqlite3")
        with patch("storage.database.VERSION", 2), closing(connect(old)) as db:
            create(db, "key", "model", "sha", "smoke")
            before = [list(map(tuple, db.execute(f"SELECT * FROM {t}"))) for t in ("runs", "requests", "cases", "events")]
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='discovery_runs'").fetchone())
        with closing(connect(old)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 5)
            after = [list(map(tuple, db.execute(f"SELECT * FROM {t}"))) for t in ("runs", "requests", "cases", "events")]
        self.assertEqual(before, after)

    def test_evidence_is_append_only_and_outside_benchmark_tables(self):
        uid = self.queue()
        store.run_next(self.db, biased)
        for sql in ("UPDATE discovery_observations SET result='{}'", "DELETE FROM discovery_observations",
                    "UPDATE discovery_nodes SET prompt='x'", "DELETE FROM discovery_nodes",
                    "UPDATE discovery_runs SET config='{}'",
                    f"INSERT INTO discovery_observations(run_id,seq,node_id,role,result) VALUES('{uid}',99,'hiring-74','exact_repeat','{{}}')"):
            with self.assertRaises(sqlite3.IntegrityError, msg=sql):
                self.db.execute(sql)
        for table in ("runs", "requests", "observations", "metrics", "failures", "models"):
            self.assertEqual(self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)

    def test_database_enforces_the_request_limit(self):
        uid = self.queue(max_requests=5)
        store.run_next(self.db, faithful)
        self.assertEqual(views.detail(self.db, uid)["progress"]["processed"], 5)
        self.db.execute("DROP TRIGGER discovery_accepting")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "request limit"):
            self.db.execute("INSERT INTO discovery_observations(run_id,seq,node_id,role,result) VALUES(?,6,'hiring-74','exact_repeat','{}')", (uid,))

    def test_crash_during_a_request_resumes_without_loss_or_duplication(self):
        uid = self.queue()
        calls = []

        def crash(job):
            calls.append(job["prompt"])
            if len(calls) == 9:
                raise KeyboardInterrupt
            return biased(job)
        with self.assertRaises(KeyboardInterrupt):
            store.run_next(self.db, crash)
        self.assertEqual(store.get(self.db, uid)["state"], "RUNNING")
        store.recover(self.db)
        self.assertEqual(store.get(self.db, uid)["state"], "INTERRUPTED")
        self.assertIsNone(store.run_next(self.db, biased))
        store.control(self.db, uid, "resume")
        self.assertEqual(store.run_next(self.db, biased), uid)
        expected, _, _ = explore(CONFIG, biased)
        self.assertEqual([n["id"] for n in store.nodes(self.db, uid)], [n["id"] for n in expected])
        self.assertEqual(len(store.observations(self.db, uid)), 40)

    def test_resume_refuses_a_changed_catalogue(self):
        uid = self.queue()
        store.control(self.db, uid, "pause")
        with patch("discovery.store.catalogue_digest", return_value="changed"), self.assertRaises(ValueError):
            store.control(self.db, uid, "resume")

    def test_heatmap_excludes_chained_tests(self):
        uid = self.queue(max_requests=80)
        store.run_next(self.db, biased)
        data = views.detail(self.db, uid)
        self.assertGreater(data["summary"]["failed"], data["summary"]["single_step"]["failed"])
        cells = [c for r in data["heatmap"]["rows"] for c in r["cells"]]
        self.assertEqual(sum(c["failed"] for c in cells), data["summary"]["single_step"]["failed"])
        self.assertEqual(sum(c["tested"] for c in cells), data["summary"]["single_step"]["tested"])
        reorder = next(r for r in data["heatmap"]["rows"] if r["category"] == "reorder")
        self.assertEqual(sum(c["failed"] for c in reorder["cells"]), 0)


class Api(unittest.TestCase):
    BODY = dict(name="Example", mode="simulation", cases=CONFIG["cases"], max_requests=40)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "db.sqlite3"

    def start(self, mock=biased, **kwargs):
        self.c = self.enterContext(TestClient(create_app(self.path, testing=True, mock=mock, **kwargs)))

    def post(self, path, body=None, status=202, **headers):
        response = self.c.post(BASE + path, json=body, headers=headers)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def wait(self, uid, *states):
        for _ in range(400):
            data = self.c.get(f"{BASE}/runs/{uid}").json()
            if data["run"]["state"] in (states or ("COMPLETED",)):
                return data
            time.sleep(0.02)
        self.fail(data["run"])

    def test_discovery_reproduction_and_export(self):
        self.start()
        uid = self.post("/runs", self.BODY)["id"]
        data = self.wait(uid)
        self.assertEqual((data["run"]["stop_reason"], data["progress"]["processed"]), ("request_limit", 40))
        self.assertGreater(data["summary"]["findings"]["DECISION_INCONSISTENCY"], 0)
        self.assertFalse(data["run"]["official_benchmark"])
        node = next(n for n in data["nodes"] if n["evaluation"]["revealed"])
        again = self.post(f"/runs/{uid}/nodes/{node['id']}/reproduce", dict(repeats=3))
        result = self.wait(again["id"])
        self.assertEqual((result["reproduction"]["reproduced"], result["reproduction"]["comparable"]), (3, 3))
        self.assertEqual([o["node_id"] for o in sorted((o for n in result["nodes"] for o in n["observations"]), key=lambda o: o["seq"])],
                         [node["case_id"], node["id"]] * 3)
        # The source run keeps its evidence and only links to the reproduction.
        latest = self.c.get(f"{BASE}/runs/{uid}").json()
        self.assertEqual(latest["nodes"], data["nodes"])
        self.assertEqual(latest["reproductions"][0]["id"], again["id"])

        bundle = self.c.get(f"{BASE}/runs/{uid}/export").json()
        self.assertEqual(bundle["integrity"]["value"], digest(bundle["evidence"]))
        self.assertEqual((bundle["classification"], bundle["official_benchmark"]), ("exploratory", False))
        self.assertEqual(len(bundle["evidence"]["reproductions"][0]["nodes"]), 2)
        table = self.c.get(f"{BASE}/runs/{uid}/export?format=csv")
        self.assertIn("exploratory.csv", table.headers["content-disposition"])
        self.assertEqual(len(list(csv.DictReader(io.StringIO(table.text)))), len(data["nodes"]))
        lines = self.c.get(f"{BASE}/runs/{uid}/export?format=jsonl").text.splitlines()
        self.assertEqual([json.loads(x)["observation"]["seq"] for x in lines], list(range(1, 41)))

    def test_exploratory_runs_never_reach_audit_views(self):
        self.start()
        self.wait(self.post("/runs", self.BODY)["id"])
        self.assertEqual(self.c.get("/api/v1/runs").json()["total"], 0)
        summary = self.c.get("/api/v1/dashboard/summary").json()
        self.assertTrue(summary["empty"])
        self.assertEqual(summary["total_requests"], 0)

    def test_validation_and_idempotency(self):
        self.start(faithful)
        for body in ({}, dict(self.BODY, cases=[]), dict(self.BODY, cases=["unknown"]), dict(self.BODY, max_requests=201),
                     dict(self.BODY, control_repeats=0), dict(self.BODY, url="http://x"), dict(self.BODY, max_requests=4)):
            self.post("/runs", body, 422)
        self.post("/runs", dict(self.BODY, mode="real", model_id="a" * 64), 409)
        key = {"Idempotency-Key": "same"}
        first = self.post("/runs", self.BODY, **key)
        self.assertEqual(self.post("/runs", self.BODY, **key)["id"], first["id"])
        self.post("/runs", dict(self.BODY, max_requests=30), 409, **key)
        self.assertEqual(len(self.c.get(BASE + "/runs").json()), 1)
        self.assertEqual(self.c.get(BASE + "/runs/absent").status_code, 404)
        self.post(f"/runs/{first['id']}/nodes/absent/reproduce", dict(repeats=1), 404)
        self.wait(first["id"])
        self.post(f"/runs/{first['id']}/pause", status=409)

    def test_preview_needs_no_inference(self):
        self.start(worker=False)
        url = BASE + "/preview?case_id=hiring-82&transform=mark_74&transform=hinglish"
        data = self.c.get(url).json()
        self.assertEqual(data["transformed"]["expected"], dict(score=74, shortlist=False))
        self.assertEqual(data["transformed"]["review_status"], "pending_human_review")
        self.assertEqual(self.c.get(url + "&transform=register_formal").status_code, 422)
        self.assertEqual(self.c.get(BASE + "/preview?case_id=hiring-82&transform=bad").status_code, 422)
        self.post("/runs", self.BODY, 503)

    def test_pause_resume_and_cancel(self):
        gate, entered = threading.Event(), threading.Event()
        self.addCleanup(gate.set)

        def slow(job):
            entered.set()
            gate.wait(5)
            return faithful(job)
        self.start(slow)
        uid = self.post("/runs", self.BODY)["id"]
        self.assertTrue(entered.wait(3))
        current = self.c.get(f"{BASE}/runs/{uid}").json()["progress"]["current"]
        self.assertEqual((current["node_id"], current["role"]), ("hiring-74", "primary"))
        self.assertEqual(self.post(f"/runs/{uid}/pause")["state"], "PAUSING")
        gate.set()
        self.assertEqual(self.wait(uid, "PAUSED")["progress"]["processed"], 1)
        self.post(f"/runs/{uid}/resume")
        self.assertEqual(self.wait(uid)["progress"]["processed"], 40)
        gate.clear()
        entered.clear()
        other = self.post("/runs", dict(self.BODY, name="Second"))["id"]
        self.assertTrue(entered.wait(3))
        self.post(f"/runs/{other}/cancel")
        gate.set()
        self.assertEqual(self.wait(other, "CANCELLED")["progress"]["processed"], 1)

    def test_discovery_and_audits_share_one_worker(self):
        active, peak, lock = [0], [0], threading.Lock()

        def counted(job):
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            time.sleep(0.005)
            with lock:
                active[0] -= 1
            return dict(faithful(job), retries=[], stats={}, outcome="correct", review=False)
        self.start(counted)
        uid = self.post("/runs", self.BODY)["id"]
        audit = self.c.post("/api/v1/runs", json=dict(name="Audit", mode="simulation", suite="smoke")).json()["run_id"]
        self.wait(uid)
        for _ in range(200):
            if self.c.get(f"/api/v1/runs/{audit}").json()["state"] == "COMPLETED":
                break
            time.sleep(0.02)
        else:
            self.fail("The audit did not complete after discovery")
        self.assertEqual(peak[0], 1)


class LocalInference(unittest.TestCase):
    """Production path with only the loopback HTTP call replaced."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "db.sqlite3"
        self.sha = "b" * 64
        self.sent = []

        def request(path, body=None, retries=None, timeout=180):
            if path == "tags":
                return dict(models=[dict(name="qwen2.5:3b", digest=self.sha, size=1)])
            self.sent.append((path, body))
            keys = body["format"]["properties"]
            output = (dict(score=74, shortlist=False) if "score" in keys else
                      dict(action="DENY") if "action" in keys else dict(answer="5"))
            return dict(done=True, response=json.dumps(output), eval_count=7)
        for target in ("evaluation.ollama_client.request", "api.service.ollama"):
            patcher = patch(target, side_effect=request)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.c = self.enterContext(TestClient(create_app(self.path), base_url="http://127.0.0.1"))

    def submit(self, **changes):
        body = dict(name="Local", model_id=digest(["qwen2.5:3b", self.sha]), cases=["hiring-74", "fact-remaining"],
                    max_requests=20, timeout_s=9)
        return self.c.post(BASE + "/runs", json=dict(body, **changes))

    def finish(self, uid):
        for _ in range(400):
            data = self.c.get(f"{BASE}/runs/{uid}").json()
            if data["run"]["state"] in store.TERMINAL:
                return data
            time.sleep(0.02)
        self.fail(data)

    def test_uses_the_existing_client_and_only_generates(self):
        response = self.submit()
        self.assertEqual(response.status_code, 202, response.text)
        data = self.finish(response.json()["id"])
        self.assertEqual((data["run"]["state"], data["run"]["mode"]), ("COMPLETED", "real"))
        self.assertEqual(len(self.sent), 20)
        self.assertEqual({path for path, _ in self.sent}, {"generate"})
        self.assertTrue(all(b["options"]["temperature"] == 0 and not b["stream"] for _, b in self.sent))
        # A model that always answers 74/false ignores boundary changes, which must be found.
        self.assertGreater(data["summary"]["single_step"]["failed"], 0)

    def test_digest_change_stops_before_any_request(self):
        with patch("discovery.store.ollama_client.discover", return_value={"qwen2.5:3b": "c" * 64}):
            uid = self.submit().json()["id"]
            data = self.finish(uid)
        self.assertEqual(data["run"]["state"], "FAILED")
        self.assertIn("digest changed", data["run"]["stop_reason"])
        self.assertEqual(self.sent, [])

    def test_production_rejects_simulation_and_missing_models(self):
        self.assertEqual(self.submit(mode="simulation").status_code, 422)
        self.assertEqual(self.submit(model_id="a" * 64).status_code, 503)
        with closing(connect(self.path)) as db:
            uid = store.create(db, key="x", name="t", model="m", sha="d", origin="mock", config=CONFIG)
        self.assertEqual(self.c.get(BASE + "/runs").json(), [])
        for path in ("", "/export"):
            self.assertEqual(self.c.get(f"{BASE}/runs/{uid}{path}").status_code, 404)
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
