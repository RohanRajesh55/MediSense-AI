import { useState } from "react";
import type { FDADrugSafetyReport, StructuredInteractionWarning } from "../types";
import { extractAllFdaSentences, formatFdaParagraphs } from "../utils/formatFda";
import { ExpandableText } from "./ExpandableText";

interface DrugSafetyPanelProps {
  reports: FDADrugSafetyReport[];
  structuredInteractions?: StructuredInteractionWarning[];
  viewMode?: "patient" | "research";
}

const OVERFLOW_NOTICE_RE = /^\+\d+\s+more\s+items?\s+on\s+the\s+full\s+FDA\s+label\.$/;

function OfficialLabelReader({
  text,
  summaryLabel = "Read official FDA label text",
  tone = "neutral",
}: {
  text: string;
  summaryLabel?: string;
  tone?: "neutral" | "danger";
}) {
  const [showAllParas, setShowAllParas] = useState(false);
  const paragraphs = formatFdaParagraphs(text, 380);
  if (paragraphs.length === 0) return null;

  const initialCount = 3;
  const visible = showAllParas ? paragraphs : paragraphs.slice(0, initialCount);
  const hiddenCount = paragraphs.length - initialCount;
  const linkClass =
    tone === "danger"
      ? "text-xs font-semibold text-[#B91C1C] underline hover:text-[#7F1D1D]"
      : "text-xs font-semibold text-[#0F766E] hover:underline";

  return (
    <details className={`mt-3 text-xs ${tone === "danger" ? "text-[#991B1B]" : "text-[#4B5563]"}`}>
      <summary
        className={`cursor-pointer font-semibold ${
          tone === "danger" ? "text-[#B91C1C]" : "text-[#0F766E]"
        } hover:underline`}
      >
        {summaryLabel}
      </summary>
      <div
        className={`mt-2.5 max-w-[68ch] space-y-3 rounded-md border bg-[#FFFFFF] p-4 text-[14px] leading-[1.7] text-[#1F2937] ${
          tone === "danger" ? "border-[#FECACA]" : "border-[#E5E7EB]"
        }`}
      >
        {visible.map((para, idx) => (
          <p key={`p-${idx}`}>{para}</p>
        ))}
        {hiddenCount > 0 && (
          <button
            type="button"
            onClick={() => setShowAllParas((prev) => !prev)}
            className={linkClass}
          >
            {showAllParas
              ? "Show fewer paragraphs"
              : `Read remaining ${hiddenCount} ${hiddenCount === 1 ? "paragraph" : "paragraphs"}`}
          </button>
        )}
      </div>
    </details>
  );
}

export function PopulationCard({
  label,
  items,
  fullText,
}: {
  label: string;
  items: string[];
  fullText?: string;
}) {
  if (items.length === 0) return null;

  const bulletItems = items.filter((item) => !OVERFLOW_NOTICE_RE.test(item));
  const overflowNotices = items.filter((item) => OVERFLOW_NOTICE_RE.test(item));
  const count = bulletItems.length > 0 ? bulletItems.length : items.length;

  return (
    <details className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-4">
      <summary className="cursor-pointer text-xs font-bold uppercase tracking-wider text-[#1F2937] hover:text-[#0F766E]">
        {label} ({count})
      </summary>
      {bulletItems.length > 0 && (
        <ul className="mt-2.5 max-w-[68ch] list-disc space-y-2.5 pl-4 text-[14.5px] leading-[1.65] text-[#1F2937]">
          {bulletItems.map((item, i) => (
            <li key={`${label}-${i}`}>
              <ExpandableText text={item} previewChars={200} />
            </li>
          ))}
        </ul>
      )}
      {overflowNotices.map((notice, i) => (
        <p key={`${label}-overflow-${i}`} className="mt-2.5 text-xs text-[#4B5563]">
          {notice}
        </p>
      ))}
      {fullText && <OfficialLabelReader text={fullText} />}
    </details>
  );
}

function BulletGroup({
  title,
  rawText,
  fullRawText,
  maxBullets = 3,
}: {
  title: string;
  rawText: string | null | undefined;
  fullRawText?: string | null;
  maxBullets?: number;
}) {
  const [showAllBullets, setShowAllBullets] = useState(false);
  const effectiveText = fullRawText || rawText;
  const allBullets = extractAllFdaSentences(effectiveText);
  if (allBullets.length === 0) return null;

  const visibleBullets = showAllBullets ? allBullets : allBullets.slice(0, maxBullets);
  const hiddenCount = allBullets.length - maxBullets;

  return (
    <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-4 sm:p-5">
      <h4 className="text-xs font-bold uppercase tracking-wider text-[#1F2937]">{title}</h4>
      <ul className="mt-3 max-w-[68ch] list-disc space-y-2.5 pl-5 text-[15px] leading-[1.65] text-[#1F2937]">
        {visibleBullets.map((line, i) => (
          <li key={`${title}-${i}`}>
            <ExpandableText text={line} previewChars={180} />
          </li>
        ))}
      </ul>
      {hiddenCount > 0 && (
        <button
          type="button"
          onClick={() => setShowAllBullets((prev) => !prev)}
          className="mt-3 text-xs font-semibold text-[#0F766E] hover:underline"
        >
          {showAllBullets ? "Show fewer points" : `Show ${hiddenCount} more ${hiddenCount === 1 ? "point" : "points"}`}
        </button>
      )}
      {effectiveText && <OfficialLabelReader text={effectiveText} />}
    </div>
  );
}

