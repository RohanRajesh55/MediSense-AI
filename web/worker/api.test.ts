import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import * as esbuild from "esbuild";

// Bundle the Worker entrypoint (extensionless imports + JSON import) for plain Node.
const entry = path.resolve(import.meta.dirname, "./index.ts");
const compiled = await esbuild.build({
  entryPoints: [entry],
  bundle: true,
  write: false,
  format: "cjs",
  platform: "node",
  target: "node22",
});

const req = createRequire(import.meta.url);
const cjsModule: { exports: Record<string, unknown> } = { exports: {} };
const fn = new Function("require", "module", "exports", compiled.outputFiles[0].text);
fn(req, cjsModule, cjsModule.exports);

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

// Silence the structured request logs while exercising the handler.
const origLog = console.log;
const origError = console.error;
const errorLogs: string[] = [];
console.log = () => {};
console.error = (...args: unknown[]) => {
  errorLogs.push(args.map(String).join(" "));
};

const routes = ["/api/v1/red-flags", "/api/v1/verify-citations", "/api/v1/evidence-brief"];
const badBodies: Array<[string, string]> = [
  ["empty body", ""],
  ["whitespace body", "   "],
  ["malformed JSON", "{\"symptoms\": [\"chest pain\""],
  ["array payload", "[]"],
  ["string payload", "\"str\""],
  ["null payload", "null"],
  ["number payload", "42"],
];

let checked = 0;
try {
  for (const route of routes) {
    for (const [label, body] of badBodies) {
      const res = await worker.fetch(
        new Request(`https://example.test${route}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body,
        }),
        env,
      );
      assert.equal(res.status, 400, `${route} ${label}: status`);
      const payload = (await res.json()) as { error?: { code?: string; message?: string } };
      assert.equal(payload.error?.code, "VALIDATION_ERROR", `${route} ${label}: code`);
      assert.ok(payload.error?.message, `${route} ${label}: message`);
      checked++;
    }
  }

  // A well-formed object still reaches the route (red-flags is fully offline).
  const ok = await worker.fetch(
    new Request("https://example.test/api/v1/red-flags", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symptoms: ["chest pain"], context_text: "sweating" }),
    }),
    env,
  );
  assert.equal(ok.status, 200);
  assert.equal(((await ok.json()) as { acuity: string }).acuity, "EMERGENCY");

  // CORS preflight must succeed so browsers on other origins can call the API.
  const preflight = await worker.fetch(
    new Request("https://example.test/api/v1/red-flags", {
      method: "OPTIONS",
      headers: { Origin: "https://other.test", "Access-Control-Request-Method": "POST" },
    }),
    env,
  );
  assert.equal(preflight.status, 204);
  assert.equal(preflight.headers.get("Access-Control-Allow-Origin"), "*");
  assert.match(preflight.headers.get("Access-Control-Allow-Headers") ?? "", /Content-Type/);

  // Field-level validation keeps its existing 422 contract.
  const invalidField = await worker.fetch(
    new Request("https://example.test/api/v1/red-flags", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symptoms: "chest pain" }),
    }),
    env,
  );
  assert.equal(invalidField.status, 422);

  assert.equal(
    errorLogs.filter((l) => l.includes("api unhandled error")).length,
    0,
    "client input errors must never hit the 500 handler",
  );
} finally {
  console.log = origLog;
  console.error = origError;
}

console.log(`TS Worker API body validation passed: ${checked} malformed-body checks + happy path`);
