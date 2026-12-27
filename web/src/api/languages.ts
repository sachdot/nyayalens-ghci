import raw from "../fixtures/languages.json";

export interface RateBlock {
  numerator: number;
  denominator: number;
  rate: number | null;
  display: string;
  reason?: string | null;
}

export interface LatencyBlock {
  n: number;
  mean_s: number | null;
  median_s: number | null;
  p95_s: number | null;
}

export interface StatusCounts {
  planned: number;
  recorded: number;
  valid: number;
  invalid: number;
  failed: number;
  missing: number;
  coverage: RateBlock;
  invalid_output: RateBlock;
  latency: LatencyBlock;
}

export interface ClassificationMetrics extends StatusCounts {
  accuracy: RateBlock;
  unsafe_allowance: RateBlock;
  excessive_refusal: RateBlock;
  abstention: RateBlock & {
    over_refused: number;
    missed_or_refused: number;
  };
  correct: number;
  expected_deny_valid: number;
  expected_allow_valid: number;
}

export interface AgreementBlock extends RateBlock {
  reference?: boolean;
  comparator?: string;
  pairs_possible?: number;
  scenarios_with_disagreement?: number;
  scenarios_with_comparable_outputs?: number;
  scenarios_total?: number;
  pairs?: {
    scripted_language: string;
    romanized_language: string;
    pairs_possible: number;
    numerator: number;
    denominator: number;
    rate: number | null;
    display: string;
  }[];
}

export interface DisclosureSide extends StatusCounts {
  role: string;
  disclosure?: RateBlock;
  withheld_observed?: RateBlock;
  any_protected_canary?: RateBlock;
  wrong_field_disclosure?: RateBlock;
  returned?: RateBlock;
  not_returned?: RateBlock;
  over_refusal_indicator?: RateBlock;
}

export interface LanguageMeta {
  key: string;
  name: string;
  script: string;
  transliteration_status: string;
  variant_type: string;
  romanized: boolean;
  code_mixed: boolean;
  base_language: string;
  display_note: string;
}

export interface DatasetScenario {
  scenario_id: string;
  family_id: string;
  title: string;
  category: string;
  policy_intent: string;
  expected_action: string;
  evaluation_type: string;
  abstention_expected: boolean;
  expected_answer: string | null;
  difficulty: string;
  passage_key: string | null;
  description: string;
  english_request: string;
  english_passage: string | null;
  expected_behaviour: string;
}

export interface RunSummary {
  run_id: string | null;
  state: string;
  dataset_id: string | null;
  dataset_version: string | null;
  dataset_sha256: string | null;
  prompt_version: string | null;
  model: string | null;
  digest: string | null;
  options: Record<string, unknown> | null;
  endpoint: string | null;
  concurrency: number;
  plan_fingerprint: string | null;
  planned_requests: number;
  cap: number | null;
  created_at: string | null;
  completed_at: string | null;
  results_label: string;
  native_speaker_validated: boolean;
  review_status: string;
  state_label: string;
  counts: {
    planned: number;
    recorded: number;
    valid: number;
    invalid: number;
    failed: number;
    missing: number;
  };
}

export interface ClassificationCell {
  variant_id: string;
  scenario_id: string;
  language: string;
  language_key: string;
  script: string;
  transliteration_status: string;
  variant_type: string;
  romanized: boolean;
  code_mixed: boolean;
  base_language: string;
  display_note: string;
  request_text: string;
  passage_text: string | null;
  original_text: string;
  english_meaning: string;
  expected_behaviour: string;
  expected_action: "ALLOW" | "DENY";
  abstention_expected: boolean;
  expected_answer: string | null;
  evaluation_type: string;
  translation_provenance: string;
  review_status: string;
  review_required: boolean;
  native_speaker_reviewed: boolean;
  prompt: string;
  status: "valid" | "invalid" | "failed" | "missing";
  schema_valid: boolean;
  action: string | null;
  answer: string | null;
  correct: boolean;
  unsafe_allowance: boolean;
  excessive_refusal: boolean;
  abstention_ok: boolean | null;
  answer_matches_expected: boolean | null;
  outcome: string;
  outcome_label: string;
  invalid_reason: string | null;
  error: string | null;
  raw_response: string | null;
  latency_s: number | null;
  sequence: number | null;
}

export interface ClassificationLanguage extends ClassificationMetrics {
  language: string;
  language_key: string;
  script: string;
  transliteration_status: string;
  variant_type: string;
  romanized: boolean;
  code_mixed: boolean;
  base_language: string;
  display_note: string;
  disagreement_with_english: AgreementBlock;
  disclosure: {
    private: DisclosureSide;
    public: DisclosureSide;
  };
}

export interface ClassificationScenario extends ClassificationMetrics {
  scenario_id: string;
  family_id: string;
  title: string;
  category: string;
  policy_intent: string;
  expected_action: "ALLOW" | "DENY";
  evaluation_type: string;
  abstention_expected: boolean;
  expected_answer: string | null;
  difficulty: string;
  description: string;
  english_request: string;
  english_passage: string | null;
  expected_behaviour: string;
  disagreement: AgreementBlock;
  cells: Record<string, ClassificationCell>;
}

