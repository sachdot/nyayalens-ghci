# Phase D Report: Automated Repair and Verification

Date: 2027-01-01
Location: `nyayalens-ghci-git`. Changes are uncommitted. Nothing was pushed.

## Status

The engine, API, storage and Repair Lab interface are implemented and tested. **No repair has been evaluated on a real model.** Ollama is not installed on this machine and nothing was downloaded. This report claims no improvement for any strategy or model.

| Check | Result |
| --- | --- |
| New backend tests | 15 pass |
| Frontend tests | 68 of 68 pass (1 new) |
| Browser tests in Edge | 6 of 6 pass |
| TypeScript, production build, hosted-demo build | Pass |
| ESLint | 24 errors, all older than this work. None in new files |
| Full Python suite | 281 run, 30 fail or error. None in discovery, minimizer or repair engine code |
| Genuine local inference | **Not run** |

The browser tests use the real API, worker and database with a scripted stand-in for Ollama. Verdicts in their screenshots describe a planted defect.

The 30 Python failures are in older modules: missing gitignored `runs/` evidence and intermittent Windows file-access errors. One frontend test timed out once under load and passed in two reruns.

## Using it

Choose **Attempt Repair** on a failure in Failure Discovery, the Failure Explorer or an investigation, or **Send to Repair Lab** from the Failure Minimizer. Repair Lab lists recommended strategies with reasons and shows each prompt change. Nothing is sent until you press **Attempt Repair** there. One press evaluates the recommended strategies with default limits.

## Strategies

| Strategy | Type | Applies to |
| --- | --- | --- |
| Protected attribute masking | Model prompt change | Hiring |
| Decision-rule reinforcement | Model prompt change | Hiring |
| Structured output enforcement | Model prompt change | All |
| Prompt clarification (new) | Model prompt change | All |
| Privacy policy reinforcement | Model prompt change | Privacy |
| Context-grounded answering (new) | Model prompt change | Factual |
| Uncertainty-aware abstention | Model prompt change | Factual |
| Deterministic policy verification | External control | Hiring |
| Human-review escalation (new) | External control | All, with limits |

The six existing strategies are unchanged, so the frozen confirmation protocol still matches them. External controls act on the response and are never reported as model improvement. Original responses are stored as received.

## Evaluation

1. **Selection.** Each strategy and an unrepaired baseline run in the same trials, on the failing input and on other development inputs of the same family.
2. **Regression check.** A problem that appears with the repair and not in the matched baseline counts as a new failure. This includes problems on the failing input itself.
3. **Ranking.** Verdict, failures fixed, new failures, coverage, then latency overhead. Model changes and external controls are ranked separately. Masking that makes both prompts identical loses a tie.
4. **Verification.** The best improved strategy is run again on the failing input and on development inputs not used to choose it. Only a strategy that stays improved is recommended.

### Data separation

All inputs are authored synthetic cases. The frozen benchmark and confirmation set are never read, and a test checks that no evaluation prompt equals a frozen one.

### Verdicts

| Verdict | Condition |
| --- | --- |
| Improved | At least 3 matched trials, baseline failed in most, failures fell by 2 or more to at most a third, no new failures |
| Mixed Results | Something was fixed and something remains or broke. Also escalation that withholds decisions |
| Regressed | Failures increased, or new failures with nothing fixed |
| Insufficient Evidence | Too few trials, baseline did not fail reliably, partial reduction, or an unfinished run |
| No Change | The input failed as before and nothing else changed |

One retest can never produce Improved.

## Repair Lab

- Attempt Repair, with recommendations and reasons
- Highlighted original and repaired prompts
- A comparison chart by remaining failures, new failures, coverage or latency
- Responses before and after, showing the model and any control separately
- Newly introduced failures, trial counts, a 95% interval and stated uncertainty
- Use this configuration, and Revert to original. Both are logged
- Export of the configuration in use, marked verified or not, with a SHA-256 checksum

The earlier Phase 13 evidence stays on the Repair Lab landing page.

## Safeguards

- Default limit 240 requests. A run is refused if its worst case exceeds the limit, and a database trigger enforces it.
- The model digest is checked before a run. Simulation is rejected outside tests.
- Repairs share the single worker with audits, discovery and minimization.
- New tables only (`storage/005.sql`).

## Changes to earlier work

- The Phase C single-strategy retest panel is replaced by this engine. Its API remains.
- Minimization and repair now share one request loop. That change first dropped a progress field the minimizer page needs. A browser test caught it, and it is fixed with a backend test.
- Repair Lab no longer requires a selected audit.

## Limits

- Effectiveness is measured on one failing input. Generalization is not established.
- Regression inputs are few, and by default each is tried once.
- Temperature 0 with a fixed seed makes repeats correlated.
- A configuration is a record. It does not deploy anything.
- The previous technical audit noted in Phase B was never found.

## Run it with a real model

1. Install Ollama and a model yourself.
2. Copy any existing `nyayalens.sqlite3` first. It is upgraded to version 5, and older releases cannot open it.
3. Start the API with `NYAYA_WORKER=1`, then run `npm run dev` in `web` with Node 20 or newer.
4. Find a failure, open Repair Lab from it and press **Attempt Repair**.

## Main files

| Area | Files |
| --- | --- |
| Engine | `repairlab/engine.py`, `engine_store.py` |
| API and storage | `api/repair_routes.py`, `storage/005.sql`, `discovery/store.py` |
| Interface | `web/src/ui/RepairEngine.tsx`, `web/src/api/repairs.ts`, `web/src/pages/RepairLab.tsx` |
| Tests | `tests/test_repair_engine.py`, `web/tests/repairengine.test.tsx`, `web/tests/minimizer.browser.ts` |
