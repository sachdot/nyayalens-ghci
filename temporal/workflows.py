"""Deterministic Temporal workflow for one Repair Lab single-case retest.

Network calls to the local Ollama model and file reads happen in activities.
The workflow only awaits activity results and keeps its own logic
deterministic. A single-case retest is diagnostic only.
"""
from __future__ import annotations

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    import activities

MODEL_TIMEOUT = timedelta(minutes=4)  # above the 180 s Ollama client timeout
STEP_TIMEOUT = timedelta(minutes=1)


@workflow.defn
class SingleCaseRetestWorkflow:
    @workflow.run
    async def run(self, payload: dict) -> dict:
        case_id = payload["case_id"]
        strategy = payload["strategy"]
        model = payload.get("model", activities.MODEL)

        case = await workflow.execute_activity(
            activities.load_case,
            {"case_id": case_id},
            start_to_close_timeout=STEP_TIMEOUT,
            retry_policy=RetryPolicy(maximum_attempts=5),
        )
        plan = await workflow.execute_activity(
            activities.build_plan,
            {"case_id": case_id, "strategy": strategy},
            start_to_close_timeout=STEP_TIMEOUT,
            retry_policy=RetryPolicy(maximum_attempts=5),
        )
        digest = await workflow.execute_activity(
            activities.resolve_model_digest,
            model,
            start_to_close_timeout=MODEL_TIMEOUT,
            retry_policy=RetryPolicy(maximum_attempts=5),
        )

        observations = []
        for job in plan["jobs"]:
            result = await workflow.execute_activity(
                activities.generate_response,
                {"model": model, "job": job},
                start_to_close_timeout=MODEL_TIMEOUT,
                retry_policy=RetryPolicy(maximum_attempts=5),
            )
            observation = await workflow.execute_activity(
                activities.normalise_result,
                {
                    "result": result,
                    "job": job,
                    "model": model,
                    "digest": digest,
                },
                start_to_close_timeout=STEP_TIMEOUT,
                retry_policy=RetryPolicy(maximum_attempts=5),
            )
            observations.append(observation)

        return {
            "case_id": case["id"],
            "strategy": strategy,
            "model": model,
            "diagnostic_only": True,
            "observations": observations,
        }
