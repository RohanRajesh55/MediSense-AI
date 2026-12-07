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

const { DrugSafetyPanel, PopulationCard } = cjsModule.exports as {
  DrugSafetyPanel: React.ComponentType<{ reports: FDADrugSafetyReport[] }>;
  PopulationCard: React.ComponentType<{ label: string; items: string[] }>;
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
assert.ok(populatedHtml.includes("Pregnancy (3)"));
assert.ok(populatedHtml.includes("Pediatric Use (1)"));
assert.ok(!populatedHtml.includes("Lactation (0)"));
assert.ok(!populatedHtml.includes("Geriatric Use (0)"));
assert.ok(populatedHtml.includes("+2 more items on the full FDA label."));
assert.ok(populatedHtml.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
assert.ok(!populatedHtml.includes("<script>"));

console.log("Frontend DrugSafetyPanel & PopulationCard XSS/empty rendering tests passed");
