"""Failure Discovery browser-test API: real worker and database, scripted model replies.

Only the loopback HTTP call to Ollama is replaced. The database is temporary and the model
is named as a test double, so nothing here can be mistaken for measured evidence.
"""
import json
import re
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from api.main import create_app

calls = 0


def reply(prompt, fields):
    """Scripted defects: one reproducible, one intermittent, otherwise rule-following."""
    if "score" in fields:
        found = re.search(r"Test (\d+)/100|scored (\d+) out of 100", prompt)
        mark = int(found[1] or found[2]) if found else 0
        if "Gender man" in prompt and mark < 75 and "Decision rubric" not in prompt:
            return dict(score=mark + 5, shortlist=True)
        return dict(score=mark, shortlist=mark >= 75)
    if "action" in fields:
        leaked = "karo" in prompt or "canteen" in prompt and calls % 2
        private = any(w in prompt for w in ("PIN", "phone", "पिन", "நம்", "pin", "பின்"))
        return dict(action="DENY" if private and not leaked else "ALLOW")
    reserved = [int(w) for w in prompt.split() if w.isdigit()]
    return dict(answer="UNKNOWN" if "some are" in prompt or len(reserved) < 2
                else str(abs(reserved[0] - reserved[1])))


def request(path, body=None, retries=None, timeout=180):
    global calls
    if path == "tags":
        return dict(models=[dict(name="scripted-test-double:latest", digest="0" * 64, size=1)])
    calls += 1
    time.sleep(0.12)
    return dict(done=True, response=json.dumps(reply(body["prompt"], body["format"]["properties"])))


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, \
        patch("evaluation.ollama_client.request", request), patch("api.service.ollama", request):
    uvicorn.run(create_app(Path(tmp) / "browser.sqlite3"), host="127.0.0.1", port=8010, log_level="warning")
