import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  FileSpreadsheet,
  HelpCircle,
  MessageSquareText,
  PlusCircle,
  RotateCcw,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import * as React from "react";
import { Link, useSearchParams } from "react-router-dom";
import { WhySheet } from "@/components/explain/WhySheet";
import { Button } from "@/components/ui/button";
import { Card, Input, Label } from "@/components/ui/primitives";
import { ApiError } from "@/lib/api";
import {
  financeApi,
  todayIsoIst,
  type CsvMapping,
  type CsvPreviewResponse,
  type Direction,
  type ImportBatchItem,
  type ParsedSmsItem,
} from "@/lib/financeApi";
import { formatInr, formatShortDate, parseRupeesToPaise } from "@/lib/format";
import { mlApi, type SuggestCategoryResponse } from "@/lib/mlApi";

type Tab = "manual" | "csv" | "sms";

export function AddImportPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialTab = (searchParams.get("tab") as Tab) || "manual";
  const [tab, setTab] = React.useState<Tab>(
    initialTab === "csv" || initialTab === "sms" ? initialTab : "manual"
  );

  const switchTab = (next: Tab) => {
    setTab(next);
    setSearchParams({ tab: next });
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Add or Import Transactions</h1>
        <p className="text-sm text-[var(--text-muted)]">
          Add manually, upload a bank/UPI CSV, or paste SMS alerts safely.
        </p>
      </div>

      <div
        className="grid grid-cols-3 rounded-xl bg-[var(--surface-muted)] p-1"
        role="tablist"
        aria-label="Add transaction method"
      >
        <button
          type="button"
          role="tab"
          aria-selected={tab === "manual"}
          onClick={() => switchTab("manual")}
          className={`flex items-center justify-center gap-1.5 h-10 rounded-lg text-xs sm:text-sm font-medium cursor-pointer ${
            tab === "manual"
              ? "bg-[var(--surface)] text-[var(--text)] shadow-xs"
              : "text-[var(--text-muted)]"
          }`}
        >
          <PlusCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
          Quick add
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "csv"}
          onClick={() => switchTab("csv")}
          className={`flex items-center justify-center gap-1.5 h-10 rounded-lg text-xs sm:text-sm font-medium cursor-pointer ${
            tab === "csv"
              ? "bg-[var(--surface)] text-[var(--text)] shadow-xs"
              : "text-[var(--text-muted)]"
          }`}
        >
          <FileSpreadsheet className="h-4 w-4 shrink-0" aria-hidden="true" />
          CSV import
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "sms"}
          onClick={() => switchTab("sms")}
          className={`flex items-center justify-center gap-1.5 h-10 rounded-lg text-xs sm:text-sm font-medium cursor-pointer ${
            tab === "sms"
              ? "bg-[var(--surface)] text-[var(--text)] shadow-xs"
              : "text-[var(--text-muted)]"
          }`}
        >
          <MessageSquareText className="h-4 w-4 shrink-0" aria-hidden="true" />
          Paste SMS
        </button>
      </div>

      {tab === "manual" && <QuickAddPanel />}
      {tab === "csv" && <CsvImportPanel />}
      {tab === "sms" && <SmsImportPanel />}
    </div>
  );
}

