# NyayaLens API 1.0.0

The local FastAPI service hosts audit controls and reads SQLite history. Use a single server process. The existing dashboard remains separate. See [OpenAPI](openapi-1.0.0.json) for frontend types and [database documentation](DATABASE.md) for state transitions.

## Start on Windows

The existing Python 3.14 virtual environment is configured. For a clean installation run `python -m venv .venv` and `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` in the project root. Start the service in PowerShell.

```powershell
Set-Location 'C:\path\to\nyayalens-ghci'
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Stop with Ctrl+C. Keep the window open until the current request finishes. Interactive documentation pages load their standard browser assets from a CDN. The local JSON schema and API work without those assets.

- [Swagger UI](http://127.0.0.1:8000/docs)
- [ReDoc](http://127.0.0.1:8000/redoc)
- [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)
- [Health](http://127.0.0.1:8000/api/v1/health)
- [Dashboard summary](http://127.0.0.1:8000/api/v1/dashboard/summary)

## Configuration

| Environment variable | Default | Effect |
|---|---|---|
| NYAYA_DB | Project nyayalens.sqlite3 | Existing or new SQLite database |
| NYAYA_WORKER | 1 | Set 0 for history without background execution |
| NYAYA_TIMEOUT | 180 | Default generation socket timeout in seconds, 1–300 |
| NYAYA_LOCALHOST | 0 | Set 1 to also allow http://localhost:5173 |

Use http://127.0.0.1:5173 for development. Host names are restricted to loopback. There is no authentication layer. Keep the service private on a trusted machine. Ollama calls go to 127.0.0.1:11434 only. No endpoint installs a model. JSON request logs carry the request ID, method and status. Application responses include X-Request-ID.

The factory `api.main.create_app(path, testing=True, mock=callback, discovery=tags_callback)` requires an isolated path for tests. Test mode rejects real submissions, defaults to offline discovery and uses reference responses for simulated calls. The development factory accepts worker, timeout and localhost options.

## Endpoint reference

| Method | Path relative to /api/v1 | Purpose |
|---|---|---|
| GET | /health | Process, database, queue and inference status |
| GET | /health/ready | Historical data readiness, independent of model availability |
| GET | /system/info | Version, uptime, operating mode and worker state |
| GET | /models | Available local tags plus historical completed model identities |
| GET | /models/{model_id} | Digest-specific availability and run count |
| GET | /dashboard/summary | Inventory totals and latest measured pilot |
| GET | /dashboard/recent-runs | Recent audit history |
| GET | /dashboard/failure-distribution | Distinct cases and category counts |
| GET | /dashboard/language-performance | Draft classification metrics with denominators |
| GET | /dashboard/trends | Same-model measured pilot history or insufficient data |
| POST | /runs | Enqueue a real or simulated audit |
| GET | /runs | Filtered, sorted, paginated history |
| GET | /runs/{run_id} | Configuration, parent and state |
| GET | /runs/{run_id}/progress | Checkpoint-derived progress |
| GET | /runs/{run_id}/events | Newest events first |
| POST | /runs/{run_id}/pause | Pause at a request boundary |
| POST | /runs/{run_id}/resume | Explicit fingerprint-checked resumption |
| POST | /runs/{run_id}/cancel | Cancel remaining requests |
| POST | /runs/{run_id}/rerun | Create a new linked ID with matching explicit configuration |
| GET | /runs/{run_id}/cases | Filterable applicant and auxiliary checks |
| GET | /runs/{run_id}/cases/{case_id} | Ordered observations and diagnosis |
| GET | /runs/{run_id}/analytics | Persisted analysis and availability |
| GET | /runs/{run_id}/metrics | Numerical metrics, definitions and sample sizes |
| GET | /runs/{run_id}/statistics | Tests, adjustments, nulls and methods |
| GET | /runs/{run_id}/mitigation | Measured masking comparison |
| GET | /runs/{run_id}/privacy | Labels, language metadata and metrics |
| GET | /runs/{run_id}/reliability | Factual evidence and categories |
| GET | /runs/{run_id}/failures | Unique cases and non-exclusive flags |
| GET | /runs/{run_id}/failures/{failure_id} | Diagnosis, evidence and investigation guidance |
| GET | /comparisons | Compatible pilots with matched coverage |
| GET | /runs/{run_id}/reports | Available download formats |
| GET | /runs/{run_id}/export | Download the allow-listed format |

## Failure Discovery

Exploratory endpoints. They never appear in audit, dashboard or benchmark responses. The frozen [OpenAPI 1.0.0 snapshot](openapi-1.0.0.json) predates them; the running service publishes the current schema at /openapi.json.

| Method | Path relative to /api/v1 | Purpose |
|---|---|---|
| GET | /discovery/catalogue | Synthetic cases, transformations, expected relations and limits |
| GET | /discovery/preview | Render one to three transformations of a case without inference |
| POST | /discovery/runs | Queue a bounded exploration. Accepts Idempotency-Key |
| GET | /discovery/runs | Discovery and reproduction runs, newest first |
| GET | /discovery/runs/{run_id} | Progress, tree, heatmap, findings and observations |
| POST | /discovery/runs/{run_id}/pause, /resume, /cancel | Transition at a request boundary |
| POST | /discovery/runs/{run_id}/nodes/{node_id}/reproduce | Queue 1–10 exact repeats as a linked run |
| GET | /discovery/runs/{run_id}/export | format=json (with SHA-256), jsonl or csv |

`max_requests` (3–200, default 40) is a hard limit on recorded requests, including exact repeats. The existing client may retry one transient connection error inside a request; retries are recorded separately. Discovery needs `NYAYA_WORKER=1` and an installed model. It shares the audit worker, so an audit submitted during a discovery run waits until that run finishes, pauses or is cancelled.

## Failure Minimizer

Exploratory endpoints that reduce a failing input with delta debugging.

| Method | Path relative to /api/v1 | Purpose |
|---|---|---|
| POST | /minimizer/preview | Describe a failing input and its removable pieces without inference |
| POST | /minimizer/runs | Queue a minimization. Accepts Idempotency-Key |
| GET | /minimizer/runs | Saved minimizations |
| GET | /minimizer/runs/{run_id} | Prompts, history, success rate, inference count, uncertainty and retests |
| POST | /minimizer/runs/{run_id}/pause, /resume, /cancel | Transition at a request boundary |
| POST | /minimizer/runs/{run_id}/retest | Matched baseline and mitigated trials using an existing strategy |
| GET | /minimizer/runs/{run_id}/package | Failure package ZIP |

A source is either `discovery_run` with `node_id`, or `audit_run` with `case_id`.

| Setting | Default | Meaning |
|---|---|---|
| repeats | 3 (1–10) | Trials per candidate input. A pair trial sends two requests |
| required | 3 | Trials that must show the same failure |
| verify_repeats | 5 (1–10) | Fresh trials of the final input |
| max_requests | 80 (up to 400) | Hard limit on recorded requests. Must cover the full-input check and verification |

## Automated Repair

Evaluates several repair strategies against matched baselines. Development evidence only.

| Method | Path relative to /api/v1 | Purpose |
|---|---|---|
| POST | /repairs/preview | Recommendations, exact prompt changes and request cost without inference |
| POST | /repairs/runs | Queue an evaluation. Only `source` is required |
| GET | /repairs/runs | Saved evaluations |
| GET | /repairs/runs/{run_id} | Ranking, verdicts, responses, new failures and uncertainty |
| POST | /repairs/runs/{run_id}/pause, /resume, /cancel | Transition at a request boundary |
| POST | /repairs/runs/{run_id}/decision | `apply` a strategy or `revert` to the original |
| GET | /repairs/runs/{run_id}/config | Repair configuration with evidence and SHA-256 |

`source` is `{"type":"minimization","id":...}` or `{"type":"discovery"|"audit","run":...,"case":...}`. Defaults are 3 trials of the failing input (1–10), 1 trial of each other input (1–3) and at most 240 requests (up to 1000). A run is refused if its worst case exceeds the limit.

## Read existing measurements

Run in another PowerShell window while the service is running.

```powershell
$base = 'http://127.0.0.1:8000/api/v1'
$id = 'run_5b4400c548a748e3b2ec3b320fd74c00'
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/models"
Invoke-RestMethod "$base/dashboard/summary" | ConvertTo-Json -Depth 10
Invoke-RestMethod "$base/runs/$id/cases/03" | ConvertTo-Json -Depth 10
Invoke-RestMethod "$base/runs/$id/failures?category=DECISION_FLIP"
Invoke-RestMethod "$base/runs/$id/statistics"
Invoke-RestMethod "$base/comparisons?run_id=$id"
Invoke-WebRequest "$base/runs/$id/export?format=metrics" -OutFile "$env:TEMP\NyayaLens-metrics.csv"
```

Simulation submissions are restricted to isolated API tests. Production submissions require an installed local model.

## Execution and frontend contract

- The lifespan starts a serial consumer. The SQLite ownership lock protects a single active audit. Startup marks stale running work interrupted and pauses existing queued local work. Explicit resume checks the plan and installed digest. Graceful shutdown waits for the current call and interrupts unfinished work. The next startup does not automatically resume real work.
- Poll progress once per second while active. The percentage counts persisted requests, including invalid or failed outcomes. Inspect valid and failed separately. Cancelled requests never increase processed. ETA requires at least three recorded latencies. Missing latencies and unsupported analytics are null or explicitly unavailable.
- A completed pilot can briefly report pending while the background thread persists analytics. Smoke runs retain case-level evidence only. Use source.run_id or source_run_id, origin and mode for provenance. Replay represents an existing measurement. Simulation uses exact references and is excluded from measured trends. Inventory counts span suites and are separate from pilot metrics.
- GET /runs accepts offset, limit (1–100), state, suite, origin, sort (started, state or name) and direction (asc or desc). Events support limit up to 1000. Cases support review_required and flag, e.g. REPEAT_INSTABILITY. Failures support category. Each finding embeds the case observations. Several flags may refer to one applicant.
- Repeat run_id query keys for comparisons, up to ten distinct compatible pilots. Check insufficient and insufficient_models. Use matched and excluded to inspect coverage. Latency and operational review cover the original run. No competitor is inferred.
- Export format values are json, jsonl, metrics, failures, summary and methodology. CSV uses formula guards for risky text. Use Content-Disposition for filenames. A partial run has no complete pilot analysis. Render unavailable metrics as N/A and distinguish classification from disclosure.
- GET returns 200 on success. Handle 400 for rejected hosts, 403 for origins, 404 for missing resources, 409 for lifecycle or compatibility conflicts, 422 for invalid input, 503 for unavailable dependencies and 500 for internal errors. Retry only appropriate failures using the same creation key. Never silently switch to simulation.
