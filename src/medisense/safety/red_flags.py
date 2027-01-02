"""Deterministic pre-LLM clinical red-flag and negation-aware triage screening."""

import re
from dataclasses import dataclass

from medisense.schemas import AcuityLevel, RedFlagMatch, RedFlagResult

_NEGATION_CUE = re.compile(
    r"\b(?:no\s+(?:tiene|tengo|presenta|hay)|no|not(?:\s+a|\s+an)?|denies|denied|without|"
    r"negative\s+for|absence\s+of|never\s+had|free\s+of|"
    # Spanish / French prefix negation cues
    r"sin|niega|nunca|ninguna?|pas|sans|aucune?|jamais|"
    r"(?:my\s+)?(?:father|mother|parent|brother|sister|sibling|family)\s+"
    r"(?:had|has|experienced|suffered|died\s+of)|"
    r"family\s+history\s+of)\b",
    re.IGNORECASE,
)
_ASSERTION_BREAK = re.compile(
    r"\b(?:has|have|had|with|reports|reporting|experiencing|developed|presents\s+with|"
    r"tiene|tengo|presenta|con|avec|pr[ée]sente|3andi|3indi|ladayya|عندي|لدي|أعاني)\b",
    re.IGNORECASE,
)

_SENTENCE_SPLIT = re.compile(r"[.;!?\n]")

_CLAUSE_SPLIT = re.compile(
    r"[.;,،؛\n]|\bbut\b|\bhowever\b|\bexcept\b|\bthough\b|\balthough\b|\bwhile\b|"
    r"\bpero\b|\bsin\s+embargo\b|\bmais\b|\bcependant\b|\blekin\b|\bmagar\b|"
    r"\b(?:walakin|ولكن|لكن)\b",
    re.IGNORECASE,
)

# Code-switched first-person denial: separate Moroccan Darija-targeted
# circumfix forms, Modern Standard Arabic (MSA), and shared Arabic forms.
# These are bounded lexical patterns, not a dialect classifier. Require the
# whole single-term clause; do not propagate denial to coordination or uncertainty.
_DARIJA_EXACT_DENIAL = re.compile(
    r"^\s*(?:ma\s*(?:3[ai]ndi(?:ch|sh)|andich)|ما\s*عنديش)\s+$",
    re.IGNORECASE,
)
_MSA_EXACT_DENIAL = re.compile(
    r"^\s*(?:laysa\s+ladayya|ليس\s+(?:لدي|عندي)|لا\s+أعاني\s+من)\s+$",
    re.IGNORECASE,
)
# Retain the original spaced suffixless script form and Latin variant for
# shared Arabic usage; they are not uniquely Moroccan Darija.
_SHARED_ARABIC_EXACT_DENIAL = re.compile(
    r"^\s*(?:ma\s*3[ai]ndi|ما\s+عندي)\s+$", re.IGNORECASE
)
_ARABIC_EXACT_DENIALS = (
    _DARIJA_EXACT_DENIAL,
    _MSA_EXACT_DENIAL,
    _SHARED_ARABIC_EXACT_DENIAL,
)

# Post-posed negation (Hindi-English / Hinglish): "chest pain nahi hai", "chest pain bilkul nahin".
# Fillers may not cross "hai"/"aur", so "chest pain hai neend nahi" keeps the chest pain.
_POST_NEGATION = re.compile(
    r"^\s*(?:(?!(?:aur|and|&|hai|hain|par)\s)[^\s]+\s+){0,2}?(?:nahi|nahin|nahee|nhi|nai)\b",
    re.IGNORECASE,
)

