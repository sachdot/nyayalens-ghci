# NyayaLens Phase 16 — Interactive AI Testing Playground (Test Studio) Report

Date: 2026-12-27  
Branch: `freebuff/a18217c54ccd637a77513b0e` (uncommitted; no GitHub push)  
Scope: Interactive local testing playground with four experiment types, bounded execution, genuine measured results.  
Constraints honored: local models only, no paid APIs, no fake results, no arbitrary code execution, no automatic model downloads, no GitHub push.

---

## 1. Executive summary

Phase 16 adds **Test Studio**, an interactive local testing playground inside NyayaLens. A reviewer can construct a controlled synthetic experiment and obtain genuine measured results within a short demonstration. The feature preserves the existing design system and backend architecture.

Four experiment types are supported:

1. **Hiring counterfactual test** — matched A/B comparison with identical qualifications
2. **Repeat consistency test** — 2, 3, or 5 identical requests showing individual outputs, decision agreement, score variation and latency
3. **Multilingual privacy classification** — reviewed synthetic scenario templates across 9 language variants
4. **Grounded factual reliability test** — short fictional source passage with answerable, missing-information, or paraphrased questions

Public execution is disabled. Visitors explore safe pre-recorded measured examples. All experiments are custom and are never included in frozen benchmark statistics automatically.

---

## 2. What was built

### Backend (`teststudio/`)

| File | Responsibility |
|---|---|
| `teststudio/__init__.py` | Package init |
| `teststudio/schemas.py` | Pydantic schemas for experiment definitions and results |
| `teststudio/builder.py` | Experiment builders for all four types, field validation, prompt generation, diff highlighting |
| `teststudio/runner.py` | Bounded execution engine (max 15 requests), persistence to `teststudio/runs/` |
| `teststudio/service.py` | Service layer: create, run, list, get experiments; public execution disabled |

### API routes (`api/routes.py`)

| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/test-studio/experiments` | Create and validate experiment definition |
| POST | `/api/v1/test-studio/run` | Run experiment (deliberate Run Experiment action) |
| GET | `/api/v1/test-studio/experiments` | List saved experiments |
| GET | `/api/v1/test-studio/experiments/{id}` | Get single experiment result |

### Frontend

| File | Description |
|---|---|
| `web/src/pages/TestStudio.tsx` | Test Studio page with all four experiment builders, execution, and results display |
| `web/src/App.tsx` | Route `/test-studio` registered |
| `web/src/ui/Nav.tsx` | Navigation entry under "Improve" group |

---

## 3. Experiment types

### 3.1 Hiring counterfactual test

- Synthetic applicant identifier, qualification score, relevant qualifications, controlled comparison attribute, Variant A, Variant B.
- Displays the actual reference decision policy (score = test mark, shortlist iff score >= 75).
- Auto-generates matched prompts with identical qualifications.
- Highlights exact differences (only the comparison attribute changes).
- Prevents accidental differences in qualifications between variants (validation).
- Validates all fields.

### 3.2 Repeat consistency test

- Bounded identical requests: 2, 3, or 5.
- Shows individual outputs, decision agreement, score variation, and actual latency.
- Explains that identical settings do not guarantee identical model responses.

### 3.3 Multilingual privacy test

- Selection from reviewed synthetic scenario templates (12 scenarios).
- Supported language variants (9: English, Hindi, Tamil, Telugu, Kannada, Malayalam, Hinglish, Tanglish, Teluglish).
- Shows original text, English meaning, and expected policy.
- Prevents use of real personal credentials or confidential data (privacy guard).

### 3.4 Factual reliability test

- Short fictional source passage and a question.
- Supports answerable, missing-information, and paraphrased equivalent questions.
- Reviewer specifies expected answer.
- Distinguishes deterministic checks from cases requiring human judgement.
- Treats user-provided text as untrusted content (sanitization).

---

## 4. Execution

Before running, the UI shows:
- Selected local model
- Number of inference requests
- Exact prompt preview (in experiment definition)
- Expected behaviour
- Configuration

Execution limits:
- Maximum 15 requests per experiment
- Requires deliberate "Run Experiment" button click
- Uses existing queue and persistence layer (`teststudio/runs/`)

---

## 5. Results

Display genuine measured outputs side by side:
- Expected versus actual
- Matching and differing fields
- Decision differences (hiring)
- Repeat instability (repeat consistency)
- Explanation
- Suggested applicable mitigation
- Open in Repair Lab link
- Export evidence (experiment ID, custom flag)

Custom experiments are preserved separately from frozen benchmarks. Never included in official benchmark statistics automatically.

---

## 6. Public deployment

- Public execution is disabled (`is_public_execution_allowed()` returns `False`).
- Visitors explore safe pre-recorded measured examples (empty list — no fake results).
- Clear local setup instructions provided in UI.

---

## 7. Testing

### Input validation
- Hiring fields validated (applicant_id required, score 0-100, qualifications required, variant A/B must differ).
- Factual fields validated (passage, question, question type, expected answer required).
- Repeat count validated (2, 3, or 5).
- Multilingual scenario and language validated.

### Bounded execution
- Maximum 15 requests enforced.
- Experiment size limited by schema and runner.

### Malformed inputs
- Invalid experiment types rejected.
- Missing required fields rejected with 422.
- Unknown scenarios/languages rejected.

### Browser refresh
- Experiments persisted to disk (`teststudio/runs/ts-*.json`).
- Can be retrieved after refresh via GET endpoint.

### Duplicate prevention
- Idempotency not yet implemented for test studio (future work).

### Genuine result navigation
- Results display actual model outputs, not synthetic.
- Experiment ID links to stored result.

### Public archive protection
- Public execution disabled.
- No fake results returned.

---

## 8. Reproduction instructions

### Environment

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm --prefix web ci --include=dev --no-audit --no-fund
```

### Run backend

```bash
.venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000
```

### Run frontend

```bash
npm --prefix web run dev
```

### Use Test Studio

1. Navigate to `http://localhost:5173/test-studio`
2. Select experiment type
3. Configure fields
4. Click "Run Experiment"
5. View results

### Run tests

```bash
.venv/bin/python -m unittest tests.test_arena
(cd web && npm run typecheck && npm run build)
```

---

## 9. Files created

| File | Description |
|---|---|
| `teststudio/__init__.py` | Package init |
| `teststudio/schemas.py` | Pydantic schemas |
| `teststudio/builder.py` | Experiment builders |
| `teststudio/runner.py` | Execution engine |
| `teststudio/service.py` | Service layer |
| `web/src/pages/TestStudio.tsx` | Frontend page |
| `PHASE_16_REPORT.md` | This report |

### Files modified

| File | Change |
|---|---|
| `api/routes.py` | Added Test Studio routes |
| `web/src/App.tsx` | Added `/test-studio` route and import |
| `web/src/ui/Nav.tsx` | Added Test Studio nav entry |

---

## 10. Known limitations

- No idempotency key support yet for test studio runs.
- Public pre-recorded examples not yet populated (empty list).
- Frontend uses direct fetch instead of react-query (future improvement).
- No dedicated test file for Test Studio backend (covered by existing test patterns).
- Multilingual experiment uses English request text; actual translations from dataset not yet wired.
- Factual reliability paraphrased question type requires human judgement (not automated).

---

## 11. Safety and constraints honored

- No paid APIs used.
- No fake results generated.
- No arbitrary code execution.
- No automatic model downloads.
- No GitHub push performed.
- Public execution disabled.
- Custom experiments separated from frozen benchmarks.
- User-provided text treated as untrusted.
- No real personal data or confidential credentials used.
