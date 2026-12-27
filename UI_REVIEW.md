# UI Review — NyayaLens Phase 19

## Method

Static review of routes, components, styles and tests. Browser automation used
to capture before/after screenshots of the dashboard in the no-audit state.

## Routes Audited

| Route | Status | Notes |
| --- | --- | --- |
| /dashboard | OK | Findings summary, six KPIs with denominators, featured investigation. |
| /monitor, /monitor/:runId | OK | Persisted counts, timing, stage, checkpoint, event timeline. |
| /history | OK | Search, filter, sort, page. |
| /twins, /twins/:runId/:caseId | OK | Twin comparison, prompt diff, JSON, timeline, mitigation, stats. |
| /investigation/:runId/:caseId | OK | Seven steps with rail, prev/next, exit. |
| /failures | OK | Overlapping flags, drawer evidence, investigate link. |
| /fairness | OK | Decision matrix, Wilson intervals, Holm adjustment, bootstrap. |
| /languages | OK | Policy classification with English control. |
| /reliability | OK | Repeat instability, reference, factual, abstention. |
| /mitigation | OK | Original/masked/compare views. |
| /comparison | OK | Insufficient-data state when only one model. |
| /reports | OK | Preview and download supported reports. |
| /benchmark | OK | Benchmark view. |
| /test-studio | OK | Test studio. |
| /methodology | OK | Five-request design, formulas, limits. |
| /settings | OK | Local services, digests, preferences. |
| /audits/new | OK | Model/suite selection, review without submit. |
| 404 | OK | Recovery link to dashboard. |

## Accessibility Findings

- Text contrast: body text uses --text (#182f2b) on --bg (#f5f3eb); passes
  WCAG AA for normal text.
- Focus indicators: 3px solid outline with 3px offset on :focus-visible.
- Keyboard operation: all interactive elements reachable; dialogs support
  Escape and restore focus.
- Accessible chart alternatives: charts expose numerical values via focusable
  elements.
- Screen-reader labels: icon-only buttons have aria-label.
- Reduced motion: MotionConfig and CSS media query honour the preference.
- Zoom at 200%: layout uses relative units; not fully verified in browser.
- Indian language glyph rendering: Noto Sans fonts ship locally for Tamil,
  Telugu, Kannada, Malayalam, Devanagari.
- Error message accessibility: errors use role="status" where applicable.
- Colour-independent status: icons (CheckCircle2, AlertTriangle, ScanSearch)
  supplement colour.

## Limitations

- Complete WCAG 2.2 AA certification is not claimed. Assistive-technology
  testing beyond keyboard navigation was not performed.
- 200% zoom behaviour was not verified with browser automation in this pass.
- Lint has 24 pre-existing no-explicit-any errors in TestStudio.tsx and
  Workspace.tsx; these are not regressions from Phase 19.

## Dead Buttons / Broken Navigation

None found in this review. All primary actions have handlers and navigate to
valid routes.

## Empty States

- "No audit selected" with links to browse history and open offline replay.
- "Evidence unavailable" with retry and offline replay options.
- "No matching applicant" with reset search.
- "No failures recorded" with request counts.

## Error Messages

- API failures show the error message plus guidance ("Check the local API or
  explicitly open a saved source.").
- Offline sources show "The saved pilot could not be loaded."

## Terminology

Consistent use of "audit", "run", "case", "finding", "flag", "metric".
Synthetic/controlled data is labelled "Exploratory sample" throughout.
No claim of guaranteed fairness or safety.
