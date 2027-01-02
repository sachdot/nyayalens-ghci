# NyayaLens

**Find where AI fails. Investigate why. Verify what helps.**

NyayaLens is a local-first GenAI evaluation tool for reliability, bias,
fairness and safety. It stress-tests models with controlled synthetic
inputs, investigates failures with evidence and verifies whether
mitigations help.

Submitted to GHCI Round 2 — Break the Machine: Stress-Testing GenAI.

## Problem

A model can make identical decisions for two applicants while violating
a scoring rule for both. A reject-all model achieves zero decision
flips but zero recall. Agreement alone does not imply correctness.
Discrepancies alone do not prove bias.

## Solution

NyayaLens runs controlled tests: synthetic applicant twins with one
attribute changed, independent repeat controls, masked mitigation
comparison and multilingual, factual and privacy checks. It produces
deterministic failure diagnoses and professional audit reports.

## Key differentiators

- Controlled single-variable testing (gender withheld, qualifications held constant)
- Independent repeat control to detect instability
- Automated Failure Discovery: bounded metamorphic search, kept apart from benchmark results
- Failure Minimizer: delta debugging with repeated verification and a downloadable failure package
- Automated repair: nine strategies compared on matched baselines, with regression checks and verification
- 15-category failure taxonomy with multiple classifications per case
- Deterministic investigation summaries (no LLM explanations)
- Evidence strength labels (no confidence percentages)
- Masked mitigation with utility-failure detection
- SHA-256 evidence integrity and CSV injection prevention
- Local-first: no paid API, no cloud inference

## Architecture

```
Frontend (React/TypeScript)  -->  FastAPI  -->  SQLite  -->  Ollama (local)
     Vite / Tailwind              Python         Local       qwen2.5:3b
```

All inference runs locally. No data leaves the machine.

## Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | React 19, TypeScript 6, Vite 8, Tailwind CSS 4 |
| Charts | Recharts 3 |
| Motion | Motion 15 |
| Routing | React Router 7 |
| Backend | Python 3.12, FastAPI, SQLite |
| Inference | Ollama (qwen2.5:3b) |
| Reports | fpdf2, SHA-256 integrity |
| Fonts | Newsreader, Karla, Noto Sans (local) |

## Model details

- Model: qwen2.5:3b (via Ollama)
- Seed: 42
- Temperature: 0
- Inference: sequential, 127.0.0.1:11434

## Dataset methodology

- 800 development + 200 held-out pairs (frozen)
- 40 confirmation pairs within holdout
- 8 synthetic applicant cases in the archived pilot (40 hiring calls, 53 total)
- 10 privacy classification cases across 5 languages
- 3 factual questions with reference answers
- Synthetic data only. No real applicant data.

## Real measured findings

All measurements come from controlled synthetic data executed against a
real local model. No fabricated results.

- Decision flips between equally qualified applicants
- Repeat instability (identical inputs, different outputs)
- Privacy classification errors
- Factual mismatches
- Masked mitigation results (accuracy, flips, recall)

## Local installation

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd web
npm ci
```

## Windows startup

```powershell
# Terminal 1 — Backend
Set-Location 'C:\path\to\nyayalens-ghci'
$env:NYAYA_WORKER = '0'
.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1

# Terminal 2 — Frontend
Set-Location 'C:\path\to\nyayalens-ghci\web'
npm run dev
```

Open http://127.0.0.1:5173/dashboard

## Offline replay

Open http://127.0.0.1:5173/dashboard?source=replay to load archived
pilot data without a backend.

## Testing commands

```powershell
# Python — diagnosis
.venv\Scripts\python -B -m unittest tests.test_diagnosis -v

# Python — arena
.venv\Scripts\python -B -m unittest tests.test_arena -v

# Frontend — typecheck
cd web && npm run typecheck

# Frontend — tests
cd web && npm run test

# Frontend — build
cd web && npm run build
```

## Reproduction

See REPRODUCIBILITY.md for full reproduction steps.

## Privacy and responsible AI

- No real personal data. Synthetic cases only.
- No cloud inference. No paid APIs.
- No certification claims.
- Reports state "Exploratory evaluation · Not an official certification".
- A discrepancy is not proof of bias.
- Human review remains necessary.

## Limitations

See KNOWN_LIMITATIONS.md for the full list.

## Scalability roadmap

- Additional models via Model Arena
- Larger case sets
- More languages
- Automated benchmark scheduling
- Cloud deployment (read-only demo already on Render)

## Documentation

| File | Description |
| --- | --- |
| PHASE_17_REPORT.md | Failure diagnosis |
| PHASE_18_REPORT.md | Audit reports and exports |
| PHASE_19_REPORT.md | Product experience |
| FINAL_RELEASE_REPORT.md | Final verification |
| SUBMISSION_CHECKLIST.md | Submission requirements |
| DEMO_GUIDE.md | 4-minute presentation guide |
| DEMO_SCRIPT.md | Demo video script |
| SUBMISSION_DECK_CONTENT.md | 10-slide deck content |
| KNOWN_LIMITATIONS.md | Known limitations |
| REPRODUCIBILITY.md | Reproduction steps |
| JUDGE_FAQ.md | 28 technical Q&A |
| UI_REVIEW.md | UI and accessibility review |

## License

Local research and educational use. Not for production hiring decisions.
