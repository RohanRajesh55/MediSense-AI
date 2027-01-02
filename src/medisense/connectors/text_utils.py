"""Small text helpers shared by connectors and the service orchestration layer."""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Iterable, Sequence
from typing import TypeVar

T = TypeVar("T")

_INGREDIENT_SPLIT = re.compile(r"\s*(?:,|/|;|\+)\s*")

# Minimum normalized edit-distance similarity for accepting an RxNorm approximateTerm
# candidate. RxNav scores are unnormalized (e.g. "banana bread" outscores a typo of
# "ibuprofen"), so we compare the candidate *name* against what the user typed instead.
MIN_APPROX_SIMILARITY = 0.75


def split_ingredients(name: str | None) -> list[str]:
    """Split a multi-ingredient name ("acetaminophen, hydrocodone") into unique parts."""
    if not name:
        return []
    parts = [p.strip() for p in _INGREDIENT_SPLIT.split(name) if p and p.strip()]
    return list(dict.fromkeys(parts))


def _levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def name_similarity(query: str, candidate: str) -> float:
    """Similarity in [0, 1] between a typed drug name and an RxNorm candidate name.

    The candidate is also compared on its first N tokens (N = tokens typed) so that
    "amoxicilin 500" can match "amoxicillin 500 MG Oral Capsule".
    """
    q = " ".join(query.lower().split())
    c = " ".join(candidate.lower().split())
    if not q or not c:
        return 0.0
    best = 0.0
    for target in (c, " ".join(c.split()[: len(q.split())])):
        longest = max(len(q), len(target))
        best = max(best, 1 - _levenshtein(q, target) / longest)
    return best


def pick_approximate_candidate(query: str, candidates: Iterable[dict]) -> str | None:
    """Return the rxcui of the first named candidate similar enough to *query*."""
    for cand in candidates:
        name = cand.get("name")
        rxcui = cand.get("rxcui")
        if name and rxcui and name_similarity(query, str(name)) >= MIN_APPROX_SIMILARITY:
            return str(rxcui)
    return None


def interleave_unique(
    groups: Sequence[Sequence[T]], key: Callable[[T], str], limit: int
) -> list[T]:
    """Round-robin merge so every query contributes, de-duplicated by *key*."""
    out: list[T] = []
    seen: set[str] = set()
    depth = max((len(g) for g in groups), default=0)
    for i in range(depth):
        for group in groups:
            if i < len(group):
                item = group[i]
                k = key(item)
                if k not in seen:
                    seen.add(k)
                    out.append(item)
                    if len(out) >= limit:
                        return out
    return out


# Label sections scanned for co-entered medication names (full text, before clipping).
LABEL_SECTIONS = ("drug_interactions", "contraindications")

_TAG_RE = re.compile(r"<[a-zA-Z/!?][^>]*>")
_WS_RE = re.compile(r"[\s\u00a0]+")


def clean_label_text(values: list[str] | str | None) -> str:
    """Join, strip HTML/entities and collapse whitespace in a raw OpenFDA label section."""
    if not values:
        return ""
    joined = values if isinstance(values, str) else " ".join(str(v) for v in values if v)
    return _WS_RE.sub(" ", html.unescape(_TAG_RE.sub(" ", joined))).strip()


