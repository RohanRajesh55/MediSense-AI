/**
 * Client-side appointment-prep export of an Evidence Brief (Markdown download + print view).
 * Nothing is sent to or stored on a server (zero-PHI rule); everything runs in the browser.
 */
import type { EvidenceBrief } from "../types";
import { extractFdaBullets } from "./formatFda";

export const EXPORT_DISCLAIMER =
  "For educational, research, and appointment-preparation purposes only. Not medical advice, " +
  "diagnosis, or treatment. Always consult a qualified healthcare professional or pharmacist " +
  "before changing medications or care.";

export const FAERS_EXPORT_CAVEAT =
  "FAERS counts are voluntary post-market reports. They indicate association signals, not proven " +
  "causation or incidence rates.";

export interface BriefExportSection {
  title: string;
  /** Plain-text paragraphs (rendered as-is; never interpreted as HTML). */
  paragraphs: string[];
  /** Plain-text bullet items. */
  items: string[];
}

export interface BriefExportModel {
  title: string;
  generatedAt: string;
  querySummary: string;
  sections: BriefExportSection[];
  disclaimer: string;
}

const FAERS_TOP_N = 5;

function oneLine(text: string | null | undefined): string {
  return String(text ?? "")
    .replace(/\s+/g, " ")
    .trim();
}

export function buildBriefExportModel(brief: EvidenceBrief, generatedAt = new Date()): BriefExportModel {
  const sections: BriefExportSection[] = [];
  const rf = brief.red_flag_screening;

  sections.push({
    title: "Red-Flag Triage Status",
    paragraphs: [`Acuity: ${rf.acuity}`, oneLine(rf.immediate_guidance)],
    items: rf.matches.map(
      (m) => `${m.rule_id} (${m.category}): ${oneLine(m.recommended_action)}`,
    ),
  });

  for (const report of brief.drug_safety_reports) {
    const name = report.normalized.ingredient_name ?? report.query;
    const header =
      report.query.toLowerCase() === name.toLowerCase() ? name : `${report.query} (${name})`;
    const boxed = extractFdaBullets(report.boxed_warning, 3);
    const faers = report.faers_top_reactions.slice(0, FAERS_TOP_N);
    const paragraphs: string[] = [];
    if (report.normalized.rxcui) paragraphs.push(`RxCUI: ${report.normalized.rxcui}`);
    paragraphs.push(
      boxed.length > 0 ? "FDA boxed warning highlights:" : "No FDA boxed warning on the matched label.",
    );
    const items = boxed.map((b) => oneLine(b));
    sections.push({ title: `Medication: ${header}`, paragraphs, items });
    if (faers.length > 0) {
      sections.push({
        title: `Top FAERS Reported Reactions: ${name}`,
        paragraphs: [FAERS_EXPORT_CAVEAT],
        items: faers.map((f) => {
          const stats =
            typeof f.ror === "number" &&
            typeof f.ror_ci_low === "number" &&
            typeof f.ror_ci_high === "number"
              ? ` | ROR ${f.ror.toFixed(2)} [${f.ror_ci_low.toFixed(2)}-${f.ror_ci_high.toFixed(2)}]${typeof f.prr === "number" ? `, PRR ${f.prr.toFixed(2)}` : ""}${f.is_disproportionality_signal ? " [SIGNAL]" : ""}`
              : "";
          return `${oneLine(f.term)}: ${f.report_count.toLocaleString("en-US")} reports${stats}`;
        }),
      });
    }
    const pgx = report.pgx_guidance ?? [];
    if (pgx.length > 0) {
      sections.push({
        title: `CPIC Pharmacogenomics: ${name}`,
        paragraphs: ["Peer-reviewed CPIC gene-drug annotations (educational pointer only):"],
        items: pgx.map(
          (g) =>
            `${g.gene} (CPIC Level ${g.cpic_level})${g.guideline_name ? `: ${oneLine(g.guideline_name)}` : ""}`,
        ),
      });
    }
    const shortages = report.shortages ?? [];
    if (shortages.length > 0) {
      sections.push({
        title: `FDA Drug Supply & Shortage Status: ${name}`,
        paragraphs: [],
        items: shortages.map(
          (s) =>
            `${oneLine(s.generic_name ?? name)} [${oneLine(s.availability ?? s.status ?? "Listed")}]: ${oneLine(s.related_info)}`,
        ),
      });
    }
    const mentions = report.co_medication_mentions ?? [];
    if (mentions.length > 0) {
      sections.push({
        title: `Other Entered Medicines Named on the ${name} Label`,
        paragraphs: [
          "Keyword match only: absence of a match never guarantees absence of an interaction. Ask your pharmacist.",
        ],
        items: mentions.map((m) => {
          const label =
            m.match_type === "class"
              ? `class ${m.matched_term} (${m.mentioned_drug})`
              : m.match_type === "enzyme"
                ? `CYP450 ${m.matched_term} (${m.mentioned_drug})`
                : m.mentioned_drug;
          return `${label} (${m.section === "drug_interactions" ? "Drug Interactions" : "Contraindications"}): ${oneLine(m.excerpt)}`;
        }),
      });
    }
  }

  const structuredDdis = brief.structured_interactions ?? [];
  if (structuredDdis.length > 0) {
    sections.push({
      title: "Structured Clinical Drug-Drug Interaction Alerts",
      paragraphs: ["ONC High-Priority & FDA Boxed Interaction Checks (educational guidance):"],
      items: structuredDdis.map(
        (d) =>
          `[${d.severity}] ${d.drugs.join(" + ")} (${d.rule_id}): ${oneLine(d.clinical_risk)} What to discuss: ${oneLine(d.management)}`,
      ),
    });
  }

  const ids = brief.verified_citation_registry;
  sections.push({
    title: "Verified Source IDs",
    paragraphs: ids.length > 0 ? [] : ["No verified identifiers were returned for this query."],
    items: [
      ...ids.filter((id) => id.startsWith("RxCUI:")),
      ...brief.clinical_trials.map(
        (t) => `${t.nct_id}: ${oneLine(t.title)} [${t.status}] https://clinicaltrials.gov/study/${t.nct_id}`,
      ),
      ...brief.pubmed_articles.map(
        (a) =>
          `PMID:${a.pmid}${a.is_retracted ? " [RETRACTED]" : ""}${a.evidence_level ? ` [${a.evidence_level}]` : ""}: ${oneLine(a.title)} (${oneLine(a.journal)}) https://pubmed.ncbi.nlm.nih.gov/${a.pmid}/`,
      ),
    ],
  });

  if (brief.clinician_questions.length > 0) {
    sections.push({
      title: "Questions for My Clinician or Pharmacist",
      paragraphs: [],
      items: brief.clinician_questions.map(oneLine),
    });
  }

  return {
    title: "MediSense Evidence Brief: Appointment Preparation",
    generatedAt: generatedAt.toISOString().slice(0, 10),
    querySummary: oneLine(brief.query_summary),
    sections,
    disclaimer: EXPORT_DISCLAIMER,
  };
}

