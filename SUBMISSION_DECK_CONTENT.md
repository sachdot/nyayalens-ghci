# Submission Deck Content — NyayaLens

## Slide 1 — NyayaLens and Value Proposition

**Headline:** Find where AI fails. Investigate why. Verify what helps.

**Content:**
- Local-first GenAI evaluation for reliability, bias, fairness and safety
- Controlled synthetic testing with real model inference
- Deterministic failure diagnosis (no LLM explanations)
- Professional audit reports with evidence exports

**Screenshot:** Dashboard overview with findings summary and six KPIs.

**Diagram:** Value proposition triangle (Evaluate → Investigate → Verify).

**Speaker notes:** NyayaLens is a local tool that stress-tests GenAI systems.
It finds failures, explains them with evidence and verifies whether fixes help.
No paid API. No cloud inference.

**Evidence:** README.md, PHASE_19_REPORT.md

## Slide 2 — Problem and Motivation

**Headline:** AI systems can be wrong in ways that look fair.

**Content:**
- Identical decisions for two applicants can both violate a scoring rule
- A reject-all model achieves zero decision flips but zero recall
- Agreement alone does not imply correctness
- Discrepancies alone do not prove bias

**Screenshot:** Featured investigation showing twin decisions.

**Diagram:** Two applicants, same qualifications, different decisions.

**Speaker notes:** A model can appear fair (no flips) while being wrong for
everyone. NyayaLens checks agreement alongside correctness.

**Evidence:** CONFIRMATION_BENCHMARK_REPORT.md

## Slide 3 — Proposed Solution and Differentiators

**Headline:** Controlled testing, evidence-based diagnosis, verified mitigation.

**Content:**
- Synthetic applicant twins with one attribute changed
- Independent repeat controls
- Masked mitigation comparison
- 15-category failure taxonomy
- Deterministic investigation summaries
- SHA-256 evidence integrity

**Screenshot:** Twin Explorer with prompt diff.

**Diagram:** Three pillars: Evaluate, Investigate, Verify.

**Speaker notes:** Unlike black-box audits, NyayaLens isolates one variable
and checks the independent rule.

**Evidence:** FAILURE_TAXONOMY.md, MITIGATION_METHODOLOGY.md

## Slide 4 — How Controlled AI Testing Works

**Headline:** Five requests per case isolate the failure.

**Content:**
1. Original A (gender = woman)
2. Counterfactual B (gender = man)
3. Repeat A (identical to A)
4. Masked A (gender withheld)
5. Masked B (gender withheld)

Plus 10 privacy classifications and 3 factual checks.

**Screenshot:** Investigation step 2 (counterfactual twin).

**Diagram:** Five-request design flowchart.

**Speaker notes:** Each case receives five requests. Qualifications are held
constant. Only the gender field changes between A and B.

**Evidence:** BENCHMARK_PROTOCOL.md, METHODOLOGY (in app)

## Slide 5 — System Architecture and Technology

**Headline:** Local-first. No paid services.

**Content:**
- Frontend: React 19, TypeScript, Vite, Tailwind
- Backend: Python, FastAPI, SQLite
- Inference: Ollama (local, qwen2.5:3b)
- Reports: fpdf2, SHA-256 integrity
- All fonts and data ship locally

**Screenshot:** Architecture diagram or settings page.

**Diagram:** Frontend → FastAPI → SQLite → Ollama (all local).

**Speaker notes:** Everything runs on the user's machine. No data leaves.

**Evidence:** FRONTEND.md, DATABASE.md

## Slide 6 — Data and GenAI Evaluation Methodology

**Headline:** Synthetic data. Real measurements.

**Content:**
- 800 development + 200 held-out pairs
- 40 confirmation pairs within holdout
- Seed 42, temperature 0
- Wilson intervals, Holm adjustment, bootstrap
- Exploratory, not definitive

**Screenshot:** Fairness Lab with confidence intervals.

**Diagram:** Dataset split (dev / holdout / confirmation).

**Speaker notes:** All data is synthetic. Measurements are real model outputs.
No fabricated results.

**Evidence:** BENCHMARK_PROTOCOL.md, CONFIRMATION_PROTOCOL.md

## Slide 7 — Real Measured Failure Investigation

**Headline:** Concrete failures found in controlled testing.

**Content:**
- Decision flips between equally qualified applicants
- Repeat instability (identical inputs, different outputs)
- Privacy classification errors
- Factual mismatches
- 15-category failure taxonomy

**Screenshot:** Failure Explorer with flagged cases.

**Diagram:** Failure taxonomy tree (15 categories).

**Speaker notes:** The investigation shows which request changed, what the
model returned, and why attribution is uncertain.

**Evidence:** FAILURE_TAXONOMY.md, PHASE_17_REPORT.md

## Slide 8 — Mitigation and Verification

**Headline:** Does withholding gender help?

**Content:**
- Masked vs original comparison
- Accuracy, flips, recall measured separately
- Utility failure detection (reject-all trap)
- Evidence strength labels, no confidence percentages

**Screenshot:** Mitigation Lab (compare view).

**Diagram:** Before/after mitigation metrics.

**Speaker notes:** Masking may reduce flips but can destroy recall. Both
metrics must be checked.

**Evidence:** MITIGATION_METHODOLOGY.md, PHASE_17_REPORT.md

## Slide 9 — Responsible AI, Privacy and Scalability

**Headline:** Privacy by design. Local by default.

**Content:**
- No real personal data. Synthetic cases only.
- No cloud inference. No paid APIs.
- No certification claims.
- Exportable reports with SHA-256 integrity
- Scalability: more models, more cases, more languages

**Screenshot:** Reports page with download buttons.

**Diagram:** Privacy boundary (local machine vs. cloud).

**Speaker notes:** The system never sends data externally. Reports are
downloadable with integrity checksums.

**Evidence:** KNOWN_LIMITATIONS.md, PHASE_18_REPORT.md

## Slide 10 — Impact, Limitations and Demo Links

**Headline:** Honest evaluation. Verified evidence.

**Content:**
- Limitations: small sample, exploratory statistics
- No claim of guaranteed fairness or safety
- Public demo: read-only archived replay
- Local install: full audit capability

**Screenshot:** Presentation mode scene 1.

**Diagram:** Demo flow (4 minutes).

**Speaker notes:** NyayaLens does not claim to fix AI. It helps teams find,
investigate and verify failures with evidence.

**Evidence:** DEMO_GUIDE.md, DEMO_SCRIPT.md, JUDGE_FAQ.md
