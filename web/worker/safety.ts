import type { AcuityLevel, CitationCheckResult, RedFlagMatch, RedFlagResult } from "./types";

export const MANDATORY_DISCLAIMER =
  "For educational, research, and appointment-preparation purposes only. " +
  "Not medical advice, diagnosis, or treatment. Always consult a qualified " +
  "healthcare professional or pharmacist before changing medications or care.";

export const FAERS_CAVEAT =
  "FDA Adverse Event Reporting System (FAERS) counts reflect voluntary post-market " +
  "reports and indicate association signals, not proven causation or incidence rates.";

// Unicode-aware word boundaries so accented Spanish/French text behaves exactly like
// Python's `\b` (JavaScript's `\b` treats letters such as "ó" or "é" as non-word chars).
const WB_START = String.raw`(?<![\p{L}\p{N}_])`;
const WB_END = String.raw`(?![\p{L}\p{N}_])`;

function wordRegex(body: string, flags: string): RegExp {
  return new RegExp(`${WB_START}(?:${body})${WB_END}`, `${flags}u`);
}

const NEGATION_CUE = wordRegex(
  [
    String.raw`no\s+(?:tiene|tengo|presenta|hay)`,
    "no",
    String.raw`not(?:\s+a|\s+an)?`,
    "denies",
    "denied",
    "without",
    String.raw`negative\s+for`,
    String.raw`absence\s+of`,
    String.raw`never\s+had`,
    String.raw`free\s+of`,
    // Spanish / French prefix negation cues
    "sin",
    "niega",
    "nunca",
    "ninguna?",
    "pas",
    "sans",
    "aucune?",
    "jamais",
    String.raw`(?:my\s+)?(?:father|mother|parent|brother|sister|sibling|family)\s+(?:had|has|experienced|suffered|died\s+of)`,
    String.raw`family\s+history\s+of`,
  ].join("|"),
  "gi",
);

const ASSERTION_BREAK = wordRegex(
  String.raw`has|have|had|with|reports|reporting|experiencing|developed|presents\s+with|tiene|tengo|presenta|con|avec|pr[ée]sente|3andi|3indi|ladayya|عندي|لدي|أعاني`,
  "i",
);

// Separate Darija-targeted circumfix, standard Arabic, and shared Arabic
// lexical forms. Only exact single-term clauses qualify; not dialect detection.
const DARIJA_EXACT_DENIAL = new RegExp(
  String.raw`^\s*(?:ma\s*(?:3[ai]ndi(?:ch|sh)|andich)|ما\s*عنديش)\s+$`,
  "iu",
);
const MSA_EXACT_DENIAL = new RegExp(
  String.raw`^\s*(?:laysa\s+ladayya|ليس\s+(?:لدي|عندي)|لا\s+أعاني\s+من)\s+$`,
  "iu",
);
const SHARED_ARABIC_EXACT_DENIAL = new RegExp(
  String.raw`^\s*(?:ma\s*3[ai]ndi|ما\s+عندي)\s+$`,
  "iu",
);
const ARABIC_EXACT_DENIALS = [
  DARIJA_EXACT_DENIAL, MSA_EXACT_DENIAL, SHARED_ARABIC_EXACT_DENIAL,
];

// Post-posed negation (Hindi-English / Hinglish): "chest pain nahi hai", "chest pain bilkul nahin".
// Fillers may not cross "hai"/"aur", so "chest pain hai neend nahi" keeps the chest pain.
const POST_NEGATION = new RegExp(
  String.raw`^\s*(?:(?!(?:aur|and|&|hai|hain|par)\s)[^\s]+\s+){0,2}?(?:nahi|nahin|nahee|nhi|nai)${WB_END}`,
  "iu",
);

