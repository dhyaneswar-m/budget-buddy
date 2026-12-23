import { AlertTriangle, CheckCircle2, HelpCircle, Sparkles, X } from "lucide-react";
import * as React from "react";
import { Button } from "@/components/ui/button";
import type { CategoryItem } from "@/lib/financeApi";
import { formatDatesInText, formatInr } from "@/lib/format";
import type { ExplanationPayload } from "@/lib/mlApi";

function formatContribution(value: number, unit: string, showPlus = false): string {
  if (unit.toUpperCase() === "INR") {
    const sign = showPlus && value >= 0 ? "+" : "";
    return `${sign}${formatInr(Math.round(value * 100))}`;
  }
  return `${showPlus && value >= 0 ? "+" : ""}${value.toFixed(3)}`;
}

interface WhySheetProps {
  open: boolean;
  title: string;
  merchantText?: string;
  explanation: ExplanationPayload | null;
  categories?: CategoryItem[];
  onClose: () => void;
  onCorrect?: (categoryId: string) => Promise<void>;
}

const CONF_META = {
  high: {
    label: "High confidence",
    cls: "bg-[var(--success-soft)] text-[var(--success)]",
    Icon: CheckCircle2,
  },
  medium: {
    label: "Medium confidence",
    cls: "bg-[var(--warning-soft)] text-[var(--warning)]",
    Icon: AlertTriangle,
  },
  low: {
    label: "Low confidence — please choose",
    cls: "bg-[var(--danger-soft)] text-[var(--danger)]",
    Icon: HelpCircle,
  },
} as const;

