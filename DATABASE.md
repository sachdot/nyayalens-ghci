# Local audit database

Phase 04 uses the storage package at the project root. The CLI operates offline. SQLite stores local synthetic evidence in nyayalens.sqlite3. Keep the database, WAL, worker lock and evidence exports out of Git. The existing *.sqlite* and runs/ exclusions cover the default locations. Use a local filesystem and keep one canonical path to the database.

## Connections and schema

storage.database.connect opens a connection with foreign keys enabled, a five-second lock wait, WAL journaling and FULL synchronization. Each caller owns its connection. BEGIN IMMEDIATE serializes modifications. Sequential migration scripts run inside a transaction using PRAGMA user_version. A future schema is rejected. Version 001 defines the tables, transitions and event triggers. Version 002 adds a unique checkpoint index and guards for initial state and observation insertion. Version 003 adds discovery_runs, discovery_nodes and discovery_observations for exploratory evidence and changes no existing table. Earlier releases reject a version 003 database, so copy the file before upgrading if you need to go back. New migrations need a numbered SQL file and a VERSION increment.

Discovery tables are separate so that no benchmark or pilot query can include exploratory evidence. Triggers make nodes and observations append-only, keep run configuration immutable, enforce the lifecycle and reject observations beyond max_requests. Findings are derived from observations on read and are not stored.

Version 004 adds minimizations and minimization_observations for the Failure Minimizer and its mitigation retests. It changes no existing table. Each minimization stores a frozen snapshot of the failing sentences, and its history is replayed from the stored responses, so there is no separate history table. Observations are append-only and limited by max_requests.

Version 005 adds repairs, repair_observations and repair_decisions for automated repair. It changes no existing table. Model responses are stored as received and are append-only. External corrections are derived when read. The configuration in use is an append-only apply and revert log.

The design extends pilot/schema.sql. An observation is the durable checkpoint. Pending work is computed from requests without observations. This avoids maintaining a second counter that can drift.

| Table | Identity and relationship |
|---|---|
| models | Numeric ID with unique name and digest combination |
| runs | Model foreign key, unique request key, origin, immutable-in-use plan fingerprint, manifest, import checksum, lifecycle and timestamps |
| queue | Increasing ticket and one unique run reference |
| cases | Run and synthetic case ID with family and reference JSON |
| requests | Run and request ID, unique ordered sequence, case foreign key, prompt and slot in job JSON |
| observations | One row per run and request with status, parsed output, available latency, retry and token metadata |
| events | Ordered run history of creation, state transitions, starts, checkpoints and analysis |
| failures | Run, subject and code with request-level reasons or case-level diagnoses |
| metrics | Run and name with version-specific Phase 03 metric JSON, statistical tests, mitigation and factual categories |

The request sequence distinguishes identical prompts on A and its deliberate repeat. Reusing an idempotency key with changed configuration fails. Distinct keys permit deliberate new audits. Repeated evidence imports compare the run ID and canonical content digest. Source labels distinguish replay, local and mock. A hash verifies consistency and cannot attest to provenance.

## Lifecycle

| Current state | Allowed next states |
|---|---|
| CREATED | QUEUED, CANCELLED, or COMPLETED for validated imports only |
| QUEUED | RUNNING, PAUSED, CANCELLED, FAILED |
| RUNNING | PAUSING, CANCELLING, INTERRUPTED, FAILED, COMPLETED |
| PAUSING | PAUSED, CANCELLING, FAILED |
| PAUSED | QUEUED, CANCELLED |
| CANCELLING | CANCELLED, FAILED |
| INTERRUPTED | QUEUED, CANCELLED |
| FAILED, COMPLETED, CANCELLED | Terminal |

The database lifecycle trigger checks these edges, logs each change and manages tickets. A partial unique index enforces one active audit. Enqueuing or resuming adds a new ticket at the tail. A separate SQLite exclusive transaction on the .worker file prevents concurrent worker ownership while allowing control requests on the main database. The OS releases the lock when a process dies. Never delete this file to force a lock release.

## Worker contract

Use storage.database.create with a stable request key, model, digest, mode and origin. Submit with control(db, uid, "enqueue"). A supervisor calls storage.worker.run_next once per queue item until it returns None. Mock runs require a supplied callback. Local execution requires explicit allow_local=True with a local head, and verifies the installed digest before processing. The existing serial Ollama client bounds each HTTP socket operation at 180 seconds with one transient retry. Arbitrary injected mock callbacks run synchronously. No HTTP server or background daemon is started by the CLI.

One transaction records START, then the worker performs the call outside the transaction. A second transaction persists the observation, classification and CHECKPOINT. Invalid schema results from the model client are recorded and processing continues. Terminal transport failures move the audit to FAILED. Pause and cancel drain the in-flight call and preserve committed work. Queued controls take effect immediately.

After unexpected termination, recover acquires ownership before moving stale RUNNING to INTERRUPTED. Pending pause or cancel is finalized. A fresh worker also performs this check. Resume requires the fingerprint shown by list-runs and verifies stored jobs against the current template and settings. It only schedules requests without observations. If the process died after sending a request but before committing its result, that one request may execute again. Committed observations remain unique. Audit history may show more START events than checkpoints.

## CLI operations in PowerShell

From the project root set $py to the existing virtual environment interpreter. Supply a run ID as $id. Global --db PATH before the subcommand selects another database.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B -m storage.cli list-runs
& $py -B -m storage.cli events $id
& $py -B -m storage.cli integrity-check
```

For eligible nonterminal worker audits only, available controls are pause $id, cancel $id, recover and resume $id $fingerprint. Recovery refuses to take ownership from a live worker. Completed imports cannot be resumed.

Import reads all four controlled-v2 files from a completed local smoke or pilot directory. It validates the manifest, job order, prompts, references, output schema, error ledger and counts in a single atomic import operation. A duplicate returns created=false. Export writes a new directory under a supplied destination and refuses overwrite. Export preserves parsed evidence rather than original whitespace. Partial and mock exports are inspection artifacts and cannot enter the real replay importer. Worker-generated export elapsed time sums call latencies. Replay exports preserve original elapsed time.

```powershell
$id = 'run_5b4400c548a748e3b2ec3b320fd74c00'
$dest = Join-Path runs ([guid]::NewGuid().ToString())
& $py -B -m storage.cli export $id $dest
& $py -B -m storage.cli import (Join-Path $dest $id)
```

Analyze reads complete pilot observations from SQLite, calls Phase 03 directly and upserts metrics and failure flags. It never treats a replay as new data. Integrity verification checks SQLite pages, foreign keys, request references, model identity, plan fingerprints, queue membership, checkpoint order, completion counts and canonical replay content. For backup use SQLite's backup mechanism or close all clients before copying database files.
