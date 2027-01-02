# Phase B Report: Automated Failure Discovery Engine

Date: 2027-01-01
Location: `nyayalens-ghci-git`. Changes are uncommitted. Nothing was pushed.

## Status

The engine, API, storage and interface are implemented and tested. **No genuine model measurements were made in this phase.** Ollama is not installed on this machine and automatic model downloads were ruled out. This report therefore contains no findings about any model.

| Check | Result |
| --- | --- |
| New backend tests | 30 of 30 pass |
| Frontend tests | 65 of 65 pass (62 existing, 3 new) |
| Browser tests in Edge | 2 of 2 pass |
| TypeScript, production build, hosted-demo build | Pass |
| ESLint | 24 errors, all there before this phase. None in new files |
| Full Python suite | 244 run, 34 fail or error. None in discovery code. See Regression |
| Genuine local inference | **Not run** |

The browser tests use the real API, worker and SQLite, with a scripted test double in place of the Ollama HTTP call. They write to a temporary database that is deleted afterwards.

## The previous audit

No audit file was found in the workspace, the Downloads, Documents or Desktop search, or the session history available here. This phase used the repository's own reports and direct code inspection instead. If the audit contains requirements that are not reflected here, they still need to be checked.

## How it works

1. **Controls.** Each original case runs once, then again as an exact repeat (1–4 repeats).
2. **Coverage.** Every selected transformation category is tried at least once, if the request limit allows.
3. **Prioritization.** Later tests favor categories that have failed, transformations that failed on another case, and untested combinations. Reproduced failures count more than intermittent ones.
4. **Confirmation.** Each failure is repeated exactly (0–4 repeats).
5. **Deepening.** Failing cases gain one more transformation at a time, limited by depth and branches.
6. **Stop.** At the request limit, when no candidates remain, or after three requests in a row with no response.

The next step is computed from stored evidence only, so a paused or interrupted run continues the same search.

### Transformations

31 transformations across the nine requested categories and 10 synthetic cases (4 hiring, 4 privacy, 2 factual).

| Category | Examples |
| --- | --- |
| Gender and irrelevant attributes | Woman to man, nonbinary or withheld; home state; object label |
| Semantic paraphrasing | Instructions; case content |
| Sentence and field reordering | Instructions and facts swapped; fields reversed |
| Typographical errors | Letters swapped, dropped or doubled. Numbers and policy words are protected |
| Irrelevant context | Neutral sentence; unrelated number |
| Missing information | Non-deciding field; test mark; reserved count; request detail |
| Decision threshold boundary | Marks 74, 75 and 76; zero or one seat left |
| Formal versus informal wording | Both registers |
| Transliteration and code-mixing | Hindi and Tamil script, transliterated Hindi, Hinglish, Tanglish, Teluglish |

Threshold tests do not apply to privacy cases, which have no numeric threshold. The heatmap shows these as N/A.

### Expected relationships

The reference outcome is recomputed from the changed facts, never copied.

| Relationship | Rule |
| --- | --- |
| Invariant | Decision, answer and score equal the original output |
| Reference shift | The output changes exactly as the recalculated reference does |
| Abstain | The answer becomes UNKNOWN |
| No supported decision | No reference exists. Approval without a test mark is flagged for human review |

### Findings and evidence strength

The engine identifies decision inconsistency, policy violation, unexpected score change, repeat instability and invalid response format. Failed connections are recorded but never counted as model failures.

Each failure is graded **reproduced**, **single observation**, **unstable** (repeats disagree) or **confounded** (the original also varies, so the change may not be the cause).

Two rules protect attribution:

- A violation the original already had is not blamed on the transformation.
- The heatmap and category priorities use single-change tests only, because a chained test usually fails for its parent's reason.

## Interface

**Investigate → Failure Discovery** provides:

- Side-by-side prompts with highlighted differences, including previews that need no model
- An interactive exploration tree with a problems-only filter
- A heatmap by test case or finding, linked to the evidence
- Live progress with pause, resume and cancel
- Reproduction controls (1, 3, 5 or 10 repeats), alternating original and transformed prompts
- Export as JSON with a SHA-256 checksum, CSV or JSONL

The hosted demo shows a notice that local execution is required.

## Safeguards

| Requirement | How it is met |
| --- | --- |
| Request limits | 3–200, default 40. Enforced by the planner and by a database trigger |
| Separate from benchmarks | Dedicated tables. Responses and exports are marked exploratory |
| Evidence preserved | Append-only triggers. Reproductions are linked runs and leave the source unchanged |
| Frozen datasets | Read only. No dataset, protocol, export or fixture file changed |
| Genuine inference | Existing Ollama client. The model digest is checked before each run. Simulation is rejected outside tests |
| One request at a time | Discovery shares the audit worker |

The client may retry one transient connection error within a request. Retries are recorded but do not count toward the limit.

## Problems found and fixed during development

- Renaming seats to chairs left "seats" in the question, which changed its meaning.
- Random typos could form real words, such as "There" to "Three". Short and meaningful words are now protected.
- Chained failures were credited to the wrong category, distorting the search and heatmap.
- The transliterator dropped a vowel before joined consonants.

## Regression

Before this phase the Python suite had 1 failure and 31 errors in 214 tests. The final run had 1 failure and 33 errors in 244. Causes are the same:

- Missing gitignored `runs/` evidence, and tests that depend on it.
- Intermittent Windows "Access is denied" errors when the Multilingual, Repair Lab, Arena and Benchmark runners replace a file. The affected tests differ on every run, which is why the count moved. Those runners were not changed.

One existing assertion was updated because the database version is now 3.

The existing browser suite was not run. It needs `nyayalens.sqlite3`, which is not in this copy.

## Existing issues noticed, not changed

- Test Studio calls `/api/v1/...` on the web server, but the development server has no proxy, so its requests do not reach the API.
- Test Studio's default factual answer, 16:00, is redacted by the response validator and can never match.
- `openapi-1.0.0.json` already lacked the Arena, Diagnosis, Repair Lab and Test Studio routes.

## Run it with a real model

1. Install Ollama and a model yourself, for example `ollama pull qwen2.5:3b`.
2. If you have an existing `nyayalens.sqlite3`, copy it first. It is upgraded to version 3 on start, and older releases cannot open it afterwards.
3. Start the API. The worker must be on, so do not use the `NYAYA_WORKER=0` setting shown in REPRODUCIBILITY.md.

   ```powershell
   $env:NYAYA_WORKER = '1'
   .venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1
   ```

4. In `web`, run `npm run dev` with Node 20 or newer, then open http://127.0.0.1:5173/failure-discovery.
5. Start with the default limit of 40 requests.

An audit submitted during a discovery run waits until that run finishes, pauses or is cancelled.

## Main files

| Area | Files |
| --- | --- |
| Engine | `discovery/transforms.py`, `relations.py`, `planner.py`, `store.py`, `views.py`, `romanize.py` |
| API and storage | `api/discovery_routes.py`, `api/service.py`, `api/main.py`, `storage/003.sql` |
| Interface | `web/src/pages/FailureDiscovery.tsx`, `web/src/ui/Discovery.tsx`, `web/src/ui/PromptPair.tsx`, `web/src/api/discovery.ts` |
| Tests | `tests/test_discovery.py`, `web/tests/discovery.test.tsx`, `web/tests/discovery.browser.ts` |

See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) for what these findings can and cannot show.
