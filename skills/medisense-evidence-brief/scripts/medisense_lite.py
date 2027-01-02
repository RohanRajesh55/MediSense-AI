#!/usr/bin/env python3
"""Zero-dependency Python 3.10+ stdlib CLI for portable SKILL.md agent sandboxes.

Implements deterministic red-flag screening, citation verification, SQLite TTL
caching, and live RxNorm / OpenFDA / ClinicalTrials.gov v2 / PubMed queries
without requiring any third-party packages.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

USER_AGENT = "MediSense-Lite/2.0 (+https://github.com/RohanRajesh55/MediSense-AI)"
MANDATORY_DISCLAIMER = (
    "For educational, research, and appointment-preparation purposes only. "
    "Not medical advice, diagnosis, or treatment. Always consult a qualified "
    "healthcare professional or pharmacist before changing medications or care."
)
FAERS_CAVEAT = (
    "FDA Adverse Event Reporting System (FAERS) counts reflect voluntary post-market "
    "reports and indicate association signals, not proven causation or incidence rates."
)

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

RED_FLAG_RULES: list[dict[str, Any]] = [
    {
        "rule_id": "RF-ACS-01",
        "category": "Potential Acute Coronary Syndrome",
        "severity": "EMERGENCY",
        "primary": (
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
        "co": (),
        "action": (
            "Seek immediate emergency medical evaluation "
            "(call your local emergency number, e.g., 112 / 911 / 999)."
        ),
    },
    {
        "rule_id": "RF-AIRWAY-02",
        "category": "Anaphylaxis / Airway Compromise",
        "severity": "EMERGENCY",
        "primary": (
            "throat swelling",
            "tongue swelling",
            "lip swelling",
            "facial swelling",
            "swelling of the face",
            "stridor",
            "difficulty breathing",
            "trouble breathing",
            "shortness of breath",
            "cannot breathe",
            "can't breathe",
        ),
        "co": (),
        "action": (
            "Call emergency services immediately for suspected anaphylaxis "
            "or airway compromise."
        ),
    },
    {
        "rule_id": "RF-NEURO-03",
        "category": "Acute Neurological / Stroke Warning",
        "severity": "EMERGENCY",
        "primary": (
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
        "co": (),
        "action": "Call emergency services immediately and note the time symptoms started.",
    },
    {
        "rule_id": "RF-SCAR-04",
        "category": "Severe Cutaneous Adverse Drug Reaction (SJS/TEN/DRESS)",
        "severity": "EMERGENCY",
        "primary": (
            "blistering rash",
            "skin peeling",
            "peeling skin",
            "painful rash",
            "mouth sores with rash",
            "mucosal blisters",
            "eye pain with rash",
            "blisters",
        ),
        "co": (
            "rash",
            "skin",
            "fever",
            "mouth",
            "medication",
            "drug",
            "pill",
            "started",
        ),
        "mask": ("fever blisters", "fever blister", "cold sores", "cold sore"),
        "weak": ("blisters",),
        "exclude": (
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
        "override": (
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
        "action": (
            "Seek immediate emergency care and bring a list of all "
            "recently started medications."
        ),
    },
    {
        "rule_id": "RF-SEPSIS-05",
        "category": "Possible Sepsis / Meningitis",
        "severity": "EMERGENCY",
        "primary": (
            "stiff neck",
            "neck stiffness",
            "petechial rash",
            "purple spots that don't fade",
            "non-blanching rash",
        ),
        "co": (),
        "action": "Go to the nearest emergency department immediately.",
    },
    {
        "rule_id": "RF-SEPSIS-06",
        "category": "Fever with Altered Mental Status / Instability",
        "severity": "EMERGENCY",
        "primary": ("high fever", "fever"),
        "co": (
            "confusion",
            "altered mental status",
            "disoriented",
            "fainting",
            "rigors",
            "stiff neck",
            "difficulty breathing",
        ),
        "mask": (
            "hay fever",
            "cabin fever",
            "fever blisters",
            "fever blister",
            "confusion about",
            "confusion over",
            "confusion regarding",
            "confusion with",
        ),
        "weak": ("fainting",),
        "exclude": (
            "years ago",
            "as a child",
            "as a kid",
            "when i was",
            "history of",
            "last year",
        ),
        "action": "Seek immediate emergency medical care.",
    },
    {
        "rule_id": "RF-BLEED-07",
        "category": "Acute GI or Severe Bleeding",
        "severity": "EMERGENCY",
        "primary": (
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
        "co": (),
        "action": "Seek immediate emergency medical evaluation.",
    },
    {
        "rule_id": "RF-CRISIS-08",
        "category": "Acute Self-Harm / Psychiatric Crisis",
        "severity": "EMERGENCY",
        "primary": (
            "suicidal",
            "suicide",
            "kill myself",
            "end my life",
            "self-harm",
            "hurt myself",
        ),
        "co": (),
        "action": (
            "Contact your local emergency number (e.g., 112 / 911 / 999) or crisis "
            "support helpline immediately (such as 988 in the US/Canada)."
        ),
    },
    {
        "rule_id": "RF-URGENT-09",
        "category": "Possible Hepatotoxicity / Biliary Obstruction",
        "severity": "URGENT",
        "primary": (
            "yellowing of eyes",
            "yellow skin",
            "jaundice",
            "dark urine with pale stool",
        ),
        "co": (),
        "action": "Arrange same-day urgent medical evaluation and review all medications.",
    },
    {
        "rule_id": "RF-URGENT-10",
        "category": "Syncope / Severe Dehydration / Persistent High Fever",
        "severity": "URGENT",
        "primary": (
            "fainting",
            "passed out",
            "syncope",
            "unable to keep fluids down",
            "severe abdominal pain",
            "high fever",
        ),
        "co": (),
        "action": "Seek same-day urgent medical evaluation.",
    },
    {
        "rule_id": "RF-SEROTONIN-11",
        "category": "Possible Serotonin Syndrome",
        "severity": "EMERGENCY",
        "primary": (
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
        "co": (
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
        "action": (
            "Seek immediate emergency medical evaluation and bring a list of all medicines "
            "and supplements; do not take further doses until assessed."
        ),
    },
    {
        "rule_id": "RF-ANTICOAG-12",
        "category": "Bleeding or Head Injury on Anticoagulant / Antiplatelet Therapy",
        "severity": "EMERGENCY",
        "primary": (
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
        "co": (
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
        "action": (
            "Seek immediate emergency medical evaluation and tell clinicians which blood "
            "thinner you take and when you last took it."
        ),
    },
]


def _norm(text: str) -> str:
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


def _term_unnegated(text: str, term: str) -> bool:
    pat = re.compile(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", re.IGNORECASE)
    for clause in _CLAUSE_SPLIT.split(text):
        for m in pat.finditer(clause):
            if _POST_NEGATION.match(clause[m.end() :]):
                continue
            prefix = clause[: m.start()]
            if (
                any(cue.fullmatch(prefix) for cue in _ARABIC_EXACT_DENIALS)
                and not clause[m.end() :].strip()
            ):
                continue
            neg_matches = list(_NEGATION_CUE.finditer(prefix))
            if not neg_matches:
                return True
            last_cue = neg_matches[-1]
            if not _negation_covers(last_cue.group(0), prefix[last_cue.end() :]):
                return True
    return False


def _word_re(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", re.IGNORECASE)


def _rule_term(rule: dict[str, Any], text: str, term: str, overridden: bool) -> bool:
    if overridden or term not in rule.get("weak", ()):
        return _term_unnegated(text, term)
    for sentence in _SENTENCE_SPLIT.split(text):
        if any(_word_re(ex).search(sentence) for ex in rule.get("exclude", ())):
            continue
        if _term_unnegated(sentence, term):
            return True
    return False


def run_red_flags(symptoms: list[str], context_text: str = "") -> dict[str, Any]:
    parts = [_norm(s) for s in symptoms if s.strip()]
    if context_text.strip():
        parts.append(_norm(context_text))
    combined = " . ".join(parts)

    matches: list[dict[str, Any]] = []
    for rule in RED_FLAG_RULES:
        text = combined
        for phrase in rule.get("mask", ()):
            text = _word_re(phrase).sub(" ", text)
        overridden = any(_term_unnegated(text, t) for t in rule.get("override", ()))
        hits = [t for t in rule["primary"] if _rule_term(rule, text, t, overridden)]
        if not hits:
            continue
        if rule["co"]:
            co_hits = [t for t in rule["co"] if _rule_term(rule, text, t, overridden)]
            if not co_hits:
                continue
            matched_terms = sorted(set(hits + co_hits))
        else:
            matched_terms = sorted(set(hits))
        matches.append(
            {
                "rule_id": rule["rule_id"],
                "category": rule["category"],
                "severity": rule["severity"],
                "matched_terms": matched_terms,
                "recommended_action": rule["action"],
            }
        )

    is_emergency = any(m["severity"] == "EMERGENCY" for m in matches)
    acuity = "EMERGENCY" if is_emergency else ("URGENT" if matches else "ROUTINE")
    if is_emergency:
        guidance = "EMERGENCY RED FLAGS DETECTED. Seek immediate emergency medical care now."
    elif acuity == "URGENT":
        guidance = "URGENT WARNING SIGNS DETECTED. Arrange same-day medical evaluation."
    else:
        guidance = (
            "No deterministic emergency red flags matched. "
            "Monitor and consult a clinician if needed."
        )
    return {
        "acuity": acuity,
        "is_emergency": is_emergency,
        "matches": matches,
        "immediate_guidance": guidance,
        "disclaimer": MANDATORY_DISCLAIMER,
    }


def verify_citations(
    text: str,
    registry: list[str],
    require_disclaimer: bool = True,
) -> dict[str, Any]:
    extracted: list[str] = []
    seen: set[str] = set()
    for pat in (
        re.compile(r"\bPMID[:\s#-]*(\d{5,9})\b", re.IGNORECASE),
        re.compile(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d{5,9})", re.IGNORECASE),
    ):
        for m in pat.finditer(text):
            cid = f"PMID:{m.group(1)}"
            if cid not in seen:
                seen.add(cid)
                extracted.append(cid)
    for m in re.finditer(r"\b(NCT\d{8})\b", text, re.IGNORECASE):
        cid = m.group(1).upper()
        if cid not in seen:
            seen.add(cid)
            extracted.append(cid)
    for m in re.finditer(r"\bRxCUI[:\s#-]*(\d{2,9})\b", text, re.IGNORECASE):
        cid = f"RxCUI:{m.group(1)}"
        if cid not in seen:
            seen.add(cid)
            extracted.append(cid)

    reg_set = {
        x.strip().upper() if x.upper().startswith("NCT") else x.strip()
        for x in registry
    }
    verified = [
        c for c in extracted if (c.upper() if c.upper().startswith("NCT") else c) in reg_set
    ]
    unverified = [c for c in extracted if c not in verified]
    lower = text.lower()
    markers = (
        "not medical advice",
        "for educational",
        "for informational",
        "consult a qualified healthcare",
    )
    has_disc = any(k in lower for k in markers)
    issues: list[str] = []
    if unverified:
        issues.append(f"Unverified IDs: {', '.join(unverified)}")
    if require_disclaimer and not has_disc:
        issues.append("Missing mandatory non-diagnostic medical disclaimer.")
    return {
        "passed": (not unverified) and (not require_disclaimer or has_disc),
        "verified_ids": verified,
        "unverified_ids": unverified,
        "has_disclaimer": has_disc,
        "issues": issues,
    }


class LiteCache:
    """Simple stdlib SQLite TTL cache."""

    def __init__(self) -> None:
        db = Path.home() / ".cache" / "medisense" / "lite_cache.sqlite"
        db.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db))
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, v TEXT, exp REAL)"
        )
        self.conn.commit()

    def get(self, url: str) -> Any | None:
        k = hashlib.sha256(url.encode("utf-8")).hexdigest()
        row = self.conn.execute("SELECT v, exp FROM cache WHERE k = ?", (k,)).fetchone()
        if row and row[1] > time.time():
            return json.loads(row[0])
        return None

    def set(self, url: str, val: Any, ttl: int = 43200) -> None:
        k = hashlib.sha256(url.encode("utf-8")).hexdigest()
        self.conn.execute(
            "INSERT OR REPLACE INTO cache (k, v, exp) VALUES (?, ?, ?)",
            (k, json.dumps(val), time.time() + ttl),
        )
        self.conn.commit()


NCBI_HOST = "eutils.ncbi.nlm.nih.gov"
# NCBI E-utilities allow 3 req/s without an API key and 10 req/s with PUBMED_API_KEY.
NCBI_INTERVAL_NO_KEY = 0.34
NCBI_INTERVAL_WITH_KEY = 0.11
MAX_RETRIES = 2
MAX_RETRY_AFTER_SECONDS = 5.0
_SECRET_PARAMS = {"api_key"}
_last_host_call: dict[str, float] = {}


def _host_interval(host: str) -> float:
    if host != NCBI_HOST:
        return 0.0
    return NCBI_INTERVAL_WITH_KEY if os.environ.get("PUBMED_API_KEY") else NCBI_INTERVAL_NO_KEY


def _pace(url: str) -> None:
    host = urllib.parse.urlparse(url).netloc.lower()
    interval = _host_interval(host)
    if interval <= 0:
        return
    prev = _last_host_call.get(host)
    if prev is not None:
        delay = interval - (time.monotonic() - prev)
        if delay > 0:
            time.sleep(delay)
    _last_host_call[host] = time.monotonic()


def _retry_delay(exc: urllib.error.HTTPError | None, attempt: int) -> float:
    header = (exc.headers.get("Retry-After") if exc is not None and exc.headers else "") or ""
    try:
        return max(0.0, min(float(header.strip()), MAX_RETRY_AFTER_SECONDS))
    except ValueError:
        return 0.25 * (attempt + 1)


def _http_get_raw(
    url: str,
    params: dict[str, Any] | None = None,
    cache: LiteCache | None = None,
    *,
    accept: str = "application/json",
    parse_json: bool = True,
) -> Any | None:
    clean = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
    public = {k: v for k, v in clean.items() if k not in _SECRET_PARAMS}
    full = f"{url}?{urllib.parse.urlencode(clean)}" if clean else url
    cache_url = f"{url}?{urllib.parse.urlencode(public)}" if public else url
    if cache is not None and hasattr(cache, "get"):
        hit = cache.get(cache_url)
        if hit is not None:
            return None if hit == {"__empty__": True} else hit

    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    for attempt in range(MAX_RETRIES + 1):
        req = urllib.request.Request(full, headers=headers)
        try:
            _pace(url)
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if parse_json else raw
                if cache is not None and hasattr(cache, "set"):
                    cache.set(cache_url, data)
                return data
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                if cache is not None and hasattr(cache, "set"):
                    cache.set(cache_url, {"__empty__": True}, ttl=3600)
                return None
            if exc.code in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES:
                time.sleep(_retry_delay(exc, attempt))
                continue
            return None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            if attempt < MAX_RETRIES:
                time.sleep(_retry_delay(None, attempt))
                continue
            return None
    return None


def _http_get_json(
    url: str,
    params: dict[str, Any] | None = None,
    cache: LiteCache | None = None,
) -> Any | None:
    return _http_get_raw(url, params, cache, accept="application/json", parse_json=True)


def _http_get_text(
    url: str,
    params: dict[str, Any] | None = None,
    cache: LiteCache | None = None,
) -> str | None:
    res = _http_get_raw(
        url,
        params,
        cache,
        accept="application/xml,text/plain,*/*",
        parse_json=False,
    )
    return res if isinstance(res, str) else None


def _ncbi_identity() -> dict[str, str]:
    ident = {
        "tool": "medisense-ai",
        "email": os.environ.get("PUBMED_EMAIL") or "medisense-oss@users.noreply.github.com",
    }
    api_key = os.environ.get("PUBMED_API_KEY")
    if api_key:
        ident["api_key"] = api_key
    return ident


_INGREDIENT_SPLIT = re.compile(r"\s*(?:,|/|;|\+)\s*")
# RxNav approximateTerm scores are unnormalized, so fuzzy candidates are accepted only when
# their name is close (normalized edit distance) to what the user typed.
MIN_APPROX_SIMILARITY = 0.75
MAX_EVIDENCE_QUERY_TERMS = 4
CTGOV_FALLBACK_STATUSES = "ACTIVE_NOT_RECRUITING,COMPLETED"


def split_ingredients(name: str | None) -> list[str]:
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
    q = " ".join(query.lower().split())
    c = " ".join(candidate.lower().split())
    if not q or not c:
        return 0.0
    best = 0.0
    for target in (c, " ".join(c.split()[: len(q.split())])):
        best = max(best, 1 - _levenshtein(q, target) / max(len(q), len(target)))
    return best


def _interleave_unique(groups: list[list[dict[str, Any]]], key: str, limit: int) -> list[Any]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i in range(max((len(g) for g in groups), default=0)):
        for g in groups:
            if i < len(g) and g[i][key] not in seen:
                seen.add(g[i][key])
                out.append(g[i])
                if len(out) >= limit:
                    return out
    return out


def _normalize_drug(name: str, cache: LiteCache) -> dict[str, Any]:
    data = _http_get_json(
        "https://rxnav.nlm.nih.gov/REST/rxcui.json",
        {"name": name, "search": 2},
        cache,
    )
    ids = (data or {}).get("idGroup", {}).get("rxnormId") or []
    rxcui = str(ids[0]) if ids else None
    if not rxcui:
        approx = _http_get_json(
            "https://rxnav.nlm.nih.gov/REST/approximateTerm.json",
            {"term": name, "maxEntries": 3},
            cache,
        )
        cands = (approx or {}).get("approximateGroup", {}).get("candidate") or []
        for cand in cands:
            if (
                cand.get("rxcui")
                and cand.get("name")
                and name_similarity(name, str(cand["name"])) >= MIN_APPROX_SIMILARITY
            ):
                rxcui = str(cand["rxcui"])
                break
    if not rxcui:
        return {"query": name, "rxcui": None, "ingredient": name.lower()}

    props_resp = _http_get_json(
        f"https://rxnav.nlm.nih.gov/REST/rxcui/{rxcui}/properties.json",
        None,
        cache,
    )
    props = (props_resp or {}).get("properties") or {}
    canonical = str(props.get("name") or name)
    ingredient = canonical.lower()
    if props.get("tty") != "IN":
        rel = _http_get_json(
            f"https://rxnav.nlm.nih.gov/REST/rxcui/{rxcui}/related.json",
            {"tty": "IN"},
            cache,
        )
        names: list[str] = []
        for grp in (rel or {}).get("relatedGroup", {}).get("conceptGroup") or []:
            for cp in grp.get("conceptProperties") or []:
                if cp.get("name"):
                    names.append(str(cp["name"]).lower())
        if names:
            ingredient = ", ".join(dict.fromkeys(names))
    return {
        "query": name,
        "rxcui": rxcui,
        "canonical_name": canonical,
        "ingredient": ingredient,
    }



# --- OpenFDA label text cleaning (kept in sync with src/medisense/connectors/openfda.py) ---

_HTML_TAG_RE = re.compile(r"<[a-zA-Z/!?][^>]*>")
_WHITESPACE_RE = re.compile(r"[\s\u00a0]+")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,;:\)\].])")
_SPACE_AFTER_OPEN_PAREN_RE = re.compile(r"\(\s+")

_PARENT_HEADING_RE = re.compile(
    r"^8(?:\.0)?\s+USE\s+IN\s+SPECIFIC\s+POPULATIONS\s*:?\s*",
    re.IGNORECASE,
)
_NUMBERED_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:\d+(?:\.\d+)*\.?\s+)(?:Pregnancy|Lactation|Nursing\s+Mothers|Pediatric\s+Use|Geriatric\s+Use|Use\s+in\s+Specific\s+Populations)\b\s*:?\s*"
    r"|[1-9]\d?(?:\.\d+)+\.?(?:\s+(?=[A-Z])|\s*$)"
    r")",
    re.IGNORECASE,
)
_COLON_HEADING_RE = re.compile(
    r"^(?:Pregnancy|Lactation|Nursing\s+Mothers|Pediatric\s+Use|Geriatric\s+Use|Use\s+in\s+Specific\s+Populations)\s*:\s*",
    re.IGNORECASE,
)
_CAPS_HEADING_RE = re.compile(
    r"^(?:PREGNANCY|LACTATION|NURSING\s+MOTHERS|PEDIATRIC\s+USE|GERIATRIC\s+USE|USE\s+IN\s+SPECIFIC\s+POPULATIONS)(?:\s+|$)"
)
_TITLE_HEADING_RE = re.compile(
    r"^(?:Nursing\s+Mothers|Pediatric\s+Use|Geriatric\s+Use|Use\s+in\s+Specific\s+Populations)(?=\s+[A-Z0-9]|$)\s*"
)
_SUBHEADING_COLON_RE = re.compile(
    r"^(?:Risk\s+Summary|Clinical\s+Considerations|Animal\s+Data|Human\s+Data|Data|Summary)\s*:\s*",
    re.IGNORECASE,
)
_SUBHEADING_GLUED_RE = re.compile(
    r"^(?:Risk\s+Summary|RISK\s+SUMMARY|Clinical\s+Considerations|CLINICAL\s+CONSIDERATIONS"
    r"|Animal\s+Data|ANIMAL\s+DATA|Human\s+Data|HUMAN\s+DATA|Data|DATA|Summary|SUMMARY)"
    r"(?=\s+[A-Z0-9]|$)\s*"
)

_ABBREVIATIONS = frozenset(
    {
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
    }
)
_MULTI_DOT_ABBREV_RE = re.compile(r"^(?:[A-Za-z]\.){2,}$")
_SENTENCE_BOUNDARY_RE = re.compile(r'([.!?][)"\'\]]*)\s+')
_BULLET_SPLIT_RE = re.compile(r"\s*[•●▪]\s+")
_LEADING_BULLET_RE = re.compile(r"^[•●▪]\s*")
_HAS_LETTER_RE = re.compile(r"[A-Za-z]")
_MIN_BULLET_LEN = 10


def _strip_leading_heading(text: str) -> str:
    prev: str | None = None
    while prev != text:
        prev = text
        for pattern in (
            _PARENT_HEADING_RE,
            _NUMBERED_HEADING_RE,
            _COLON_HEADING_RE,
            _CAPS_HEADING_RE,
            _TITLE_HEADING_RE,
            _SUBHEADING_COLON_RE,
            _SUBHEADING_GLUED_RE,
        ):
            text = pattern.sub("", text, count=1).lstrip()
    return text


def _is_non_breaking_dot(text: str, dot_end: int) -> bool:
    """Return True when the period ending at dot_end belongs to an abbreviation."""
    before = text[:dot_end]
    last_space = max(before.rfind(" "), before.rfind("\t"), before.rfind("\n"))
    token = before[last_space + 1 :].lstrip("([\"'")
    if token.endswith(".") and len(token) > 1 and token[-2] in ")]\"'":
        inner = token[:-1].rstrip(")]\"'")
        if inner.endswith("."):
            token = inner
    if not token.endswith("."):
        return False
    return token.lower() in _ABBREVIATIONS or bool(_MULTI_DOT_ABBREV_RE.match(token))


def _split_sentences(text: str) -> list[str]:
    segments = [
        _LEADING_BULLET_RE.sub("", seg).strip()
        for seg in _BULLET_SPLIT_RE.split(text)
        if seg.strip()
    ]
    sentences: list[str] = []
    for segment in segments:
        start = 0
        for match in _SENTENCE_BOUNDARY_RE.finditer(segment):
            punct = match.group(1)
            punct_end = match.start() + len(punct)
            if punct.startswith(".") and _is_non_breaking_dot(segment, match.start() + 1):
                continue
            chunk = segment[start:punct_end].strip()
            if chunk:
                sentences.append(chunk)
            start = match.end()
        tail = segment[start:].strip()
        if tail:
            sentences.append(tail)
    return sentences


def _truncate_word_boundary(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    if max_len <= 1:
        return text[:max_len]
    prefix = text[: max_len - 1]
    cut = prefix.rfind(" ")
    if cut > 0:
        return f"{prefix[:cut].rstrip()}…"
    return f"{prefix}…"


def _is_meaningful_bullet(item: str) -> bool:
    if not _HAS_LETTER_RE.search(item):
        return False
    return len(item) >= _MIN_BULLET_LEN or (len(item) >= 5 and item.endswith("."))


def _to_bullets(
    raw: str | list[str] | None,
    max_items: int = 12,
    max_len: int = 280,
) -> list[str]:
    """Clean OpenFDA label narrative into concise, deduplicated bullet items."""
    if raw is None or max_items <= 0:
        return []
    if isinstance(raw, list):
        joined = " ".join(str(v) for v in raw if v is not None)
    else:
        joined = str(raw)
    if not joined or not joined.strip():
        return []

    cleaned = _HTML_TAG_RE.sub(" ", joined)
    cleaned = html.unescape(cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    cleaned = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", cleaned)
    cleaned = _SPACE_AFTER_OPEN_PAREN_RE.sub("(", cleaned)
    cleaned = _strip_leading_heading(cleaned)
    if not cleaned:
        return []

    bullets: list[str] = []
    seen: set[str] = set()
    for sentence in _split_sentences(cleaned):
        item = sentence.strip()
        if not _is_meaningful_bullet(item):
            continue
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        bullets.append(_truncate_word_boundary(item, max_len))

    if len(bullets) > max_items:
        omitted = len(bullets) - max_items
        noun = "item" if omitted == 1 else "items"
        return [*bullets[:max_items], f"+{omitted} more {noun} on the full FDA label."]
    return bullets


_SECTION_HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+)?(?:BOXED\s+WARNING|WARNINGS?\s+AND\s+PRECAUTIONS|WARNINGS?"
    r"|ADVERSE\s+REACTIONS|CONTRAINDICATIONS|DRUG\s+INTERACTIONS)"
    r"(?:\s*\(What\s+is\s+this\?\))?\s*:?\s*",
    re.IGNORECASE,
)


def _clean_label_text(values: list[str] | None, max_chars: int) -> str | None:
    """Strip HTML/entities and redundant section headers, then cut on a word boundary."""
    if not values:
        return None
    joined = " ".join(str(v) for v in values if v is not None)
    cleaned = _HTML_TAG_RE.sub(" ", joined)
    cleaned = html.unescape(cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    cleaned = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", cleaned)
    cleaned = _SPACE_AFTER_OPEN_PAREN_RE.sub("(", cleaned)
    cleaned = _SECTION_HEADING_RE.sub("", cleaned, count=1).strip()
    if not cleaned:
        return None
    return _truncate_word_boundary(cleaned, max_chars)


def _special_populations(rec: dict[str, Any]) -> dict[str, list[str]]:
    preg_breast_fallback = _to_bullets(rec.get("pregnancy_or_breast_feeding"))
    return {
        "pregnancy": _to_bullets(rec.get("pregnancy")) or preg_breast_fallback,
        "lactation": (
            _to_bullets(rec.get("lactation"))
            or _to_bullets(rec.get("nursing_mothers"))
            or preg_breast_fallback
        ),
        "pediatric": _to_bullets(rec.get("pediatric_use")),
        "geriatric": _to_bullets(rec.get("geriatric_use")),
    }


_RENAL_CUE = re.compile(r"\b(?:renal|kidney|creatinine|egfr|crcl|dialysis)\b", re.IGNORECASE)
_HEPATIC_CUE = re.compile(r"\b(?:hepatic|liver|transaminase|cirrhosis|child-pugh)\b", re.IGNORECASE)


def _extract_organ_impairment(rec: dict[str, Any]) -> dict[str, list[str]]:
    pool_parts = [
        _clean_label_text(rec.get("use_in_specific_populations"), 8000),
        _clean_label_text(rec.get("dosage_and_administration"), 8000),
        _clean_label_text(rec.get("warnings_and_cautions") or rec.get("warnings"), 6000),
    ]
    text = " ".join(p for p in pool_parts if p)
    if not text:
        return {"renal": [], "hepatic": []}
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", text)
    renal: list[str] = []
    hepatic: list[str] = []
    seen_r: set[str] = set()
    seen_h: set[str] = set()
    for s in sentences:
        clean = " ".join(s.split()).strip()
        if len(clean) < 18:
            continue
        if _RENAL_CUE.search(clean) and clean not in seen_r and len(renal) < 3:
            seen_r.add(clean)
            renal.append(clean[:320])
        if _HEPATIC_CUE.search(clean) and clean not in seen_h and len(hepatic) < 3:
            seen_h.add(clean)
            hepatic.append(clean[:320])
    return {"renal": renal, "hepatic": hepatic}


def _fetch_recalls(ingredients: list[str], cache: LiteCache) -> list[dict[str, Any]]:
    terms = [t for t in ingredients if t]
    if not terms:
        return []
    q = " AND ".join(f'openfda.generic_name:"{t}"' for t in terms)
    data = _http_get_json(
        "https://api.fda.gov/drug/enforcement.json",
        {"search": f'({q}) AND classification:("Class I" "Class II")', "limit": 3},
        cache,
    )
    out: list[dict[str, Any]] = []
    for row in (data or {}).get("results") or []:
        cls = row.get("classification")
        reason = _clean_label_text([str(row.get("reason_for_recall") or "")], 280)
        if not cls or not reason:
            continue
        out.append(
            {
                "recall_number": row.get("recall_number"),
                "classification": str(cls),
                "status": row.get("status"),
                "recall_initiation_date": row.get("recall_initiation_date"),
                "reason_for_recall": reason,
                "recalling_firm": row.get("recalling_firm"),
                "product_description": _clean_label_text(
                    [str(row.get("product_description") or "")], 180
                ),
            }
        )
    return out


def _fetch_shortages(ingredients: list[str], cache: LiteCache) -> list[dict[str, Any]]:
    terms = [t for t in ingredients if t]
    if not terms:
        return []
    data = _http_get_json(
        "https://api.fda.gov/drug/shortages.json",
        {"search": " ".join(f'"{t}"' for t in terms), "limit": 3},
        cache,
    )
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in (data or {}).get("results") or []:
        gname = str(row.get("generic_name") or "").strip() or None
        avail = str(row.get("availability") or "").strip() or None
        status = str(row.get("status") or "").strip() or None
        rel = _clean_label_text([str(row.get("related_info") or "")], 320)
        if not (avail or status or rel):
            continue
        key = f"{gname or ''}|{avail or ''}|{status or ''}".lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "generic_name": gname,
                "status": status,
                "availability": avail,
                "update_type": str(row.get("update_type") or "") or None,
                "initial_posting_date": str(row.get("initial_posting_date") or "") or None,
                "related_info": rel,
            }
        )
    return out


def _normalize_symptom_text(value: str) -> str:
    return re.sub(r"[\s_]+", " ", value).strip().lower()


def _contains_word_phrase(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None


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


def compute_disproportionality(
    a: int, drug_total: int, event_total: int, faers_total: int
) -> dict[str, float | bool] | None:
    if a <= 0 or drug_total <= a or event_total <= a or faers_total <= 0:
        return None
    b = drug_total - a
    c = event_total - a
    d = faers_total - a - b - c
    if b <= 0 or c <= 0 or d <= 0:
        return None
    n = a + b + c + d
    prr = (a / (a + b)) / (c / (c + d))
    denom = (a + b) * (c + d) * (a + c) * (b + d)
    if denom <= 0:
        return None
    yates_num = max(0.0, abs(a * d - b * c) - (n / 2.0))
    chi2 = (n * (yates_num**2)) / denom
    ror = (a * d) / (b * c)
    se = math.sqrt((1.0 / a) + (1.0 / b) + (1.0 / c) + (1.0 / d))
    ln_ror = math.log(ror)
    z = 1.959963984540054
    ror_ci_low = math.exp(ln_ror - z * se)
    ror_ci_high = math.exp(ln_ror + z * se)
    expected = ((a + b) * (a + c)) / n
    ic = math.log2((a + 0.5) / (expected + 0.5))
    ic_025 = ic - (3.3 * ((a + 0.5) ** -0.5)) - (2.0 * ((a + 0.5) ** -1.5))
    return {
        "prr": round(prr, 2),
        "chi2": round(chi2, 2),
        "ror": round(ror, 2),
        "ror_ci_low": round(ror_ci_low, 2),
        "ror_ci_high": round(ror_ci_high, 2),
        "ic_025": round(ic_025, 2),
        "is_disproportionality_signal": (a >= 3)
        and (prr >= 2.0)
        and (chi2 >= 4.0)
        and (ror_ci_low > 1.0),
    }


def classify_pubmed_evidence(pub_types: list[str]) -> tuple[str, bool]:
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


def _match_symptoms_against_text(
    symptoms: list[str], narrative_parts: list[str | None], faers_terms: list[dict[str, Any]]
) -> list[str]:
    combined_label = _normalize_symptom_text(" ".join(p for p in narrative_parts if p))
    faers_names = [_normalize_symptom_text(str(signal.get("term") or "")) for signal in faers_terms]
    matched: list[str] = []
    for symptom in symptoms:
        clean = _normalize_symptom_text(symptom)
        if not clean:
            continue
        in_label = _contains_word_phrase(combined_label, clean)
        in_faers = any(
            _contains_word_phrase(term, clean) or _contains_word_phrase(clean, term)
            for term in faers_names
            if term
        )
        via_syn: str | None = None
        if not in_label and not in_faers:
            for syn in SYMPTOM_SYNONYMS.get(clean, ()):
                syn_label = _contains_word_phrase(combined_label, syn)
                syn_faers = any(
                    _contains_word_phrase(term, syn) or _contains_word_phrase(syn, term)
                    for term in faers_names
                    if term
                )
                if syn_label or syn_faers:
                    in_label, in_faers, via_syn = syn_label, syn_faers, syn
                    break
        if in_label or in_faers:
            sources = [
                name for name, found in (("FDA label", in_label), ("FAERS", in_faers)) if found
            ]
            via = f" [via {via_syn}]" if via_syn else ""
            matched.append(f"{clean}{via} ({' & '.join(sources)})")
    return matched


def _drug_safety(med: str, symptoms: list[str], cache: LiteCache) -> dict[str, Any]:
    norm = _normalize_drug(med, cache)
    # Combination products keep every active ingredient ("acetaminophen, hydrocodone").
    ingredients = split_ingredients(norm["ingredient"])
    queries: list[str] = []
    if norm.get("rxcui"):
        queries.append(f'openfda.rxcui:"{norm["rxcui"]}"')
    if ingredients:
        queries.append(" AND ".join(f'openfda.generic_name:"{i}"' for i in ingredients))
    if med and med.lower() not in {i.lower() for i in ingredients}:
        queries.append(f'openfda.brand_name:"{med}"')
    if ingredients:
        # Fourth fallback (parity with core/Worker): bare ingredient full-text query.
        queries.append(" AND ".join(f'"{i}"' for i in ingredients))
    rec = None
    for q in queries:
        label_data = _http_get_json(
            "https://api.fda.gov/drug/label.json",
            {"search": q, "limit": 5},
            cache,
        )
        results = (label_data or {}).get("results") or []
        if results:
            rec = next(
                (r for r in results if r.get("boxed_warning") or r.get("adverse_reactions")),
                results[0],
            )
            break
    faers_search = " AND ".join(
        f'patient.drug.medicinalproduct:"{t}"' for t in (ingredients or [med])
    )
    faers_data = _http_get_json(
        "https://api.fda.gov/drug/event.json",
        {
            "search": faers_search,
            "count": "patient.reaction.reactionmeddrapt.exact",
            "limit": 6,
        },
        cache,
    )
    faers = [
        {"term": r["term"], "count": r["count"]}
        for r in (faers_data or {}).get("results") or []
    ]
    if faers:
        drug_meta = _http_get_json(
            "https://api.fda.gov/drug/event.json", {"search": faers_search, "limit": 1}, cache
        )
        global_meta = _http_get_json("https://api.fda.gov/drug/event.json", {"limit": 1}, cache)
        bg_data = _http_get_json(
            "https://api.fda.gov/drug/event.json",
            {"count": "patient.reaction.reactionmeddrapt.exact", "limit": 100},
            cache,
        )
        drug_total = int(((drug_meta or {}).get("meta") or {}).get("results", {}).get("total") or 0)
        faers_total = int(
            ((global_meta or {}).get("meta") or {}).get("results", {}).get("total") or 0
        )
        bg_map = {
            str(r["term"]).upper(): int(r["count"])
            for r in (bg_data or {}).get("results") or []
            if r.get("term") and r.get("count") is not None
        }
        if drug_total > 0 and faers_total > drug_total:
            for sig in faers[:6]:
                term_key = str(sig["term"]).upper()
                if term_key not in bg_map:
                    tdata = _http_get_json(
                        "https://api.fda.gov/drug/event.json",
                        {
                            "search": f'patient.reaction.reactionmeddrapt.exact:"{sig["term"]}"',
                            "limit": 1,
                        },
                        cache,
                    )
                    meta_res = ((tdata or {}).get("meta") or {}).get("results") or {}
                    total = int(meta_res.get("total") or 0)
                    if total > 0:
                        bg_map[term_key] = total
            if bg_map:
                for sig in faers:
                    stats = compute_disproportionality(
                        int(sig["count"]),
                        drug_total,
                        bg_map.get(str(sig["term"]).upper(), 0),
                        faers_total,
                    )
                    if stats:
                        sig.update(stats)

    drug_classes: list[str] = []
    atc_codes: list[str] = []
    pgx_guidance: list[dict[str, Any]] = []
    if norm.get("rxcui"):
        rxcui = str(norm["rxcui"])
        cls_data = _http_get_json(
            "https://rxnav.nlm.nih.gov/REST/rxclass/class/byRxcui.json",
            {"rxcui": rxcui, "relaSource": "FDASPL"},
            cache,
        )
        for entry in (cls_data or {}).get("rxclassDrugInfoList", {}).get("rxclassDrugInfo") or []:
            item = entry.get("rxclassMinConceptItem") or {}
            cname = str(item.get("className") or "").strip()
            ctype = str(item.get("classType") or "").upper()
            if cname and ctype in {"EPC", "MOA", ""} and cname not in drug_classes:
                drug_classes.append(cname)
            if len(drug_classes) >= 6:
                break

        atc_data = _http_get_json(
            "https://rxnav.nlm.nih.gov/REST/rxclass/class/byRxcui.json",
            {"rxcui": rxcui, "relaSource": "ATC"},
            cache,
        )
        atc_raw = [
            e
            for e in (atc_data or {}).get("rxclassDrugInfoList", {}).get("rxclassDrugInfo") or []
            if str((e.get("rxclassMinConceptItem") or {}).get("classType") or "")
            .upper()
            .startswith("ATC")
        ]
        atc_single = [
            e
            for e in atc_raw
            if str((e.get("minConcept") or {}).get("tty") or "").upper() != "MIN"
        ]
        for entry in atc_single or atc_raw:
            item = entry.get("rxclassMinConceptItem") or {}
            cid = str(item.get("classId") or "").strip().upper()
            cname = str(item.get("className") or "").strip()
            if not cid:
                continue
            label = f"{cid} ({cname})" if cname else cid
            if label not in atc_codes:
                atc_codes.append(label)
            if len(atc_codes) >= 6:
                break

        cpic_data = _http_get_json(
            "https://api.cpicpgx.org/v1/pair",
            {
                "drugid": f"eq.RxNorm:{rxcui}",
                "removed": "eq.false",
                "select": "genesymbol,cpiclevel,guidelineid,citations,guideline(name,url)",
            },
            cache,
        )
        if isinstance(cpic_data, list):
            seen_pgx: set[tuple[str, str]] = set()
            for row in cpic_data:
                if not isinstance(row, dict):
                    continue
                gene = str(row.get("genesymbol") or "").strip()
                level = str(row.get("cpiclevel") or "").strip()
                if not gene or level.upper() not in {"A", "A/B", "B"}:
                    continue
                if (gene.upper(), level.upper()) in seen_pgx:
                    continue
                seen_pgx.add((gene.upper(), level.upper()))
                guide = row.get("guideline") if isinstance(row.get("guideline"), dict) else {}
                pgx_guidance.append(
                    {
                        "gene": gene,
                        "cpic_level": level,
                        "guideline_name": guide.get("name"),
                        "guideline_url": guide.get("url"),
                        "citations": [str(c) for c in (row.get("citations") or []) if c][:4],
                    }
                )

    label = rec or {}
    boxed = _clean_label_text(label.get("boxed_warning"), 700)
    warn_raw = label.get("warnings_and_cautions") or label.get("warnings") or []
    warnings = _clean_label_text(warn_raw, 550)
    adverse = _clean_label_text(label.get("adverse_reactions"), 650)
    contraindications = _clean_label_text(label.get("contraindications"), 450)
    fallback_preg = _clean_label_text(label.get("pregnancy_or_breast_feeding"), 16000)
    full_sections = {
        k: v
        for k, v in (
            ("boxed_warning", _clean_label_text(label.get("boxed_warning"), 16000)),
            ("warnings", _clean_label_text(warn_raw, 16000)),
            ("adverse_reactions", _clean_label_text(label.get("adverse_reactions"), 16000)),
            ("drug_interactions", _clean_label_text(label.get("drug_interactions"), 16000)),
            ("contraindications", _clean_label_text(label.get("contraindications"), 16000)),
            ("pregnancy", _clean_label_text(label.get("pregnancy"), 16000) or fallback_preg),
            (
                "lactation",
                _clean_label_text(label.get("lactation"), 16000)
                or _clean_label_text(label.get("nursing_mothers"), 16000)
                or fallback_preg,
            ),
            ("pediatric", _clean_label_text(label.get("pediatric_use"), 16000)),
            ("geriatric", _clean_label_text(label.get("geriatric_use"), 16000)),
        )
        if v
    }
    symptom_matches = _match_symptoms_against_text(
        symptoms,
        [
            boxed,
            warnings,
            adverse,
            contraindications,
            full_sections.get("warnings"),
            full_sections.get("adverse_reactions"),
        ],
        faers,
    )
    recalls = _fetch_recalls(ingredients or [med], cache)
    shortages = _fetch_shortages(ingredients or [med], cache)
    return {
        "normalized": norm,
        "boxed_warning": boxed,
        "warnings_excerpt": warnings,
        "full_label_sections": full_sections,
        "special_populations": _special_populations(label),
        "organ_impairment": _extract_organ_impairment(label),
        "recalls": recalls,
        "shortages": shortages,
        "drug_classes": drug_classes,
        "atc_codes": atc_codes,
        "pgx_guidance": pgx_guidance,
        "faers_top_reactions": faers,
        "symptom_label_matches": symptom_matches,
        "faers_caveat": FAERS_CAVEAT,
        "queried_symptoms": symptoms,
    }


def _trials(
    condition: str | None,
    intervention: str | None,
    limit: int,
    cache: LiteCache,
    status_fallback: bool = True,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"filter.overallStatus": "RECRUITING", "pageSize": limit}
    if condition:
        params["query.cond"] = condition
    if intervention:
        params["query.intr"] = intervention
    data = _http_get_json("https://clinicaltrials.gov/api/v2/studies", params, cache)
    if data is not None and not data.get("studies") and status_fallback:
        # Established generics often have no recruiting studies: show active/completed ones.
        fb_params = {**params, "filter.overallStatus": CTGOV_FALLBACK_STATUSES}
        fb = _http_get_json("https://clinicaltrials.gov/api/v2/studies", fb_params, cache)
        if fb is not None:
            data = fb
    out: list[dict[str, Any]] = []
    for s in (data or {}).get("studies") or []:
        ps = s.get("protocolSection") or {}
        ident = ps.get("identificationModule") or {}
        nct = ident.get("nctId")
        if nct:
            design = ps.get("designModule") or {}
            elig = ps.get("eligibilityModule") or {}
            out.append(
                {
                    "nct_id": nct,
                    "title": ident.get("briefTitle") or nct,
                    "status": (ps.get("statusModule") or {}).get("overallStatus"),
                    "phases": design.get("phases") or [],
                    "study_type": design.get("studyType"),
                    "sex": elig.get("sex"),
                    "min_age": elig.get("minimumAge"),
                    "max_age": elig.get("maximumAge"),
                    "url": f"https://clinicaltrials.gov/study/{nct}",
                }
            )
    return out


def parse_pubmed_efetch_xml(xml_text: str | None, max_chars: int = 1800) -> dict[str, str]:
    if not xml_text or not xml_text.lstrip().startswith("<"):
        return {}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return {}
    abstracts: dict[str, str] = {}
    for article in root.findall(".//PubmedArticle"):
        pmid_el = article.find(".//MedlineCitation/PMID")
        pmid = (pmid_el.text or "").strip() if pmid_el is not None else ""
        if not pmid:
            continue
        sections: list[str] = []
        for ab in article.findall(".//Abstract/AbstractText"):
            body = " ".join("".join(ab.itertext()).split()).strip()
            if not body:
                continue
            label = (ab.attrib.get("Label") or "").strip()
            sections.append(f"{label}: {body}" if label else body)
        if sections:
            combined = "\n".join(sections)
            abstracts[pmid] = (
                _truncate_word_boundary(combined, max_chars)
                if len(combined) > max_chars
                else combined
            )
    return abstracts


def _pubmed(
    query: str,
    limit: int,
    cache: LiteCache,
    include_abstracts: bool = False,
) -> list[dict[str, Any]]:
    es = _http_get_json(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
        {
            "db": "pubmed",
            "term": query,
            "retmax": limit,
            "sort": "relevance",
            "retmode": "json",
            **_ncbi_identity(),
        },
        cache,
    )
    ids = (es or {}).get("esearchresult", {}).get("idlist") or []
    if not ids:
        return []
    sm = _http_get_json(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
        {
            "db": "pubmed",
            "id": ",".join(ids),
            "retmode": "json",
            **_ncbi_identity(),
        },
        cache,
    )
    abstracts: dict[str, str] = {}
    if include_abstracts:
        xml_text = _http_get_text(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
            {
                "db": "pubmed",
                "id": ",".join(ids),
                "retmode": "xml",
                **_ncbi_identity(),
            },
            cache,
        )
        abstracts = parse_pubmed_efetch_xml(xml_text)
    res = (sm or {}).get("result") or {}
    out: list[dict[str, Any]] = []
    for pmid in ids:
        item = res.get(pmid)
        if isinstance(item, dict):
            pub_types = [str(pt) for pt in (item.get("pubtype") or [])]
            ev_level, retracted = classify_pubmed_evidence(pub_types)
            out.append(
                {
                    "pmid": pmid,
                    "title": str(item.get("title") or "").rstrip("."),
                    "abstract": abstracts.get(pmid),
                    "journal": item.get("source"),
                    "pub_date": item.get("pubdate"),
                    "pub_types": pub_types,
                    "evidence_level": ev_level,
                    "is_retracted": retracted,
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                }
            )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="MediSense Zero-Dependency Skill CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rf = sub.add_parser("red-flags")
    p_rf.add_argument("--symptoms", default="")
    p_rf.add_argument("--context", default="")

    p_br = sub.add_parser("brief")
    p_br.add_argument("--medications", default="")
    p_br.add_argument("--symptoms", default="")
    p_br.add_argument("--condition", default="")
    p_br.add_argument("--context", default="")
    p_br.add_argument("--limit", type=int, default=4)

    p_vc = sub.add_parser("verify-citations")
    p_vc.add_argument("--registry-json", required=True)
    src = p_vc.add_mutually_exclusive_group(required=True)
    src.add_argument("--text-file", help="Path to the draft, or '-' to read it from stdin")
    src.add_argument("--text", help="Draft text passed inline")
    p_vc.add_argument("--no-disclaimer-check", action="store_true")

    args = parser.parse_args()
    if args.cmd == "red-flags":
        syms = [s.strip() for s in args.symptoms.split(",") if s.strip()]
        print(json.dumps(run_red_flags(syms, args.context), indent=2))
        return 0

    if args.cmd == "verify-citations":
        reg = json.loads(args.registry_json)
        if args.text is not None:
            txt = args.text
        elif args.text_file == "-":
            txt = sys.stdin.read()
        else:
            txt = Path(args.text_file).read_text(encoding="utf-8")
        res = verify_citations(txt, reg, require_disclaimer=not args.no_disclaimer_check)
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1

    if args.cmd == "brief":
        cache = LiteCache()
        meds = [m.strip() for m in args.medications.split(",") if m.strip()]
        syms = [s.strip() for s in args.symptoms.split(",") if s.strip()]
        cond = args.condition.strip() or None
        rf = run_red_flags(syms, args.context)
        drugs = [_drug_safety(m, syms, cache) for m in meds]
        # Every entered medication (and every combination ingredient) feeds the trial and
        # literature lookups, not just the first one.
        norm_meds = list(
            dict.fromkeys(
                ing
                for d in drugs
                for ing in split_ingredients(
                    d["normalized"].get("ingredient") or d["normalized"].get("query")
                )
            )
        )
        query_meds = norm_meds[:MAX_EVIDENCE_QUERY_TERMS]
        trial_cond = cond or (", ".join(syms[:3]) if syms else None)
        trials: list[dict[str, Any]] = []
        if cond or query_meds or syms:
            trial_groups = [
                _trials(trial_cond, intr, args.limit, cache) for intr in (query_meds or [None])
            ]
            trials = _interleave_unique(trial_groups, "nct_id", args.limit)

        pubmed_queries: list[tuple[str, str]] = []
        for med in query_meds or [None]:
            terms = [x for x in [cond, med, *syms[:1]] if x]
            if terms:
                q = " AND ".join(f'"{t}"' for t in terms[:2])
                if q not in {pq for pq, _ in pubmed_queries}:
                    pubmed_queries.append((q, terms[0]))
        article_groups = [
            _pubmed(q, args.limit, cache, include_abstracts=True) for q, _ in pubmed_queries
        ]
        if pubmed_queries and not any(article_groups):
            fallback = f'"{pubmed_queries[0][1]}"'
            if fallback not in {pq for pq, _ in pubmed_queries}:
                article_groups.append(_pubmed(fallback, args.limit, cache, include_abstracts=True))
        articles = _interleave_unique(article_groups, "pmid", args.limit)

        reg: list[str] = []
        for d in drugs:
            if d["normalized"].get("rxcui"):
                reg.append(f"RxCUI:{d['normalized']['rxcui']}")
            for g in d.get("pgx_guidance") or []:
                for pmid in g.get("citations") or []:
                    if str(pmid).isdigit():
                        reg.append(f"PMID:{pmid}")
        for t in trials:
            reg.append(t["nct_id"])
        for a in articles:
            reg.append(f"PMID:{a['pmid']}")
        reg = list(dict.fromkeys(reg))

        print(
            json.dumps(
                {
                    "red_flag_screening": rf,
                    "drug_safety": drugs,
                    "clinical_trials": trials,
                    "pubmed_articles": articles,
                    "verified_citation_registry": reg,
                    "disclaimer": MANDATORY_DISCLAIMER,
                },
                indent=2,
            )
        )
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