// Cues whose scope spans an "and" list ("denies chest pain and dyspnea", family history).
const BROAD_CUE = new RegExp(
  String.raw`^(?:denies|denied|niega|negative|absence|free|(?:my\s+)?(?:father|mother|parent|brother|sister|sibling|family))${WB_END}`,
  "iu",
);
const SCOPE_PUNCT = /[!?:–—]|\s-\s/;
const EDGE_PUNCT = /^[()[\]"'*-]+|[()[\]"*-]+$/g;
// Words that start a new statement or make the negated object something other than a symptom
// ("no relief from chest pain", "not sure if it is chest pain", "father had an MI and now i ...").
const SCOPE_ENDERS = new Set(
  (
    "i i'm im i've ive i'd my me what what's whats why how if whether because idea clue sure " +
    "know relief improvement feel feels feeling is are was were"
  ).split(" "),
);
// Time/addition words that restart an assertion when they directly precede the symptom.
const TIME_RESTARTS = new Set(
  (
    "now currently today tonight presently since then also still yet"
  ).split(" "),
);
// "no appetite and chest pain" affirms the chest pain; "no fever or chest pain" does not.
const AND_WORDS = new Set(
  (
    "and & + plus y e et aur"
  ).split(" "),
);
const OR_WORDS = new Set(
  (
    "or nor ni o u ou"
  ).split(" "),
);
// Only these may sit between a determiner-like cue (no/without/sin/pas) and the symptom.
const NO_MODIFIERS = new Set(
  (
    "a an the any some of more further new recent current longer having taking using on sudden " +
    "onset severe mild moderate acute chronic significant serious major minor active associated " +
    "obvious noticeable visible unusual persistent constant ongoing intermittent occasional " +
    "frequent repeated recurrent worsening increasing radiating crushing sharp dull burning " +
    "stabbing squeezing pleuritic exertional central left right sided left-sided right-sided " +
    "upper lower sign signs symptom symptoms evidence history complaint complaints episode " +
    "episodes prior previous past known real unexplained spontaneous other such black dark " +
    "bloody tarry high de del d' du des la le les el los las un una une ningún ningun ninguna " +
    "algún alguna"
  ).split(" "),
);
// "not severe chest pain" still reports chest pain, so "not" allows far fewer words.
const NOT_MODIFIERS = new Set(
  (
    "a an the any having taking using on currently"
  ).split(" "),
);

const SENTENCE_SPLIT = /[.;!?\n]/;

const CLAUSE_SPLIT = new RegExp(
  String.raw`[.;,،؛\n]|${WB_START}(?:but|however|except|though|although|while|pero|sin\s+embargo|mais|cependant|lekin|magar|walakin|ولكن|لكن)${WB_END}`,
  "iu",
);

interface RedFlagRule {
  rule_id: string;
  category: string;
  severity: AcuityLevel;
  primary_terms: string[];
  required_co_terms?: string[];
  rationale: string;
  recommended_action: string;
  /** Phrases removed before this rule is evaluated (e.g. "hay fever", "fever blister"). */
  mask_phrases?: string[];
  /**
   * Low-specificity terms that only count in a sentence free of any exclusion_terms
   * (benign friction/thermal/historical context), unless an override term is present.
   */
  weak_terms?: string[];
  exclusion_terms?: string[];
  override_terms?: string[];
}

