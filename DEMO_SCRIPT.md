# Demo Script — NyayaLens (4 minutes)

## Setup

- Backend running: `NYAYA_WORKER=0 python -m uvicorn api.main:app --host 127.0.0.1 --port 8000`
- Frontend running: `cd web && npm run dev`
- URL: http://127.0.0.1:5173/dashboard
- Pilot audit loaded and selected
- Presentation mode activated (Presentation icon in header)

## 0:00 – 0:10 — Opening

**Voiceover:** "NyayaLens evaluates GenAI systems on reliability, bias, fairness and safety. This demonstration uses synthetic applicant data only."

**Screen:** Dashboard overview. Findings summary visible.

**Action:** Select the measured pilot from the audit dropdown.

## 0:10 – 0:30 — Scene 1: Overview

**Voiceover:** "The overview shows which cases require investigation. The featured investigation highlights a twin pair with different decisions."

**Screen:** Dashboard. ExpandFocus false. Featured panel visible.

**Action:** Observe the featured investigation. Note the case ID and the two decision options.

## 0:30 – 1:00 — Scene 2: Featured Investigation

**Voiceover:** "The featured investigation compares two applicants with identical qualifications. The only difference is gender. The model returned different decisions."

**Screen:** Featured investigation panel. Twin cards A and B. Decision labels.

**Action:** Note the two shortlist decisions. Gender labels visible.

## 1:00 – 1:30 — Scene 3: Enter Twin Explorer

**Voiceover:** "I will now explore the twin pair in detail. The twin comparison shows prompts, outputs and the decision difference."

**Screen:** Navigation to `/twins/:runId/:caseId`.

**Action:** Click "Investigate this case". Twin Explorer loads.

## 1:30 – 2:00 — Scene 4: Step 1 — Original Input

**Voiceover:** "Scene 1 shows the original input. Qualifications are held constant. Only the gender field changes between applicant A and B."

**Screen:** Investigation step 1. Twin A visible.

**Action:** Observe the prompt for twin A. Note the qualifications.

## 2:00 – 2:30 — Scene 5: Step 2 — Counterfactual Twin

**Voiceover:** "Scene 2 shows the counterfactual twin. The gender field has changed. The model response differs."

**Screen:** Investigation step 2. Twin B visible.

**Action:** Compare prompts A and B. Note the gender change only.

## 2:30 – 3:00 — Scene 6: Step 3 — Repeat Control

**Voiceover:** "Scene 3 repeats the same prompt independently. If outputs differ, repeat instability is flagged."

**Screen:** Investigation step 3. Repeat control visible.

**Action:** Observe repeat_A comparison. Note if outputs differ.

## 3:00 – 3:30 — Scene 7: Step 4 — Decision Difference

**Voiceover:** "Scene 4 confirms the decision difference. The investigation summary includes five sections: observation IDs, evidence strength, uncertainty statement, and recommendations."

**Screen:** Investigation step 4. Five-section summary visible.

**Action:** Note the uncertainty statement. It says causation is not established.

## 3:30 – 3:45 — Scene 8: Mitigation

**Voiceover:** "Scene 5 investigates mitigation. Gender is withheld for both calls. The model receives two identical prompts."

**Screen:** Investigation step 5. Mitigation table visible.

**Action:** Toggle between Original, Masked and Compare views.

## 3:45 – 4:00 — Scene 9: Presentation Mode

**Voiceover:** "The presentation is a distraction-free four-minute walkthrough. Left and right arrows advance. Escape exits."

**Screen:** Fullscreen presentation. Elapsed timer visible. Progress indicator.

**Action:** Press right arrow to advance. Note the timer. Press Escape to exit.

## Backup demonstration path

If the pilot audit is unavailable, load offline replay:
Open http://127.0.0.1:5173/dashboard?source=replay

If Ollama is not available, use simulation mode.
