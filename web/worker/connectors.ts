import { FAERS_CAVEAT } from "./safety.ts";
import type {
  AdverseReactionSignal,
  ClinicalTrialSummary,
  CoMedicationMention,
  FDADrugSafetyReport,
  NormalizedDrug,
  PubMedArticle,
  SpecialPopulations,
  ToolTraceEntry,
} from "./types";

const USER_AGENT = "MediSense-AI/2.0 (+https://github.com/RohanRajesh55/MediSense-AI)";
const PUBMED_EMAIL = "medisense-oss@users.noreply.github.com";

// NCBI E-utilities allow 3 req/s without an API key and 10 req/s with PUBMED_API_KEY.
export const NCBI_INTERVAL_NO_KEY_MS = 340;
export const NCBI_INTERVAL_WITH_KEY_MS = 110;
const MAX_RETRY_AFTER_MS = 2000;
// Query parameters that must never appear in cache keys or tool traces.
const SECRET_PARAMS = new Set(["api_key"]);

export interface PubMedOptions {
  apiKey?: string;
  email?: string;
}

interface FetchOptions {
  /** Minimum spacing between live calls to this host within the isolate. */
  minIntervalMs?: number;
}

// Per-isolate pacing chain: concurrent requests to the same host queue behind each other.
const hostQueues = new Map<string, { last: number; chain: Promise<void> }>();

async function paceHost(host: string, minIntervalMs: number): Promise<void> {
  if (minIntervalMs <= 0) return;
  const state = hostQueues.get(host) ?? { last: 0, chain: Promise.resolve() };
  hostQueues.set(host, state);
  const turn = state.chain.then(async () => {
    const wait = state.last + minIntervalMs - Date.now();
    if (wait > 0) await new Promise((r) => setTimeout(r, wait));
    state.last = Date.now();
  });
  state.chain = turn.catch(() => undefined);
  await turn;
}

function retryDelayMs(resp: Response | null, attempt: number, fallbackMs: number): number {
  const header = resp?.headers.get("Retry-After")?.trim();
  if (header) {
    const secs = Number(header);
    if (Number.isFinite(secs) && secs >= 0) return Math.min(secs * 1000, MAX_RETRY_AFTER_MS);
  }
  return fallbackMs * (attempt + 1);
}

const INGREDIENT_SPLIT_RE = /\s*(?:,|\/|;|\+)\s*/;
/**
 * Minimum normalized edit-distance similarity for accepting an RxNorm approximateTerm
 * candidate. RxNav scores are unnormalized (e.g. "banana bread" outscores a typo of
 * "ibuprofen"), so the candidate *name* is compared against what the user typed.
 */
export const MIN_APPROX_SIMILARITY = 0.75;

/** Split a multi-ingredient name ("acetaminophen, hydrocodone") into unique parts. */
export function splitIngredients(name: string | null | undefined): string[] {
  if (!name) return [];
  const parts = name
    .split(INGREDIENT_SPLIT_RE)
    .map((p) => p.trim())
    .filter(Boolean);
  return [...new Set(parts)];
}

function levenshtein(a: string, b: string): number {
  if (a.length < b.length) [a, b] = [b, a];
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) {
      cur.push(Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)));
    }
    prev = cur;
  }
  return prev[b.length];
}

export function nameSimilarity(query: string, candidate: string): number {
  const q = query.toLowerCase().split(/\s+/).filter(Boolean).join(" ");
  const c = candidate.toLowerCase().split(/\s+/).filter(Boolean).join(" ");
  if (!q || !c) return 0;
  let best = 0;
  for (const target of [c, c.split(" ").slice(0, q.split(" ").length).join(" ")]) {
    const longest = Math.max(q.length, target.length);
    best = Math.max(best, 1 - levenshtein(q, target) / longest);
  }
  return best;
}

/** Round-robin merge so every query contributes, de-duplicated by key. */
export function interleaveUnique<T>(groups: T[][], key: (item: T) => string, limit: number): T[] {
  const out: T[] = [];
  const seen = new Set<string>();
  const depth = Math.max(0, ...groups.map((g) => g.length));
  for (let i = 0; i < depth; i++) {
    for (const g of groups) {
      if (i >= g.length) continue;
      const k = key(g[i]);
      if (seen.has(k)) continue;
      seen.add(k);
      out.push(g[i]);
      if (out.length >= limit) return out;
    }
  }
  return out;
}

const CTGOV_FALLBACK_STATUSES = "ACTIVE_NOT_RECRUITING,COMPLETED";

// ---- Co-entered medication cross-check (parity: src/medisense/safety/co_medications.py) ----
// Educational pointer only: absence of a keyword match never guarantees absence of an
// interaction (labels often name drug classes rather than individual drugs).
export const LABEL_SECTIONS = ["drug_interactions", "contraindications"] as const;
export type LabelSections = Record<(typeof LABEL_SECTIONS)[number], string>;
const MAX_MENTION_EXCERPT = 280;
const MIN_MENTION_TERM_LEN = 3;