export function WhySheet({
  open,
  title,
  merchantText,
  explanation,
  categories,
  onClose,
  onCorrect,
}: WhySheetProps) {
  const [selectedCat, setSelectedCat] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  const closeBtnRef = React.useRef<HTMLButtonElement | null>(null);
  const openerRef = React.useRef<HTMLElement | null>(null);

  React.useEffect(() => {
    if (!open) return;
    openerRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    closeBtnRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      openerRef.current?.focus();
    };
  }, [open, onClose]);

  if (!open || !explanation) return null;

  const conf = CONF_META[explanation.confidence];
  const ConfIcon = conf.Icon;
  const isCategoryReview = Boolean(categories && categories.length > 0 && onCorrect);
  const confLabel =
    explanation.confidence === "low" && !isCategoryReview ? "Low confidence" : conf.label;
  const maxAbs = Math.max(0.001, ...explanation.components.map((c) => Math.abs(c.value)));
  const componentSum = explanation.components.reduce((acc, c) => acc + c.value, 0);
  const sumMatches = Math.abs(componentSum - explanation.total_value) < 0.001;

  // Highlight matching n-gram / keyword spans in the normalized merchant text.
  const normEvidence =
    explanation.evidence.find((e) => e.type === "normalized_merchant")?.label ?? merchantText ?? "";
  const highlightFlags = new Array<boolean>(normEvidence.length).fill(false);
  for (const c of explanation.components) {
    if (c.highlight_span && c.direction === "positive") {
      const [s, e] = c.highlight_span;
      for (let i = Math.max(0, s); i < Math.min(normEvidence.length, e); i++) {
        highlightFlags[i] = true;
      }
    }
  }

  const handleTeach = async () => {
    if (!onCorrect || !selectedCat) return;
    setSaving(true);
    try {
      await onCorrect(selectedCat);
      setSelectedCat("");
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end md:items-stretch md:justify-end bg-black/50"
      role="dialog"
      aria-modal="true"
      aria-label={`Why explanation for ${title}`}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full md:w-[440px] max-h-[88vh] md:max-h-full overflow-y-auto rounded-t-2xl md:rounded-none border-t md:border-t-0 md:border-l border-[var(--border)] bg-[var(--surface)] p-5 space-y-4 shadow-xl">
        <div className="flex items-start justify-between gap-2">
          <div className="space-y-1">
            <div className="flex items-center gap-1.5 text-xs font-medium text-[var(--accent)]">
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              Why? · Explainable AI
            </div>
            <h2 className="text-lg font-semibold leading-snug">{title}</h2>
          </div>
          <Button
            ref={closeBtnRef}
            variant="ghost"
            size="icon"
            onClick={onClose}
            aria-label="Close Why panel"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${conf.cls}`}
          >
            <ConfIcon className="h-3.5 w-3.5" aria-hidden="true" />
            {confLabel} · {Math.round(explanation.confidence_score * 100)}%
          </span>
          <span className="rounded-full bg-[var(--surface-muted)] px-2.5 py-1 text-[11px] font-mono text-[var(--text-muted)]">
            {explanation.method}
          </span>
        </div>

        <p className="text-sm text-[var(--text)] leading-relaxed">
          {formatDatesInText(explanation.headline)}
        </p>

        {normEvidence && (
          <div className="space-y-1">
            <div className="text-xs font-medium text-[var(--text-muted)]">
              Matched text (highlighted patterns pushed the score up)
            </div>
            <div className="rounded-xl bg-[var(--surface-muted)] p-3 font-mono text-xs break-words">
              {normEvidence.split("").map((ch, idx) =>
                highlightFlags[idx] ? (
                  <mark
                    key={idx}
                    className="rounded-xs bg-[var(--accent)]/25 text-[var(--text)] font-semibold px-[0.5px]"
                  >
                    {ch}
                  </mark>
                ) : (
                  <span key={idx}>{ch}</span>
                )
              )}
            </div>
          </div>
        )}

        {explanation.components.length > 0 && (
          <div className="space-y-2.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-[var(--text)]">
                Exact contributions ({explanation.unit})
              </span>
              <span className="font-mono tabular-nums text-[var(--text-muted)]">
                Sum {formatContribution(componentSum, explanation.unit)} {sumMatches ? "✓" : ""}
              </span>
            </div>
            <div className="space-y-2">
              {explanation.components.map((comp, idx) => {
                const widthPct = Math.max(4, Math.round((Math.abs(comp.value) / maxAbs) * 100));
                const isPos = comp.value >= 0;
                return (
                  <div key={`${comp.label}-${idx}`} className="space-y-0.5 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-[var(--text)]">{comp.label}</span>
                      <span
                        className={`font-mono tabular-nums shrink-0 ${
                          isPos ? "text-[var(--success)]" : "text-[var(--danger)]"
                        }`}
                      >
                        {formatContribution(comp.value, explanation.unit, true)}
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-[var(--surface-muted)] overflow-hidden">
                      <div
                        className={`h-full rounded-full ${
                          isPos ? "bg-[var(--accent)]" : "bg-[var(--danger)]"
                        }`}
                        style={{ width: `${widthPct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
            <div className="flex items-center justify-between border-t border-[var(--border)] pt-2 text-xs font-semibold font-mono tabular-nums">
              <span>Total {explanation.unit}</span>
              <span>{formatContribution(explanation.total_value, explanation.unit)}</span>
            </div>
          </div>
        )}

        <div className="rounded-xl bg-[var(--surface-muted)] p-3 text-[11px] font-mono text-[var(--text-muted)] break-words">
          {formatDatesInText(explanation.formula)}
        </div>

        {explanation.caveats.length > 0 && (
          <ul className="space-y-1 text-xs text-[var(--text-muted)] list-disc pl-4">
            {explanation.caveats.map((c, i) => (
              <li key={i}>{formatDatesInText(c)}</li>
            ))}
          </ul>
        )}

        {onCorrect && categories && categories.length > 0 && (
          <div className="space-y-2 border-t border-[var(--border)] pt-4">
            <div className="text-xs font-semibold">Wrong category? Teach Budget Buddy</div>
            <p className="text-xs text-[var(--text-muted)]">
              Creates a personal rule for your account only (never affects other users).
            </p>
            <div className="flex gap-2">
              <select
                aria-label="Correct category"
                value={selectedCat}
                onChange={(e) => setSelectedCat(e.target.value)}
                className="h-10 flex-1 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2 text-sm"
              >
                <option value="">Select category…</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
              <Button disabled={!selectedCat || saving} onClick={() => void handleTeach()}>
                {saving ? "Saving…" : "Save rule"}
              </Button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
