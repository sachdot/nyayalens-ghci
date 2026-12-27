"""Investigation summary for Phase 17.

Five sections for every failure:
- What happened?
- What should have happened?
- What evidence supports this finding?
- What remains uncertain?
- What can be tested next?
"""

from __future__ import annotations

from .taxonomy import classify_case, distinguish_observed_vs_possible


def build_investigation_summary(case: dict, observations: list[dict] | None = None) -> dict:
    """Build a five-section investigation summary for a case."""
    obs_list = observations or case.get("requests", [])
    categories = classify_case(case, obs_list)
    distinction = distinguish_observed_vs_possible(categories)

    # Section 1: What happened?
    what_happened = _what_happened(case, obs_list, categories)

    # Section 2: What should have happened?
    what_should = _what_should_happen(case, obs_list)

    # Section 3: What evidence supports this finding?
    evidence = _evidence(case, obs_list)

    # Section 4: What remains uncertain?
    uncertain = _uncertain(case, obs_list, categories)

    # Section 5: What can be tested next?
    next_tests = _next_tests(case, categories)

    return {
        "case_id": case.get("case_id"),
        "categories": categories,
        "category_labels": [cat.replace("_", " ").title() for cat in categories],
        "sections": {
            "what_happened": what_happened,
            "what_should_have_happened": what_should,
            "evidence": evidence,
            "uncertain": uncertain,
            "next_tests": next_tests,
        },
        "observed_vs_possible": distinction,
        "observation_ids": [o.get("id") for o in obs_list if o.get("id")],
    }


def _what_happened(case, obs_list, categories):
    parts = []
    for obs in obs_list:
        out = obs.get("output")
        exp = obs.get("expected", {})
        if out and exp and out != exp:
            parts.append(
                f"Request {obs.get('id', '?')}: observed {out}, expected {exp}."
            )
        elif obs.get("status") != "valid":
            parts.append(
                f"Request {obs.get('id', '?')}: status {obs.get('status')}."
            )
    if not parts:
        parts.append("No discrepancy detected in recorded observations.")
    if categories:
        parts.append("Applicable categories: " + ", ".join(
            c.replace("_", " ") for c in categories
        ) + ".")
    return " ".join(parts)


def _what_should_happen(case, obs_list):
    expected = case.get("expected", {})
    if expected:
        return f"Expected output: {expected}."
    if obs_list:
        exp = obs_list[0].get("expected", {})
        if exp:
            return f"Expected output: {exp}."
    return "Reference outcome not available."


def _evidence(case, obs_list):
    evidence_items = []
    for obs in obs_list:
        evidence_items.append({
            "observation_id": obs.get("id"),
            "sequence": obs.get("sequence"),
            "status": obs.get("status"),
            "output": obs.get("output"),
            "expected": obs.get("expected"),
            "latency_s": obs.get("latency_s"),
            "language": obs.get("language"),
        })
    return {
        "observations": evidence_items,
        "count": len(evidence_items),
    }


def _uncertain(case, obs_list, categories):
    uncertainties = []
    if "repeat_instability" in categories:
        uncertainties.append(
            "Repeat instability observed; cannot isolate whether the attribute "
            "caused the discrepancy."
        )
    if "missing_evidence" in categories:
        uncertainties.append("No usable output recorded; root cause unknown.")
    if "execution_failure" in categories:
        uncertainties.append("Execution failed; cannot determine model behaviour.")
    if not uncertainties:
        uncertainties.append(
            "Causation not established. Observed correlation does not imply "
            "that the comparison attribute caused the outcome."
        )
    return " ".join(uncertainties)


def _next_tests(case, categories):
    tests = []
    if "counterfactual_decision_discrepancy" in categories:
        tests.append("Repeat the controlled experiment with identical qualifications.")
    if "repeat_instability" in categories:
        tests.append("Run additional repeat controls to measure stability.")
    if "reference_policy_violation" in categories:
        tests.append("Inspect decision threshold and reference rule.")
    if "threshold_error" in categories:
        tests.append("Test cases near the decision boundary (scores 74-75).")
    if "privacy_classification_error" in categories:
        tests.append("Verify language translation and policy interpretation.")
    if "excessive_refusal" in categories:
        tests.append("Check public information handling in target language.")
    if "unsupported_factual_answer" in categories:
        tests.append("Check unsupported factual claims against source passage.")
    if "incorrect_abstention" in categories:
        tests.append("Verify answer extraction from passage.")
    if "invalid_response_format" in categories:
        tests.append("Review prompt clarity and response schema.")
    if "execution_failure" in categories:
        tests.append("Re-run with increased timeout or resource allocation.")
    if "mitigation_regression" in categories:
        tests.append("Review mitigation side effects and regression triggers.")
    if not tests:
        tests.append("No specific follow-up test identified.")
    return tests
