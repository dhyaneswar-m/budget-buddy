import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  CheckCircle2,
  Edit3,
  HelpCircle,
  RotateCcw,
  Search,
  Sparkles,
  Trash2,
  Undo2,
  X,
} from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";
import { WhySheet } from "@/components/explain/WhySheet";
import { Button } from "@/components/ui/button";
import { Card, Input, Label } from "@/components/ui/primitives";
import { ApiError } from "@/lib/api";
import { financeApi, type Direction, type TransactionItem, type TxKind } from "@/lib/financeApi";
import { formatInr, formatShortDate, parseRupeesToPaise } from "@/lib/format";
import { mlApi } from "@/lib/mlApi";

const KIND_BADGE: Record<TxKind, { label: string; cls: string }> = {
  expense: { label: "Spend", cls: "bg-[var(--surface-muted)] text-[var(--text)]" },
  income: { label: "Income", cls: "bg-[var(--success-soft)] text-[var(--success)]" },
  refund: { label: "Refund", cls: "bg-[var(--accent-soft)] text-[var(--accent)]" },
  transfer: { label: "Transfer", cls: "bg-[var(--surface-muted)] text-[var(--text-muted)]" },
  savings: { label: "Savings", cls: "bg-[var(--accent-soft)] text-[var(--accent)]" },
};