function escapeRegex(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function cleanLabelText(values: string[] | string | undefined | null): string {
  if (!values || values.length === 0) return "";
  const joined = typeof values === "string" ? values : values.filter(Boolean).join(" ");
  return decodeHtmlEntities(joined.replace(/<[a-zA-Z/!?][^>]*>/g, " "))
    .replace(/[\s\u00a0]+/g, " ")
    .trim();
}

function mentionExcerpt(text: string, pattern: RegExp): string {
  for (const raw of text.split(/(?<=[.!?])\s+/)) {
    if (!pattern.test(raw)) continue;
    const sentence = raw.trim();
    if (sentence.length <= MAX_MENTION_EXCERPT) return sentence;
    const head = sentence.slice(0, MAX_MENTION_EXCERPT - 1);
    const cut = head.lastIndexOf(" ");
    return `${cut > 0 ? head.slice(0, cut) : head}…`;
  }
  return "";
}

function mentionTerms(r: FDADrugSafetyReport): string[] {
  const out: string[] = [];
  for (const t of [...splitIngredients(r.normalized.ingredient_name), r.query, ...r.brand_names]) {
    const norm = String(t).toLowerCase().split(/\s+/).filter(Boolean).join(" ");
    if (norm.length >= MIN_MENTION_TERM_LEN && !out.includes(norm)) out.push(norm);
  }
  return out;
}

export function findCoMedicationMentions(
  reports: FDADrugSafetyReport[],
  sections: LabelSections[],
): CoMedicationMention[][] {
  const terms = reports.map(mentionTerms);
  const display = (r: FDADrugSafetyReport) => r.normalized.ingredient_name ?? r.query;
  return reports.map((report, i) => {
    const own = new Set(terms[i]);
    const found: CoMedicationMention[] = [];
    reports.forEach((other, j) => {
      if (i === j) return;
      for (const section of LABEL_SECTIONS) {
        const text = sections[i]?.[section] ?? "";
        if (!text) continue;
        for (const term of terms[j]) {
          if (own.has(term)) continue; // shared ingredient (e.g. two acetaminophen products)
          const pattern = new RegExp(`(?<![a-z0-9])${escapeRegex(term)}(?![a-z0-9])`, "i");
          if (pattern.test(text)) {
            found.push({
              label_drug: display(report),
              mentioned_drug: display(other),
              matched_term: term,
              section,
              excerpt: mentionExcerpt(text, pattern),
            });
            break;
          }
        }
      }
    });
    return found;
  });
}

function normalizeSymptomText(value: string): string {
  return value.replace(/[\s_]+/g, " ").trim().toLowerCase();
}

function containsWordPhrase(text: string, phrase: string): boolean {
  const escaped = phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`(?<![a-z0-9])${escaped}(?![a-z0-9])`).test(text);
}

async function sha256Hex(input: string): Promise<string> {
  const data = new TextEncoder().encode(input);
  const digest = await crypto.subtle.digest("SHA-256", data);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function buildUrl(base: string, params?: Record<string, string | number | undefined>): string {
  if (!params) return base;
  const usp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "") usp.set(k, String(v));
  }
  const qs = usp.toString();
  return qs ? `${base}?${qs}` : base;
}

async function cachedGetJson<T>(
  db: D1Database,
  namespace: string,
  base: string,
  params: Record<string, string | number | undefined> | undefined,
  ttlSeconds: number,
  toolName: string,
  treat404AsEmpty = true,
  options: FetchOptions = {},
): Promise<{ data: T | null; trace: ToolTraceEntry }> {
  const requestUrl = buildUrl(base, params);
  const publicParams = params
    ? Object.fromEntries(Object.entries(params).filter(([k]) => !SECRET_PARAMS.has(k)))
    : undefined;
  // `endpoint` is what we cache under and report in tool traces: secrets are stripped.
  const endpoint = buildUrl(base, publicParams);
  const cacheKey = await sha256Hex(JSON.stringify({ namespace, endpoint }));
  const host = new URL(base).host;
  const started = performance.now();
  const nowSec = Math.floor(Date.now() / 1000);

  try {
    const cached = await db
      .prepare("SELECT value_json, expires_at FROM api_cache WHERE cache_key = ?")
      .bind(cacheKey)
      .first<{ value_json: string; expires_at: number }>();

    if (cached && cached.expires_at > nowSec) {
      const parsed = JSON.parse(cached.value_json) as { __empty__?: boolean } & T;
      const isEmpty = Boolean((parsed as { __empty__?: boolean }).__empty__);
      return {
        data: isEmpty ? null : parsed,
        trace: {
          tool: toolName,
          endpoint,
          cache_hit: true,
          latency_ms: Math.round((performance.now() - started) * 100) / 100,
          status: isEmpty ? "empty" : "ok",
        },
      };
    }
  } catch (err) {
    console.error(JSON.stringify({ message: "d1 cache read error", error: String(err) }));
  }

  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const init: RequestInit = {
        headers: { "User-Agent": USER_AGENT, Accept: "application/json" },
        signal: AbortSignal.timeout(9500 + (options.minIntervalMs ?? 0)),
      };
      // Pace immediately before dispatch so the spacing applies to the requests themselves.
      await paceHost(host, options.minIntervalMs ?? 0);
      const resp = await fetch(requestUrl, init);
      const latency = Math.round((performance.now() - started) * 100) / 100;

      if (resp.status === 200) {
        const json = (await resp.json()) as T;
        await db
          .prepare(
            "INSERT INTO api_cache (cache_key, namespace, value_json, created_at, expires_at) VALUES (?, ?, ?, ?, ?) " +
              "ON CONFLICT(cache_key) DO UPDATE SET value_json=excluded.value_json, created_at=excluded.created_at, expires_at=excluded.expires_at",
          )
          .bind(cacheKey, namespace, JSON.stringify(json), nowSec, nowSec + ttlSeconds)
          .run()
          .catch((e) =>
            console.error(JSON.stringify({ message: "d1 cache write error", error: String(e) })),
          );
        return {
          data: json,
          trace: { tool: toolName, endpoint, cache_hit: false, latency_ms: latency, status: "ok" },
        };
      }

      if (resp.status === 404 && treat404AsEmpty) {
        await db
          .prepare(
            "INSERT INTO api_cache (cache_key, namespace, value_json, created_at, expires_at) VALUES (?, ?, ?, ?, ?) " +
              "ON CONFLICT(cache_key) DO UPDATE SET value_json=excluded.value_json, created_at=excluded.created_at, expires_at=excluded.expires_at",
          )
          .bind(cacheKey, namespace, JSON.stringify({ __empty__: true }), nowSec, nowSec + 3600)
          .run()
          .catch(() => undefined);
        return {
          data: null,
          trace: {
            tool: toolName,
            endpoint,
            cache_hit: false,
            latency_ms: latency,
            status: "empty",
            detail: "No matching records (HTTP 404)",
          },
        };
      }

      if ((resp.status === 429 || resp.status >= 500) && attempt === 0) {
        await new Promise((r) => setTimeout(r, retryDelayMs(resp, attempt, 350)));
        continue;
      }

      return {
        data: null,
        trace: {
          tool: toolName,
          endpoint,
          cache_hit: false,
          latency_ms: latency,
          status: "error",
          detail: `HTTP ${resp.status}`,
        },
      };
    } catch (err) {
      if (attempt === 0) {
        await new Promise((r) => setTimeout(r, 250));
        continue;
      }
      return {
        data: null,
        trace: {
          tool: toolName,
          endpoint,
          cache_hit: false,
          latency_ms: Math.round((performance.now() - started) * 100) / 100,
          status: "error",
          detail: err instanceof Error ? err.message : String(err),
        },
      };
    }
  }

  return {
    data: null,
    trace: { tool: toolName, endpoint, cache_hit: false, latency_ms: 0, status: "error" },
  };
}

