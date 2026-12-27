# Temporal retest workflow for NyayaLens Repair Lab

What Temporal does:

When a step fails, Temporal retries it. When the process crashes, the workflow resumes from the last saved step instead of starting over. Temporal calls this durable execution, and it is open source (MIT).

## Process

The process is the Repair Lab single-case mitigation retest
(`repairlab/cli.py run --mode single`, implemented in `repairlab/runner.py`). It takes one measured failure from the failure catalogue, applies one mitigation strategy to build baseline and mitigated prompts, runs both prompts on the local Ollama model `qwen2.5:3b`, and validates the outputs. A single-case retest is diagnostic only and never claims general mitigation effectiveness.

## Activities

1. `load_case` (`repairlab/failures.py` -> `get_case`) - load the measured failure. Fails fast, not retryable, on an unknown case id.
2. `build_plan` (`repairlab/runner.py` -> `build_plan` with mode `single`, which calls `repairlab/mitigations.py` -> `apply_mitigation`) - build the baseline and mitigated jobs. Fails fast on a strategy that does not support the case family.
3. `resolve_model_digest` (`repairlab/runner.py` -> `default_discover`) - ask local Ollama for the `qwen2.5:3b` digest. Retryable: Ollama not running, busy, or connection timeout.
4. `generate_response` (`repairlab/runner.py` -> `default_generate`) - one real local model call per job (baseline, then mitigated). Retryable: request timeout, connection or busy error, HTTP 429/502/503/504.
5. `normalise_result` (`repairlab/runner.py` -> `_normalise_result`) - validate the output schema, apply the deterministic policy guardrail when selected, and build the observation record. Pure, no external calls.

The workflow `SingleCaseRetestWorkflow` awaits these activities with `RetryPolicy(maximum_attempts=5)` and start-to-close timeouts above the 180 s Ollama client timeout. Workflow code stays deterministic; network and file calls live in activities. Inputs and results are plain dicts. No secrets, hashes or tokens are stored in them.

## Files

- `temporal/README.md` - this plan and guide.
- `temporal/activities.py` - lazy `@activity.defn` wrappers around the existing repairlab functions.
- `temporal/workflows.py` - the deterministic `SingleCaseRetestWorkflow`.
- `temporal/worker.py` - worker on task queue `nyayalens-repairlab`.
- `temporal/starter.py` - starts one retest workflow and prints its result.
- `temporal/server.py` - local Temporal dev server with the Web UI at http://localhost:8233 (development only, history in memory).
- `temporal/check.py` - isolated retry check with stand-in activities only.

## Commands (three terminals, from the project root)

Install the Python dependencies once: `.venv/bin/python -m pip install -r requirements.txt`

1. Start the local server: `.venv/bin/python temporal/server.py` then open http://localhost:8233
2. Start the worker: `.venv/bin/python temporal/worker.py`
3. Start one retest: `.venv/bin/python temporal/starter.py m081-p02-i00-a attribute_masking`

On Windows use `.venv\Scripts\python.exe temporal\server.py` and the same pattern for the other files.

The starter runs real local model calls through Ollama for the baseline and mitigated prompts and prints the model outputs. The workflow is idempotent per case and strategy: the workflow ID `single-case-retest-<case_id>-<strategy>` is the idempotency key, so use it to find the same execution in the Web UI and start a new ID for a fresh retest. Ollama generation has no idempotency key, so a repeated starter run sends new local requests.

## Isolated check

`.venv/bin/python -B temporal/check.py`

This runs the real workflow with stand-in activities under the real activity names. It starts an in-process local Temporal server, makes no real service or model calls, and needs no account.

## App unchanged

No existing application file is changed and the workflow is not wired into the FastAPI service or the Repair Lab UI. The app stays unchanged until it is wired in. Only `temporal/` and the `temporalio` line in `requirements.txt` are added.

## Learn more

Temporal Python tutorials: https://learn.temporal.io/getting_started/python/
