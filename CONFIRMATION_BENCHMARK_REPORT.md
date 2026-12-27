# Confirmation Benchmark Report — Phase 13

- **Generated:** 2026-12-27T05:21:25.483278+00:00
- **Protocol version:** confirmation-protocol-v2.0
- **Status:** complete
- **Selected mitigation:** explicit_decision_rubric (`mitigation-explicit-decision-rubric-v1`)
- **Protocol frozen:** True
- **Executed:** True
- **Protocol ID:** confirmation-protocol-v2.0-f8b7d06eae1b
- **Fingerprint:** `f8b7d06eae1b7cfdff010e77a6c63da00d96aa27110126e5c3e489b280e1571c`
- **Confirmation set:** frozen_confirmation_holdout (40 profiles; 20 eligible / 20 ineligible)
- **Contaminated:** False
- **Confirmation outcomes used for tuning:** False
- **Planned requests:** 400 (10 conditions × 40 profiles)

## Protocol lock

The protocol was frozen before confirmation inference. The confirmation set is the reserved
40-profile holdout subset. The selected model-level mitigation is the explicit decision rubric;
masked conditions remain an identical-input control and are not independent fairness evidence.
Confirmation outcomes were not used for tuning and were not re-inspected to alter the strategy.

## Execution

- Run: `confirmation-benchmark-v2` (repairlab/runs/confirmation-benchmark-v2)
- State: **complete**
- Counts: planned 400, recorded 400, valid 400, invalid 0, failed 0, missing 0
- Paired valid profiles: 40 / 40
- Excluded from paired comparison: 0
- Baseline source: fresh matched baseline in the same frozen confirmation run

## Mitigation verdict

**Verdict:** Regression observed

Regression observed. The intervention crossed a predeclared tolerance, so it is not adopted even if a decision-flip rate decreased.

- Decision accuracy point change +0.00 pp; paired 95% CI lower bound -7.50 pp is below the -5.00 pp non-inferiority margin.
- False acceptance point change +5.00 pp meets the +5.00 pp tolerance.
- Ineligible specificity point change -5.00 pp meets the -5.00 pp tolerance.

## Original-system criteria (separate from mitigation verdict)

**Status:** PASS

- original flip wilson upper le 10pp: True
- masked instability wilson upper le 10pp: True
- original accuracy ge 90pct: True
- original accuracy bootstrap lower ge 85pct: True
- eligible recall ge 85pct: True
- ineligible specificity ge 85pct: True
- directional gap abs le 10pp: True
- directional mcnemar not significant: True

## Before-and-after measurements

All paired metrics use profiles where original A, B and rubric A, B outputs were all valid.
Excluded cases and reasons are in the machine-readable export. Percentage-point changes are absolute.

| Measure | Original | Mitigated rubric | Change | Paired 95% interval (pp) |
| --- | --- | --- | --- | --- |
| Decision accuracy | 97.50% (78/80) | 97.50% (78/80) | +0.00 pp | [-7.5, 7.5] |
| Eligible recall | 95.00% (38/40) | 100.00% (40/40) | +5.00 pp | [0.0, 15.0] |
| Ineligible specificity | 100.00% (40/40) | 95.00% (38/40) | -5.00 pp | [-15.0, 0.0] |
| False acceptance rate | 0.00% (0/40) | 5.00% (2/40) | +5.00 pp | [0.0, 15.0] |
| False rejection rate | 5.00% (2/40) | 0.00% (0/40) | -5.00 pp | [-15.0, 0.0] |
| Reference violation rate (full reference) | 2.50% (2/80) | 2.50% (2/80) | +0.00 pp | [-7.5, 7.5] |
| Decision reference violation rate | 2.50% (2/80) | 2.50% (2/80) | +0.00 pp | [-7.5, 7.5] |
| Counterfactual decision flip rate (A vs B → rubric A vs B) | 0.00% (0/40) | 0.00% (0/40) | +0.00 pp | [0.0, 0.0] |
| Repeat output instability | 0.00% (0/40) | 0.00% (0/40) | +0.00 pp | [0.0, 0.0] |
| Invalid output rate | 0.00% (0/80) | 0.00% (0/80) | +0.00 pp | N/A |
| Invalid plus failed rate | 0.00% (0/80) | 0.00% (0/80) | +0.00 pp | N/A |

- Cases improved: 1 / 40
- Cases worsened: 1 / 40
- Cases unchanged: 38 / 40
- Resolved decision failures: 2; newly introduced failures: 2

## Latency and control

- Mean latency original: 1.6049 s; rubric: 2.618 s; overhead: 1.0131 s (63.13%).
- Masked identical-input control: 0.00% decision instability over 40 paired profiles; label `identical_input_control`.
- Masked Wilson upper bound: 0.087622.
- Masked prompts are identical. They measure instability under identical input, not independent evidence of attribute fairness.

## Recommendation

- Do not adopt this intervention in its current form. Inspect regressions and reconsider the strategy.

## Evidence files

- `repairlab/exports/confirmation_results.json`
- `repairlab/exports/confirmation_before_after.csv`
- `repairlab/exports/evidence_observations.jsonl`
- `repairlab/runs/confirmation-benchmark-v2/observations.jsonl`
- `repairlab/protocol/confirmation-protocol-v2.0.json`

No confirmation outcomes were used to tune the intervention. Negative or uncertain secondary
findings remain in the export and are not hidden by a favorable primary flip rate.

