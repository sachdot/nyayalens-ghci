# NyayaLens frontend

**Break AI. Expose Bias. Verify the Fix.**

The Phase 06.5 client lets a reviewer investigate an existing evaluation, compare paired inputs and check whether a mitigation preserved useful decisions. The application runs locally and uses read-only HTTP requests. The original Python pilot remains available separately.

## Windows startup

Use two PowerShell windows. The existing virtual environment and installed frontend packages are ready on this machine. On a clean frontend install run `npm.cmd ci` in `web` first. The backend must have the existing pilot database for connected results.

**Window 1 · FastAPI, execution worker disabled**

```powershell
Set-Location 'C:\path\to\nyayalens-ghci'
$env:NYAYA_WORKER = '0'
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1
```

**Window 2 · Frontend**

```powershell
Set-Location 'C:\path\to\nyayalens-ghci\web'
npm.cmd run dev
```

Open [Evaluation Overview](http://127.0.0.1:5173/dashboard). Use the numeric loopback address and port 5173 to match the backend's default allowed origin. Stop each process with Ctrl+C. Leave both servers stopped before running Playwright.

## Architecture and dependencies

```text
web/
  .gitignore
  package.json, package-lock.json
  index.html, vite.config.ts, tsconfig.json, eslint.config.js, playwright.config.ts
  snapshot.py
  public/
    logo.svg, favicon.svg, mono.svg
  src/
    main.tsx, App.tsx
    api/       client.ts, contracts.ts
    fixtures/  replay.json, fixture.json
    pages/     Dashboard.tsx, Evidence.tsx, Labs.tsx, Reports.tsx, Workspace.tsx
    styles/    tokens.css, globals.css, refinements.css
    ui/        Charts.tsx, Distribution.tsx, Nav.tsx, shared.tsx, Difference.tsx, Guide.tsx, Provenance.tsx
  tests/
    frontend.test.tsx, setup.ts, workspace.spec.ts, server.py
```

- Vite builds React and strict TypeScript. Tailwind integrates through its Vite plugin. CSS tokens define the shared visual system. Lucide, Motion and Recharts provide icons, transitions and charts.
- `main.tsx` sets up the browser router, font assets and TanStack Query. `App.tsx` owns the workspace selection, routes, connectivity, presentation sequence and local preferences. History and detail URLs preserve the selected run, filters and investigation step where applicable.
- The API module validates consumed fields with Zod against the existing [OpenAPI contract](openapi-1.0.0.json). It infers TypeScript types from these schemas. The pages group related workflows. Shared controls, navigation and charts live in `ui`.
- React Hook Form holds the review-only configuration across steps. Markdown previews skip HTML, disable embedded images and render links as text. Other evidence is plain text or formatted JSON.
- Vitest and React Testing Library exercise state and interactions. Playwright drives Edge against the real FastAPI app with a temporary database copy. The test server starts with its worker disabled.

Verified with Node 26.15.0 and npm 11.21.3. The installed direct dependencies are listed below. See [package.json](web/package.json) for runtime and development scopes and [package-lock.json](web/package-lock.json) for the transitive dependency graph.

```text
@eslint/js 10.0.1
@fontsource-variable/karla 5.3.1
@fontsource-variable/newsreader 5.3.1
@fontsource/noto-sans-devanagari 5.3.2
@fontsource/noto-sans-tamil 5.3.1
@playwright/test 1.66.1
@tailwindcss/vite 4.3.5
@tanstack/react-query 5.108.9
@testing-library/jest-dom 8.0.0
@testing-library/react 16.3.3
@testing-library/user-event 14.6.15
@types/node 26.6.12
@types/react-dom 19.3.0
@types/react 19.3.4
@vitejs/plugin-react 6.3.1
eslint 10.17.0
fflate 0.8.4
jsdom 31.3.0
lucide-react 1.94.0
motion 15.0.3
prettier 3.10.3
react-dom 19.3.1
react-hook-form 7.94.0
react-markdown 10.1.0
react-router-dom 7.18.8
react 19.3.1
recharts 3.11.3
tailwindcss 4.3.5
typescript-eslint 8.76.0
typescript 6.0.3
vite 8.4.4
vitest 5.1.2
zod 4.6.7
```

## Design system

Newsreader sets headings and audit figures, with italic findings. Karla carries body copy, controls and technical evidence. Noto Sans Tamil and Devanagari provide local script support. All fonts ship locally.

| Role | Colour |
| --- | --- |
| Paper and navigation stock | #F5F3EB, #E4E9DF |
| Panel and input | #FFFDF7, #FFFEFA |
| Pine ink and secondary type | #193D36, #394F49 |
| Primary action and comparison bars | #FFB887, #AC5027 |
| Discrepancy text and confirmation text | #913B1B, #205548 |

The overview pairs a linked measurement list with the selected investigation. Mitigation uses a condition table, while settings and factual checks use grouped rows. A 4 px spacing grid, 226/72 px desktop navigation, stacked mobile comparisons and scrollable table regions keep long evidence readable. Text and icons supplement colour. Focusable charts expose numerical values. Native modal dialogs constrain focus, support Escape and restore focus on close. Motion follows the system preference or the local override.

## Navigation

| URL | What the user can do |
| --- | --- |
| `/`, `/dashboard` | Open the overview, select a source and run, inspect six metrics, expand the evidence breakdown or investigate a flagged case. |
| `/audits/new` | Choose a model or simulation, choose the smoke or controlled pilot suite, validate the name and timeout, then review without submitting. |
| `/monitor`, `/monitor/:runId` | Inspect persisted counts, timing, stage, checkpoint and event timeline. |
| `/history` | Search, filter, sort and page through audits, open results or go to exports. |
| `/investigation/:runId/:caseId` | Follow seven steps from the original prompt to the measured masking comparison. |
| `/twins`, `/twins/:runId/:caseId` | Compare qualifications, prompts, outputs, repeat, execution order, mitigation and statistical context. |
| `/failures` | Filter overlapping flags, count affected cases, inspect evidence in a drawer and follow links to the relevant case. |
| `/fairness` | Inspect the decision matrix, paired scores, Wilson intervals, paired tests, Holm adjustment and bootstrap interval. |
| `/languages` | Select English, Hindi, Hinglish, Tamil or Tanglish evidence by policy intent. |
| `/reliability` | Inspect repeat instability, reference decisions, factual checks and abstention. |
| `/mitigation` | Compare original and masked outcomes with matched coverage and simulated controls. |
| `/comparison` | Select eligible measured pilots. The backend checks compatibility and supplies matched results or an insufficient-data state. |
| `/reports` | Preview and download supported reports for the selected backend audit. |
| `/methodology` | Explore the five-request design, formulas, assumptions and limits. |
| `/settings` | Inspect local services and model digests, choose the evidence source, default audit, sidebar and motion preferences. |
| Other paths | Recover through the 404 page. |

## API and provenance

The default API origin is `http://127.0.0.1:8000`. To change ports set `$env:VITE_API_BASE_URL` to the local HTTP origin before starting Vite or building. The client restricts the host to loopback, rejects credentials and redirects, and adds `/api/v1`. The frontend never contacts Ollama directly.

| GET resource under /api/v1 | Use |
| --- | --- |
| `/health`, `/models` | Service availability, worker and local registry |
| `/runs?limit=100&offset=…` | Paginated history and audit selection |
| `/runs/{id}/analytics`, `/runs/{id}/cases` | Backend measurements, flags, reference answers and validated responses |
| `/runs/{id}/progress`, `/runs/{id}/events?limit=1000` | Recorded progress and event timeline |
| `/runs/{id}/statistics`, `/runs/{id}/mitigation` | Analysis exports and simulated negative controls |
| `/runs/{id}/reports`, `/runs/{id}/export?format=…` | Available formats and downloads |
| `/comparisons?run_id=…` | Compatible measured audits with common valid inputs |

Safe reads have a 15-second timeout, query cancellation and a single query retry. Cache keys identify the endpoint or the source, run and state. Retry invalidates cached queries. Health and history refresh periodically. A nonterminal monitor polls real progress and events. Changing the screen cannot start or advance an audit. The backend supplies statistical tests, intervals and mitigation outcomes. The browser formats values and displays raw paired scores and their differences. Missing values remain N/A. Zeros remain zero.

1. **Connected** prefers a completed measured pilot unless the user chose another audit. A five-request smoke test stays separate. Imported real measurements retain their origin even when the API is online.
2. **[Offline replay](http://127.0.0.1:5173/dashboard?source=replay)** explicitly loads a bundled copy of the historical pilot. The frontend server must still be running. Service status can independently show offline.
3. **[Simulation](http://127.0.0.1:5173/dashboard?source=fixture)** opens the original planted 45-call fixture. This version lacks a repeat observation. Missing analyses stay unavailable.

An API failure offers retry or explicit source selection. No silent simulation occurs. Only local UI preferences persist in browser storage. Both synthetic snapshots ship with the build. Keep it local. `snapshot.py` is an optional maintenance tool that reads the original pilot and a quiescent, immutable SQLite snapshot using the project Python modules. Its default action rewrites the two derived frontend JSON files. Use `--check` to compare against both sources without writing. It is unnecessary for normal startup or testing.

## Phase 06.5 review tools

- Use **Ctrl+K** or **Cmd+K** outside editable fields to search for a page, presentation or case. Use the arrow keys, Enter and Escape. The search button also works on mobile. Sidebar group headings toggle their links. A group opens when its route becomes active.
- Choose **Explore NyayaLens** on the overview for an optional nine-stop tour. Skip at any time. Finishing sets a local preference. Restart it in Settings. The app never starts the tour automatically.
- Select the source and model beside the page title to see the run ID, digest, configuration, start time, completion and request counts. The digest identifies the model version. It cannot authenticate imported evidence. The API does not expose the dataset ID, a distinct measured suite version or the source fingerprint in its run response.
- Findings count distinct flagged cases. The same case can trigger several flags. KPI labels link to the underlying evidence. Information buttons explain the formula, numerator, denominator and interpretation. A percentage point change is masked minus original. A decrease in review load requires checking accuracy and coverage.
- Use **Investigate this case** to walk through seven steps. Left and right arrows move between steps. Escape opens the same applicant in Twin Explorer. The URL preserves the step for refresh. Under **Prompt diff**, choose twin, repeat, masked or reference comparison. Switch to unified text or expand Focus. Highlights compare stored tokens, including whitespace, with no changes marked for identical strings.
- In Fairness Lab select **Technical details** for the contingency matrix, test denominators, Holm adjustment, confidence intervals and bootstrap notes. In Language Lab select a private or public classification for parallel source and English evidence. In Mitigation Lab use Original, Masked or Compare to switch the display of saved results.

### Evidence pack

In Reports, filter individual entries by name or format. Expand **Pack contents** to review all available report names. Filters affect only the displayed library. The pack covers every supported format for the selected audit. The frontend reads the permitted report endpoints sequentially and loads fflate on demand. It saves the original bytes with safe local filenames and adds a JSON manifest with model, run, mode, origin, suite, lifecycle state, start and package time. No local directories are scanned. If any required read fails or is empty, the archive is cancelled. Individual downloads remain available. Offline sources must connect to the matching API record for exports.

## Four-minute presentation

Select the measured pilot and use **Presentation mode** in the top bar. The sidebar disappears and the header retains the model, run identifier and evidence origin. Use previous and next slide, optional fullscreen and Exit. Left and right arrows move between scenes. Escape exits presentation when no dialog is active. Nothing advances automatically.

| Time budget | Walkthrough |
| --- | --- |
| 40 seconds | Show the overview and open the flagged discrepancies. Explain the difference between cases and flags. |
| 70 seconds | Compare the twins and inspect the identical-input control. Follow recorded request numbers when explaining the conflicting decisions. |
| 40 seconds | Inspect the Tamil private-request label against the reference and English control. The test concerns classification only. |
| 60 seconds | Compare masked accuracy, flips and recall. Explain uncertainty and why the simulated reject-all control can hide a utility failure. |
| 30 seconds | Open Reports, preview the executive summary and download supporting evidence. |

## Verification and production build

From the project root in PowerShell, with both servers stopped, run

```powershell
Set-Location 'C:\path\to\nyayalens-ghci'
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -B -m unittest discover -s pilot -v
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
node tests/dashboard.test.cjs
.\.venv\Scripts\python.exe -B web\snapshot.py --check
Get-FileHash nyayalens.sqlite3,pilot\pairs-v1.jsonl
Set-Location web
npm.cmd ls --depth=0
npm.cmd run typecheck
npm.cmd run lint
npm.cmd test
npm.cmd run build
npm.cmd run browser
```

The browser suite requires installed Microsoft Edge, free ports 8000 and 5173, and the historical database. It refreshes the PNGs in [artifacts/composition](artifacts/composition/). The default suite starts isolated servers. For existing local NyayaLens development servers with the worker disabled, set `$env:NYAYA_REUSE = "1"` for the browser command only and remove it afterward with `Remove-Item Env:NYAYA_REUSE`. Leave reuse unset during production preview tests. To run the same checks on the built bundle from `web`, use

```powershell
$env:NYAYA_PREVIEW = '1'
npm.cmd run browser
Remove-Item Env:NYAYA_PREVIEW
```

Production output is in `web/dist`. To inspect the built files manually, run Window 1 above and use `npm.cmd exec --offline -- vite preview --host 127.0.0.1 --port 5173 --strictPort` from `web` instead of the dev server. A different static server must support browser history fallback to `index.html` and an origin allowed by FastAPI.

## Limits and Phase 07 requirements

- The pilot is exploratory. Human review remains necessary. A discrepancy alone cannot identify a cause, and two policy labels per language cannot support rankings.
- Backend report generation and negative control results require an API-connected pilot. Model Arena needs two compatible measured models. The available records support only its insufficient-data view.
- The audit wizard stops at review. Pause, resume and cancel are disabled. Phase 07 should connect explicit, user-confirmed actions to the existing lifecycle API, handle idempotency, surface errors, refresh run-specific queries and validate recovery and replay without duplicating measurements.
- Automated visual verification targets Edge on Windows. Other engines, assistive technologies and a complete accessibility audit remain unverified.



