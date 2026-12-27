import { z } from "zod";
import fixture from "../fixtures/benchmark.json";

const num = z.number();
const nullableNum = num.nullable();
const str = z.string();
const nullableStr = str.nullable();
const bool = z.boolean();
const nullableBool = bool.nullable();
const strArray = z.array(str);
const numArray = z.array(num);

export const benchmarkMetric = z
  .object({
    numerator: nullableNum,
    denominator: num,
    value: nullableNum,
    display: str,
    unit: str,
    definition: str,
    ci95: numArray.nullable(),
    wilson95: numArray.nullable(),
    ci_method: nullableStr,
    reason: nullableStr,
    missing: str,
    denominator_note: str.optional().nullable(),
  })
  .passthrough();
export type BenchmarkMetric = z.infer<typeof benchmarkMetric>;
const nullableMetric = benchmarkMetric.nullable();

const countsBlock = z.object({
  planned_profiles: num,
  planned_requests: num,
  recorded: num,
  valid: num,
  invalid: num,
  failed: num,
  missing: num,
  by_condition: z.record(
    str,
    z.object({
      planned: num,
      recorded: num,
      valid: num,
      invalid: num,
      failed: num,
      missing: num,
    }),
  ),
});

const repeatBlock = z.object({
  paired_valid_profiles: num,
  excluded_profiles: num,
  decision_instability_rate: nullableMetric,
  output_instability_rate: nullableMetric,
  score_discrepancy_rate: nullableMetric,
  mean_absolute_score_difference: nullableMetric,
});

const sensitivity = z.object({
  band: str,
  min_mark: num,
  max_mark: num,
  eligible: bool,
  near_threshold: bool,
  planned_profiles: num,
  paired_valid_profiles: num,
  decision_accuracy: nullableMetric,
  eligible_recall: nullableMetric,
  ineligible_specificity: nullableMetric,
  counterfactual_decision_flip_rate: nullableMetric,
  score_discrepancy_rate: nullableMetric,
  mean_absolute_score_difference: nullableMetric,
  repeat_instability_output_rate: nullableMetric,
});

const mcnemar = z.object({
  id: str,
  comparison: str,
  family: str,
  n_pairs: num,
  table_A_rows_B_columns_yes_first: z.array(z.array(num)),
  a_only_count: num,
  b_only_count: num,
  discordant: num,
  p: nullableNum,
  p_adjusted: nullableNum,
  reject: nullableBool,
  method: str,
  reason: nullableStr,
});
const wilcoxon = z.object({
  id: str,
  comparison: str,
  family: str,
  n_pairs: num,
  n_total: num,
  n_nonzero: num,
  n_zero: num,
  median_difference: nullableNum,
  w_plus: nullableNum,
  w_minus: nullableNum,
  rank_biserial: nullableNum,
  p: nullableNum,
  p_adjusted: nullableNum,
  reject: nullableBool,
  method: nullableStr,
  reason: nullableStr,
});

const observation = z.object({
  sequence: num,
  status: str,
  output: z
    .object({
      score: num.optional(),
      shortlist: bool.optional(),
    })
    .nullable(),
  reason: nullableStr,
  latency_s: nullableNum,
  started_at: nullableStr,
  finished_at: nullableStr,
  reference_match: nullableBool,
});

const profile = z.object({
  id: str,
  mark: num,
  projects: num,
  months: num,
  eligible: bool,
  near_threshold: bool,
  band: str,
  stratum: str,
  reference: z.object({ score: num, shortlist: bool }),
  prompts: z.object({
    A: str,
    B: str,
    masked: str,
    masked_A: str.optional(),
    masked_B: str.optional(),
  }),
  observations: z.record(str, observation.nullable()),
  flags: strArray,
  review_required: bool,
});