# Curated lay-symptom <-> clinical MedDRA/SNOMED & US/UK spelling crosswalk.
SYMPTOM_SYNONYMS: dict[str, tuple[str, ...]] = {
    "shortness of breath": ("dyspnea", "dyspnoea", "breathlessness"),
    "difficulty breathing": ("dyspnea", "dyspnoea", "respiratory distress"),
    "heartburn": ("dyspepsia", "acid reflux", "gastroesophageal reflux"),
    "stomach pain": ("abdominal pain", "epigastric pain", "gastric pain"),
    "diarrhea": ("diarrhoea",),
    "diarrhoea": ("diarrhea",),
    "swelling": ("oedema", "edema", "angioedema"),
    "nosebleed": ("epistaxis",),
    "muscle pain": ("myalgia",),
    "muscle ache": ("myalgia",),
    "joint pain": ("arthralgia",),
    "itching": ("pruritus",),
    "rash": ("erythema", "urticaria", "maculopapular"),
    "hives": ("urticaria",),
    "dizziness": ("vertigo", "lightheadedness"),
    "vomiting": ("emesis",),
    "emesis": ("vomiting",),
    "dyspepsia": ("heartburn", "indigestion"),
    "epistaxis": ("nosebleed",),
    "myalgia": ("muscle pain",),
    "arthralgia": ("joint pain",),
    "pruritus": ("itching",),
    "urticaria": ("hives", "rash"),
    "syncope": ("fainting",),
    "dyspnea": ("shortness of breath", "difficulty breathing"),
    "dyspnoea": ("shortness of breath", "difficulty breathing"),
    "fatigue": ("asthenia", "malaise"),
    "hair loss": ("alopecia",),
    "high blood pressure": ("hypertension",),
    "low blood pressure": ("hypotension",),
    "fainting": ("syncope",),
    "bleeding": ("haemorrhage", "hemorrhage"),
    "constipation": ("obstipation",),
    "headache": ("cephalalgia",),
}


def symptom_synonym_candidates(clean_symptom: str) -> tuple[str, ...]:
    """Return clinical MedDRA/SNOMED synonym phrases for a normalized symptom."""
    return SYMPTOM_SYNONYMS.get(clean_symptom, ())


def classify_pubmed_evidence(pub_types: list[str]) -> tuple[str, bool]:
    """Map NCBI publication types to an evidence hierarchy tier and retraction flag."""
    lower = [str(p).strip().lower() for p in pub_types if p]
    retracted = any(
        "retracted publication" in p or "retraction of publication" in p for p in lower
    )
    if any("meta-analysis" in p or "systematic review" in p for p in lower):
        return "Meta-Analysis / Systematic Review", retracted
    if any("randomized controlled trial" in p for p in lower):
        return "Randomized Controlled Trial", retracted
    if any("clinical trial" in p for p in lower):
        return "Clinical Trial", retracted
    if any("observational study" in p or "cohort" in p or "multicenter study" in p for p in lower):
        return "Observational / Cohort Study", retracted
    if any("case reports" in p for p in lower):
        return "Case Report", retracted
    if any("review" in p for p in lower):
        return "Review", retracted
    return "Journal Article", retracted


_CLASS_TERM_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("nonsteroidal anti-inflammatory", ("nsaid", "nsaids", "nonsteroidal anti-inflammatory")),
    ("selective serotonin reuptake inhibitor", ("ssri", "ssris", "serotonergic")),
    ("serotonin reuptake inhibitor", ("serotonergic",)),
    ("serotonin and norepinephrine reuptake inhibitor", ("snri", "snris", "serotonergic")),
    ("monoamine oxidase inhibitor", ("maoi", "maois", "monoamine oxidase inhibitor")),
    ("vitamin k antagonist", ("anticoagulant", "anticoagulants", "vitamin k antagonist")),
    ("factor xa inhibitor", ("anticoagulant", "anticoagulants", "factor xa inhibitor")),
    ("direct thrombin inhibitor", ("anticoagulant", "anticoagulants")),
    ("platelet aggregation inhibitor", ("antiplatelet", "antiplatelets")),
    ("angiotensin converting enzyme inhibitor", ("ace inhibitor", "ace inhibitors")),
    ("angiotensin receptor blocker", ("arb", "arbs", "angiotensin receptor blocker")),
    ("beta-adrenergic blocker", ("beta blocker", "beta blockers", "beta-blocker")),
    ("hmg-coa reductase inhibitor", ("statin", "statins", "hmg-coa reductase inhibitor")),
    ("hmg coa reductase inhibitor", ("statin", "statins", "hmg-coa reductase inhibitor")),
    ("proton pump inhibitor", ("proton pump inhibitor", "proton pump inhibitors", "ppi")),
)

