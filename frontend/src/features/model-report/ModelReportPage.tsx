import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, FlaskConical, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/primitives";
import { mlApi } from "@/lib/mlApi";

function pct(val: number): string {
  return `${(val * 100).toFixed(1)}%`;
}

export function ModelReportPage() {
  const reportQuery = useQuery({
    queryKey: ["model-report"],
    queryFn: mlApi.getModelReport,
  });

  if (reportQuery.isLoading) {
    return (
      <Card className="py-12 text-center text-sm text-[var(--text-muted)]">
        Loading model report…
      </Card>
    );
  }
  if (reportQuery.isError || !reportQuery.data) {
    return (
      <Card className="py-10 text-center space-y-3 text-sm text-[var(--danger)]">
        <div>Could not load model report.</div>
        <Button variant="outline" size="sm" onClick={() => void reportQuery.refetch()}>
          Retry
        </Button>
      </Card>
    );
  }

  const r = reportQuery.data;
  const maxCell = Math.max(1, ...r.confusion_matrix.flat());

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <div className="flex items-center gap-2 text-xs font-medium text-[var(--accent)]">
          <FlaskConical className="h-4 w-4" aria-hidden="true" />
          Version {r.model_version}
        </div>
        <h1 className="text-2xl font-semibold tracking-tight">ML Model Report</h1>
        <p className="text-sm text-[var(--text-muted)]">
          Honest evaluation on <strong>100% unseen merchants</strong> (3-way stratified merchant
          split — test set never used for tuning).
        </p>
      </div>

      <div
        role="note"
        className="flex items-start gap-2.5 rounded-2xl border border-[var(--warning)]/40 bg-[var(--warning-soft)] p-4 text-xs sm:text-sm text-[var(--warning)]"
      >
        <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
        <span>
          <strong>Synthetic data notice:</strong> Results below are measured on synthetic Indian
          transaction templates and <strong>do not prove real-world bank statement accuracy</strong>
          . Real-world accuracy depends on messy bank narrations and P2P UPI habits.
        </span>
      </div>

      {/* ML-only vs Baselines vs Cascade (reported separately!) */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="space-y-1">
          <div className="text-xs text-[var(--text-muted)]">Baseline · Majority Guess</div>
          <div className="text-2xl font-semibold font-mono tabular-nums">
            {pct(r.baselines.majority_dummy.accuracy)}
          </div>
          <div className="text-xs text-[var(--text-muted)] tabular-nums">
            Macro-F1: {r.baselines.majority_dummy.macro_f1.toFixed(3)}
          </div>
        </Card>
        <Card className="space-y-1">
          <div className="text-xs text-[var(--text-muted)]">Baseline · Word TF-IDF</div>
          <div className="text-2xl font-semibold font-mono tabular-nums">
            {pct(r.baselines.word_tfidf_logreg.accuracy)}
          </div>
          <div className="text-xs text-[var(--text-muted)] tabular-nums">
            Macro-F1: {r.baselines.word_tfidf_logreg.macro_f1.toFixed(3)}
          </div>
        </Card>
        <Card className="space-y-1 border-[var(--accent)]/40">
          <div className="text-xs font-medium text-[var(--accent)]">ML-Only (no rules)</div>
          <div className="text-2xl font-semibold font-mono tabular-nums">
            {pct(r.ml_only_metrics.accuracy)}
          </div>
          <div className="text-xs text-[var(--text-muted)] tabular-nums">
            Macro-F1: {r.ml_only_metrics.macro_f1.toFixed(3)}
          </div>
        </Card>
        <Card className="space-y-1">
          <div className="text-xs text-[var(--text-muted)]">Rules + ML Cascade</div>
          <div className="text-2xl font-semibold font-mono tabular-nums">
            {pct(r.cascade_with_keyword_rules_metrics.accuracy)}
          </div>
          <div className="text-xs text-[var(--text-muted)] tabular-nums">
            Macro-F1: {r.cascade_with_keyword_rules_metrics.macro_f1.toFixed(3)} (
            {pct(r.cascade_with_keyword_rules_metrics.keyword_rule_coverage)} rule hits)
          </div>
        </Card>
      </div>

      {/* Abstention & Calibration */}
      <div className="grid gap-4 md:grid-cols-2">
        <Card className="space-y-2 text-sm">
          <h2 className="font-semibold flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
            Selective confidence (asks instead of guessing)
          </h2>
          <p className="text-xs text-[var(--text-muted)]">
            When calibrated probability is below {pct(r.thresholds.medium)}, Budget Buddy flags the
            transaction for review instead of guessing.
          </p>
          <div className="grid grid-cols-2 gap-3 pt-1">
            <div className="rounded-xl bg-[var(--surface-muted)] p-3">
              <div className="text-xs text-[var(--text-muted)]">Abstention rate</div>
              <div className="text-lg font-mono font-semibold tabular-nums">
                {pct(r.ml_only_metrics.abstention_rate)}
              </div>
            </div>
            <div className="rounded-xl bg-[var(--success-soft)] p-3">
              <div className="text-xs text-[var(--text-muted)]">Accuracy when confident</div>
              <div className="text-lg font-mono font-semibold tabular-nums text-[var(--success)]">
                {pct(r.ml_only_metrics.accuracy_when_confident)}
              </div>
            </div>
          </div>
        </Card>

        <Card className="space-y-2 text-sm">
          <h2 className="font-semibold">Calibration &amp; split hygiene</h2>
          <div className="text-xs text-[var(--text-muted)] space-y-1 tabular-nums">
            <div>
              Temperature scalar (fitted on val merchants only):{" "}
              <strong className="font-mono text-[var(--text)]">
                T = {r.calibration.temperature.toFixed(4)}
              </strong>
            </div>
            <div>
              ECE (Expected Calibration Error): {r.calibration.ece_before.toFixed(3)} →{" "}
              <strong className="text-[var(--text)]">{r.calibration.ece_after.toFixed(3)}</strong>
            </div>
            <div>
              Brier score: {r.calibration.brier_before.toFixed(3)} →{" "}
              <strong className="text-[var(--text)]">{r.calibration.brier_after.toFixed(3)}</strong>
            </div>
            <div>
              Merchants: {r.merchant_counts.train} train / {r.merchant_counts.val} val /{" "}
              {r.merchant_counts.test} test ·{" "}
              <strong className="text-[var(--success)]">
                overlap = {r.merchant_counts.overlap_train_test}
              </strong>
            </div>
            <div>
              Samples: {r.sample_counts.train} train / {r.sample_counts.val} val /{" "}
              {r.sample_counts.test} test
            </div>
          </div>
        </Card>
      </div>

      {/* Fresh unseen benchmark comparison (v0.3.0 vs v0.4.0) */}
      {r.comparison_vs_previous && (
        <Card className="space-y-3 border-[var(--accent)]/30">
          <div>
            <h2 className="text-base font-semibold">Before vs After on fresh unseen merchants</h2>
            <p className="text-xs text-[var(--text-muted)]">
              {r.comparison_vs_previous.evaluation_set}
            </p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-[var(--surface-muted)] text-[var(--text-muted)]">
                <tr>
                  <th className="px-3 py-2">Metric</th>
                  <th className="px-3 py-2 text-right">
                    Old ({r.comparison_vs_previous.previous_version})
                  </th>
                  <th className="px-3 py-2 text-right">New ({r.model_version})</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)] font-mono tabular-nums">
                <tr>
                  <td className="px-3 py-2 font-sans">ML-Only Accuracy</td>
                  <td className="px-3 py-2 text-right">
                    {pct(r.comparison_vs_previous.previous_ml_only.accuracy)}
                  </td>
                  <td className="px-3 py-2 text-right font-semibold">
                    {pct(r.comparison_vs_previous.new_ml_only.accuracy)}
                  </td>
                </tr>
                <tr>
                  <td className="px-3 py-2 font-sans">ML-Only Macro-F1</td>
                  <td className="px-3 py-2 text-right">
                    {r.comparison_vs_previous.previous_ml_only.macro_f1.toFixed(3)}
                  </td>
                  <td className="px-3 py-2 text-right font-semibold">
                    {r.comparison_vs_previous.new_ml_only.macro_f1.toFixed(3)}
                  </td>
                </tr>
                <tr>
                  <td className="px-3 py-2 font-sans">Accuracy when confident (≥45%)</td>
                  <td className="px-3 py-2 text-right">
                    {pct(r.comparison_vs_previous.previous_ml_only.accuracy_when_confident)}
                  </td>
                  <td className="px-3 py-2 text-right font-semibold">
                    {pct(r.comparison_vs_previous.new_ml_only.accuracy_when_confident)}
                  </td>
                </tr>
                <tr>
                  <td className="px-3 py-2 font-sans">Abstention rate (&lt;45%)</td>
                  <td className="px-3 py-2 text-right">
                    {pct(r.comparison_vs_previous.previous_ml_only.abstention_rate)}
                  </td>
                  <td className="px-3 py-2 text-right">
                    {pct(r.comparison_vs_previous.new_ml_only.abstention_rate)}
                  </td>
                </tr>
                <tr>
                  <td className="px-3 py-2 font-sans">Calibration ECE (after T)</td>
                  <td className="px-3 py-2 text-right">
                    {r.comparison_vs_previous.previous_ml_only.ece_after.toFixed(3)}
                  </td>
                  <td className="px-3 py-2 text-right">
                    {r.comparison_vs_previous.new_ml_only.ece_after.toFixed(3)}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Per-class precision / recall / F1 */}
      <Card className="space-y-3">
        <h2 className="text-base font-semibold">Per-class metrics (ML-only, unseen merchants)</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-[var(--surface-muted)] text-[var(--text-muted)]">
              <tr>
                <th className="px-3 py-2">Category</th>
                <th className="px-3 py-2 text-right">Precision</th>
                <th className="px-3 py-2 text-right">Recall</th>
                <th className="px-3 py-2 text-right">F1</th>
                <th className="px-3 py-2 text-right">Support</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {r.per_class.map((row) => (
                <tr key={row.category_slug}>
                  <td className="px-3 py-2 font-mono">{row.category_slug}</td>
                  <td className="px-3 py-2 text-right font-mono tabular-nums">
                    {pct(row.precision)}
                  </td>
                  <td className="px-3 py-2 text-right font-mono tabular-nums">{pct(row.recall)}</td>
                  <td className="px-3 py-2 text-right font-mono tabular-nums font-semibold">
                    {row.f1.toFixed(3)}
                  </td>
                  <td className="px-3 py-2 text-right font-mono tabular-nums">{row.support}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Confusion matrix */}
      <Card className="space-y-3">
        <h2 className="text-base font-semibold">
          Confusion matrix (rows = true, cols = predicted)
        </h2>
        <div className="overflow-x-auto">
          <table className="text-[10px] font-mono border-collapse">
            <thead>
              <tr>
                <th className="p-1 text-left sticky left-0 bg-[var(--surface)]">True \ Pred</th>
                {r.labels.map((lbl) => (
                  <th key={lbl} className="p-1 font-normal text-[var(--text-muted)]" title={lbl}>
                    {lbl.slice(0, 4)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {r.confusion_matrix.map((row, ri) => (
                <tr key={r.labels[ri]}>
                  <td className="p-1 pr-2 font-medium sticky left-0 bg-[var(--surface)] whitespace-nowrap">
                    {r.labels[ri]}
                  </td>
                  {row.map((val, ci) => {
                    const intensity = val === 0 ? 0 : val / maxCell;
                    const useDarkCell = intensity >= 0.55;
                    const bgAlpha = val === 0 ? 0 : Math.min(0.32, 0.08 + intensity * 0.24);
                    return (
                      <td
                        key={`${ri}-${ci}`}
                        className={`p-1.5 text-center tabular-nums border border-[var(--border)]/40 ${
                          useDarkCell ? "bg-[#0F766E] text-white font-semibold" : ""
                        }`}
                        style={
                          val > 0 && !useDarkCell
                            ? { backgroundColor: `rgba(15, 118, 110, ${bgAlpha.toFixed(2)})` }
                            : undefined
                        }
                        title={`True ${r.labels[ri]} -> Pred ${r.labels[ci]}: ${val}`}
                      >
                        {val || "·"}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card className="space-y-2">
        <h2 className="text-base font-semibold">Known limitations</h2>
        <ul className="list-disc pl-5 text-xs sm:text-sm text-[var(--text-muted)] space-y-1">
          {r.limitations.map((item, i) => (
            <li key={i}>{item}</li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
