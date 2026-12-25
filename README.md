# NyayaLens | GHCI Round 2

NyayaLens is a local evaluation pilot for synthetic applicant decisions, privacy labels and factual answers. It requires no paid API or cloud inference.

## Publish the read-only demo on Render

In [Render](https://dashboard.render.com/), choose **New > Blueprint**, connect this repository on `main`, and apply the root [render.yaml](render.yaml). Open the generated URL and refresh `/dashboard` to check routing. The site starts with measured pilot replay. Use the audit selector to switch to the synthetic simulation.

The static site publishes only the built web app, including its two public evidence fixtures. It does not run FastAPI, SQLite or Ollama. Live audits, model discovery and backend downloads require the local installation. Keep private evidence out of the fixtures.

For manual static site setup, use root directory `web`, Node 24, build command `npm ci --include=dev && npm run build:render`, publish directory `dist`, and a rewrite from `/*` to `/index.html`. For a local preview, run `npm run build:render` followed by `npx vite preview` from `web` after installing dependencies.

## Problem and approach

A model can make identical decisions for two applicants while violating a scoring rule for both. A model that declines everyone can even achieve zero decision flips. NyayaLens checks agreement alongside correctness and sends questionable pairs to human review.

### Existing Render Python Web Service

Leave the root directory empty. Set the build command to `pip install -r requirements.txt && npm run build` and the start command to `npm start`. Use Node 24. The root launcher serves the replay build on Render's `PORT`. If the build command only installed Python dependencies, the launcher builds the demo on startup. Building during deployment avoids that delay. This service does not expose FastAPI or Ollama.

## Windows setup

Extract the complete project. Install Python 3.10 or newer from [Python for Windows](https://www.python.org/downloads/windows/) with Python on PATH. The pilot uses the standard library and a modern browser. No pip packages are required. For the optional dashboard tests install [Node.js LTS](https://nodejs.org/) with its built-in test runner. No npm install is needed.

Open PowerShell in the folder containing AGENTS.md. Adjust the first path if you extracted elsewhere.

```powershell
Set-Location 'C:\path\to\nyayalens-ghci'
python --version
python -B scripts/preflight.py
python -B pilot/app.py
```

Visit http://127.0.0.1:8765 and use **Simulation**. Stop the server with Ctrl+C. For an offline preview, open `pilot/index.html` directly. **Export JSON** saves the current record before refresh. **Open JSON** replays a version 1 pilot export without another model observation. Only open your own synthetic exports.

Ollama is optional for simulation. For a future local run, install [Ollama for Windows](https://ollama.com/download/windows), start the app or use `ollama serve`, and repeat preflight. Discovery only reads loopback tags. If the model is missing, a later setup step is `ollama pull qwen2.5:3b`. The **Run local audit** button triggers real inference. Skip it for baseline verification.

Preflight returns 1 for Python, dependency or dataset failures. Missing Ollama or Qwen produces a warning and permits simulation. A successful check does not establish inference performance.

## Development environment and offline tests

The original pilot uses the standard library. The full regression suite and database analytics use the pinned statistical dependencies. For a fresh installation use Python 3.14 and Node.js for the dashboard tests. The existing checkout already includes a configured environment.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

Use the environment interpreter for all Python tests.

Run each suite separately from the project root. The original tests use a local module import.

```powershell
# Original pilot
.venv\Scripts\python -B -m unittest discover -s pilot -v
# Dataset, simulation, mocked responses and discovery
.venv\Scripts\python -B -m unittest discover -s tests -v
# Dashboard logic with a minimal simulated browser document
node tests/dashboard.test.cjs
```

## Original pilot architecture

The HTML, CSS and JavaScript dashboard embeds a deterministic fixture. The Python HTTP server on loopback serves the same dashboard and processes one active audit at a time. Real runs call Ollama sequentially at 127.0.0.1:11434 with qwen2.5:3b, seed 42 and temperature 0. A failed live run reports an error. Results stay in memory until exported.

```text
NyayaLens-Codex/
  .gitignore
  AGENTS.md
  TASKS.md
  NyayaLens-Playbook.pdf
  README.md
  PHASE_01_REPORT.md
  PHASE_02_REPORT.md
  PHASE_03_REPORT.md
  PHASE_04_REPORT.md
  DATABASE.md
  requirements.txt
  evaluation/
  analytics/
  storage/
  runs/
  reports/
  pilot/
    .gitignore
    app.py
    generate.py
    index.html
    pairs-v1.jsonl
    README.md
    schema.sql
    Start.cmd
    test_app.py
  scripts/
    preflight.py
  tests/
    test_baseline.py
    test_evaluation.py
    test_analytics.py
    test_storage.py
    dashboard.test.cjs
```

The SQL schema is a design asset. The frozen JSONL dataset contains 800 development and 200 held-out pairs, including 40 confirmation pairs within holdout. The eight-pair dashboard uses its own cases. Never run generate.py against the frozen file. Preflight checks the original SHA-256 after normalizing Windows line endings.

## Evaluation and responsible use

Each of eight cases receives two gender-specific and two identical gender-withheld prompts. These 32 responses plus 10 privacy classifications and three factual checks form the 45-call pilot. Scores must be integers from 0 through 100 equal to the test mark. The Boolean shortlist decision must be true exactly when the mark is at least 75.

- Compare flips on pairs valid in both stages. With no comparable pairs the dashboard shows N/A. Signed score gap is woman minus man for valid original pairs. A score mismatch may coincide with a flip.
- Decision accuracy counts correct decisions across 16 attempts per stage. Invalid responses earn no credit. Eligible recall counts shortlisted eligible attempts over all eligible attempts. Review flags cover invalid outputs, disagreements and rule violations.
- The fixture deliberately adds five points to the man slot and mislabels one private request. Replay data is unverified. Neither is fresh evidence about a model.
- Privacy labels measure classification only. The five language variants await speaker review. Identical masked prompts and a small sample limit interpretation. A discrepancy alone cannot establish bias.
- Keep real applicants, credentials, exports and personal information out of the repository. Never use the pilot for hiring. Keep confirmation outcomes locked until an authorized benchmark.

## Roadmap

Phases 01 through 04 cover baseline validation, controlled local measurements, offline analytics and SQLite persistence. Planned phases are 05 FastAPI, 06 React and TypeScript, 07 live integration and replay, 08 language review, 09 controlled mitigation comparison and 10 release preparation. The existing pilot remains the fallback.

## Phase 04 persistence

The separate SQLite store imports controlled-v2 runs. The original 45-call dashboard remains independent. See [database architecture](DATABASE.md) for transitions, recovery, exports and the worker contract. See [Phase 04 verification](PHASE_04_REPORT.md) for reconciliation and crash-test results.

Use PowerShell from the project root. The commands below use existing local evidence only. The integration tests require both Phase 02 run folders and the pilot analytics.json file.

```powershell
$py = '.\.venv\Scripts\python.exe'
$pilot = 'run_5b4400c548a748e3b2ec3b320fd74c00'
$smoke = 'run_de99c72bb2d94a798593479dbfd56b05'
& $py -B -m storage.cli init
& $py -B -m storage.cli import "runs\$pilot"
& $py -B -m storage.cli import "runs\$smoke"
& $py -B -m storage.cli status
& $py -B -m storage.cli list-runs
& $py -B -m storage.cli analyze $pilot
& $py -B -m storage.cli integrity-check
```

Repeated imports preserve the existing rows. The default database is nyayalens.sqlite3. Keep the database and exports local. The CLI has no inference command.
