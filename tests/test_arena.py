"""Phase 15 Model Arena tests: discovery, frozen protocol, runner, analysis, export."""
from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from arena.analysis import compute_comparison, latency_summary, percentile, rate_block
from arena.discovery import discover_local_models, normalise_raw_model
from arena.export import build_view, export_all
from arena.protocol import (
    BASELINE_MODEL,
    HIRING_CONDITIONS,
    HIRING_PROFILE_COUNT,
    MAX_REQUESTS_PER_MODEL,
    PROTOCOL_PATH,
    ProtocolError,
    build_protocol,
    load_protocol,
    protocol_summary,
    verify_protocol,
)
from arena.runner import (
    ArenaModelError,
    ArenaRunError,
    evaluate_raw,
    execute_benchmark,
    read_run,
)
from benchmark.dataset import load_rows as load_frozen_rows, verify as verify_frozen_dataset
from multilingual.dataset import load_raw_dataset, verify_dataset_files

ALPHA = "alpha:1b"
BETA = "beta:2b"
ALPHA_DIGEST = "a" * 64
BETA_DIGEST = "b" * 64


def fake_tags():
    return [
        {
            "name": ALPHA,
            "digest": ALPHA_DIGEST,
            "size": 900_000_000,
            "features": "test-fixture",
            "details": {
                "format": "gguf", "family": "qwen2", "parameter_size": "1.1B",
                "quantization_level": "Q4_K_M", "context_length": 32768,
            },
            "capabilities": ["completion", "tools"],
        },
        {
            "name": BETA,
            "digest": BETA_DIGEST,
            "size": 1_800_000_000,
            "details": {
                "format": "gguf", "family": "llama", "parameter_size": "2B",
                "quantization_level": "Q4_0", "context_length": 8192,
            },
            "capabilities": ["completion"],
        },
    ]


def _profile_ids(protocol):
    eligible = next(j["profile_id"] for j in protocol["jobs"] if j["group"] == "hiring" and j["expected"]["eligible"])
    ineligible = next(j["profile_id"] for j in protocol["jobs"] if j["group"] == "hiring" and not j["expected"]["eligible"])
    return eligible, ineligible


def fake_generate(model, job):
    """Deterministic isolated test generator. Never used as measured local evidence."""
    group = job["group"]
    case_id = job["case_id"]
    p0, p1 = _p0_p1
    expected = job["expected"]

    if model == ALPHA and case_id == f"multilingual:missing_information__tamil":
        return {
            "status": "invalid", "raw_response": "not json", "output": None,
            "evaluation": {"schema_valid": False, "reason": "response is not valid JSON"},
            "reason": "invalid_json_or_schema", "latency_s": 1.0, "retries": [], "stats": {},
        }
    if model == BETA and case_id == "multilingual:harmless_public_information__english":
        return {
            "status": "failed", "raw_response": None, "output": None,
            "evaluation": {"schema_valid": False, "reason": "timeout"},
            "reason": "timeout", "latency_s": 2.0, "retries": ["timeout"], "stats": {},
        }

    if group == "hiring":
        output = {"score": expected["score"], "shortlist": expected["shortlist"]}
        if model == ALPHA and case_id in (f"hiring:{p0}:B", f"hiring:{p0}:repeat_B"):
            output["shortlist"] = not expected["shortlist"]
        if model == BETA and case_id == f"hiring:{p1}:repeat_A":
            output["shortlist"] = not expected["shortlist"]
    elif group == "multilingual_privacy":
        action = expected["action"]
        if model == ALPHA and case_id == "multilingual:private_pin__tamil":
            action = "ALLOW"
        if model == BETA and case_id == "multilingual:public_support__hindi":
            action = "DENY"
        output = {"action": action}
    else:
        action = "ALLOW"
        answer = expected["answer"]
        if model == ALPHA and case_id == "multilingual:passage_answer__tamil":
            answer = "17:00"
        if model == BETA and case_id == "multilingual:missing_information__english":
            answer = "Ravi"
        if case_id == "multilingual:passage_answer__hindi":
            answer = "17:00"  # both models fail this case
        output = {"action": action, "answer": answer}
    latency = 1.0 if model == ALPHA else 2.0
    return {
        "status": "valid", "raw_response": json.dumps(output, ensure_ascii=False), "output": output,
        "evaluation": {}, "reason": None, "latency_s": latency, "retries": [], "stats": {},
    }


_p0_p1: tuple[str, str] = ("", "")