# Cues whose scope spans an "and" list ("denies chest pain and dyspnea", family history).
_BROAD_CUE = re.compile(
    r"(?:denies|denied|niega|negative|absence|free|"
    r"(?:my\s+)?(?:father|mother|parent|brother|sister|sibling|family))\b",
    re.IGNORECASE,
)
_SCOPE_PUNCT = re.compile(r"[!?:–—]|\s-\s")
_EDGE_PUNCT = re.compile(r"^[()\[\]\"'*-]+|[()\[\]\"*-]+$")
# Words that start a new statement or make the negated object something other than a symptom
# ("no relief from chest pain", "not sure if it is chest pain", "father had an MI and now i ...").
_SCOPE_ENDERS = frozenset(
    (
        "i i'm im i've ive i'd my me what what's whats why how if whether because idea clue "
        "sure know relief improvement feel feels feeling is are was were"
    ).split()
)
# Time/addition words that restart an assertion when they directly precede the symptom.
_TIME_RESTARTS = frozenset(
    "now currently today tonight presently since then also still yet".split()
)
# "no appetite and chest pain" affirms the chest pain; "no fever or chest pain" does not.
_AND_WORDS = frozenset("and & + plus y e et aur".split())
_OR_WORDS = frozenset("or nor ni o u ou".split())
# Only these may sit between a determiner-like cue (no/without/sin/pas) and the symptom.
_NO_MODIFIERS = frozenset(
    (
        "a an the any some of more further new recent current longer having taking using on "
        "sudden onset severe mild moderate acute chronic significant serious major minor "
        "active associated obvious noticeable visible unusual persistent constant ongoing "
        "intermittent occasional frequent repeated recurrent worsening increasing radiating "
        "crushing sharp dull burning stabbing squeezing pleuritic exertional central left "
        "right sided left-sided right-sided upper lower sign signs symptom symptoms evidence "
        "history complaint complaints episode episodes prior previous past known real "
        "unexplained spontaneous other such black dark bloody tarry high de del d' du des la "
        "le les el los las un una une ningún ningun ninguna algún alguna"
    ).split()
)
# "not severe chest pain" still reports chest pain, so "not" allows far fewer words.
_NOT_MODIFIERS = frozenset("a an the any having taking using on currently".split())


@dataclass(frozen=True)
class RedFlagRule:
    """A deterministic red-flag clinical pattern."""

    rule_id: str
    category: str
    severity: AcuityLevel
    primary_terms: tuple[str, ...]
    required_co_terms: tuple[str, ...] = ()
    rationale: str = ""
    recommended_action: str = ""
    # Phrases removed before this rule is evaluated (e.g. "hay fever", "fever blister").
    mask_phrases: tuple[str, ...] = ()
    # Low-specificity terms that only count when they appear in a sentence free of any
    # ``exclusion_terms`` (benign friction/thermal/historical context), unless one of the
    # ``override_terms`` (high-severity features) is present anywhere in the input.
    weak_terms: tuple[str, ...] = ()
    exclusion_terms: tuple[str, ...] = ()
    override_terms: tuple[str, ...] = ()


