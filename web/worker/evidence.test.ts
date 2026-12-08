import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import * as esbuild from "esbuild";
import { nameSimilarity, splitIngredients } from "./connectors.ts";

const compiled = await esbuild.build({
  entryPoints: [path.resolve(import.meta.dirname, "./index.ts")],
  bundle: true,
  write: false,
  format: "cjs",
  platform: "node",
  target: "node22",
});
const cjsModule: { exports: Record<string, unknown> } = { exports: {} };
new Function("require", "module", "exports", compiled.outputFiles[0].text)(
  createRequire(import.meta.url),
  cjsModule,
  cjsModule.exports,
);
const worker = (cjsModule.exports as { default: { fetch: (r: Request, e: unknown) => Promise<Response> } })
  .default;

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

const rx: Record<string, string> = { metformin: "6809", semaglutide: "1991302", vicodin: "214181" };
const names: Record<string, string> = { "6809": "metformin", "1991302": "semaglutide", "214181": "Vicodin" };
const seen: URL[] = [];

const originalFetch = globalThis.fetch;
globalThis.fetch = async (input: RequestInfo | URL) => {
  const url = new URL(String(input instanceof Request ? input.url : input));
  seen.push(url);
  const p = url.pathname;
  const q = url.searchParams;
  if (p.endsWith("/rxcui.json")) {
    const id = rx[(q.get("name") ?? "").toLowerCase()];
    return Response.json({ idGroup: { rxnormId: id ? [id] : [] } });
  }
  if (p.endsWith("/approximateTerm.json")) {
    const term = (q.get("term") ?? "").toLowerCase();
    const cand =
      term === "banana bread"
        ? [{ rxcui: "891830", name: "Banana", score: "12.6" }]
        : term === "metformn"
          ? [{ rxcui: "6809", name: "metformin", score: "8.4" }]
          : [];
    return Response.json({ approximateGroup: { candidate: cand } });
  }
  if (p.endsWith("/properties.json")) {
    const cid = p.split("/").at(-2) ?? "";
    return Response.json({ properties: { rxcui: cid, name: names[cid], tty: cid === "214181" ? "BN" : "IN" } });
  }
  if (p.endsWith("/related.json")) {
    return Response.json({
      relatedGroup: { conceptGroup: [{ conceptProperties: [{ name: "acetaminophen" }, { name: "hydrocodone" }] }] },
    });
  }
  if (p.endsWith("/drug/label.json") || p.endsWith("/drug/event.json")) {
    return new Response("{}", { status: 404 });
  }
  if (p.endsWith("/api/v2/studies")) {
    const intr = q.get("query.intr") ?? "";
    const status = q.get("filter.overallStatus") ?? "";
    if (intr === "semaglutide" && status === "RECRUITING") return Response.json({ studies: [] });
    const nct = ({ metformin: "NCT00000001", semaglutide: "NCT00000002" } as Record<string, string>)[intr];
    if (!nct) return Response.json({ studies: [] });
    return Response.json({
      studies: [
        {
          protocolSection: {
            identificationModule: { nctId: nct, briefTitle: intr },
            statusModule: { overallStatus: status === "RECRUITING" ? "RECRUITING" : "COMPLETED" },
          },
        },
      ],
    });
  }
  if (p.endsWith("/esearch.fcgi")) {
    const term = q.get("term") ?? "";
    return Response.json({ esearchresult: { idlist: [term.includes("metformin") ? "30000001" : "30000002"] } });
  }
  if (p.endsWith("/esummary.fcgi")) {
    const ids = (q.get("id") ?? "").split(",");
    return Response.json({ result: Object.fromEntries(ids.map((i) => [i, { title: `Article ${i}`, source: "J" }])) });
  }
  return new Response("{}", { status: 404 });
};

const origLog = console.log;
console.log = () => {};
async function brief(body: unknown) {
  const res = await worker.fetch(
    new Request("https://example.test/api/v1/evidence-brief", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
    env,
  );
  assert.equal(res.status, 200);
  return (await res.json()) as {
    clinical_trials: Array<{ nct_id: string; status: string }>;
    pubmed_articles: Array<{ pmid: string }>;
    drug_safety_reports: Array<{ normalized: { rxcui: string | null; match_type: string; ingredient_name: string } }>;
  };
}

try {
  // 1. Every medication contributes trials and PubMed evidence; recruiting fallback applies.
  const multi = await brief({ medications: ["metformin", "semaglutide"], condition: "type 2 diabetes" });
  assert.deepEqual(new Set(multi.clinical_trials.map((t) => t.nct_id)), new Set(["NCT00000001", "NCT00000002"]));
  assert.deepEqual(new Set(multi.pubmed_articles.map((a) => a.pmid)), new Set(["30000001", "30000002"]));
  assert.equal(multi.clinical_trials.find((t) => t.nct_id === "NCT00000002")?.status, "COMPLETED");
  const fallbackStatuses = seen
    .filter((u) => u.pathname.endsWith("/studies"))
    .map((u) => u.searchParams.get("filter.overallStatus"));
  assert.ok(fallbackStatuses.includes("ACTIVE_NOT_RECRUITING,COMPLETED"));

  // 2. Combination products keep all ingredients in label + FAERS searches.
  seen.length = 0;
  const combo = await brief({ medications: ["Vicodin"] });
  assert.equal(combo.drug_safety_reports[0].normalized.ingredient_name, "acetaminophen, hydrocodone");
  const labelSearches = seen.filter((u) => u.pathname.endsWith("label.json")).map((u) => u.searchParams.get("search"));
  assert.ok(labelSearches.includes('openfda.generic_name:"acetaminophen" AND openfda.generic_name:"hydrocodone"'));
  const faers = seen.filter((u) => u.pathname.endsWith("event.json")).map((u) => u.searchParams.get("search"));
  assert.deepEqual(faers, [
    'patient.drug.medicinalproduct:"acetaminophen" AND patient.drug.medicinalproduct:"hydrocodone"',
  ]);

  // 3. Weak approximate RxNorm hits stay unmapped; close typos still resolve.
  const junk = await brief({ medications: ["banana bread", "metformn"] });
  const byMatch = junk.drug_safety_reports.map((r) => [r.normalized.rxcui, r.normalized.match_type]);
  assert.deepEqual(byMatch, [
    [null, "unmapped"],
    ["6809", "approximate"],
  ]);

  assert.deepEqual(splitIngredients("acetaminophen / hydrocodone, acetaminophen"), ["acetaminophen", "hydrocodone"]);
  assert.ok(nameSimilarity("amoxicilin 500", "amoxicillin 500 MG Oral Capsule") >= 0.75);
} finally {
  globalThis.fetch = originalFetch;
  console.log = origLog;
}

console.log("TS Worker multi-medication, combination, trial-status fallback and RxNorm threshold checks passed");
