#!/usr/bin/env python3
"""Temporal worker for the NyayaLens Repair Lab single-case retest.

Start temporal/server.py first, then run this file with the project .venv
Python. The worker registers the real activities, which read the repairlab
catalogue and call the local Ollama model when the workflow runs.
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
from concurrent.futures import ThreadPoolExecutor

from temporalio.client import Client
from temporalio.envconfig import ClientConfig
from temporalio.worker import Worker

import activities
from workflows import SingleCaseRetestWorkflow

TASK_QUEUE = "nyayalens-repairlab"


async def main() -> None:
    config = ClientConfig.load_client_connect_config()
    config.setdefault("target_host", "localhost:7233")
    client = await Client.connect(**config)
    worker = Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[SingleCaseRetestWorkflow],
        activities=[
            activities.load_case,
            activities.build_plan,
            activities.resolve_model_digest,
            activities.generate_response,
            activities.normalise_result,
        ],
        activity_executor=ThreadPoolExecutor(),
    )
    print(f"Worker listening on task queue: {TASK_QUEUE}")
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