export async function normalizeDrug(
  db: D1Database,
  drugName: string,
): Promise<{ normalized: NormalizedDrug; traces: ToolTraceEntry[] }> {
  const query = drugName.trim();
  const traces: ToolTraceEntry[] = [];
  if (!query) {
    return {
      normalized: {
        query: drugName,
        rxcui: null,
        canonical_name: "",
        ingredient_name: null,
        term_type: null,
        synonyms: [],
        match_type: "unmapped",
      },
      traces,
    };
  }

  const exact = await cachedGetJson<{ idGroup?: { rxnormId?: string[] } }>(
    db,
    "rxnorm.rxcui",
    "https://rxnav.nlm.nih.gov/REST/rxcui.json",
    { name: query, search: 2 },
    604800,
    "rxnorm_lookup",
  );
  traces.push(exact.trace);

  let rxcui: string | null = exact.data?.idGroup?.rxnormId?.[0] ?? null;
  let matchType: "exact" | "approximate" | "unmapped" = rxcui ? "exact" : "unmapped";

  if (!rxcui) {
    const approx = await cachedGetJson<{
      approximateGroup?: { candidate?: Array<{ rxcui?: string; name?: string }> };
    }>(
      db,
      "rxnorm.approx",
      "https://rxnav.nlm.nih.gov/REST/approximateTerm.json",
      { term: query, maxEntries: 3 },
      604800,
      "rxnorm_approximate",
    );
    traces.push(approx.trace);
    // Only accept fuzzy hits whose name is close to the input; weak matches stay unmapped.
    const cand = (approx.data?.approximateGroup?.candidate ?? []).find(
      (c) => c.rxcui && c.name && nameSimilarity(query, c.name) >= MIN_APPROX_SIMILARITY,
    )?.rxcui;
    if (cand) {
      rxcui = String(cand);
      matchType = "approximate";
    }
  }

  if (!rxcui) {
    return {
      normalized: {
        query,
        rxcui: null,
        canonical_name: query.toLowerCase(),
        ingredient_name: query.toLowerCase(),
        term_type: null,
        synonyms: [],
        match_type: "unmapped",
      },
      traces,
    };
  }

  const propsResp = await cachedGetJson<{
    properties?: { name?: string; tty?: string; synonym?: string };
  }>(
    db,
    "rxnorm.properties",
    `https://rxnav.nlm.nih.gov/REST/rxcui/${rxcui}/properties.json`,
    undefined,
    604800,
    "rxnorm_properties",
  );
  traces.push(propsResp.trace);

  const props = propsResp.data?.properties ?? {};
  const canonical = String(props.name ?? query).trim();
  const tty = props.tty ?? null;
  const synonyms = props.synonym ? [props.synonym] : [];
  let ingredientName: string | null = tty === "IN" ? canonical.toLowerCase() : null;

  if (!ingredientName) {
    const rel = await cachedGetJson<{
      relatedGroup?: {
        conceptGroup?: Array<{ conceptProperties?: Array<{ name?: string }> }>;
      };
    }>(
      db,
      "rxnorm.related",
      `https://rxnav.nlm.nih.gov/REST/rxcui/${rxcui}/related.json`,
      { tty: "IN" },
      604800,
      "rxnorm_ingredient",
    );
    traces.push(rel.trace);
    const names: string[] = [];
    for (const grp of rel.data?.relatedGroup?.conceptGroup ?? []) {
      for (const cp of grp.conceptProperties ?? []) {
        if (cp.name) names.push(cp.name.toLowerCase());
      }
    }
    if (names.length > 0) {
      ingredientName = [...new Set(names)].join(", ");
    }
  }

  return {
    normalized: {
      query,
      rxcui,
      canonical_name: canonical,
      ingredient_name: ingredientName ?? canonical.toLowerCase(),
      term_type: tty,
      synonyms,
      match_type: matchType,
    },
    traces,
  };
}