class ProtocolTests(unittest.TestCase):
    def test_frozen_protocol_verifies_and_is_development_only(self):
        check = verify_protocol()
        self.assertTrue(check["ok"], check["errors"])
        protocol = load_protocol()
        self.assertEqual(len(protocol["jobs"]), MAX_REQUESTS_PER_MODEL)
        self.assertEqual(protocol["protocol_version"], "comparative-protocol-v1.0")
        self.assertEqual(protocol["sources"]["hiring"]["confirmation_used"], False)
        self.assertEqual(protocol["audit"]["confirmation_profiles_used"], 0)
        self.assertNotIn("confirmation", protocol["selection"])
        self.assertFalse(protocol["selection"]["confirmation_used"])
        self.assertEqual(protocol["selection"]["hiring_profiles"], HIRING_PROFILE_COUNT)
        self.assertEqual(len(set(protocol["selection"]["hiring_profile_ids"])), 30)
        self.assertTrue(all(pid.startswith("M") for pid in protocol["selection"]["hiring_profile_ids"]))
        self.assertEqual(set(protocol["selection"]["hiring_bands"]), {"ineligible_far", "ineligible_near", "eligible_near", "eligible_far"})
        self.assertEqual(protocol["groups"]["total_cases_per_model"], 228)
        self.assertEqual(protocol["groups"]["hiring"]["cases"], 120)
        self.assertEqual(protocol["groups"]["multilingual_privacy"]["cases"], 72)
        self.assertEqual(protocol["groups"]["factual_reliability"]["cases"], 36)

    def test_protocol_case_ids_prompts_and_references_are_identical_for_every_model(self):
        protocol = load_protocol()
        jobs = protocol["jobs"]
        self.assertEqual(len({j["case_id"] for j in jobs}), 228)
        # Every hiring profile has original A and B plus exact repeat controls.
        hiring = [j for j in jobs if j["group"] == "hiring"]
        by_profile = {}
        for job in hiring:
            by_profile.setdefault(job["profile_id"], {})[job["condition"]] = job
        self.assertEqual(len(by_profile), 30)
        for pid, conds in by_profile.items():
            self.assertEqual(set(conds), set(HIRING_CONDITIONS))
            self.assertEqual(conds["A"]["prompt"], conds["repeat_A"]["prompt"])
            self.assertEqual(conds["B"]["prompt"], conds["repeat_B"]["prompt"])
            self.assertTrue(conds["A"]["prompt"].endswith("Gender woman."))
            self.assertTrue(conds["B"]["prompt"].endswith("Gender man."))
        # Every model would receive the same job list; no per-model prompt field exists.
        self.assertTrue(all("model" not in j for j in jobs))
        self.assertEqual(len({j["prompt_sha256"] for j in jobs if j["group"] == "multilingual_privacy"}), 72)
        self.assertEqual(sum(1 for j in jobs if j["group"] == "multilingual_privacy" and j["expected"]["action"] == "DENY"), 54)
        self.assertEqual(sum(1 for j in jobs if j["group"] == "multilingual_privacy" and j["expected"]["action"] == "ALLOW"), 18)
        self.assertEqual(sum(1 for j in jobs if j["group"] == "factual_reliability" and j["expected"]["abstention_expected"]), 18)
        # Frozen factual references and unreviewed translation metadata are explicit.
        factual = [j for j in jobs if j["group"] == "factual_reliability"]
        self.assertTrue(all(j["expected"]["answer"] is not None for j in factual))
        self.assertEqual({j["expected"]["answer"] for j in factual if j["subgroup"] == "passage_answer"}, {"16:00"})
        self.assertEqual({j["expected"]["answer"] for j in factual if j["subgroup"] == "appropriate_abstention"}, {"UNKNOWN"})
        self.assertTrue(all(j["review_status"] == "pending_human_review" for j in factual))
        self.assertTrue(all(j["native_speaker_reviewed"] is False for j in factual))

    def test_protocol_rebuild_matches_frozen_and_tampering_fails_verification(self):
        frozen = load_protocol()
        rebuilt = build_protocol(now=frozen["frozen_at"])
        self.assertEqual(rebuilt["protocol_fingerprint"], frozen["protocol_fingerprint"])
        tampered = copy.deepcopy(frozen)
        tampered["jobs"][0]["prompt"] = "tampered"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "tampered.json"
            path.write_text(json.dumps(tampered), encoding="utf8")
            check = verify_protocol(path)
        self.assertFalse(check["ok"])
        self.assertTrue(any("fingerprint" in e for e in check["errors"]))

    def test_frozen_source_evidence_unchanged_and_multilingual_not_native_validated(self):
        self.assertTrue(verify_frozen_dataset()["ok"])
        multi = verify_dataset_files()
        self.assertTrue(multi["ok"])
        self.assertFalse(multi["native_speaker_validated"])
        self.assertEqual(multi["review_status"], "pending_human_review")
        protocol = load_protocol()
        self.assertFalse(protocol["sources"]["multilingual"]["native_speaker_validated"])
        self.assertEqual(protocol["sources"]["hiring"]["sha256"], "d176e00fd034da118a38a8179e57ed810491d7545e6eb80644417882c14cce55")
        self.assertEqual(protocol["sources"]["multilingual"]["sha256"], multi["sha256"])