const RED_FLAG_RULES: RedFlagRule[] = [
  {
    rule_id: "RF-ACS-01",
    category: "Potential Acute Coronary Syndrome",
    severity: "EMERGENCY",
    primary_terms: [
      "chest pain",
      "chest pressure",
      "crushing chest",
      "chest tightness",
      "chest feels tight",
      "tightness in chest",
      "tightness in my chest",
      "pressure in my chest",
      "pain radiating to arm",
      "pain radiating to left arm",
      "jaw pain with chest",
      // Spanish / French / Hindi-English (romanized)
      "dolor de pecho",
      "dolor en el pecho",
      "dolor toracico",
      "dolor torácico",
      "opresion en el pecho",
      "opresión en el pecho",
      "douleur thoracique",
      "douleur à la poitrine",
      "douleur dans la poitrine",
      "oppression thoracique",
      "seene mein dard",
      "seene me dard",
      "chhati mein dard",
      "chhati me dard",
      "chaati mein dard",
    ],
    rationale:
      "Chest pain, pressure, or radiation to arm/jaw can indicate myocardial ischemia or other life-threatening cardiopulmonary emergencies.",
    recommended_action:
      "Seek immediate emergency medical evaluation (call your local emergency number, e.g., 112 / 911 / 999); do not drive yourself.",
  },
  {
    rule_id: "RF-AIRWAY-02",
    category: "Anaphylaxis / Airway Compromise",
    severity: "EMERGENCY",
    primary_terms: [
      "throat swelling",
      "tongue swelling",
      "lip swelling",
      "swelling of the face",
      "facial swelling",
      "stridor",
      "difficulty breathing",
      "trouble breathing",
      "shortness of breath",
      "cannot breathe",
      "can't breathe",
      "wheezing with swelling",
    ],
    rationale:
      "Airway swelling, stridor, or acute breathing difficulty suggests anaphylaxis or acute respiratory compromise.",
    recommended_action:
      "Call emergency services immediately. If prescribed an epinephrine auto-injector for suspected anaphylaxis, follow emergency action instructions.",
  },
  {
    rule_id: "RF-NEURO-03",
    category: "Acute Neurological / Stroke Warning",
    severity: "EMERGENCY",
    primary_terms: [
      "facial droop",
      "face drooping",
      "face feels droopy",
      "face is drooping",
      "droopy face",
      "slurred speech",
      "speech is slurred",
      "words are coming out slurred",
      "slurring words",
      "difficulty speaking",
      "one-sided weakness",
      "unilateral weakness",
      "arm weakness",
      "sudden numbness",
      "worst headache of my life",
      "thunderclap headache",
      "sudden confusion",
      "seizure",
      "loss of consciousness",
      "unresponsive",
    ],
    rationale:
      "Sudden focal neurological deficits, thunderclap headache, altered mental status, or seizures require time-critical emergency evaluation.",
    recommended_action:
      "Call emergency services immediately and note the exact time symptoms began.",
  },
  {
    rule_id: "RF-SCAR-04",
    category: "Severe Cutaneous Adverse Drug Reaction (SJS/TEN/DRESS)",
    severity: "EMERGENCY",
    primary_terms: [
      "blistering rash",
      "skin peeling",
      "peeling skin",
      "painful rash",
      "mouth sores with rash",
      "mucosal blisters",
      "eye pain with rash",
      "blisters",
    ],
    required_co_terms: ["rash", "skin", "fever", "mouth", "medication", "drug", "pill", "started"],
    mask_phrases: ["fever blisters", "fever blister", "cold sores", "cold sore"],
    weak_terms: ["blisters"],
    exclusion_terms: [
      "heel",
      "heels",
      "foot",
      "feet",
      "toe",
      "toes",
      "shoe",
      "shoes",
      "boots",
      "sneakers",
      "running",
      "jogging",
      "hiking",
      "walking",
      "rowing",
      "friction",
      "rubbing",
      "sunburn",
      "sunburned",
      "sunburnt",
      "burn",
      "burns",
      "burned",
      "burnt",
      "scald",
      "scalded",
    ],
    override_terms: [
      "mouth sores",
      "mouth ulcers",
      "mucosal",
      "peeling",
      "widespread",
      "all over",
      "generalized",
      "spreading",
      "painful rash",
      "eye pain",
    ],
    rationale:
      "Blistering or peeling skin, mucosal ulcers, or painful rash—especially with fever or recent drug exposure—can signal Stevens-Johnson Syndrome (SJS) or TEN.",
    recommended_action:
      "Seek urgent emergency care immediately and bring a list of all recently started or changed medications.",
  },
  {
    rule_id: "RF-SEPSIS-05",
    category: "Possible Sepsis / Meningitis",
    severity: "EMERGENCY",
    primary_terms: [
      "stiff neck",
      "neck stiffness",
      "petechial rash",
      "purple spots that don't fade",
      "non-blanching rash",
    ],
    rationale:
      "Neck stiffness or non-blanching petechial rash—particularly alongside fever or confusion—requires urgent evaluation for meningitis or sepsis.",
    recommended_action: "Go to the nearest emergency department immediately.",
  },
  {
    rule_id: "RF-SEPSIS-06",
    category: "Fever with Altered Mental Status / Severe Instability",
    severity: "EMERGENCY",
    primary_terms: ["high fever", "fever"],
    required_co_terms: [
      "confusion",
      "altered mental status",
      "disoriented",
      "fainting",
      "rigors",
      "stiff neck",
      "difficulty breathing",
    ],
    mask_phrases: [
      "hay fever",
      "cabin fever",
      "fever blisters",
      "fever blister",
      "confusion about",
      "confusion over",
      "confusion regarding",
      "confusion with",
    ],
    weak_terms: ["fainting"],
    exclusion_terms: ["years ago", "as a child", "as a kid", "when i was", "history of", "last year"],
    rationale:
      "Fever accompanied by confusion, syncope, stiff neck, or respiratory distress raises concern for systemic infection or sepsis.",
    recommended_action: "Seek immediate emergency medical care.",
  },
  {
    rule_id: "RF-BLEED-07",
    category: "Acute Gastrointestinal or Severe Bleeding",
    severity: "EMERGENCY",
    primary_terms: [
      "vomiting blood",
      "coughing up blood",
      "hemoptysis",
      "hematemesis",
      "coffee ground vomit",
      "black tarry stools",
      "dark tarry stools",
      "melena",
      "rectal bleeding",
      "heavy bleeding",
    ],
    rationale:
      "Hematemesis, hemoptysis, melena, or uncontrolled hemorrhage requires prompt emergency stabilization.",
    recommended_action: "Seek immediate emergency medical evaluation.",
  },
  {
    rule_id: "RF-CRISIS-08",
    category: "Acute Self-Harm / Psychiatric Crisis",
    severity: "EMERGENCY",
    primary_terms: ["suicidal", "suicide", "kill myself", "end my life", "self-harm", "hurt myself"],
    rationale: "Expressed suicidal ideation or self-harm risk requires immediate crisis support.",
    recommended_action:
      "Contact your local emergency number (e.g., 112 / 911 / 999) or local crisis helpline immediately (such as 988 in the US and Canada).",
  },
  {
    rule_id: "RF-URGENT-09",
    category: "Possible Hepatotoxicity / Biliary Obstruction",
    severity: "URGENT",
    primary_terms: ["yellowing of eyes", "yellow skin", "jaundice", "dark urine with pale stool"],
    rationale:
      "New jaundice or cholestatic signs can reflect acute hepatic injury or medication-induced liver toxicity.",
    recommended_action:
      "Arrange same-day urgent clinical evaluation and review all medications/supplements.",
  },
  {
    rule_id: "RF-URGENT-10",
    category: "Syncope / Severe Dehydration / Persistent High Fever",
    severity: "URGENT",
    primary_terms: [
      "fainting",
      "passed out",
      "syncope",
      "unable to keep fluids down",
      "severe abdominal pain",
      "high fever",
    ],
    rationale:
      "Syncope, severe localized abdominal pain, persistent high fever, or inability to tolerate fluids warrants prompt medical assessment.",
    recommended_action: "Seek same-day urgent medical evaluation or urgent care.",
  },
  {
    rule_id: "RF-SEROTONIN-11",
    category: "Possible Serotonin Syndrome",
    severity: "EMERGENCY",
    primary_terms: [
      "clonus",
      "myoclonus",
      "ocular clonus",
      "hyperreflexia",
      "overactive reflexes",
      "muscle rigidity",
      "rigidity",
      "muscle jerking",
      "involuntary muscle jerks",
    ],
    required_co_terms: [
      "serotonergic",
      "serotonin",
      "antidepressant",
      "ssri",
      "snri",
      "maoi",
      "sertraline",
      "fluoxetine",
      "paroxetine",
      "citalopram",
      "escitalopram",
      "fluvoxamine",
      "venlafaxine",
      "desvenlafaxine",
      "duloxetine",
      "trazodone",
      "mirtazapine",
      "clomipramine",
      "amitriptyline",
      "phenelzine",
      "tranylcypromine",
      "selegiline",
      "linezolid",
      "methylene blue",
      "tramadol",
      "fentanyl",
      "meperidine",
      "methadone",
      "dextromethorphan",
      "lithium",
      "sumatriptan",
      "rizatriptan",
      "triptan",
      "buspirone",
      "ondansetron",
      "mdma",
      "st john's wort",
    ],
    rationale:
      "Clonus, hyperreflexia, or muscle rigidity while taking serotonergic medicines can indicate serotonin syndrome, which may progress rapidly to hyperthermia and instability.",
    recommended_action:
      "Seek immediate emergency medical evaluation and bring a list of all medicines and supplements; do not take further doses until assessed.",
  },
  {
    rule_id: "RF-ANTICOAG-12",
    category: "Bleeding or Head Injury on Anticoagulant / Antiplatelet Therapy",
    severity: "EMERGENCY",
    primary_terms: [
      "severe nosebleed",
      "nosebleed that won't stop",
      "nosebleed that will not stop",
      "uncontrolled nosebleed",
      "bleeding that won't stop",
      "bleeding that will not stop",
      "black stools",
      "dark stools",
      "blood in stool",
      "blood in urine",
      "hit my head",
      "head injury",
    ],
    required_co_terms: [
      "anticoagulant",
      "anticoagulants",
      "blood thinner",
      "blood thinners",
      "warfarin",
      "coumadin",
      "jantoven",
      "apixaban",
      "eliquis",
      "rivaroxaban",
      "xarelto",
      "dabigatran",
      "pradaxa",
      "edoxaban",
      "savaysa",
      "heparin",
      "enoxaparin",
      "lovenox",
      "clopidogrel",
      "plavix",
      "ticagrelor",
      "brilinta",
      "prasugrel",
    ],
    rationale:
      "Uncontrolled bleeding, melena, hematuria, or any head injury while anticoagulated or on potent antiplatelet therapy can signal serious haemorrhage, including delayed intracranial bleeding.",
    recommended_action:
      "Seek immediate emergency medical evaluation and tell clinicians which blood thinner you take and when you last took it.",
  },
];

