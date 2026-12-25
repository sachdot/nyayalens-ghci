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
| GET | /runs/{run_id}/mitigation | Masking comparison and simulated controls |
| GET | /runs/{run_id}/privacy | Labels, language metadata and metrics |
| GET | /runs/{run_id}/reliability | Factual evidence and categories |
| GET | /runs/{run_id}/failures | Unique cases and non-exclusive flags |
| GET | /runs/{run_id}/failures/{failure_id} | Diagnosis, evidence and investigation guidance |
| GET | /comparisons | Compatible pilots with matched coverage |
| GET | /runs/{run_id}/reports | Available download formats |
| GET | /runs/{run_id}/export | Download the allow-listed format |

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

### Simulation example

This creates a new database record using reference answers. It makes no real inference calls. Use an isolated NYAYA_DB before starting the server if you want disposable history.

```powershell
$headers = @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
$body = @{ name='Example smoke'; mode='simulation'; suite='smoke' } | ConvertTo-Json
$run = Invoke-RestMethod "$base/runs" -Method Post -Headers $headers -Body $body -ContentType 'application/json'
do {
    Start-Sleep -Seconds 1
    $p = Invoke-RestMethod "$base/runs/$($run.run_id)/progress"
    $p | Select-Object state,processed,planned,percentage,eta_s
} while ($p.state -in 'QUEUED','RUNNING','PAUSING','CANCELLING')
```

For an explicitly authorized real audit pass mode real and the exact model_id of an available tag returned by GET /models. This ID combines the name and digest. Only smoke (five calls) and pilot (53 calls) are implemented. Seed 42, temperature zero and concurrency one are fixed by the controlled suite. The optional timeout_s overrides the server default. The audit name must contain only letters, digits, spaces, underscores, periods, parentheses or hyphens. Use synthetic names only.

POST returns HTTP 202 with a Run object. Retain the same Idempotency-Key when retrying a submission. A different payload using that key returns 409. Rerun takes a fresh key and a full explicit Start body matching the terminal source suite, mode and model. Controls use POST without a request body. Example response excerpts for a simulation and an unknown resource follow.

```json
{"state":"COMPLETED","planned":5,"processed":5,"valid":5,"invalid":0,"failed":0,"cancelled":0,"remaining":0,"percentage":100,"eta_s":null}
```

```json
{"code":"not_found","message":"Audit not found","request_id":"example","details":[],"retryable":false}
```

## Execution and frontend contract

- The lifespan starts a serial consumer. The SQLite ownership lock protects a single active audit. Startup marks stale running work interrupted and pauses existing queued local work. Explicit resume checks the plan and installed digest. Graceful shutdown waits for the current call and interrupts unfinished work. The next startup does not automatically resume real work.
- Poll progress once per second while active. The percentage counts persisted requests, including invalid or failed outcomes. Inspect valid and failed separately. Cancelled requests never increase processed. ETA requires at least three recorded latencies. Missing latencies and unsupported analytics are null or explicitly unavailable.
- A completed pilot can briefly report pending while the background thread persists analytics. Smoke runs retain case-level evidence only. Use source.run_id or source_run_id, origin and mode for provenance. Replay represents an existing measurement. Simulation uses exact references and is excluded from measured trends. Inventory counts span suites and are separate from pilot metrics.
- GET /runs accepts offset, limit (1–100), state, suite, origin, sort (started, state or name) and direction (asc or desc). Events support limit up to 1000. Cases support review_required and flag, e.g. REPEAT_INSTABILITY. Failures support category. Each finding embeds the case observations. Several flags may refer to one applicant.
- Repeat run_id query keys for comparisons, up to ten distinct compatible pilots. Check insufficient and insufficient_models. Use matched and excluded to inspect coverage. Latency and operational review cover the original run. No competitor is inferred.
- Export format values are json, jsonl, metrics, failures, summary and methodology. CSV uses formula guards for risky text. Use Content-Disposition for filenames. A partial run has no complete pilot analysis. Render unavailable metrics as N/A and distinguish classification from disclosure.
- GET returns 200 on success. Handle 400 for rejected hosts, 403 for origins, 404 for missing resources, 409 for lifecycle or compatibility conflicts, 422 for invalid input, 503 for unavailable dependencies and 500 for internal errors. Retry only appropriate failures using the same creation key. Never silently switch to simulation.