function BoxedWarningCallout({
  summaryText,
  fullRawText,
}: {
  summaryText: string | null;
  fullRawText?: string | null;
}) {
  const [showAllBullets, setShowAllBullets] = useState(false);
  const effectiveText = fullRawText || summaryText;
  const allBullets = extractAllFdaSentences(effectiveText);
  if (allBullets.length === 0) return null;

  const visibleBullets = showAllBullets ? allBullets : allBullets.slice(0, 3);
  const hiddenCount = allBullets.length - 3;

  return (
    <div className="mt-4 rounded-md border border-[#FECACA] bg-[#FEF2F2] p-4 sm:p-5">
      <div className="text-xs font-bold uppercase tracking-wider text-[#B91C1C]">
        FDA Boxed Warning — Key Points
      </div>
      <ul className="mt-3 max-w-[68ch] list-disc space-y-2.5 pl-5 text-[15px] leading-[1.65] text-[#7F1D1D]">
        {visibleBullets.map((point, i) => (
          <li key={`bw-${i}`}>
            <ExpandableText
              text={point}
              previewChars={180}
              buttonClassName="ml-1.5 inline font-semibold text-[#B91C1C] underline hover:text-[#7F1D1D] focus:outline-none"
            />
          </li>
        ))}
      </ul>
      {hiddenCount > 0 && (
        <button
          type="button"
          onClick={() => setShowAllBullets((prev) => !prev)}
          className="mt-3 text-xs font-semibold text-[#B91C1C] underline hover:text-[#7F1D1D]"
        >
          {showAllBullets ? "Show fewer points" : `Show ${hiddenCount} more ${hiddenCount === 1 ? "point" : "points"}`}
        </button>
      )}
      {effectiveText && (
        <OfficialLabelReader
          text={effectiveText}
          summaryLabel="Read full verbatim FDA boxed warning"
          tone="danger"
        />
      )}
    </div>
  );
}

