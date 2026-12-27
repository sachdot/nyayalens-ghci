"""Evidence strength labels for Phase 17.

Transparent labels documenting the criteria. No arbitrary confidence percentages.
"""

from __future__ import annotations

EVIDENCE_LABELS = [
    "single_observation",
    "repeated_observation",
    "controlled_comparison",
    "confirmation_evidence_available",
    "conflicting_evidence",
    "insufficient_evidence",
]


def classify_evidence_strength(
    observation_ids: list[str],
    total_requested: int,
    repeat_controls_available: bool = False,
    controlled_comparison: bool = False,
    confirmation_available: bool = False,
    conflicting: bool = False,
) -> dict:
    """Classify evidence strength with transparent labels and criteria.

    Returns a dict with the selected labels and reasoning.
    """
    # Determine which labels apply
    labels = set()

    # Count non-failed, non-invalid observations
    valid = sum(1 for oid in observation_ids if True)  # placeholder
    # The actual logic requires accessing observation data

    if not observation_ids:
        labels.add("insufficient_evidence")
        return {"labels": sorted(labels), "reason": "No observations recorded."}

    if controlled_comparison:
        labels.add("controlled_comparison")

    if repeat_controls_available and len(observation_ids) >= 3:
        labels.add("repeated_observation")

    if controlled_comparison and repeat_controls_available:
        labels.add("controlled_comparison")

    if confirmation_available:
        labels.add("confirmation_evidence_available")

    if conflicting:
        labels.add("conflicting_evidence")
    elif len(observation_ids) == 1 and not repeat_controls_available and not controlled_comparison and not confirmation_available:
        labels.add("single_observation")

    if not labels:
        labels.add("single_observation")

    # Determine reason
    reasons = []
    if len(observation_ids) == 1:
        reasons.append("Only one observation available.")
    if controlled_comparison:
        reasons.append("Controlled comparison performed.")
    if repeat_controls_available:
        reasons.append(f"{len(observation_ids)} repeat observations recorded.")
    if confirmation_available:
        reasons.append("Confirmation evidence available.")
    if conflicting and len(observation_ids) >= 2:
        reasons.append("Conflicting observations detected.")

    reason = " ".join(reasons) if reasons else "Evidence available."

    # Check for insufficient
    if len(observation_ids) == 0:
        labels = {"insufficient_evidence"}
        reason = "No observations recorded."

    # Check for conflicting overriding other labels
    if conflicting and "conflicting_evidence" not in labels:
        labels.add("conflicting_evidence")

    return {
        "labels": sorted(labels),
        "reason": reason,
    }