/** Neutralize Markdown/HTML control characters so API text cannot inject markup. */
export function escapeMarkdown(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/([\\`*_[\]#|])/g, "\\$1");
}

export function buildBriefMarkdown(brief: EvidenceBrief, generatedAt = new Date()): string {
  const model = buildBriefExportModel(brief, generatedAt);
  const lines: string[] = [
    `# ${model.title}`,
    "",
    `> **Disclaimer:** ${escapeMarkdown(model.disclaimer)}`,
    "",
    `- **Generated:** ${model.generatedAt}`,
    `- **Query:** ${escapeMarkdown(model.querySummary)}`,
  ];
  for (const section of model.sections) {
    lines.push("", `## ${escapeMarkdown(section.title)}`, "");
    for (const p of section.paragraphs) lines.push(escapeMarkdown(p), "");
    for (const item of section.items) lines.push(`- ${escapeMarkdown(item)}`);
  }
  lines.push("", "---", "", `_${escapeMarkdown(model.disclaimer)}_`, "");
  return lines.join("\n").replace(/\n{3,}/g, "\n\n");
}

export function briefFileName(generatedAt = new Date()): string {
  return `medisense-evidence-brief-${generatedAt.toISOString().slice(0, 10)}.md`;
}

/** Trigger a client-side .md download (Blob URL; no server round-trip, no inline script). */
export function downloadBriefMarkdown(brief: EvidenceBrief): void {
  const now = new Date();
  const blob = new Blob([buildBriefMarkdown(brief, now)], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = briefFileName(now);
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

/** Download structured JSON (includes FAERS PRR/ROR stats, CPIC PGx, eligibility, and citations). */
export function downloadBriefJson(brief: EvidenceBrief): void {
  const now = new Date();
  const blob = new Blob([JSON.stringify(brief, null, 2)], { type: "application/json;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = briefFileName(now).replace(/\.md$/, ".json");
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