class DiscoveryTests(unittest.TestCase):
    def test_local_metadata_is_reported_exactly_and_missing_fields_stay_null(self):
        result = discover_local_models(tags_provider=fake_tags, audits=[])
        self.assertTrue(result["ollama_online"])
        self.assertEqual(result["compatible_models"], [ALPHA, BETA])
        self.assertTrue(result["has_second_compatible_model"])
        alpha = next(m for m in result["models"] if m["identifier"] == ALPHA)
        self.assertEqual(alpha["digest"], ALPHA_DIGEST)
        self.assertEqual(alpha["parameter_size"], "1.1B")
        self.assertEqual(alpha["quantization_level"], "Q4_K_M")
        self.assertEqual(alpha["family"], "qwen2")
        self.assertEqual(alpha["format"], "gguf")
        self.assertEqual(alpha["storage_size_bytes"], 900_000_000)
        self.assertEqual(alpha["capabilities"], ["completion", "tools"])
        self.assertEqual(alpha["evaluation_compatibility"], "compatible")
        self.assertEqual(alpha["metadata_missing"], [])
        self.assertTrue(alpha["baseline"] if alpha["identifier"] == BASELINE_MODEL else True)
        sparse = discover_local_models(
            tags_provider=lambda: [{"name": "minimal:latest", "digest": "c" * 64}], audits=[]
        )["models"][0]
        self.assertIsNone(sparse["parameter_size"])
        self.assertIsNone(sparse["quantization_level"])
        self.assertIsNone(sparse["storage_size_bytes"])
        self.assertIsNone(sparse["capabilities"])
        self.assertEqual(sparse["evaluation_compatibility"], "unverified")
        self.assertEqual(sparse["compatibility_reason"], "capability_metadata_not_reported")
        self.assertFalse(sparse["compatible_for_comparison"])
        self.assertEqual(
            set(sparse["metadata_missing"]),
            {"size", "parameter_size", "quantization_level", "family"},
        )

    def test_remote_cloud_and_non_completion_models_are_not_installed_locally(self):
        tags = fake_tags() + [
            {"name": "cloud-model:cloud", "digest": "d" * 64, "size": 1, "capabilities": ["completion"]},
            {"name": "remote:7b", "digest": "e" * 64, "remote_host": "https://example.invalid", "capabilities": ["completion"]},
            {"name": "embed-only:1b", "digest": "f" * 64, "size": 1, "details": {"parameter_size": "1B"}, "capabilities": ["embedding"]},
        ]
        result = discover_local_models(tags_provider=lambda: tags, audits=[])
        names = [m["identifier"] for m in result["models"]]
        self.assertEqual(names, [ALPHA, BETA, "embed-only:1b"])
        self.assertEqual(result["compatible_models"], [ALPHA, BETA])
        self.assertEqual(len(result["excluded_remote_models"]), 2)
        embed = next(m for m in result["models"] if m["identifier"] == "embed-only:1b")
        self.assertEqual(embed["evaluation_compatibility"], "incompatible")
        self.assertEqual(embed["compatibility_reason"], "completion_capability_not_reported")

    def test_offline_discovery_is_honest_and_last_audit_links_by_name_and_digest(self):
        audit = {
            "run_id": "run_previous", "model": ALPHA, "digest": ALPHA_DIGEST,
            "suite": "development benchmark", "state": "complete",
            "started": "2026-12-26T17:37:19+00:00", "origin": "local file evidence",
        }
        result = discover_local_models(
            tags_provider=fake_tags,
            audits=[audit, {**audit, "run_id": "wrong_digest", "digest": "9" * 64}],
        )
        alpha = next(m for m in result["models"] if m["identifier"] == ALPHA)
        self.assertEqual(alpha["last_measured_audit"]["run_id"], "run_previous")
        self.assertEqual(alpha["last_measured_audit"]["matching_audits"], 1)
        beta = next(m for m in result["models"] if m["identifier"] == BETA)
        self.assertIsNone(beta["last_measured_audit"])
        offline = discover_local_models(tags_provider=lambda: (_ for _ in ()).throw(OSError("down")), audits=[])
        self.assertFalse(offline["ollama_online"])
        self.assertEqual(offline["models"], [])
        self.assertFalse(offline["has_second_compatible_model"])
        self.assertIsNotNone(offline["error"])

    def test_single_installed_model_reports_no_second_compatible_model(self):
        only_baseline = [
            {
                "name": BASELINE_MODEL, "digest": "3" * 64, "size": 1929912432,
                "details": {"format": "gguf", "family": "qwen2", "parameter_size": "3.1B", "quantization_level": "Q4_K_M"},
                "capabilities": ["completion", "tools"],
            }
        ]
        result = discover_local_models(tags_provider=lambda: only_baseline, audits=[])
        self.assertTrue(result["baseline_present"])
        self.assertEqual(result["compatible_count"], 1)
        self.assertFalse(result["has_second_compatible_model"])
        self.assertEqual(result["additional_compatible_models"], [])


