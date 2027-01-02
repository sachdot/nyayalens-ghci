# Reproducibility — NyayaLens

## Environment

- Python 3.10 or newer (tested with 3.12.3).
- Node.js 20 or newer (tested with 24).
- Ollama (optional, for real inference) with qwen2.5:3b.

## Installation

```powershell
# Windows
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd web
npm ci
```

```bash
# Linux / macOS
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cd web
npm ci
```

## Backend startup (Windows)

```powershell
Set-Location 'C:\path\to\nyayalens-ghci'
$env:NYAYA_WORKER = '0'
.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1
```

## Frontend startup (Windows)

```powershell
Set-Location 'C:\path\to\nyayalens-ghci\web'
npm run dev
```

Open http://127.0.0.1:5173/dashboard

## Test commands

```powershell
# Python — diagnosis
.venv\Scripts\python -B -m unittest tests.test_diagnosis -v

# Python — arena
.venv\Scripts\python -B -m unittest tests.test_arena -v

# Python — failure discovery
.venv\Scripts\python -B -m unittest tests.test_discovery -v

# Python — automated repair
.venv\Scripts\python -B -m unittest tests.test_repair_engine -v

# Python — failure minimizer
.venv\Scripts\python -B -m unittest tests.test_minimizer -v

# Browser — failure discovery and minimizer (Edge, temporary database, scripted test double)
cd web && npx playwright test -c playwright.discovery.config.ts

# Python — all (requires runs/ data)
.venv\Scripts\python -B -m unittest discover -s tests

# Frontend — typecheck
cd web && npm run typecheck

# Frontend — tests
cd web && npm run test

# Frontend — lint
cd web && npm run lint

# Frontend — build
cd web && npm run build
```

## Seed database from archived runs

```powershell
$py = '.\.venv\Scripts\python.exe'
$pilot = 'run_5b4400c548a748e3b2ec3b320fd74c00'
$smoke = 'run_de99c72bb2d94a798593479dbfd56b05'
& $py -B -m storage.cli init
& $py -B -m storage.cli import "runs\$pilot"
& $py -B -m storage.cli import "runs\$smoke"
& $py -B -m storage.cli analyze $pilot
```

Note: the `runs/` directory is gitignored. Archived run folders must be
obtained separately.

## Offline replay

Open http://127.0.0.1:5173/dashboard?source=replay to load the bundled
pilot archive without a backend.

## Determinism

- All explanations are deterministic rules on stored evidence.
- No LLM inference is used for explanations.
- The same input produces the same output.
- Test results are reproducible across runs.