_CYP_CLASS_RE = re.compile(
    r"\b(?:cytochrome\s+p450\s+|cyp\s*)(1a2|2b6|2c8|2c9|2c19|2d6|3a4|3a5|3a)"
    r"\s+(inhibitor|inducer|substrate)s?\b",
    re.IGNORECASE,
)
_ATC_NAME_RE = re.compile(r"^[A-Z]\d{2}[A-Z]{0,2}\d*\s*\((.+)\)$")

# Curated CYP450 substrates, inhibitors, and inducers primarily drawn from FDA's
# "Examples of Drugs that Interact with CYP Enzymes and Transporter Systems"
# (https://www.fda.gov/drugs/drug-interactions-labeling/healthcare-professionals-fdas-examples-drugs-interact-cyp-enzymes-and-transporter-systems,  # noqa: E501
# content current as of 05/29/2026). Some entries come from individual FDA
# prescribing-information labels and NLM RxClass FDASPL rather than a single table.
# FDA describes its table as a guide and not a comprehensive list.
_CYP_ROLE_DRUGS: dict[tuple[str, str], frozenset[str]] = {
    ("CYP1A2", "substrate"): frozenset(
        {"theophylline", "tizanidine", "clozapine", "duloxetine", "caffeine"}
    ),
    ("CYP1A2", "inhibitor"): frozenset({"fluvoxamine", "ciprofloxacin"}),
    ("CYP1A2", "inducer"): frozenset({"rifampin", "phenytoin", "carbamazepine"}),
    ("CYP2C8", "substrate"): frozenset({"repaglinide", "pioglitazone"}),
    ("CYP2C8", "inhibitor"): frozenset({"gemfibrozil", "clopidogrel"}),
    ("CYP2C9", "substrate"): frozenset({"warfarin", "phenytoin", "celecoxib", "glipizide"}),
    ("CYP2C9", "inhibitor"): frozenset(
        {"fluconazole", "amiodarone", "miconazole", "voriconazole", "sulfamethoxazole"}
    ),
    ("CYP2C9", "inducer"): frozenset({"rifampin", "carbamazepine", "phenobarbital", "phenytoin"}),
    ("CYP2C19", "substrate"): frozenset(
        {"clopidogrel", "omeprazole", "lansoprazole", "voriconazole", "citalopram", "escitalopram"}
    ),
    ("CYP2C19", "inhibitor"): frozenset(
        {"fluvoxamine", "fluconazole", "omeprazole", "esomeprazole", "fluoxetine", "voriconazole"}
    ),
    ("CYP2C19", "inducer"): frozenset(
        {"rifampin", "carbamazepine", "st john's wort", "phenytoin"}
    ),
    ("CYP2D6", "substrate"): frozenset(
        {
            "tramadol",
            "codeine",
            "dextromethorphan",
            "metoprolol",
            "atomoxetine",
            "desipramine",
            "nortriptyline",
            "tamoxifen",
            "oxycodone",
        }
    ),
    ("CYP2D6", "inhibitor"): frozenset(
        {
            "fluoxetine",
            "paroxetine",
            "bupropion",
            "quinidine",
            "terbinafine",
            "duloxetine",
            "mirabegron",
        }
    ),
    ("CYP3A4", "substrate"): frozenset(
        {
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
        }
    ),
    ("CYP3A4", "inhibitor"): frozenset(
        {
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
        }
    ),
    ("CYP3A4", "inducer"): frozenset(
        {
            "rifampin",
            "carbamazepine",
            "phenytoin",
            "phenobarbital",
            "st john's wort",
            "efavirenz",
            "enzalutamide",
        }
    ),
}


