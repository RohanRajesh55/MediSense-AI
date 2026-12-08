import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { lookupDrugSafety, toBullets } from "./connectors.ts";
import type { NormalizedDrug, SpecialPopulations } from "./types.ts";

interface FixtureCase {
  id: string;
  label: Record<string, unknown>;
  expected: SpecialPopulations;
}

function makeMockD1(): D1Database {
  const store = new Map<string, { value_json: string; expires_at: number }>();
  return {
    prepare() {
      let bound: unknown[] = [];
      return {
        bind(...args: unknown[]) {
          bound = args;
          return this;
        },
        async first<T>() {
          const key = String(bound[0] ?? "");
          return (store.get(key) as T | undefined) ?? null;
        },
        async run() {
          if (bound.length >= 5) {
            store.set(String(bound[0]), {
              value_json: String(bound[2]),
              expires_at: Number(bound[4]),
            });
          }
          return { success: true };
        },
      };
    },
  } as unknown as D1Database;
}

const TEST_DRUG: NormalizedDrug = {
  query: "testmed",
  rxcui: "999999",
  canonical_name: "testmed",
  ingredient_name: "testmed",
  term_type: "IN",
  synonyms: [],
  match_type: "exact",
};

assert.deepEqual(toBullets(null), []);
assert.deepEqual(toBullets(undefined), []);
assert.deepEqual(toBullets(""), []);
assert.deepEqual(toBullets("   \n\t\u00a0 "), []);
assert.deepEqual(toBullets(["", "   "]), []);

const fixturePath = path.resolve(
  import.meta.dirname,
  "../../tests/fixtures/openfda_special_populations.json",
);
const cases = JSON.parse(fs.readFileSync(fixturePath, "utf8")) as FixtureCase[];

const originalFetch = globalThis.fetch;
try {
  for (const c of cases) {
    globalThis.fetch = async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/drug/label.json")) {
        return new Response(JSON.stringify({ results: [c.label] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ error: { code: "NOT_FOUND" } }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      });
    };

    const { report } = await lookupDrugSafety(makeMockD1(), TEST_DRUG, []);
    assert.deepEqual(report.special_populations, c.expected, c.id);
  }

  globalThis.fetch = async (input: RequestInfo | URL) => {
    const url = String(input);
    const body = url.includes("/drug/label.json")
      ? { results: [{ warnings: ["TRASH, PAINT, STITCH, and GASTRIC; severe stomach__pain and nausea."] }] }
      : {
          results: [
            { term: "PAIN IN EXTREMITY", count: 12 },
            { term: "NAUSEA", count: 8 },
            { term: "GASTROINTESTINAL HAEMORRHAGE", count: 3 },
          ],
        };
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };
  const symptomResult = await lookupDrugSafety(makeMockD1(), TEST_DRUG, [
    "rash",
    "pain",
    "itch",
    "gas",
    " stomach__pain ",
    "nausea",
  ]);
  assert.deepEqual(symptomResult.report.symptom_label_matches, [
    "pain (FDA label & FAERS)",
    "stomach pain (FDA label)",
    "nausea (FDA label & FAERS)",
  ]);

  // 404 response returns four empty lists and trace status "empty"
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ error: { code: "NOT_FOUND" } }), {
      status: 404,
      headers: { "Content-Type": "application/json" },
    });
  const missing = await lookupDrugSafety(
    makeMockD1(),
    { ...TEST_DRUG, query: "missingmed", rxcui: null, ingredient_name: "missingmed" },
    [],
  );
  assert.deepEqual(missing.report.special_populations, {
    pregnancy: [],
    lactation: [],
    pediatric: [],
    geriatric: [],
  });
  assert.ok(missing.traces.every((t) => t.status === "empty"));

  // 429 response is surfaced as status "error", not hidden as "empty"
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ error: "rate limited" }), {
      status: 429,
      headers: { "Content-Type": "application/json" },
    });
  const rateLimited = await lookupDrugSafety(makeMockD1(), TEST_DRUG, []);
  const labelTraces429 = rateLimited.traces.filter((t) => t.tool === "openfda_label");
  assert.ok(labelTraces429.length > 0);
  assert.ok(labelTraces429.every((t) => t.status === "error" && t.detail === "HTTP 429"));

  // Network error is surfaced as status "error", not hidden as "empty"
  globalThis.fetch = async () => {
    throw new Error("network down");
  };
  const networkFailed = await lookupDrugSafety(makeMockD1(), TEST_DRUG, []);
  const labelTracesNet = networkFailed.traces.filter((t) => t.tool === "openfda_label");
  assert.ok(labelTracesNet.length > 0);
  assert.ok(labelTracesNet.every((t) => t.status === "error" && t.detail === "network down"));
} finally {
  globalThis.fetch = originalFetch;
}

console.log(`TS Worker OpenFDA special populations passed: ${cases.length}/${cases.length} fixtures + error/404 checks`);
