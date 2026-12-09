import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import * as esbuild from "esbuild";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { FDADrugSafetyReport } from "./types.ts";

const panelPath = path.resolve(import.meta.dirname, "../src/components/DrugSafetyPanel.tsx");
const compiled = await esbuild.build({
  entryPoints: [panelPath],
  bundle: true,
  write: false,
  format: "cjs",
  platform: "node",
  jsx: "automatic",
  external: ["react", "react-dom"],
});

const req = createRequire(import.meta.url);
const cjsModule: { exports: Record<string, unknown> } = { exports: {} };
const fn = new Function("require", "module", "exports", compiled.outputFiles[0].text);
fn(req, cjsModule, cjsModule.exports);

const { DrugSafetyPanel, PopulationCard, CoMedicationNotice } = cjsModule.exports as {
  DrugSafetyPanel: React.ComponentType<{ reports: FDADrugSafetyReport[] }>;
  PopulationCard: React.ComponentType<{ label: string; items: string[] }>;
  CoMedicationNotice: React.ComponentType<{ report: FDADrugSafetyReport }>;
};

// 1. Empty list renders no card
assert.equal(
  renderToStaticMarkup(React.createElement(PopulationCard, { label: "Pregnancy", items: [] })),
  "",
);

// 2. All four empty renders neutral line (never "safe" or "no risk") and no PopulationCard <details>
const emptyReport: FDADrugSafetyReport = {
  query: "testmed",
  normalized: {
    query: "testmed",
    rxcui: "123",
    canonical_name: "testmed",
    ingredient_name: "testmed",
    term_type: "IN",
    synonyms: [],
    match_type: "exact",
  },
  brand_names: [],
  generic_names: [],
  spl_id: null,
  boxed_warning: null,
  warnings: [],
  adverse_reactions_summary: null,
  drug_interactions_summary: null,
  contraindications_summary: null,
  special_populations: {
    pregnancy: [],
    lactation: [],
    pediatric: [],
    geriatric: [],
  },
  faers_top_reactions: [],
  symptom_label_matches: [],
  faers_caveat: "FAERS caveat",
  source_urls: [],
  notes: null,
};

const emptyHtml = renderToStaticMarkup(
  React.createElement(DrugSafetyPanel, { reports: [emptyReport] }),
);
assert.ok(emptyHtml.includes("Not stated on this label."));
assert.ok(!emptyHtml.includes("<details"));
assert.ok(!/\bsafe\b/i.test(emptyHtml));
assert.ok(!/no risk/i.test(emptyHtml));

// 3. Backward-compatibility: omitted special_populations still renders neutral fallback
const legacyReport = { ...emptyReport };
delete legacyReport.special_populations;
const legacyHtml = renderToStaticMarkup(
  React.createElement(DrugSafetyPanel, { reports: [legacyReport] }),
);
assert.ok(legacyHtml.includes("Not stated on this label."));

// 4. Populated card renders summary count, items-start grid, +N more plain text, and escapes <script> tags
const xssReport: FDADrugSafetyReport = {
  ...emptyReport,
  special_populations: {
    pregnancy: [
      "<script>alert(1)</script>",
      "Avoid in third trimester.",
      "+2 more items on the full FDA label.",
    ],
    lactation: [],
    pediatric: ["Safety not established in patients <18 years."],
    geriatric: [],
  },
};

const populatedHtml = renderToStaticMarkup(
  React.createElement(DrugSafetyPanel, { reports: [xssReport] }),
);
assert.ok(populatedHtml.includes("items-start"));
assert.ok(populatedHtml.includes("Pregnancy (2)"));
assert.ok(populatedHtml.includes("Pediatric Use (1)"));
assert.ok(!populatedHtml.includes("Lactation (0)"));
assert.ok(!populatedHtml.includes("Geriatric Use (0)"));
assert.ok(populatedHtml.includes("+2 more items on the full FDA label."));
assert.ok(populatedHtml.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
assert.ok(!populatedHtml.includes("<script>"));

// 5. Truncated 12-bullet + overflow notice shows (12), not (13)
const cappedReport: FDADrugSafetyReport = {
  ...emptyReport,
  special_populations: {
    pregnancy: [
      ...Array.from({ length: 12 }, (_, i) => `Clinical point number ${i + 1}.`),
      "+3 more items on the full FDA label.",
    ],
    lactation: [],
    pediatric: [],
    geriatric: [],
  },
};
const cappedHtml = renderToStaticMarkup(
  React.createElement(DrugSafetyPanel, { reports: [cappedReport] }),
);
assert.ok(cappedHtml.includes("Pregnancy (12)"));
assert.ok(!cappedHtml.includes("Pregnancy (13)"));
assert.ok(cappedHtml.includes("+3 more items on the full FDA label."));


// 6. Co-medication notice: escaped excerpt, neutral pharmacist framing, no diagnostic claims.
const mentionReport: FDADrugSafetyReport = {
  ...emptyReport,
  co_medication_mentions: [
    {
      label_drug: "warfarin",
      mentioned_drug: "ibuprofen",
      matched_term: "ibuprofen",
      section: "drug_interactions",
      excerpt: 'NSAIDs such as ibuprofen <img src=x onerror="alert(1)"> increase bleeding risk.',
    },
  ],
};
const notice = renderToStaticMarkup(React.createElement(CoMedicationNotice, { report: mentionReport }));
assert.ok(notice.includes("mentions <span"), notice);
assert.ok(notice.includes("Drug Interactions"), notice);
assert.ok(notice.includes("&lt;img"), "excerpt must be escaped");
assert.ok(!notice.includes("<img"), "no raw HTML sink");
assert.ok(notice.includes("never guarantees absence of an interaction"));
assert.ok(notice.toLowerCase().includes("pharmacist"));
assert.ok(!/\b(safe|no risk|diagnos)/i.test(notice), notice);
assert.equal(renderToStaticMarkup(React.createElement(CoMedicationNotice, { report: emptyReport })), "");

const pairNone = renderToStaticMarkup(
  React.createElement(DrugSafetyPanel, { reports: [emptyReport, { ...emptyReport, query: "other" }] }),
);
assert.ok(pairNone.includes("never guarantees absence of an interaction"));
const pairSome = renderToStaticMarkup(
  React.createElement(DrugSafetyPanel, { reports: [mentionReport, { ...emptyReport, query: "other" }] }),
);
assert.ok(pairSome.includes("co-medication-notice"));
assert.ok(!pairSome.includes("None of the entered medicines"));

console.log("Frontend DrugSafetyPanel, PopulationCard & CoMedicationNotice XSS/empty rendering tests passed");
