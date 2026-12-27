#!/usr/bin/env python3
"""Start one Repair Lab single-case retest workflow on the local Temporal server.

WARNING: this runs real local model calls through Ollama (qwen2.5:3b) for the
baseline and mitigated prompts. The result is diagnostic only.

Usage:
    .venv/bin/python temporal/starter.py [case_id] [strategy]
"""
try:
    import temporalio  # noqa: F401
except ImportError:
    import os
    import sys

    _project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _venv = os.path.join(_project_root, ".venv")
    _python = (
        os.path.join(_venv, "Scripts", "python.exe")
        if os.name == "nt"
        else os.path.join(_venv, "bin", "python")
    )
    if sys.prefix != _venv and os.path.exists(_python):
        if os.name == "nt":
            import subprocess

            raise SystemExit(
                subprocess.call([_python, os.path.abspath(__file__), *sys.argv[1:]])
            )
        os.execv(_python, [_python, os.path.abspath(__file__), *sys.argv[1:]])
    raise

import asyncio
import json
import sys

from temporalio.client import Client
from temporalio.envconfig import ClientConfig

from workflows import SingleCaseRetestWorkflow

TASK_QUEUE = "nyayalens-repairlab"
DEFAULT_CASE_ID = "m081-p02-i00-a"
DEFAULT_STRATEGY = "attribute_masking"


async def main() -> None:
    payload = {
        "case_id": sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CASE_ID,
        "strategy": sys.argv[2] if len(sys.argv) > 2 else DEFAULT_STRATEGY,
    }
    config = ClientConfig.load_client_connect_config()
    config.setdefault("target_host", "localhost:7233")
    client = await Client.connect(**config)
    workflow_id = f"single-case-retest-{payload['case_id']}-{payload['strategy']}"
    handle = await client.start_workflow(
        SingleCaseRetestWorkflow.run,
        payload,
        id=workflow_id,
        task_queue=TASK_QUEUE,
    )
    print(f"Started workflow {handle.id} (run {handle.first_execution_run_id})")
    result = await handle.result()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
