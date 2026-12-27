# NyayaLens Phase 18 — Professional Audit Reports and Evidence Exports Report

Date: 2026-12-27  
Branch: `freebuff/a18217c54ccd637a77513b0e` (uncommitted; no GitHub push)  
Scope: Polished downloadable reports for responsible AI reviewers, engineering teams, and hackathon judges.  
Constraints honored: free local tools only, no paid APIs, no fabricated measurements, no GitHub push.

---

## 1. Executive summary

Phase 18 adds professional audit report generation to NyayaLens. Reports are available as PDF (executive summary and technical audit), CSV, JSON, and as a reproducibility evidence package. Static reports can be generated at build time from archived evidence for public download. Evidence integrity is protected via SHA-256 checksums, export manifests, and CSV formula injection prevention.

---

## 2. What was built

### Backend

| File | Responsibility |
|---|---|
| `reports/__init__.py` | Package init |
| `reports/pdf.py` | PDF generation (executive summary, technical audit) with NyayaLens branding |
| `reports/integrity.py` | Evidence integrity (checksums, manifests, sanitization, CSV injection prevention) |
| `reports/static.py` | Build-time static report generation from archived evidence |

### Modified files

| File | Change |
|---|---|
| `api/reports.py` | Added `executive` and `technical` PDF formats to download route |
| `web/src/pages/Reports.tsx` | Added executive PDF and technical PDF download buttons |

### Documentation

| File | Description |
|---|---|
| `PHASE_18_REPORT.md` | This report |

---

## 3. Report types

| Type | Format | Description |
|---|---|---|
| Executive summary | PDF (1 page) | Audit identity, model, run ID, date, dataset, coverage, findings, review items, mitigation, limitations, next steps |
| Technical audit | PDF (multi-page) | Full technical report with 14 sections |
| CSV metrics | CSV | Numerators, definitions, denominators |
| JSON evidence | JSON | Run metadata, observations, analytical results |
| Failure flags | CSV | Non-exclusive diagnostic categories |
| Methodology | Markdown | Statistical assumptions and missing data |
| Evidence pack | ZIP | All reports + manifest.json |

---

## 4. Visual design

- Professional editorial design consistent with NyayaLens visual identity
- Palette: ivory, pine, sage, restrained apricot accents
- Clean tables, readable labels, page numbers, headers and footers
- NyayaLens branding in title block (pine background, white text)
- Uses DejaVu fonts for Unicode support (limited Indian script coverage noted)

---

## 5. Evidence integrity

- SHA-256 file checksums in export manifest
- Dataset fingerprint, model identity, prompt version, evaluation configuration, run ID
- Export manifest with file sizes and checksums
- Checksums provide integrity checking and do not independently authenticate authorship
- CSV formula injection prevention (values starting with =, +, -, @ are prefixed with ')
- Filename sanitization
- Content sanitization

---

## 6. Responsible AI

- Reports explicitly state "Exploratory evaluation · Not an official certification"
- Limitations section in every report
- Distinguishes observed errors, statistical evidence, and recommended interventions
- No certification claims

---

## 7. Public archive downloads

- `generate_static_reports()` creates PDFs from archived evidence at build time
- Static reports downloadable without running backend
- Manifest with SHA-256 checksums for verification
- No raw private or unreviewed user experiments published

---

## 8. Verification

### Tests run

- TypeScript typecheck: passed
- Web build: passed
- PDF generation: verified (executive and technical PDFs created successfully)
- Static report generation: verified (manifest with checksums)
- API routes: registered and accessible

### Sample reports

Generated at `/tmp/static_reports/`:
- `ts-001-executive.pdf` (35,090 bytes)
- `ts-001-technical.pdf` (39,772 bytes)
- `manifest.json` with SHA-256 checksums

### Reproduction commands

```bash
# Generate static reports
.venv/bin/python -c "
from reports.static import generate_static_reports
result = generate_static_reports('storage', 'public/reports', 'run-id', 'model-name')
print(result)
"

# Generate executive summary PDF
.venv/bin/python -c "
from reports.pdf import make_executive_summary
make_executive_summary({'run_id': 'test', 'model': 'qwen2.5:3b', 'findings': ['test']}, 'output.pdf')
"

# Verify checksums
.venv/bin/python -c "
from reports.integrity import sha256_file
print(sha256_file('output.pdf'))
"
```

---

## 9. Files created

| File | Description |
|---|---|
| `reports/__init__.py` | Package init |
| `reports/pdf.py` | PDF report generation |
| `reports/integrity.py` | Evidence integrity utilities |
| `reports/static.py` | Static report generation |
| `PHASE_18_REPORT.md` | This report |

### Files modified

| File | Change |
|---|---|
| `api/reports.py` | Added executive and technical PDF formats |
| `web/src/pages/Reports.tsx` | Added PDF download buttons |

---

## 10. Constraints honored

- Free local tools only (fpdf2, no paid APIs)
- No fabricated measurements
- No GitHub push
- No official certification claims
- Responsible AI disclaimers included
- CSV formula injection prevention
- Filename and content sanitization
- Checksums do not authenticate authorship (explicitly documented)
- Measured records preserved
