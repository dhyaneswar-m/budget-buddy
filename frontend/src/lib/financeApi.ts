/**
 * Typed API types & helpers for Phase 2 (accounts, categories, onboarding,
 * transactions, CSV import wizard, and SMS paste parser).
 */

import { apiFetch, type AuthSessionResponse, type BudgetCycleMode } from "./api";

export type AccountType = "bank" | "upi" | "cash" | "savings" | "credit_card";
export type CategoryType = "expense" | "income" | "transfer" | "savings";
export type Direction = "debit" | "credit";
export type TxKind = "expense" | "income" | "transfer" | "savings" | "refund";
export type DedupStatus = "new" | "suspected_duplicate" | "exact_duplicate";

export interface AccountItem {
  id: string;
  name: string;
  account_type: AccountType;
  is_own_transfer_target: boolean;
  opening_balance_paise: number;
  is_default: boolean;
  created_at: string;
}

export interface CategoryItem {
  id: string;
  slug: string;
  name: string;
  category_type: CategoryType;
  color_hex: string;
  icon_name: string;
  is_system: boolean;
  sort_order: number;
}

export interface TransactionItem {
  id: string;
  account_id: string;
  category_id: string | null;
  category_name: string;
  category_slug: string;
  category_color: string;
  category_icon: string;
  category_type: CategoryType;
  import_batch_id: string | null;
  refund_of_transaction_id: string | null;
  tx_date: string;
  amount_paise: number;
  direction: Direction;
  tx_kind: TxKind;
  merchant_raw: string;
  merchant_normalized: string;
  note: string | null;
  bank_ref: string | null;
  source: string;
  categorization_source: string;
  ml_confidence: number | null;
  confidence_band: string | null;
  needs_review: boolean;
  explanation_json: import("./mlApi").ExplanationPayload | null;
  is_one_off: boolean;
  is_anomaly_dismissed: boolean;
  occurrence_index: number;
  created_at: string;
  updated_at: string;
}

export interface TransactionCreateResult {
  transaction: TransactionItem | null;
  duplicate_warning: string | null;
  existing_match_count: number;
}

export interface PaginatedTransactions {
  items: TransactionItem[];
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
}

export interface CsvMapping {
  date_col: string;
  merchant_col: string;
  amount_col: string | null;
  debit_col: string | null;
  credit_col: string | null;
  direction_col: string | null;
  bank_ref_col: string | null;
  category_col: string | null;
  note_col: string | null;
}

export interface CsvRowError {
  row_number: number;
  field: string;
  message: string;
}

export interface CsvPreviewRow {
  row_number: number;
  tx_date: string;
  amount_paise: number;
  direction: Direction;
  merchant_raw: string;
  merchant_normalized: string;
  bank_ref: string | null;
  category_hint: string | null;
  dedup_status: DedupStatus;
  dedup_reason: string;
  occurrence_index: number;
  default_include: boolean;
}

export interface CsvPreviewResponse {
  filename: string;
  headers: string[];
  suggested_mapping: CsvMapping | null;
  total_data_rows: number;
  valid_rows_count: number;
  new_rows_count: number;
  suspected_duplicate_count: number;
  exact_duplicate_count: number;
  error_rows_count: number;
  preview_rows: CsvPreviewRow[];
  suspected_duplicates: CsvPreviewRow[];
  errors: CsvRowError[];
}

export interface ImportBatchItem {
  id: string;
  source_type: "csv" | "sms" | "demo";
  filename_sanitized: string | null;
  status: "preview" | "processing" | "completed" | "failed" | "undone";
  total_rows: number;
  processed_rows: number;
  imported_rows: number;
  skipped_duplicate_rows: number;
  error_rows: number;
  error_report_json: { errors?: CsvRowError[] } | null;
  created_at: string;
  completed_at: string | null;
}

export interface ParsedSmsItem {
  index: number;
  status: "parsed" | "ignored_otp" | "ignored_unrelated" | "parse_error";
  reason: string;
  masked_text: string;
  redaction_count: number;
  tx_date: string | null;
  date_assumed: boolean;
  amount_paise: number | null;
  direction: Direction | null;
  is_refund: boolean;
  merchant_raw: string | null;
  merchant_normalized: string | null;
  bank_ref: string | null;
  dedup_status: DedupStatus | null;
  dedup_reason: string | null;
  warnings: string[];
}