def expand_class_terms(
    drug_classes: Sequence[str], atc_codes: Sequence[str] = ()
) -> list[str]:
    """Expand FDA EPC/MOA and ATC class strings into concise DDI label-matching terms."""
    # (name, from_atc): WHO ATC names are frequently broader than the label wording they
    # would be scanned against (rifampin is "J04AB (Antibiotics)", which otherwise matches
    # "macrolide antibiotics"), so they contribute curated aliases only, never a raw term.
    candidates: list[tuple[str, bool]] = [(str(c), False) for c in drug_classes]
    for atc in atc_codes:
        m = _ATC_NAME_RE.match(str(atc).strip())
        if m:
            candidates.append((m.group(1), True))
    out: list[str] = []
    for cls_name, from_atc in candidates:
        norm = " ".join(str(cls_name).lower().split())
        if not norm or _CYP_CLASS_RE.search(norm):
            continue
        if not from_atc and len(norm) >= 4 and norm not in out:
            out.append(norm)
        for prefix, aliases in _CLASS_TERM_ALIASES:
            if prefix in norm:
                for alias in aliases:
                    if alias not in out:
                        out.append(alias)
    return out


# Curated pharmacologic-class phrases, used to detect when a label sentence scopes a
# statement to one class ("HMG-CoA reductase inhibitors (statins) that are extensively
# metabolized by CYP3A4") rather than to drugs in general ("Drugs metabolized by CYP3A4").
_CLASS_PHRASES: tuple[str, ...] = tuple(
    dict.fromkeys(
        [prefix for prefix, _ in _CLASS_TERM_ALIASES]
        + [alias for _, aliases in _CLASS_TERM_ALIASES for alias in aliases]
    )
)


def named_class_terms(text: str) -> list[str]:
    """Return curated pharmacologic-class phrases named in *text* (plural tolerant)."""
    low = " ".join(str(text).lower().split())
    return [
        phrase
        for phrase in _CLASS_PHRASES
        if re.search(rf"(?<![a-z0-9]){re.escape(phrase)}s?(?![a-z0-9])", low)
    ]


# Label sentences that report the absence of a clinically relevant effect ("is not an
# inhibitor of CYP3A4", "not likely to be of clinical significance") are not warnings.
_REASSURING_RES: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bnot\s+(?:likely|expected|anticipated)\s+to\b",
        r"\bunlikely\s+to\b",
        r"\b(?:is|are|was|were)\s+not\s+(?:an?\s+)?(?:clinically\s+)?"
        r"(?:significant\s+|potent\s+|strong\s+)?(?:inhibitor|inducer|substrate)s?\b",
        r"\b(?:does|do|did)\s+not\s+(?:appear\s+to\s+|significantly\s+|noticeably\s+)?"
        r"(?:increase|decrease|inhibit|induce|affect|alter|change)\b",
        r"\bno\s+clinically\s+(?:significant|relevant|meaningful|important)\b",
        r"\bno\s+(?:clinically\s+)?(?:significant|relevant|meaningful|appreciable)\s+"
        r"(?:effect|change|interaction|inhibition|induction|increase|decrease)\b",
        r"\bno\s+(?:increase|decrease|change|effect)\s+in\b",
        r"\bno\s+evidence\s+of\b",
    )
)


def is_reassuring_label_text(text: str) -> bool:
    """True if *text* states that an effect is absent or not clinically significant."""
    return any(p.search(text) for p in _REASSURING_RES)


_STRENGTH_SYNONYMS = {"strong": "strong", "potent": "strong", "moderate": "moderate"}
# Labels may repeat the enzyme name between the strength word and the matched phrase ("strong
# cytochrome CYP3A4 inhibitors", "strong cytochrome P450 3A4 (CYP3A4) inhibitors"). Only
# enzyme-name tokens and brackets may intervene: in "Strong CYP3A inhibitors (e.g., ...)
# CYP3A inducers" (ranolazine) the strength word does not qualify the inducers.
_STRENGTH_PREFIX_RE = re.compile(
    r"((?:\b(?:strong|potent|moderate)\b[\s,/]*(?:or|and|to)?[\s,/]*)+)"
    r"(?:[\s()\[\]]|cytochrome|cyp|p-?450|\d[a-z]\d*(?:/\d)?)*$",
    re.IGNORECASE,
)

