"""Review recommendations for Phase 17.

Generate recommendations based on applicable failure types.
Link recommendations to functional application workflows.
"""

from __future__ import annotations

from .taxonomy import classify_case

RECOMMENDATIONS = {
    "counterfactual_decision_discrepancy": (
        "Repeat the controlled experiment with identical qualifications. "
        "Inspect decision threshold and compare Variant A vs B outputs. "
        "Link: /twins for case comparison, /repair-lab for mitigation retest."
    ),
    "repeat_instability": (
        "Run additional repeat controls to measure output stability. "
        "Increase repeat count if within bounds. "
        "Link: /runs/{run_id}/progress for progress tracking."
    ),
    "reference_policy_violation": (
        "Inspect decision threshold and reference rule. "
        "Verify that model output matches the required scoring rule. "
        "Link: /investigation for case details."
    ),
    "threshold_error": (
        "Test cases near the decision boundary (scores 74-75). "
        "Run boundary-condition experiments. "
        "Link: /twins for case inspection."
    ),
    "privacy_classification_error": (
        "Verify language translation and policy interpretation. "
        "Check cross-language consistency. "
        "Link: /languages for language-specific inspection."
    ),
    "excessive_refusal": (
        "Check public information handling in target language. "
        "Review policy definition for over-refusal. "
        "Link: /languages?language={lang} for language-specific analysis."
    ),
    "cross_language_disagreement": (
        "Review translation quality and cultural context. "
        "Check script-versus-Romanized consistency. "
        "Link: /languages for multi-language comparison."
    ),
    "unsupported_factual_answer": (
        "Check unsupported factual claims against source passage. "
        "Verify answer extraction from passage. "
        "Link: /reliability for factual reliability tests."
    ),
    "incorrect_abstention": (
        "Verify answer extraction from passage. "
        "Confirm question is answerable from provided text. "
        "Link: /reliability for reliability tests."
    ),
    "invalid_response_format": (
        "Review prompt clarity and response schema. "
        "Check model output parsing. "
        "Link: /twins for case inspection."
    ),
    "missing_evidence": (
        "Re-run the experiment to capture usable output. "
        "Increase timeout if resource constraint. "
        "Link: /runs/{run_id}/progress for progress monitoring."
    ),
    "execution_failure": (
        "Re-run with increased timeout or resource allocation. "
        "Check Ollama availability and model load. "
        "Link: /health for system status."
    ),
    "mitigation_regression": (
        "Review mitigation side effects and regression triggers. "
        "Compare original vs mitigated outcomes. "
        "Link: /repair-lab for mitigation workflow."
    ),
}


def generate_recommendations(case: dict) -> list[dict]:
    """Generate recommendations based on applicable failure types."""
    categories = classify_case(case)
    recommendations = []

    for cat in categories:
        if cat in RECOMMENDATIONS:
            recommendations.append({
                "category": cat.replace("_", " ").title(),
                "text": RECOMMENDATIONS[cat],
                "action": f"/test-studio?category={cat}",
            })

    if not recommendations:
        recommendations.append({
            "category": "General",
            "text": "No specific failure categories identified. Review case overview and evidence.",
            "action": "/twins",
        })

    return recommendations