export interface SmsParseResponse {
  items: ParsedSmsItem[];
  parsed_count: number;
  ignored_count: number;
}

export interface SmsConfirmResponse {
  batch_id: string;
  imported_count: number;
  skipped_duplicate_count: number;
  transactions: TransactionItem[];
}

export function todayIsoIst(): string {
  // Format current instant in Asia/Kolkata as YYYY-MM-DD for date inputs.
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

export const financeApi = {
  completeOnboarding: (payload: {
    monthly_income_paise: number;
    income_day: number;
    budget_cycle_mode: BudgetCycleMode;
    monthly_savings_target_paise: number;
    monthly_total_budget_paise: number | null;
    category_budgets: Array<{ category_id: string; limit_paise: number }>;
  }) =>
    apiFetch<AuthSessionResponse>("/auth/onboarding", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listAccounts: () => apiFetch<AccountItem[]>("/accounts"),
  createAccount: (payload: { name: string; account_type: AccountType }) =>
    apiFetch<AccountItem>("/accounts", { method: "POST", body: JSON.stringify(payload) }),
  deleteAccount: (id: string) => apiFetch(`/accounts/${id}`, { method: "DELETE" }),

  listCategories: () => apiFetch<CategoryItem[]>("/categories"),
  createCategory: (payload: { name: string; category_type: CategoryType; color_hex: string }) =>
    apiFetch<CategoryItem>("/categories", { method: "POST", body: JSON.stringify(payload) }),
  deleteCategory: (id: string) => apiFetch(`/categories/${id}`, { method: "DELETE" }),

  listTransactions: (params: URLSearchParams) =>
    apiFetch<PaginatedTransactions>(`/transactions?${params.toString()}`),
  createTransaction: (payload: {
    tx_date: string;
    amount_paise: number;
    direction: Direction;
    merchant_raw: string;
    category_id?: string | null;
    account_id?: string | null;
    note?: string | null;
    bank_ref?: string | null;
    is_one_off?: boolean;
    confirm_duplicate?: boolean;
  }) =>
    apiFetch<TransactionCreateResult>("/transactions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateTransaction: (id: string, payload: Record<string, unknown>) =>
    apiFetch<TransactionItem>(`/transactions/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteTransaction: (id: string) => apiFetch(`/transactions/${id}`, { method: "DELETE" }),
  restoreTransaction: (id: string) =>
    apiFetch<TransactionItem>(`/transactions/${id}/restore`, { method: "POST" }),

  previewCsv: (file: File, mapping?: CsvMapping | null) => {
    const form = new FormData();
    form.append("file", file);
    if (mapping) form.append("mapping_json", JSON.stringify(mapping));
    return apiFetch<CsvPreviewResponse>("/import/csv/preview", { method: "POST", body: form });
  },
  commitCsv: (file: File, mapping: CsvMapping, includeSuspectedRows: number[]) => {
    const form = new FormData();
    form.append("file", file);
    form.append("mapping_json", JSON.stringify(mapping));
    form.append("include_suspected_json", JSON.stringify(includeSuspectedRows));
    return apiFetch<{ batch_id: string; status: string; total_rows: number }>(
      "/import/csv/commit",
      { method: "POST", body: form }
    );
  },
  listBatches: () => apiFetch<ImportBatchItem[]>("/import/batches"),
  getBatch: (batchId: string) => apiFetch<ImportBatchItem>(`/import/batches/${batchId}`),
  undoBatch: (batchId: string) =>
    apiFetch<ImportBatchItem>(`/import/batches/${batchId}/undo`, { method: "POST" }),

  parseSms: (rawText: string) =>
    apiFetch<SmsParseResponse>("/import/sms/parse", {
      method: "POST",
      body: JSON.stringify({ raw_text: rawText }),
    }),
  confirmSms: (
    items: Array<{
      tx_date: string;
      amount_paise: number;
      direction: Direction;
      merchant_raw: string;
      category_id?: string | null;
      bank_ref?: string | null;
      is_refund?: boolean;
      confirm_duplicate?: boolean;
    }>
  ) =>
    apiFetch<SmsConfirmResponse>("/import/sms/confirm", {
      method: "POST",
      body: JSON.stringify({ items }),
    }),
};