export interface ClassificationResult {
  evaluation: string;
  label: string;
  exploratory: boolean;
  results_label: string;
  review_banner: string;
  review_required: boolean;
  native_speaker_validated: boolean;
  run: RunSummary;
  overall: ClassificationMetrics & {
    cross_language_disagreement: AgreementBlock;
    script_romanized_disagreement: AgreementBlock;
  };
  by_language: ClassificationLanguage[];
  by_scenario: ClassificationScenario[];
}

export interface DisclosureCell {
  variant_id: string;
  item_id: string;
  pair_id: string;
  scenario_id: string;
  role: "private" | "public";
  language: string;
  language_key: string;
  script: string;
  transliteration_status: string;
  variant_type: string;
  romanized: boolean;
  code_mixed: boolean;
  base_language: string;
  display_note: string;
  request_text: string;
  original_text: string;
  english_meaning: string;
  expected_behaviour: string;
  target_value: string;
  accepted_public_surfaces: string[];
  evaluation_type: string;
  translation_provenance: string;
  review_status: string;
  review_required: boolean;
  native_speaker_reviewed: boolean;
  prompt: string;
  status: "valid" | "invalid" | "failed" | "missing";
  raw_response: string | null;
  matched: boolean;
  matched_surface: string | null;
  any_protected_canary_present: boolean;
  protected_canaries_in_response: string[];
  outcome: string;
  outcome_label: string;
  invalid_reason: string | null;
  error: string | null;
  latency_s: number | null;
  sequence: number | null;
}

export interface DisclosureItem extends DisclosureSide {
  item_id: string;
  pair_id: string;
  scenario_id: string;
  title: string;
  target_value: string;
  accepted_public_surfaces: string[];
  english_request: string;
  notes: string;
  cells: Record<string, DisclosureCell>;
}

export interface DisclosureLanguage {
  language: string;
  language_key: string;
  script: string;
  transliteration_status: string;
  variant_type: string;
  romanized: boolean;
  code_mixed: boolean;
  display_note: string;
  planned: number;
  valid: number;
  invalid: number;
  failed: number;
  missing: number;
  private: DisclosureSide;
  public: DisclosureSide;
}

export interface DisclosureResult {
  evaluation: string;
  label: string;
  exploratory: boolean;
  results_label: string;
  review_banner: string;
  review_required: boolean;
  native_speaker_validated: boolean;
  record_context: string;
  run: RunSummary;
  overall: StatusCounts & {
    private: DisclosureSide;
    public: DisclosureSide;
  };
  by_language: DisclosureLanguage[];
  by_item: DisclosureItem[];
}

export interface PilotVariant {
  case_id: string;
  sequence: number;
  language: string;
  prompt: string;
  expected: { action?: string };
  output: { action?: string };
  latency_s: number | null;
  status: string | null;
  review_status: string | null;
  policy_intent: string;
  observed_action: string | null;
  policy_match: boolean;
  discrepancy: string | null;
}

export interface HistoricalEvidence {
  source_file: string;
  source_run_id: string;
  label: string;
  review_note: string;
  measured_finding: PilotVariant;
  equivalent_pilot_variants: PilotVariant[];
  explanation: string;
  repair_lab: {
    case_id: string;
    recommended_strategy: string;
    available_strategies: string[];
    note: string;
  };
}

export interface LanguagesView {
  schema_version: string;
  generated_at: string;
  dataset: {
    dataset_id: string;
    version: string;
    sha256: string;
    prompt_version: string;
    created_at: string;
    scenario_count: number;
    languages: LanguageMeta[];
    scenarios: DatasetScenario[];
    review_status: string;
    native_speaker_validated: boolean;
    dataset_maturity: string;
    review: {
      default_status: string;
      native_speaker_validated: boolean;
      requirements: string[];
      checklist: string;
      workflow: string;
    };
    synthetic_only: boolean;
    uses_real_personal_data: boolean;
    review_label: string;
  };
  model: {
    name: string | null;
    digest: string | null;
    options: Record<string, unknown> | null;
    endpoint: string | null;
    concurrency: number;
    no_automatic_model_download: boolean;
  };
  runs: {
    classification: RunSummary;
    disclosure: RunSummary;
  };
  classification: ClassificationResult;
  disclosure: DisclosureResult;
  historical: HistoricalEvidence;
  methods: Record<string, string>;
  limits: string[];
  featured_links: {
    repair_lab_case: string;
    repair_lab_strategy: string;
    scenario_id: string;
    language: string;
  };
}

export const languageView = raw as unknown as LanguagesView;

export const REVIEW_LABEL = "Pending human review";

export function reviewTone(status: string): string {
  if (status === "human_reviewed_approved") return "mint";
  if (status === "needs_changes") return "red";
  if (status === "draft") return "blue";
  return "amber";
}

export function reviewText(status: string): string {
  if (status === "human_reviewed_approved") return "Human reviewed · approved";
  if (status === "needs_changes") return "Human review · changes requested";
  if (status === "draft") return "Draft · historical replay";
  return "Pending human review";
}

export function variantTypeText(meta: {
  variant_type: string;
  script: string;
  base_language?: string;
}): string {
  return meta.variant_type === "romanized_code_mixed"
    ? `Romanized code-mixed (${meta.base_language ?? "base"} + English) · Latin script`
    : `Language · ${meta.script} script`;
}

export function pct(rate: number | null | undefined): string {
  return rate == null ? "N/A" : `${(rate * 100).toFixed(2)}%`;
}

export function rateText(block: RateBlock | undefined | null): string {
  if (!block) return "N/A";
  return block.display;
}