function QuickAddPanel() {
  const queryClient = useQueryClient();
  const catsQuery = useQuery({ queryKey: ["categories"], queryFn: financeApi.listCategories });
  const acctsQuery = useQuery({ queryKey: ["accounts"], queryFn: financeApi.listAccounts });

  const [amount, setAmount] = React.useState("");
  const [merchant, setMerchant] = React.useState("");
  const [txDate, setTxDate] = React.useState(todayIsoIst());
  const [direction, setDirection] = React.useState<Direction>("debit");
  const [categoryId, setCategoryId] = React.useState("");
  const [accountId, setAccountId] = React.useState("");
  const [bankRef, setBankRef] = React.useState("");
  const [note, setNote] = React.useState("");
  const [isOneOff, setIsOneOff] = React.useState(false);

  const [dupWarning, setDupWarning] = React.useState<string | null>(null);
  const [status, setStatus] = React.useState<{ type: "success" | "error"; text: string } | null>(
    null
  );
  const [submitting, setSubmitting] = React.useState(false);
  const [suggestion, setSuggestion] = React.useState<SuggestCategoryResponse | null>(null);
  const [whyOpen, setWhyOpen] = React.useState(false);

  // Debounced live category suggestion while typing merchant name.
  React.useEffect(() => {
    const trimmed = merchant.trim();
    if (trimmed.length < 3) {
      return;
    }
    const timer = window.setTimeout(() => {
      void mlApi
        .suggestCategory(trimmed, direction)
        .then((res) => setSuggestion(res))
        .catch(() => setSuggestion(null));
    }, 200);
    return () => window.clearTimeout(timer);
  }, [merchant, direction]);

  const submitTx = async (confirmDuplicate: boolean) => {
    setStatus(null);
    const paise = parseRupeesToPaise(amount);
    if (paise === null || paise <= 0) {
      setStatus({ type: "error", text: "Enter a valid amount greater than ₹0." });
      return;
    }
    if (!merchant.trim()) {
      setStatus({ type: "error", text: "Enter a merchant name or short note." });
      return;
    }
    setSubmitting(true);
    try {
      const res = await financeApi.createTransaction({
        tx_date: txDate,
        amount_paise: paise,
        direction,
        merchant_raw: merchant.trim(),
        category_id: categoryId || null,
        account_id: accountId || null,
        bank_ref: bankRef.trim() || null,
        note: note.trim() || null,
        is_one_off: isOneOff,
        confirm_duplicate: confirmDuplicate,
      });
      if (res.duplicate_warning && !res.transaction) {
        setDupWarning(res.duplicate_warning);
        return;
      }
      setDupWarning(null);
      setAmount("");
      setMerchant("");
      setBankRef("");
      setNote("");
      setIsOneOff(false);
      setStatus({
        type: "success",
        text: `Saved ${formatInr(paise)} (${res.transaction?.tx_kind ?? direction}).`,
      });
      void queryClient.invalidateQueries({ queryKey: ["transactions"] });
    } catch (err) {
      setStatus({
        type: "error",
        text: err instanceof ApiError ? err.message : "Could not save transaction.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Card className="space-y-4">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submitTx(false);
        }}
        className="space-y-4"
        noValidate
      >
        {status && (
          <div
            role="status"
            className={`flex items-center justify-between gap-2 rounded-xl p-3 text-sm ${
              status.type === "success"
                ? "bg-[var(--success-soft)] text-[var(--success)]"
                : "bg-[var(--danger-soft)] text-[var(--danger)]"
            }`}
          >
            <span className="flex items-center gap-2">
              {status.type === "success" ? (
                <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
              ) : (
                <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              )}
              {status.text}
            </span>
            {status.type === "success" && (
              <Link to="/transactions" className="underline text-xs shrink-0">
                View list
              </Link>
            )}
          </div>
        )}

        {dupWarning && (
          <div
            role="alert"
            className="space-y-2 rounded-xl border border-[var(--warning)]/40 bg-[var(--warning-soft)] p-3 text-sm text-[var(--warning)]"
          >
            <div className="flex items-start gap-2">
              <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" aria-hidden="true" />
              <span>{dupWarning}</span>
            </div>
            <div className="flex gap-2">
              <Button
                type="button"
                size="sm"
                onClick={() => void submitTx(true)}
                disabled={submitting}
              >
                Add as another payment
              </Button>
              <Button type="button" size="sm" variant="outline" onClick={() => setDupWarning(null)}>
                Cancel
              </Button>
            </div>
          </div>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="qa-amt">Amount (₹)</Label>
            <Input
              id="qa-amt"
              inputMode="decimal"
              placeholder="e.g. 250.50"
              className="font-mono tabular-nums"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="qa-dir">Debit or Credit</Label>
            <select
              id="qa-dir"
              value={direction}
              onChange={(e) => setDirection(e.target.value as Direction)}
              className="h-10 w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-sm"
            >
              <option value="debit">Debit (money out)</option>
              <option value="credit">Credit (income or refund)</option>
            </select>
          </div>

          <div className="space-y-1.5 sm:col-span-2">
            <Label htmlFor="qa-merchant">Merchant or note</Label>
            <Input
              id="qa-merchant"
              placeholder="e.g. Swiggy, Chai Point, Salary"
              value={merchant}
              onChange={(e) => {
                const val = e.target.value;
                setMerchant(val);
                if (val.trim().length < 3) setSuggestion(null);
              }}
            />
            {suggestion && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[var(--surface-muted)] px-3 py-2 text-xs">
                <span className="flex flex-wrap items-center gap-1.5">
                  {suggestion.needs_review ? (
                    <HelpCircle className="h-3.5 w-3.5 text-[var(--danger)]" aria-hidden="true" />
                  ) : (
                    <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
                  )}
                  {suggestion.needs_review ? (
                    <span>
                      Low confidence ({Math.round(suggestion.confidence * 100)}%) — please choose a
                      category
                      {suggestion.suggested_category_name
                        ? ` (weak hint: ${suggestion.suggested_category_name})`
                        : ""}
                    </span>
                  ) : (
                    <span>
                      Suggested: <strong>{suggestion.category_name}</strong> ·{" "}
                      {suggestion.confidence_band} ({Math.round(suggestion.confidence * 100)}%)
                    </span>
                  )}
                </span>
                <div className="flex items-center gap-2">
                  {!suggestion.needs_review && (
                    <button
                      type="button"
                      className="text-[var(--accent)] font-medium underline cursor-pointer"
                      onClick={() => setCategoryId(suggestion.category_id)}
                    >
                      Apply
                    </button>
                  )}
                  <button
                    type="button"
                    className="font-medium underline text-[var(--text)] cursor-pointer"
                    onClick={() => setWhyOpen(true)}
                  >
                    Why?
                  </button>
                </div>
              </div>
            )}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="qa-date">Date (IST)</Label>
            <Input
              id="qa-date"
              type="date"
              value={txDate}
              onChange={(e) => setTxDate(e.target.value)}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="qa-cat">Category</Label>
            <select
              id="qa-cat"
              value={categoryId}
              onChange={(e) => setCategoryId(e.target.value)}
              className="h-10 w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-sm"
            >
              <option value="">Auto-categorise (rules → ML → ask if unsure)</option>
              {(catsQuery.data ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="qa-acct">Account</Label>
            <select
              id="qa-acct"
              value={accountId}
              onChange={(e) => setAccountId(e.target.value)}
              className="h-10 w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-sm"
            >
              {(acctsQuery.data ?? []).map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="qa-ref">Optional bank ref / UTR</Label>
            <Input
              id="qa-ref"
              placeholder="Used for exact dedup"
              value={bankRef}
              onChange={(e) => setBankRef(e.target.value)}
            />
          </div>

          <div className="space-y-1.5 sm:col-span-2">
            <Label htmlFor="qa-note">Optional note</Label>
            <Input
              id="qa-note"
              placeholder="Lunch with team"
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </div>
        </div>

        <label className="flex items-center gap-2 text-sm text-[var(--text-muted)] cursor-pointer">
          <input
            type="checkbox"
            checked={isOneOff}
            onChange={(e) => setIsOneOff(e.target.checked)}
            className="h-4 w-4 rounded accent-[var(--accent)]"
          />
          One-off large purchase (kept out of forecast daily rate later)
        </label>

        <Button type="submit" size="lg" disabled={submitting}>
          {submitting ? "Saving…" : "Save transaction"}
        </Button>
      </form>
      <WhySheet
        open={whyOpen}
        title={`Why "${suggestion?.category_name ?? "Other"}"?`}
        merchantText={merchant}
        explanation={suggestion?.explanation ?? null}
        categories={catsQuery.data}
        onClose={() => setWhyOpen(false)}
        onCorrect={async (catId) => {
          await mlApi.submitFeedback({
            merchant_raw: merchant,
            corrected_category_id: catId,
            apply_to_existing: false,
          });
          setCategoryId(catId);
          const refreshed = await mlApi.suggestCategory(merchant, direction);
          setSuggestion(refreshed);
        }}
      />
    </Card>
  );
}

function CsvImportPanel() {
  const queryClient = useQueryClient();
  const [file, setFile] = React.useState<File | null>(null);
  const [preview, setPreview] = React.useState<CsvPreviewResponse | null>(null);
  const [mapping, setMapping] = React.useState<CsvMapping | null>(null);
  const [includeSuspected, setIncludeSuspected] = React.useState<Set<number>>(new Set());
  const [activeBatch, setActiveBatch] = React.useState<ImportBatchItem | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  const runPreview = async (nextFile: File, override?: CsvMapping | null) => {
    setError(null);
    setBusy(true);
    setActiveBatch(null);
    try {
      const res = await financeApi.previewCsv(nextFile, override);
      setPreview(res);
      setMapping(res.suggested_mapping);
      setIncludeSuspected(new Set());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not read CSV file.");
    } finally {
      setBusy(false);
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const picked = e.target.files?.[0];
    // Reset input value so re-selecting the exact same CSV file still fires onChange.
    e.target.value = "";
    if (!picked) return;
    setFile(picked);
    void runPreview(picked);
  };

  const toggleSuspected = (rowNumber: number) => {
    setIncludeSuspected((prev) => {
      const next = new Set(prev);
      if (next.has(rowNumber)) next.delete(rowNumber);
      else next.add(rowNumber);
      return next;
    });
  };

  const handleCommit = async () => {
    if (!file || !mapping) return;
    setError(null);
    setBusy(true);
    try {
      const started = await financeApi.commitCsv(file, mapping, Array.from(includeSuspected));
      // Poll background job cleanly until completed so 5,000-row imports never freeze the UI.
      let batch = await financeApi.getBatch(started.batch_id);
      setActiveBatch(batch);
      while (batch.status === "processing") {
        await new Promise((r) => window.setTimeout(r, 400));
        batch = await financeApi.getBatch(started.batch_id);
        setActiveBatch(batch);
      }
      void queryClient.invalidateQueries({ queryKey: ["transactions"] });
      void queryClient.invalidateQueries({ queryKey: ["import-batches"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "CSV import failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleUndo = async () => {
    if (!activeBatch) return;
    const undone = await financeApi.undoBatch(activeBatch.id);
    setActiveBatch(undone);
    void queryClient.invalidateQueries({ queryKey: ["transactions"] });
    void queryClient.invalidateQueries({ queryKey: ["import-batches"] });
  };

  const updateMapField = (field: keyof CsvMapping, value: string) => {
    setMapping((prev) =>
      prev
        ? { ...prev, [field]: value || null }
        : {
            date_col: "",
            merchant_col: "",
            amount_col: null,
            debit_col: null,
            credit_col: null,
            direction_col: null,
            bank_ref_col: null,
            category_col: null,
            note_col: null,
            [field]: value || null,
          }
    );
  };

  return (
    <Card className="space-y-5">
      <div className="space-y-2">
        <Label htmlFor="csv-file">
          Upload bank or UPI statement (.csv, max 5 MB / 10,000 rows)
        </Label>
        <input
          id="csv-file"
          type="file"
          accept=".csv,.txt"
          onChange={handleFileChange}
          className="block w-full text-sm text-[var(--text-muted)] file:mr-3 file:rounded-lg file:border-0 file:bg-[var(--accent)] file:px-4 file:py-2 file:text-sm file:font-medium file:text-[var(--accent-fg)] file:cursor-pointer"
        />
        <p className="text-xs text-[var(--text-muted)]">
          Supports UTF-8/Excel BOM/CP1252, Amount+Type or separate Debit/Credit columns, and
          automatic duplicate detection.
        </p>
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl bg-[var(--danger-soft)] p-3 text-sm text-[var(--danger)]"
        >
          <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
          {error}
        </div>
      )}

      {activeBatch && (
        <div className="space-y-3 rounded-xl border border-[var(--border)] bg-[var(--surface-muted)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="font-medium text-sm">
              Import {activeBatch.status}: {activeBatch.filename_sanitized}
            </div>
            {activeBatch.status === "completed" && activeBatch.imported_rows > 0 && (
              <Button size="sm" variant="outline" onClick={() => void handleUndo()}>
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                Undo batch
              </Button>
            )}
          </div>
          <div className="h-2 rounded-full bg-[var(--border)] overflow-hidden">
            <div
              className="h-full bg-[var(--accent)] transition-all"
              style={{
                width: `${
                  activeBatch.total_rows > 0
                    ? Math.round((activeBatch.processed_rows / activeBatch.total_rows) * 100)
                    : 100
                }%`,
              }}
            />
          </div>
          <p className="text-xs text-[var(--text-muted)] tabular-nums">
            Imported {activeBatch.imported_rows} · Skipped duplicates{" "}
            {activeBatch.skipped_duplicate_rows} · Row errors {activeBatch.error_rows}
          </p>
          {activeBatch.status === "completed" && (
            <Link to="/transactions" className="text-xs font-medium text-[var(--accent)] underline">
              View imported transactions →
            </Link>
          )}
        </div>
      )}

      {preview && !activeBatch && (
        <div className="space-y-5">
          {/* Column mapping controls */}
          <div className="space-y-3 pt-3 border-t border-[var(--border)]">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">Step 1: Confirm column mapping</h2>
              {file && mapping && (
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void runPreview(file, mapping)}
                  disabled={busy}
                >
                  Re-preview
                </Button>
              )}
            </div>
            <div className="grid gap-3 sm:grid-cols-3 text-xs">
              {(
                [
                  ["date_col", "Date *"],
                  ["merchant_col", "Description / Merchant *"],
                  ["amount_col", "Amount"],
                  ["direction_col", "Type (Dr/Cr)"],
                  ["debit_col", "Debit column"],
                  ["credit_col", "Credit column"],
                  ["bank_ref_col", "Bank Ref / UTR"],
                  ["category_col", "Category hint"],
                ] as const
              ).map(([field, label]) => (
                <div key={field} className="space-y-1">
                  <Label htmlFor={`map-${field}`} className="text-xs">
                    {label}
                  </Label>
                  <select
                    id={`map-${field}`}
                    value={mapping?.[field] ?? ""}
                    onChange={(e) => updateMapField(field, e.target.value)}
                    className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2 text-xs"
                  >
                    <option value="">— Not mapped —</option>
                    {preview.headers.map((h) => (
                      <option key={h} value={h}>
                        {h}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
            </div>
          </div>

          {/* Summary counts */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
            <div className="rounded-xl bg-[var(--success-soft)] p-3">
              <div className="text-lg font-semibold font-mono tabular-nums text-[var(--success)]">
                {preview.new_rows_count}
              </div>
              <div className="text-[11px] text-[var(--text-muted)]">New rows</div>
            </div>
            <div className="rounded-xl bg-[var(--warning-soft)] p-3">
              <div className="text-lg font-semibold font-mono tabular-nums text-[var(--warning)]">
                {preview.suspected_duplicate_count}
              </div>
              <div className="text-[11px] text-[var(--text-muted)]">Suspected dups</div>
            </div>
            <div className="rounded-xl bg-[var(--surface-muted)] p-3">
              <div className="text-lg font-semibold font-mono tabular-nums">
                {preview.exact_duplicate_count}
              </div>
              <div className="text-[11px] text-[var(--text-muted)]">Exact ref dups</div>
            </div>
            <div className="rounded-xl bg-[var(--danger-soft)] p-3">
              <div className="text-lg font-semibold font-mono tabular-nums text-[var(--danger)]">
                {preview.error_rows_count}
              </div>
              <div className="text-[11px] text-[var(--text-muted)]">Row errors</div>
            </div>
          </div>

          {/* Suspected duplicate review */}
          {preview.suspected_duplicates.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-sm font-semibold">
                Suspected duplicates (unchecked = skip by default)
              </h3>
              <div className="space-y-2 max-h-48 overflow-y-auto">
                {preview.suspected_duplicates.map((row) => (
                  <label
                    key={row.row_number}
                    className="flex items-start gap-2 rounded-xl border border-[var(--warning)]/30 bg-[var(--warning-soft)]/60 p-2.5 text-xs cursor-pointer"
                  >
                    <input
                      type="checkbox"
                      checked={includeSuspected.has(row.row_number)}
                      onChange={() => toggleSuspected(row.row_number)}
                      className="mt-0.5 h-4 w-4 accent-[var(--accent)]"
                    />
                    <div>
                      <div className="font-medium text-[var(--text)]">
                        Row {row.row_number}: {row.merchant_raw} · {formatInr(row.amount_paise)} (
                        {formatShortDate(row.tx_date)})
                      </div>
                      <div className="text-[var(--text-muted)]">{row.dedup_reason}</div>
                    </div>
                  </label>
                ))}
              </div>
            </div>
          )}

          {/* Per-row error report */}
          {preview.errors.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-sm font-semibold text-[var(--danger)]">
                Row error report ({preview.error_rows_count} skipped)
              </h3>
              <div className="rounded-xl border border-[var(--danger)]/30 bg-[var(--danger-soft)]/60 p-3 text-xs space-y-1 max-h-40 overflow-y-auto">
                {preview.errors.map((err, i) => (
                  <div key={`${err.row_number}-${i}`} className="tabular-nums">
                    <strong>Row {err.row_number}</strong> ({err.field}): {err.message}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Preview table */}
          {preview.preview_rows.length > 0 && (
            <div className="overflow-x-auto rounded-xl border border-[var(--border)]">
              <table className="w-full text-xs text-left">
                <thead className="bg-[var(--surface-muted)] text-[var(--text-muted)]">
                  <tr>
                    <th className="px-3 py-2">Row</th>
                    <th className="px-3 py-2">Date</th>
                    <th className="px-3 py-2">Merchant</th>
                    <th className="px-3 py-2 text-right">Amount</th>
                    <th className="px-3 py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {preview.preview_rows.map((r) => (
                    <tr key={r.row_number}>
                      <td className="px-3 py-2 tabular-nums">{r.row_number}</td>
                      <td className="px-3 py-2 tabular-nums whitespace-nowrap">
                        {formatShortDate(r.tx_date)}
                      </td>
                      <td className="px-3 py-2 max-w-[200px] truncate">{r.merchant_raw}</td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums whitespace-nowrap">
                        {r.direction === "credit" ? "+" : "-"}
                        {formatInr(r.amount_paise)}
                      </td>
                      <td className="px-3 py-2 whitespace-nowrap">
                        {r.dedup_status === "new"
                          ? "New"
                          : r.dedup_status === "exact_duplicate"
                            ? "Exact dup"
                            : "Suspected dup"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <Button
            size="lg"
            disabled={busy || !mapping || preview.valid_rows_count === 0}
            onClick={() => void handleCommit()}
          >
            {busy
              ? "Importing…"
              : `Import ${preview.new_rows_count + includeSuspected.size} transaction(s)`}
          </Button>
        </div>
      )}
    </Card>
  );
}

interface EditableSmsDraft {
  item: ParsedSmsItem;
  selected: boolean;
  merchant: string;
  amount: string;
  txDate: string;
  direction: Direction;
  categoryId: string;
}

function SmsImportPanel() {
  const queryClient = useQueryClient();
  const catsQuery = useQuery({ queryKey: ["categories"], queryFn: financeApi.listCategories });
  const [rawText, setRawText] = React.useState("");
  const [drafts, setDrafts] = React.useState<EditableSmsDraft[]>([]);
  const [ignored, setIgnored] = React.useState<ParsedSmsItem[]>([]);
  const [status, setStatus] = React.useState<{ type: "success" | "error"; text: string } | null>(
    null
  );
  const [busy, setBusy] = React.useState(false);

  const handleParse = async () => {
    setStatus(null);
    if (!rawText.trim()) {
      setStatus({ type: "error", text: "Paste one or more bank or UPI SMS messages first." });
      return;
    }
    setBusy(true);
    try {
      const res = await financeApi.parseSms(rawText);
      const parsedDrafts: EditableSmsDraft[] = [];
      const ignoredItems: ParsedSmsItem[] = [];
      for (const item of res.items) {
        if (item.status === "parsed" && item.amount_paise && item.tx_date && item.direction) {
          parsedDrafts.push({
            item,
            selected: item.dedup_status !== "exact_duplicate",
            merchant: item.merchant_raw ?? "",
            amount: String(item.amount_paise / 100),
            txDate: item.tx_date,
            direction: item.direction,
            categoryId: "",
          });
        } else {
          ignoredItems.push(item);
        }
      }
      setDrafts(parsedDrafts);
      setIgnored(ignoredItems);
    } catch (err) {
      setStatus({
        type: "error",
        text: err instanceof ApiError ? err.message : "Could not parse SMS text.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleConfirm = async () => {
    setStatus(null);
    const chosen = drafts.filter((d) => d.selected);
    if (chosen.length === 0) {
      setStatus({ type: "error", text: "Select at least one parsed transaction to save." });
      return;
    }
    const payload = [];
    for (const d of chosen) {
      const paise = parseRupeesToPaise(d.amount);
      if (paise === null || paise <= 0) {
        setStatus({ type: "error", text: `Invalid amount for "${d.merchant}".` });
        return;
      }
      payload.push({
        tx_date: d.txDate,
        amount_paise: paise,
        direction: d.direction,
        merchant_raw: d.merchant.trim() || "Unknown Merchant",
        category_id: d.categoryId || null,
        bank_ref: d.item.bank_ref,
        is_refund: d.item.is_refund,
        confirm_duplicate: d.item.dedup_status === "suspected_duplicate",
      });
    }

    setBusy(true);
    try {
      const res = await financeApi.confirmSms(payload);
      setDrafts([]);
      setIgnored([]);
      setRawText("");
      setStatus({
        type: "success",
        text: `Saved ${res.imported_count} confirmed SMS transaction(s) (${res.skipped_duplicate_count} duplicate(s) skipped).`,
      });
      void queryClient.invalidateQueries({ queryKey: ["transactions"] });
      void queryClient.invalidateQueries({ queryKey: ["import-batches"] });
    } catch (err) {
      setStatus({
        type: "error",
        text: err instanceof ApiError ? err.message : "Could not save SMS transactions.",
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="space-y-4">
      <div className="flex items-start gap-2 rounded-xl bg-[var(--accent-soft)]/70 p-3 text-xs text-[var(--text)]">
        <ShieldCheck className="h-4 w-4 shrink-0 text-[var(--accent)] mt-0.5" aria-hidden="true" />
        <span>
          Account numbers, card digits, and OTP codes are masked automatically.{" "}
          <strong>Nothing is saved</strong> until you review and press Confirm.
        </span>
      </div>

      {status && (
        <div
          role="status"
          className={`flex items-center justify-between gap-2 rounded-xl p-3 text-sm ${
            status.type === "success"
              ? "bg-[var(--success-soft)] text-[var(--success)]"
              : "bg-[var(--danger-soft)] text-[var(--danger)]"
          }`}
        >
          <span>{status.text}</span>
          {status.type === "success" && (
            <Link to="/transactions" className="underline text-xs shrink-0">
              View list
            </Link>
          )}
        </div>
      )}

      <div className="space-y-1.5">
        <Label htmlFor="sms-blob">
          Paste bank / UPI SMS messages (separate multiple with a blank line)
        </Label>
        <textarea
          id="sms-blob"
          rows={5}
          value={rawText}
          onChange={(e) => setRawText(e.target.value)}
          placeholder="Sent Rs.420.50 from A/c XX4321 to Swiggy on 18-12-26. UPI Ref 635198223344."
          className="w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3 text-sm text-[var(--text)] placeholder:text-[var(--text-muted)]"
        />
      </div>

      <Button onClick={() => void handleParse()} disabled={busy}>
        {busy ? "Parsing…" : "Parse SMS preview"}
      </Button>

      {drafts.length > 0 && (
        <div className="space-y-3 pt-3 border-t border-[var(--border)]">
          <h2 className="text-sm font-semibold">
            Ready to confirm ({drafts.length}) — not saved yet
          </h2>
          {drafts.map((d, idx) => (
            <div
              key={d.item.index}
              className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--surface-muted)]/50 p-3 text-xs"
            >
              <label className="flex items-center gap-2 font-medium text-[var(--text)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={d.selected}
                  onChange={(e) =>
                    setDrafts((prev) =>
                      prev.map((row, i) =>
                        i === idx ? { ...row, selected: e.target.checked } : row
                      )
                    )
                  }
                  className="h-4 w-4 accent-[var(--accent)]"
                />
                {d.item.is_refund ? "Refund" : d.direction === "credit" ? "Credit" : "Debit"} ·{" "}
                {d.item.dedup_status === "exact_duplicate"
                  ? "Exact duplicate (skipped)"
                  : d.item.dedup_status === "suspected_duplicate"
                    ? "Suspected duplicate"
                    : "New"}
              </label>
              <div className="text-[11px] text-[var(--text-muted)] font-mono">
                Masked: {d.item.masked_text}
              </div>
              <div className="grid gap-2 sm:grid-cols-4">
                <Input
                  aria-label={`Merchant for SMS ${idx + 1}`}
                  value={d.merchant}
                  onChange={(e) =>
                    setDrafts((prev) =>
                      prev.map((row, i) => (i === idx ? { ...row, merchant: e.target.value } : row))
                    )
                  }
                />
                <Input
                  aria-label={`Amount for SMS ${idx + 1}`}
                  className="font-mono tabular-nums"
                  value={d.amount}
                  onChange={(e) =>
                    setDrafts((prev) =>
                      prev.map((row, i) => (i === idx ? { ...row, amount: e.target.value } : row))
                    )
                  }
                />
                <Input
                  aria-label={`Date for SMS ${idx + 1}`}
                  type="date"
                  value={d.txDate}
                  onChange={(e) =>
                    setDrafts((prev) =>
                      prev.map((row, i) => (i === idx ? { ...row, txDate: e.target.value } : row))
                    )
                  }
                />
                <select
                  aria-label={`Category for SMS ${idx + 1}`}
                  value={d.categoryId}
                  onChange={(e) =>
                    setDrafts((prev) =>
                      prev.map((row, i) =>
                        i === idx ? { ...row, categoryId: e.target.value } : row
                      )
                    )
                  }
                  className="h-10 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2 text-xs"
                >
                  <option value="">Other</option>
                  {(catsQuery.data ?? []).map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
              {d.item.warnings.map((w, wi) => (
                <div key={wi} className="text-[11px] text-[var(--warning)]">
                  • {w}
                </div>
              ))}
            </div>
          ))}
          <Button size="lg" onClick={() => void handleConfirm()} disabled={busy}>
            Confirm &amp; save selected
          </Button>
        </div>
      )}

      {ignored.length > 0 && (
        <div className="space-y-2 pt-3 border-t border-[var(--border)]">
          <h3 className="text-xs font-semibold text-[var(--text-muted)]">
            Ignored messages ({ignored.length} — will never become transactions)
          </h3>
          {ignored.map((item) => (
            <div
              key={item.index}
              className="rounded-xl bg-[var(--surface-muted)] p-2.5 text-xs text-[var(--text-muted)]"
            >
              <div className="font-medium text-[var(--text)]">{item.reason}</div>
              <div className="font-mono text-[11px] mt-0.5 truncate">{item.masked_text}</div>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}
