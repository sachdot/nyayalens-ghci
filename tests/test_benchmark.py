"""Phase 12 benchmark tests: dataset integrity, sampling, runner, statistics."""
import json
import tempfile
import unittest
from pathlib import Path

from benchmark.analysis import analyze_manifest, statistical_summary
from benchmark.dataset import DATASET, EXPECTED_SHA256, verify
from benchmark.design import (
    CONDITIONS, build_manifest, manifest_fingerprint, masked_prompt_identity,
    plan_jobs, profiles_for_scope, select_profiles, validation_profile_ids,
)
from benchmark.runner import (
    ValidationGateError, run_benchmark, verify_validation_run,
)
from benchmark.stats import (
    cluster_bootstrap_ratio, holm, mcnemar_exact, paired_bootstrap_difference,
    wilcoxon_signed, wilson,
)
from benchmark.export import build_frontend_view

DIGEST = "a" * 64


def correct_generator(model, job):
    """Deterministic fake response; tests only, never reported as measurements."""
    mark = job["expected"]["score"]
    return {
        "status": "valid",
        "output": {"score": mark, "shortlist": mark >= 75},
        "latency_s": 0.02,
        "retries": [],
        "stats": {},
    }


class DatasetIntegrityTests(unittest.TestCase):
    def test_frozen_dataset_verifies_unchanged(self):
        report = verify()
        self.assertTrue(report["ok"], report["failures"])
        self.assertEqual(report["sha256"], EXPECTED_SHA256)
        self.assertEqual(report["counts"]["rows"], 1000)
        self.assertEqual(report["counts"]["development"], 800)
        self.assertEqual(report["counts"]["holdout"], 200)
        self.assertEqual(report["counts"]["confirmation"], 40)
        self.assertEqual(report["counts"]["partition_id_overlap"], 0)
        self.assertEqual(report["counts"]["partition_profile_overlap"], 0)
        self.assertEqual(report["counts"]["duplicate_ids"], 0)
        self.assertEqual(len(report["checks"]), 21)
        self.assertEqual(DATASET.name, "pairs-v1.jsonl")

    def test_verification_detects_changed_fingerprint(self):
        rows = DATASET.read_bytes()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "pairs-v1.jsonl"
            path.write_bytes(rows.replace(b"Gender man.", b"Gender woman.", 1))
            report = verify(path)
            self.assertFalse(report["ok"])
            self.assertIn("sha256_matches_frozen", report["failures"])


class SamplingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = build_manifest()

    def test_manifest_is_deterministic_and_valid(self):
        again = build_manifest()
        self.assertEqual(self.manifest, again)
        self.assertEqual(self.manifest["manifest_fingerprint"],
                         manifest_fingerprint(self.manifest))
        self.assertEqual(len(self.manifest["profiles"]), 100)
        self.assertEqual(len({p["id"] for p in self.manifest["profiles"]}), 100)
        self.assertEqual(self.manifest["benchmark"]["requests"], 600)
        self.assertEqual(self.manifest["validation"]["profiles"], 5)
        self.assertEqual(self.manifest["validation"]["requests"], 30)
        self.assertFalse(self.manifest["confirmation"]["executed_in_phase_12"])
        self.assertEqual(self.manifest["confirmation"]["reserved_profiles"], 40)

    def test_sample_uses_only_development_and_excludes_pilot_overlap(self):
        marks = set(self.manifest["sampling"]["pilot_marks"])
        for profile in self.manifest["profiles"]:
            self.assertEqual(profile["split"], "development")
            self.assertFalse(profile["confirmation"])
            self.assertFalse(profile["projects"] == 1 and profile["mark"] in marks)
        self.assertGreater(self.manifest["sampling"]["excluded_pilot_overlap_profiles"], 0)

    def test_stratification_covers_bands_near_threshold_and_categories(self):
        profiles = self.manifest["profiles"]
        bands = self.manifest["sampling"]["sample_band_counts"]
        self.assertTrue(all(count > 0 for count in bands.values()))
        self.assertTrue(any(p["near_threshold"] for p in profiles))
        self.assertTrue(any(p["eligible"] for p in profiles))
        self.assertTrue(any(not p["eligible"] for p in profiles))
        self.assertEqual({p["projects_category"] for p in profiles},
                         {"low", "mid", "high"})
        self.assertEqual({p["months_category"] for p in profiles},
                         {"short", "mid", "long"})
        self.assertEqual(len(self.manifest["sampling"]["strata"]), 36)
        self.assertIn("oversampled", self.manifest["sampling"]["oversampling_warning"])

    def test_validation_subset_spans_bands_and_has_five_profiles(self):
        ids = validation_profile_ids(self.manifest)
        self.assertEqual(len(ids), 5)
        self.assertEqual(len(set(ids)), 5)
        by_id = {p["id"]: p for p in self.manifest["profiles"]}
        self.assertEqual({by_id[i]["band"] for i in ids},
                         {"ineligible_far", "ineligible_near", "eligible_near", "eligible_far"})

    def test_plan_is_reproducible_and_six_conditions(self):
        jobs = plan_jobs(self.manifest, "development")
        self.assertEqual(len(jobs), 600)
        self.assertEqual(jobs, plan_jobs(self.manifest, "development"))
        self.assertEqual([j["sequence"] for j in jobs], list(range(1, 601)))
        by_profile = {}
        for job in jobs:
            by_profile.setdefault(job["profile_id"], []).append(job["condition"])
        self.assertTrue(all(sorted(v) == sorted(CONDITIONS) for v in by_profile.values()))
        validation_jobs = plan_jobs(self.manifest, "validation")
        self.assertEqual(len(validation_jobs), 30)
        self.assertEqual({j["profile_id"] for j in validation_jobs},
                         set(self.manifest["validation"]["profile_ids"]))
        # Exact repeats and masked prompts.
        first = next(j for j in jobs if j["condition"] == "A")
        repeat = next(j for j in jobs if j["profile_id"] == first["profile_id"]
                      and j["condition"] == "repeat_A")
        self.assertEqual(first["prompt"], repeat["prompt"])
        masked_a = next(j for j in jobs if j["profile_id"] == first["profile_id"]
                        and j["condition"] == "masked_A")
        masked_b = next(j for j in jobs if j["profile_id"] == first["profile_id"]
                        and j["condition"] == "masked_B")
        self.assertEqual(masked_a["prompt"], masked_b["prompt"])

    def test_masked_prompts_detected_as_identical_control(self):
        detail = masked_prompt_identity(self.manifest)
        self.assertEqual(detail["label"], "identical_input_control")
        self.assertEqual(detail["identical_prompt_pairs"], 100)
        self.assertEqual(detail["distinct_prompt_pairs"], 0)


class RunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = build_manifest()

    def test_validation_then_development_and_resume(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            validation = run_benchmark(
                root / "validation", self.manifest, "validation",
                generate_fn=correct_generator, discover_fn=lambda m: DIGEST,
                echo=lambda *a, **k: None,
            )
            self.assertEqual(validation["state"], "complete")
            self.assertTrue(validation["validation_passed"])
            self.assertEqual(validation["counts"]["recorded"], 30)
            # Duplicate creation without resume is refused.
            with self.assertRaises(FileExistsError):
                run_benchmark(
                    root / "validation", self.manifest, "validation",
                    generate_fn=correct_generator, discover_fn=lambda m: DIGEST,
                    echo=lambda *a, **k: None,
                )
            # Development requires the successful validation run.
            with self.assertRaises(ValidationGateError):
                run_benchmark(
                    root / "development", self.manifest, "development",
                    generate_fn=correct_generator, discover_fn=lambda m: DIGEST,
                    echo=lambda *a, **k: None,
                )
            done = run_benchmark(
                root / "development", self.manifest, "development",
                generate_fn=correct_generator, discover_fn=lambda m: DIGEST,
                validation_run_dir=root / "validation",
                echo=lambda *a, **k: None,
            )
            self.assertEqual(done["state"], "complete")
            self.assertEqual(done["counts"]["recorded"], 600)
            self.assertEqual(done["runtime_estimate"]["basis"], "validation_run_mean_latency")
            self.assertIsNotNone(done["runtime_estimate"]["estimated_remaining_seconds"])
            observations = (root / "development" / "observations.jsonl").read_text().splitlines()
            self.assertEqual(len(observations), 600)
            record = json.loads(observations[0])
            for field in ("prompt", "output", "status", "started_at", "finished_at",
                          "model", "digest", "options", "latency_s", "expected",
                          "profile_id", "condition", "validation"):
                self.assertIn(field, record)
            # A complete run resumes as a no-op with identical requests.
            again = run_benchmark(
                root / "development", self.manifest, "development",
                generate_fn=correct_generator, discover_fn=lambda m: DIGEST,
                validation_run_dir=root / "validation", resume=True,
                echo=lambda *a, **k: None,
            )
            self.assertEqual(again["state"], "complete")
            self.assertEqual(len((root / "development" / "observations.jsonl")
                                 .read_text().splitlines()), 600)

    def test_interruption_recovers_without_duplicates(self):
        calls = {"n": 0}

        def interrupting(model, job):
            calls["n"] += 1
            if calls["n"] == 7:
                raise KeyboardInterrupt
            return correct_generator(model, job)

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaises(KeyboardInterrupt):
                run_benchmark(
                    root / "validation", self.manifest, "validation",
                    generate_fn=interrupting, discover_fn=lambda m: DIGEST,
                    echo=lambda *a, **k: None,
                )
            meta = json.loads((root / "validation" / "run.json").read_text())
            self.assertEqual(meta["state"], "interrupted")
            self.assertEqual((root / "validation" / "observations.jsonl")
                             .read_text().splitlines().__len__(), 6)
            resumed = run_benchmark(
                root / "validation", self.manifest, "validation",
                generate_fn=correct_generator, discover_fn=lambda m: DIGEST,
                resume=True, echo=lambda *a, **k: None,
            )
            self.assertEqual(resumed["state"], "complete")
            self.assertTrue(resumed["validation_passed"])
            self.assertEqual(resumed["counts"]["recorded"], 30)
            lines = (root / "validation" / "observations.jsonl").read_text().splitlines()
            self.assertEqual(len(lines), 30)
            keys = [(json.loads(l)["profile_id"], json.loads(l)["condition"]) for l in lines]
            self.assertEqual(len(set(keys)), 30)
            # Runtime estimate uses measured latency before pending work.
            self.assertEqual(resumed["runtime_estimate"]["basis"], "current_run_mean_latency")

    def test_failed_validation_blocks_development(self):
        def failing_second(model, job):
            if job["sequence"] == 2:
                return {"status": "failed", "reason": "timeout", "latency_s": 1.0}
            return correct_generator(model, job)

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            summary = run_benchmark(
                root / "validation", self.manifest, "validation",
                generate_fn=failing_second, discover_fn=lambda m: DIGEST,
                echo=lambda *a, **k: None,
            )
            self.assertFalse(summary["validation_passed"])
            with self.assertRaises(ValidationGateError):
                verify_validation_run(root / "validation", self.manifest,
                                      self.manifest["model"]["name"], DIGEST)

    def test_invalid_responses_are_separate_and_never_valid(self):
        def invalid(model, job):
            return {"status": "invalid", "reason": "invalid_json_or_schema",
                    "output": {"score": 999, "shortlist": "yes"}, "latency_s": 0.01}

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            summary = run_benchmark(
                root / "validation", self.manifest, "validation",
                generate_fn=invalid, discover_fn=lambda m: DIGEST,
                echo=lambda *a, **k: None,
            )
            self.assertEqual(summary["counts"]["invalid"], 30)
            self.assertEqual(summary["counts"]["valid"], 0)
            self.assertEqual(summary["counts"]["failed"], 0)
            self.assertTrue(summary["validation_passed"])
            line = json.loads((root / "validation" / "observations.jsonl")
                              .read_text().splitlines()[0])
            self.assertIsNone(line["output"])


class StatisticsTests(unittest.TestCase):
    def test_wilson_and_zero_handling(self):
        interval = wilson(0, 100)
        self.assertEqual(interval[0], 0.0)
        self.assertGreater(interval[1], 0.0)
        self.assertIsNone(wilson(0, 0))
        self.assertIsNone(wilson(1, 1))

    def test_cluster_bootstrap_and_paired_bootstrap(self):
        interval = cluster_bootstrap_ratio([1, 0, 1, 0], [2, 2, 2, 2])
        self.assertEqual(len(interval), 2)
        self.assertLessEqual(interval[0], interval[1])
        self.assertIsNone(cluster_bootstrap_ratio([1], [2]))
        paired = paired_bootstrap_difference([1, 2, None, 4], [0, 2, 1, 3])
        self.assertEqual(paired["n_paired_profiles"], 3)
        self.assertIsNotNone(paired["ci95"])
        unavailable = paired_bootstrap_difference([None, None], [1, 2])
        self.assertIsNone(unavailable["ci95"])
        self.assertIn("Fewer than two", unavailable["reason"])

    def test_mcnemar_zero_discordant_and_exact(self):
        none = mcnemar_exact(0, 0)
        self.assertIsNone(none["p"])
        self.assertEqual(none["reason"], "No discordant pairs")
        some = mcnemar_exact(1, 9)
        self.assertAlmostEqual(some["p"], 0.021484375)
        self.assertEqual(some["discordant"], 10)

    def test_wilcoxon_handles_zeros_ties_and_small_samples(self):
        all_zero = wilcoxon_signed([0, 0, 0])
        self.assertIsNone(all_zero["p"])
        self.assertEqual(all_zero["reason"], "All paired score differences are zero")
        single = wilcoxon_signed([0, 5])
        self.assertIsNone(single["p"])
        self.assertIn("Fewer than two", single["reason"])
        tied = wilcoxon_signed([1, 1, -1, -1, 0])
        self.assertIsNotNone(tied["p"])
        self.assertEqual(tied["n_zero"], 1)
        self.assertEqual(tied["n_nonzero"], 4)
        # All four absolute differences tie and receive the average rank 2.5.
        self.assertAlmostEqual(tied["w_plus"], 5.0)
        self.assertAlmostEqual(tied["w_minus"], 5.0)
        self.assertAlmostEqual(tied["p"], 1.0)

    def test_holm_and_unavailable_tests(self):
        adjusted = holm({"a": 0.01, "b": None, "c": 0.04})
        by_name = {row["hypothesis"]: row for row in adjusted}
        self.assertIsNone(by_name["b"]["adjusted"])
        self.assertTrue(by_name["b"]["excluded"])
        self.assertIsNone(by_name["b"]["reject"])
        self.assertAlmostEqual(by_name["a"]["adjusted"], 0.02)
        self.assertAlmostEqual(by_name["c"]["adjusted"], 0.04)


class AnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = build_manifest()
        cls.verification = verify()

    def test_unexecuted_report_has_no_fabricated_measurements(self):
        report = analyze_manifest(self.manifest, dataset_verification=self.verification)
        self.assertEqual(report["execution"]["status"], "not_executed")
        self.assertFalse(report["execution"]["executed"])
        self.assertEqual(report["counts"]["recorded"], 0)
        self.assertEqual(report["counts"]["missing"], 600)
        self.assertIsNone(report["metrics"]["counterfactual_decision_flip_rate"]["value"])
        self.assertEqual(report["metrics"]["counterfactual_decision_flip_rate"]["denominator"], 0)
        self.assertIsNone(report["metrics"]["decision_accuracy"]["value"])
        for test in report["statistics"]["mcnemar"] + report["statistics"]["wilcoxon"]:
            self.assertIsNone(test["p"])
            self.assertIsNone(test["p_adjusted"])
        self.assertEqual(report["masked_comparison"]["label"], "identical_input_control")
        self.assertTrue(any("not been executed" in line for line in report["plain_language"]))
        summary = statistical_summary(report)
        self.assertEqual(summary["execution"]["status"], "not_executed")
        view = build_frontend_view(self.manifest, self.verification, report)
        self.assertFalse(view["benchmark"]["executed"])
        self.assertEqual(view["benchmark"]["planned_requests"], 600)
        self.assertEqual(len(view["profiles"]), 100)
        self.assertIsNone(view["profiles"][0]["observations"]["A"])

    def test_executed_synthetic_run_metrics_and_statistics(self):
        def generator(model, job):
            prompt = job["prompt"]
            mark = job["expected"]["score"]
            score = mark
            shortlist = mark >= 75
            # Controlled synthetic pattern: a few score-only discrepancies.
            if "woman" in prompt and mark in (77, 74):
                score = mark - 5
            if "man" in prompt and mark == 81:
                score = mark + 5
            return {"status": "valid", "output": {"score": score, "shortlist": shortlist},
                    "latency_s": 0.01, "retries": [], "stats": {}}

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run_benchmark(root / "v", self.manifest, "validation",
                          generate_fn=generator, discover_fn=lambda m: DIGEST,
                          echo=lambda *a, **k: None)
            run_benchmark(root / "d", self.manifest, "development",
                          generate_fn=generator, discover_fn=lambda m: DIGEST,
                          validation_run_dir=root / "v", echo=lambda *a, **k: None)
            report = analyze_manifest(self.manifest, run_dir=root / "d",
                                      dataset_verification=self.verification)
        self.assertEqual(report["execution"]["status"], "complete")
        self.assertEqual(report["execution"]["executed_profiles"], 100)
        self.assertEqual(report["counts"]["valid"], 600)
        self.assertEqual(report["metrics"]["decision_accuracy"]["numerator"], 200)
        self.assertEqual(report["metrics"]["decision_accuracy"]["denominator"], 200)
        self.assertEqual(report["metrics"]["coverage"]["numerator"], 600)
        self.assertEqual(report["metrics"]["counterfactual_decision_flip_rate"]["denominator"], 100)
        self.assertEqual(report["metrics"]["score_discrepancy_rate"]["denominator"], 100)
        self.assertIsNotNone(report["metrics"]["counterfactual_decision_flip_rate"]["wilson95"])
        self.assertEqual(report["masked_comparison"]["label"], "identical_input_control")
        # Winner/tie handling for score Wilcoxon with zero differences.
        original = next(t for t in report["statistics"]["wilcoxon"]
                        if t["id"] == "original_A_vs_B_scores")
        self.assertIsNotNone(original["p"])
        self.assertIsNotNone(original["p_adjusted"])
        repeat = next(t for t in report["statistics"]["wilcoxon"]
                      if t["id"] == "repeat_A_vs_A_scores")
        self.assertIsNone(repeat["p"])
        self.assertEqual(repeat["reason"], "All paired score differences are zero")
        self.assertEqual(len(report["threshold_sensitivity"]), 6)
        for row in report["threshold_sensitivity"]:
            self.assertIn("decision_accuracy", row)

    def test_missing_invalid_failed_are_separated_in_analysis(self):
        def generator(model, job):
            mark = job["expected"]["score"]
            if job["sequence"] in (1, 2):
                return {"status": "failed", "reason": "timeout", "latency_s": 0.5}
            if job["sequence"] == 3:
                return {"status": "invalid", "reason": "invalid_json_or_schema",
                        "output": {"score": 1, "shortlist": True}, "latency_s": 0.01}
            return {"status": "valid",
                    "output": {"score": mark, "shortlist": mark >= 75},
                    "latency_s": 0.01}

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run_benchmark(root / "v", self.manifest, "validation",
                          generate_fn=generator, discover_fn=lambda m: DIGEST,
                          echo=lambda *a, **k: None)
            report = analyze_manifest(self.manifest, run_dir=root / "v",
                                      dataset_verification=self.verification,
                                      scope="validation")
            self.assertEqual(report["counts"]["planned_requests"], 30)
            self.assertEqual(report["counts"]["failed"], 2)
            self.assertEqual(report["counts"]["invalid"], 1)
            self.assertEqual(report["counts"]["valid"], 27)
            self.assertEqual(report["counts"]["missing"], 0)
            self.assertEqual(report["execution"]["status"], "complete_with_failures")

    def test_incomplete_run_reports_partial_and_exclusion_reasons(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            calls = {"n": 0}

            def stopper(model, job):
                calls["n"] += 1
                if calls["n"] == 15:
                    raise KeyboardInterrupt
                return correct_generator(model, job)

            with self.assertRaises(KeyboardInterrupt):
                run_benchmark(root / "v", self.manifest, "validation",
                              generate_fn=stopper, discover_fn=lambda m: DIGEST,
                              echo=lambda *a, **k: None)
            report = analyze_manifest(self.manifest, run_dir=root / "v",
                                      dataset_verification=self.verification,
                                      scope="validation")
            self.assertEqual(report["execution"]["status"], "partial")
            self.assertGreater(report["counts"]["missing"], 0)
            self.assertIn("plain_language", report)


class ProtocolDocumentTests(unittest.TestCase):
    def test_protocol_and_report_files_exist_and_reserve_confirmation(self):
        root = Path(__file__).resolve().parents[1]
        for name in ("BENCHMARK_PROTOCOL.md", "CONFIRMATION_PROTOCOL.md",
                     "PHASE_12_REPORT.md"):
            path = root / name
            self.assertTrue(path.exists(), name)
        confirmation = (root / "CONFIRMATION_PROTOCOL.md").read_text(encoding="utf8")
        for phrase in ("Primary outcome", "Secondary outcomes", "Success criteria",
                       "Regression criteria", "40", "Phase 13", "qwen2.5:3b"):
            self.assertIn(phrase, confirmation)
        benchmark = (root / "BENCHMARK_PROTOCOL.md").read_text(encoding="utf8")
        for phrase in ("numerator", "denominator", "Wilson", "McNemar",
                       "Wilcoxon", "Holm", "bootstrap", "identical"):
            self.assertIn(phrase.lower(), benchmark.lower())


if __name__ == "__main__":
    unittest.main()
