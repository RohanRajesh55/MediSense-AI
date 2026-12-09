#!/usr/bin/env python3
"""Zero-dependency Python 3.10+ stdlib CLI for portable SKILL.md agent sandboxes.

Implements deterministic red-flag screening, citation verification, SQLite TTL
caching, and live RxNorm / OpenFDA / ClinicalTrials.gov v2 / PubMed queries
without requiring any third-party packages.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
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
    r"tiene|tengo|presenta|con|avec|pr[ée]sente)\b",
    re.IGNORECASE,
)
_SENTENCE_SPLIT = re.compile(r"[.;!?\n]")
_CLAUSE_SPLIT = re.compile(
    r"[.;,\n]|\bbut\b|\bhowever\b|\bexcept\b|\bthough\b|\balthough\b|\bwhile\b|"
    r"\bpero\b|\bsin\s+embargo\b|\bmais\b|\bcependant\b|\blekin\b|\bmagar\b",
    re.IGNORECASE,
)

# Post-posed negation (Hindi-English / Hinglish): "chest pain nahi hai", "chest pain bilkul nahin".
_POST_NEGATION = re.compile(r"^\s*(?:[^\s]+\s+){0,2}?(?:nahi|nahin|nahee|nhi|nai)\b", re.IGNORECASE)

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


def _term_unnegated(text: str, term: str) -> bool:
    pat = re.compile(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", re.IGNORECASE)
    for clause in _CLAUSE_SPLIT.split(text):
        for m in pat.finditer(clause):
            if _POST_NEGATION.match(clause[m.end() :]):
                continue
            prefix = clause[: m.start()]
            neg_matches = list(_NEGATION_CUE.finditer(prefix))
            if not neg_matches:
                return True
            after_neg = prefix[neg_matches[-1].end() :]
            if _ASSERTION_BREAK.search(after_neg):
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


def _http_get_json(
    url: str,
    params: dict[str, Any] | None = None,
    cache: LiteCache | None = None,
) -> Any | None:
    clean = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
    public = {k: v for k, v in clean.items() if k not in _SECRET_PARAMS}
    full = f"{url}?{urllib.parse.urlencode(clean)}" if clean else url
    cache_url = f"{url}?{urllib.parse.urlencode(public)}" if public else url
    if cache is not None:
        hit = cache.get(cache_url)
        if hit is not None:
            return None if hit == {"__empty__": True} else hit

    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    for attempt in range(MAX_RETRIES + 1):
        req = urllib.request.Request(full, headers=headers)
        try:
            _pace(url)
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if cache is not None:
                    cache.set(cache_url, data)
                return data
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                if cache is not None:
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


def _normalize_symptom_text(value: str) -> str:
    return re.sub(r"[\s_]+", " ", value).strip().lower()


def _contains_word_phrase(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None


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
        if in_label or in_faers:
            sources = [
                name for name, found in (("FDA label", in_label), ("FAERS", in_faers)) if found
            ]
            matched.append(f"{clean} ({' & '.join(sources)})")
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
    rec = None
    for q in queries:
        label_data = _http_get_json(
            "https://api.fda.gov/drug/label.json",
            {"search": q, "limit": 1},
            cache,
        )
        results = (label_data or {}).get("results") or []
        if results:
            rec = results[0]
            break
    faers_data = _http_get_json(
        "https://api.fda.gov/drug/event.json",
        {
            "search": " AND ".join(
                f'patient.drug.medicinalproduct:"{t}"' for t in (ingredients or [med])
            ),
            "count": "patient.reaction.reactionmeddrapt.exact",
            "limit": 6,
        },
        cache,
    )
    faers = [
        {"term": r["term"], "count": r["count"]}
        for r in (faers_data or {}).get("results") or []
    ]
    boxed = " ".join((rec or {}).get("boxed_warning") or [])[:500] or None
    warn_raw = (rec or {}).get("warnings_and_cautions") or (rec or {}).get("warnings") or []
    warnings = " ".join(warn_raw)[:500] or None
    adverse = " ".join((rec or {}).get("adverse_reactions") or [])[:500] or None
    contraindications = " ".join((rec or {}).get("contraindications") or [])[:500] or None
    symptom_matches = _match_symptoms_against_text(
        symptoms, [boxed, warnings, adverse, contraindications], faers
    )
    return {
        "normalized": norm,
        "boxed_warning": boxed,
        "warnings_excerpt": warnings,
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
            out.append(
                {
                    "nct_id": nct,
                    "title": ident.get("briefTitle") or nct,
                    "status": (ps.get("statusModule") or {}).get("overallStatus"),
                    "phases": (ps.get("designModule") or {}).get("phases") or [],
                    "url": f"https://clinicaltrials.gov/study/{nct}",
                }
            )
    return out


def _pubmed(query: str, limit: int, cache: LiteCache) -> list[dict[str, Any]]:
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
    res = (sm or {}).get("result") or {}
    out: list[dict[str, Any]] = []
    for pmid in ids:
        item = res.get(pmid)
        if isinstance(item, dict):
            out.append(
                {
                    "pmid": pmid,
                    "title": str(item.get("title") or "").rstrip("."),
                    "journal": item.get("source"),
                    "pub_date": item.get("pubdate"),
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
    p_vc.add_argument("--text-file", required=True)
    p_vc.add_argument("--no-disclaimer-check", action="store_true")

    args = parser.parse_args()
    if args.cmd == "red-flags":
        syms = [s.strip() for s in args.symptoms.split(",") if s.strip()]
        print(json.dumps(run_red_flags(syms, args.context), indent=2))
        return 0

    if args.cmd == "verify-citations":
        reg = json.loads(args.registry_json)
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
        article_groups = [_pubmed(q, args.limit, cache) for q, _ in pubmed_queries]
        if pubmed_queries and not any(article_groups):
            fallback = f'"{pubmed_queries[0][1]}"'
            if fallback not in {pq for pq, _ in pubmed_queries}:
                article_groups.append(_pubmed(fallback, args.limit, cache))
        articles = _interleave_unique(article_groups, "pmid", args.limit)

        reg: list[str] = []
        for d in drugs:
            if d["normalized"].get("rxcui"):
                reg.append(f"RxCUI:{d['normalized']['rxcui']}")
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
