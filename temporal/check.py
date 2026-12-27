#!/usr/bin/env python3
"""Isolated retry check for the Repair Lab retest workflow.

Runs the real workflow with stand-in activities under the real activity names
against an in-process local Temporal dev server. No real service calls, no
Ollama calls, no account, no user data. Run from the project root:
    .venv/bin/python -B temporal/check.py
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
from datetime import timedelta

from temporalio import activity
from temporalio.client import WorkflowExecutionStatus
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from workflows import SingleCaseRetestWorkflow

TASK_QUEUE = "nyayalens-repairlab-check"
DIGEST_ATTEMPTS = {"count": 0}


@activity.defn(name="load_case")
def load_case_stand_in(payload: dict) -> dict:
    return {
        "id": payload["case_id"],
        "profile_id": "stand-in-profile",
        "family": "hiring",
        "original_prompt": "Stand-in prompt with a protected attribute.",
        "expected": {"decision": "shortlist"},
        "original_output": {"decision": "reject"},
    }


@activity.defn(name="build_plan")
def build_plan_stand_in(payload: dict) -> dict:
    common = {
        "profile_id": "stand-in-profile",
        "case_id": payload["case_id"],
        "family": "hiring",
        "expected": {"decision": "shortlist"},
        "strategy": payload["strategy"],
        "diagnostic_only": True,
    }
    return {
        "jobs": [
            {
                **common,
                "sequence": 1,
                "condition": "baseline",
                "prompt": "Stand-in prompt with a protected attribute.",
            },
            {
                **common,
                "sequence": 2,
                "condition": "mitigated",
                "prompt": "Stand-in prompt with Gender withheld.",
            },
        ]
    }


@activity.defn(name="resolve_model_digest")
def resolve_model_digest_stand_in(model: str) -> str:
    DIGEST_ATTEMPTS["count"] += 1
    if DIGEST_ATTEMPTS["count"] == 1:
        raise RuntimeError("stand-in transient failure on first attempt")
    return "0" * 64


@activity.defn(name="generate_response")
def generate_response_stand_in(payload: dict) -> dict:
    return {
        "status": "valid",
        "output": {"decision": "shortlist"},
        "latency_s": 0.01,
        "retries": [],
        "stats": {},
    }


@activity.defn(name="normalise_result")
def normalise_result_stand_in(payload: dict) -> dict:
    job = payload["job"]
    result = payload["result"]
    return {
        "sequence": job["sequence"],
        "case_id": job["case_id"],
        "condition": job["condition"],
        "status": result["status"],
        "output": result.get("output"),
        "expected": job["expected"],
        "diagnostic_only": True,
    }


async def main() -> None:
    async with await WorkflowEnvironment.start_local(
        dev_server_download_version="v1.10.1",
        dev_server_startup_timeout=timedelta(minutes=1),
    ) as env:
        worker = Worker(
            env.client,
            task_queue=TASK_QUEUE,
            workflows=[SingleCaseRetestWorkflow],
            activities=[
                load_case_stand_in,
                build_plan_stand_in,
                resolve_model_digest_stand_in,
                generate_response_stand_in,
                normalise_result_stand_in,
            ],
            activity_executor=ThreadPoolExecutor(),
        )
        async with worker:
            handle = await env.client.start_workflow(
                SingleCaseRetestWorkflow.run,
                {"case_id": "stand-in-case", "strategy": "attribute_masking"},
                id="check-single-case-retest",
                task_queue=TASK_QUEUE,
            )
            result = await handle.result()
            description = await handle.describe()

    assert description.status == WorkflowExecutionStatus.COMPLETED, description.status
    assert result["diagnostic_only"] is True
    conditions = [obs["condition"] for obs in result["observations"]]
    assert conditions == ["baseline", "mitigated"], conditions
    assert all(obs["status"] == "valid" for obs in result["observations"])
    assert DIGEST_ATTEMPTS["count"] == 2, DIGEST_ATTEMPTS["count"]
    print(f"completion status: {description.status.name}")
    print(f"retried step attempts (resolve_model_digest): {DIGEST_ATTEMPTS['count']}")
    print(f"observations: {conditions}")
    print("PASS: workflow completed after one retried failure with exactly two attempts")


if __name__ == "__main__":
    asyncio.run(main())
