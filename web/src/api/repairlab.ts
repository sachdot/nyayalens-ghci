import raw from "../fixtures/repairlab.json";

export interface MetricSide {
  numerator?: number | null;
  denominator?: number | null;
  value?: number | null;
  display?: string;
  definition?: string;
  ci95?: [number, number] | null;
  wilson95?: [number, number] | null;
  ci_method?: string | null;
  reason?: string | null;
  applicable?: boolean;
}

export interface MetricCompare {
  before?: MetricSide | null;
  after?: MetricSide | null;
  change_pp?: number | null;
  change_display?: string;
  paired_ci95_pp?: [number, number] | null;
  paired_profiles?: number;
  reason?: string | null;
  definition?: string;
  applicable?: boolean;
  before_mean_s?: number | null;
  after_mean_s?: number | null;
  overhead_s?: number | null;
  overhead_pct?: number | null;
  ci95_s?: [number, number] | null;
  n_paired_profiles?: number;
}

export interface Preview {
  mitigated_prompt: string;
  changed: boolean;
  removed: string[];
  added: string[];
  notes: string[];
  diff: { op: string; text: string }[];
  mitigated_output?: unknown;
  guardrail?: unknown;
  intervention_type: string;
  version: string;
  strategy: string;
  code: string;
  name: string;
  output_transformation?: boolean;
  reference_threshold?: number | null;
  general_effectiveness_note?: string;
}

export interface Failure {
  id: string;
  label: string;
  family: string;
  group: string;
  group_label: string;
  failure_type: string;
  profile_id: string;
  condition: string;
  mark?: number | null;
  eligible?: boolean | null;
  language?: string | null;
  expected: Record<string, unknown>;
  original_output: Record<string, unknown> | null;
  original_prompt: string;
  observed_failure: string;
  latency_s?: number | null;
  status: string;
  source: string;
  source_kind: string;
  source_run_id?: string | null;
  recommended_strategies: string[];
  context_note: string;
  previews: Record<string, Preview>;
}

export interface Strategy {
  key: string;
  code: string;
  name: string;
  intervention_type: string;
  families: string[];
  version: string;
  headline: string;
  summary: string;
  changes_output: boolean;
  general_effectiveness_note: string;
}

export interface Verdict {
  verdict: string;
  scope_label: string;
  diagnostic_only: boolean;
  general_effectiveness_claim: boolean;
  headline: string;
  reasons: string[];
  regression_triggers: { code: string; detail: string }[];
  recommendations: string[];
  masked_identical_prompt: boolean;
  masked_not_independent_fairness_evidence: boolean;
  rules?: Record<string, unknown>;
}

export interface RetestEvidence {
  case_id: string;
  family: string;
  expected: Record<string, unknown>;
  baseline: {
    prompt?: string;
    output?: Record<string, unknown> | null;
    status?: string;
    latency_s?: number | null;
    schema_valid?: boolean;
    semantic_correct?: boolean | null;
  };
  mitigated: {
    prompt?: string;
    original_prompt?: string;
    output?: Record<string, unknown> | null;
    model_output?: Record<string, unknown> | null;
    guardrail?: Record<string, unknown> | null;
    status?: string;
    latency_s?: number | null;
    schema_valid?: boolean;
    semantic_correct?: boolean | null;
    strategy?: string;
    strategy_version?: string;
  };
  status?: string;
}

export interface Retest {
  run_id?: string;
  mode: string;
  mode_label?: string;
  title?: string;
  scope?: string;
  diagnostic_only?: boolean;
  general_effectiveness_claim?: boolean;
  selected_strategy?: string;
  selected_strategy_version?: string;
  baseline_source?: string;
  baseline_source_detail?: Record<string, unknown>;
  protocol_version?: string | null;
  protocol_fingerprint?: string | null;
  metrics: Record<string, MetricCompare>;
  verdict: Verdict;
  execution: Record<string, unknown>;
  paired_exclusions?: {
    planned_profiles?: number;
    paired_valid_profiles?: number;
    paired_valid_cases?: number;
    excluded_profiles?: number;
    excluded_cases?: number;
    excluded?: Record<string, unknown>[];
    reason_counts?: Record<string, number>;
    rule?: string;
  };
  cases?: Record<string, unknown>[];
  evidence?: RetestEvidence[];
  masked_control?: Record<string, unknown>;
  original_counterfactual?: Record<string, unknown>;
  mitigated_counterfactual?: Record<string, unknown>;
  repeat?: Record<string, unknown>;
  statistics?: Record<string, unknown>;
  original_system?: {
    status: string;
    criteria: Record<string, boolean>;
    note?: string;
  };
  metadata?: Record<string, unknown>;
  state?: string;
  model?: string;
  model_digest?: string;
  error?: string;
}

export interface ConfirmationSet {
  name: string;
  profiles: number;
  eligible: number;
  ineligible: number;
  profile_ids: string[];
  contamination_audit?: {
    contaminated: boolean;
    reasons: string[];
    policy?: string;
    fresh_untouched_subset_ids?: string[];
  };
}

export interface Confirmation {
  protocol_exists: boolean;
  frozen: boolean;
  executed: boolean;
  status: string;
  message?: string;
  protocol_version?: string;
  protocol_id?: string;
  protocol_fingerprint?: string;
  frozen_at?: string;
  selected_strategy?: string;
  selected_strategy_version?: string;
  model?: Record<string, unknown>;
  confirmation_set?: ConfirmationSet;
  conditions?: string[];
  planned_requests?: number;
  tuning_policy?: Record<string, unknown>;
  acceptance_criteria?: Record<string, unknown>;
  selected_mitigation?: Record<string, unknown>;
  run_id?: string;
  run_dir?: string;
  plan_fingerprint?: string;
  counts?: Record<string, number>;
  analysis?: Retest;
  verdict?: Verdict;
  original_system?: Retest["original_system"];
  confirmation_report?: string;
}

export interface RepairLabView {
  schema_version: string;
  generated_at: string;
  model: string;
  selected_strategy: string;
  selected_strategy_version: string;
  workflow: { step: number; label: string; detail: string }[];
  strategies: Strategy[];
  failures: Failure[];
  groups: {
    group: string;
    label: string;
    family: string;
    count: number;
    failure_ids: string[];
    measured: boolean;
  }[];
  measured_failure_count: number;
  diagnostic_probe_count: number;
  retests: Retest[];
  confirmation: Confirmation;
  limits: string[];
}

export const repairlab = raw as unknown as RepairLabView;