const HTML_TAG_RE = /<[a-zA-Z/!?][^>]*>/g;
const WHITESPACE_RE = /[\s\u00a0]+/g;
const SPACE_BEFORE_PUNCT_RE = /\s+([,;:\)\].])/g;
const SPACE_AFTER_OPEN_PAREN_RE = /\(\s+/g;

const PARENT_HEADING_RE = /^8(?:\.0)?\s+USE\s+IN\s+SPECIFIC\s+POPULATIONS\s*:?\s*/i;
const NUMBERED_HEADING_RE =
  /^(?:(?:\d+(?:\.\d+)*\.?\s+)(?:Pregnancy|Lactation|Nursing\s+Mothers|Pediatric\s+Use|Geriatric\s+Use|Use\s+in\s+Specific\s+Populations)\b\s*:?\s*|[1-9]\d?(?:\.\d+)+\.?(?:\s+(?=[A-Z])|\s*$))/i;
const COLON_HEADING_RE =
  /^(?:Pregnancy|Lactation|Nursing\s+Mothers|Pediatric\s+Use|Geriatric\s+Use|Use\s+in\s+Specific\s+Populations)\s*:\s*/i;
const CAPS_HEADING_RE =
  /^(?:PREGNANCY|LACTATION|NURSING\s+MOTHERS|PEDIATRIC\s+USE|GERIATRIC\s+USE|USE\s+IN\s+SPECIFIC\s+POPULATIONS)(?:\s+|$)/;
const TITLE_HEADING_RE =
  /^(?:Nursing\s+Mothers|Pediatric\s+Use|Geriatric\s+Use|Use\s+in\s+Specific\s+Populations)(?=\s+[A-Z0-9]|$)\s*/;
const SUBHEADING_COLON_RE =
  /^(?:Risk\s+Summary|Clinical\s+Considerations|Animal\s+Data|Human\s+Data|Data|Summary)\s*:\s*/i;
const SUBHEADING_GLUED_RE =
  /^(?:Risk\s+Summary|RISK\s+SUMMARY|Clinical\s+Considerations|CLINICAL\s+CONSIDERATIONS|Animal\s+Data|ANIMAL\s+DATA|Human\s+Data|HUMAN\s+DATA|Data|DATA|Summary|SUMMARY)(?=\s+[A-Z0-9]|$)\s*/;

const ABBREVIATIONS = new Set([
  "dr.",
  "mr.",
  "mrs.",
  "ms.",
  "prof.",
  "sr.",
  "jr.",
  "e.g.",
  "i.e.",
  "vs.",
  "etc.",
  "al.",
  "fig.",
  "no.",
  "vol.",
  "approx.",
  "est.",
  "incl.",
  "ref.",
  "sec.",
  "ch.",
  "pt.",
  "pts.",
  "wt.",
  "u.s.",
  "u.k.",
  "u.s.a.",
  "a.m.",
  "p.m.",
]);
const MULTI_DOT_ABBREV_RE = /^(?:[A-Za-z]\.){2,}$/;
const SENTENCE_BOUNDARY_RE = /([.!?][)"'\]]*)\s+/g;
const BULLET_SPLIT_RE = /\s*[•●▪]\s+/;
const LEADING_BULLET_RE = /^[•●▪]\s*/;
const HAS_LETTER_RE = /[A-Za-z]/;
const MIN_BULLET_LEN = 10;

const HTML_ENTITIES: Record<string, string> = {
  nbsp: "\u00a0",
  amp: "&",
  AMP: "&",
  lt: "<",
  LT: "<",
  gt: ">",
  GT: ">",
  quot: '"',
  QUOT: '"',
  apos: "'",
  ndash: "\u2013",
  mdash: "\u2014",
  lsquo: "\u2018",
  rsquo: "\u2019",
  ldquo: "\u201c",
  rdquo: "\u201d",
  laquo: "\u00ab",
  raquo: "\u00bb",
  sbquo: "\u201a",
  bdquo: "\u201e",
  lsaquo: "\u2039",
  rsaquo: "\u203a",
  bull: "\u2022",
  hellip: "\u2026",
  reg: "\u00ae",
  trade: "\u2122",
  copy: "\u00a9",
  sect: "\u00a7",
  para: "\u00b6",
  dagger: "\u2020",
  Dagger: "\u2021",
  deg: "\u00b0",
  plusmn: "\u00b1",
  sup1: "\u00b9",
  sup2: "\u00b2",
  sup3: "\u00b3",
  frac14: "\u00bc",
  frac12: "\u00bd",
  frac34: "\u00be",
  times: "\u00d7",
  divide: "\u00f7",
  middot: "\u00b7",
  sdot: "\u22c5",
  permil: "\u2030",
  prime: "\u2032",
  Prime: "\u2033",
  asymp: "\u2248",
  equiv: "\u2261",
  sim: "\u223c",
  infin: "\u221e",
  radic: "\u221a",
  prop: "\u221d",
  le: "\u2264",
  ge: "\u2265",
  ne: "\u2260",
  larr: "\u2190",
  uarr: "\u2191",
  rarr: "\u2192",
  darr: "\u2193",
  harr: "\u2194",
  micro: "\u00b5",
  Alpha: "\u0391",
  Beta: "\u0392",
  Gamma: "\u0393",
  Delta: "\u0394",
  Epsilon: "\u0395",
  Zeta: "\u0396",
  Eta: "\u0397",
  Theta: "\u0398",
  Iota: "\u0399",
  Kappa: "\u039a",
  Lambda: "\u039b",
  Mu: "\u039c",
  Nu: "\u039d",
  Xi: "\u039e",
  Omicron: "\u039f",
  Pi: "\u03a0",
  Rho: "\u03a1",
  Sigma: "\u03a3",
  Tau: "\u03a4",
  Upsilon: "\u03a5",
  Phi: "\u03a6",
  Chi: "\u03a7",
  Psi: "\u03a8",
  Omega: "\u03a9",
  alpha: "\u03b1",
  beta: "\u03b2",
  gamma: "\u03b3",
  delta: "\u03b4",
  epsilon: "\u03b5",
  zeta: "\u03b6",
  eta: "\u03b7",
  theta: "\u03b8",
  iota: "\u03b9",
  kappa: "\u03ba",
  lambda: "\u03bb",
  mu: "\u03bc",
  nu: "\u03bd",
  xi: "\u03be",
  omicron: "\u03bf",
  pi: "\u03c0",
  rho: "\u03c1",
  sigmaf: "\u03c2",
  sigma: "\u03c3",
  tau: "\u03c4",
  upsilon: "\u03c5",
  phi: "\u03c6",
  chi: "\u03c7",
  psi: "\u03c8",
  omega: "\u03c9",
  thinsp: "\u2009",
  ensp: "\u2002",
  emsp: "\u2003",
};

function decodeHtmlEntities(text: string): string {
  return text.replace(
    /&(?:#(\d+)|#x([0-9a-fA-F]+)|([a-zA-Z][a-zA-Z0-9]*));/g,
    (full, dec?: string, hex?: string, named?: string) => {
      if (dec) {
        const cp = Number.parseInt(dec, 10);
        return cp > 0 && cp <= 0x10ffff ? String.fromCodePoint(cp) : full;
      }
      if (hex) {
        const cp = Number.parseInt(hex, 16);
        return cp > 0 && cp <= 0x10ffff ? String.fromCodePoint(cp) : full;
      }
      if (named) {
        return HTML_ENTITIES[named] ?? full;
      }
      return full;
    },
  );
}

function stripLeadingHeading(text: string): string {
  let current = text;
  let prev: string | null = null;
  while (prev !== current) {
    prev = current;
    for (const pattern of [
      PARENT_HEADING_RE,
      NUMBERED_HEADING_RE,
      COLON_HEADING_RE,
      CAPS_HEADING_RE,
      TITLE_HEADING_RE,
      SUBHEADING_COLON_RE,
      SUBHEADING_GLUED_RE,
    ]) {
      current = current.replace(pattern, "").trimStart();
    }
  }
  return current;
}

function isNonBreakingDot(text: string, dotEnd: number): boolean {
  const before = text.slice(0, dotEnd);
  const lastSpace = Math.max(before.lastIndexOf(" "), before.lastIndexOf("\t"), before.lastIndexOf("\n"));
  let token = before.slice(lastSpace + 1).replace(/^[(\["']+/, "");
  if (token.endsWith(".") && token.length > 1 && ')]"\''.includes(token[token.length - 2])) {
    const inner = token.slice(0, -1).replace(/[)\]"']+$/, "");
    if (inner.endsWith(".")) {
      token = inner;
    }
  }
  if (!token.endsWith(".")) return false;
  return ABBREVIATIONS.has(token.toLowerCase()) || MULTI_DOT_ABBREV_RE.test(token);
}

function splitSentences(text: string): string[] {
  const segments = text
    .split(BULLET_SPLIT_RE)
    .map((seg) => seg.replace(LEADING_BULLET_RE, "").trim())
    .filter(Boolean);

  const sentences: string[] = [];
  for (const segment of segments) {
    let start = 0;
    for (const match of segment.matchAll(SENTENCE_BOUNDARY_RE)) {
      const idx = match.index ?? 0;
      const punct = match[1];
      const punctEnd = idx + punct.length;
      if (punct.startsWith(".") && isNonBreakingDot(segment, idx + 1)) {
        continue;
      }
      const chunk = segment.slice(start, punctEnd).trim();
      if (chunk) sentences.push(chunk);
      start = idx + match[0].length;
    }
    const tail = segment.slice(start).trim();
    if (tail) sentences.push(tail);
  }
  return sentences;
}

function truncateWordBoundary(text: string, maxLen: number): string {
  if (text.length <= maxLen) return text;
  if (maxLen <= 1) return text.slice(0, maxLen);
  const prefix = text.slice(0, maxLen - 1);
  const cut = prefix.lastIndexOf(" ");
  if (cut > 0) {
    return `${prefix.slice(0, cut).trimEnd()}…`;
  }
  return `${prefix}…`;
}

function isMeaningfulBullet(item: string): boolean {
  if (!HAS_LETTER_RE.test(item)) return false;
  return item.length >= MIN_BULLET_LEN || (item.length >= 5 && item.endsWith("."));
}

export function toBullets(
  raw: string | string[] | null | undefined,
  maxItems = 12,
  maxLen = 280,
): string[] {
  if (raw == null || maxItems <= 0) return [];
  const joined = Array.isArray(raw)
    ? raw.filter((v) => v !== null && v !== undefined).map(String).join(" ")
    : String(raw);
  if (!joined || !joined.trim()) return [];

  let cleaned = joined.replace(HTML_TAG_RE, " ");
  cleaned = decodeHtmlEntities(cleaned);
  cleaned = cleaned.replace(WHITESPACE_RE, " ").trim();
  cleaned = cleaned.replace(SPACE_BEFORE_PUNCT_RE, "$1");
  cleaned = cleaned.replace(SPACE_AFTER_OPEN_PAREN_RE, "(");
  cleaned = stripLeadingHeading(cleaned);
  if (!cleaned) return [];

  const bullets: string[] = [];
  const seen = new Set<string>();
  for (const sentence of splitSentences(cleaned)) {
    const item = sentence.trim();
    if (!isMeaningfulBullet(item)) {
      continue;
    }
    const key = item.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    bullets.push(truncateWordBoundary(item, maxLen));
  }
  if (bullets.length > maxItems) {
    const omitted = bullets.length - maxItems;
    const noun = omitted === 1 ? "item" : "items";
    return [...bullets.slice(0, maxItems), `+${omitted} more ${noun} on the full FDA label.`];
  }
  return bullets;
}

function excerpt(values?: string[], maxChars = 650): string | null {
  if (!values || values.length === 0) return null;
  const joined = values.join(" ").replace(/\s+/g, " ").trim();
  if (!joined) return null;
  if (joined.length <= maxChars) return joined;
  const idx = joined.lastIndexOf(" ", maxChars);
  return `${joined.slice(0, idx > 0 ? idx : maxChars)}...`;
}

export async function lookupDrugSafety(
  db: D1Database,
  drug: NormalizedDrug,
  symptoms: string[],
): Promise<{
  report: FDADrugSafetyReport;
  traces: ToolTraceEntry[];
  /** Full (unclipped) label sections for co-medication cross-checks; never sent to clients. */
  labelSections: LabelSections;
}> {
  const traces: ToolTraceEntry[] = [];
  // Combination products keep every active ingredient ("acetaminophen, hydrocodone").
  const ingredients = splitIngredients(drug.ingredient_name ?? drug.canonical_name ?? drug.query);
  const lowerIngredients = new Set(ingredients.map((i) => i.toLowerCase()));

  const queries: string[] = [];
  if (drug.rxcui) queries.push(`openfda.rxcui:"${drug.rxcui}"`);
  if (ingredients.length > 0) {
    queries.push(ingredients.map((i) => `openfda.generic_name:"${i}"`).join(" AND "));
  }
  if (drug.query && !lowerIngredients.has(drug.query.toLowerCase())) {
    queries.push(`openfda.brand_name:"${drug.query}"`);
  }
  if (ingredients.length > 0) queries.push(ingredients.map((i) => `"${i}"`).join(" AND "));

  interface OpenFDALabelRecord {
    openfda?: { brand_name?: string[]; generic_name?: string[]; spl_id?: string[] };
    boxed_warning?: string[];
    warnings_and_cautions?: string[];
    warnings?: string[];
    adverse_reactions?: string[];
    drug_interactions?: string[];
    contraindications?: string[];
    pregnancy?: string[];
    pregnancy_or_breast_feeding?: string[];
    lactation?: string[];
    nursing_mothers?: string[];
    pediatric_use?: string[];
    geriatric_use?: string[];
  }

  let labelRecord: OpenFDALabelRecord | null = null;
  for (const q of queries) {
    const res = await cachedGetJson<{ results?: OpenFDALabelRecord[] }>(
      db,
      "openfda.label",
      "https://api.fda.gov/drug/label.json",
      { search: q, limit: 1 },
      86400,
      "openfda_label",
    );
    traces.push(res.trace);
    if (res.data?.results?.[0]) {
      labelRecord = res.data.results[0];
      break;
    }
  }

  const faersSignals: AdverseReactionSignal[] = [];
  const faersTargets = ingredients.length > 0 ? ingredients : drug.query ? [drug.query] : [];
  if (faersTargets.length > 0) {
    const faersResp = await cachedGetJson<{
      results?: Array<{ term?: string; count?: number }>;
    }>(
      db,
      "openfda.faers",
      "https://api.fda.gov/drug/event.json",
      {
        search: faersTargets.map((t) => `patient.drug.medicinalproduct:"${t}"`).join(" AND "),
        count: "patient.reaction.reactionmeddrapt.exact",
        limit: 8,
      },
      86400,
      "openfda_faers",
    );
    traces.push(faersResp.trace);
    for (const row of faersResp.data?.results ?? []) {
      if (row.term && row.count !== undefined) {
        faersSignals.push({ term: row.term, report_count: Number(row.count) });
      }
    }
  }

  const boxed = excerpt(labelRecord?.boxed_warning, 700);
  const warningsList = [
    excerpt(labelRecord?.warnings_and_cautions, 550),
    excerpt(labelRecord?.warnings, 550),
  ].filter((x): x is string => Boolean(x));
  const adverse = excerpt(labelRecord?.adverse_reactions, 650);
  const interactions = excerpt(labelRecord?.drug_interactions, 550);
  const contraindications = excerpt(labelRecord?.contraindications, 450);
  const pregnancyPrimary = toBullets(labelRecord?.pregnancy);
  const lactationPrimary = toBullets(labelRecord?.lactation);
  const nursingPrimary = toBullets(labelRecord?.nursing_mothers);
  const pregBreastFallback = toBullets(labelRecord?.pregnancy_or_breast_feeding);
  const specialPopulations: SpecialPopulations = {
    pregnancy: pregnancyPrimary.length > 0 ? pregnancyPrimary : pregBreastFallback,
    lactation:
      lactationPrimary.length > 0
        ? lactationPrimary
        : nursingPrimary.length > 0
          ? nursingPrimary
          : pregBreastFallback,
    pediatric: toBullets(labelRecord?.pediatric_use),
    geriatric: toBullets(labelRecord?.geriatric_use),
  };

  const combinedLabel = normalizeSymptomText(
    [boxed, ...warningsList, adverse, contraindications].filter(Boolean).join(" "),
  );
  const faersNames = faersSignals.map((signal) => normalizeSymptomText(signal.term));
  const symptomMatches: string[] = [];
  for (const sym of symptoms) {
    const clean = normalizeSymptomText(sym);
    if (!clean) continue;
    const inLabel = containsWordPhrase(combinedLabel, clean);
    const inFaers = faersNames.some(
      (term) => containsWordPhrase(term, clean) || containsWordPhrase(clean, term),
    );
    if (inLabel || inFaers) {
      const tags = [inLabel ? "FDA label" : null, inFaers ? "FAERS" : null].filter(Boolean);
      symptomMatches.push(`${clean} (${tags.join(" & ")})`);
    }
  }

  const meta = labelRecord?.openfda ?? {};
  const splId = meta.spl_id?.[0] ?? null;
  const sourceUrls = ["https://open.fda.gov/apis/drug/label/"];
  if (splId) {
    sourceUrls.push(`https://dailymed.nlm.nih.gov/dailymed/search.cfm?query=${splId}`);
  }

  return {
    report: {
      query: drug.query,
      normalized: drug,
      brand_names: (meta.brand_name ?? []).slice(0, 5),
      generic_names: (meta.generic_name ?? []).slice(0, 5),
      spl_id: splId,
      boxed_warning: boxed,
      warnings: warningsList,
      adverse_reactions_summary: adverse,
      drug_interactions_summary: interactions,
      contraindications_summary: contraindications,
      special_populations: specialPopulations,
      faers_top_reactions: faersSignals,
      symptom_label_matches: symptomMatches,
      faers_caveat: FAERS_CAVEAT,
      source_urls: sourceUrls,
      notes: labelRecord
        ? null
        : faersSignals.length > 0
          ? "FAERS signals retrieved; structured FDA label was not matched."
          : `No structured FDA SPL label matched '${drug.query}' directly.`,
    },
    traces,
    labelSections: {
      drug_interactions: cleanLabelText(labelRecord?.drug_interactions),
      contraindications: cleanLabelText(labelRecord?.contraindications),
    },
  };
}

export async function searchClinicalTrials(
  db: D1Database,
  condition: string | null,
  intervention: string | null,
  limit = 4,
  statusFallback = true,
): Promise<{ trials: ClinicalTrialSummary[]; trace: ToolTraceEntry }> {
  if (!condition && !intervention) {
    return {
      trials: [],
      trace: {
        tool: "clinical_trials",
        endpoint: "https://clinicaltrials.gov/api/v2/studies",
        cache_hit: false,
        latency_ms: 0,
        status: "empty",
        detail: "Skipped: neither condition nor intervention specified",
      },
    };
  }

  interface StudyEntry {
    protocolSection?: {
      identificationModule?: { nctId?: string; briefTitle?: string; officialTitle?: string };
      statusModule?: { overallStatus?: string };
      designModule?: { phases?: string[] };
      conditionsModule?: { conditions?: string[] };
      armsInterventionsModule?: { interventions?: Array<{ name?: string }> };
      eligibilityModule?: { eligibilityCriteria?: string };
      contactsLocationsModule?: {
        locations?: Array<{ facility?: string; city?: string; country?: string }>;
      };
    };
  }

  const fetchStudies = (status: string) =>
    cachedGetJson<{ studies?: StudyEntry[] }>(
      db,
      "ctgov.studies",
      "https://clinicaltrials.gov/api/v2/studies",
      {
        pageSize: limit,
        "query.cond": condition ?? undefined,
        "query.intr": intervention ?? undefined,
        "filter.overallStatus": status,
      },
      43200,
      "clinical_trials",
    );

  let resp = await fetchStudies("RECRUITING");
  if (
    statusFallback &&
    (resp.data?.studies ?? []).length === 0 &&
    (resp.trace.status === "ok" || resp.trace.status === "empty")
  ) {
    // Established generics often have no recruiting studies: show active/completed ones.
    const fb = await fetchStudies(CTGOV_FALLBACK_STATUSES);
    if (fb.trace.status !== "error") {
      resp = fb;
      resp.trace.detail =
        "No recruiting studies found; showing active (not recruiting) and completed studies.";
    }
  }

  const trials: ClinicalTrialSummary[] = [];
  for (const s of resp.data?.studies ?? []) {
    const ps = s.protocolSection;
    const nctId = ps?.identificationModule?.nctId?.trim().toUpperCase();
    if (!nctId) continue;
    const locs = (ps?.contactsLocationsModule?.locations ?? [])
      .slice(0, 3)
      .map((l) => [l.facility, l.city, l.country].filter(Boolean).join(", "))
      .filter(Boolean);
    trials.push({
      nct_id: nctId,
      title: ps?.identificationModule?.briefTitle ?? ps?.identificationModule?.officialTitle ?? nctId,
      status: ps?.statusModule?.overallStatus ?? "UNKNOWN",
      phases: ps?.designModule?.phases ?? [],
      conditions: (ps?.conditionsModule?.conditions ?? []).slice(0, 5),
      interventions: (ps?.armsInterventionsModule?.interventions ?? [])
        .slice(0, 5)
        .map((i) => i.name ?? "")
        .filter(Boolean),
      eligibility_excerpt: excerpt(
        ps?.eligibilityModule?.eligibilityCriteria ? [ps.eligibilityModule.eligibilityCriteria] : undefined,
        360,
      ),
      locations: locs,
      url: `https://clinicaltrials.gov/study/${nctId}`,
    });
  }

  if (trials.length === 0 && resp.trace.status === "ok") resp.trace.status = "empty";
  return { trials, trace: resp.trace };
}

export async function searchPubMed(
  db: D1Database,
  query: string,
  limit = 4,
  opts: PubMedOptions = {},
): Promise<{ articles: PubMedArticle[]; traces: ToolTraceEntry[] }> {
  const clean = query.trim();
  if (!clean) return { articles: [], traces: [] };

  const apiKey = opts.apiKey?.trim() || undefined;
  const identity = {
    tool: "medisense-ai",
    email: opts.email?.trim() || PUBMED_EMAIL,
    api_key: apiKey,
  };
  const fetchOpts: FetchOptions = {
    minIntervalMs: apiKey ? NCBI_INTERVAL_WITH_KEY_MS : NCBI_INTERVAL_NO_KEY_MS,
  };

  const traces: ToolTraceEntry[] = [];
  const esearch = await cachedGetJson<{ esearchresult?: { idlist?: string[] } }>(
    db,
    "pubmed.esearch",
    "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
    {
      db: "pubmed",
      term: clean,
      retmax: limit,
      sort: "relevance",
      retmode: "json",
      ...identity,
    },
    43200,
    "pubmed_esearch",
    true,
    fetchOpts,
  );
  traces.push(esearch.trace);

  const pmids = (esearch.data?.esearchresult?.idlist ?? []).map(String);
  if (pmids.length === 0) {
    if (esearch.trace.status === "ok") esearch.trace.status = "empty";
    return { articles: [], traces };
  }

  // Sequential + paced: stays under the NCBI 3 req/s (10 req/s keyed) limit when cache is cold.
  const esummary = await cachedGetJson<{
    result?: Record<
      string,
      {
        title?: string;
        fulljournalname?: string;
        source?: string;
        pubdate?: string;
        pubtype?: string[];
        authors?: Array<{ name?: string }>;
        articleids?: Array<{ idtype?: string; value?: string }>;
      }
    >;
  }>(
    db,
    "pubmed.esummary",
    "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
    {
      db: "pubmed",
      id: pmids.join(","),
      retmode: "json",
      ...identity,
    },
    86400,
    "pubmed_esummary",
    true,
    fetchOpts,
  );
  traces.push(esummary.trace);

  const articles: PubMedArticle[] = [];
  const resMap = esummary.data?.result ?? {};
  for (const pmid of pmids) {
    const item = resMap[pmid];
    if (!item || typeof item !== "object") continue;
    const doi = item.articleids?.find((a) => a.idtype === "doi")?.value ?? null;
    articles.push({
      pmid,
      title: String(item.title ?? `PubMed Article ${pmid}`).replace(/\.$/, ""),
      journal: String(item.fulljournalname ?? item.source ?? "Unknown"),
      pub_date: String(item.pubdate ?? "Unknown"),
      pub_types: item.pubtype ?? [],
      authors: (item.authors ?? [])
        .slice(0, 3)
        .map((a) => a.name ?? "")
        .filter(Boolean),
      doi,
      url: `https://pubmed.ncbi.nlm.nih.gov/${pmid}/`,
    });
  }
  return { articles, traces };
}
