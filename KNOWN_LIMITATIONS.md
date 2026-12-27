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
