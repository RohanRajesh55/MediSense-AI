import { useState } from "react";
import type { FDADrugSafetyReport } from "../types";
import { extractAllFdaSentences } from "../utils/formatFda";
import { ExpandableText } from "./ExpandableText";

interface DrugSafetyPanelProps {
  reports: FDADrugSafetyReport[];
}

const OVERFLOW_NOTICE_RE = /^\+\d+\s+more\s+items?\s+on\s+the\s+full\s+FDA\s+label\.$/;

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
    <details className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-3.5">
      <summary className="cursor-pointer text-xs font-semibold uppercase tracking-wide text-[#374151] hover:text-[#0F766E]">
        {label} ({count})
      </summary>
      {bulletItems.length > 0 && (
        <ul className="mt-2 max-w-[68ch] list-disc space-y-1.5 pl-4 text-sm leading-relaxed text-[#1F2937]">
          {bulletItems.map((item, i) => (
            <li key={`${label}-${i}`}>
              <ExpandableText text={item} previewChars={200} />
            </li>
          ))}
        </ul>
      )}
      {overflowNotices.map((notice, i) => (
        <p key={`${label}-overflow-${i}`} className="mt-2 text-xs text-[#4B5563]">
          {notice}
        </p>
      ))}
      {fullText && (
        <details className="mt-2.5 text-xs text-[#4B5563]">
          <summary className="cursor-pointer font-medium text-[#0F766E] hover:underline">
            Read official FDA label text
          </summary>
          <p className="mt-1.5 max-w-[68ch] border-l-2 border-[#D1D5DB] pl-3 leading-relaxed text-[#4B5563]">
            <ExpandableText text={fullText} previewChars={1600} moreLabel="Read more" />
          </p>
        </details>
      )}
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
    <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-3.5">
      <h4 className="text-xs font-semibold uppercase tracking-wide text-[#374151]">{title}</h4>
      <ul className="mt-2 max-w-[68ch] list-disc space-y-1.5 pl-4 text-sm leading-relaxed text-[#1F2937]">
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
          className="mt-2 text-xs font-medium text-[#0F766E] hover:underline"
        >
          {showAllBullets ? "Show fewer points" : `Show ${hiddenCount} more ${hiddenCount === 1 ? "point" : "points"}`}
        </button>
      )}
      {effectiveText && (
        <details className="mt-2.5 text-xs text-[#4B5563]">
          <summary className="cursor-pointer font-medium text-[#0F766E] hover:underline">
            Read official FDA label text
          </summary>
          <p className="mt-1.5 max-w-[68ch] border-l-2 border-[#D1D5DB] pl-3 leading-relaxed text-[#4B5563]">
            <ExpandableText text={effectiveText} previewChars={1600} moreLabel="Read more" />
          </p>
        </details>
      )}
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
    <div className="mt-4 rounded-md border border-[#FECACA] bg-[#FEF2F2] p-4">
      <div className="text-xs font-semibold uppercase tracking-wide text-[#B91C1C]">
        FDA Boxed Warning — Key Points
      </div>
      <ul className="mt-2 max-w-[68ch] list-disc space-y-1.5 pl-4 text-sm leading-relaxed text-[#991B1B]">
        {visibleBullets.map((point, i) => (
          <li key={`bw-${i}`}>
            <ExpandableText
              text={point}
              previewChars={180}
              buttonClassName="ml-1 inline font-medium text-[#B91C1C] underline hover:text-[#7F1D1D] focus:outline-none"
            />
          </li>
        ))}
      </ul>
      {hiddenCount > 0 && (
        <button
          type="button"
          onClick={() => setShowAllBullets((prev) => !prev)}
          className="mt-2 text-xs font-medium text-[#B91C1C] underline hover:text-[#7F1D1D]"
        >
          {showAllBullets ? "Show fewer points" : `Show ${hiddenCount} more ${hiddenCount === 1 ? "point" : "points"}`}
        </button>
      )}
      {effectiveText && (
        <details className="mt-2.5 text-xs text-[#991B1B]">
          <summary className="cursor-pointer font-medium hover:underline">
            Read full verbatim FDA boxed warning
          </summary>
          <p className="mt-1.5 max-w-[68ch] border-l-2 border-[#FECACA] pl-3 leading-relaxed">
            <ExpandableText
              text={effectiveText}
              previewChars={1600}
              buttonClassName="ml-1 inline font-medium text-[#B91C1C] underline hover:text-[#7F1D1D] focus:outline-none"
            />
          </p>
        </details>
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

  // Log10 scale mapped to x in [12, 188], with dashed null-effect line at ROR = 1.0.
  const allVals = plotted.flatMap((s) => [s.ror_ci_low as number, s.ror_ci_high as number, 1, 2]);
  const minLog = Math.min(-0.6, ...allVals.map((v) => Math.log10(v)));
  const maxLog = Math.max(0.8, ...allVals.map((v) => Math.log10(v)));
  const span = Math.max(0.5, maxLog - minLog);
  const toX = (val: number) => 12 + ((Math.log10(Math.max(0.05, val)) - minLog) / span) * 176;
  const nullX = toX(1);
  const rowH = 18;
  const height = plotted.length * rowH + 18;

  return (
    <div className="mt-3 rounded border border-[#E5E7EB] bg-[#F8F9FA] p-3">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#4B5563]">
        <span className="font-semibold uppercase tracking-wide text-[#374151]">
          Disproportionality Forest Plot (ROR &amp; 95% CI)
        </span>
        <span className="font-mono-id">Evans criteria (PRR≥2, χ²≥4, ROR₀₂₅&gt;1)</span>
      </div>
      <svg
        viewBox={`0 0 200 ${height}`}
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
        <text x={nullX} y={height - 3} fontSize="6" fill="#6B7280" textAnchor="middle">
          ROR=1
        </text>
        {plotted.map((sig, i) => {
          const y = 11 + i * rowH;
          const xLow = toX(sig.ror_ci_low as number);
          const xHigh = toX(sig.ror_ci_high as number);
          const xMid = toX(sig.ror as number);
          const color = sig.is_disproportionality_signal ? "#B91C1C" : "#0F766E";
          return (
            <g key={sig.term}>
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

function FaersChart({ report }: { report: FDADrugSafetyReport }) {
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
    <div className="rounded-md border border-[#E5E7EB] bg-[#FFFFFF] p-4">
      <div className="mb-3">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-[#374151]">
          Most Frequently Reported Side Effects (FDA FAERS)
        </h4>
        <p className="mt-0.5 text-xs text-[#6B7280]">
          Top {signals.length} reaction terms across {totalTop.toLocaleString()} voluntary reports
        </p>
      </div>

      {/* Responsive fluid bar rows (zero text clipping on 375px mobile, strict CSP compliant) */}
      <div
        className="space-y-3"
        role="img"
        aria-label={`Bar chart of top reported reactions for ${report.query}`}
      >
        {signals.map((sig) => {
          const barWidth = Math.max(6, Math.round((sig.report_count / maxCount) * 200));
          const sharePct = Math.round((sig.report_count / Math.max(1, totalTop)) * 100);
          return (
            <div key={sig.term} className="space-y-1">
              <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-medium text-[#1F2937]">{sig.term}</span>
                  {sig.is_disproportionality_signal && (
                    <span className="rounded border border-[#FECACA] bg-[#FEF2F2] px-1.5 py-0.5 text-[10px] font-semibold text-[#B91C1C]">
                      Signal
                    </span>
                  )}
                </div>
                <span className="font-mono-id tabular-nums text-[#4B5563]">
                  {sig.report_count.toLocaleString()} ({sharePct}%)
                  {typeof sig.ror === "number" &&
                    typeof sig.ror_ci_low === "number" &&
                    typeof sig.ror_ci_high === "number" && (
                      <span className="ml-1.5 text-[11px] text-[#6B7280]">
                        · ROR {sig.ror.toFixed(2)} [{sig.ror_ci_low.toFixed(2)}–
                        {sig.ror_ci_high.toFixed(2)}]
                        {typeof sig.prr === "number" ? ` · PRR ${sig.prr.toFixed(2)}` : ""}
                      </span>
                    )}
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
                  fill={sig.is_disproportionality_signal ? "#B91C1C" : "#0F766E"}
                />
              </svg>
            </div>
          );
        })}
      </div>

      <FaersForestPlot signals={signals} />

      <p className="mt-3 rounded border border-[#FDE68A] bg-[#FFFBEB] px-3 py-2 text-xs leading-relaxed text-[#B45309]">
        <span className="font-semibold">How to read this chart: </span>
        {report.faers_caveat}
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

export function DrugSafetyPanel({ reports }: DrugSafetyPanelProps) {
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
      {reports.length > 1 && !anyCoMedMention && (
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
        const hasSpecialPopulations =
          sp.pregnancy.length > 0 ||
          sp.lactation.length > 0 ||
          sp.pediatric.length > 0 ||
          sp.geriatric.length > 0;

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
                  {report.normalized.rxcui && (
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
                {(report.drug_classes ?? []).length > 0 && (
                  <p className="mt-1 text-xs text-[#4B5563]">
                    FDA Pharmacologic Classes: {(report.drug_classes ?? []).join(" · ")}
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

            {/* FDA Boxed Warning Callout */}
            <BoxedWarningCallout
              summaryText={report.boxed_warning}
              fullRawText={full.boxed_warning}
            />

            {/* Responsive 2-Column Breakdown */}
            <div className="mt-5 grid gap-5 lg:grid-cols-2">
              <div className="space-y-3">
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

              <div className="space-y-3">
                <FaersChart report={report} />
                {(report.pgx_guidance ?? []).length > 0 && (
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
