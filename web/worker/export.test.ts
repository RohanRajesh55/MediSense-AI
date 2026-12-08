import assert from "node:assert/strict";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import * as esbuild from "esbuild";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { EvidenceBrief } from "./types.ts";

const req = createRequire(import.meta.url);
async function load(rel: string): Promise<Record<string, unknown>> {
  const out = await esbuild.build({
    entryPoints: [path.resolve(import.meta.dirname, rel)],
    bundle: true,
    write: false,
    format: "cjs",
    platform: "node",
    jsx: "automatic",
    external: ["react", "react-dom"],
  });
  const mod: { exports: Record<string, unknown> } = { exports: {} };
  new Function("require", "module", "exports", out.outputFiles[0].text)(req, mod, mod.exports);
  return mod.exports;
}

const { buildBriefMarkdown, briefFileName } = (await load("../src/utils/briefExport.ts")) as {
  buildBriefMarkdown: (b: EvidenceBrief, d?: Date) => string;
  briefFileName: (d?: Date) => string;
};
const { PrintableBrief } = (await load("../src/components/PrintableBrief.tsx")) as {
  PrintableBrief: React.ComponentType<{ brief: EvidenceBrief; generatedAt?: Date }>;
};

const brief: EvidenceBrief = {
  query_summary: "Medications: Advil | Symptoms: stomach pain",
  symptoms: ["stomach pain"],
  medications: ["Advil"],
  condition: "osteoarthritis",
  red_flag_screening: {
    acuity: "URGENT",
    is_emergency: false,
    matches: [
      {
        rule_id: "RF-URGENT-10",
        category: "Syncope / Severe Dehydration / Persistent High Fever",
        severity: "URGENT",
        matched_terms: ["severe abdominal pain"],
        rationale: "",
        recommended_action: "Seek same-day urgent medical evaluation or urgent care.",
      },
    ],
    immediate_guidance: "URGENT WARNING SIGNS DETECTED. Arrange same-day medical evaluation.",
    disclaimer: "",
  },
  drug_safety_reports: [
    {
      query: "Advil",
      normalized: {
        query: "Advil",
        rxcui: "153010",
        canonical_name: "Advil",
        ingredient_name: "ibuprofen",
        term_type: "BN",
        synonyms: [],
        match_type: "exact",
      },
      brand_names: ["ADVIL"],
      generic_names: ["IBUPROFEN"],
      spl_id: null,
      boxed_warning:
        "WARNING: RISK OF SERIOUS CARDIOVASCULAR AND GASTROINTESTINAL EVENTS. NSAIDs cause an increased risk of serious gastrointestinal adverse events including bleeding.",
      warnings: [],
      adverse_reactions_summary: null,
      drug_interactions_summary: null,
      contraindications_summary: null,
      faers_top_reactions: [
        { term: "NAUSEA <script>alert(1)</script>", report_count: 12345 },
        { term: "DYSPEPSIA", report_count: 321 },
      ],
      symptom_label_matches: [],
      faers_caveat: "",
      source_urls: [],
      notes: null,
    },
  ],
  clinical_trials: [
    { nct_id: "NCT05551234", title: "Ibuprofen in OA", status: "RECRUITING", phases: [], conditions: [], interventions: [], eligibility_excerpt: null, locations: [], url: "https://clinicaltrials.gov/study/NCT05551234" },
  ],
  pubmed_articles: [
    { pmid: "38001122", title: "NSAID GI safety", journal: "J Test", pub_date: "2024", pub_types: [], authors: [], doi: null, url: "https://pubmed.ncbi.nlm.nih.gov/38001122/" },
  ],
  source_statuses: [],
  verified_citation_registry: ["RxCUI:153010", "NCT05551234", "PMID:38001122"],
  clinician_questions: ["Does my current dose interact with the FDA boxed warning listed for ibuprofen?"],
  tool_trace: [],
  disclaimer: "",
} as unknown as EvidenceBrief;

const when = new Date("2026-12-08T10:00:00Z");
const md = buildBriefMarkdown(brief, when);

// Required content: triage, boxed warning bullets, FAERS + caveat, verified IDs, disclaimer.
assert.ok(md.startsWith("# MediSense Evidence Brief: Appointment Preparation"));
assert.ok(md.includes("Acuity: URGENT"));
assert.ok(md.includes("RF-URGENT-10"));
assert.ok(/boxed warning highlights/i.test(md));
assert.ok(md.toLowerCase().includes("gastrointestinal"));
assert.ok(md.includes("12,345 reports"));
assert.ok(md.includes("not proven causation"));
for (const id of ["RxCUI:153010", "NCT05551234", "PMID:38001122"]) assert.ok(md.includes(id), id);
assert.ok(md.includes("Not medical advice, diagnosis, or treatment"));
assert.equal(md.match(/Not medical advice/g)?.length, 2, "disclaimer at top and bottom");
// API text cannot inject markup into the exported file.
assert.ok(!md.includes("<script>"));
assert.ok(md.includes("&lt;script&gt;"));
assert.equal(briefFileName(when), "medisense-evidence-brief-2026-12-08.md");

// Print view mirrors the same content, renders text only, and is hidden on screen.
const html = renderToStaticMarkup(React.createElement(PrintableBrief, { brief, generatedAt: when }));
assert.ok(html.includes('class="print-only print-brief"'));
assert.ok(html.includes("Not medical advice"));
assert.ok(html.includes("NCT05551234") && html.includes("PMID:38001122"));
assert.ok(!html.includes("<script>") && !html.includes("style="));

// CSS: @media print swaps in the summary; no inline styles/scripts needed (strict CSP).
const css = fs.readFileSync(path.resolve(import.meta.dirname, "../src/index.css"), "utf8");
assert.ok(css.includes("@media print"));
assert.ok(css.includes(".print-root > :not(.print-only)"));
const app = fs.readFileSync(path.resolve(import.meta.dirname, "../src/App.tsx"), "utf8");
assert.ok(app.includes("downloadBriefMarkdown(brief)") && app.includes("window.print()"));
assert.ok(!app.includes("dangerouslySetInnerHTML"));

console.log("Frontend Markdown export and print view tests passed");
