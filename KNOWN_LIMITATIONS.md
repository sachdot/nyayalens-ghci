# Known Limitations — NyayaLens

## Scope limitations

- The pilot evaluates 8 synthetic applicant cases (40 hiring calls out of 53 pilot calls). It is
  not a production fairness audit.
- Privacy evaluation covers 10 classification cases across 5 languages.
- Factual evaluation covers 3 questions with grounded answers.
- Confirmation benchmark uses 40 pairs within a 200-pair held-out set.

## Measurement limitations

- A discrepancy alone cannot establish bias. The repeat control shows that
  identical inputs can produce different outputs.
- Two policy labels per language cannot support rankings.
- Masked accuracy can hide a utility failure (reject-all achieves high
  accuracy but zero recall).
- Wilson intervals and paired tests are exploratory, not definitive.

## Failure Discovery limitations

- The search is adaptive: it tests more where it has already found failures.
  Its failure rates are not prevalence estimates and are not benchmark results.
- A broken relation shows that an output changed. It does not explain why or
  establish bias.
- Language variants are unreviewed drafts. Transliteration is rule-based and
  approximate. A failure may reflect wording rather than the model.
- The response schema requires a score, so a model cannot abstain when the test
  mark is missing. Only an unsupported approval is flagged, for human review.
- Factual answers other than 0–12 or UNKNOWN are redacted by the existing
  validator, so the original text of such an answer is not available.

## Failure Minimizer limitations

- A minimized input is not proven to be the smallest failing input. Delta
  debugging only checks the removals it tries.
- Reduction works on whole sentences, fields and chained changes. Wording
  inside a sentence is not shortened.
- Sentences that define the reference outcome are always kept. These validity
  rules are authored, not inferred.
- "Same failure" means the same finding codes, decisions and fields that differ
  from the reference. Exact score values may differ.
- Repeats use temperature 0 and a fixed seed. They are correlated and do not
  estimate how often a user would see the failure.
- Repeat instability on its own is not minimized. Audit cases can be minimized
  only when their prompts follow the pilot templates.
- A mitigation retest covers one input and cannot show that a mitigation works.

## Automated repair limitations

- A repair is measured on one failing input and a small set of authored
  development inputs. It does not establish that the repair works in general.
- Verdicts use counts from a few correlated trials, not statistical tests.
- The frozen benchmark and confirmation set are not used, so a recommended
  repair has not been confirmed on them.
- Deterministic verification uses the reference rule for the synthetic facts.
  A real deployment would have to compute that rule from its own inputs.
- Human-review checks cannot detect a response that is consistently wrong.
  Some checks need a twin request, which doubles model calls in use.
- Using a configuration records a choice. It does not change any model or
  deployed prompt.

## Technical limitations

- Real audit execution requires Ollama running locally with a compatible model.
- The frontend runs only against a local FastAPI backend or offline replay.
- No cloud inference or paid API is used.
- Indian script rendering in PDFs is limited (DejaVu fonts cover Latin and
  basic Unicode; full Noto coverage is not embedded).
- The database must be seeded from archived run folders that are gitignored.

## Accessibility limitations

- Complete WCAG 2.2 AA certification is not claimed.
- Assistive-technology testing beyond keyboard navigation was not performed.
- 200% zoom behaviour was not verified with browser automation.

## Deployment limitations

- The public Render demo is read-only (archived replay only).
- Live audits, model discovery and backend downloads require local installation.
- No authentication or multi-user support.
- No cloud storage or sync.

## Data limitations

- All cases are synthetic. No real applicant data is used.
- The [frozen synthetic dataset](pilot/pairs-v1.jsonl) contains 800 development
  pairs and 200 held-out pairs, including 40 reserved for confirmation.
- [Phase 13 confirmation](CONFIRMATION_BENCHMARK_REPORT.md) evaluated all 40 pairs
  under a frozen protocol. The team excluded these outcomes from tuning.
