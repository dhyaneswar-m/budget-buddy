/**
 * Typed API helpers for Phase 3 Explainable ML, Feedback Rules, and Model Report.
 */

import { apiFetch } from "./api";

export interface ExplanationComponent {
  label: string;
  value: number;
  direction: "positive" | "negative" | "neutral";
  highlight_span: [number, number] | null;
}

export interface EvidenceItem {
  type: string;
  label: string;
  ref_id: string | null;
}

export interface ExplanationPayload {
  method: string;
  headline: string;
  formula: string;
  confidence: "high" | "medium" | "low";
  confidence_score: number;
  data_sufficiency: "sufficient" | "limited" | "insufficient";
  unit: string;
  total_value: number;
  components: ExplanationComponent[];
  evidence: EvidenceItem[];
  caveats: string[];
  suggested_category_slug?: string | null;
  calibrated_probabilities?: Record<string, number>;
}

export interface SuggestCategoryResponse {
  category_id: string;
  category_slug: string;
  category_name: string;
  category_color: string;
  suggested_category_slug: string | null;
  suggested_category_name: string | null;
  source: string;
  confidence: number;
  confidence_band: "high" | "medium" | "low";
  needs_review: boolean;
  explanation: ExplanationPayload;
}

export interface MerchantRuleItem {
  id: string;
  category_id: string;
  category_slug: string;
  category_name: string;
  pattern: string;
  match_type: "exact" | "contains";
  priority: number;
  hit_count: number;
  source: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface FeedbackResponse {
  id: string;
  transaction_id: string | null;
  merchant_normalized: string;
  text_masked: string;
  predicted_category_slug: string | null;
  predicted_confidence: number | null;
  predicted_source: string | null;
  corrected_category_slug: string;
  created_rule_id: string | null;
  rule_pattern: string | null;
  updated_existing_count: number;
  created_at: string;
}

export interface RecategorizeResponse {
  scanned_count: number;
  updated_count: number;
  skipped_user_chosen_count: number;
  needs_review_count: number;
}

export interface ModelReportResponse {
  model_version: string;
  generated_at: string;
  algorithm: string;
  split_strategy: string;
  merchant_counts: {
    train: number;
    val: number;
    test: number;
    overlap_train_test: number;
    overlap_val_test: number;
  };
  sample_counts: { train: number; val: number; test: number };
  calibration: {
    method: string;
    temperature: number;
    ece_before: number;
    ece_after: number;
    brier_before: number;
    brier_after: number;
  };
  thresholds: { high: number; medium: number };
  baselines: {
    majority_dummy: { accuracy: number; macro_f1: number };
    word_tfidf_logreg: { accuracy: number; macro_f1: number };
  };
  ml_only_metrics: {
    accuracy: number;
    macro_f1: number;
    weighted_f1: number;
    abstention_rate: number;
    accuracy_when_confident: number;
  };
  cascade_with_keyword_rules_metrics: {
    accuracy: number;
    macro_f1: number;
    keyword_rule_coverage: number;
  };
  validation_selection?: {
    selected_ngram_range: number[];
    selected_alpha: number;
    trials: Array<{
      ngram_range: number[];
      alpha: number;
      val_accuracy: number;
      val_macro_f1: number;
    }>;
  };
  comparison_vs_previous?: {
    evaluation_set: string;
    previous_version: string;
    previous_ml_only: {
      accuracy: number;
      macro_f1: number;
      abstention_rate: number;
      accuracy_when_confident: number;
      ece_after: number;
    };
    new_ml_only: {
      accuracy: number;
      macro_f1: number;
      abstention_rate: number;
      accuracy_when_confident: number;
      ece_after: number;
    };
    previous_cascade_accuracy: number;
    new_cascade_accuracy: number;
    delta_accuracy: number;
    delta_macro_f1: number;
  } | null;
  labels: string[];
  per_class: Array<{
    category_slug: string;
    precision: number;
    recall: number;
    f1: number;
    support: number;
  }>;
  confusion_matrix: number[][];
  limitations: string[];
}

export interface ReviewGroupItem {
  group_key: string;
  sample_merchant_raw: string;
  merchant_normalized: string;
  transaction_count: number;
  total_amount_paise: number;
  earliest_date: string;
  latest_date: string;
  sample_transaction_id: string;
  suggested_category_slug: string | null;
  suggested_category_name: string | null;
  direction_summary: "debit" | "credit" | "mixed";
}

export const mlApi = {
  suggestCategory: (merchantRaw: string, direction: "debit" | "credit" = "debit") =>
    apiFetch<SuggestCategoryResponse>("/transactions/suggest-category", {
      method: "POST",
      body: JSON.stringify({ merchant_raw: merchantRaw, direction }),
    }),
  recategorize: () =>
    apiFetch<RecategorizeResponse>("/transactions/recategorize", { method: "POST" }),
  listReviewGroups: () => apiFetch<ReviewGroupItem[]>("/transactions/review-groups"),
  submitFeedback: (payload: {
    transaction_id?: string | null;
    merchant_raw: string;
    corrected_category_id: string;
    rule_pattern?: string | null;
    apply_to_existing?: boolean;
  }) =>
    apiFetch<FeedbackResponse>("/feedback", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listRules: () => apiFetch<MerchantRuleItem[]>("/merchant-rules"),
  deleteRule: (ruleId: string) => apiFetch(`/merchant-rules/${ruleId}`, { method: "DELETE" }),
  getModelReport: () => apiFetch<ModelReportResponse>("/model-report"),
};