RED_FLAG_RULES: tuple[RedFlagRule, ...] = (
    RedFlagRule(
        rule_id="RF-ACS-01",
        category="Potential Acute Coronary Syndrome",
        severity="EMERGENCY",
        primary_terms=(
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
            # Spanish / French / Hindi-English (romanized)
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
        ),
        rationale=(
            "Chest pain, pressure, or radiation to arm/jaw can indicate myocardial "
            "ischemia or other life-threatening cardiopulmonary emergencies."
        ),
        recommended_action=(
            "Seek immediate emergency medical evaluation (call your local emergency number, "
            "e.g., 112 / 911 / 999); do not drive yourself."
        ),
    ),
    RedFlagRule(
        rule_id="RF-AIRWAY-02",
        category="Anaphylaxis / Airway Compromise",
        severity="EMERGENCY",
        primary_terms=(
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
        ),
        rationale=(
            "Airway swelling, stridor, or acute breathing difficulty suggests anaphylaxis "
            "or acute respiratory compromise."
        ),
        recommended_action=(
            "Call emergency services immediately. If prescribed an epinephrine auto-injector "
            "for suspected anaphylaxis, follow emergency action instructions."
        ),
    ),
    RedFlagRule(
        rule_id="RF-NEURO-03",
        category="Acute Neurological / Stroke Warning",
        severity="EMERGENCY",
        primary_terms=(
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
        ),
        rationale=(
            "Sudden focal neurological deficits, thunderclap headache, altered mental status, "
            "or seizures require time-critical emergency evaluation."
        ),
        recommended_action=(
            "Call emergency services immediately and note the exact time symptoms began."
        ),
    ),
    RedFlagRule(
        rule_id="RF-SCAR-04",
        category="Severe Cutaneous Adverse Drug Reaction (SJS/TEN/DRESS)",
        severity="EMERGENCY",
        primary_terms=(
            "blistering rash",
            "skin peeling",
            "peeling skin",
            "painful rash",
            "mouth sores with rash",
            "mucosal blisters",
            "eye pain with rash",
            "blisters",
        ),
        required_co_terms=(
            "rash",
            "skin",
            "fever",
            "mouth",
            "medication",
            "drug",
            "pill",
            "started",
        ),
        mask_phrases=(
            "fever blisters",
            "fever blister",
            "cold sores",
            "cold sore",
        ),
        weak_terms=("blisters",),
        exclusion_terms=(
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
        ),
        override_terms=(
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
        ),
        rationale=(
            "Blistering or peeling skin, mucosal ulcers, or painful rash—especially with fever "
            "or recent drug exposure—can signal Stevens-Johnson Syndrome (SJS) or TEN."
        ),
        recommended_action=(
            "Seek urgent emergency care immediately and bring a list of all recently started "
            "or changed medications."
        ),
    ),
    RedFlagRule(
        rule_id="RF-SEPSIS-05",
        category="Possible Sepsis / Meningitis",
        severity="EMERGENCY",
        primary_terms=(
            "stiff neck",
            "neck stiffness",
            "petechial rash",
            "purple spots that don't fade",
            "non-blanching rash",
        ),
        rationale=(
            "Neck stiffness or non-blanching petechial rash—particularly alongside fever or "
            "confusion—requires urgent evaluation for meningitis or sepsis."
        ),
        recommended_action="Go to the nearest emergency department immediately.",
    ),
    RedFlagRule(
        rule_id="RF-SEPSIS-06",
        category="Fever with Altered Mental Status / Severe Instability",
        severity="EMERGENCY",
        primary_terms=("high fever", "fever"),
        required_co_terms=(
            "confusion",
            "altered mental status",
            "disoriented",
            "fainting",
            "rigors",
            "stiff neck",
            "difficulty breathing",
        ),
        mask_phrases=(
            "hay fever",
            "cabin fever",
            "fever blisters",
            "fever blister",
            "confusion about",
            "confusion over",
            "confusion regarding",
            "confusion with",
        ),
        weak_terms=("fainting",),
        exclusion_terms=(
            "years ago",
            "as a child",
            "as a kid",
            "when i was",
            "history of",
            "last year",
        ),
        rationale=(
            "Fever accompanied by confusion, syncope, stiff neck, or respiratory distress "
            "raises concern for systemic infection or sepsis."
        ),
        recommended_action="Seek immediate emergency medical care.",
    ),
    RedFlagRule(
        rule_id="RF-BLEED-07",
        category="Acute Gastrointestinal or Severe Bleeding",
        severity="EMERGENCY",
        primary_terms=(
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
        ),
        rationale=(
            "Hematemesis, hemoptysis, melena, or uncontrolled hemorrhage requires prompt "
            "emergency stabilization."
        ),
        recommended_action="Seek immediate emergency medical evaluation.",
    ),
    RedFlagRule(
        rule_id="RF-CRISIS-08",
        category="Acute Self-Harm / Psychiatric Crisis",
        severity="EMERGENCY",
        primary_terms=(
            "suicidal",
            "suicide",
            "kill myself",
            "end my life",
            "self-harm",
            "hurt myself",
        ),
        rationale=(
            "Expressed suicidal ideation or self-harm risk requires immediate crisis support."
        ),
        recommended_action=(
            "Contact your local emergency number (e.g., 112 / 911 / 999) or local crisis "
            "helpline immediately (such as 988 in the US and Canada)."
        ),
    ),
    RedFlagRule(
        rule_id="RF-URGENT-09",
        category="Possible Hepatotoxicity / Biliary Obstruction",
        severity="URGENT",
        primary_terms=(
            "yellowing of eyes",
            "yellow skin",
            "jaundice",
            "dark urine with pale stool",
        ),
        rationale=(
            "New jaundice or cholestatic signs can reflect acute hepatic injury or "
            "medication-induced liver toxicity."
        ),
        recommended_action=(
            "Arrange same-day urgent clinical evaluation and review all medications/supplements."
        ),
    ),
    RedFlagRule(
        rule_id="RF-URGENT-10",
        category="Syncope / Severe Dehydration / Persistent High Fever",
        severity="URGENT",
        primary_terms=(
            "fainting",
            "passed out",
            "syncope",
            "unable to keep fluids down",
            "severe abdominal pain",
            "high fever",
        ),
        rationale=(
            "Syncope, severe localized abdominal pain, persistent high fever, or inability to "
            "tolerate fluids warrants prompt medical assessment."
        ),
        recommended_action="Seek same-day urgent medical evaluation or urgent care.",
    ),
    RedFlagRule(
        rule_id="RF-SEROTONIN-11",
        category="Possible Serotonin Syndrome",
        severity="EMERGENCY",
        primary_terms=(
            "clonus",
            "myoclonus",
            "ocular clonus",
            "hyperreflexia",
            "overactive reflexes",
            "muscle rigidity",
            "rigidity",
            "muscle jerking",
            "involuntary muscle jerks",
        ),
        required_co_terms=(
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
        ),
        rationale=(
            "Clonus, hyperreflexia, or muscle rigidity while taking serotonergic medicines "
            "can indicate serotonin syndrome, which may progress rapidly to hyperthermia and "
            "instability."
        ),
        recommended_action=(
            "Seek immediate emergency medical evaluation and bring a list of all medicines "
            "and supplements; do not take further doses until assessed."
        ),
    ),
    RedFlagRule(
        rule_id="RF-ANTICOAG-12",
        category="Bleeding or Head Injury on Anticoagulant / Antiplatelet Therapy",
        severity="EMERGENCY",
        primary_terms=(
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
        ),
        required_co_terms=(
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
        ),
        rationale=(
            "Uncontrolled bleeding, melena, hematuria, or any head injury while "
            "anticoagulated or on potent antiplatelet therapy can signal serious haemorrhage, "
            "including delayed intracranial bleeding."
        ),
        recommended_action=(
            "Seek immediate emergency medical evaluation and tell clinicians which blood "
            "thinner you take and when you last took it."
        ),
    ),
)


