# NyayaLens UI transformation report

This phase changed only the frontend. The backend, API contracts, frozen datasets and archived evidence were not modified by it. Nothing was committed, pushed or deployed.

Ollama is not installed on this machine, so no real model inference was run. Figures shown in the interface come from the archived pilot replay (`qwen2.5:3b`) or from a scripted test server used by the browser tests.

## Implemented

### Identity and design system

- New warm, earthy palette, type scale, spacing and surface tokens in `web/src/styles/tokens.css`.
- Workspace theme in `web/src/styles/studio.css` and landing theme in `web/src/styles/landing.css`.
- Serif display headings, sans body text and IBM Plex Mono for evidence. The font is bundled through `@fontsource/ibm-plex-mono`, so no font CDN is needed.
- Contour-line background (`web/public/contours.svg`).
- The older override block in `refinements.css` was removed instead of being layered over.

### Interaction

- **Landing page** at `/`: lens hero (pointer and arrow keys), scroll-driven story and capability sections. Its figures are read from the archived pilot data.
- **Evidence Lens** on prompt and response comparisons. It highlights changed text and explains that it is a text difference, not a causal explanation.
- **Custom cursor**, disabled on touch devices, with reduced motion and on machines with fewer than four cores.
- Route transitions, section reveals, a sliding sidebar indicator, copy notifications and a confirmation step before cancelling an audit.
- Presentation mode with chapter dots and a progress bar.

### Screens

All routes use the new system:

| Area | Screens |
| --- | --- |
| Entry | Landing, Not found |
| Workspace | Overview, New Audit, Live Monitor, Audit History |
| Investigate | Twin Explorer, Investigation, Failure Explorer, Failure Discovery, Failure Minimizer, Fairness, Language and Reliability Labs |
| Improve | Repair Lab, Mitigation Lab, Model Arena, Test Studio |
| Evidence | Expanded Benchmark, Reports, Methodology, Settings |

How much each screen changed varies. The landing page is new. Comparisons, navigation, the performance chart and presentation mode were reworked. Overview keeps its layout with an editorial restyle. Model Arena, Reports and most charts and heatmaps were restyled, not rebuilt.

### Functional fixes made along the way

- Live Monitor Pause, Resume and Cancel now work through the existing API.
- Test Studio now calls the configured API endpoint.
- A disabled "Start audit" button that could never work was replaced with an explanation and a link to recorded audits.
- The original-versus-masked chart is now a dot plot with Wilson interval whiskers.
- Pages that cannot reach the API say "Local API unavailable" instead of "Failed to fetch".
- Fixed a 85 px horizontal overflow on Benchmark at 390 px, lost heatmap tints, unreadable selected rows in Repair Lab and a hero lens that hid its caption.

## Screenshots

Saved in `artifacts/ui/` (ignored by Git, so they stay on this machine):

- `<screen>-1440.png` and `<screen>-390.png`: full-page captures of every screen.
- `fold/<screen>-1366.png`: first view at 1366×768 for Landing, Investigation, Repair Lab and presentation mode.

Useful starting points: `fold/landing-1366.png`, `fold/investigation-1366.png`, `discovery-1440.png`, `repair-1440.png`.

## Verification

| Check | Result |
| --- | --- |
| TypeScript (`tsc --noEmit`) | Clean |
| ESLint | 24 errors, all existing `no-explicit-any` |
| Unit tests (Vitest) | 72 of 72 passed (8 files) |
| Production and render-mode builds | Passed |
| Browser tests (discovery and minimizer suites, headless Edge) | 6 of 6 passed |
| Automated accessibility (axe, WCAG 2.1 AA) | No violations on 21 routes |
| Layout at nine viewport sizes | 216 route checks with no overflow, clipped buttons or console errors. Run before the last small fixes |
| Final screenshot pass | No overflow, clipped buttons or console errors |
| Zoom 200% equivalent | No horizontal overflow on the four screens checked |
| Landing scroll frame time | Median 16.7 ms, p95 16.8 ms in headless Edge |

**Not run:** `web/tests/workspace.spec.ts` and `web/tests/server.py`. They need a database seeded from `runs/` archives that are not in this checkout.

## Remaining limitations

- No test with a real local model.
- Frame timing was not measured on the target i5-1334U laptop.
- No manual screen-reader testing. Passing axe is not full WCAG certification.
- Some page subtitles still mention internal phase numbers (12, 13, 14).
- New Audit is still preview-only, as before.
- Notifications cover only copy and Live Monitor actions.
- One unit test once exceeded its 5 s timeout while the machine was busy; it passed on later runs.

## Launch

Run these from the repository root (`nyayalens-ghci-git`). Back up an existing database first: starting the API upgrades its schema to version 5.

Backend:

```powershell
$env:NYAYA_WORKER = '1'
.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Frontend, in a second terminal (Node 20 or later):

```powershell
cd web
npm ci
npm run dev
```

If your configured npm registry is unreachable, use `npm ci --registry https://registry.npmjs.org`.

| Page | Address |
| --- | --- |
| Landing | http://127.0.0.1:5173/ |
| Dashboard | http://127.0.0.1:5173/dashboard |
| Archived replay (no backend needed) | http://127.0.0.1:5173/dashboard?source=replay |
| Presentation mode | http://127.0.0.1:5173/dashboard?present=1 |

The system Node on this machine is version 14, which is too old for the frontend.
