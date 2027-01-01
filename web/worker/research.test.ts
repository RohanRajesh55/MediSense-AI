import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import * as esbuild from "esbuild";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  classifyPubMedEvidence,
  computeDisproportionality,
  expandClassTerms,
} from "./connectors.ts";
import type { EvidenceBrief, FDADrugSafetyReport } from "./types.ts";

const req = createRequire(import.meta.url);
async function loadModule(rel: string): Promise<Record<string, unknown>> {
  const out = await esbuild.build({
    entryPoints: [path.resolve(import.meta.dirname, rel)],
    bundle: true,
    write: false,
    format: "cjs",
    platform: "node",
    target: "node22",
    jsx: "automatic",
    external: ["react", "react-dom"],
  });
  const mod: { exports: Record<string, unknown> } = { exports: {} };
  new Function("require", "module", "exports", out.outputFiles[0].text)(req, mod, mod.exports);
  return mod.exports;
}

// 1. Disproportionality math, PubMed evidence grading & FDA class term expansion
const sig = computeDisproportionality(4200, 200000, 45000, 20000000);
assert.ok(sig);
assert.equal(sig.is_disproportionality_signal, true);
assert.ok(sig.prr > 2.0 && sig.chi2 > 4.0);
assert.ok(sig.ror_ci_low < sig.ror && sig.ror < sig.ror_ci_high);
assert.equal(computeDisproportionality(0, 100, 100, 10000), null);

assert.deepEqual(classifyPubMedEvidence(["Randomized Controlled Trial", "Retracted Publication"]), {
  evidenceLevel: "Randomized Controlled Trial",
  isRetracted: true,
});
assert.ok(expandClassTerms(["Nonsteroidal Anti-inflammatory Drug [EPC]"]).includes("nsaids"));

// 2. End-to-end Worker test: RxClass + CPIC + FAERS stats + class DDI + eligibility + retraction
const worker = (
  (await loadModule("./index.ts")) as {
    default: { fetch: (r: Request, e: unknown) => Promise<Response> };
  }
).default;

const env = {
  ASSETS: { fetch: async () => new Response("asset") },
  DB: {
    prepare() {
      return {
        bind() {
          return this;
        },
        async first() {
          return null;
        },
        async run() {
          return { success: true };
        },
      };
    },
  },
};

const originalFetch = globalThis.fetch;
globalThis.fetch = async (input: RequestInfo | URL) => {
  const url = new URL(String(input instanceof Request ? input.url : input));
  const p = url.pathname;
  const q = url.searchParams;
  if (p.endsWith("/rxcui.json")) {
    const id = q.get("name")?.toLowerCase() === "warfarin" ? "11289" : "5640";
    return Response.json({ idGroup: { rxnormId: [id] } });
  }
  if (p.endsWith("/properties.json")) {
    const cid = p.split("/").at(-2) ?? "";
    const name = cid === "11289" ? "warfarin" : "ibuprofen";
    return Response.json({ properties: { rxcui: cid, name, tty: "IN" } });
  }
  if (p.endsWith("/rxclass/class/byRxcui.json")) {
    if (q.get("relaSource") === "ATC") {
      if (q.get("rxcui") === "5640") {
        return Response.json({
          rxclassDrugInfoList: {
            rxclassDrugInfo: [
              {
                minConcept: { tty: "MIN" },
                rxclassMinConceptItem: {
                  classId: "N02AJ",
                  className: "Opioids in combination",
                  classType: "ATC1-4",
                },
              },
              {
                minConcept: { tty: "IN" },
                rxclassMinConceptItem: {
                  classId: "M01AE",
                  className: "Propionic acid derivatives",
                  classType: "ATC1-4",
                },
              },
            ],
          },
        });
      }
      return Response.json({ rxclassDrugInfoList: {} });
    }
    if (q.get("rxcui") === "5640") {
      return Response.json({
        rxclassDrugInfoList: {
          rxclassDrugInfo: [
            {
              rxclassMinConceptItem: {
                className: "Nonsteroidal Anti-inflammatory Drug [EPC]",
                classType: "EPC",
              },
            },
          ],
        },
      });
    }
    return Response.json({ rxclassDrugInfoList: {} });
  }
  if (p.endsWith("/v1/pair")) {
    if (q.get("drugid") === "eq.RxNorm:11289") {
      return Response.json([
        {
          genesymbol: "CYP2C9",
          cpiclevel: "A",
          citations: ["28198005"],
          guideline: { name: "Warfarin CPIC Guideline", url: "https://cpicpgx.org" },
        },
      ]);
    }
    return Response.json([]);
  }
  if (p.endsWith("/drug/label.json")) {
    const search = q.get("search") ?? "";
    if (search.includes("5640")) {
      return Response.json({
        results: [
          {
            openfda: { brand_name: ["ADVIL"], generic_name: ["IBUPROFEN"] },
            boxed_warning: ["Serious GI bleeding risk."],
            warnings_and_cautions: [
              "Clinical trials of several COX-2 selective and nonselective nonsteroidal anti-inflammatory drugs of up to three years duration have shown an increased risk of serious cardiovascular thrombotic events, myocardial infarction, and stroke. " +
                "Second warning sentence. Third warning sentence. Fourth warning sentence. Fifth warning sentence.",
            ],
            adverse_reactions: ["Dyspepsia and nausea."],
            drug_interactions: ["Anticoagulants increase bleeding risk."],
          },
        ],
      });
    }
    return Response.json({
      results: [
        {
          openfda: { brand_name: ["COUMADIN"], generic_name: ["WARFARIN"] },
          boxed_warning: ["Major bleeding risk."],
          drug_interactions: ["NSAIDs elevate gastrointestinal bleeding risk."],
        },
      ],
    });
  }
  if (p.endsWith("/drug/event.json")) {
    const search = q.get("search") ?? "";
    const count = q.get("count") ?? "";
    if (!search && !count) return Response.json({ meta: { results: { total: 20000000 } }, results: [{}] });
    if (!search && count) {
      return Response.json({ results: [{ term: "GASTROINTESTINAL HAEMORRHAGE", count: 45000 }] });
    }
    if (search.includes("ibuprofen") && !count) {
      return Response.json({ meta: { results: { total: 200000 } }, results: [{}] });
    }
    if (search.includes("ibuprofen") && count) {
      return Response.json({ results: [{ term: "GASTROINTESTINAL HAEMORRHAGE", count: 4200 }] });
    }
    return new Response("{}", { status: 404 });
  }
  if (p.endsWith("/api/v2/studies")) {
    return Response.json({
      studies: [
        {
          protocolSection: {
            identificationModule: { nctId: "NCT09998888", briefTitle: "NSAID Study" },
            statusModule: { overallStatus: "RECRUITING" },
            designModule: { phases: ["PHASE3"], studyType: "INTERVENTIONAL" },
            eligibilityModule: { sex: "ALL", minimumAge: "18 Years", maximumAge: "75 Years" },
          },
        },
      ],
    });
  }
  if (p.endsWith("/esearch.fcgi")) {
    return Response.json({ esearchresult: { idlist: ["39001122"] } });
  }
  if (p.endsWith("/esummary.fcgi")) {
    return Response.json({
      result: {
        "39001122": {
          title: "Study",
          source: "J",
          pubtype: ["Meta-Analysis"],
        },
      },
    });
  }
  return new Response("{}", { status: 404 });
};

