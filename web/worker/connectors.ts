import { FAERS_CAVEAT, verifyCitations } from "./safety.ts";
import type {
  AdverseReactionSignal,
  CitationAuditEntry,
  CitationAuditResult,
  ClinicalTrialSummary,
  CoMedicationMention,
  FDADrugSafetyReport,
  FDARecallNotice,
  FDAShortageNotice,
  NormalizedDrug,
  OrganImpairmentGuidance,
  PharmacogenomicGuidance,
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
  includeAbstracts?: boolean;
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
const FULL_LABEL_MAX_CHARS = 16000;

function extractFullLabelSections(labelRecord: Record<string, unknown> | null): Record<string, string> {
  if (!labelRecord) return {};
  const fallbackPreg = cleanLabelText(labelRecord.pregnancy_or_breast_feeding as string[] | undefined);
  const rawMap: Array<[string, string]> = [
    ["boxed_warning", cleanLabelText(labelRecord.boxed_warning as string[] | undefined)],
    [
      "warnings",
      cleanLabelText(
        (labelRecord.warnings_and_cautions as string[] | undefined) ??
          (labelRecord.warnings as string[] | undefined),
      ),
    ],
    ["adverse_reactions", cleanLabelText(labelRecord.adverse_reactions as string[] | undefined)],
    ["drug_interactions", cleanLabelText(labelRecord.drug_interactions as string[] | undefined)],
    ["contraindications", cleanLabelText(labelRecord.contraindications as string[] | undefined)],
    [
      "pregnancy",
      cleanLabelText(labelRecord.pregnancy as string[] | undefined) || fallbackPreg,
    ],
    [
      "lactation",
      cleanLabelText(labelRecord.lactation as string[] | undefined) ||
        cleanLabelText(labelRecord.nursing_mothers as string[] | undefined) ||
        fallbackPreg,
    ],
    ["pediatric", cleanLabelText(labelRecord.pediatric_use as string[] | undefined)],
    ["geriatric", cleanLabelText(labelRecord.geriatric_use as string[] | undefined)],
  ];
  const out: Record<string, string> = {};
  for (const [k, text] of rawMap) {
    if (!text) continue;
    out[k] = text.length > FULL_LABEL_MAX_CHARS ? truncateWordBoundary(text, FULL_LABEL_MAX_CHARS) : text;
  }
  return out;
}

const MAX_MENTION_EXCERPT = 1200;
const MIN_MENTION_TERM_LEN = 3;
// Label sentences following the matched one that are scanned for a "no clinically relevant
// effect" conclusion (labels describe the interaction study first, the conclusion after).
const REASSURANCE_LOOKAHEAD_SENTENCES = 2;
// The period of a capitalized abbreviation ("St. John's wort") does not end a sentence.
const SENTENCE_SPLIT_RE = /(?<=[.!?])(?<!\b(?:St|Dr|Mr|Ms|No)\.)\s+/;

function escapeRegex(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function wordPattern(term: string): RegExp {
  return new RegExp(`(?<![a-z0-9])${escapeRegex(term)}(?![a-z0-9])`, "i");
}

function namesAny(text: string, terms: string[]): boolean {
  return terms.some((t) => wordPattern(t).test(text));
}

export function cleanLabelText(values: string[] | string | undefined | null): string {
  if (!values || values.length === 0) return "";
  const joined = typeof values === "string" ? values : values.filter(Boolean).join(" ");
  return decodeHtmlEntities(joined.replace(/<[a-zA-Z/!?][^>]*>/g, " "))
    .replace(/[\s\u00a0]+/g, " ")
    .trim();
}

function clipExcerpt(raw: string): string {
  const sentence = raw.trim();
  if (sentence.length <= MAX_MENTION_EXCERPT) return sentence;
  const head = sentence.slice(0, MAX_MENTION_EXCERPT - 1);
  const cut = head.lastIndexOf(" ");
  return `${cut > 0 ? head.slice(0, cut) : head}…`;
}

function mentionExcerpt(text: string, pattern: RegExp): string {
  for (const raw of text.split(SENTENCE_SPLIT_RE)) {
    if (pattern.test(raw)) return clipExcerpt(raw);
  }
  return "";
}

/** Start/end offsets of the sentence of *text* containing *index*. */
function sentenceBounds(text: string, index: number): [number, number] {
  const re = new RegExp(SENTENCE_SPLIT_RE.source, "g");
  let start = 0;
  let end = text.length;
  let sep: RegExpExecArray | null;
  while ((sep = re.exec(text)) !== null) {
    if (sep.index <= index) {
      start = sep.index + sep[0].length;
    } else {
      end = sep.index;
      break;
    }
  }
  return [start, end];
}

function mentionTerms(r: FDADrugSafetyReport): string[] {
  const out: string[] = [];
  for (const t of [...splitIngredients(r.normalized.ingredient_name), r.query, ...r.brand_names]) {
    const norm = String(t).toLowerCase().split(/\s+/).filter(Boolean).join(" ");
    if (norm.length >= MIN_MENTION_TERM_LEN && !out.includes(norm)) out.push(norm);
  }
  return out;
}

const CLASS_TERM_ALIASES: Array<[string, string[]]> = [
  ["nonsteroidal anti-inflammatory", ["nsaid", "nsaids", "nonsteroidal anti-inflammatory"]],
  ["selective serotonin reuptake inhibitor", ["ssri", "ssris", "serotonergic"]],
  ["serotonin reuptake inhibitor", ["serotonergic"]],
  ["serotonin and norepinephrine reuptake inhibitor", ["snri", "snris", "serotonergic"]],
  ["monoamine oxidase inhibitor", ["maoi", "maois", "monoamine oxidase inhibitor"]],
  ["vitamin k antagonist", ["anticoagulant", "anticoagulants", "vitamin k antagonist"]],
  ["factor xa inhibitor", ["anticoagulant", "anticoagulants", "factor xa inhibitor"]],
  ["direct thrombin inhibitor", ["anticoagulant", "anticoagulants"]],
  ["platelet aggregation inhibitor", ["antiplatelet", "antiplatelets"]],
  ["angiotensin converting enzyme inhibitor", ["ace inhibitor", "ace inhibitors"]],
  ["angiotensin receptor blocker", ["arb", "arbs", "angiotensin receptor blocker"]],
  ["beta-adrenergic blocker", ["beta blocker", "beta blockers", "beta-blocker"]],
  ["hmg-coa reductase inhibitor", ["statin", "statins", "hmg-coa reductase inhibitor"]],
  ["hmg coa reductase inhibitor", ["statin", "statins", "hmg-coa reductase inhibitor"]],
  ["proton pump inhibitor", ["proton pump inhibitor", "proton pump inhibitors", "ppi"]],
];

const CYP_CLASS_RE =
  /\b(?:cytochrome\s+p450\s+|cyp\s*)(1a2|2b6|2c8|2c9|2c19|2d6|3a4|3a5|3a)\s+(inhibitor|inducer|substrate)s?\b/gi;
// Non-global copy for `.test()`: a successful `.test()` on the /g regex leaves `lastIndex`
// set, and `matchAll()` in extractCypRoles would then start from that offset.
const CYP_CLASS_TEST_RE = new RegExp(CYP_CLASS_RE.source, "i");
const ATC_NAME_RE = /^[A-Z]\d{2}[A-Z]{0,2}\d*\s*\((.+)\)$/;

// Curated CYP450 substrates, inhibitors, and inducers primarily drawn from FDA's
// "Examples of Drugs that Interact with CYP Enzymes and Transporter Systems"
// (https://www.fda.gov/drugs/drug-interactions-labeling/healthcare-professionals-fdas-examples-drugs-interact-cyp-enzymes-and-transporter-systems,
// content current as of 05/29/2026). Some entries come from individual FDA
// prescribing-information labels and NLM RxClass FDASPL rather than a single table.
// FDA describes its table as a guide and not a comprehensive list.
const CYP_ROLE_DRUGS: Array<[string, "substrate" | "inhibitor" | "inducer", Set<string>]> = [
  ["CYP1A2", "substrate", new Set(["theophylline", "tizanidine", "clozapine", "duloxetine", "caffeine"])],
  ["CYP1A2", "inhibitor", new Set(["fluvoxamine", "ciprofloxacin"])],
  ["CYP1A2", "inducer", new Set(["rifampin", "phenytoin", "carbamazepine"])],
  ["CYP2C8", "substrate", new Set(["repaglinide", "pioglitazone"])],
  ["CYP2C8", "inhibitor", new Set(["gemfibrozil", "clopidogrel"])],
  ["CYP2C9", "substrate", new Set(["warfarin", "phenytoin", "celecoxib", "glipizide"])],
  ["CYP2C9", "inhibitor", new Set(["fluconazole", "amiodarone", "miconazole", "voriconazole", "sulfamethoxazole"])],
  ["CYP2C9", "inducer", new Set(["rifampin", "carbamazepine", "phenobarbital", "phenytoin"])],
  ["CYP2C19", "substrate", new Set(["clopidogrel", "omeprazole", "lansoprazole", "voriconazole", "citalopram", "escitalopram"])],
  ["CYP2C19", "inhibitor", new Set(["fluvoxamine", "fluconazole", "omeprazole", "esomeprazole", "fluoxetine", "voriconazole"])],
  ["CYP2C19", "inducer", new Set(["rifampin", "carbamazepine", "st john's wort", "phenytoin"])],
  [
    "CYP2D6",
    "substrate",
    new Set([
      "tramadol",
      "codeine",
      "dextromethorphan",
      "metoprolol",
      "atomoxetine",
      "desipramine",
      "nortriptyline",
      "tamoxifen",
      "oxycodone",
    ]),
  ],
  [
    "CYP2D6",
    "inhibitor",
    new Set(["fluoxetine", "paroxetine", "bupropion", "quinidine", "terbinafine", "duloxetine", "mirabegron"]),
  ],
  [
    "CYP3A4",
    "substrate",
    new Set([
      "simvastatin",
      "lovastatin",
      "atorvastatin",
      "midazolam",
      "triazolam",
      "tacrolimus",
      "cyclosporine",
      "apixaban",
      "rivaroxaban",
      "fentanyl",
      "oxycodone",
      "colchicine",
      "sildenafil",
      "warfarin",
      "tramadol",
      "codeine",
    ]),
  ],
  [
    "CYP3A4",
    "inhibitor",
    new Set([
      "clarithromycin",
      "itraconazole",
      "ketoconazole",
      "posaconazole",
      "voriconazole",
      "ritonavir",
      "cobicistat",
      "erythromycin",
      "diltiazem",
      "verapamil",
      "fluconazole",
      "amiodarone",
      "cyclosporine",
    ]),
  ],
  [
    "CYP3A4",
    "inducer",
    new Set(["rifampin", "carbamazepine", "phenytoin", "phenobarbital", "st john's wort", "efavirenz", "enzalutamide"]),
  ],
];

export function expandClassTerms(drugClasses: string[] | undefined, atcCodes?: string[]): string[] {
  // [name, fromAtc]: WHO ATC names are frequently broader than the label wording they would
  // be scanned against (rifampin is "J04AB (Antibiotics)", which otherwise matches "macrolide
  // antibiotics"), so they contribute curated aliases only, never a raw term.
  const candidates: Array<[string, boolean]> = (drugClasses ?? []).map((c) => [String(c), false]);
  for (const atc of atcCodes ?? []) {
    const m = String(atc).trim().match(ATC_NAME_RE);
    if (m?.[1]) candidates.push([m[1], true]);
  }
  const out: string[] = [];
  for (const [clsName, fromAtc] of candidates) {
    const norm = String(clsName).toLowerCase().split(/\s+/).filter(Boolean).join(" ");
    if (!norm || CYP_CLASS_TEST_RE.test(norm)) continue;
    if (!fromAtc && norm.length >= 4 && !out.includes(norm)) out.push(norm);
    for (const [prefix, aliases] of CLASS_TERM_ALIASES) {
      if (norm.includes(prefix)) {
        for (const a of aliases) {
          if (!out.includes(a)) out.push(a);
        }
      }
    }
  }
  return out;
}

// Curated pharmacologic-class phrases, used to detect when a label sentence scopes a
// statement to one class ("HMG-CoA reductase inhibitors (statins) that are extensively
// metabolized by CYP3A4") rather than to drugs in general ("Drugs metabolized by CYP3A4").
const CLASS_PHRASES: string[] = [
  ...new Set([
    ...CLASS_TERM_ALIASES.map(([prefix]) => prefix),
    ...CLASS_TERM_ALIASES.flatMap(([, aliases]) => aliases),
  ]),
];

/** Curated pharmacologic-class phrases named in *text* (plural tolerant). */
export function namedClassTerms(text: string): string[] {
  const low = String(text).toLowerCase().split(/\s+/).filter(Boolean).join(" ");
  return CLASS_PHRASES.filter((phrase) =>
    new RegExp(`(?<![a-z0-9])${escapeRegex(phrase)}s?(?![a-z0-9])`).test(low),
  );
}

// Label sentences that report the absence of a clinically relevant effect ("is not an
// inhibitor of CYP3A4", "not likely to be of clinical significance") are not warnings.
const REASSURING_RES: RegExp[] = [
  /\bnot\s+(?:likely|expected|anticipated)\s+to\b/i,
  /\bunlikely\s+to\b/i,
  /\b(?:is|are|was|were)\s+not\s+(?:an?\s+)?(?:clinically\s+)?(?:significant\s+|potent\s+|strong\s+)?(?:inhibitor|inducer|substrate)s?\b/i,
  /\b(?:does|do|did)\s+not\s+(?:appear\s+to\s+|significantly\s+|noticeably\s+)?(?:increase|decrease|inhibit|induce|affect|alter|change)\b/i,
  /\bno\s+clinically\s+(?:significant|relevant|meaningful|important)\b/i,
  /\bno\s+(?:clinically\s+)?(?:significant|relevant|meaningful|appreciable)\s+(?:effect|change|interaction|inhibition|induction|increase|decrease)\b/i,
  /\bno\s+(?:increase|decrease|change|effect)\s+in\b/i,
  /\bno\s+evidence\s+of\b/i,
];

/** True if *text* states that an effect is absent or not clinically significant. */
export function isReassuringLabelText(text: string): boolean {
  return REASSURING_RES.some((re) => re.test(text));
}

const STRENGTH_SYNONYMS: Record<string, string> = {
  strong: "strong",
  potent: "strong",
  moderate: "moderate",
};
// Labels may repeat the enzyme name between the strength word and the matched phrase ("strong
// cytochrome CYP3A4 inhibitors", "strong cytochrome P450 3A4 (CYP3A4) inhibitors"). Only
// enzyme-name tokens and brackets may intervene: in "Strong CYP3A inhibitors (e.g., ...)
// CYP3A inducers" (ranolazine) the strength word does not qualify the inducers.
const STRENGTH_PREFIX_RE =
  /((?:\b(?:strong|potent|moderate)\b[\s,/]*(?:or|and|to)?[\s,/]*)+)(?:[\s()\[\]]|cytochrome|cyp|p-?450|\d[a-z]\d*(?:\/\d)?)*$/i;

// FDA strength classifications for the inhibitors and inducers above, from the same FDA
// table. Drugs FDA lists as weak, or does not classify, appear in neither set, so a label
// phrase qualified with "strong" (or "strong or moderate") does not match them. Saquinavir
// is absent because FDA lists only "saquinavir and ritonavir". Ciprofloxacin is moderate for
// CYP1A2 although the tizanidine label (section 7.1) calls it strong: that label names it,
// which labelContraindicatesByName below honors for that label only.
const CYP_STRENGTH_DRUGS: Array<[string, string, string, Set<string>]> = [
  ["CYP1A2", "inhibitor", "strong", new Set(["fluvoxamine"])],
  ["CYP1A2", "inhibitor", "moderate", new Set(["ciprofloxacin"])],
  ["CYP1A2", "inducer", "moderate", new Set(["rifampin", "phenytoin"])],
  ["CYP2C8", "inhibitor", "strong", new Set(["gemfibrozil"])],
  ["CYP2C8", "inhibitor", "moderate", new Set(["clopidogrel"])],
  ["CYP2C9", "inhibitor", "moderate", new Set(["fluconazole", "amiodarone", "miconazole"])],
  ["CYP2C9", "inducer", "moderate", new Set(["rifampin"])],
  [
    "CYP2C19",
    "inhibitor",
    "strong",
    new Set(["fluvoxamine", "fluconazole", "fluoxetine", "ticlopidine"]),
  ],
  ["CYP2C19", "inhibitor", "moderate", new Set(["voriconazole"])],
  ["CYP2C19", "inducer", "strong", new Set(["rifampin"])],
  ["CYP2C19", "inducer", "moderate", new Set(["phenytoin"])],
  [
    "CYP2D6",
    "inhibitor",
    "strong",
    new Set(["fluoxetine", "paroxetine", "bupropion", "quinidine", "terbinafine"]),
  ],
  ["CYP2D6", "inhibitor", "moderate", new Set(["duloxetine", "mirabegron"])],
  [
    "CYP3A4",
    "inhibitor",
    "strong",
    new Set([
      "clarithromycin",
      "itraconazole",
      "ketoconazole",
      "posaconazole",
      "voriconazole",
      "ritonavir",
      "cobicistat",
      "nefazodone",
      "telithromycin",
      "nelfinavir",
    ]),
  ],
  [
    "CYP3A4",
    "inhibitor",
    "moderate",
    new Set(["erythromycin", "diltiazem", "verapamil", "fluconazole"]),
  ],
  [
    "CYP3A4",
    "inducer",
    "strong",
    new Set(["rifampin", "carbamazepine", "phenytoin", "st john's wort", "enzalutamide"]),
  ],
  ["CYP3A4", "inducer", "moderate", new Set(["efavirenz", "phenobarbital"])],
];

/** Strength words qualifying a label phrase ("strong or moderate CYP2C19 inhibitors"). */
export function labelStrengthQualifiers(prefix: string): Set<string> {
  const m = prefix.match(STRENGTH_PREFIX_RE);
  if (!m?.[1]) return new Set();
  const out = new Set<string>();
  for (const word of m[1].toLowerCase().match(/[a-z]+/g) ?? []) {
    if (STRENGTH_SYNONYMS[word]) out.add(STRENGTH_SYNONYMS[word]);
  }
  return out;
}

/** Every strength word in *text*, including "weak". */
function labelStrengthWords(text: string): Set<string> {
  const words = text.toLowerCase().match(/\b(?:strong|potent|moderate|weak)\b/g) ?? [];
  return new Set(words.map((w) => STRENGTH_SYNONYMS[w] ?? w));
}

/** True if an ingredient is FDA-classified at one of *strengths* for (enzyme, role). */
export function cypStrengthSatisfied(
  ingredients: string[],
  enzyme: string,
  role: string,
  strengths: Set<string>,
): boolean {
  const ingSet = new Set(
    ingredients.map((i) => String(i).toLowerCase().split(/\s+/).filter(Boolean).join(" ")),
  );
  return CYP_STRENGTH_DRUGS.some(
    ([e, r, strength, members]) =>
      e === enzyme &&
      r === role &&
      strengths.has(strength) &&
      [...ingSet].some((ing) => members.has(ing)),
  );
}

// "Coadministration with eliglustat is contraindicated in subjects ... taking strong or
// moderate CYP2D6 inhibitors" (itraconazole): the enzyme phrase is a condition on a third drug.
const THIRD_DRUG_CONDITION_RE =
  /^.*\b(?:co-?administration|concomitant\s+(?:use|administration))\s+with\s+(.+?)\s+(?:is|are)\s+contraindicated\s+in\s+(?:subjects|patients)\b[^;:]*\b(?:taking|receiving)\b[^,;:]*$/i;

/** Drug(s) whose contraindication depends on the enzyme phrase following *prefix*, or "". */
function thirdDrugCondition(prefix: string): string {
  return prefix.match(THIRD_DRUG_CONDITION_RE)?.[1] ?? "";
}

// Substrates that labels give as examples but the role table above does not carry, used only
// to recognize such a list (posaconazole: "CYP3A4 substrates (pimozide, quinidine)").
const LISTED_SUBSTRATES = ["pimozide", "thioridazine", "cisapride", "ergotamine", "dihydroergotamine"];

/** True if *text* names individual substrates of *enzyme* rather than substrates at large. */
function namesCypSubstrate(text: string, enzyme: string): boolean {
  const curated = CYP_ROLE_DRUGS.filter(([e, role]) => e === enzyme && role === "substrate");
  return namesAny(text, [...curated.flatMap(([, , members]) => [...members]), ...LISTED_SUBSTRATES]);
}

export function extractCypRoles(
  ingredients: string[],
  drugClasses?: string[],
): Array<[string, "substrate" | "inhibitor" | "inducer"]> {
  const roles: Array<[string, "substrate" | "inhibitor" | "inducer"]> = [];
  const seen = new Set<string>();
  const add = (enzyme: string, role: "substrate" | "inhibitor" | "inducer") => {
    const key = `${enzyme}|${role}`;
    if (!seen.has(key)) {
      seen.add(key);
      roles.push([enzyme, role]);
    }
  };

  for (const clsName of drugClasses ?? []) {
    for (const m of String(clsName).matchAll(CYP_CLASS_RE)) {
      const iso = m[1].toUpperCase();
      const enzyme = iso === "3A" || iso === "3A5" ? "CYP3A4" : `CYP${iso}`;
      add(enzyme, m[2].toLowerCase() as "substrate" | "inhibitor" | "inducer");
    }
  }

  const ingSet = new Set(ingredients.map((i) => String(i).toLowerCase().split(/\s+/).filter(Boolean).join(" ")));
  for (const [enzyme, role, members] of CYP_ROLE_DRUGS) {
    for (const ing of ingSet) {
      if (members.has(ing)) {
        add(enzyme, role);
        break;
      }
    }
  }
  return roles;
}

function cypRolePatterns(enzyme: string, role: "substrate" | "inhibitor" | "inducer"): RegExp[] {
  const iso = enzyme.toUpperCase().startsWith("CYP") ? enzyme.slice(3) : enzyme;
  const enz =
    iso.toUpperCase() === "3A4"
      ? String.raw`(?:cyp\s*3a(?:4(?:/5)?)?|cytochrome\s+p450\s+3a(?:4(?:/5)?)?)`
      : `(?:cyp\\s*${escapeRegex(iso)}|cytochrome\\s+p450\\s+${escapeRegex(iso)})`;
  if (role === "inhibitor") {
    return [
      new RegExp(`(?<![a-z0-9])${enz}(?:\\s+(?:iso)?enzymes?)?\\s+inhibitors?(?![a-z0-9])`, "i"),
      new RegExp(`(?<![a-z0-9])inhibitors?(?:\\s+(?:and|or)\\s+inducers?)?\\s+of\\s+${enz}(?![a-z0-9])`, "i"),
    ];
  }
  if (role === "inducer") {
    return [
      new RegExp(`(?<![a-z0-9])${enz}(?:\\s+(?:iso)?enzymes?)?\\s+inducers?(?![a-z0-9])`, "i"),
      new RegExp(`(?<![a-z0-9])inducers?(?:\\s+(?:and|or)\\s+inhibitors?)?\\s+of\\s+${enz}(?![a-z0-9])`, "i"),
    ];
  }
  return [
    new RegExp(`(?<![a-z0-9])${enz}\\s+substrates?(?![a-z0-9])`, "i"),
    new RegExp(`(?<![a-z0-9])substrates?\\s+of\\s+${enz}(?![a-z0-9])`, "i"),
    new RegExp(
      `(?<![a-z0-9])metabolized\\s+(?:(?:primarily|predominantly|mainly|extensively|largely)\\s+)?by\\s+${enz}(?![a-z0-9])`,
      "i",
    ),
  ];
}

/**
 * True if Drug Interactions names the other drug in a contraindicated *strengths* group.
 *
 * Tizanidine 7.1: "strong cytochrome P450 1A2 (CYP1A2) inhibitors (e.g., fluvoxamine,
 * ciprofloxacin) is contraindicated", while FDA's table lists ciprofloxacin as moderate.
 */
function labelContraindicatesByName(
  interactions: string,
  enzyme: string,
  role: "substrate" | "inhibitor" | "inducer",
  strengths: Set<string>,
  otherTerms: string[],
): boolean {
  return interactions
    .split(SENTENCE_SPLIT_RE)
    .some(
      (sentence) =>
        sentence.toLowerCase().includes("contraindicated") &&
        [...labelStrengthWords(sentence)].every((w) => strengths.has(w)) &&
        namesAny(sentence, otherTerms) &&
        cypRolePatterns(enzyme, role).some((p) => p.test(sentence)),
    );
}

/**
 * The label sentence that warns about (enzyme, role) for the other drug, or "".
 *
 * Skipped: passages reporting the absence of a clinically relevant effect, substrate
 * statements scoped to a pharmacologic class the other drug is not in, and, under
 * Contraindications:
 *
 * - strength-qualified phrases ("strong CYP3A4 inhibitors") the other drug is not
 *   FDA-classified for, unless the label's own *interactions* text names it;
 * - phrases that are a condition on a third drug ("with eliglustat ... in subjects
 *   taking strong or moderate CYP2D6 inhibitors");
 * - substrate statements that list drugs by name, in that sentence or the next. A listed
 *   co-medication is already a direct match, so one reaching this point is not listed.
 */
function enzymeMatchSentence(
  text: string,
  enzyme: string,
  role: "substrate" | "inhibitor" | "inducer",
  section: string,
  ownTerms: string[],
  otherTerms: string[],
  otherClasses: string[],
  interactions: string,
): string {
  for (const pattern of cypRolePatterns(enzyme, role)) {
    const scan = new RegExp(pattern.source, "gi");
    let match: RegExpExecArray | null;
    while ((match = scan.exec(text)) !== null) {
      const [start, end] = sentenceBounds(text, match.index);
      const following = text.slice(end).trimStart().split(SENTENCE_SPLIT_RE);
      const window = [
        text.slice(start, end),
        ...following.slice(0, REASSURANCE_LOOKAHEAD_SENTENCES),
      ].join(" ");
      if (isReassuringLabelText(window)) continue;
      if (role === "substrate") {
        const scope = namedClassTerms(text.slice(start, match.index));
        if (scope.length > 0 && !scope.some((phrase) => otherClasses.includes(phrase))) continue;
      }
      if (section === "contraindications") {
        const strengths = labelStrengthQualifiers(text.slice(start, match.index));
        if (
          strengths.size > 0 &&
          !cypStrengthSatisfied(otherTerms, enzyme, role, strengths) &&
          !labelContraindicatesByName(interactions, enzyme, role, strengths, otherTerms)
        ) {
          continue;
        }
        const thirdDrug = thirdDrugCondition(text.slice(start, match.index));
        if (thirdDrug && !namesAny(thirdDrug, [...ownTerms, ...otherTerms])) continue;
        if (
          role === "substrate" &&
          namesCypSubstrate([text.slice(start, end), ...following.slice(0, 1)].join(" "), enzyme)
        ) {
          continue;
        }
      }
      return clipExcerpt(text.slice(start, end));
    }
  }
  return "";
}

const SYMPTOM_SYNONYMS: Record<string, string[]> = {
  "shortness of breath": ["dyspnea", "dyspnoea", "breathlessness"],
  "difficulty breathing": ["dyspnea", "dyspnoea", "respiratory distress"],
  heartburn: ["dyspepsia", "acid reflux", "gastroesophageal reflux"],
  "stomach pain": ["abdominal pain", "epigastric pain", "gastric pain"],
  diarrhea: ["diarrhoea"],
  diarrhoea: ["diarrhea"],
  swelling: ["oedema", "edema", "angioedema"],
  nosebleed: ["epistaxis"],
  "muscle pain": ["myalgia"],
  "muscle ache": ["myalgia"],
  "joint pain": ["arthralgia"],
  itching: ["pruritus"],
  rash: ["erythema", "urticaria", "maculopapular"],
  hives: ["urticaria"],
  dizziness: ["vertigo", "lightheadedness"],
  vomiting: ["emesis"],
  emesis: ["vomiting"],
  dyspepsia: ["heartburn", "indigestion"],
  epistaxis: ["nosebleed"],
  myalgia: ["muscle pain"],
  arthralgia: ["joint pain"],
  pruritus: ["itching"],
  urticaria: ["hives", "rash"],
  syncope: ["fainting"],
  dyspnea: ["shortness of breath", "difficulty breathing"],
  dyspnoea: ["shortness of breath", "difficulty breathing"],
  fatigue: ["asthenia", "malaise"],
  "hair loss": ["alopecia"],
  "high blood pressure": ["hypertension"],
  "low blood pressure": ["hypotension"],
  fainting: ["syncope"],
  bleeding: ["haemorrhage", "hemorrhage"],
  constipation: ["obstipation"],
  headache: ["cephalalgia"],
};

export function classifyPubMedEvidence(pubTypes: string[]): {
  evidenceLevel: string;
  isRetracted: boolean;
} {
  const lower = pubTypes.map((p) => String(p).trim().toLowerCase()).filter(Boolean);
  const isRetracted = lower.some(
    (p) => p.includes("retracted publication") || p.includes("retraction of publication"),
  );
  if (lower.some((p) => p.includes("meta-analysis") || p.includes("systematic review"))) {
    return { evidenceLevel: "Meta-Analysis / Systematic Review", isRetracted };
  }
  if (lower.some((p) => p.includes("randomized controlled trial"))) {
    return { evidenceLevel: "Randomized Controlled Trial", isRetracted };
  }
  if (lower.some((p) => p.includes("clinical trial"))) {
    return { evidenceLevel: "Clinical Trial", isRetracted };
  }
  if (lower.some((p) => p.includes("observational study") || p.includes("cohort") || p.includes("multicenter study"))) {
    return { evidenceLevel: "Observational / Cohort Study", isRetracted };
  }
  if (lower.some((p) => p.includes("case reports"))) {
    return { evidenceLevel: "Case Report", isRetracted };
  }
  if (lower.some((p) => p.includes("review"))) {
    return { evidenceLevel: "Review", isRetracted };
  }
  return { evidenceLevel: "Journal Article", isRetracted };
}

export function computeDisproportionality(
  a: number,
  drugTotal: number,
  eventTotal: number,
  faersTotal: number,
): {
  prr: number;
  chi2: number;
  ror: number;
  ror_ci_low: number;
  ror_ci_high: number;
  ic_025: number;
  is_disproportionality_signal: boolean;
} | null {
  if (a <= 0 || drugTotal <= a || eventTotal <= a || faersTotal <= 0) return null;
  const b = drugTotal - a;
  const c = eventTotal - a;
  const d = faersTotal - a - b - c;
  if (b <= 0 || c <= 0 || d <= 0) return null;

  const n = a + b + c + d;
  const prr = a / (a + b) / (c / (c + d));
  const denom = (a + b) * (c + d) * (a + c) * (b + d);
  if (denom <= 0) return null;
  const yates = Math.max(0, Math.abs(a * d - b * c) - n / 2);
  const chi2 = (n * yates * yates) / denom;

  const ror = (a * d) / (b * c);
  const se = Math.sqrt(1 / a + 1 / b + 1 / c + 1 / d);
  const z = 1.959963984540054;
  const lnRor = Math.log(ror);
  const rorCiLow = Math.exp(lnRor - z * se);
  const rorCiHigh = Math.exp(lnRor + z * se);

  const expected = ((a + b) * (a + c)) / n;
  const ic = Math.log2((a + 0.5) / (expected + 0.5));
  const ic025 = ic - 3.3 * (a + 0.5) ** -0.5 - 2 * (a + 0.5) ** -1.5;

  const round2 = (x: number) => Math.round(x * 100) / 100;
  return {
    prr: round2(prr),
    chi2: round2(chi2),
    ror: round2(ror),
    ror_ci_low: round2(rorCiLow),
    ror_ci_high: round2(rorCiHigh),
    ic_025: round2(ic025),
    is_disproportionality_signal: a >= 3 && prr >= 2 && chi2 >= 4 && rorCiLow > 1,
  };
}

export function findCoMedicationMentions(
  reports: FDADrugSafetyReport[],
  sections: LabelSections[],
): CoMedicationMention[][] {
  const terms = reports.map(mentionTerms);
  const classTerms = reports.map((r) => expandClassTerms(r.drug_classes, r.atc_codes));
  const cypRoles = reports.map((r, idx) => extractCypRoles(terms[idx], r.drug_classes));
  const display = (r: FDADrugSafetyReport) => r.normalized.ingredient_name ?? r.query;
  return reports.map((report, i) => {
    const own = new Set(terms[i]);
    const ownClasses = new Set(classTerms[i]);
    const ownCyp = new Set(cypRoles[i].map(([e, role]) => `${e}|${role}`));
    const found: CoMedicationMention[] = [];
    reports.forEach((other, j) => {
      if (i === j) return;
      for (const section of LABEL_SECTIONS) {
        const text = sections[i]?.[section] ?? "";
        if (!text) continue;
        let hit: { term: string; excerpt: string; matchType: "direct" | "class" | "enzyme" } | null = null;
        for (const term of terms[j]) {
          if (own.has(term)) continue; // shared ingredient (e.g. two acetaminophen products)
          const pattern = new RegExp(`(?<![a-z0-9])${escapeRegex(term)}(?![a-z0-9])`, "i");
          if (pattern.test(text)) {
            hit = { term, excerpt: mentionExcerpt(text, pattern), matchType: "direct" };
            break;
          }
        }
        if (!hit) {
          for (const cterm of classTerms[j]) {
            if (ownClasses.has(cterm)) continue;
            const pattern = new RegExp(`(?<![a-z0-9])${escapeRegex(cterm)}(?![a-z0-9])`, "i");
            if (pattern.test(text)) {
              hit = { term: cterm, excerpt: mentionExcerpt(text, pattern), matchType: "class" };
              break;
            }
          }
        }
        if (!hit) {
          for (const [enzyme, role] of cypRoles[j]) {
            if (ownCyp.has(`${enzyme}|${role}`)) continue;
            const excerpt = enzymeMatchSentence(
              text,
              enzyme,
              role,
              section,
              terms[i],
              terms[j],
              classTerms[j],
              sections[i]?.drug_interactions ?? "",
            );
            if (excerpt) {
              hit = { term: `${enzyme} ${role}`, excerpt, matchType: "enzyme" };
              break;
            }
          }
        }
        if (hit) {
          found.push({
            label_drug: display(report),
            mentioned_drug: display(other),
            matched_term: hit.term,
            section,
            excerpt: hit.excerpt,
            match_type: hit.matchType,
          });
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

async function cachedFetchInternal<T>(
  db: D1Database,
  namespace: string,
  base: string,
  params: Record<string, string | number | undefined> | undefined,
  ttlSeconds: number,
  toolName: string,
  treat404AsEmpty = true,
  options: FetchOptions = {},
  asText = false,
): Promise<{ data: T | null; trace: ToolTraceEntry }> {
  const requestUrl = buildUrl(base, params);
  const publicParams = params
    ? Object.fromEntries(Object.entries(params).filter(([k]) => !SECRET_PARAMS.has(k)))
    : undefined;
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
      const parsed = JSON.parse(cached.value_json) as { __empty__?: boolean; __text__?: string } & T;
      const isEmpty = Boolean(parsed.__empty__);
      const data = isEmpty
        ? null
        : asText && typeof parsed.__text__ === "string"
          ? (parsed.__text__ as T)
          : parsed;
      return {
        data,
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
        headers: {
          "User-Agent": USER_AGENT,
          Accept: asText ? "application/xml, text/plain, */*" : "application/json",
        },
        signal: AbortSignal.timeout(9500 + (options.minIntervalMs ?? 0)),
      };
      await paceHost(host, options.minIntervalMs ?? 0);
      const resp = await fetch(requestUrl, init);
      const latency = Math.round((performance.now() - started) * 100) / 100;

      if (resp.status === 200) {
        const value = asText ? ((await resp.text()) as T) : ((await resp.json()) as T);
        const stored = asText ? JSON.stringify({ __text__: value }) : JSON.stringify(value);
        await db
          .prepare(
            "INSERT INTO api_cache (cache_key, namespace, value_json, created_at, expires_at) VALUES (?, ?, ?, ?, ?) " +
              "ON CONFLICT(cache_key) DO UPDATE SET value_json=excluded.value_json, created_at=excluded.created_at, expires_at=excluded.expires_at",
          )
          .bind(cacheKey, namespace, stored, nowSec, nowSec + ttlSeconds)
          .run()
          .catch((e) =>
            console.error(JSON.stringify({ message: "d1 cache write error", error: String(e) })),
          );
        return {
          data: value,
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

function cachedGetJson<T>(
  db: D1Database,
  namespace: string,
  base: string,
  params: Record<string, string | number | undefined> | undefined,
  ttlSeconds: number,
  toolName: string,
  treat404AsEmpty = true,
  options: FetchOptions = {},
): Promise<{ data: T | null; trace: ToolTraceEntry }> {
  return cachedFetchInternal<T>(
    db,
    namespace,
    base,
    params,
    ttlSeconds,
    toolName,
    treat404AsEmpty,
    options,
    false,
  );
}

function cachedGetText(
  db: D1Database,
  namespace: string,
  base: string,
  params: Record<string, string | number | undefined> | undefined,
  ttlSeconds: number,
  toolName: string,
  treat404AsEmpty = true,
  options: FetchOptions = {},
): Promise<{ data: string | null; trace: ToolTraceEntry }> {
  return cachedFetchInternal<string>(
    db,
    namespace,
    base,
    params,
    ttlSeconds,
    toolName,
    treat404AsEmpty,
    options,
    true,
  );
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

function structuredExcerpt(text: string | undefined | null, maxChars = 3000): string | null {
  if (!text) return null;
  const lines = text.split(/\r?\n/).map((line) => line.replace(/[ \t]+/g, " ").trim());
  const cleaned = lines.join("\n").replace(/\n{3,}/g, "\n\n").trim();
  if (!cleaned) return null;
  if (cleaned.length <= maxChars) return cleaned;
  const idx = cleaned.lastIndexOf(" ", maxChars);
  return `${cleaned.slice(0, idx > 0 ? idx : maxChars)}…`;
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
    renal_impairment?: string[];
    hepatic_impairment?: string[];
    use_in_specific_populations?: string[];
    dosage_and_administration?: string[];
  }

  let labelRecord: OpenFDALabelRecord | null = null;
  for (const q of queries) {
    const res = await cachedGetJson<{ results?: OpenFDALabelRecord[] }>(
      db,
      "openfda.label",
      "https://api.fda.gov/drug/label.json",
      { search: q, limit: 5 },
      86400,
      "openfda_label",
    );
    traces.push(res.trace);
    const labelResults = res.data?.results ?? [];
    if (labelResults.length > 0) {
      labelRecord =
        labelResults.find((r) => (r.boxed_warning?.length ?? 0) > 0 || (r.adverse_reactions?.length ?? 0) > 0) ??
        labelResults[0];
      break;
    }
  }

  const faersSignals: AdverseReactionSignal[] = [];
  const faersTargets = ingredients.length > 0 ? ingredients : drug.query ? [drug.query] : [];
  if (faersTargets.length > 0) {
    const faersSearch = faersTargets.map((t) => `patient.drug.medicinalproduct:"${t}"`).join(" AND ");
    const faersResp = await cachedGetJson<{
      results?: Array<{ term?: string; count?: number }>;
    }>(
      db,
      "openfda.faers",
      "https://api.fda.gov/drug/event.json",
      {
        search: faersSearch,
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

    if (faersSignals.length > 0) {
      const [drugMeta, globalMeta, bgCounts] = await Promise.all([
        cachedGetJson<{ meta?: { results?: { total?: number } } }>(
          db,
          "openfda.faers_drug_total",
          "https://api.fda.gov/drug/event.json",
          { search: faersSearch, limit: 1 },
          86400,
          "openfda_faers_stats",
        ).catch(() => null),
        cachedGetJson<{ meta?: { results?: { total?: number } } }>(
          db,
          "openfda.faers_global_total",
          "https://api.fda.gov/drug/event.json",
          { limit: 1 },
          604800,
          "openfda_faers_stats",
        ).catch(() => null),
        cachedGetJson<{ results?: Array<{ term?: string; count?: number }> }>(
          db,
          "openfda.faers_reaction_bg",
          "https://api.fda.gov/drug/event.json",
          { count: "patient.reaction.reactionmeddrapt.exact", limit: 100 },
          604800,
          "openfda_faers_stats",
        ).catch(() => null),
      ]);
      if (drugMeta?.trace) traces.push(drugMeta.trace);
      if (globalMeta?.trace) traces.push(globalMeta.trace);
      if (bgCounts?.trace) traces.push(bgCounts.trace);
      const drugTotal = Number(drugMeta?.data?.meta?.results?.total ?? 0);
      const faersTotal = Number(globalMeta?.data?.meta?.results?.total ?? 0);
      const bgMap = new Map<string, number>();
      for (const r of bgCounts?.data?.results ?? []) {
        if (r.term && r.count !== undefined) bgMap.set(r.term.toUpperCase(), Number(r.count));
      }
      if (drugTotal > 0 && faersTotal > drugTotal) {
        const missingTerms = faersSignals
          .slice(0, 6)
          .map((s) => s.term)
          .filter((t) => !bgMap.has(t.toUpperCase()));
        if (missingTerms.length > 0) {
          const perTerm = await Promise.all(
            missingTerms.map((term) =>
              cachedGetJson<{ meta?: { results?: { total?: number } } }>(
                db,
                "openfda.faers_reaction_total",
                "https://api.fda.gov/drug/event.json",
                { search: `patient.reaction.reactionmeddrapt.exact:"${term}"`, limit: 1 },
                604800,
                "openfda_faers_stats",
              ).catch(() => null),
            ),
          );
          missingTerms.forEach((term, idx) => {
            const hit = perTerm[idx];
            if (hit?.trace) traces.push(hit.trace);
            const total = Number(hit?.data?.meta?.results?.total ?? 0);
            if (total > 0) bgMap.set(term.toUpperCase(), total);
          });
        }
        if (bgMap.size > 0) {
          for (const sig of faersSignals) {
            const stats = computeDisproportionality(
              sig.report_count,
              drugTotal,
              bgMap.get(sig.term.toUpperCase()) ?? 0,
              faersTotal,
            );
            if (stats) Object.assign(sig, stats);
          }
        }
      }
    }
  }

  const [drugClasses, atcCodes, pgxGuidance] = await (async (): Promise<
    [string[], string[], PharmacogenomicGuidance[]]
  > => {
    if (!drug.rxcui) return [[], [], []];
    const [clsRes, atcRes, pgxRes] = await Promise.all([
      cachedGetJson<{
        rxclassDrugInfoList?: {
          rxclassDrugInfo?: Array<{ rxclassMinConceptItem?: { className?: string; classType?: string } }>;
        };
      }>(
        db,
        "rxclass.fdaspl",
        "https://rxnav.nlm.nih.gov/REST/rxclass/class/byRxcui.json",
        { rxcui: drug.rxcui, relaSource: "FDASPL" },
        604800,
        "rxclass_fdaspl",
      ).catch(() => null),
      cachedGetJson<{
        rxclassDrugInfoList?: {
          rxclassDrugInfo?: Array<{
            minConcept?: { tty?: string };
            rxclassMinConceptItem?: { classId?: string; className?: string; classType?: string };
          }>;
        };
      }>(
        db,
        "rxclass.atc",
        "https://rxnav.nlm.nih.gov/REST/rxclass/class/byRxcui.json",
        { rxcui: drug.rxcui, relaSource: "ATC" },
        604800,
        "rxclass_atc",
      ).catch(() => null),
      cachedGetJson<
        Array<{
          genesymbol?: string;
          cpiclevel?: string;
          citations?: string[] | null;
          guideline?: { name?: string; url?: string } | null;
        }>
      >(
        db,
        "cpic.pair",
        "https://api.cpicpgx.org/v1/pair",
        {
          drugid: `eq.RxNorm:${drug.rxcui}`,
          removed: "eq.false",
          select: "genesymbol,cpiclevel,guidelineid,citations,guideline(name,url)",
        },
        604800,
        "cpic_pgx",
      ).catch(() => null),
    ]);
    if (clsRes?.trace && clsRes.trace.status !== "error") traces.push(clsRes.trace);
    if (atcRes?.trace && atcRes.trace.status !== "error") traces.push(atcRes.trace);
    if (pgxRes?.trace && pgxRes.trace.status !== "error") traces.push(pgxRes.trace);

    const classes: string[] = [];
    for (const entry of clsRes?.data?.rxclassDrugInfoList?.rxclassDrugInfo ?? []) {
      const item = entry.rxclassMinConceptItem;
      const name = String(item?.className ?? "").trim();
      const ctype = String(item?.classType ?? "").toUpperCase();
      if (name && (!ctype || ctype === "EPC" || ctype === "MOA") && !classes.includes(name)) {
        classes.push(name);
      }
      if (classes.length >= 6) break;
    }

    const rawAtc = (atcRes?.data?.rxclassDrugInfoList?.rxclassDrugInfo ?? []).filter((entry) =>
      String(entry.rxclassMinConceptItem?.classType ?? "")
        .toUpperCase()
        .startsWith("ATC"),
    );
    const singleAtc = rawAtc.filter(
      (entry) => String(entry.minConcept?.tty ?? "").toUpperCase() !== "MIN",
    );
    const atcList: string[] = [];
    for (const entry of singleAtc.length > 0 ? singleAtc : rawAtc) {
      const item = entry.rxclassMinConceptItem;
      const cid = String(item?.classId ?? "").trim().toUpperCase();
      const cname = String(item?.className ?? "").trim();
      if (!cid) continue;
      const label = cname ? `${cid} (${cname})` : cid;
      if (!atcList.includes(label)) atcList.push(label);
      if (atcList.length >= 6) break;
    }

    const pgx: PharmacogenomicGuidance[] = [];
    const seenPgx = new Set<string>();
    const rows = Array.isArray(pgxRes?.data) ? pgxRes.data : [];
    for (const row of rows) {
      const gene = String(row.genesymbol ?? "").trim();
      const level = String(row.cpiclevel ?? "").trim();
      if (!gene || !["A", "A/B", "B"].includes(level.toUpperCase())) continue;
      const key = `${gene.toUpperCase()}|${level.toUpperCase()}`;
      if (seenPgx.has(key)) continue;
      seenPgx.add(key);
      pgx.push({
        gene,
        cpic_level: level,
        guideline_name: row.guideline?.name ?? null,
        guideline_url: row.guideline?.url ?? null,
        citations: (row.citations ?? []).map(String).filter(Boolean).slice(0, 4),
      });
    }
    return [classes, atcList, pgx];
  })();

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

  const [recalls, shortages, fullSections, organImpairment] = await (async (): Promise<
    [FDARecallNotice[], FDAShortageNotice[], Record<string, string>, OrganImpairmentGuidance]
  > => {
    const outRecalls: FDARecallNotice[] = [];
    const outShortages: FDAShortageNotice[] = [];
    if (faersTargets.length > 0) {
      const recallQuery = faersTargets.map((t) => `openfda.generic_name:"${t}"`).join(" AND ");
      const shortageQuery = faersTargets.map((t) => `"${t}"`).join(" ");
      const [recallRes, shortageRes] = await Promise.all([
        cachedGetJson<{
          results?: Array<{
            recall_number?: string;
            classification?: string;
            status?: string;
            recall_initiation_date?: string;
            reason_for_recall?: string;
          }>;
        }>(
          db,
          "openfda.recalls",
          "https://api.fda.gov/drug/enforcement.json",
          { search: recallQuery, limit: 3 },
          86400,
          "openfda_recalls",
        ).catch(() => null),
        cachedGetJson<{
          results?: Array<{
            generic_name?: string;
            status?: string;
            availability?: string;
            update_type?: string;
            initial_posting_date?: string;
            related_info?: string;
          }>;
        }>(
          db,
          "openfda.shortages",
          "https://api.fda.gov/drug/shortages.json",
          { search: shortageQuery, limit: 3 },
          43200,
          "openfda_shortages",
        ).catch(() => null),
      ]);
      if (recallRes?.trace) traces.push(recallRes.trace);
      if (shortageRes?.trace) traces.push(shortageRes.trace);
      for (const row of recallRes?.data?.results ?? []) {
        const cls = String(row.classification ?? "");
        if (cls && cls !== "Class I" && cls !== "Class II") continue;
        const reason = cleanLabelText(row.reason_for_recall);
        outRecalls.push({
          recall_number: row.recall_number ?? null,
          classification: cls || null,
          status: row.status ?? null,
          recall_initiation_date: row.recall_initiation_date ?? null,
          reason_for_recall: reason ? truncateWordBoundary(reason, 600) : null,
        });
      }
      const seenShortages = new Set<string>();
      for (const row of shortageRes?.data?.results ?? []) {
        const gname = String(row.generic_name ?? "").trim() || null;
        const avail = String(row.availability ?? "").trim() || null;
        const status = String(row.status ?? "").trim() || null;
        const rel = cleanLabelText(row.related_info);
        if (!avail && !status && !rel) continue;
        const key = `${gname ?? ""}|${avail ?? ""}|${status ?? ""}`.toLowerCase();
        if (seenShortages.has(key)) continue;
        seenShortages.add(key);
        outShortages.push({
          generic_name: gname,
          status,
          availability: avail,
          update_type: row.update_type ?? null,
          initial_posting_date: row.initial_posting_date ?? null,
          related_info: rel ? truncateWordBoundary(rel, 350) : null,
        });
      }
    }

    const sections = extractFullLabelSections(labelRecord as Record<string, unknown> | null);
    const organRaw = cleanLabelText(
      [
        cleanLabelText(labelRecord?.renal_impairment),
        cleanLabelText(labelRecord?.hepatic_impairment),
        cleanLabelText(labelRecord?.use_in_specific_populations),
        cleanLabelText(labelRecord?.dosage_and_administration),
        cleanLabelText(labelRecord?.warnings_and_cautions ?? labelRecord?.warnings),
        cleanLabelText(labelRecord?.contraindications),
      ].filter(Boolean),
    );
    const renal: string[] = [];
    const hepatic: string[] = [];
    const seenR = new Set<string>();
    const seenH = new Set<string>();
    if (organRaw) {
      const renalRe = /\b(?:renal|kidney|egfr|creatinine\s+clearance|crcl|dialysis|hemodialysis|nephrotox)\b/i;
      const hepaticRe = /\b(?:hepatic|liver|cirrhosis|transaminase|ast|alt|bilirubin|child-pugh|hepatotox)\b/i;
      for (const sent of splitSentences(organRaw)) {
        const s = sent.trim();
        if (s.length < 20) continue;
        const clipped = truncateWordBoundary(s, 360);
        const key = clipped.toLowerCase();
        if (renalRe.test(s) && !seenR.has(key) && renal.length < 4) {
          seenR.add(key);
          renal.push(clipped);
        }
        if (hepaticRe.test(s) && !seenH.has(key) && hepatic.length < 4) {
          seenH.add(key);
          hepatic.push(clipped);
        }
      }
    }
    return [outRecalls, outShortages, sections, { renal, hepatic }];
  })();

  const combinedLabel = normalizeSymptomText(
    [
      boxed,
      ...warningsList,
      adverse,
      contraindications,
      fullSections.warnings,
      fullSections.adverse_reactions,
    ]
      .filter(Boolean)
      .join(" "),
  );
  const faersNames = faersSignals.map((signal) => normalizeSymptomText(signal.term));
  const symptomMatches: string[] = [];
  for (const sym of symptoms) {
    const clean = normalizeSymptomText(sym);
    if (!clean) continue;
    let inLabel = containsWordPhrase(combinedLabel, clean);
    let inFaers = faersNames.some(
      (term) => containsWordPhrase(term, clean) || containsWordPhrase(clean, term),
    );
    let viaSyn: string | null = null;
    if (!inLabel && !inFaers) {
      for (const syn of SYMPTOM_SYNONYMS[clean] ?? []) {
        const synLabel = containsWordPhrase(combinedLabel, syn);
        const synFaers = faersNames.some(
          (term) => containsWordPhrase(term, syn) || containsWordPhrase(syn, term),
        );
        if (synLabel || synFaers) {
          inLabel = synLabel;
          inFaers = synFaers;
          viaSyn = syn;
          break;
        }
      }
    }
    if (inLabel || inFaers) {
      const tags = [inLabel ? "FDA label" : null, inFaers ? "FAERS" : null].filter(Boolean);
      const via = viaSyn ? ` [via ${viaSyn}]` : "";
      symptomMatches.push(`${clean}${via} (${tags.join(" & ")})`);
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
      ...(Object.keys(fullSections).length > 0 ? { full_label_sections: fullSections } : {}),
      special_populations: specialPopulations,
      faers_top_reactions: faersSignals,
      symptom_label_matches: symptomMatches,
      faers_caveat: FAERS_CAVEAT,
      source_urls: sourceUrls,
      drug_classes: drugClasses,
      ...(atcCodes.length > 0 ? { atc_codes: atcCodes } : {}),
      pgx_guidance: pgxGuidance,
      ...(recalls.length > 0 ? { recalls } : {}),
      ...(shortages.length > 0 ? { shortages } : {}),
      ...(organImpairment.renal.length > 0 || organImpairment.hepatic.length > 0
        ? { organ_impairment: organImpairment }
        : {}),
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
      designModule?: { phases?: string[]; studyType?: string };
      conditionsModule?: { conditions?: string[] };
      armsInterventionsModule?: { interventions?: Array<{ name?: string }> };
      eligibilityModule?: {
        eligibilityCriteria?: string;
        sex?: string;
        minimumAge?: string;
        maximumAge?: string;
        healthyVolunteers?: boolean;
      };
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
      if ((resp.data?.studies ?? []).length > 0) {
        resp.trace.detail =
          "No recruiting studies found; showing active (not recruiting) and completed studies.";
      }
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
    const elig = ps?.eligibilityModule;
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
      study_type: ps?.designModule?.studyType ?? null,
      sex: elig?.sex ?? null,
      min_age: elig?.minimumAge ?? null,
      max_age: elig?.maximumAge ?? null,
      healthy_volunteers:
        elig?.healthyVolunteers !== undefined ? Boolean(elig.healthyVolunteers) : null,
      eligibility_excerpt: structuredExcerpt(elig?.eligibilityCriteria, 3000),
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

  let abstractMap = new Map<string, string>();
  if (opts.includeAbstracts && pmids.length > 0) {
    const efetch = await cachedGetText(
      db,
      "pubmed.efetch",
      "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
      {
        db: "pubmed",
        id: pmids.join(","),
        retmode: "xml",
        ...identity,
      },
      86400,
      "pubmed_efetch",
      true,
      fetchOpts,
    ).catch(() => null);
    if (efetch?.trace) traces.push(efetch.trace);
    abstractMap = parsePubMedEfetchXml(efetch?.data);
  }

  const articles: PubMedArticle[] = [];
  const resMap = esummary.data?.result ?? {};
  for (const pmid of pmids) {
    const item = resMap[pmid];
    if (!item || typeof item !== "object") continue;
    const doi = item.articleids?.find((a) => a.idtype === "doi")?.value ?? null;
    const pubTypes = item.pubtype ?? [];
    const { evidenceLevel, isRetracted } = classifyPubMedEvidence(pubTypes);
    articles.push({
      pmid,
      title: String(item.title ?? `PubMed Article ${pmid}`).replace(/\.$/, ""),
      journal: String(item.fulljournalname ?? item.source ?? "Unknown"),
      pub_date: String(item.pubdate ?? "Unknown"),
      pub_types: pubTypes,
      evidence_level: evidenceLevel,
      is_retracted: isRetracted,
      authors: (item.authors ?? [])
        .slice(0, 3)
        .map((a) => a.name ?? "")
        .filter(Boolean),
      doi,
      abstract: abstractMap.get(pmid) ?? null,
      url: `https://pubmed.ncbi.nlm.nih.gov/${pmid}/`,
    });
  }
  return { articles, traces };
}

export function parsePubMedEfetchXml(xmlText: string | null | undefined): Map<string, string> {
  const out = new Map<string, string>();
  if (!xmlText || !xmlText.trimStart().startsWith("<")) return out;
  for (const art of xmlText.matchAll(/<PubmedArticle\b[\s\S]*?<\/PubmedArticle>/g)) {
    const block = art[0];
    const pmidMatch = block.match(/<MedlineCitation[^>]*>[\s\S]*?<PMID[^>]*>(\d+)<\/PMID>/);
    if (!pmidMatch) continue;
    const pmid = pmidMatch[1];
    const parts: string[] = [];
    for (const ab of block.matchAll(
      /<AbstractText(?:\s+[^>]*?Label=(?:"([^"]+)"|'([^']+)'))?[^>]*>([\s\S]*?)<\/AbstractText>/g,
    )) {
      const text = decodeHtmlEntities(ab[3].replace(/<[^>]+>/g, " ")).replace(/\s+/g, " ").trim();
      if (!text) continue;
      const label = (ab[1] ?? ab[2])?.trim();
      parts.push(label && !text.startsWith(`${label}:`) ? `${label}: ${text}` : text);
    }
    if (parts.length > 0) out.set(pmid, parts.join("\n\n"));
  }
  return out;
}

interface AuditTarget {
  kind: "PMID" | "NCT" | "DOI";
  id: string;
  contextExcerpt: string | null;
  claimedTitle: string | null;
  claimedAuthors: string[];
  claimedYear: string | null;
}

const AUDIT_STOPWORDS = new Set([
  "about", "above", "advice", "after", "against", "also", "among", "analysis",
  "and", "another", "article", "associated", "because", "before", "between",
  "both", "cited", "clinical", "cohort", "compared", "comparison", "confirmed",
  "could", "data", "during", "educational", "effect", "effects", "efficacy",
  "evaluated", "evidence", "examined", "fake", "findings", "for", "found", "from",
  "group", "have", "health", "however", "in", "included", "including", "into",
  "journal", "literature", "medical", "methods", "more", "most", "none", "not",
  "only", "outcomes", "other", "our", "paper", "patients", "pmid", "prior",
  "published", "purposes", "randomized", "real", "record", "records", "refs",
  "report", "reported", "reports", "research", "results", "retracted", "review",
  "safety", "several", "should", "showed", "shown", "significantly", "since",
  "some", "studies", "study", "such", "summary", "than", "that", "their", "them",
  "then", "there", "these", "they", "this", "those", "through", "treatment",
  "trial", "trials", "under", "using", "valid", "verified", "were", "what",
  "when", "where", "which", "while", "with", "within", "without", "would",
]);

function stripAccents(value: string): string {
  return value.normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
}

function normAuditTokens(text: string, minLen = 5): Set<string> {
  const clean = stripAccents(text).toLowerCase();
  const raw = clean.match(/[a-z0-9]{2,}/g) ?? [];
  return new Set(raw.filter((t) => t.length >= minLen && !AUDIT_STOPWORDS.has(t) && !/^\d+$/.test(t)));
}

function extractBibBlocks(text: string): Array<Record<string, string>> {
  const blocks: Array<Record<string, string>> = [];
  const headRe = /@([a-zA-Z]+)\s*\{\s*([^,\s]+)\s*,/gm;
  for (const match of text.matchAll(headRe)) {
    const start = (match.index ?? 0) + match[0].length;
    let depth = 1;
    let pos = start;
    while (pos < text.length && depth > 0) {
      if (text[pos] === "{") depth++;
      else if (text[pos] === "}") depth--;
      pos++;
    }
    const body = text.slice(start, Math.max(start, pos - 1));
    const fields: Record<string, string> = { _raw: text.slice(match.index ?? 0, pos) };
    const fieldRe =
      /\b(author|title|year|doi|pmid|eprint|url)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|"([^"]*)"|(\d{4,9}))/gi;
    for (const fm of body.matchAll(fieldRe)) {
      const key = fm[1].toLowerCase();
      const val = (fm[2] ?? fm[3] ?? fm[4] ?? "").replace(/[{}]+/g, "").replace(/\s+/g, " ").trim();
      if (val) fields[key] = val;
    }
    if (fields.doi || fields.pmid || fields.eprint || fields.url) blocks.push(fields);
  }
  return blocks;
}

function bibAuthorSurnames(authorStr: string): string[] {
  const surnames: string[] = [];
  for (const part of authorStr.split(/\s+and\s+/i)) {
    const p = part.trim();
    if (!p || /^(?:others|et al\.?)$/i.test(p)) continue;
    const rawSur = p.includes(",") ? p.split(",", 1)[0].trim() : p.split(/\s+/).at(-1) ?? "";
    const sur = rawSur.replace(/[^A-Za-z\u00c0-\u017f'-]/g, "");
    if (sur.length >= 2) surnames.push(sur);
  }
  return surnames.slice(0, 5);
}

function proseClaimWindow(
  text: string,
  start: number,
  end: number,
): { excerpt: string; authors: string[]; year: string | null } {
  const left = Math.max(0, start - 150);
  const right = Math.min(text.length, end + 50);
  let pre = text.slice(left, start);
  let cut = 0;
  for (const m of pre.matchAll(/(?:[.!?]\s+(?=[A-Z("'])|\n)/g)) {
    cut = Math.max(cut, (m.index ?? 0) + m[0].length);
  }
  for (const m of pre.matchAll(
    /(?:PMID[:\s#-]*\d{5,9}|NCT\d{8}|10\.\d{4,9}\/[^\s,;\]\)\}"'<>]+)\s*(?:\)\s*[,;]?\s*(?:and\b)?|[.;]\s*)/gi,
  )) {
    cut = Math.max(cut, (m.index ?? 0) + m[0].length);
  }
  pre = pre.slice(cut);
  let tail = text.slice(start, right);
  const tailBreak = tail.slice(end - start).match(/(?:[.!?]\s|\n)/);
  if (tailBreak && tailBreak.index !== undefined) {
    tail = tail.slice(0, end - start + tailBreak.index + 1);
  }
  const clause = `${pre}${tail}`.replace(/\s+/g, " ").trim();
  const authors: string[] = [];
  const etAlRe = /\b([A-Z][a-z\u00c0-\u017f'-]{2,})\s+(?:et\s+al\.?|(?:and|&)\s+[A-Z][a-z\u00c0-\u017f'-]{2,})\b/g;
  const parenRe = /\(\s*([A-Z][a-z\u00c0-\u017f'-]{2,})[,\s]+(?:19|20)\d{2}\b/g;
  for (const pat of [etAlRe, parenRe]) {
    for (const m of clause.matchAll(pat)) {
      const cand = m[1];
      if (!authors.includes(cand) && !AUDIT_STOPWORDS.has(cand.toLowerCase())) {
        authors.push(cand);
      }
    }
  }
  const years = clause.match(/\b(?:19|20)\d{2}\b/g) ?? [];
  return {
    excerpt: clause.slice(0, 240),
    authors: authors.slice(0, 3),
    year: years.length === 1 ? years[0] : null,
  };
}

function extractSurnames(author: string): string[] {
  const clean = stripAccents(author).trim();
  if (clean.includes(",")) {
    return clean.split(",", 1)[0].toLowerCase().match(/[a-z'-]{2,}/g) ?? [];
  }
  const parts = clean.split(/\s+/).filter(Boolean);
  if (parts.length === 0) return [];
  const tail = parts[parts.length - 1];
  if (parts.length >= 2 && tail.length <= 3 && tail === tail.toUpperCase()) {
    const first = parts[0].toLowerCase().replace(/[^a-z'-]/g, "");
    return first ? [first] : [];
  }
  const last = tail.toLowerCase().replace(/[^a-z'-]/g, "");
  return last ? [last] : [];
}

function evaluateCitationAlignment(
  target: AuditTarget,
  actual: { title?: string | null; authors?: string[]; year?: string | null; context?: string },
): string | null {
  const reasons: string[] = [];
  if (target.claimedYear && actual.year) {
    const ym = String(actual.year).match(/((?:19|20)\d{2})/);
    if (ym && Math.abs(Number(target.claimedYear) - Number(ym[1])) >= 2) {
      reasons.push(`Claimed year ${target.claimedYear} differs from indexed year ${ym[1]}`);
    }
  }
  if (target.claimedAuthors.length > 0 && (actual.authors?.length ?? 0) > 0) {
    const actualSet = new Set((actual.authors ?? []).flatMap(extractSurnames));
    const claimedSet = new Set(
      target.claimedAuthors.map((a) => stripAccents(a).toLowerCase().replace(/[^a-z'-]/g, "")).filter(Boolean),
    );
    const hasOverlap = [...claimedSet].some((c) => actualSet.has(c));
    if (actualSet.size > 0 && claimedSet.size > 0 && !hasOverlap) {
      reasons.push(
        `Claimed author (${target.claimedAuthors.slice(0, 2).join(", ")}) does not match indexed authors (${(actual.authors ?? []).slice(0, 3).join(", ")})`,
      );
    }
  }
  const corpus = [actual.title, actual.context].filter(Boolean).join(" ");
  const actualTokens = normAuditTokens(corpus, 4);
  if (target.claimedTitle && actualTokens.size > 0) {
    const bibTokens = normAuditTokens(target.claimedTitle, 4);
    if (bibTokens.size >= 3) {
      let matched = 0;
      for (const tok of bibTokens) if (actualTokens.has(tok)) matched++;
      if (matched / bibTokens.size < 0.25) {
        reasons.push("BibTeX title keywords conflict with the retrieved primary record");
      }
    }
  } else if (!target.claimedTitle && target.contextExcerpt && actualTokens.size > 0 && corpus.length >= 40) {
    const cleanedClaim = target.contextExcerpt.replace(
      /\b(?:PMID[:\s#-]*\d{5,9}|NCT\d{8}|10\.\d{4,9}\/\S+)\b/gi,
      " ",
    );
    const claimTokens = normAuditTokens(cleanedClaim, 5);
    const hasOverlap = [...claimTokens].some((t) => actualTokens.has(t));
    if (claimTokens.size >= 2 && !hasOverlap) {
      const sample = [...claimTokens].sort().slice(0, 3).join(", ");
      reasons.push(`Claim keywords (${sample}) have zero overlap with the retrieved record`);
    }
  }
  return reasons.length > 0 ? reasons.join("; ") : null;
}

export async function auditCitationsLive(
  db: D1Database,
  text: string,
  opts: PubMedOptions = {},
): Promise<{ result: CitationAuditResult; traces: ToolTraceEntry[] }> {
  const targets: AuditTarget[] = [];
  const seen = new Set<string>();
  const addTarget = (t: AuditTarget) => {
    if (targets.length >= 40) return;
    const clean = t.kind === "NCT" ? t.id.toUpperCase() : t.id;
    const key = `${t.kind}:${clean}`;
    if (seen.has(key)) return;
    seen.add(key);
    targets.push({ ...t, id: clean });
  };

  for (const bib of extractBibBlocks(text)) {
    const title = bib.title ?? null;
    const authors = bib.author ? bibAuthorSurnames(bib.author) : [];
    const year = bib.year && /^(?:19|20)\d{2}$/.test(bib.year) ? bib.year : null;
    let rawDoi = (bib.doi ?? "").replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, "").replace(/[.,;:)\s]+$/, "");
    let rawPmid = (bib.pmid ?? bib.eprint ?? "").match(/\d{5,9}/)?.[0] ?? "";
    if (!rawDoi && bib.url) {
      rawDoi = (bib.url.match(/(10\.\d{4,9}\/[^\s,;\]\)\}"'<>]+)/)?.[1] ?? "").replace(/[.,;:)}]+$/, "");
    }
    if (!rawPmid && bib.url) {
      rawPmid = bib.url.match(/pubmed\.ncbi\.nlm\.nih\.gov\/(\d{5,9})/i)?.[1] ?? "";
    }
    if (rawDoi) {
      addTarget({
        kind: "DOI",
        id: rawDoi,
        contextExcerpt: title ?? bib._raw.slice(0, 200),
        claimedTitle: title,
        claimedAuthors: authors,
        claimedYear: year,
      });
    }
    if (rawPmid) {
      addTarget({
        kind: "PMID",
        id: rawPmid,
        contextExcerpt: title ?? bib._raw.slice(0, 200),
        claimedTitle: title,
        claimedAuthors: authors,
        claimedYear: year,
      });
    }
  }

  for (const m of text.matchAll(/\bPMID[:\s#-]*(\d{5,9})\b/gi)) {
    const w = proseClaimWindow(text, m.index ?? 0, (m.index ?? 0) + m[0].length);
    addTarget({ kind: "PMID", id: m[1], contextExcerpt: w.excerpt, claimedTitle: null, claimedAuthors: w.authors, claimedYear: w.year });
  }
  for (const m of text.matchAll(/pubmed\.ncbi\.nlm\.nih\.gov\/(\d{5,9})/gi)) {
    const w = proseClaimWindow(text, m.index ?? 0, (m.index ?? 0) + m[0].length);
    addTarget({ kind: "PMID", id: m[1], contextExcerpt: w.excerpt, claimedTitle: null, claimedAuthors: w.authors, claimedYear: w.year });
  }
  for (const m of text.matchAll(/\b(NCT\d{8})\b/gi)) {
    const w = proseClaimWindow(text, m.index ?? 0, (m.index ?? 0) + m[0].length);
    addTarget({ kind: "NCT", id: m[1], contextExcerpt: w.excerpt, claimedTitle: null, claimedAuthors: w.authors, claimedYear: w.year });
  }
  for (const m of text.matchAll(
    /\b(?:https?:\/\/(?:dx\.)?doi\.org\/|DOI[:\s#-]*)(10\.\d{4,9}\/[^\s,;\]\)\}"'<>]+)/gi,
  )) {
    const cleaned = m[1].replace(/[.,;:)}]+$/, "");
    if (cleaned) {
      const w = proseClaimWindow(text, m.index ?? 0, (m.index ?? 0) + m[0].length);
      addTarget({ kind: "DOI", id: cleaned, contextExcerpt: w.excerpt, claimedTitle: null, claimedAuthors: w.authors, claimedYear: w.year });
    }
  }
  for (const m of text.matchAll(/\b(10\.\d{4,9}\/[^\s,;\]\)\}"'<>]+)/g)) {
    const cleaned = m[1].replace(/[.,;:)}]+$/, "");
    if (cleaned) {
      const w = proseClaimWindow(text, m.index ?? 0, (m.index ?? 0) + m[0].length);
      addTarget({ kind: "DOI", id: cleaned, contextExcerpt: w.excerpt, claimedTitle: null, claimedAuthors: w.authors, claimedYear: w.year });
    }
  }

  const disclaimerOk = verifyCitations(text, [], true).has_disclaimer;
  if (targets.length === 0) {
    return {
      result: {
        total_found: 0,
        verified_count: 0,
        retracted_count: 0,
        mismatch_count: 0,
        not_found_count: 0,
        has_disclaimer: disclaimerOk,
        passed: false,
        entries: [],
      },
      traces: [],
    };
  }

  const apiKey = opts.apiKey?.trim() || undefined;
  const email = opts.email?.trim() || PUBMED_EMAIL;
  const fetchOpts: FetchOptions = {
    minIntervalMs: apiKey ? NCBI_INTERVAL_WITH_KEY_MS : NCBI_INTERVAL_NO_KEY_MS,
  };
  const pmids = targets.filter((t) => t.kind === "PMID").map((t) => t.id);
  const ncts = targets.filter((t) => t.kind === "NCT").map((t) => t.id);
  const dois = targets.filter((t) => t.kind === "DOI").map((t) => t.id);
  const traces: ToolTraceEntry[] = [];
  const recordMap = new Map<
    string,
    { entry: CitationAuditEntry; context: string; authors: string[]; year: string | null }
  >();

  const pmidPromise =
    pmids.length > 0
      ? cachedGetJson<{
          result?: Record<
            string,
            {
              title?: string;
              fulljournalname?: string;
              source?: string;
              pubdate?: string;
              pubtype?: string[];
              authors?: Array<{ name?: string }>;
            }
          >;
        }>(
          db,
          "audit.pubmed",
          "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
          {
            db: "pubmed",
            id: pmids.join(","),
            retmode: "json",
            tool: "medisense-ai",
            email,
            api_key: apiKey,
          },
          86400,
          "audit_pubmed",
          true,
          fetchOpts,
        ).catch(() => null)
      : Promise.resolve(null);

  const openAlexPromise =
    dois.length > 0
      ? cachedGetJson<{
          results?: Array<{
            doi?: string;
            title?: string;
            publication_year?: number;
            is_retracted?: boolean;
            cited_by_count?: number;
          }>;
        }>(
          db,
          "audit.openalex",
          "https://api.openalex.org/works",
          {
            filter: `doi:${dois.slice(0, 40).map((d) => `https://doi.org/${d}`).join("|")}`,
            select: "doi,title,publication_year,is_retracted,cited_by_count",
            "per-page": String(Math.min(40, dois.length)),
          },
          86400,
          "audit_openalex",
        ).catch(() => null)
      : Promise.resolve(null);

  // Stay strictly below Cloudflare Worker's 50-subrequest limit across uncached batches.
  const nctBatch = ncts.slice(0, 20);
  const doiBatch = dois.slice(0, Math.max(0, 25 - nctBatch.length));

  const nctPromises = nctBatch.map((nct) =>
    cachedGetJson<{
      protocolSection?: {
        identificationModule?: { nctId?: string; briefTitle?: string; officialTitle?: string };
        statusModule?: { overallStatus?: string };
        conditionsModule?: { conditions?: string[] };
        armsInterventionsModule?: { interventions?: Array<{ name?: string }> };
        descriptionModule?: { briefSummary?: string };
      };
    }>(db, "audit.ctgov", `https://clinicaltrials.gov/api/v2/studies/${nct}`, undefined, 43200, "audit_ctgov")
      .then((res) => ({ nct, res }))
      .catch(() => ({ nct, res: null })),
  );

  const doiPromises = doiBatch.map((doi) =>
    cachedGetJson<{
      message?: {
        DOI?: string;
        title?: string[];
        "container-title"?: string[];
        published?: { "date-parts"?: number[][] };
        author?: Array<{ family?: string; given?: string }>;
        abstract?: string;
        "update-to"?: Array<{ type?: string }>;
      };
    }>(
      db,
      "audit.crossref",
      `https://api.crossref.org/works/${doi.split("/").map(encodeURIComponent).join("/")}`,
      undefined,
      86400,
      "audit_crossref",
    )
      .then((res) => ({ doi, res }))
      .catch(() => ({ doi, res: null })),
  );

  const [pmidRes, openAlexRes, nctResults, doiResults] = await Promise.all([
    pmidPromise,
    openAlexPromise,
    Promise.all(nctPromises),
    Promise.all(doiPromises),
  ]);

  const openAlexMap = new Map<
    string,
    { title?: string; publication_year?: number; is_retracted?: boolean; cited_by_count?: number }
  >();
  if (openAlexRes?.trace.status === "ok") traces.push(openAlexRes.trace);
  for (const row of openAlexRes?.data?.results ?? []) {
    const clean = String(row.doi ?? "")
      .toLowerCase()
      .replace(/^https?:\/\/doi\.org\//, "");
    if (clean) openAlexMap.set(clean, row);
  }

  let pubmedAbstracts = new Map<string, string>();
  if (pmidRes) {
    traces.push(pmidRes.trace);
    const resMap = pmidRes.data?.result ?? {};
    const validPmids = pmids.filter((id) => Boolean(resMap[id]?.title));
    if (validPmids.length > 0 && pmidRes.trace.status !== "error") {
      const efetchRes = await cachedGetText(
        db,
        "audit.pubmed_efetch",
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
        {
          db: "pubmed",
          id: validPmids.join(","),
          retmode: "xml",
          tool: "medisense-ai",
          email,
          api_key: apiKey,
        },
        86400,
        "audit_pubmed_efetch",
        true,
        fetchOpts,
      ).catch(() => null);
      if (efetchRes?.trace.status === "ok") traces.push(efetchRes.trace);
      pubmedAbstracts = parsePubMedEfetchXml(efetchRes?.data);
    }

    for (const pmid of pmids) {
      const item = resMap[pmid];
      const url = `https://pubmed.ncbi.nlm.nih.gov/${pmid}/`;
      if (pmidRes.trace.status === "error") {
        recordMap.set(`PMID:${pmid}`, {
          entry: { id: `PMID:${pmid}`, kind: "PMID", status: "ERROR", detail: pmidRes.trace.detail, url },
          context: "",
          authors: [],
          year: null,
        });
      } else if (item && item.title) {
        const { evidenceLevel, isRetracted } = classifyPubMedEvidence(item.pubtype ?? []);
        const journal = String(item.fulljournalname ?? item.source ?? "PubMed");
        const year = String(item.pubdate ?? "").split(" ")[0] || null;
        const authors = (item.authors ?? [])
          .slice(0, 5)
          .map((a) => String(a.name ?? "").trim())
          .filter(Boolean);
        recordMap.set(`PMID:${pmid}`, {
          entry: {
            id: `PMID:${pmid}`,
            kind: "PMID",
            status: isRetracted ? "RETRACTED" : "VERIFIED",
            title: String(item.title).replace(/\.$/, ""),
            detail: year ? `${journal} (${year}) · ${evidenceLevel}` : `${journal} · ${evidenceLevel}`,
            url,
            authors: authors.slice(0, 3),
            year,
          },
          context: pubmedAbstracts.get(pmid) ?? "",
          authors,
          year,
        });
      } else {
        recordMap.set(`PMID:${pmid}`, {
          entry: {
            id: `PMID:${pmid}`,
            kind: "PMID",
            status: "NOT_FOUND",
            detail: "No PubMed record returned for this PMID.",
            url,
          },
          context: "",
          authors: [],
          year: null,
        });
      }
    }
  }

  for (const { nct, res } of nctResults) {
    const url = `https://clinicaltrials.gov/study/${nct}`;
    if (!res || res.trace.status === "error") {
      if (res?.trace) traces.push(res.trace);
      recordMap.set(`NCT:${nct}`, {
        entry: { id: nct, kind: "NCT", status: "ERROR", detail: res?.trace.detail, url },
        context: "",
        authors: [],
        year: null,
      });
      continue;
    }
    traces.push(res.trace);
    const ps = res.data?.protocolSection;
    const ident = ps?.identificationModule;
    if (!ident?.nctId) {
      recordMap.set(`NCT:${nct}`, {
        entry: {
          id: nct,
          kind: "NCT",
          status: "NOT_FOUND",
          detail: "No ClinicalTrials.gov study matched this NCT ID.",
          url,
        },
        context: "",
        authors: [],
        year: null,
      });
    } else {
      const conds = ps?.conditionsModule?.conditions ?? [];
      const intrs = (ps?.armsInterventionsModule?.interventions ?? [])
        .map((iv) => iv.name ?? "")
        .filter(Boolean);
      const summary = ps?.descriptionModule?.briefSummary ?? "";
      recordMap.set(`NCT:${nct}`, {
        entry: {
          id: nct,
          kind: "NCT",
          status: "VERIFIED",
          title: ident.briefTitle ?? ident.officialTitle ?? nct,
          detail: `Status: ${ps?.statusModule?.overallStatus ?? "Unknown"}`,
          url,
        },
        context: [...conds, ...intrs, summary].join(" "),
        authors: [],
        year: null,
      });
    }
  }

  for (const { doi, res } of doiResults) {
    const url = `https://doi.org/${doi}`;
    if (!res || res.trace.status === "error") {
      if (res?.trace) traces.push(res.trace);
      recordMap.set(`DOI:${doi}`, {
        entry: { id: doi, kind: "DOI", status: "ERROR", detail: res?.trace.detail, url },
        context: "",
        authors: [],
        year: null,
      });
      continue;
    }
    traces.push(res.trace);
    const msg = res.data?.message;
    if (!msg || (!msg.DOI && !(msg.title && msg.title.length > 0))) {
      recordMap.set(`DOI:${doi}`, {
        entry: {
          id: doi,
          kind: "DOI",
          status: "NOT_FOUND",
          detail: "No Crossref DOI metadata matched this identifier.",
          url,
        },
        context: "",
        authors: [],
        year: null,
      });
    } else {
      const title = msg.title?.[0] ?? doi;
      const journal = msg["container-title"]?.[0] ?? "Crossref";
      const year = msg.published?.["date-parts"]?.[0]?.[0];
      const yearStr = year ? String(year) : null;
      const authors = (msg.author ?? [])
        .slice(0, 5)
        .map((a) => (a.family ? (a.given ? `${a.family}, ${a.given}` : a.family) : ""))
        .filter(Boolean);
      const retracted = (msg["update-to"] ?? []).some((u) =>
        /retract|withdraw/i.test(String(u.type ?? "")),
      );
      const cleanAbstract = decodeHtmlEntities(String(msg.abstract ?? "").replace(/<[^>]+>/g, " "));
      recordMap.set(`DOI:${doi}`, {
        entry: {
          id: doi,
          kind: "DOI",
          status: retracted ? "RETRACTED" : "VERIFIED",
          title,
          detail: yearStr ? `${journal} (${yearStr})` : journal,
          url,
          authors: authors.slice(0, 3),
          year: yearStr,
        },
        context: cleanAbstract,
        authors,
        year: yearStr,
      });
    }
  }

  // Fallback for DOIs beyond individual Crossref cap resolved via OpenAlex batch
  for (const doi of dois.slice(doiBatch.length)) {
    const oa = openAlexMap.get(doi.toLowerCase());
    const url = `https://doi.org/${doi}`;
    if (oa?.title) {
      recordMap.set(`DOI:${doi}`, {
        entry: {
          id: doi,
          kind: "DOI",
          status: oa.is_retracted ? "RETRACTED" : "VERIFIED",
          title: oa.title,
          detail: oa.publication_year ? `OpenAlex (${oa.publication_year})` : "OpenAlex",
          url,
          year: oa.publication_year ? String(oa.publication_year) : null,
          citation_count: typeof oa.cited_by_count === "number" ? oa.cited_by_count : null,
        },
        context: "",
        authors: [],
        year: oa.publication_year ? String(oa.publication_year) : null,
      });
    }
  }

  const ordered: CitationAuditEntry[] = targets.map((t) => {
    const rec = recordMap.get(`${t.kind}:${t.id}`);
    if (!rec) {
      return {
        id: t.kind === "PMID" ? `PMID:${t.id}` : t.id,
        kind: t.kind,
        status: "NOT_FOUND" as const,
      };
    }
    const entry: CitationAuditEntry = { ...rec.entry };
    if (t.contextExcerpt) entry.claim_excerpt = t.contextExcerpt;
    if (t.kind === "DOI") {
      const oa = openAlexMap.get(t.id.toLowerCase());
      if (oa) {
        if (typeof oa.cited_by_count === "number") entry.citation_count = oa.cited_by_count;
        if (oa.is_retracted && entry.status === "VERIFIED") {
          entry.status = "RETRACTED";
          entry.detail = `${entry.detail ?? "Crossref"} · Flagged retracted in OpenAlex`;
        }
      }
    }
    if (entry.status === "VERIFIED") {
      const mismatch = evaluateCitationAlignment(t, {
        title: entry.title,
        authors: rec.authors,
        year: rec.year,
        context: rec.context,
      });
      if (mismatch) {
        entry.status = "MISMATCH_SUSPECTED";
        entry.mismatch_reason = mismatch;
      }
    }
    return entry;
  });

  const verifiedCount = ordered.filter((e) => e.status === "VERIFIED").length;
  const retractedCount = ordered.filter((e) => e.status === "RETRACTED").length;
  const mismatchCount = ordered.filter((e) => e.status === "MISMATCH_SUSPECTED").length;
  const notFoundCount = ordered.filter((e) => e.status === "NOT_FOUND").length;
  return {
    result: {
      total_found: ordered.length,
      verified_count: verifiedCount,
      retracted_count: retractedCount,
      mismatch_count: mismatchCount,
      not_found_count: notFoundCount,
      has_disclaimer: disclaimerOk,
      passed:
        notFoundCount === 0 &&
        retractedCount === 0 &&
        mismatchCount === 0 &&
        verifiedCount > 0 &&
        disclaimerOk,
      entries: ordered,
    },
    traces,
  };
}