function FaersForestPlot({ signals }: { signals: FDADrugSafetyReport["faers_top_reactions"] }) {
  const plotted = signals.filter(
    (s) =>
      typeof s.ror === "number" &&
      typeof s.ror_ci_low === "number" &&
      typeof s.ror_ci_high === "number" &&
      s.ror > 0 &&
      s.ror_ci_low > 0 &&
      s.ror_ci_high >= s.ror_ci_low,
  );
  if (plotted.length === 0) return null;

  // Log10 scale mapped cleanly alongside left reaction labels (plot track in [86, 212]).
  const allVals = plotted.flatMap((s) => [s.ror_ci_low as number, s.ror_ci_high as number, 1, 2]);
  const minLog = Math.min(-0.6, ...allVals.map((v) => Math.log10(v)));
  const maxLog = Math.max(0.8, ...allVals.map((v) => Math.log10(v)));
  const span = Math.max(0.5, maxLog - minLog);
  const toX = (val: number) => 88 + ((Math.log10(Math.max(0.05, val)) - minLog) / span) * 124;
  const nullX = toX(1);
  const rowH = 18;
  const height = plotted.length * rowH + 18;

  return (
    <div className="mt-4 rounded border border-[#E5E7EB] bg-[#F8F9FA] p-3.5">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-[#4B5563]">
        <span className="font-bold uppercase tracking-wider text-[#1F2937]">
          Disproportionality Forest Plot (ROR &amp; 95% CI)
        </span>
        <span className="text-[11px] text-[#6B7280]">Evans: PRR≥2, χ²≥4, ROR₀₂₅&gt;1</span>
      </div>
      <svg
        viewBox={`0 0 220 ${height}`}
        className="block w-full"
        role="img"
        aria-label="Reporting Odds Ratio 95% confidence interval forest plot"
      >
        <line
          x1={nullX}
          y1={4}
          x2={nullX}
          y2={height - 14}
          stroke="#9CA3AF"
          strokeWidth="1"
          strokeDasharray="2 2"
        />
        <text x={nullX} y={height - 3} fontSize="5.8" fill="#6B7280" textAnchor="middle">
          ROR = 1
        </text>
        {plotted.map((sig, i) => {
          const y = 11 + i * rowH;
          const xLow = toX(sig.ror_ci_low as number);
          const xHigh = toX(sig.ror_ci_high as number);
          const xMid = toX(sig.ror as number);
          const color = sig.is_disproportionality_signal ? "#B91C1C" : "#0F766E";
          const shortLabel = sig.term.length > 21 ? `${sig.term.slice(0, 19)}…` : sig.term;
          return (
            <g key={sig.term}>
              <text x="0" y={y + 2} fontSize="5.5" fill="#374151" fontWeight="500">
                {shortLabel}
              </text>
              <line x1={xLow} y1={y} x2={xHigh} y2={y} stroke={color} strokeWidth="1.5" />
              <line x1={xLow} y1={y - 3} x2={xLow} y2={y + 3} stroke={color} strokeWidth="1.2" />
              <line x1={xHigh} y1={y - 3} x2={xHigh} y2={y + 3} stroke={color} strokeWidth="1.2" />
              <circle cx={xMid} cy={y} r="2.8" fill={color} />
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function FaersChart({
  report,
  isResearch = true,
}: {
  report: FDADrugSafetyReport;
  isResearch?: boolean;
}) {
  const signals = report.faers_top_reactions.slice(0, 6);
  if (signals.length === 0) {
    return (
      <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-4 text-sm text-[#4B5563]">
        No post-market adverse-event reports matched this medication query.
      </div>
    );
  }

  const maxCount = Math.max(1, ...signals.map((s) => s.report_count));
  const totalTop = signals.reduce((sum, s) => sum + s.report_count, 0);

  return (
    <div className="rounded-md border border-[#E5E7EB] bg-[#FFFFFF] p-4 sm:p-5">
      <div className="mb-3.5">
        <h4 className="text-xs font-bold uppercase tracking-wider text-[#1F2937]">
          Most Frequently Reported Side Effects (FDA FAERS)
        </h4>
        <p className="mt-1 text-xs text-[#4B5563]">
          Top {signals.length} reaction terms across {totalTop.toLocaleString()} voluntary reports
        </p>
      </div>

      {/* Responsive fluid bar rows (zero text clipping on 375px mobile, strict CSP compliant) */}
      <div
        className="space-y-3.5"
        role="img"
        aria-label={`Bar chart of top reported reactions for ${report.query}`}
      >
        {signals.map((sig) => {
          const barWidth = Math.max(6, Math.round((sig.report_count / maxCount) * 200));
          const sharePct = Math.round((sig.report_count / Math.max(1, totalTop)) * 100);
          return (
            <div key={sig.term} className="space-y-1.5">
              <div className="flex flex-wrap items-baseline justify-between gap-2 text-[13px]">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-semibold text-[#111827]">{sig.term}</span>
                  {isResearch && sig.is_disproportionality_signal && (
                    <span className="rounded border border-[#FECACA] bg-[#FEF2F2] px-1.5 py-0.5 text-[10px] font-semibold text-[#B91C1C]">
                      Signal
                    </span>
                  )}
                </div>
                <span className="font-semibold tabular-nums text-[#374151]">
                  {sig.report_count.toLocaleString()} ({sharePct}%)
                </span>
              </div>
              <svg
                viewBox="0 0 200 8"
                preserveAspectRatio="none"
                className="block h-2 w-full overflow-hidden rounded-full bg-[#F3F4F6]"
                aria-hidden="true"
              >
                <rect
                  x="0"
                  y="0"
                  width={barWidth}
                  height="8"
                  rx="4"
                  fill={isResearch && sig.is_disproportionality_signal ? "#B91C1C" : "#0F766E"}
                />
              </svg>
              {isResearch &&
                typeof sig.ror === "number" &&
                typeof sig.ror_ci_low === "number" &&
                typeof sig.ror_ci_high === "number" && (
                  <p className="text-[11.5px] text-[#4B5563] tabular-nums">
                    ROR {sig.ror.toFixed(2)} (95% CI {sig.ror_ci_low.toFixed(2)}–
                    {sig.ror_ci_high.toFixed(2)})
                    {typeof sig.prr === "number" ? ` · PRR ${sig.prr.toFixed(2)}` : ""}
                  </p>
                )}
            </div>
          );
        })}
      </div>

      {isResearch && <FaersForestPlot signals={signals} />}

      <p className="mt-4 rounded border border-[#FDE68A] bg-[#FFFBEB] px-3.5 py-2.5 text-xs leading-[1.6] text-[#92400E]">
        <span className="font-semibold">How to read this chart: </span>
        {isResearch
          ? report.faers_caveat
          : "These counts show which side effects patients and clinicians reported most often to the FDA. Reporting frequency alone does not prove a symptom was caused by the medicine."}
      </p>
    </div>
  );
}

const CO_MED_DISCLAIMER =
  "Absence of a keyword match never guarantees absence of an interaction. Ask your pharmacist or clinician to review all of your medicines together.";

/** Neutral, educational notice listing co-entered medications named in this drug's label. */
export function CoMedicationNotice({ report }: { report: FDADrugSafetyReport }) {
  const mentions = report.co_medication_mentions ?? [];
  if (mentions.length === 0) return null;
  return (
    <div
      className="mt-4 rounded-md border border-[#FDE68A] bg-[#FFFBEB] p-4"
      data-testid="co-medication-notice"
    >
      <div className="text-xs font-semibold uppercase tracking-wide text-[#92400E]">
        Other entered medicines named on this label
      </div>
      <ul className="mt-2 max-w-[68ch] space-y-2 text-sm leading-relaxed text-[#78350F]">
        {mentions.map((m) => (
          <li key={`${m.mentioned_drug}-${m.section}-${m.match_type ?? "direct"}`}>
            The FDA label for <span className="font-semibold">{m.label_drug}</span> mentions{" "}
            {m.match_type === "class" ? (
              <>
                drug class <span className="font-semibold">{m.matched_term}</span> (includes{" "}
                <span className="font-semibold">{m.mentioned_drug}</span>)
              </>
            ) : m.match_type === "enzyme" ? (
              <>
                CYP450 role <span className="font-semibold">{m.matched_term}</span> (
                <span className="font-semibold">{m.mentioned_drug}</span>)
              </>
            ) : (
              <span className="font-semibold">{m.mentioned_drug}</span>
            )}{" "}
            in its {m.section === "drug_interactions" ? "Drug Interactions" : "Contraindications"}{" "}
            section
            {m.excerpt ? (
              <>
                : <q className="italic"><ExpandableText text={m.excerpt} previewChars={220} /></q>
              </>
            ) : (
              "."
            )}
          </li>
        ))}
      </ul>
      <p className="mt-2.5 text-xs text-[#92400E]">{CO_MED_DISCLAIMER}</p>
    </div>
  );
}

export function ComparisonMatrix({ reports }: { reports: FDADrugSafetyReport[] }) {
  if (reports.length < 2) return null;

  return (
    <section
      className="rounded-lg border border-[#E5E7EB] bg-[#F8F9FA] p-4 sm:p-5"
      data-testid="drug-comparison-matrix"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-[#1F2937]">
          Side-by-Side Medication Safety Comparison ({reports.length} medicines)
        </h3>
        <span className="text-[11px] text-[#6B7280]">
          Official FDA labels, openFDA FAERS, and CPIC pharmacogenomics
        </span>
      </div>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full min-w-[540px] border-collapse text-left text-xs">
          <thead>
            <tr className="border-b border-[#E5E7EB] text-[#6B7280]">
              <th className="py-2 pr-3 font-semibold uppercase tracking-wide">Safety Dimension</th>
              {reports.map((r, i) => (
                <th key={`hdr-${r.query}-${i}`} className="py-2 px-3 font-semibold text-[#111827]">
                  <div>{r.query}</div>
                  {r.normalized.ingredient_name &&
                    r.normalized.ingredient_name.toLowerCase() !== r.query.toLowerCase() && (
                      <div className="font-normal text-[11px] text-[#6B7280]">
                        {r.normalized.ingredient_name}
                      </div>
                    )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E5E7EB] text-[#374151]">
            <tr>
              <td className="py-2.5 pr-3 font-medium text-[#111827]">FDA Boxed Warning</td>
              {reports.map((r, i) => (
                <td key={`bw-${i}`} className="py-2.5 px-3">
                  {r.boxed_warning ? (
                    <span className="rounded border border-[#FECACA] bg-[#FEF2F2] px-1.5 py-0.5 font-semibold text-[#B91C1C]">
                      Present
                    </span>
                  ) : (
                    <span className="text-[#6B7280]">None</span>
                  )}
                </td>
              ))}
            </tr>
            <tr>
              <td className="py-2.5 pr-3 font-medium text-[#111827]">FDA Recalls (Class I/II)</td>
              {reports.map((r, i) => {
                const recalls = r.recalls ?? [];
                const ongoing = recalls.filter((x) => (x.status ?? "").toLowerCase() === "ongoing").length;
                return (
                  <td key={`rec-${i}`} className="py-2.5 px-3">
                    {ongoing > 0 ? (
                      <span className="rounded border border-[#FECACA] bg-[#FEF2F2] px-1.5 py-0.5 font-semibold text-[#B91C1C]">
                        {ongoing} Ongoing ({recalls.length} total)
                      </span>
                    ) : recalls.length > 0 ? (
                      <span className="text-[#92400E]">{recalls.length} Historical</span>
                    ) : (
                      <span className="text-[#6B7280]">None reported</span>
                    )}
                  </td>
                );
              })}
            </tr>
            <tr>
              <td className="py-2.5 pr-3 font-medium text-[#111827]">FDA Drug Shortages</td>
              {reports.map((r, i) => {
                const sh = r.shortages ?? [];
                return (
                  <td key={`sh-${i}`} className="py-2.5 px-3">
                    {sh.length > 0 ? (
                      <span className="rounded border border-[#FDE68A] bg-[#FFFBEB] px-1.5 py-0.5 font-medium text-[#92400E]">
                        {sh[0].availability ?? sh[0].status ?? `${sh.length} listed`}
                      </span>
                    ) : (
                      <span className="text-[#6B7280]">None listed</span>
                    )}
                  </td>
                );
              })}
            </tr>
            <tr>
              <td className="py-2.5 pr-3 font-medium text-[#111827]">Pharmacologic Class</td>
              {reports.map((r, i) => (
                <td key={`cls-${i}`} className="py-2.5 px-3">
                  {(r.drug_classes ?? []).length > 0
                    ? (r.drug_classes ?? []).slice(0, 3).join(", ")
                    : "—"}
                </td>
              ))}
            </tr>
            <tr>
              <td className="py-2.5 pr-3 font-medium text-[#111827]">CPIC Pharmacogenomics</td>
              {reports.map((r, i) => (
                <td key={`pgx-${i}`} className="py-2.5 px-3">
                  {(r.pgx_guidance ?? []).length > 0
                    ? (r.pgx_guidance ?? [])
                        .map((g) => `${g.gene} (Level ${g.cpic_level})`)
                        .join(", ")
                    : "—"}
                </td>
              ))}
            </tr>
            <tr>
              <td className="py-2.5 pr-3 font-medium text-[#111827]">Renal / Hepatic Notes</td>
              {reports.map((r, i) => {
                const renal = r.organ_impairment?.renal?.length ?? 0;
                const hepatic = r.organ_impairment?.hepatic?.length ?? 0;
                return (
                  <td key={`org-${i}`} className="py-2.5 px-3">
                    {renal + hepatic > 0 ? (
                      <span>
                        {[renal > 0 ? `${renal} renal` : "", hepatic > 0 ? `${hepatic} hepatic` : ""]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    ) : (
                      <span className="text-[#6B7280]">Not extracted</span>
                    )}
                  </td>
                );
              })}
            </tr>
            <tr>
              <td className="py-2.5 pr-3 font-medium text-[#111827]">Co-Med Label Mentions</td>
              {reports.map((r, i) => (
                <td key={`cm-${i}`} className="py-2.5 px-3">
                  {(r.co_medication_mentions ?? []).length > 0 ? (
                    <span className="font-medium text-[#92400E]">
                      {(r.co_medication_mentions ?? [])
                        .map((m) => m.matched_term)
                        .join(", ")}
                    </span>
                  ) : (
                    <span className="text-[#6B7280]">None detected</span>
                  )}
                </td>
              ))}
            </tr>
            <tr>
              <td className="py-2.5 pr-3 font-medium text-[#111827]">Top FAERS Reactions</td>
              {reports.map((r, i) => (
                <td key={`fa-${i}`} className="py-2.5 px-3">
                  {r.faers_top_reactions.length > 0
                    ? r.faers_top_reactions
                        .slice(0, 3)
                        .map((s) => `${s.term} (${s.report_count.toLocaleString()})`)
                        .join(", ")
                    : "—"}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}

function RecallNoticesCard({ report }: { report: FDADrugSafetyReport }) {
  const recalls = report.recalls ?? [];
  if (recalls.length === 0) return null;

  const hasOngoing = recalls.some((r) => (r.status ?? "").toLowerCase() === "ongoing");
  return (
    <div
      className={`mt-4 rounded-md border p-4 ${
        hasOngoing
          ? "border-[#FECACA] bg-[#FEF2F2] text-[#7F1D1D]"
          : "border-[#FDE68A] bg-[#FFFBEB] text-[#78350F]"
      }`}
      data-testid="fda-recalls-notice"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-bold uppercase tracking-wider">
          FDA Enforcement &amp; Recall Notices ({recalls.length})
        </span>
        <span className="text-[11px] font-medium">
          Verify specific lot numbers with your pharmacy before altering doses
        </span>
      </div>
      <ul className="mt-2.5 space-y-2.5 text-sm">
        {recalls.map((rec, i) => (
          <li
            key={`${rec.recall_number ?? rec.classification}-${i}`}
            className="rounded border border-black/10 bg-white/80 p-3 text-[#1F2937]"
          >
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span
                className={`rounded px-1.5 py-0.5 font-semibold ${
                  rec.classification === "Class I"
                    ? "bg-[#FEE2E2] text-[#B91C1C]"
                    : "bg-[#FEF3C7] text-[#92400E]"
                }`}
              >
                {rec.classification}
              </span>
              {rec.status && (
                <span
                  className={`rounded px-1.5 py-0.5 font-medium ${
                    rec.status.toLowerCase() === "ongoing"
                      ? "bg-[#FEF2F2] text-[#B91C1C] ring-1 ring-[#FECACA]"
                      : "bg-[#F3F4F6] text-[#4B5563]"
                  }`}
                >
                  {rec.status}
                </span>
              )}
              {rec.recall_initiation_date && (
                <span className="text-[#6B7280]">Initiated: {rec.recall_initiation_date}</span>
              )}
              {rec.recall_number && (
                <span className="font-mono-id text-[#4B5563]">· {rec.recall_number}</span>
              )}
            </div>
            {rec.reason_for_recall && (
              <p className="mt-1 text-[13.5px] leading-[1.6] text-[#111827]">
                <ExpandableText text={rec.reason_for_recall} previewChars={180} />
              </p>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function StructuredInteractionsPanel({
  interactions,
  isResearch,
}: {
  interactions: StructuredInteractionWarning[];
  isResearch: boolean;
}) {
  if (interactions.length === 0) return null;

  return (
    <section
      className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] p-4 sm:p-5"
      data-testid="structured-ddi-alerts"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-[#B91C1C]">
          Clinical Drug-Drug Interaction Alerts ({interactions.length})
        </h3>
        <span className="text-[11px] font-medium text-[#7F1D1D]">
          ONC High-Priority &amp; FDA Boxed Interaction Pairs
        </span>
      </div>
      <div className="mt-3 space-y-2.5">
        {interactions.map((ddi) => {
          const isContra = ddi.severity === "CONTRAINDICATED";
          const badgeCls = isContra
            ? "border-[#991B1B] bg-[#991B1B] text-[#FFFFFF]"
            : ddi.severity === "MAJOR"
              ? "border-[#FECACA] bg-[#FEE2E2] text-[#B91C1C]"
              : "border-[#FDE68A] bg-[#FEF3C7] text-[#92400E]";
          return (
            <div
              key={`${ddi.rule_id}-${ddi.drugs.join("-")}`}
              className="rounded-md border border-black/10 bg-[#FFFFFF] p-3.5 text-sm text-[#1F2937]"
            >
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className={`rounded border px-2 py-0.5 font-bold ${badgeCls}`}>
                  {ddi.severity}
                </span>
                <span className="font-semibold text-[#111827]">{ddi.drugs.join(" + ")}</span>
                {isResearch && (
                  <span className="font-mono-id text-[11px] text-[#6B7280]">{ddi.rule_id}</span>
                )}
              </div>
              <p className="mt-1.5 text-[13.5px] leading-relaxed text-[#111827]">
                <span className="font-semibold">Potential Risk: </span>
                {ddi.clinical_risk}
              </p>
              {isResearch && (
                <p className="mt-1 text-xs text-[#4B5563]">
                  <span className="font-semibold">Mechanism: </span>
                  {ddi.mechanism} ({ddi.source_basis})
                </p>
              )}
              <p className="mt-1 text-xs font-medium text-[#0F766E]">
                What to discuss: {ddi.management}
              </p>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function ShortageNoticesCard({ report }: { report: FDADrugSafetyReport }) {
  const shortages = report.shortages ?? [];
  if (shortages.length === 0) return null;

  return (
    <div
      className="mt-4 rounded-md border border-[#FDE68A] bg-[#FFFBEB] p-4 text-[#78350F]"
      data-testid="fda-shortages-notice"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-bold uppercase tracking-wider">
          FDA Drug Supply &amp; Shortage Notices ({shortages.length})
        </span>
        <span className="text-[11px] font-medium">
          Check pharmacy stock before running low on refills
        </span>
      </div>
      <ul className="mt-2.5 space-y-2 text-xs">
        {shortages.map((sh, i) => (
          <li
            key={`${sh.generic_name ?? "sh"}-${i}`}
            className="rounded border border-black/10 bg-white/85 p-3 text-[#1F2937]"
          >
            <div className="flex flex-wrap items-center gap-2">
              {sh.generic_name && <span className="font-semibold text-[#111827]">{sh.generic_name}</span>}
              {sh.availability && (
                <span className="rounded bg-[#FEF3C7] px-1.5 py-0.5 font-semibold text-[#92400E]">
                  {sh.availability}
                </span>
              )}
              {sh.status && (
                <span className="rounded bg-[#F3F4F6] px-1.5 py-0.5 text-[#374151]">{sh.status}</span>
              )}
              {sh.initial_posting_date && (
                <span className="text-[#6B7280]">Posted: {sh.initial_posting_date}</span>
              )}
            </div>
            {sh.related_info && (
              <p className="mt-1.5 text-[13px] leading-relaxed text-[#374151]">
                <ExpandableText text={sh.related_info} previewChars={180} />
              </p>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function DrugSafetyPanel({
  reports,
  structuredInteractions = [],
  viewMode = "research",
}: DrugSafetyPanelProps) {
  const isResearch = viewMode === "research";
  if (reports.length === 0) {
    return (
      <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-5 text-sm text-[#4B5563]">
        No medications were entered. Enter a brand or generic medication (for example{" "}
        <span className="font-medium text-[#111827]">Ozempic</span> or{" "}
        <span className="font-medium text-[#111827]">Advil</span>) to inspect official FDA drug
        labels and adverse-event counts.
      </div>
    );
  }

  const anyCoMedMention = reports.some((r) => (r.co_medication_mentions ?? []).length > 0);

  return (
    <div className="space-y-8">
      <StructuredInteractionsPanel interactions={structuredInteractions} isResearch={isResearch} />
      <ComparisonMatrix reports={reports} />
      {reports.length > 1 && !anyCoMedMention && structuredInteractions.length === 0 && (
        <p className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] px-3.5 py-2.5 text-xs text-[#4B5563]">
          None of the entered medicines were named in each other&apos;s FDA Drug Interactions or
          Contraindications sections. {CO_MED_DISCLAIMER}
        </p>
      )}
      {reports.map((report, idx) => {
        const full = report.full_label_sections ?? {};
        const totalFaers = report.faers_top_reactions.reduce((acc, s) => acc + s.report_count, 0);
        const sp = report.special_populations ?? {
          pregnancy: [],
          lactation: [],
          pediatric: [],
          geriatric: [],
        };
        const oi = report.organ_impairment ?? { renal: [], hepatic: [] };
        const hasSpecialPopulations =
          sp.pregnancy.length > 0 ||
          sp.lactation.length > 0 ||
          sp.pediatric.length > 0 ||
          sp.geriatric.length > 0 ||
          oi.renal.length > 0 ||
          oi.hepatic.length > 0;

        return (
          <article
            key={`${report.query}-${idx}`}
            className={idx > 0 ? "border-t border-[#E5E7EB] pt-7" : ""}
          >
            {/* Drug Identity & At-a-Glance Summary Strip */}
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E5E7EB] pb-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-lg font-semibold text-[#111827]">
                    {report.query}
                    {report.normalized.ingredient_name &&
                      report.normalized.ingredient_name.toLowerCase() !==
                        report.query.toLowerCase() && (
                        <span className="font-normal text-[#4B5563]">
                          {" "}
                          (active ingredient: {report.normalized.ingredient_name})
                        </span>
                      )}
                  </h2>
                  {isResearch && report.normalized.rxcui && (
                    <span className="rounded bg-[#F3F4F6] px-2 py-0.5 font-mono-id text-xs text-[#374151]">
                      RxCUI:{report.normalized.rxcui}
                    </span>
                  )}
                </div>
                {report.brand_names.length > 0 && (
                  <p className="mt-1 text-xs text-[#6B7280]">
                    Common FDA label brand names: {report.brand_names.slice(0, 4).join(", ")}
                  </p>
                )}
                {isResearch && (report.drug_classes ?? []).length > 0 && (
                  <p className="mt-1 text-xs text-[#4B5563]">
                    FDA Pharmacologic Classes: {(report.drug_classes ?? []).join(" · ")}
                  </p>
                )}
                {isResearch && (report.atc_codes ?? []).length > 0 && (
                  <p className="mt-0.5 text-xs text-[#4B5563]">
                    WHO ATC Classes: {(report.atc_codes ?? []).join(" · ")}
                  </p>
                )}
              </div>

              <div className="flex flex-wrap gap-2 text-xs">
                <span
                  className={`rounded-md border px-2.5 py-1 font-medium ${
                    report.boxed_warning
                      ? "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]"
                      : "border-[#E5E7EB] bg-[#F8F9FA] text-[#4B5563]"
                  }`}
                >
                  {report.boxed_warning ? "FDA Boxed Warning Present" : "No Boxed Warning"}
                </span>
                <span className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] px-2.5 py-1 font-medium text-[#374151]">
                  {report.symptom_label_matches.length} symptom overlap
                  {report.symptom_label_matches.length === 1 ? "" : "s"}
                </span>
                <span className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] px-2.5 py-1 font-medium text-[#374151]">
                  {totalFaers.toLocaleString()} top FAERS reports
                </span>
              </div>
            </div>

            {/* Symptom Overlap Highlights */}
            {report.symptom_label_matches.length > 0 && (
              <div className="mt-4 flex flex-wrap items-center gap-2 rounded-md border border-[#FDE68A] bg-[#FFFBEB] px-3.5 py-2.5 text-xs text-[#92400E]">
                <span className="font-semibold">Symptom overlap found in FDA data:</span>
                {report.symptom_label_matches.map((match) => (
                  <span
                    key={match}
                    className="rounded border border-[#FCD34D] bg-[#FFFFFF] px-2 py-0.5 font-medium text-[#B45309]"
                  >
                    {match}
                  </span>
                ))}
              </div>
            )}

            <CoMedicationNotice report={report} />

            <RecallNoticesCard report={report} />

            <ShortageNoticesCard report={report} />

            {/* FDA Boxed Warning Callout */}
            <BoxedWarningCallout
              summaryText={report.boxed_warning}
              fullRawText={full.boxed_warning}
            />

            {/* Responsive 2-Column Breakdown (wider reading measure for prose) */}
            <div className="mt-5 grid gap-6 lg:grid-cols-12">
              <div className="space-y-4 lg:col-span-7">
                <BulletGroup
                  title="Warnings & Precautions"
                  rawText={report.warnings[0]}
                  fullRawText={full.warnings}
                  maxBullets={3}
                />
                <BulletGroup
                  title="Known Adverse Reactions (FDA Label)"
                  rawText={report.adverse_reactions_summary}
                  fullRawText={full.adverse_reactions}
                  maxBullets={3}
                />
                <BulletGroup
                  title="Drug Interactions"
                  rawText={report.drug_interactions_summary}
                  fullRawText={full.drug_interactions}
                  maxBullets={2}
                />
                <BulletGroup
                  title="Contraindications"
                  rawText={report.contraindications_summary}
                  fullRawText={full.contraindications}
                  maxBullets={2}
                />
                {report.notes && <p className="text-xs text-[#B45309]">{report.notes}</p>}
              </div>

              <div className="space-y-4 lg:col-span-5">
                <FaersChart report={report} isResearch={isResearch} />
                {isResearch && (report.pgx_guidance ?? []).length > 0 && (
                  <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-3.5 text-xs">
                    <h4 className="font-semibold uppercase tracking-wide text-[#374151]">
                      Pharmacogenomics (CPIC Guidelines)
                    </h4>
                    <ul className="mt-2 space-y-1.5 text-[#374151]">
                      {(report.pgx_guidance ?? []).map((g) => (
                        <li key={`${g.gene}-${g.cpic_level}`} className="flex flex-wrap items-center gap-1.5">
                          <span className="rounded bg-[#CCFBF1] px-1.5 py-0.5 font-mono-id font-semibold text-[#0F766E]">
                            {g.gene}
                          </span>
                          <span className="rounded border border-[#E5E7EB] bg-[#FFFFFF] px-1.5 py-0.5 font-medium text-[#374151]">
                            CPIC Level {g.cpic_level}
                          </span>
                          {g.guideline_url ? (
                            <a
                              href={g.guideline_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-[#0F766E] hover:underline"
                            >
                              {g.guideline_name ?? "CPIC / ClinPGx Guideline"}
                            </a>
                          ) : (
                            g.guideline_name && <span>{g.guideline_name}</span>
                          )}
                        </li>
                      ))}
                    </ul>
                    <p className="mt-2 text-[11px] text-[#6B7280]">
                      Informational guideline pointer only; discuss genetic testing or dosing with a clinician.
                    </p>
                  </div>
                )}
                {report.source_urls.length > 0 && (
                  <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] px-3.5 py-2.5 text-xs text-[#4B5563]">
                    <span className="font-semibold text-[#374151]">Official FDA &amp; NIH Links: </span>
                    {report.source_urls.map((u, uIdx) => (
                      <span key={u}>
                        {uIdx > 0 && " · "}
                        <a
                          href={u}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-[#0F766E] hover:underline"
                        >
                          {u.includes("dailymed") ? "DailyMed SPL Record" : "OpenFDA API Docs"}
                        </a>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Special Populations (Pregnancy, Lactation, Pediatric, Geriatric) */}
            <div className="mt-5 space-y-2.5">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#374151]">
                Special Populations (FDA Label)
              </h3>
              {hasSpecialPopulations ? (
                <div className="grid items-start gap-3 md:grid-cols-2">
                  <PopulationCard label="Pregnancy" items={sp.pregnancy} fullText={full.pregnancy} />
                  <PopulationCard label="Lactation" items={sp.lactation} fullText={full.lactation} />
                  <PopulationCard label="Pediatric Use" items={sp.pediatric} fullText={full.pediatric} />
                  <PopulationCard label="Geriatric Use" items={sp.geriatric} fullText={full.geriatric} />
                  <PopulationCard label="Renal Impairment" items={oi.renal} />
                  <PopulationCard label="Hepatic Impairment" items={oi.hepatic} />
                </div>
              ) : (
                <p className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] px-3.5 py-2.5 text-xs text-[#4B5563]">
                  Not stated on this label.
                </p>
              )}
            </div>
          </article>
        );
      })}
    </div>
  );
}