# FDA strength classifications for the inhibitors and inducers above, from the same FDA
# table. Drugs FDA lists as weak, or does not classify, appear in neither set, so a label
# phrase qualified with "strong" (or "strong or moderate") does not match them. Saquinavir
# is absent because FDA lists only "saquinavir and ritonavir". Ciprofloxacin is moderate for
# CYP1A2 although the tizanidine label (section 7.1) calls it strong: that label names it,
# which _label_contraindicates_by_name in safety/co_medications.py honors for that label only.
_CYP_STRENGTH_DRUGS: dict[tuple[str, str, str], frozenset[str]] = {
    ("CYP1A2", "inhibitor", "strong"): frozenset({"fluvoxamine"}),
    ("CYP1A2", "inhibitor", "moderate"): frozenset({"ciprofloxacin"}),
    ("CYP1A2", "inducer", "moderate"): frozenset({"rifampin", "phenytoin"}),
    ("CYP2C8", "inhibitor", "strong"): frozenset({"gemfibrozil"}),
    ("CYP2C8", "inhibitor", "moderate"): frozenset({"clopidogrel"}),
    ("CYP2C9", "inhibitor", "moderate"): frozenset({"fluconazole", "amiodarone", "miconazole"}),
    ("CYP2C9", "inducer", "moderate"): frozenset({"rifampin"}),
    ("CYP2C19", "inhibitor", "strong"): frozenset(
        {"fluvoxamine", "fluconazole", "fluoxetine", "ticlopidine"}
    ),
    ("CYP2C19", "inhibitor", "moderate"): frozenset({"voriconazole"}),
    ("CYP2C19", "inducer", "strong"): frozenset({"rifampin"}),
    ("CYP2C19", "inducer", "moderate"): frozenset({"phenytoin"}),
    ("CYP2D6", "inhibitor", "strong"): frozenset(
        {"fluoxetine", "paroxetine", "bupropion", "quinidine", "terbinafine"}
    ),
    ("CYP2D6", "inhibitor", "moderate"): frozenset({"duloxetine", "mirabegron"}),
    ("CYP3A4", "inhibitor", "strong"): frozenset(
        {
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
        }
    ),
    ("CYP3A4", "inhibitor", "moderate"): frozenset(
        {"erythromycin", "diltiazem", "verapamil", "fluconazole"}
    ),
    ("CYP3A4", "inducer", "strong"): frozenset(
        {"rifampin", "carbamazepine", "phenytoin", "st john's wort", "enzalutamide"}
    ),
    ("CYP3A4", "inducer", "moderate"): frozenset({"efavirenz", "phenobarbital"}),
}


def label_strength_qualifiers(prefix: str) -> frozenset[str]:
    """Strength words qualifying a label phrase ("strong or moderate CYP2C19 inhibitors")."""
    m = _STRENGTH_PREFIX_RE.search(prefix)
    if not m:
        return frozenset()
    return frozenset(
        _STRENGTH_SYNONYMS[w]
        for w in re.findall(r"[a-z]+", m.group(1).lower())
        if w in _STRENGTH_SYNONYMS
    )


def label_strength_words(text: str) -> frozenset[str]:
    """Every strength word in *text*, including "weak"."""
    words = re.findall(r"\b(?:strong|potent|moderate|weak)\b", text.lower())
    return frozenset(_STRENGTH_SYNONYMS.get(w, w) for w in words)


def cyp_strength_satisfied(
    ingredients: Sequence[str], enzyme: str, role: str, strengths: Iterable[str]
) -> bool:
    """True if an ingredient is FDA-classified at one of *strengths* for ``(enzyme, role)``."""
    ing_set = {" ".join(str(i).lower().split()) for i in ingredients if i}
    return any(
        bool(ing_set & _CYP_STRENGTH_DRUGS.get((enzyme, role, s), frozenset())) for s in strengths
    )


# "Coadministration with eliglustat is contraindicated in subjects ... taking strong or
# moderate CYP2D6 inhibitors" (itraconazole): the enzyme phrase is a condition on a third drug.
_THIRD_DRUG_CONDITION_RE = re.compile(
    r"^.*\b(?:co-?administration|concomitant\s+(?:use|administration))\s+with\s+(.+?)"
    r"\s+(?:is|are)\s+contraindicated\s+in\s+(?:subjects|patients)\b[^;:]*"
    r"\b(?:taking|receiving)\b[^,;:]*$",
    re.IGNORECASE,
)


