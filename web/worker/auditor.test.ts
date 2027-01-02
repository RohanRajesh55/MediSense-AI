import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import * as esbuild from "esbuild";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type {
  CitationAuditResult,
  EvidenceBrief,
  FDADrugSafetyReport,
  StructuredInteractionWarning,
} from "./types.ts";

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
    const id = q.get("name")?.toLowerCase() === "aspirin" ? "1191" : "6809";
    return Response.json({ idGroup: { rxnormId: [id] } });
  }
  if (p.endsWith("/properties.json")) {
    const cid = p.split("/").at(-2) ?? "";
    const name = cid === "1191" ? "aspirin" : "metformin";
    return Response.json({ properties: { rxcui: cid, name, tty: "IN" } });
  }
  if (p.endsWith("/rxclass/class/byRxcui.json") || p.endsWith("/v1/pair")) {
    return Response.json(p.endsWith("/v1/pair") ? [] : { rxclassDrugInfoList: {} });
  }
  if (p.endsWith("/drug/label.json")) {
    const search = q.get("search") ?? "";
    if (search.includes("6809")) {
      return Response.json({
        results: [
          {
            openfda: { generic_name: ["METFORMIN"], brand_name: ["GLUCOPHAGE"] },
            boxed_warning: ["Lactic acidosis risk."],
            use_in_specific_populations: [
              "Contraindicated in patients with an eGFR below 30 mL/min. " +
                "Avoid metformin in patients with hepatic disease.",
            ],
            dosage_and_administration: [
              "Assess renal function before initiation and adjust dose when eGFR is 30-45 mL/min.",
            ],
          },
        ],
      });
    }
    return Response.json({
      results: [{ openfda: { generic_name: ["ASPIRIN"], brand_name: ["BAYER"] }, warnings: ["GI risk."] }],
    });
  }
  if (p.endsWith("/drug/enforcement.json")) {
    if ((q.get("search") ?? "").includes("metformin")) {
      return Response.json({
        results: [
          {
            recall_number: "D-0422-2026",
            classification: "Class II",
            status: "Ongoing",
            recall_initiation_date: "20260120",
            reason_for_recall: "NDMA impurity above acceptable limit <script>alert(1)</script>.",
          },
        ],
      });
    }
    return Response.json({ results: [] });
  }
  if (p.endsWith("/drug/shortages.json")) {
    if ((q.get("search") ?? "").includes("metformin")) {
      return Response.json({
        results: [
          {
            generic_name: "Metformin Extended Release",
            status: "Current",
            availability: "Limited Availability",
            related_info: "Manufacturer backorder notice.",
          },
        ],
      });
    }
    return Response.json({ results: [] });
  }
  if (p.endsWith("/drug/event.json")) {
    return Response.json({ results: [] });
  }
  if (p.endsWith("/api/v2/studies")) {
    return Response.json({
      studies: [
        {
          protocolSection: {
            identificationModule: { nctId: "NCT04375241", briefTitle: "Metformin Study" },
            statusModule: { overallStatus: "COMPLETED" },
            eligibilityModule: {
              eligibilityCriteria: "Inclusion Criteria: Adults 18+.\nExclusion Criteria: eGFR < 30.",
            },
          },
        },
      ],
    });
  }
  if (p === "/api/v2/studies/NCT04375241") {
    return Response.json({
      protocolSection: {
        identificationModule: { nctId: "NCT04375241", briefTitle: "Metformin Trial" },
        statusModule: { overallStatus: "COMPLETED" },
      },
    });
  }
  if (p.endsWith("/esearch.fcgi")) {
    return Response.json({ esearchresult: { idlist: ["38241775"] } });
  }
  if (p.endsWith("/esummary.fcgi")) {
    const ids = (q.get("id") ?? "").split(",");
    const result: Record<string, unknown> = {};
    if (ids.includes("38241775")) {
      result["38241775"] = {
        title: "Semaglutide Trial",
        source: "NEJM",
        pubdate: "2024",
        pubtype: ["Randomized Controlled Trial"],
      };
    }
    if (ids.includes("99112233")) {
      result["99112233"] = {
        title: "Withdrawn Report",
        source: "JAMA",
        pubdate: "2023",
        pubtype: ["Journal Article", "Retracted Publication"],
      };
    }
    return Response.json({ result });
  }
  if (p.endsWith("/efetch.fcgi")) {
    return new Response(
      "<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>38241775</PMID>" +
        "<Article><Abstract><AbstractText Label='RESULTS'>Weight fell 14.9%.</AbstractText>" +
        "</Abstract></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>",
      { status: 200, headers: { "Content-Type": "application/xml" } },
    );
  }
  if (p.endsWith("/works") && url.hostname === "api.openalex.org") {
    return Response.json({
      results: [
        {
          doi: "https://doi.org/10.1056/nejmoa2032183",
          is_retracted: false,
          cited_by_count: 6648,
        },
      ],
    });
  }
  if (p === "/works/10.1056/NEJMoa2032183") {
    return Response.json({
      message: {
        DOI: "10.1056/NEJMoa2032183",
        title: ["Semaglutide Outcomes"],
        "container-title": ["NEJM"],
        published: { "date-parts": [[2021]] },
        author: [{ family: "Wilding", given: "John" }],
      },
    });
  }
  if (p === "/works/10.1000/retracted.1") {
    return Response.json({
      message: {
        DOI: "10.1000/retracted.1",
        title: ["Withdrawn Paper"],
        "container-title": ["Lancet"],
        published: { "date-parts": [[2020]] },
        "update-to": [{ type: "retraction", label: "Retraction" }],
      },
    });
  }
  if (p === "/works/10.1000/upstream.error") return new Response("{}", { status: 400 });
  return new Response("{}", { status: 404 });
};