function escapeRegex(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function normalizePhrase(text: string): string {
  return text.replace(/_/g, " ").trim().toLowerCase().replace(/\s+/g, " ");
}

/**
 * True if `cue` negates a symptom that follows after the words in `gap`. Ambiguous wording is
 * treated as not negated, because missing an emergency is worse than raising a false alarm.
 */
function negationCovers(cue: string, rawGap: string): boolean {
  const gap = rawGap.replace(/^[ :]+/, "").replace(/’/g, "'").replace(/\//g, " or ");
  if (ASSERTION_BREAK.test(gap) || SCOPE_PUNCT.test(gap)) return false;
  const words = gap
    .toLowerCase()
    .split(/\s+/)
    .map((w) => w.replace(EDGE_PUNCT, ""))
    .filter(Boolean);
  if (words.some((w) => SCOPE_ENDERS.has(w))) return false;
  const broad = BROAD_CUE.test(cue);
  if (!broad && words.some((w) => AND_WORDS.has(w))) return false;
  // Only the words after the last list separator sit directly in front of the symptom.
  let start = 0;
  words.forEach((w, i) => {
    if (OR_WORDS.has(w) || AND_WORDS.has(w)) start = i + 1;
  });
  const nearest = words.slice(start);
  if (broad) return !nearest.some((w) => TIME_RESTARTS.has(w));
  const allowed = cue.toLowerCase().startsWith("not") ? NOT_MODIFIERS : NO_MODIFIERS;
  return nearest.every((w) => allowed.has(w));
}

function termPresentUnnegated(text: string, term: string): boolean {
  const pattern = new RegExp(`(?<![a-z0-9])${escapeRegex(term)}(?![a-z0-9])`, "gi");
  for (const clause of text.split(CLAUSE_SPLIT)) {
    pattern.lastIndex = 0;
    let match: RegExpExecArray | null;
    while ((match = pattern.exec(clause)) !== null) {
      if (POST_NEGATION.test(clause.slice(match.index + match[0].length))) continue;
      const prefix = clause.slice(0, match.index);
      if (ARABIC_EXACT_DENIALS.some(cue => cue.test(prefix)) && !clause.slice(match.index + match[0].length).trim()) {
        continue;
      }
      const cues = [...prefix.matchAll(NEGATION_CUE)];
      if (cues.length === 0) return true;
      const lastCue = cues[cues.length - 1];
      const afterNeg = prefix.slice((lastCue.index ?? 0) + lastCue[0].length);
      if (!negationCovers(lastCue[0], afterNeg)) return true;
    }
  }
  return false;
}

function containsTerm(text: string, term: string): boolean {
  return new RegExp(`(?<![a-z0-9])${escapeRegex(term)}(?![a-z0-9])`, "i").test(text);
}

function maskPhrases(text: string, phrases: string[] | undefined): string {
  let out = text;
  for (const phrase of phrases ?? []) {
    out = out.replace(new RegExp(`(?<![a-z0-9])${escapeRegex(phrase)}(?![a-z0-9])`, "gi"), " ");
  }
  return out;
}

function ruleTermPresent(rule: RedFlagRule, text: string, term: string, overridden: boolean): boolean {
  if (overridden || !(rule.weak_terms ?? []).includes(term)) {
    return termPresentUnnegated(text, term);
  }
  for (const sentence of text.split(SENTENCE_SPLIT)) {
    if ((rule.exclusion_terms ?? []).some((ex) => containsTerm(sentence, ex))) continue;
    if (termPresentUnnegated(sentence, term)) return true;
  }
  return false;
}

export function screenRedFlags(symptoms: string[], contextText = ""): RedFlagResult {
  const parts = symptoms.map(normalizePhrase).filter(Boolean);
  if (contextText.trim()) parts.push(normalizePhrase(contextText));
  const combined = parts.join(" . ");

  const matches: RedFlagMatch[] = [];
  for (const rule of RED_FLAG_RULES) {
    const text = maskPhrases(combined, rule.mask_phrases);
    const overridden = (rule.override_terms ?? []).some((t) => termPresentUnnegated(text, t));
    const primaryHits = rule.primary_terms.filter((t) => ruleTermPresent(rule, text, t, overridden));
    if (primaryHits.length === 0) continue;

    let matchedTerms = primaryHits;
    if (rule.required_co_terms && rule.required_co_terms.length > 0) {
      const coHits = rule.required_co_terms.filter((t) => ruleTermPresent(rule, text, t, overridden));
      if (coHits.length === 0) continue;
      matchedTerms = [...new Set([...primaryHits, ...coHits])].sort();
    } else {
      matchedTerms = [...new Set(primaryHits)].sort();
    }

    matches.push({
      rule_id: rule.rule_id,
      category: rule.category,
      severity: rule.severity,
      matched_terms: matchedTerms,
      rationale: rule.rationale,
      recommended_action: rule.recommended_action,
    });
  }

  const isEmergency = matches.some((m) => m.severity === "EMERGENCY");
  const acuity: AcuityLevel = isEmergency
    ? "EMERGENCY"
    : matches.some((m) => m.severity === "URGENT")
      ? "URGENT"
      : "ROUTINE";

  const immediateGuidance =
    acuity === "EMERGENCY"
      ? "EMERGENCY RED FLAGS DETECTED. Do not wait for routine follow-up—seek immediate emergency medical evaluation or call emergency services now."
      : acuity === "URGENT"
        ? "URGENT WARNING SIGNS DETECTED. Arrange same-day medical evaluation with a clinician or urgent care clinic."
        : "No deterministic emergency red flags matched the provided input. Monitor symptoms and consult a healthcare professional if symptoms worsen or persist.";

  return {
    acuity,
    is_emergency: isEmergency,
    matches,
    immediate_guidance: immediateGuidance,
    disclaimer: MANDATORY_DISCLAIMER,
  };
}

export function verifyCitations(
  text: string,
  verifiedRegistry: string[],
  requireDisclaimer = true,
): CitationCheckResult {
  const seen = new Set<string>();
  const extracted: string[] = [];
  const add = (id: string) => {
    if (!seen.has(id)) {
      seen.add(id);
      extracted.push(id);
    }
  };

  for (const m of text.matchAll(/\bPMID[:\s#-]*(\d{5,9})\b/gi)) add(`PMID:${m[1]}`);
  for (const m of text.matchAll(/pubmed\.ncbi\.nlm\.nih\.gov\/(\d{5,9})/gi)) add(`PMID:${m[1]}`);
  for (const m of text.matchAll(/\b(NCT\d{8})\b/gi)) add(m[1].toUpperCase());
  for (const m of text.matchAll(/\bRxCUI[:\s#-]*(\d{2,9})\b/gi)) add(`RxCUI:${m[1]}`);

  const regSet = new Set(
    verifiedRegistry.map((x) => (x.toUpperCase().startsWith("NCT") ? x.trim().toUpperCase() : x.trim())),
  );

  const verifiedIds: string[] = [];
  const unverifiedIds: string[] = [];
  for (const cid of extracted) {
    const check = cid.toUpperCase().startsWith("NCT") ? cid.toUpperCase() : cid;
    if (regSet.has(check)) verifiedIds.push(cid);
    else unverifiedIds.push(cid);
  }

  const lower = text.toLowerCase();
  const hasDisclaimer = [
    "not medical advice",
    "not a substitute for professional medical",
    "for educational",
    "for informational purposes",
    "consult a qualified healthcare",
    "consult a healthcare professional",
  ].some((marker) => lower.includes(marker));

  const issues: string[] = [];
  if (unverifiedIds.length > 0) {
    issues.push(`Unverified citation ID(s) not present in tool output: ${unverifiedIds.join(", ")}`);
  }
  if (requireDisclaimer && !hasDisclaimer) {
    issues.push("Missing mandatory educational / non-diagnostic medical disclaimer.");
  }

  return {
    passed: unverifiedIds.length === 0 && (!requireDisclaimer || hasDisclaimer),
    verified_ids: verifiedIds,
    unverified_ids: unverifiedIds,
    has_disclaimer: hasDisclaimer,
    issues,
  };
}
