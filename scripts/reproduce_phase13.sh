#!/usr/bin/env bash
# Phase 13 reproduction helper.
#
# This script never overwrites the frozen confirmation protocol and never starts
# a second confirmation run. It verifies the protocol, starts local Ollama,
# runs the automated checks, re-analyses existing runs and regenerates exports.
# Use the explicit CLI commands in PHASE_13_REPORT.md to execute new retests.
set -euo pipefail
cd "$(dirname "$0")/.."

PY="${PYTHON:-.venv/bin/python}"
if [ ! -x "$PY" ]; then
  echo "Missing virtualenv. Create it with: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

echo "== 1. Check historical dataset and frozen protocol =="
"$PY" - <<'PY'
from benchmark.dataset import verify
result = verify()
print(result)
raise SystemExit(0 if result.get("ok") else 1)
PY
"$PY" -m repairlab.cli verify-protocol > /tmp/phase13-protocol-verify.json
echo "Protocol verified. Details: /tmp/phase13-protocol-verify.json"

echo "== 2. Start local Ollama and confirm qwen2.5:3b digest =="
bash scripts/start_ollama_phase13.sh
"$PY" - <<'PY'
from evaluation.ollama_client import discover
from benchmark.dataset import MODEL
print("model digest:", discover(MODEL).get(MODEL))
PY

echo "== 3. Automated tests =="
"$PY" -m unittest tests.test_repair_lab
(cd web && npm run typecheck)
(cd web && npx vitest run tests/repairlab.test.tsx)

echo "== 4. Re-analyse existing runs and regenerate exports/report/fixture =="
"$PY" -m repairlab.cli status > /tmp/phase13-status.json
"$PY" -m repairlab.cli analyze
"$PY" -m repairlab.cli export

echo "== 5. Frontend build =="
(cd web && npm run build)

echo
echo "Done. Existing runs were only read/analysed. No new confirmation run was started."
echo "To execute new diagnostic retests, see the Retest commands in PHASE_13_REPORT.md."