try {
  // 1. Validation guard on /api/v1/audit-citations
  const badAudit = await worker.fetch(
    new Request("https://example.test/api/v1/audit-citations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: "" }),
    }),
    env,
  );
  assert.equal(badAudit.status, 422);

  // 2. Mixed real, retracted, and hallucinated PMID/NCT/DOI audit
  const auditRes = await worker.fetch(
    new Request("https://example.test/api/v1/audit-citations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text:
          "PMID:38241775, NCT04375241, 10.1056/NEJMoa2032183, retracted PMID:99112233 and " +
          "10.1000/retracted.1, fake PMID:99999999, NCT00000000, 10.9999/fake.2026. Not medical advice.",
      }),
    }),
    env,
  );
  assert.equal(auditRes.status, 200);
  const auditJson = (await auditRes.json()) as CitationAuditResult;
  assert.equal(auditJson.total_found, 8);
  assert.equal(auditJson.verified_count, 3);
  assert.equal(auditJson.retracted_count, 2);
  assert.equal(auditJson.not_found_count, 3);
  assert.equal(auditJson.has_disclaimer, true);
  assert.equal(auditJson.passed, false);

  // 3. Valid-only audit passes
  const passAuditRes = await worker.fetch(
    new Request("https://example.test/api/v1/audit-citations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: "PMID:38241775, NCT04375241, 10.1056/NEJMoa2032183. For educational purposes only; not medical advice.",
      }),
    }),
    env,
  );
  assert.equal(passAuditRes.status, 200);
  assert.equal(((await passAuditRes.json()) as CitationAuditResult).passed, true);

  // 3a. A citation whose lookup failed is unchecked, so the audit must not pass
  const errorAuditRes = await worker.fetch(
    new Request("https://example.test/api/v1/audit-citations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: "PMID:38241775, 10.1000/upstream.error. For educational purposes only; not medical advice.",
      }),
    }),
    env,
  );
  const errorJson = (await errorAuditRes.json()) as CitationAuditResult;
  assert.deepEqual(errorJson.entries.map((e) => e.status).sort(), ["ERROR", "VERIFIED"]);
  assert.equal(errorJson.passed, false);

  // 3b. Frankenstein mismatch detector (BibTeX wrong author/year/title + OpenAlex citation count)
  const mismatchRes = await worker.fetch(
    new Request("https://example.test/api/v1/audit-citations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text:
          "@article{fake2015, author={Smith, Jane}, title={Cardiac pacing in heart block}, year={2015}, doi={10.1056/NEJMoa2032183}}\n" +
          "For educational purposes only; not medical advice.",
      }),
    }),
    env,
  );
  assert.equal(mismatchRes.status, 200);
  const mismatchJson = (await mismatchRes.json()) as CitationAuditResult;
  assert.equal(mismatchJson.total_found, 1);
  assert.equal(mismatchJson.mismatch_count, 1);
  assert.equal(mismatchJson.passed, false);
  assert.equal(mismatchJson.entries[0].status, "MISMATCH_SUSPECTED");
  assert.equal(mismatchJson.entries[0].citation_count, 6648);

  const matchBibRes = await worker.fetch(
    new Request("https://example.test/api/v1/audit-citations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text:
          "@article{wilding2021, author={Wilding, John}, title={Semaglutide Outcomes}, year={2021}, doi={10.1056/NEJMoa2032183}}\n" +
          "Not medical advice.",
      }),
    }),
    env,
  );
  assert.equal(matchBibRes.status, 200);
  const matchBibJson = (await matchBibRes.json()) as CitationAuditResult;
  assert.equal(matchBibJson.passed, true);
  assert.equal(matchBibJson.mismatch_count, 0);

  // Adjacent citations in the same sentence must not bleed author/year claims across clauses
  const adjacentRes = await worker.fetch(
    new Request("https://example.test/api/v1/audit-citations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text:
          "Once-weekly semaglutide weight trial (Wilding et al., 2021, 10.1056/NEJMoa2032183) " +
          "and semaglutide weight loss study (PMID:38241775). For educational purposes only; not medical advice.",
      }),
    }),
    env,
  );
  assert.equal(adjacentRes.status, 200);
  const adjacentJson = (await adjacentRes.json()) as CitationAuditResult;
  assert.equal(adjacentJson.passed, true);
  assert.equal(adjacentJson.mismatch_count, 0);

  // 4. EvidenceBrief populates structured DDI, shortages, recalls, organ_impairment & XML abstracts
  const briefRes = await worker.fetch(
    new Request("https://example.test/api/v1/evidence-brief", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ medications: ["metformin", "aspirin"], condition: "diabetes" }),
    }),
    env,
  );
  assert.equal(briefRes.status, 200);
  const brief = (await briefRes.json()) as EvidenceBrief;
  const metReport = brief.drug_safety_reports[0];
  assert.equal(metReport.recalls?.length, 1);
  assert.equal(metReport.recalls?.[0].status, "Ongoing");
  assert.equal(metReport.shortages?.[0].availability, "Limited Availability");
  assert.ok((brief.structured_interactions ?? []).some((d) => d.rule_id === "DDI-METFORMIN-NEPHRO"));
  assert.ok((metReport.organ_impairment?.renal.length ?? 0) >= 1);
  assert.ok((metReport.organ_impairment?.hepatic.length ?? 0) >= 1);
  assert.ok(brief.clinician_questions.some((q) => q.includes("ongoing Class I/II recall notice")));
  assert.ok(brief.clinician_questions.some((q) => q.includes("supply disruption")));
  assert.equal(brief.pubmed_articles[0].abstract, "RESULTS: Weight fell 14.9%.");

  // 5. UI renders Structured DDI, Shortages, Recalls, Patient vs Research modes & XSS safety
  const { DrugSafetyPanel } = (await loadModule("../src/components/DrugSafetyPanel.tsx")) as {
    DrugSafetyPanel: React.ComponentType<{
      reports: FDADrugSafetyReport[];
      structuredInteractions?: StructuredInteractionWarning[];
      viewMode?: "patient" | "research";
    }>;
  };
  const { splitEligibilityCriteria } = (await loadModule("../src/utils/formatFda.ts")) as {
    splitEligibilityCriteria: (raw?: string | null) => {
      inclusion: string | null;
      exclusion: string | null;
    };
  };

  const panelHtml = renderToStaticMarkup(
    React.createElement(DrugSafetyPanel, {
      reports: brief.drug_safety_reports,
      structuredInteractions: brief.structured_interactions,
      viewMode: "research",
    }),
  );
  assert.ok(panelHtml.includes('data-testid="structured-ddi-alerts"'));
  assert.ok(panelHtml.includes('data-testid="drug-comparison-matrix"'));
  assert.ok(panelHtml.includes('data-testid="fda-recalls-notice"'));
  assert.ok(panelHtml.includes('data-testid="fda-shortages-notice"'));
  assert.ok(panelHtml.includes("Renal Impairment"));
  assert.ok(panelHtml.includes("Hepatic Impairment"));
  assert.ok(panelHtml.includes("RxCUI:6809"));
  assert.ok(!panelHtml.includes("<script>"), "no raw script tag in recall HTML");

  const patientHtml = renderToStaticMarkup(
    React.createElement(DrugSafetyPanel, {
      reports: brief.drug_safety_reports,
      structuredInteractions: brief.structured_interactions,
      viewMode: "patient",
    }),
  );
  assert.ok(patientHtml.includes('data-testid="structured-ddi-alerts"'));
  assert.ok(patientHtml.includes('data-testid="fda-shortages-notice"'));
  assert.ok(!patientHtml.includes("RxCUI:6809"), "Patient mode omits raw RxCUI jargon");
  assert.ok(!patientHtml.includes("CPIC Level"), "Patient mode omits research CPIC scores");

  const split = splitEligibilityCriteria(brief.clinical_trials[0]?.eligibility_excerpt);
  assert.equal(split.inclusion, "Adults 18+.");
  assert.equal(split.exclusion, "eGFR < 30.");

  console.log("TS Worker & UI v2.2 Frankenstein, DDI, shortages, Patient/Research mode tests passed");
} finally {
  globalThis.fetch = originalFetch;
}
