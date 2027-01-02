# Phase C Report: Failure Minimizer

Date: 2027-01-01
Location: `nyayalens-ghci-git`. Changes are uncommitted. Nothing was pushed.

## Status

The minimizer is implemented, tested and connected to Failure Discovery, the audit Investigation page and Repair Lab. **It has not been run against a real model.** Ollama is still not installed on this machine, and nothing was downloaded. This report therefore contains no findings about any model.

| Check | Result |
| --- | --- |
| New backend tests | 22 pass, plus the 30 from Phase B |
| Frontend tests | 67 of 67 pass (2 new) |
| Browser tests in Edge | 6 of 6 pass (4 new) |
| TypeScript, production build, hosted-demo build | Pass |
| ESLint | 24 errors, all older than Phase B. None in new files |
| Full Python suite | 266 run, 29 fail or error. None in discovery or minimizer code |
| Genuine local inference | **Not run** |

The browser tests use the real API, worker and database with a scripted test double in place of the Ollama HTTP call. Figures such as "53% reduction" that appear in test screenshots describe the planted defect, not a model.

One existing frontend test failed once while other builds were running, then passed in two reruns. The 29 Python failures are the same causes as before: missing gitignored `runs/` evidence and intermittent Windows file-access errors in older runners. Two existing assertions of the database version were updated to 4.

## Where to find it

| From | Action |
| --- | --- |
| Failure Discovery, a failed test case | Minimize this failure |
| Investigation of a flagged applicant (local audit) | Minimize this failure |
| Failure Explorer, Inspect on a privacy or factual failure (local audit) | Minimize this failure |
| Investigate → Failure Minimizer | Saved minimizations |
| A verified result | Send to Repair Lab |

## How it works

1. **Snapshot.** The failing prompts are frozen as labeled sentences. Typos and chained changes are preserved exactly.
2. **Check the full input.** It must fail the same way often enough, or the run stops without removing anything.
3. **Delta debugging.** The search tries keeping subsets and removing subsets, using smaller pieces when nothing works.
4. **Validity checks before any request.** A candidate is rejected if the reference outcome would change, the controlled difference would disappear, or a chained change would no longer have an effect.
5. **Repeated testing.** Each candidate needs the configured number of matching trials. It is rejected as soon as that becomes impossible.
6. **Final verification.** The result gets fresh trials, which give the reported success rate. The budget for this is reserved in advance.
7. **Stop.** When no removal is accepted, the request limit is reached, or three requests in a row get no response.

The history is replayed from stored responses, so a resumed run takes the same path, and the timeline shows what was actually sent.

### What can be removed

- Optional sentences and fields, such as the introduction, home state, projects or format instruction.
- Added context and other chained changes, when more than one change exists and the reference stays the same.
- Both prompts of a pair are reduced together.

Sentences that define the reference are never removed, for example the test mark and decision rule.

### "Same failure"

A candidate counts only if it produces the same finding codes, the same decisions and the same fields differing from the reference. A smaller input that fails in a new way is rejected.

### Honest outcomes

| Outcome | Meaning |
| --- | --- |
| Reduced and verified | A smaller input reproduced the failure in the final trials |
| No reduction found | The full input fails, and no tested removal kept the failure |
| Stopped before reducing | The request limit ended the search first |
| Not verified | The final input did not fail often enough |
| Could not reproduce | The full input did not fail again |
| Stopped early | Cancelled or failed before verification |

The interface never claims a globally smallest input. It says nothing further can be removed only when every smaller combination of the remaining pieces breaks a validity rule. Otherwise it says the result is not proven minimal.

## What each result shows

- Full and minimized prompts, with removed sentences struck through
- A timeline of every candidate, including those rejected without a request
- Reduction percentage by words, and sentence counts
- Success rate with its trial count and a 95% interval
- Requests actually sent, split by stage, with transport retries listed separately
- Remaining uncertainty and why each remaining piece was kept

## Failure package

A ZIP with the exact prompts, model digest, settings, target failure, history, every response, checksums and `reproduce.py`. The script needs only Python and a local Ollama. It refuses non-loopback addresses and a different model digest. It uses the same failure rules and response validator as the application. A test runs it against a local stand-in server.

## Repair Lab

A verified failure can be retested with the existing mitigation strategies that apply to it. Baseline and mitigated trials run side by side. The table separates "same failure" from "any finding", so a changed failure is not counted as a fix. The guardrail strategy checks the baseline responses and sends no extra requests. Results are labeled diagnostic.

## Safeguards

- New tables only (`storage/004.sql`). Observations are append-only, and a database trigger enforces the request limit.
- Real runs require the recorded model digest. Simulation is rejected outside tests.
- Minimization shares the single worker with audits and discovery.
- No frozen dataset, protocol, export or fixture changed. Source evidence is read only.

## Problems found and fixed during review

- A cancelled run could be shown as verified or as stopped by the request limit.
- "Nothing further can be removed" checked single removals only.
- Two candidates with identical prompts could have made the search repeat without end.

## Not covered

- Wording inside a sentence is not shortened.
- Repeat instability on its own is not minimized.
- Repeats use temperature 0 and a fixed seed, so they are correlated.
- Phase B notes that the previous technical audit could not be found. That still applies.

## Run it with a real model

1. Install Ollama and a model yourself.
2. Copy any existing `nyayalens.sqlite3` first. It is upgraded to version 4 on start, and older releases cannot open it.
3. Start the API with `NYAYA_WORKER=1`, then run `npm run dev` in `web` with Node 20 or newer.
4. Run a discovery, open a failed case and choose **Minimize this failure**.

The default limit is 80 requests, with 3 trials per candidate and 5 verification trials.

## Main files

| Area | Files |
| --- | --- |
| Engine | `discovery/minimize.py`, `minimize_store.py`, `reproduce.py` |
| Shared changes | `discovery/transforms.py`, `relations.py`, `store.py` |
| API and storage | `api/minimizer_routes.py`, `api/service.py`, `storage/004.sql` |
| Interface | `web/src/pages/FailureMinimizer.tsx`, `web/src/ui/MinimizedRepair.tsx`, `web/src/api/minimizer.ts` |
| Tests | `tests/test_minimizer.py`, `web/tests/minimizer.test.tsx`, `web/tests/minimizer.browser.ts` |
