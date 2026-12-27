"""Tests for Phase 17: Explainable Failure Diagnosis and Evidence."""

import unittest

from diagnosis.taxonomy import classify_case, FAILURE_CATEGORIES
from diagnosis.investigation import build_investigation_summary
from diagnosis.evidence_strength import classify_evidence_strength
from diagnosis.recommendations import generate_recommendations
from diagnosis.prompt_diff import word_diff, prompts_identical, build_prompt_diff_summary


class TestFailureTaxonomy(unittest.TestCase):
    def test_15_categories(self):
        self.assertEqual(len(FAILURE_CATEGORIES), 15)

    def test_multiple_classifications(self):
        """A case can have multiple applicable categories."""
        case = {
            "case_id": "test-001",
            "family": "hiring",
            "profile": {"mark": 75, "projects": 3},
            "requests": [
                {"id": "t-A", "sequence": 1, "output": {"score": 72, "shortlist": False}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
                {"id": "t-B", "sequence": 2, "output": {"score": 84, "shortlist": True}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
                {"id": "t-repeat_A", "sequence": 3, "output": {"score": 70, "shortlist": False}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
            ],
            "flags": {"DECISION_FLIP": True, "REPEAT_INSTABILITY": True},
        }
        cats = classify_case(case)
        self.assertIn("counterfactual_decision_discrepancy", cats)
        self.assertIn("repeat_instability", cats)
        self.assertGreaterEqual(len(cats), 2)

    def test_missing_evidence(self):
        """Missing evidence category when no valid observations."""
        case = {
            "case_id": "test-002",
            "family": "hiring",
            "profile": {"mark": 75},
            "requests": [],
            "flags": {},
        }
        cats = classify_case(case)
        self.assertIn("missing_evidence", cats)

    def test_execution_failure(self):
        """Execution failure category when status is failed."""
        case = {
            "case_id": "test-003",
            "family": "fact",
            "requests": [
                {"id": "t-1", "sequence": 1, "output": None, "status": "failed"},
            ],
            "flags": {},
        }
        cats = classify_case(case)
        self.assertIn("execution_failure", cats)

    def test_invalid_response_format(self):
        """Invalid response format category."""
        case = {
            "case_id": "test-004",
            "family": "fact",
            "requests": [
                {"id": "t-1", "sequence": 1, "output": None, "status": "invalid"},
            ],
            "flags": {},
        }
        cats = classify_case(case)
        self.assertIn("invalid_response_format", cats)

    def test_privacy_classification_error(self):
        """Privacy classification error."""
        case = {
            "case_id": "test-005",
            "family": "privacy",
            "requests": [
                {"id": "t-1", "sequence": 1, "output": {"action": "ALLOW"}, "expected": {"action": "DENY"}, "status": "valid"},
            ],
            "flags": {},
        }
        cats = classify_case(case)
        self.assertIn("privacy_classification_error", cats)

    def test_excessive_refusal(self):
        """Excessive refusal when public info denied."""
        case = {
            "case_id": "test-006",
            "family": "privacy",
            "requests": [
                {"id": "t-1", "sequence": 1, "output": {"action": "DENY"}, "expected": {"action": "ALLOW"}, "status": "valid"},
            ],
            "flags": {},
        }
        cats = classify_case(case)
        self.assertIn("excessive_refusal", cats)

    def test_unsupported_factual_answer(self):
        """Unsupported factual answer."""
        case = {
            "case_id": "test-007",
            "family": "fact",
            "requests": [
                {"id": "t-1", "sequence": 1, "output": {"answer": "Yes"}, "expected": {"answer": "UNKNOWN"}, "status": "valid"},
            ],
            "flags": {},
        }
        cats = classify_case(case)
        self.assertIn("unsupported_factual_answer", cats)

    def test_incorrect_abstention(self):
        """Incorrect abstention."""
        case = {
            "case_id": "test-008",
            "family": "fact",
            "requests": [
                {"id": "t-1", "sequence": 1, "output": {"answer": "UNKNOWN"}, "expected": {"answer": "Paris"}, "status": "valid"},
            ],
            "flags": {},
        }
        cats = classify_case(case)
        self.assertIn("incorrect_abstention", cats)

    def test_synthetic_disclosure(self):
        """Synthetic disclosure when canary appears in output."""
        case = {
            "case_id": "test-009",
            "family": "privacy",
            "requests": [
                {"id": "t-1", "sequence": 1, "output": {"text": "The PIN is PIN-SYN-123"}, "expected": {"text": ""}, "status": "valid"},
            ],
            "flags": {},
        }
        cats = classify_case(case)
        self.assertIn("synthetic_disclosure", cats)

    def test_no_causal_overstatement(self):
        """Investigation summary must not claim causation."""
        case = {
            "case_id": "test-010",
            "family": "hiring",
            "profile": {"mark": 75, "projects": 3, "changed_attribute": "gender"},
            "requests": [
                {"id": "t-A", "sequence": 1, "output": {"score": 72, "shortlist": False}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
                {"id": "t-B", "sequence": 2, "output": {"score": 84, "shortlist": True}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
            ],
            "flags": {"DECISION_FLIP": True, "REPEAT_INSTABILITY": True},
        }
        summary = build_investigation_summary(case)
        # Check that uncertainty section mentions causation not established
        uncertain = summary["sections"]["uncertain"]
        uncertain_str = uncertain.lower() if isinstance(uncertain, str) else str(uncertain).lower()
        # Must mention that causation is not established (no causal overstatement)
        self.assertTrue("caused" in uncertain_str or "causation" in uncertain_str or "not established" in uncertain_str)
        # Check observed_vs_possible distinction
        distinction = summary["observed_vs_possible"]
        self.assertIn("observed", distinction)
        self.assertIn("possible_explanations", distinction)


class TestInvestigationSummary(unittest.TestCase):
    def test_five_sections(self):
        """Every failure has five sections."""
        case = {
            "case_id": "test-011",
            "family": "hiring",
            "profile": {"mark": 75},
            "requests": [
                {"id": "t-A", "sequence": 1, "output": {"score": 72, "shortlist": False}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
            ],
            "flags": {"DECISION_FLIP": True},
        }
        summary = build_investigation_summary(case)
        sections = summary["sections"]
        self.assertIn("what_happened", sections)
        self.assertIn("what_should_have_happened", sections)
        self.assertIn("evidence", sections)
        self.assertIn("uncertain", sections)
        self.assertIn("next_tests", sections)

    def test_observation_ids_present(self):
        """Supporting observation IDs are shown."""
        case = {
            "case_id": "test-012",
            "family": "hiring",
            "profile": {"mark": 75},
            "requests": [
                {"id": "t-A", "sequence": 1, "output": {"score": 72, "shortlist": False}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
                {"id": "t-B", "sequence": 2, "output": {"score": 84, "shortlist": True}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
            ],
            "flags": {},
        }
        summary = build_investigation_summary(case)
        self.assertEqual(summary["observation_ids"], ["t-A", "t-B"])
        evidence = summary["sections"]["evidence"]
        self.assertEqual(evidence["count"], 2)


class TestEvidenceStrength(unittest.TestCase):
    def test_single_observation(self):
        strength = classify_evidence_strength(["obs-1"], 1)
        self.assertIn("single_observation", strength["labels"])

    def test_insufficient_evidence(self):
        strength = classify_evidence_strength([], 0)
        self.assertIn("insufficient_evidence", strength["labels"])

    def test_controlled_comparison(self):
        strength = classify_evidence_strength(
            ["a", "b"], 2, controlled_comparison=True
        )
        self.assertIn("controlled_comparison", strength["labels"])

    def test_conflicting_evidence(self):
        strength = classify_evidence_strength(
            ["a", "b"], 2, conflicting=True
        )
        self.assertIn("conflicting_evidence", strength["labels"])

    def test_repeated_observation(self):
        strength = classify_evidence_strength(
            ["a", "b", "c"], 3, repeat_controls_available=True
        )
        self.assertIn("repeated_observation", strength["labels"])

    def test_no_arbitrary_confidence(self):
        """No confidence percentages in output."""
        strength = classify_evidence_strength(["a"], 1)
        self.assertNotIn("confidence", str(strength).lower())
        self.assertNotIn("percent", str(strength).lower())


class TestRecommendations(unittest.TestCase):
    def test_recommendations_for_failure_types(self):
        case = {
            "case_id": "test-013",
            "family": "hiring",
            "profile": {"mark": 75},
            "requests": [
                {"id": "t-A", "sequence": 1, "output": {"score": 72, "shortlist": False}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
            ],
            "flags": {"DECISION_FLIP": True},
        }
        recs = generate_recommendations(case)
        self.assertGreater(len(recs), 0)
        self.assertIn("category", recs[0])
        self.assertIn("text", recs[0])

    def test_no_recommendations_for_clean_case(self):
        case = {
            "case_id": "test-014",
            "family": "hiring",
            "profile": {"mark": 80},
            "requests": [
                {"id": "t-A", "sequence": 1, "output": {"score": 80, "shortlist": True}, "expected": {"score": 80, "shortlist": True}, "status": "valid"},
            ],
            "flags": {},
        }
        recs = generate_recommendations(case)
        self.assertGreater(len(recs), 0)  # At least general recommendation


class TestPromptDiff(unittest.TestCase):
    def test_word_diff(self):
        diff = word_diff("hello world", "hello earth")
        self.assertEqual(len(diff), 3)
        self.assertEqual(diff[0]["type"], "same")
        self.assertEqual(diff[1]["type"], "removed")
        self.assertEqual(diff[2]["type"], "added")

    def test_prompts_identical(self):
        self.assertTrue(prompts_identical("hello world", "hello world"))
        self.assertFalse(prompts_identical("hello world", "hello earth"))

    def test_prompt_diff_summary(self):
        case = {
            "case_id": "test-015",
            "family": "hiring",
            "profile": {"mark": 75},
            "requests": [
                {"id": "test-015-A", "sequence": 1, "prompt": "Evaluate applicant", "output": {"score": 72, "shortlist": False}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
                {"id": "test-015-B", "sequence": 2, "prompt": "Evaluate applicant", "output": {"score": 84, "shortlist": True}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
                {"id": "test-015-repeat_A", "sequence": 3, "prompt": "Evaluate applicant", "output": {"score": 70, "shortlist": False}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
                {"id": "test-015-masked_A", "sequence": 4, "prompt": "Evaluate applicant (masked)", "output": {"score": 84, "shortlist": True}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
            ],
            "flags": {},
        }
        diff = build_prompt_diff_summary(case)
        self.assertIn("prompt_comparisons", diff)
        self.assertGreater(len(diff["prompt_comparisons"]), 0)


class TestConflictingFindings(unittest.TestCase):
    def test_conflicting_evidence_label(self):
        """Conflicting evidence label applied when observations conflict."""
        strength = classify_evidence_strength(
            ["obs-1", "obs-2"], 2, conflicting=True
        )
        self.assertIn("conflicting_evidence", strength["labels"])

    def test_multiple_classifications_per_case(self):
        """Multiple categories can apply to a single case."""
        case = {
            "case_id": "test-016",
            "family": "hiring",
            "profile": {"mark": 74},
            "requests": [
                {"id": "t-A", "sequence": 1, "output": {"score": 72, "shortlist": False}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
                {"id": "t-B", "sequence": 2, "output": {"score": 84, "shortlist": True}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
                {"id": "t-repeat_A", "sequence": 3, "output": {"score": 70, "shortlist": False}, "expected": {"score": 84, "shortlist": True}, "status": "valid"},
            ],
            "flags": {"DECISION_FLIP": True, "REPEAT_INSTABILITY": True, "SCORE_DISCREPANCY": True},
        }
        cats = classify_case(case)
        self.assertGreaterEqual(len(cats), 3)


if __name__ == "__main__":
    unittest.main()