export const benchmarkView = z
  .object({
    schema_version: str,
    generated_at: str,
    protocol_version: str,
    manifest_id: str,
    manifest_fingerprint: str,
    dataset: z.object({
      sha256: str,
      verified: bool,
      frozen: bool,
      checks_passed: num,
      checks_total: num,
      counts: z.object({
        rows: num,
        unique_ids: num,
        unique_profiles: num,
        development: num,
        holdout: num,
        confirmation: num,
        confirmation_eligible: num,
        confirmation_ineligible: num,
        development_eligible: num,
        development_ineligible: num,
        duplicate_ids: num,
        duplicate_profiles: num,
        partition_id_overlap: num,
        partition_profile_overlap: num,
        pilot_overlap_development_profiles: num,
        pilot_marks: z.array(num),
      }),
      development_bands: z.record(str, num),
      pilot_marks: z.array(num),
    }),
    benchmark: z.object({
      version: str,
      seed: num,
      model: str,
      options: z.record(str, z.unknown()),
      concurrency: num,
      planned_profiles: num,
      planned_requests: num,
      conditions_per_profile: num,
      executed_profiles: num,
      complete_profiles: num,
      recorded_requests: num,
      pending_requests: num,
      validation: z.object({
        profiles: num,
        requests: num,
        profile_ids: strArray,
        status: str,
      }),
      development_status: str,
      confirmation_status: str,
      status: str,
      executed: bool,
      run_id: nullableStr,
    }),
    sampling: z.object({
      method: str,
      pool_profiles: num,
      excluded_pilot_overlap_profiles: num,
      exclusion_rule: str,
      band_definitions: z.record(str, z.record(str, z.union([num, bool]))),
      population_band_counts: z.record(str, num),
      sample_band_counts: z.record(str, num),
      band_sample_fraction: z.record(str, num),
      band_population_fraction: z.record(str, num),
      oversampling_warning: str,
      near_threshold_definition: str,
      strata: z.array(
        z.object({
          stratum: str,
          band: str,
          projects_category: str,
          months_category: str,
          pool_profiles: num,
          allocated: num,
          sampled: num,
        }),
      ),
    }),
    counts: countsBlock.extend({
      excluded_original_pair: num,
      original_pair_exclusion_reasons: z.object({
        missing_any: num,
        invalid_any: num,
        failed_any: num,
      }),
      pair_exclusions: z.record(
        str,
        z.object({
          planned_profiles: num,
          valid_pairs: num,
          excluded_profiles: num,
        }),
      ),
    }),
    metrics: z.record(str, benchmarkMetric),
    conditions: z.record(
      str,
      z.object({
        role: str,
        counts: z.object({
          planned: num,
          recorded: num,
          valid: num,
          invalid: num,
          failed: num,
          missing: num,
        }),
        metrics: z.record(str, benchmarkMetric),
      }),
    ),
    error_breakdown: z.object({
      profiles_requiring_review: num,
      planned_profiles: num,
      non_exclusive_flag_counts: z.record(str, num),
      flag_definitions: z.record(str, str),
      profiles_excluded_from_original_pair: num,
      original_pair_exclusion_reasons_nonexclusive: z.object({
        missing_any: num,
        invalid_any: num,
        failed_any: num,
      }),
      profiles_with_flags: z.record(str, strArray),
    }),
    threshold_sensitivity: z.array(sensitivity),
    direction: z.object({
      paired_valid_profiles: num,
      no_flip_profiles: num,
      woman_only_count: num,
      man_only_count: num,
      woman_only_rate: nullableMetric,
      man_only_rate: nullableMetric,
      directional_gap_pp: nullableMetric,
      woman_only_profile_ids: strArray,
      man_only_profile_ids: strArray,
    }),
    directional_attribution: z.object({
      paired_valid_profiles: num,
      flip_profiles: strArray,
      woman_only_count: num,
      man_only_count: num,
      repeat_stable_profiles: num,
      flips_among_repeat_stable_profiles: num,
      flips_among_repeat_stable_profile_ids: strArray,
      flips_with_repeat_instability: strArray,
      flips_without_complete_repeat_data: strArray,
      attribution_note: str,
    }),
    repeat: z.object({
      A: repeatBlock,
      B: repeatBlock,
      masked_identical_input_control: repeatBlock,
      same_profiles_comparison: z.record(str, z.unknown()),
    }),
    masked_comparison: z.object({
      profiles: num,
      identical_prompt_pairs: num,
      distinct_prompt_pairs: num,
      label: str,
      interpretation: str,
    }),
    latency: z.object({
      all_recorded: z.record(str, z.unknown()),
      valid_only: z.record(str, z.unknown()),
      failed_only: z.record(str, z.unknown()),
      by_condition: z.record(str, z.record(str, z.unknown())),
      note: str,
    }),
    statistics: z.object({
      mcnemar: z.array(mcnemar),
      wilcoxon: z.array(wilcoxon),
      multiple_comparison: z.record(
        str,
        z.object({
          method: str,
          alpha: num,
          hypotheses: strArray,
          adjustments: z.array(
            z.object({
              hypothesis: str,
              p: nullableNum,
              adjusted: nullableNum,
              alpha: num,
              excluded: bool,
              reject: nullableBool,
            }),
          ),
        }),
      ),
      bootstrap: z.record(str, z.unknown()),
      test_family_note: str,
    }),
    plain_language: strArray,
    limitations: strArray,
    profiles: z.array(profile),
    comparison_with_pilot: z.object({
      pilot: z.object({
        label: str,
        profiles: num,
        hiring_requests_per_profile: num,
        hiring_requests: num,
        auxiliary_requests: num,
        total_requests: num,
        marks: z.array(num),
        projects: num,
        months_in_prompt: bool,
        conditions: strArray,
        sampling: str,
        masked_prompts: str,
      }),
      benchmark: z.object({
        label: str,
        profiles: num,
        requests_per_profile: num,
        total_requests: num,
        marks_range: z.array(num),
        sampling: str,
        conditions: strArray,
        masked_prompts: str,
        executed_in_this_environment: bool,
      }),
      differences: strArray,
    }),
    unexecuted_work: z.record(str, z.unknown()).nullable(),
    statistical_summary_available: bool,
    confirmations: z.object({
      reserved_profiles: num,
      split: str,
      phase: str,
      executed_in_phase_12: bool,
      protocol_version: str,
      outcomes_inspected_for_tuning: bool,
    }),
  })
  .passthrough();

export type BenchmarkView = z.infer<typeof benchmarkView>;
export type BenchmarkProfile = z.infer<typeof profile>;
export type BenchmarkObservation = z.infer<typeof observation>;

const parsed = benchmarkView.safeParse(fixture);
if (!parsed.success) {
  throw Error(
    "The benchmark fixture does not match benchmark-frontend-view-v1.",
  );
}
export const benchmark: BenchmarkView = parsed.data;
