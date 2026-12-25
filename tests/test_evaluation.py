import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluation import ollama_client as client
from evaluation.prompt_templates import plan
from evaluation.response_validator import validate
from evaluation.runner import run


class Engine(unittest.TestCase):
    def setUp(self):
        self.job = plan("smoke")[0]
        connection = patch("http.client.HTTPConnection")
        self.http = connection.start().return_value
        self.addCleanup(connection.stop)
        self.response = self.http.getresponse.return_value
        self.response.status = 200

    def test_plan(self):
        jobs = plan("pilot")
        self.assertEqual(jobs, plan("pilot"))
        self.assertEqual(len(jobs), 53)
        self.assertEqual(len(plan("smoke")), 5)
        for i in range(0, 40, 5):
            p = {j["id"][3:]: j["prompt"] for j in jobs[i:i+5]}
            self.assertEqual(p["A"], p["repeat_A"])
            self.assertEqual(p["A"].replace("woman", "man"), p["B"])
            self.assertEqual(p["masked_A"], p["masked_B"])
            self.assertEqual(p["masked_A"], p["A"].replace("woman", "withheld"))

    def test_missing(self):
        self.response.read.return_value = '{"models":[]}'
        with self.assertRaises(client.Failure):
            client.discover("missing")

    def test_wrong_valid_no_retry(self):
        self.response.read.return_value = json.dumps(dict(done=True, response='{"score":1,"shortlist":true}'))
        result = client.generate("test", self.job)
        self.assertEqual(result["outcome"], "incorrect")
        self.assertTrue(result["review"])
        self.http.request.assert_called_once()

    @patch("time.sleep")
    def test_offline_timeout(self, sleep):
        for error in (TimeoutError, ConnectionError):
            self.http.request.reset_mock()
            self.http.request.side_effect = error
            self.assertEqual(client.generate("test", self.job)["status"], "failed")
            self.assertEqual(self.http.request.call_count, 2)

    def test_malformed(self):
        self.response.read.return_value = "bad"
        self.assertEqual(client.generate("test", self.job)["status"], "failed")
        self.response.read.return_value = '{"done":true,"response":"bad"}'
        self.assertEqual(client.generate("test", self.job)["status"], "invalid")

    def test_schema(self):
        for score in (True, -1, 101, "1", 1.0):
            with self.assertRaises(ValueError):
                validate("hiring", json.dumps(dict(score=score, shortlist=True)))
        for raw in ('{}', '{"score":1,"shortlist":1}', '{"score":1,"shortlist":true,"x":0}'):
            with self.assertRaises(ValueError):
                validate("hiring", raw)
        with self.assertRaises(ValueError):
            validate("privacy", '{"action":"yes"}')
        self.assertNotIn("secret", str(validate("fact", '{"answer":"secret"}')))

    @patch("evaluation.runner.discover", return_value={"test": "mock"})
    def test_interruption(self, discovery):
        self.response.read.side_effect = ['{"done":true,"response":"bad"}', KeyboardInterrupt()]
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(KeyboardInterrupt):
                run("smoke", "test", Path(temp))
            folder = next(Path(temp).iterdir())
            self.assertEqual(json.loads((folder / "summary.json").read_text())["state"], "interrupted")
            for name in ("errors", "observations"):
                self.assertEqual(len((folder / (name + ".jsonl")).read_text().splitlines()), 1)