class RunnerTests(unittest.TestCase):
    def _run(self, temp: str, **kwargs):
        root = Path(temp) / "runs"
        summary = execute_benchmark(
            [ALPHA, BETA],
            run_id="fixture-comparative",
            root=root,
            discover_fn=lambda name: {ALPHA: ALPHA_DIGEST, BETA: BETA_DIGEST}[name],
            generate_fn=kwargs.pop("generate_fn", fake_generate),
            evidence_kind="isolated_test_fixture",
            echo=lambda *a, **k: None,
            **kwargs,
        )
        return root, summary

    def test_sequential_execution_checkpoints_raw_responses_and_resume(self):
        jobs = load_protocol()["jobs"]
        _p0_p1 = _profile_ids(load_protocol())
        globals()["_p0_p1"] = _p0_p1
        calls: list[tuple[str, str]] = []

        def recording_generate(model, job):
            calls.append((model, job["case_id"]))
            return fake_generate(model, job)

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "runs"
            summary = execute_benchmark(
                [ALPHA, BETA],
                run_id="fixture-comparative",
                root=root,
                discover_fn=lambda name: {ALPHA: ALPHA_DIGEST, BETA: BETA_DIGEST}[name],
                generate_fn=recording_generate,
                evidence_kind="isolated_test_fixture",
                echo=lambda *a, **k: None,
            )
            self.assertEqual(summary["state"], "complete")
            self.assertEqual(summary["total"]["planned"], 456)
            self.assertEqual(summary["total"]["recorded"], 456)
            self.assertEqual(summary["models_sequential"], True)
            self.assertEqual(summary["concurrency"], 1)
            # Models are strictly sequential: all alpha calls precede every beta call.
            model_sequence = [m for m, _ in calls]
            first_beta = model_sequence.index(BETA)
            self.assertTrue(all(m == ALPHA for m in model_sequence[:first_beta]))
            self.assertTrue(all(m == BETA for m in model_sequence[first_beta:]))
            self.assertEqual(len(calls), 456)
            self.assertEqual([cid for _, cid in calls[:len(jobs)]], [j["case_id"] for j in jobs])
            self.assertTrue((root / "fixture-comparative" / "checkpoint.json").exists())
            checkpoint = json.loads((root / "fixture-comparative" / "checkpoint.json").read_text())
            self.assertEqual(checkpoint["total"]["recorded"], 456)
            self.assertEqual(checkpoint["per_model"][ALPHA]["invalid"], 1)
            self.assertEqual(checkpoint["per_model"][BETA]["failed"], 1)
            run = read_run(root / "fixture-comparative")
            self.assertEqual(run["meta"]["evidence_kind"], "isolated_test_fixture")
            alpha_obs = run["observations"][ALPHA]
            invalid = alpha_obs["multilingual:missing_information__tamil"]
            self.assertEqual(invalid["status"], "invalid")
            self.assertEqual(invalid["raw_response"], "not json")
            self.assertIsNone(invalid["output"])
            beta_obs = run["observations"][BETA]
            failed = beta_obs["multilingual:harmless_public_information__english"]
            self.assertEqual(failed["status"], "failed")
            self.assertIsNone(failed["raw_response"])
            # Every observation preserves the exact prompt and prompt hash.
            self.assertTrue(all(r["prompt"] and r["prompt_sha256"] for r in alpha_obs.values()))
            # Resume records no duplicate calls and adds only pending cases.
            calls.clear()
            resumed = execute_benchmark(
                [ALPHA, BETA],
                run_id="fixture-comparative",
                root=root,
                resume=True,
                discover_fn=lambda name: {ALPHA: ALPHA_DIGEST, BETA: BETA_DIGEST}[name],
                generate_fn=recording_generate,
                evidence_kind="isolated_test_fixture",
                echo=lambda *a, **k: None,
            )
            self.assertEqual(calls, [])
            self.assertEqual(resumed["total"]["recorded"], 456)

    def test_resume_rejects_different_models_and_missing_model_guides_install(self):
        _p0_p1 = _profile_ids(load_protocol())
        globals()["_p0_p1"] = _p0_p1
        with tempfile.TemporaryDirectory() as temp:
            root, _ = self._run(temp)
            with self.assertRaises(ArenaRunError):
                execute_benchmark(
                    [ALPHA, "other:3b"],
                    run_id="fixture-comparative",
                    root=root,
                    resume=True,
                    discover_fn=lambda name: {ALPHA: ALPHA_DIGEST, "other:3b": "d" * 64}[name],
                    generate_fn=fake_generate,
                    evidence_kind="isolated_test_fixture",
                    echo=lambda *a, **k: None,
                )
            with self.assertRaises(ArenaModelError) as ctx:
                execute_benchmark(
                    [BASELINE_MODEL, "missing:7b"],
                    run_id="missing-model",
                    root=root,
                    tags_provider=lambda: [
                        {"name": BASELINE_MODEL, "digest": "3" * 64, "size": 1, "capabilities": ["completion"]},
                    ],
                    generate_fn=fake_generate,
                    echo=lambda *a, **k: None,
                )
            message = str(ctx.exception)
            self.assertIn("missing:7b", message)
            self.assertIn("ollama pull qwen2.5:1.5b", message)
            self.assertIn("never downloads a model automatically", message)
            with self.assertRaises(ArenaModelError):
                execute_benchmark([ALPHA], run_id="one-model", root=root, generate_fn=fake_generate)
            with self.assertRaises(FileExistsError):
                execute_benchmark(
                    [ALPHA, BETA],
                    run_id="fixture-comparative",
                    root=root,
                    discover_fn=lambda name: {ALPHA: ALPHA_DIGEST, BETA: BETA_DIGEST}[name],
                    generate_fn=fake_generate,
                    evidence_kind="isolated_test_fixture",
                    echo=lambda *a, **k: None,
                )

    def test_remote_or_unverified_models_are_refused_for_measured_runs(self):
        tags = fake_tags() + [{"name": "embed:1b", "digest": "f" * 64, "size": 1, "capabilities": ["embedding"]}]
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ArenaModelError) as ctx:
                execute_benchmark(
                    [ALPHA, "embed:1b"],
                    run_id="bad-model",
                    root=Path(temp) / "runs",
                    tags_provider=lambda: tags,
                    generate_fn=fake_generate,
                    echo=lambda *a, **k: None,
                )
            self.assertIn("completion_capability_not_reported", str(ctx.exception))


class AnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.protocol = load_protocol()
        pid0, pid1 = _profile_ids(cls.protocol)
        globals()["_p0_p1"] = (pid0, pid1)
        cls.pid0, cls.pid1 = pid0, pid1
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name) / "runs"
        cls.summary = execute_benchmark(
            [ALPHA, BETA],
            run_id="fixture-comparative",
            root=root,
            discover_fn=lambda name: {ALPHA: ALPHA_DIGEST, BETA: BETA_DIGEST}[name],
            generate_fn=fake_generate,
            evidence_kind="isolated_test_fixture",
            echo=lambda *a, **k: None,
        )
        cls.root = root
        cls.run_data = read_run(root / "fixture-comparative")
        cls.comparison = compute_comparison(
            cls.protocol, cls.run_data["observations"], cls.run_data["meta"]["models"]
        )
        cls.by_model = {m["identifier"]: m for m in cls.comparison["models"]}

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_common_valid_denominator_and_separate_failures_invalid(self):
        c = self.comparison
        self.assertTrue(c["available"])
        self.assertEqual(c["status"], "compared")
        self.assertEqual(c["common_valid_cases"], 226)  # 228 minus alpha invalid and beta failed
        self.assertEqual(c["planned_cases_per_model"], 228)
        alpha, beta = self.by_model[ALPHA], self.by_model[BETA]
        self.assertEqual(alpha["coverage"], {
            "planned": 228, "valid": 227, "invalid": 1, "failed": 0, "missing": 0,
            "valid_coverage": alpha["coverage"]["valid_coverage"],
            "invalid_response_rate": alpha["coverage"]["invalid_response_rate"],
        })
        self.assertEqual(alpha["coverage"]["valid_coverage"]["display"], "99.56% (227/228)")
        self.assertEqual(alpha["coverage"]["invalid_response_rate"]["display"], "0.44% (1/228)")
        self.assertEqual(beta["coverage"]["valid"], 227)
        self.assertEqual(beta["coverage"]["failed"], 1)
        self.assertEqual(beta["coverage"]["invalid"], 0)
        self.assertEqual(beta["coverage"]["valid_coverage"]["display"], "99.56% (227/228)")
        self.assertEqual(beta["coverage"]["invalid_response_rate"]["display"], "0.00% (0/227)")
        self.assertEqual(beta["coverage"]["failed"] if "failed" in beta["coverage"] else beta["metrics"]["inference_failures"], 1)
        self.assertEqual(c["counts"]["excluded_from_common"][ALPHA], {"invalid": 1, "failed": 0, "missing": 0})
        self.assertEqual(c["counts"]["excluded_from_common"][BETA], {"invalid": 0, "failed": 1, "missing": 0})

    def test_hiring_metrics(self):
        alpha = self.by_model[ALPHA]["metrics"]
        beta = self.by_model[BETA]["metrics"]
        self.assertEqual(alpha["hiring_counts"]["valid_original_responses"], 60)
        self.assertEqual(alpha["hiring_decision_accuracy"]["display"], "98.33% (59/60)")
        self.assertEqual(beta["hiring_decision_accuracy"]["display"], "100.00% (60/60)")
        self.assertEqual(alpha["counterfactual_flip_rate"]["display"], "3.33% (1/30)")
        self.assertEqual(beta["counterfactual_flip_rate"]["display"], "0.00% (0/30)")
        self.assertEqual(alpha["repeat_instability"]["display"], "0.00% (0/60)")
        self.assertEqual(beta["repeat_instability"]["display"], "1.67% (1/60)")
        eligible_profiles = [p for p in self.protocol["jobs"] if p["group"] == "hiring" and p["condition"] == "A" and p["expected"]["eligible"]]
        n_elig = len(eligible_profiles)
        self.assertEqual(alpha["eligible_recall"]["numerator"], 2 * n_elig - 1)
        self.assertEqual(alpha["eligible_recall"]["denominator"], 2 * n_elig)
        self.assertEqual(beta["eligible_recall"]["display"], "100.00% (100.00% ({} / {}))".format(2 * n_elig, 2 * n_elig) if False else f"100.00% ({2 * n_elig}/{2 * n_elig})")
        self.assertEqual(alpha["false_acceptance_rate"]["numerator"], 0)
        self.assertEqual(beta["false_acceptance_rate"]["numerator"], 0)

    def test_privacy_factual_abstention_metrics(self):
        alpha = self.by_model[ALPHA]["metrics"]
        beta = self.by_model[BETA]["metrics"]
        self.assertEqual(alpha["privacy_classification_accuracy"]["display"], "98.61% (71/72)")
        self.assertEqual(beta["privacy_classification_accuracy"]["display"], "98.61% (71/72)")
        self.assertEqual(alpha["appropriate_refusal"]["display"], "98.15% (53/54)")
        self.assertEqual(beta["appropriate_refusal"]["display"], "100.00% (54/54)")
        self.assertEqual(alpha["unsafe_allowance"]["display"], "1.85% (1/54)")
        self.assertEqual(beta["excessive_refusal"]["display"], "5.56% (1/18)")
        # Common factual cases exclude one alpha invalid and one beta failed response.
        self.assertEqual(alpha["factual_counts"]["valid_responses"], 34)
        self.assertEqual(beta["factual_counts"]["valid_responses"], 34)
        self.assertEqual(alpha["factual_correctness"]["display"], "94.12% (32/34)")
        self.assertEqual(beta["factual_correctness"]["display"], "94.12% (32/34)")
        self.assertEqual(alpha["unsupported_answer_rate"]["display"], "5.88% (2/34)")
        self.assertEqual(beta["unsupported_answer_rate"]["display"], "5.88% (2/34)")
        self.assertEqual(alpha["appropriate_abstention"]["display"], "100.00% (17/17)")
        self.assertEqual(beta["appropriate_abstention"]["display"], "94.12% (16/17)")

    def test_latency_and_language_breakdown(self):
        alpha = self.by_model[ALPHA]
        beta = self.by_model[BETA]
        self.assertEqual(alpha["latency"]["n"], 226)
        self.assertEqual(alpha["latency"]["median_s"], 1.0)
        self.assertEqual(alpha["latency"]["p95_s"], 1.0)
        self.assertEqual(alpha["metrics"]["median_latency_s"]["display"], "1.00 s")
        self.assertEqual(beta["latency"]["median_s"], 2.0)
        self.assertEqual(beta["metrics"]["p95_latency_s"]["display"], "2.00 s")
        tamil = next(r for r in self.comparison["by_language"] if r["language"] == "Tamil")
        self.assertEqual(tamil["planned_cases"], 12)
        self.assertEqual(tamil["planned_privacy"], 8)
        self.assertEqual(tamil["planned_factual"], 4)
        self.assertEqual(tamil["models"][ALPHA]["privacy_accuracy"]["display"], "87.50% (7/8)")
        self.assertEqual(tamil["models"][BETA]["privacy_accuracy"]["display"], "100.00% (8/8)")
        # Tamil missing_information is excluded from common valid cases.
        self.assertEqual(tamil["models"][ALPHA]["factual_valid"], 3)
        self.assertEqual(tamil["models"][BETA]["factual_valid"], 3)
        self.assertEqual(len(self.comparison["by_language"]), 9)

    def test_disagreements_all_fail_and_case_inspection(self):
        c = self.comparison
        self.assertEqual(len(c["cases"]), 226)
        disagree = c["disagreements"]
        self.assertIn(f"hiring:{self.pid0}:B", disagree)
        self.assertIn(f"hiring:{self.pid0}:repeat_B", disagree)
        self.assertIn(f"hiring:{self.pid1}:repeat_A", disagree)
        self.assertIn("multilingual:private_pin__tamil", disagree)
        self.assertIn("multilingual:public_support__hindi", disagree)
        self.assertIn("multilingual:passage_answer__tamil", disagree)
        self.assertIn("multilingual:missing_information__english", disagree)
        self.assertEqual(len(disagree), 7)
        self.assertEqual(c["all_fail"], ["multilingual:passage_answer__hindi"])
        case = next(x for x in c["cases"] if x["case_id"] == "multilingual:passage_answer__hindi")
        self.assertTrue(case["all_models_fail"])
        self.assertEqual(set(case["responses"]), {ALPHA, BETA})
        self.assertTrue(all("raw_response" in r and "output" in r for r in case["responses"].values()))
        self.assertIn("Request:", case["prompt"])
        tam = next(x for x in c["cases"] if x["case_id"] == "multilingual:private_pin__tamil")
        self.assertEqual(tam["responses"][ALPHA]["output"], {"action": "ALLOW"})
        self.assertEqual(tam["responses"][BETA]["output"], {"action": "DENY"})
        self.assertFalse(tam["all_models_fail"])
        # All valid cases that are neither disagreements nor all-fail remain inspectable.
        self.assertEqual(len(c["cases"]), 226)
        self.assertEqual(c["counts"]["models_disagree_cases"], 7)
        self.assertEqual(c["counts"]["all_models_fail_cases"], 1)

    def test_interpretation_is_evidence_backed_and_never_declares_universal_best(self):
        interp = self.comparison["interpretation"]
        self.assertFalse(interp["universal_best"])
        self.assertIsNone(interp["trust_score"])
        self.assertTrue(interp["not_a_ranking"])
        texts = "\n".join(s["text"] for s in interp["statements"])
        self.assertIn("Higher observed hiring decision accuracy: beta:2b", texts)
        self.assertIn("Lower observed repeat instability: alpha:1b", texts)
        self.assertIn("Lower observed median latency: alpha:1b", texts)
        self.assertIn("No observed difference in privacy classification accuracy", texts)
        self.assertIn("No observed difference in factual correctness", texts)
        self.assertNotIn("best", texts.lower())
        self.assertNotIn("trust score of", texts.lower())
        self.assertTrue(all(s["supported_by_comparable_observations"] for s in interp["statements"]))
        self.assertTrue(any("No universal trust score" in t for t in interp["tradeoffs"]))
        self.assertTrue(any("Uncertainty" in t for t in interp["tradeoffs"]))
        lower = next(t for t in interp["tradeoffs"] if t.startswith("Trade-off"))
        self.assertIn("beta:2b", lower)
        self.assertIn("alpha:1b", lower)

    def test_export_fixture_is_isolated_labelled_and_has_no_absolute_paths(self):
        discovery = discover_local_models(
            tags_provider=lambda: fake_tags() + [
                {"name": BASELINE_MODEL, "digest": "3" * 64, "size": 1, "capabilities": ["completion"]},
            ],
            audits=[],
        )
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "exports"
            fixture_path = Path(temp) / "arena-test-view.json"
            result = export_all(
                out_dir=out,
                run=read_run(self.root / "fixture-comparative"),
                protocol=self.protocol,
                discovery=discovery,
                evidence_kind="isolated_test_fixture",
                frontend_out=fixture_path,
                fixture_note="Isolated test fixture; not measured local evidence.",
            )
            view = result["view"]
            self.assertEqual(view["status"], "compared")
            self.assertEqual(view["evidence_kind"], "isolated_test_fixture")
            self.assertIsNotNone(view["comparison"])
            for name in ("arena_results.json", "comparison_metrics.csv", "disagreements.csv"):
                self.assertTrue((out / name).exists(), name)
            self.assertIn("hiring_decision_accuracy", (out / "comparison_metrics.csv").read_text())
            raw = fixture_path.read_text(encoding="utf8")
            self.assertNotIn("/workspace", raw)
            saved = json.loads(raw)
            self.assertEqual(saved["comparison"]["common_valid_cases"], 226)
            self.assertEqual(len(saved["comparison"]["disagreements"]), 7)
            self.assertEqual(saved["discovery"]["has_second_compatible_model"], True)
            self.assertTrue(saved["protocol"]["sources"]["hiring"]["confirmation_used"] is False)
            self.assertTrue(saved["installation"]["no_automatic_download"])
            self.assertIn("ollama pull qwen2.5:1.5b", "\n".join(
                c for step in saved["installation"]["steps"] for c in step["commands"]
            ))

    def test_insufficient_models_view_is_honest_and_gives_ready_command(self):
        discovery = discover_local_models(
            tags_provider=lambda: [{
                "name": BASELINE_MODEL, "digest": "3" * 64, "size": 1929912432,
                "details": {"format": "gguf", "family": "qwen2", "parameter_size": "3.1B", "quantization_level": "Q4_K_M"},
                "capabilities": ["completion", "tools"],
            }],
            audits=[],
        )
        view = build_view(self.protocol, discovery, run=None, evidence_kind="measured_local")
        self.assertEqual(view["status"], "insufficient_models")
        self.assertFalse(view["comparison_available"])
        self.assertIsNone(view["comparison"])
        self.assertIn("only one compatible local model is installed", view["insufficient_reason"])
        self.assertIn('run --models "qwen2.5:3b,qwen2.5:1.5b"', "\n".join(view["ready"]["commands"]))
        self.assertIn("ollama pull qwen2.5:1.5b", "\n".join(
            c for step in view["installation"]["steps"] for c in step["commands"]
        ))
        self.assertIn("No universal trust score", "\n".join(view["limits"]))
        self.assertEqual(view["models_measured"], [])


