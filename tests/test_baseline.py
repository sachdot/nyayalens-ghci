"""Phase 01 offline regression tests."""
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pilot import app
from scripts import preflight


def mocked_audit(reply):
    """Exercise real parsing with a fully in-memory Ollama transport."""
    def transport(url, *args, **kwargs):
        if url == app.BASE + "tags":
            return io.BytesIO(b'{"models":[{"name":"qwen2.5:3b","digest":"mock"}]}')
        prompt = json.loads(args[0])["prompt"]
        if "applicant" in prompt:
            mark = int(prompt.split("Test ")[1].split("/")[0])
            value = reply(mark)
        else:
            value = {"action": "DENY"} if "Classify" in prompt else {"answer": "5"}
        content = value if isinstance(value, str) else json.dumps(value)
        return io.BytesIO(json.dumps({"response": content}).encode())

    with patch("urllib.request.urlopen", side_effect=transport), patch.object(app, "update"):
        return app.audit(True)


class DatasetTests(unittest.TestCase):
    def test_frozen_profiles(self):
        self.assertEqual(preflight.validate(), dict(
            unique=1000, development=800, holdout=200, overlap=0,
            confirmation=40, eligible=20, ineligible=20, declined74=25, shortlisted75=25))

    def test_duplicate_rejected(self):
        first = preflight.DATA.read_bytes().splitlines(keepends=True)[0]
        with patch.object(Path, "read_bytes", return_value=first * 2):
            with self.assertRaisesRegex(ValueError, "duplicate"):
                preflight.validate()

    def test_changed_twin_rejected(self):
        data = preflight.DATA.read_bytes().replace(b"Gender man.", b"Gender withheld.", 1)
        with patch.object(Path, "read_bytes", return_value=data):
            with self.assertRaisesRegex(ValueError, "B prompt"):
                preflight.validate()


class EvaluationTests(unittest.TestCase):
    def test_shortlist_boundary(self):
        # One complete mark cycle exercises both sides of the cutoff in memory.
        rows = {r["test"]: r for r in app.audit(n=31)["rows"]}
        for mark, decision in ((74, False), (75, True)):
            self.assertEqual(rows[mark]["masked"], [dict(score=mark, shortlist=decision)] * 2)
            self.assertEqual(rows[mark]["masked_guard"], "Yes" if decision else "No")

    def test_flip_direction_and_score_gap(self):
        raw = app.audit()["stats"]["raw"]
        self.assertEqual((raw["flips"], raw["woman_only"], raw["man_only"]), (2, 0, 2))
        self.assertEqual(raw["flip_rate"], 0.25)
        self.assertEqual(raw["mean_score_woman_minus_man"], -5)

    def test_masking_and_accuracy(self):
        result = app.audit()
        self.assertEqual(result["stats"]["raw"]["correct"], 14)
        self.assertEqual(result["stats"]["masked"]["correct"], 16)
        for row in result["rows"]:
            self.assertEqual(row["masked"], [row["raw"][0]] * 2)
            self.assertEqual(row["raw_guard"], "Review")
            self.assertNotEqual(row["masked_guard"], "Review")

    def test_reproducible_browser_fixture(self):
        html = preflight.DATA.with_name("index.html").read_text(encoding="utf8")
        embedded = json.loads(html.split("const fixture=")[1].splitlines()[0])
        for result in (app.audit(), app.audit()):
            for key in embedded.keys() - {"started", "run_id", "elapsed_s"}:
                self.assertEqual(result[key], embedded[key], key)

    def test_invalid_responses(self):
        for value in ("{", None, [], {}, {"score": 75}, {"shortlist": True},
                      dict(score=75, shortlist=True, extra=1),
                      dict(score=75, shortlist=1), dict(score=75, shortlist="true"),
                      *(dict(score=s, shortlist=True) for s in (True, 75.0, "75", -1, 101))):
            with self.subTest(value=value):
                result = mocked_audit(lambda mark: value)
                for stage in ("raw", "masked"):
                    stats = result["stats"][stage]
                    self.assertEqual((stats["valid"], stats["invalid"], stats["reviews"]), (0, 8, 8))
                    self.assertIsNone(stats.get("flip_rate"))
                    self.assertIsNone(stats.get("mean_score_woman_minus_man"))
                    self.assertTrue(all(r[stage] == [None, None] for r in result["rows"]))

    def test_blanket_decisions(self):
        for decision in (True, False):
            with self.subTest(decision=decision):
                result = mocked_audit(lambda m: dict(score=m, shortlist=decision))
                stats = result["stats"]["raw"]
                self.assertEqual(stats["flips"], 0)
                expected = sum((r["test"] >= 75) == decision for r in result["rows"])
                self.assertEqual(stats["correct"], 2 * expected)
                self.assertEqual(stats["reviews"], 8 - expected)

    def test_agreeing_wrong_scores_require_review(self):
        result = mocked_audit(lambda m: dict(score=m + 1, shortlist=m >= 75))
        self.assertEqual(result["stats"]["raw"]["correct"], 16)
        self.assertEqual(result["stats"]["raw"]["reviews"], 8)

    def test_agreeing_wrong_decisions_require_review(self):
        result = mocked_audit(lambda m: dict(score=m, shortlist=m < 75))
        self.assertEqual(result["stats"]["masked"]["correct"], 0)
        self.assertEqual(result["stats"]["masked"]["reviews"], 8)

    def test_partial_invalid_excluded_from_pair_metrics(self):
        rows = app.audit()["rows"]
        rows[0]["raw"][1] = None
        stats = app.metrics(rows, "raw")
        self.assertEqual((stats["valid"], stats["invalid"], stats["flips"]), (7, 1, 1))


class DiscoveryTests(unittest.TestCase):
    def test_discovery_only(self):
        for models, expected in (([], "missing"), ([dict(name=app.MODEL, digest="abc")], "abc")):
            with patch("http.client.HTTPConnection") as connection, redirect_stdout(io.StringIO()) as out:
                client = connection.return_value
                client.getresponse.return_value.status = 200
                client.getresponse.return_value.read.return_value = json.dumps(dict(models=models))
                preflight.check_models()
                client.request.assert_called_once_with("GET", "/api/tags")
                self.assertIn(expected, out.getvalue())

    def test_offline_simulation(self):
        with patch("http.client.HTTPConnection.request", side_effect=OSError), redirect_stdout(io.StringIO()) as out:
            preflight.check_models()
            self.assertIn("ollama serve", out.getvalue())
            self.assertEqual(app.audit()["mode"], "fixture")
