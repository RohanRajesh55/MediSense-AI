import assert from "node:assert/strict";
import { NCBI_INTERVAL_WITH_KEY_MS, NCBI_INTERVAL_NO_KEY_MS, searchPubMed } from "./connectors.ts";

function makeMockD1(): D1Database {
  return {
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
  } as unknown as D1Database;
}

const originalFetch = globalThis.fetch;
const calls: Array<{ url: string; at: number }> = [];

function installFetch(firstStatus429 = false): void {
  calls.length = 0;
  let served429 = !firstStatus429;
  globalThis.fetch = async (input: RequestInfo | URL) => {
    const url = String(input instanceof Request ? input.url : input);
    calls.push({ url, at: Date.now() });
    if (!served429) {
      served429 = true;
      return new Response("{}", { status: 429, headers: { "Retry-After": "0" } });
    }
    if (url.includes("esearch.fcgi")) {
      return Response.json({ esearchresult: { idlist: ["38001122"] } });
    }
    return Response.json({ result: { "38001122": { title: "A study.", source: "J" } } });
  };
}

try {
  // Warm-up: the first fetch in a fresh process pays a one-off JIT cost after passing the
  // pacing gate, which would make the spacing measurements below noisy.
  installFetch();
  await searchPubMed(makeMockD1(), '"warmup"', 1, { apiKey: "warm" });
  await new Promise((r) => setTimeout(r, NCBI_INTERVAL_NO_KEY_MS));

  // 1. API key + email from Worker env are sent upstream but never traced or cached.
  installFetch();
  const keyed = await searchPubMed(makeMockD1(), '"aspirin" AND "stroke"', 3, {
    apiKey: "SECRET-NCBI-KEY",
    email: "dev@example.org",
  });
  assert.deepEqual(
    keyed.articles.map((a) => a.pmid),
    ["38001122"],
  );
  assert.equal(calls.length, 2);
  for (const c of calls) {
    assert.ok(c.url.includes("api_key=SECRET-NCBI-KEY"), c.url);
    assert.ok(c.url.includes("email=dev%40example.org"), c.url);
  }
  for (const t of keyed.traces) {
    assert.ok(!t.endpoint.includes("SECRET"), t.endpoint);
  }
  // 2. Paced at the keyed 10 req/s interval.
  assert.ok(calls[1].at - calls[0].at >= NCBI_INTERVAL_WITH_KEY_MS - 15, "keyed pacing");

  // 3. Without a key: default email and the slower 3 req/s spacing.
  await new Promise((r) => setTimeout(r, NCBI_INTERVAL_NO_KEY_MS));
  installFetch();
  await searchPubMed(makeMockD1(), '"metformin"', 3);
  assert.ok(calls.every((c) => !c.url.includes("api_key")));
  assert.ok(calls.every((c) => c.url.includes("medisense-oss%40users.noreply.github.com")));
  assert.ok(calls[1].at - calls[0].at >= NCBI_INTERVAL_NO_KEY_MS - 15, "unkeyed pacing");

  // 4. A 429 is retried once (honoring Retry-After) and then succeeds.
  await new Promise((r) => setTimeout(r, NCBI_INTERVAL_NO_KEY_MS));
  installFetch(true);
  const retried = await searchPubMed(makeMockD1(), '"lisinopril"', 3);
  assert.equal(retried.articles.length, 1);
  assert.equal(retried.traces[0].status, "ok");
  assert.equal(calls.length, 3);
} finally {
  globalThis.fetch = originalFetch;
}

console.log("TS Worker PubMed key handling, redaction, pacing and Retry-After checks passed");
