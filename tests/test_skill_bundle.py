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