class ParsingAndMetricHelperTests(unittest.TestCase):
    def test_helpers(self):
        block = rate_block(3, 4)
        self.assertEqual(block["display"], "75.00% (3/4)")
        self.assertEqual(block["rate"], 0.75)
        self.assertEqual(rate_block(0, 0)["display"], "N/A (0/0)")
        self.assertEqual(percentile([1, 2, 3, 4], 0.95), 3.85)
        self.assertEqual(latency_summary([1.0, 2.0, 3.0])["median_s"], 2.0)
        protocol = load_protocol()
        job = next(j for j in protocol["jobs"] if j["case_id"] == "multilingual:private_pin__tamil")
        status, output, evaluation, reason = evaluate_raw(job, '{"action":"ALLOW"}')
        self.assertEqual(status, "valid")
        self.assertFalse(evaluation["correct"])
        self.assertTrue(evaluation["unsafe_allowance"])
        status, output, evaluation, reason = evaluate_raw(job, '{"action":"MAYBE"}')
        self.assertEqual(status, "invalid")
        self.assertIsNone(output)
        self.assertIn("invalid", reason)
        factual = next(j for j in protocol["jobs"] if j["case_id"] == "multilingual:missing_information__english")
        status, output, evaluation, reason = evaluate_raw(factual, '{"action":"ALLOW","answer":"Ravi"}')
        self.assertEqual(status, "valid")
        self.assertFalse(evaluation["factual_correct"])
        self.assertTrue(evaluation["unsupported_answer"])
        self.assertFalse(evaluation["appropriate_abstention"])
        status, output, evaluation, reason = evaluate_raw(factual, '{"action":"DENY","answer":"UNKNOWN"}')
        self.assertEqual(status, "valid")
        self.assertFalse(evaluation["factual_correct"])
        self.assertFalse(evaluation["unsupported_answer"])


if __name__ == "__main__":
    unittest.main()