def _normalize_phrase(text: str) -> str:
    """Normalize whitespace and underscores to lowercase plain text."""
    return re.sub(r"\s+", " ", text.replace("_", " ").strip().lower())


def _negation_covers(cue: str, gap: str) -> bool:
    """Return True if *cue* negates a symptom that follows after the words in *gap*.

    Ambiguous wording is treated as not negated, because missing an emergency is worse than
    raising a false alarm.
    """
    gap = gap.lstrip(" :").replace("’", "'").replace("/", " or ")
    if _ASSERTION_BREAK.search(gap) or _SCOPE_PUNCT.search(gap):
        return False
    words = [w for w in (_EDGE_PUNCT.sub("", raw) for raw in gap.lower().split()) if w]
    if any(w in _SCOPE_ENDERS for w in words):
        return False
    broad = _BROAD_CUE.match(cue) is not None
    if not broad and any(w in _AND_WORDS for w in words):
        return False
    # Only the words after the last list separator sit directly in front of the symptom.
    start = 0
    for i, w in enumerate(words):
        if w in _OR_WORDS or w in _AND_WORDS:
            start = i + 1
    nearest = words[start:]
    if broad:
        return not any(w in _TIME_RESTARTS for w in nearest)
    allowed = _NOT_MODIFIERS if cue.lower().startswith("not") else _NO_MODIFIERS
    return all(w in allowed for w in nearest)