export function TransactionsPage() {
  const queryClient = useQueryClient();
  const [search, setSearch] = React.useState("");
  const [categoryFilter, setCategoryFilter] = React.useState("");
  const [kindFilter, setKindFilter] = React.useState("");
  const [reviewOnly, setReviewOnly] = React.useState(false);
  const [page, setPage] = React.useState(1);
  const [whyTx, setWhyTx] = React.useState<TransactionItem | null>(null);
  const [recatBusy, setRecatBusy] = React.useState(false);
  const [groupChoice, setGroupChoice] = React.useState<Record<string, string>>({});
  const [groupBusy, setGroupBusy] = React.useState<string | null>(null);

  const [undoTx, setUndoTx] = React.useState<{ id: string; merchant: string } | null>(null);
  const [feedback, setFeedback] = React.useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);
  const [editing, setEditing] = React.useState<TransactionItem | null>(null);
  const [editMerchant, setEditMerchant] = React.useState("");
  const [editAmount, setEditAmount] = React.useState("");
  const [editDate, setEditDate] = React.useState("");
  const [editDir, setEditDir] = React.useState<Direction>("debit");
  const [editCatId, setEditCatId] = React.useState("");
  const [editNote, setEditNote] = React.useState("");

  const catsQuery = useQuery({ queryKey: ["categories"], queryFn: financeApi.listCategories });
  const batchesQuery = useQuery({ queryKey: ["import-batches"], queryFn: financeApi.listBatches });
  const reviewGroupsQuery = useQuery({
    queryKey: ["review-groups"],
    queryFn: mlApi.listReviewGroups,
  });

  const params = new URLSearchParams({ page: String(page), page_size: "20" });
  if (search.trim()) params.set("q", search.trim());
  if (categoryFilter) params.set("category_id", categoryFilter);
  if (kindFilter) params.set("tx_kind", kindFilter);
  if (reviewOnly) params.set("needs_review", "true");

  const txQuery = useQuery({
    queryKey: ["transactions", search, categoryFilter, kindFilter, reviewOnly, page],
    queryFn: () => financeApi.listTransactions(params),
  });

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["transactions"] });
    void queryClient.invalidateQueries({ queryKey: ["import-batches"] });
    void queryClient.invalidateQueries({ queryKey: ["review-groups"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  const handleResolveGroup = async (groupKey: string, sampleTxId: string, sampleRaw: string) => {
    const catId = groupChoice[groupKey];
    if (!catId) return;
    setGroupBusy(groupKey);
    setFeedback(null);
    try {
      const res = await mlApi.submitFeedback({
        transaction_id: sampleTxId,
        merchant_raw: sampleRaw,
        corrected_category_id: catId,
        rule_pattern: groupKey,
        apply_to_existing: true,
      });
      setGroupChoice((prev) => {
        const next = { ...prev };
        delete next[groupKey];
        return next;
      });
      setFeedback({
        type: "success",
        text: `Applied rule "${res.rule_pattern}" to ${res.updated_existing_count} transaction(s). Only affects your account.`,
      });
      invalidateAll();
      void queryClient.invalidateQueries({ queryKey: ["merchant-rules"] });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof ApiError ? err.message : "Could not apply group category.",
      });
    } finally {
      setGroupBusy(null);
    }
  };

  const openEdit = (tx: TransactionItem) => {
    setEditing(tx);
    setEditMerchant(tx.merchant_raw);
    setEditAmount((tx.amount_paise / 100).toString());
    setEditDate(tx.tx_date);
    setEditDir(tx.direction);
    setEditCatId(tx.category_id ?? "");
    setEditNote(tx.note ?? "");
    setFeedback(null);
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    const paise = parseRupeesToPaise(editAmount);
    if (paise === null || paise <= 0) {
      setFeedback({ type: "error", text: "Enter a valid positive amount in ₹." });
      return;
    }
    try {
      await financeApi.updateTransaction(editing.id, {
        merchant_raw: editMerchant,
        amount_paise: paise,
        tx_date: editDate,
        direction: editDir,
        category_id: editCatId || null,
        note: editNote.trim() || null,
      });
      setEditing(null);
      setFeedback({ type: "success", text: "Transaction updated." });
      invalidateAll();
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof ApiError ? err.message : "Could not update transaction.",
      });
    }
  };

  const handleDelete = async (tx: TransactionItem) => {
    setFeedback(null);
    try {
      await financeApi.deleteTransaction(tx.id);
      setUndoTx({ id: tx.id, merchant: tx.merchant_raw });
      invalidateAll();
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof ApiError ? err.message : "Could not delete transaction.",
      });
    }
  };

  const handleUndoDelete = async () => {
    if (!undoTx) return;
    try {
      await financeApi.restoreTransaction(undoTx.id);
      setFeedback({ type: "success", text: `Restored "${undoTx.merchant}".` });
      setUndoTx(null);
      invalidateAll();
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof ApiError ? err.message : "Could not restore transaction.",
      });
    }
  };

  const handleUndoBatch = async (batchId: string) => {
    try {
      await financeApi.undoBatch(batchId);
      setFeedback({ type: "success", text: "Import batch undone." });
      invalidateAll();
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof ApiError ? err.message : "Could not undo import batch.",
      });
    }
  };

  const handleAutoCategorize = async () => {
    setFeedback(null);
    setRecatBusy(true);
    try {
      const res = await mlApi.recategorize();
      setFeedback({
        type: "success",
        text: `Updated ${res.updated_count} auto-categorised row(s); kept ${res.skipped_user_chosen_count} user-chosen row(s) untouched (${res.needs_review_count} need review).`,
      });
      invalidateAll();
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof ApiError ? err.message : "Could not run auto-categorisation.",
      });
    } finally {
      setRecatBusy(false);
    }
  };

  const data = txQuery.data;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Transactions</h1>
          <p className="text-sm text-[var(--text-muted)]">
            Search, filter, inspect &ldquo;Why?&rdquo;, or delete with instant undo.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            onClick={() => void handleAutoCategorize()}
            disabled={recatBusy}
          >
            <Sparkles className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
            {recatBusy ? "Categorising…" : "Auto-categorise"}
          </Button>
          <Link
            to="/add"
            className="inline-flex h-10 items-center justify-center rounded-lg bg-[var(--accent)] px-4 text-sm font-medium text-[var(--accent-fg)] hover:bg-[var(--accent-hover)]"
          >
            + Add / Import
          </Link>
        </div>
      </div>

      {undoTx && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3 text-sm"
        >
          <span>Deleted &ldquo;{undoTx.merchant}&rdquo;.</span>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="secondary" onClick={handleUndoDelete}>
              <Undo2 className="h-3.5 w-3.5" aria-hidden="true" />
              Undo
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setUndoTx(null)} aria-label="Dismiss">
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </div>
        </div>
      )}

      {feedback && (
        <div
          role="status"
          className={`flex items-center gap-2 rounded-xl p-3 text-sm ${
            feedback.type === "success"
              ? "bg-[var(--success-soft)] text-[var(--success)]"
              : "bg-[var(--danger-soft)] text-[var(--danger)]"
          }`}
        >
          {feedback.type === "success" ? (
            <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
          ) : (
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
          )}
          {feedback.text}
        </div>
      )}

      {(reviewGroupsQuery.data ?? []).length > 0 && (
        <Card className="space-y-3 border-[var(--warning)]/40 bg-[var(--warning-soft)]/35">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold flex items-center gap-1.5">
                <HelpCircle className="h-4 w-4 text-[var(--warning)]" aria-hidden="true" />
                Needs review — grouped by merchant
              </h2>
              <p className="text-xs text-[var(--text-muted)]">
                Pick a category once to resolve all low-confidence transactions for that merchant
                and save a personal rule.
              </p>
            </div>
            <span className="text-xs font-medium text-[var(--warning)] tabular-nums">
              {(reviewGroupsQuery.data ?? []).reduce((acc, g) => acc + g.transaction_count, 0)}{" "}
              item(s) in {(reviewGroupsQuery.data ?? []).length} group(s)
            </span>
          </div>
          <div className="space-y-2">
            {(reviewGroupsQuery.data ?? []).map((g) => (
              <div
                key={g.group_key}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3 text-xs"
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="font-medium text-sm text-[var(--text)] truncate">
                    {g.sample_merchant_raw}
                  </div>
                  <div className="text-[var(--text-muted)] tabular-nums">
                    {g.transaction_count} txn(s) · {formatInr(g.total_amount_paise)} ·{" "}
                    {g.earliest_date === g.latest_date
                      ? formatShortDate(g.latest_date)
                      : `${formatShortDate(g.earliest_date)} → ${formatShortDate(g.latest_date)}`}
                    {g.suggested_category_name
                      ? ` · ML leaned toward ${g.suggested_category_name} (low confidence)`
                      : ""}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <select
                    aria-label={`Category for ${g.group_key}`}
                    value={groupChoice[g.group_key] ?? ""}
                    onChange={(e) =>
                      setGroupChoice((prev) => ({ ...prev, [g.group_key]: e.target.value }))
                    }
                    className="h-9 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2 text-xs"
                  >
                    <option value="">Choose category…</option>
                    {(catsQuery.data ?? []).map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                  <Button
                    size="sm"
                    disabled={!groupChoice[g.group_key] || groupBusy === g.group_key}
                    onClick={() =>
                      void handleResolveGroup(
                        g.group_key,
                        g.sample_transaction_id,
                        g.sample_merchant_raw
                      )
                    }
                  >
                    {groupBusy === g.group_key
                      ? "Applying…"
                      : `Apply to all ${g.transaction_count}`}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}

      <Card className="p-4">
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="relative">
            <Search
              className="h-4 w-4 absolute left-3 top-3 text-[var(--text-muted)]"
              aria-hidden="true"
            />
            <Input
              aria-label="Search transactions"
              placeholder="Search merchant, note, ref…"
              className="pl-9"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>
          <select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(e) => {
              setCategoryFilter(e.target.value);
              setPage(1);
            }}
            className="h-10 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-sm text-[var(--text)]"
          >
            <option value="">All categories</option>
            {(catsQuery.data ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by type"
            value={kindFilter}
            onChange={(e) => {
              setKindFilter(e.target.value);
              setPage(1);
            }}
            className="h-10 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-sm text-[var(--text)]"
          >
            <option value="">All types</option>
            <option value="expense">Spending</option>
            <option value="refund">Refunds (reduce spend)</option>
            <option value="income">Income</option>
            <option value="transfer">Transfers (excluded)</option>
            <option value="savings">Savings (excluded)</option>
          </select>
        </div>
        <label className="mt-3 flex items-center gap-2 text-xs text-[var(--text-muted)] cursor-pointer w-fit">
          <input
            type="checkbox"
            checked={reviewOnly}
            onChange={(e) => {
              setReviewOnly(e.target.checked);
              setPage(1);
            }}
            className="h-4 w-4 rounded accent-[var(--accent)]"
          />
          Show only low-confidence rows needing review
        </label>
      </Card>

      {txQuery.isLoading ? (
        <Card className="py-10 text-center text-sm text-[var(--text-muted)]">
          Loading transactions…
        </Card>
      ) : txQuery.isError ? (
        <Card className="py-8 text-center space-y-2 text-sm text-[var(--danger)]">
          <div>Could not load transactions.</div>
          <Button variant="outline" size="sm" onClick={() => void txQuery.refetch()}>
            Retry
          </Button>
        </Card>
      ) : !data || data.items.length === 0 ? (
        <Card className="py-10 text-center space-y-3">
          <p className="text-sm text-[var(--text-muted)]">
            No transactions match your filters yet.
          </p>
          <Link
            to="/add"
            className="inline-flex h-10 items-center justify-center rounded-lg border border-[var(--border)] px-4 text-sm font-medium hover:bg-[var(--surface-muted)]"
          >
            Add manually, upload CSV, or paste SMS
          </Link>
        </Card>
      ) : (
        <Card className="p-0 overflow-hidden">
          <div className="divide-y divide-[var(--border)]">
            {data.items.map((tx) => {
              const badge = KIND_BADGE[tx.tx_kind];
              const isCredit = tx.direction === "credit";
              return (
                <div
                  key={tx.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 hover:bg-[var(--surface-muted)]/50"
                >
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className="h-2.5 w-2.5 rounded-full shrink-0"
                        style={{ backgroundColor: tx.category_color }}
                        aria-hidden="true"
                      />
                      <span className="font-medium text-sm truncate">{tx.merchant_raw}</span>
                      <span
                        className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${badge.cls}`}
                      >
                        {badge.label}
                      </span>
                      {tx.needs_review && (
                        <span className="inline-flex items-center gap-1 rounded-md bg-[var(--danger-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--danger)]">
                          <HelpCircle className="h-3 w-3" aria-hidden="true" />
                          Needs review
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-[var(--text-muted)] tabular-nums">
                      {formatShortDate(tx.tx_date)} · {tx.category_name} · {tx.source.toUpperCase()}
                      {tx.confidence_band ? ` · ${tx.confidence_band}` : ""}
                      {tx.bank_ref ? ` · Ref ${tx.bank_ref}` : ""}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {tx.explanation_json && (
                      <Button
                        variant="outline"
                        size="sm"
                        aria-label={`Why ${tx.merchant_raw}`}
                        onClick={() => setWhyTx(tx)}
                      >
                        Why?
                      </Button>
                    )}
                    <span
                      className={`font-mono font-semibold text-sm tabular-nums ${
                        isCredit ? "text-[var(--success)]" : "text-[var(--text)]"
                      }`}
                    >
                      {isCredit ? "+" : "-"}
                      {formatInr(tx.amount_paise)}
                    </span>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Edit ${tx.merchant_raw}`}
                      onClick={() => openEdit(tx)}
                    >
                      <Edit3 className="h-4 w-4" aria-hidden="true" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Delete ${tx.merchant_raw}`}
                      onClick={() => void handleDelete(tx)}
                    >
                      <Trash2 className="h-4 w-4 text-[var(--danger)]" aria-hidden="true" />
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
          <div className="flex items-center justify-between px-4 py-3 border-t border-[var(--border)] text-xs text-[var(--text-muted)]">
            <span className="tabular-nums">
              {data.total} total · Page {data.page} of {data.total_pages}
            </span>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                Previous
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={page >= data.total_pages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        </Card>
      )}

      {editing && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Edit transaction"
        >
          <Card className="w-full max-w-md space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold">Edit transaction</h2>
              <Button
                variant="ghost"
                size="icon"
                aria-label="Close"
                onClick={() => setEditing(null)}
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
            <form onSubmit={handleSaveEdit} className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="ed-merchant">Merchant / note</Label>
                <Input
                  id="ed-merchant"
                  value={editMerchant}
                  onChange={(e) => setEditMerchant(e.target.value)}
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <Label htmlFor="ed-amt">Amount (₹)</Label>
                  <Input
                    id="ed-amt"
                    className="font-mono tabular-nums"
                    value={editAmount}
                    onChange={(e) => setEditAmount(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="ed-date">Date</Label>
                  <Input
                    id="ed-date"
                    type="date"
                    value={editDate}
                    onChange={(e) => setEditDate(e.target.value)}
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <Label htmlFor="ed-dir">Type</Label>
                  <select
                    id="ed-dir"
                    value={editDir}
                    onChange={(e) => setEditDir(e.target.value as Direction)}
                    className="h-10 w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2 text-sm"
                  >
                    <option value="debit">Debit</option>
                    <option value="credit">Credit</option>
                  </select>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="ed-cat">Category</Label>
                  <select
                    id="ed-cat"
                    value={editCatId}
                    onChange={(e) => setEditCatId(e.target.value)}
                    className="h-10 w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2 text-sm"
                  >
                    {(catsQuery.data ?? []).map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor="ed-note">Optional note</Label>
                <Input
                  id="ed-note"
                  value={editNote}
                  onChange={(e) => setEditNote(e.target.value)}
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" onClick={() => setEditing(null)}>
                  Cancel
                </Button>
                <Button type="submit">Save</Button>
              </div>
            </form>
          </Card>
        </div>
      )}

      {(batchesQuery.data ?? []).length > 0 && (
        <Card className="space-y-3">
          <h2 className="text-sm font-semibold">Recent import batches</h2>
          <div className="space-y-2">
            {(batchesQuery.data ?? []).slice(0, 5).map((b) => (
              <div
                key={b.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[var(--surface-muted)] p-3 text-xs"
              >
                <div>
                  <div className="font-medium text-[var(--text)]">
                    {b.filename_sanitized ?? b.source_type.toUpperCase()} · {b.status}
                  </div>
                  <div className="text-[var(--text-muted)] tabular-nums">
                    Imported {b.imported_rows} · Skipped {b.skipped_duplicate_rows} dups ·{" "}
                    {b.error_rows} errors
                  </div>
                </div>
                {b.status === "completed" && b.imported_rows > 0 && (
                  <Button size="sm" variant="outline" onClick={() => void handleUndoBatch(b.id)}>
                    <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                    Undo batch
                  </Button>
                )}
              </div>
            ))}
          </div>
        </Card>
      )}
      <WhySheet
        open={whyTx !== null}
        title={whyTx ? `Why "${whyTx.category_name}" for ${whyTx.merchant_raw}?` : "Why?"}
        merchantText={whyTx?.merchant_raw}
        explanation={whyTx?.explanation_json ?? null}
        categories={catsQuery.data}
        onClose={() => setWhyTx(null)}
        onCorrect={async (catId) => {
          if (!whyTx) return;
          const res = await mlApi.submitFeedback({
            transaction_id: whyTx.id,
            merchant_raw: whyTx.merchant_raw,
            corrected_category_id: catId,
            apply_to_existing: true,
          });
          setFeedback({
            type: "success",
            text: `Saved personal rule "${res.rule_pattern}" (updated ${res.updated_existing_count} transaction(s)). Applies only to your account.`,
          });
          invalidateAll();
          void queryClient.invalidateQueries({ queryKey: ["merchant-rules"] });
        }}
      />
    </div>
  );
}