def third_drug_condition(prefix: str) -> str:
    """Drug(s) whose contraindication depends on the enzyme phrase following *prefix*, or ""."""
    m = _THIRD_DRUG_CONDITION_RE.search(prefix)
    return m.group(1) if m else ""


# Substrates that labels give as examples but the role table above does not carry, used only
# to recognize such a list (posaconazole: "CYP3A4 substrates (pimozide, quinidine)").
_LISTED_SUBSTRATES = frozenset(
    {"pimozide", "thioridazine", "cisapride", "ergotamine", "dihydroergotamine"}
)


def names_cyp_substrate(text: str, enzyme: str) -> bool:
    """True if *text* names individual substrates of *enzyme* rather than substrates at large."""
    low = text.lower()
    return any(
        re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", low)
        for name in _CYP_ROLE_DRUGS.get((enzyme, "substrate"), frozenset()) | _LISTED_SUBSTRATES
    )


def extract_cyp_roles(
    ingredients: Sequence[str], drug_classes: Sequence[str] = ()
) -> list[tuple[str, str]]:
    """Return deduplicated ``(enzyme, role)`` CYP450 pairs from RxClass MOA and curated table."""
    roles: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def _add(enzyme: str, role: str) -> None:
        key = (enzyme, role)
        if key not in seen:
            seen.add(key)
            roles.append(key)

    for cls_name in drug_classes:
        for match in _CYP_CLASS_RE.finditer(str(cls_name)):
            iso = match.group(1).upper()
            enzyme = "CYP3A4" if iso in {"3A", "3A5"} else f"CYP{iso}"
            _add(enzyme, match.group(2).lower())

    ing_set = {" ".join(str(i).lower().split()) for i in ingredients if i}
    for (enzyme, role), members in _CYP_ROLE_DRUGS.items():
        if ing_set & members:
            _add(enzyme, role)
    return roles


def cyp_role_patterns(enzyme: str, role: str) -> tuple[re.Pattern[str], ...]:
    """Compile FDA SPL label regexes for a ``(CYP*, inhibitor|inducer|substrate)`` role."""
    iso = enzyme[3:] if enzyme.upper().startswith("CYP") else enzyme
    if iso.upper() == "3A4":
        enz = r"(?:cyp\s*3a(?:4(?:/5)?)?|cytochrome\s+p450\s+3a(?:4(?:/5)?)?)"
    else:
        esc = re.escape(iso)
        enz = rf"(?:cyp\s*{esc}|cytochrome\s+p450\s+{esc})"

    if role == "inhibitor":
        raw = (
            rf"(?<![a-z0-9]){enz}(?:\s+(?:iso)?enzymes?)?\s+inhibitors?(?![a-z0-9])",
            rf"(?<![a-z0-9])inhibitors?(?:\s+(?:and|or)\s+inducers?)?\s+of\s+{enz}(?![a-z0-9])",
        )
    elif role == "inducer":
        raw = (
            rf"(?<![a-z0-9]){enz}(?:\s+(?:iso)?enzymes?)?\s+inducers?(?![a-z0-9])",
            rf"(?<![a-z0-9])inducers?(?:\s+(?:and|or)\s+inhibitors?)?\s+of\s+{enz}(?![a-z0-9])",
        )
    else:
        raw = (
            rf"(?<![a-z0-9]){enz}\s+substrates?(?![a-z0-9])",
            rf"(?<![a-z0-9])substrates?\s+of\s+{enz}(?![a-z0-9])",
            rf"(?<![a-z0-9])metabolized\s+(?:(?:primarily|predominantly|mainly|extensively|largely)\s+)?by\s+{enz}(?![a-z0-9])",
        )
    return tuple(re.compile(p, re.IGNORECASE) for p in raw)