let payload: EvidenceBrief;
try {
  const res = await worker.fetch(
    new Request("https://example.test/api/v1/evidence-brief", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        medications: ["ibuprofen", "warfarin"],
        symptoms: ["heartburn"],
        condition: "pain",
      }),
    }),
    env,
  );
  assert.equal(res.status, 200);
  payload = (await res.json()) as EvidenceBrief;
} finally {
  globalThis.fetch = originalFetch;
}

const [ibu, warf] = payload.drug_safety_reports;
assert.ok(ibu.symptom_label_matches.some((m) => m.includes("heartburn [via dyspepsia]")));
assert.ok(ibu.drug_classes?.includes("Nonsteroidal Anti-inflammatory Drug [EPC]"));
assert.deepEqual(ibu.atc_codes, ["M01AE (Propionic acid derivatives)"]);
assert.equal(ibu.faers_top_reactions[0].is_disproportionality_signal, true);
assert.ok((ibu.faers_top_reactions[0].prr ?? 0) > 2);
assert.ok(
  warf.co_medication_mentions?.some(
    (m) => m.mentioned_drug === "ibuprofen" && m.match_type === "class",
  ),
);
assert.equal(warf.pgx_guidance?.[0].gene, "CYP2C9");
assert.ok(payload.verified_citation_registry.includes("PMID:28198005"));
assert.equal(payload.clinical_trials[0].min_age, "18 Years");
assert.equal(payload.pubmed_articles[0].evidence_level, "Meta-Analysis / Systematic Review");

// 3. UI & Markdown export rendering with SVG forest plot, CPIC PGx, drug classes & XSS guardrails
const { DrugSafetyPanel } = (await loadModule("../src/components/DrugSafetyPanel.tsx")) as {
  DrugSafetyPanel: React.ComponentType<{ reports: FDADrugSafetyReport[] }>;
};
const { buildBriefMarkdown } = (await loadModule("../src/utils/briefExport.ts")) as {
  buildBriefMarkdown: (b: EvidenceBrief) => string;
};

const panelHtml = renderToStaticMarkup(
  React.createElement(DrugSafetyPanel, {
    reports: [
      {
        ...ibu,
        drug_classes: ["Nonsteroidal <script>alert(1)</script>"],
        atc_codes: ["M01AE (Propionic <script>alert(2)</script>)"],
      },
      {
        ...warf,
        co_medication_mentions: [
          ...(warf.co_medication_mentions ?? []),
          {
            label_drug: "warfarin",
            mentioned_drug: "fluconazole",
            matched_term: "CYP2C9 inhibitor",
            section: "drug_interactions",
            excerpt: "Inhibitors of CYP2C9 increase warfarin INR.",
            match_type: "enzyme",
          },
        ],
        pgx_guidance: [
          {
            gene: "CYP2C9<script>",
            cpic_level: "A",
            guideline_name: "Warfarin Guideline",
            guideline_url: "https://cpicpgx.org",
            citations: ["28198005"],
          },
        ],
      },
    ],
  }),
);
assert.ok(panelHtml.includes("<svg"));
assert.ok(panelHtml.includes("Signal"));
assert.ok(panelHtml.includes("CYP2C9"));
assert.ok(panelHtml.includes("WHO ATC Classes:"));
assert.ok(panelHtml.includes("CYP450 role"));
assert.ok(!panelHtml.includes("<script>"), "no raw script tag in SVG/PGx/classes UI");
assert.ok(panelHtml.includes("Read more"), "long label sentences expose interactive Read more toggle");
assert.ok(panelHtml.includes("Show 2 more points"), "extra sentences expose Show more points toggle");
assert.ok((ibu.full_label_sections?.warnings?.length ?? 0) > 250, "full_label_sections retains full FDA text");

const md = buildBriefMarkdown(payload);
assert.ok(md.includes("ROR ") && md.includes("PRR ") && md.includes("SIGNAL"));
assert.ok(md.includes("CYP2C9 (CPIC Level A)"));
assert.ok(md.includes("Meta-Analysis / Systematic Review"));

console.log("TS Worker & UI v2.1.0 research parity tests passed");