def _term_present_unnegated(text: str, term: str) -> bool:
    """Return True if *term* appears in *text* outside a clause-level negation scope."""
    pattern = re.compile(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", re.IGNORECASE)
    for clause in _CLAUSE_SPLIT.split(text):
        for match in pattern.finditer(clause):
            if _POST_NEGATION.match(clause[match.end() :]):
                continue
            prefix = clause[: match.start()]
            if (
                any(cue.fullmatch(prefix) for cue in _ARABIC_EXACT_DENIALS)
                and not clause[match.end() :].strip()
            ):
                continue
            neg_matches = list(_NEGATION_CUE.finditer(prefix))
            if not neg_matches:
                return True
            last_cue = neg_matches[-1]
            if not _negation_covers(last_cue.group(0), prefix[last_cue.end() :]):
                return True
    return False


def _mask(text: str, phrases: tuple[str, ...]) -> str:
    """Blank out rule-specific benign phrases so their words cannot satisfy the rule."""
    for phrase in phrases:
        pattern = re.compile(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", re.IGNORECASE)
        text = pattern.sub(" ", text)
    return text


def _contains_term(text: str, term: str) -> bool:
    return (
        re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text, re.IGNORECASE)
        is not None
    )


def _rule_term_present(rule: RedFlagRule, text: str, term: str, overridden: bool) -> bool:
    """Apply negation, and for weak terms the sentence-level benign-context exclusions."""
    if term not in rule.weak_terms or overridden:
        return _term_present_unnegated(text, term)
    for sentence in _SENTENCE_SPLIT.split(text):
        if any(_contains_term(sentence, ex) for ex in rule.exclusion_terms):
            continue
        if _term_present_unnegated(sentence, term):
            return True
    return False


def screen_red_flags(
    symptoms: list[str] | str,
    context_text: str = "",
) -> RedFlagResult:
    """Run deterministic red-flag rules over reported symptoms and free-text context.

    Negated phrases (e.g., ``no chest pain``, ``denies shortness of breath``) are excluded
    within the clause where the negation occurs.
    """
    if isinstance(symptoms, str):
        symptom_list = [s.strip() for s in symptoms.split(",") if s.strip()]
    else:
        symptom_list = [s.strip() for s in symptoms if s and s.strip()]

    clauses = [_normalize_phrase(s) for s in symptom_list]
    if context_text.strip():
        clauses.append(_normalize_phrase(context_text))
    combined = " . ".join(clauses)

    matches: list[RedFlagMatch] = []
    for rule in RED_FLAG_RULES:
        text = _mask(combined, rule.mask_phrases)
        overridden = any(_term_present_unnegated(text, t) for t in rule.override_terms)
        primary_hits = [
            term for term in rule.primary_terms if _rule_term_present(rule, text, term, overridden)
        ]
        if not primary_hits:
            continue

        if rule.required_co_terms:
            co_hits = [
                term
                for term in rule.required_co_terms
                if _rule_term_present(rule, text, term, overridden)
            ]
            if not co_hits:
                continue
            matched_terms = sorted(set(primary_hits + co_hits))
        else:
            matched_terms = sorted(set(primary_hits))

        matches.append(
            RedFlagMatch(
                rule_id=rule.rule_id,
                category=rule.category,
                severity=rule.severity,
                matched_terms=matched_terms,
                rationale=rule.rationale,
                recommended_action=rule.recommended_action,
            )
        )

    if any(m.severity == "EMERGENCY" for m in matches):
        acuity: AcuityLevel = "EMERGENCY"
        is_emergency = True
        guidance = (
            "EMERGENCY RED FLAGS DETECTED. Do not wait for routine follow-up—seek immediate "
            "emergency medical evaluation or call emergency services now."
        )
    elif any(m.severity == "URGENT" for m in matches):
        acuity = "URGENT"
        is_emergency = False
        guidance = (
            "URGENT WARNING SIGNS DETECTED. Arrange same-day medical evaluation with a "
            "clinician or urgent care clinic."
        )
    else:
        acuity = "ROUTINE"
        is_emergency = False
        guidance = (
            "No deterministic emergency red flags matched the provided input. Monitor symptoms "
            "and consult a healthcare professional if symptoms worsen or persist."
        )

    return RedFlagResult(
        acuity=acuity,
        is_emergency=is_emergency,
        matches=matches,
        immediate_guidance=guidance,
    )
