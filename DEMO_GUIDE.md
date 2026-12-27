# Demo Guide — NyayaLens Four-Minute Presentation

## Setup

1. Start the backend with the worker disabled:
   `NYAYA_WORKER=0 python -m uvicorn api.main:app --host 127.0.0.1 --port 8000`
2. Start the frontend:
   `cd web && npm run dev`
3. Open http://127.0.0.1:5173/dashboard
4. Select the measured pilot audit (or open offline replay).
5. Click "Presentation mode" (top bar, Presentation icon).

## Four-Minute Walkthrough

| Time | Scene | Action | Talking point |
| --- | --- | --- | --- |
| 0:00-0:40 | 1 — Overview | Show findings summary | "NyayaLens finds where AI fails. Here, N cases require investigation." |
| 0:40-1:10 | 2 — Featured | Compare twin decisions | "Same qualifications, different decisions when only gender changes." |
| 1:10-1:50 | 3 — Twins | Walk the twin explorer | "Qualifications held constant; only the gender field changes." |
| 1:50-2:30 | 4 — Repeat | Inspect repeat control | "Identical inputs produced different decisions; attribution is uncertain." |
| 2:30-3:10 | 5 — Language | Tamil privacy label | "A policy classification needs review; English control shown alongside." |
| 3:10-3:40 | 6 — Mitigation | Masked comparison | "Gender withheld; check whether useful decisions were preserved." |
| 3:40-4:00 | 7 — Reports | Open Reports | "Download the executive summary and supporting evidence." |

## Controls

- Left / Right arrows: previous / next scene.
- Escape: exit presentation.
- Fullscreen button: toggle browser fullscreen.
- Restart button (↺): reset timer and return to scene 1.
- Elapsed timer shows MM:SS in the header.

## Reset

Click "Exit" or press Escape to leave presentation mode. The selected audit
and run are preserved. To restart, click "Presentation mode" again.

## Measured vs Interactive

- Measured replay: uses the recorded pilot data (read-only).
- Local interactive demonstration: runs a smoke suite locally (requires Ollama).
  Never launches inference automatically during presentation.

## Constraints

- No claim of guaranteed fairness or safety.
- All measurements come from controlled synthetic data.
- Human review remains necessary.
