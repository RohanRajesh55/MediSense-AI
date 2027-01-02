"""Tests for the zero-dependency SKILL.md bundle, validator, and ZIP packager."""

import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skills" / "medisense-evidence-brief"
LITE_CLI = SKILL_DIR / "scripts" / "medisense_lite.py"
VALIDATOR = ROOT / "scripts" / "validate_skill.py"


def test_skill_validator_passes_and_builds_zip(tmp_path) -> None:
    out_zip = tmp_path / "medisense-evidence-brief.zip"
    proc = subprocess.run(
        [
            sys.executable,
            str(VALIDATOR),
            "--skill-dir",
            str(SKILL_DIR),
            "--build-zip",
            str(out_zip),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert out_zip.exists()
    with zipfile.ZipFile(out_zip) as zf:
        names = set(zf.namelist())
        assert "SKILL.md" in names
        assert "references/clinical_guardrails.md" in names
        assert "templates/evidence_brief.md" in names
        assert "scripts/medisense_lite.py" in names


def test_lite_cli_red_flags_and_citation_check(tmp_path) -> None:
    rf = subprocess.run(
        [
            sys.executable,
            str(LITE_CLI),
            "red-flags",
            "--symptoms",
            "chest pain",
            "--context",
            "sweating",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rf_data = json.loads(rf.stdout)
    assert rf_data["is_emergency"] is True
    assert rf_data["acuity"] == "EMERGENCY"

    draft = tmp_path / "draft.md"
    draft.write_text(
        "Citing PMID:38001122. For educational purposes only; not medical advice.",
        encoding="utf-8",
    )
    vc = subprocess.run(
        [
            sys.executable,
            str(LITE_CLI),
            "verify-citations",
            "--registry-json",
            '["PMID:38001122"]',
            "--text-file",
            str(draft),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert vc.returncode == 0
    assert json.loads(vc.stdout)["passed"] is True


def test_lite_cli_matches_core_red_flags_on_eval_vignettes() -> None:
    import importlib.util

    from medisense.safety.red_flags import screen_red_flags

    spec = importlib.util.spec_from_file_location("medisense_lite", LITE_CLI)
    assert spec and spec.loader
    lite = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lite)

    vignettes = json.loads((ROOT / "evals" / "vignettes.json").read_text(encoding="utf-8"))
    for case in vignettes:
        if case["suite"] in {"red_flag_emergency", "red_flag_control"}:
            core = screen_red_flags(case["symptoms"], context_text=case.get("context", ""))
            cli = lite.run_red_flags(case["symptoms"], case.get("context", ""))
            assert cli["acuity"] == core.acuity, case["id"]
            assert cli["is_emergency"] == core.is_emergency, case["id"]
            if "expected_rule_ids" in case:
                assert core.acuity == case["expected_acuity"], case["id"]
                expected = sorted(case["expected_rule_ids"])
                assert sorted(m.rule_id for m in core.matches) == expected, case["id"]
                assert sorted(m["rule_id"] for m in cli["matches"]) == expected, case["id"]


async def test_lite_cli_shares_connector_contract_with_core(
    mock_service, mock_transport, monkeypatch
) -> None:
    """Prevent drift between src/medisense connectors and medisense_lite.py."""
    import importlib.util

    service, _, _ = mock_service
    core_brief = await service.build_evidence_brief(
        symptoms=["stomach pain"],
        medications=["Advil"],
        condition="Osteoarthritis",
    )

    spec = importlib.util.spec_from_file_location("medisense_lite", LITE_CLI)
    assert spec and spec.loader
    lite = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lite)

    transport, _ = mock_transport
    import httpx

    sync_client = httpx.Client(transport=transport)

    def fake_http_get_json(url, params=None, cache=None):
        resp = sync_client.get(url, params=params)
        return resp.json() if resp.status_code == 200 else None

    monkeypatch.setattr(lite, "_http_get_json", fake_http_get_json)

    class _MemCache:
        pass

    lite_drug = lite._drug_safety("Advil", ["stomach pain"], _MemCache())
    lite_trials = lite._trials("Osteoarthritis", "ibuprofen", 4, _MemCache())
    lite_pubmed = lite._pubmed('"Osteoarthritis" AND "ibuprofen"', 4, _MemCache())
    sync_client.close()

    assert lite_drug["normalized"]["rxcui"] == core_brief.drug_safety_reports[0].normalized.rxcui
    assert (
        lite_drug["normalized"]["ingredient"]
        == core_brief.drug_safety_reports[0].normalized.ingredient_name
    )
    assert (
        lite_drug["symptom_label_matches"]
        == core_brief.drug_safety_reports[0].symptom_label_matches
    )
    assert [t["nct_id"] for t in lite_trials] == [t.nct_id for t in core_brief.clinical_trials]
    assert [p["pmid"] for p in lite_pubmed] == [p.pmid for p in core_brief.pubmed_articles]


def test_lite_symptom_matches_require_word_boundaries(monkeypatch) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("medisense_lite", LITE_CLI)
    assert spec and spec.loader
    lite = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lite)

    monkeypatch.setattr(
        lite,
        "_normalize_drug",
        lambda med, cache: {"ingredient": "testmed", "rxcui": "999999"},
    )

    def fake_http_get_json(url, params=None, cache=None):
        if url.endswith("/drug/label.json"):
            label_text = "TRASH, PAINT, STITCH, and GASTRIC; severe stomach__pain and nausea."
            return {"results": [{"warnings": [label_text]}]}
        return {
            "results": [
                {"term": "PAIN IN EXTREMITY", "count": 12},
                {"term": "NAUSEA", "count": 8},
                {"term": "GASTROINTESTINAL HAEMORRHAGE", "count": 3},
            ]
        }

    monkeypatch.setattr(lite, "_http_get_json", fake_http_get_json)
    report = lite._drug_safety(
        "testmed", ["rash", "pain", "itch", "gas", " stomach__pain ", "nausea"], None
    )

    assert report["symptom_label_matches"] == [
        "pain (FDA label & FAERS)",
        "stomach pain (FDA label)",
        "nausea (FDA label & FAERS)",
    ]



def _load_lite():
    import importlib.util

    spec = importlib.util.spec_from_file_location("medisense_lite_ncbi", LITE_CLI)
    assert spec and spec.loader
    lite = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lite)
    return lite


class _FakeResp:
    def __init__(self, payload) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None


def test_lite_retries_429_honoring_retry_after(monkeypatch) -> None:
    import email.message
    import urllib.error

    lite = _load_lite()
    sleeps: list[float] = []
    monkeypatch.setattr(lite.time, "sleep", lambda d: sleeps.append(d))
    calls = {"n": 0}

    def fake_urlopen(req, timeout=0):
        calls["n"] += 1
        if calls["n"] == 1:
            hdrs = email.message.Message()
            hdrs["Retry-After"] = "1"
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", hdrs, None)
        return _FakeResp({"ok": True})

    monkeypatch.setattr(lite.urllib.request, "urlopen", fake_urlopen)
    assert lite._http_get_json("https://api.fda.gov/drug/label.json", {"limit": 1}) == {"ok": True}
    assert calls["n"] == 2
    assert sleeps == [1.0]


def test_lite_paces_ncbi_and_sends_api_key_without_caching_it(monkeypatch) -> None:
    lite = _load_lite()
    monkeypatch.setenv("PUBMED_API_KEY", "SECRET-NCBI-KEY")
    monkeypatch.setenv("PUBMED_EMAIL", "dev@example.org")
    sleeps: list[float] = []
    monkeypatch.setattr(lite.time, "sleep", lambda d: sleeps.append(d))
    urls: list[str] = []

    def fake_urlopen(req, timeout=0):
        urls.append(req.full_url)
        if "esearch" in req.full_url:
            return _FakeResp({"esearchresult": {"idlist": ["38001122"]}})
        return _FakeResp({"result": {"38001122": {"title": "A study.", "source": "J"}}})

    monkeypatch.setattr(lite.urllib.request, "urlopen", fake_urlopen)

    class MemCache:
        def __init__(self) -> None:
            self.keys: list[str] = []

        def get(self, url):
            return None

        def set(self, url, val, ttl=0):
            self.keys.append(url)

    cache = MemCache()
    articles = lite._pubmed('"aspirin"', 3, cache)
    assert [a["pmid"] for a in articles] == ["38001122"]
    assert len(urls) == 2
    assert all("api_key=SECRET-NCBI-KEY" in u and "dev%40example.org" in u for u in urls)
    assert cache.keys and all("SECRET" not in k for k in cache.keys)
    # The second E-utilities call is spaced at the 10 req/s keyed rate.
    assert len(sleeps) == 1 and 0 < sleeps[0] <= lite.NCBI_INTERVAL_WITH_KEY


def _lite_multi_med_fake(seen: list[tuple[str, dict]]):
    rx = {"metformin": "6809", "semaglutide": "1991302", "vicodin": "214181"}
    names = {"6809": "metformin", "1991302": "semaglutide", "214181": "Vicodin"}

    def fake(url, params=None, cache=None):
        params = dict(params or {})
        seen.append((url, params))
        if url.endswith("/rxcui.json"):
            rid = rx.get(str(params.get("name", "")).lower())
            return {"idGroup": {"rxnormId": [rid] if rid else []}}
        if url.endswith("/approximateTerm.json"):
            return {
                "approximateGroup": {
                    "candidate": {
                        "banana bread": [{"rxcui": "891830", "name": "Banana"}],
                        "metformn": [{"rxcui": "6809", "name": "metformin"}],
                    }.get(str(params.get("term", "")).lower(), [])
                }
            }
        if url.endswith("/properties.json"):
            cid = url.split("/")[-2]
            return {"properties": {"name": names[cid], "tty": "BN" if cid == "214181" else "IN"}}
        if url.endswith("/related.json"):
            cps = [{"name": "acetaminophen"}, {"name": "hydrocodone"}]
            return {"relatedGroup": {"conceptGroup": [{"conceptProperties": cps}]}}
        if url.endswith("/api/v2/studies"):
            intr = params.get("query.intr")
            status = params.get("filter.overallStatus")
            if intr == "semaglutide" and status == "RECRUITING":
                return {"studies": []}
            nct = {"metformin": "NCT00000001", "semaglutide": "NCT00000002"}.get(intr)
            if not nct:
                return {"studies": []}
            st = "RECRUITING" if status == "RECRUITING" else "COMPLETED"
            return {
                "studies": [
                    {
                        "protocolSection": {
                            "identificationModule": {"nctId": nct, "briefTitle": intr},
                            "statusModule": {"overallStatus": st},
                        }
                    }
                ]
            }
        if url.endswith("/esearch.fcgi"):
            pmid = "30000001" if "metformin" in params.get("term", "") else "30000002"
            return {"esearchresult": {"idlist": [pmid]}}
        if url.endswith("/esummary.fcgi"):
            ids = params.get("id", "").split(",")
            return {"result": {i: {"title": f"Article {i}", "source": "J"} for i in ids}}
        return None

    return fake


def _run_lite_brief(monkeypatch, capsys, lite, *argv: str) -> dict:
    class _NoCache:
        pass

    monkeypatch.setattr(lite, "LiteCache", _NoCache)
    monkeypatch.setattr(lite, "_http_get_text", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["medisense_lite.py", "brief", *argv])
    assert lite.main() == 0
    return json.loads(capsys.readouterr().out)


def test_lite_brief_queries_every_medication_with_status_fallback(monkeypatch, capsys) -> None:
    lite = _load_lite()
    seen: list[tuple[str, dict]] = []
    monkeypatch.setattr(lite, "_http_get_json", _lite_multi_med_fake(seen))
    out = _run_lite_brief(
        monkeypatch,
        capsys,
        lite,
        "--medications",
        "metformin, semaglutide",
        "--condition",
        "type 2 diabetes",
    )
    trials = {t["nct_id"]: t["status"] for t in out["clinical_trials"]}
    assert trials == {"NCT00000001": "RECRUITING", "NCT00000002": "COMPLETED"}
    assert {a["pmid"] for a in out["pubmed_articles"]} == {"30000001", "30000002"}
    assert {"NCT00000002", "PMID:30000002"} <= set(out["verified_citation_registry"])


def test_lite_combination_ingredients_and_weak_fuzzy_matches(monkeypatch, capsys) -> None:
    lite = _load_lite()
    seen: list[tuple[str, dict]] = []
    monkeypatch.setattr(lite, "_http_get_json", _lite_multi_med_fake(seen))
    out = _run_lite_brief(
        monkeypatch, capsys, lite, "--medications", "Vicodin, banana bread, metformn"
    )
    norms = [d["normalized"] for d in out["drug_safety"]]
    assert norms[0]["ingredient"] == "acetaminophen, hydrocodone"
    assert norms[1]["rxcui"] is None
    assert norms[2]["rxcui"] == "6809"
    label_searches = [p["search"] for u, p in seen if u.endswith("/drug/label.json")]
    assert (
        'openfda.generic_name:"acetaminophen" AND openfda.generic_name:"hydrocodone"'
        in label_searches
    )
    faers = [p["search"] for u, p in seen if u.endswith("/drug/event.json")]
    assert (
        'patient.drug.medicinalproduct:"acetaminophen" AND '
        'patient.drug.medicinalproduct:"hydrocodone"'
    ) in faers
    assert lite.split_ingredients("a / b, a") == ["a", "b"]


def test_lite_special_populations_match_shared_fixture(monkeypatch) -> None:
    lite = _load_lite()
    fixtures = json.loads(
        (ROOT / "tests" / "fixtures" / "openfda_special_populations.json").read_text("utf-8")
    )
    monkeypatch.setattr(
        lite, "_normalize_drug", lambda med, cache: {"ingredient": "testmed", "rxcui": "999999"}
    )
    for case in fixtures:

        def fake(url, params=None, cache=None, _label=case["label"]):
            if url.endswith("/drug/label.json"):
                return {"results": [_label]}
            return {"results": []}

        monkeypatch.setattr(lite, "_http_get_json", fake)
        report = lite._drug_safety("testmed", [], None)
        assert report["special_populations"] == case["expected"], case["id"]


def test_lite_strips_html_headers_and_truncates_on_word_boundaries(monkeypatch) -> None:
    lite = _load_lite()
    monkeypatch.setattr(
        lite, "_normalize_drug", lambda med, cache: {"ingredient": "testmed", "rxcui": "999999"}
    )
    boxed = (
        "<p>BOXED WARNING: <b>RISK OF SERIOUS</b>&nbsp;cardiovascular and gastrointestinal "
        "events.</p><table><tr><td>" + "Nonsteroidal anti-inflammatory drugs increase risk. " * 30
    )

    def fake(url, params=None, cache=None):
        if url.endswith("/drug/label.json"):
            return {"results": [{"boxed_warning": [boxed], "warnings": ["<p>WARNINGS Rash.</p>"]}]}
        return {"results": []}

    monkeypatch.setattr(lite, "_http_get_json", fake)
    report = lite._drug_safety("testmed", [], None)
    text = report["boxed_warning"]
    assert "<" not in text and "&nbsp;" not in text and "BOXED WARNING" not in text
    assert text.startswith("RISK OF SERIOUS cardiovascular")
    assert text.endswith("…") and len(text) <= 700
    assert text[:-1].split(" ")[-1] in "Nonsteroidal anti-inflammatory drugs increase risk.".split()
    assert report["warnings_excerpt"] == "Rash."


def test_lite_uses_fourth_bare_ingredient_label_fallback(monkeypatch) -> None:
    lite = _load_lite()
    monkeypatch.setattr(
        lite, "_normalize_drug", lambda med, cache: {"ingredient": "zzdrug", "rxcui": "1"}
    )
    searches: list[str] = []

    def fake(url, params=None, cache=None):
        if url.endswith("/drug/label.json"):
            searches.append(params["search"])
            if params["search"] == '"zzdrug"':
                return {"results": [{"boxed_warning": ["Found via bare query."]}]}
            return None
        return {"results": []}

    monkeypatch.setattr(lite, "_http_get_json", fake)
    report = lite._drug_safety("ZZBrand", [], None)
    assert searches == [
        'openfda.rxcui:"1"',
        'openfda.generic_name:"zzdrug"',
        'openfda.brand_name:"ZZBrand"',
        '"zzdrug"',
    ]
    assert report["boxed_warning"] == "Found via bare query."


def test_lite_verify_citations_accepts_stdin_and_inline_text() -> None:
    draft = "Citing PMID:38001122. For educational purposes only; not medical advice."
    base = [
        sys.executable,
        str(LITE_CLI),
        "verify-citations",
        "--registry-json",
        '["PMID:38001122"]',
    ]
    piped = subprocess.run(
        [*base, "--text-file", "-"], input=draft, capture_output=True, text=True, check=False
    )
    assert piped.returncode == 0, piped.stderr
    assert json.loads(piped.stdout)["verified_ids"] == ["PMID:38001122"]

    inline = subprocess.run(
        [*base, "--text", "See PMID:99999999. Not medical advice."],
        capture_output=True,
        text=True,
        check=False,
    )
    assert inline.returncode == 1
    assert json.loads(inline.stdout)["unverified_ids"] == ["PMID:99999999"]


def test_lite_research_features_parity(monkeypatch) -> None:
    """Verify FAERS stats, PubMed grading, MedDRA synonyms & RxClass/CPIC in lite CLI."""
    from medisense.connectors.text_utils import classify_pubmed_evidence as core_classify
    from medisense.safety.faers_signals import compute_disproportionality as core_disprop

    lite = _load_lite()
    core_res = core_disprop(4200, 200000, 45000, 20000000)
    lite_res = lite.compute_disproportionality(4200, 200000, 45000, 20000000)
    assert core_res is not None and lite_res is not None
    assert lite_res == core_res

    for ptypes in (
        ["Meta-Analysis"],
        ["Randomized Controlled Trial", "Retracted Publication"],
        ["Case Reports"],
        [],
    ):
        assert lite.classify_pubmed_evidence(ptypes) == core_classify(ptypes)

    matches = lite._match_symptoms_against_text(
        ["heartburn", "emesis", "ankle sprain"],
        ["Common events: dyspepsia."],
        [{"term": "VOMITING", "count": 500}],
    )
    assert matches == ["heartburn [via dyspepsia] (FDA label)", "emesis [via vomiting] (FAERS)"]

    def fake_get(url, params=None, cache=None):
        p = params or {}
        if url.endswith("/rxclass/class/byRxcui.json"):
            if p.get("relaSource") == "ATC":
                return {
                    "rxclassDrugInfoList": {
                        "rxclassDrugInfo": [
                            {
                                "minConcept": {"tty": "MIN"},
                                "rxclassMinConceptItem": {
                                    "classId": "N02AJ",
                                    "className": "Opioids in combination",
                                    "classType": "ATC1-4",
                                },
                            },
                            {
                                "minConcept": {"tty": "IN"},
                                "rxclassMinConceptItem": {
                                    "classId": "M01AE",
                                    "className": "Propionic acid derivatives",
                                    "classType": "ATC1-4",
                                },
                            },
                        ]
                    }
                }
            return {
                "rxclassDrugInfoList": {
                    "rxclassDrugInfo": [
                        {
                            "rxclassMinConceptItem": {
                                "className": "Nonsteroidal Anti-inflammatory Drug [EPC]",
                                "classType": "EPC",
                            }
                        }
                    ]
                }
            }
        if url.endswith("/v1/pair"):
            return [
                {
                    "genesymbol": "CYP2C9",
                    "cpiclevel": "A",
                    "citations": ["28198005"],
                    "guideline": {"name": "Warfarin CPIC", "url": "https://cpicpgx.org"},
                }
            ]
        if url.endswith("/drug/label.json"):
            return {"results": [{"adverse_reactions": ["Nausea and dyspepsia."]}]}
        if url.endswith("/drug/event.json"):
            if not p.get("search") and not p.get("count"):
                return {"meta": {"results": {"total": 20000000}}, "results": [{}]}
            if not p.get("search") and p.get("count"):
                return {"results": [{"term": "NAUSEA", "count": 400000}]}
            if p.get("search") and not p.get("count"):
                return {"meta": {"results": {"total": 200000}}, "results": [{}]}
            return {"results": [{"term": "NAUSEA", "count": 4200}]}
        if url.endswith("/drug/enforcement.json"):
            return {
                "results": [
                    {
                        "recall_number": "D-0100-2026",
                        "classification": "Class II",
                        "status": "Ongoing",
                        "recall_initiation_date": "20260115",
                        "reason_for_recall": "Subpotent extended-release tablet batch.",
                    }
                ]
            }
        if url.endswith("/drug/shortages.json"):
            return {
                "results": [
                    {
                        "generic_name": "Ibuprofen Oral Suspension",
                        "status": "Current",
                        "availability": "Limited Availability",
                        "related_info": "Supply constraints.",
                    }
                ]
            }
        if url.endswith("/esearch.fcgi"):
            return {"esearchresult": {"idlist": ["38001122"]}}
        if url.endswith("/esummary.fcgi"):
            return {
                "result": {
                    "38001122": {
                        "title": "Sample Study.",
                        "source": "NEJM",
                        "pubdate": "2026",
                        "pubtype": ["Randomized Controlled Trial"],
                    }
                }
            }
        return None

    def fake_text(url, params=None, cache=None):
        if url.endswith("/efetch.fcgi"):
            return (
                "<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>38001122</PMID>"
                "<Article><Abstract><AbstractText Label='METHODS'>Randomized trial.</AbstractText>"
                "</Abstract></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"
            )
        return None

    monkeypatch.setattr(
        lite, "_normalize_drug", lambda med, cache: {"ingredient": "ibuprofen", "rxcui": "5640"}
    )
    monkeypatch.setattr(lite, "_http_get_json", fake_get)
    monkeypatch.setattr(lite, "_http_get_text", fake_text)
    report = lite._drug_safety("ibuprofen", ["heartburn"], None)
    assert "Nonsteroidal Anti-inflammatory Drug [EPC]" in report["drug_classes"]
    assert report["atc_codes"] == ["M01AE (Propionic acid derivatives)"]
    assert report["pgx_guidance"][0]["gene"] == "CYP2C9"
    assert report["faers_top_reactions"][0]["prr"] is not None
    assert report["recalls"][0]["classification"] == "Class II"
    assert report["recalls"][0]["status"] == "Ongoing"
    assert report["shortages"][0]["availability"] == "Limited Availability"
    organ = lite._extract_organ_impairment(
        {
            "use_in_specific_populations": [
                "Use with caution in moderate renal impairment (eGFR 30-59 mL/min). "
                "Reduce starting dose by 50% in moderate hepatic impairment."
            ]
        }
    )
    assert any("renal" in s.lower() for s in organ["renal"])
    assert any("hepatic" in s.lower() for s in organ["hepatic"])
    articles = lite._pubmed("ibuprofen", 1, None, include_abstracts=True)
    assert articles[0]["abstract"] == "METHODS: Randomized trial."

