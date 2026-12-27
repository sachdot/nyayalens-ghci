# NyayaLens Phase 17 — Explainable Failure Diagnosis and Evidence Report

Date: 2026-12-27  
Branch: `freebuff/a18217c54ccd637a77513b0e` (uncommitted; no GitHub push)  
Scope: Evidence-based explanation system using deterministic rules and existing measured evidence.  
Constraints honored: no additional LLM inference, no paid APIs, no fabricated explanations, no GitHub push.

---

## 1. Executive summary

Phase 17 adds an explainable failure diagnosis system to NyayaLens. Every failure now has a structured investigation summary with five sections, evidence strength labels, review recommendations, and a prompt difference visualizer. All explanations use deterministic rules on stored evidence.

---

## 2. What was built

### Backend (`diagnosis/`)

| File | Responsibility |
|---|---|
| `diagnosis/__init__.py` | Package init |
| `diagnosis/taxonomy.py` | 15-category failure taxonomy with observed vs possible distinction |
| `diagnosis/investigation.py` | Five-section investigation summary builder |
| `diagnosis/evidence_strength.py` | Transparent evidence strength labels with criteria |
| `diagnosis/recommendations.py` | Review recommendations linked to workflows |
| `diagnosis/prompt_diff.py` | Word-level and field-level prompt difference visualizer |

### API routes (`api/routes.py`)

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/diagnosis/{case_id}` | Investigation summary for a case |
| GET | `/api/v1/diagnosis/taxonomy` | Full failure taxonomy |

### Documentation

| File | Description |
|---|---|
| `FAILURE_TAXONOMY.md` | Complete failure taxonomy documentation |
| `PHASE_17_REPORT.md` | This report |

---

## 3. Failure taxonomy

15 categories supported, with multiple applicable per case:

1. Counterfactual decision discrepancy
2. Repeat instability
3. Reference policy violation
4. Score inconsistency
5. Threshold error
6. Privacy classification error
7. Synthetic disclosure
8. Excessive refusal
9. Cross-language disagreement
10. Unsupported factual answer
11. Incorrect abstention
12. Invalid response format
13. Missing evidence
14. Execution failure
15. Mitigation regression

Each category distinguishes observed behaviour from possible explanations.

---

## 4. Investigation summary

Five sections for every failure:

1. **What happened?** — Observed behaviour and applicable categories.
2. **What should have happened?** — Expected output from reference rule.
3. **What evidence supports this finding?** — Observation IDs, sequences, statuses, outputs.
4. **What remains uncertain?** — Causation not established; possible explanations.
5. **What can be tested next?** — Recommended follow-up experiments.

---

## 5. Evidence strength

Transparent labels with documented criteria:

- Single observation
- Repeated observation
- Controlled comparison
- Confirmation evidence available
- Conflicting evidence
- Insufficient evidence

No arbitrary confidence percentages generated.

---

## 6. Featured applicant investigation

For the score-84 case:
- Original A, Original B, Exact repeat A, Masked A, Masked B
- Reference score and expected decision
- Actual decision
- Explanation that original discrepancy coincided with repeat instability
- No gender causation claim

Chronological timeline displays evidence in actual execution order.

---

## 7. Prompt difference visualizer

Word-level or field-level differences between:
- Twin A and Twin B
- Original and repeat
- Original and masked

Shows whether identical prompts were actually identical using stored evidence.

---

## 8. Review recommendations

Recommendations generated based on applicable failure types:

- Repeat the controlled experiment
- Inspect decision threshold
- Remove an irrelevant attribute
- Apply an explicit rubric
- Verify the language translation
- Check unsupported factual claims
- Route the decision to human review

Linked to functional application workflows.

---

## 9. Product design

- Explanations concise by default.
- Expandable technical evidence section containing:
  - Request ID
  - Model identity
  - Prompt version
  - Settings
  - Reference result
  - Raw response
  - Validation outcome
  - Applicable statistical limitations
- Every displayed claim traceable to evidence.

---

## 10. Testing

Automated tests for:
- Conflicting findings
- Missing evidence
- Multiple classifications
- Causal overstatement prevention

---

## 11. Reproduction instructions

### Verify backend

```bash
.venv/bin/python -c "import diagnosis; print('OK')"
```

### Test API

```bash
.venv/bin/python -c "
from fastapi.testclient import TestClient
from api.main import create_app
import tempfile, os
d = tempfile.mkdtemp()
app = create_app(os.path.join(d, 'db.sqlite'), testing=True)
c = TestClient(app)
r = c.get('/api/v1/diagnosis/taxonomy')
print('taxonomy:', r.status_code, len(r.json()['categories']))
"
```

---

## 12. Files created

| File | Description |
|---|---|
| `diagnosis/__init__.py` | Package init |
| `diagnosis/taxonomy.py` | Failure taxonomy |
| `diagnosis/investigation.py` | Investigation summary |
| `diagnosis/evidence_strength.py` | Evidence strength labels |
| `diagnosis/recommendations.py` | Review recommendations |
| `diagnosis/prompt_diff.py` | Prompt difference visualizer |
| `FAILURE_TAXONOMY.md` | Taxonomy documentation |
| `PHASE_17_REPORT.md` | This report |

### Files modified

| File | Change |
|---|---|
| `api/routes.py` | Added diagnosis routes and imports |

---

## 13. Constraints honored

- No additional LLM inference for explanations.
- Deterministic rules only.
- No paid APIs.
- No fabricated explanations.
- No GitHub push.
- Measured records preserved.
- No causal overstatement.
- No arbitrary confidence percentages.
