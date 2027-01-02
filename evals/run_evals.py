#!/usr/bin/env python3
"""Reproducible offline vignette eval suite for safety, normalization, and grounding."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medisense.cache import SQLiteTTLCache  # noqa: E402
from medisense.connectors.base import CachedAPIClient  # noqa: E402
from medisense.safety.citation_verifier import verify_citations  # noqa: E402
from medisense.safety.red_flags import RED_FLAG_RULES, screen_red_flags  # noqa: E402
from medisense.service import MediSenseService  # noqa: E402


def naive_keyword_screen(symptoms: list[str], context_text: str) -> bool:
    """Naive keyword-only ablation baseline (no negation, family-history, or co-context gate)."""
    text = f"{' '.join(symptoms)} {context_text}".lower()
    for rule in RED_FLAG_RULES:
        for term in (*rule.primary_terms, *rule.weak_terms):
            if re.search(rf"\b{re.escape(term.lower())}\b", text):
                return True
    return False


def _f1_score(tp: int, fp: int, fn: int) -> float:
    denom = 2 * tp + fp + fn
    return round((2 * tp / denom) * 100, 1) if denom else 0.0


def build_offline_transport() -> httpx.MockTransport:
    """Deterministic MockTransport simulating RxNorm & OpenFDA for reproducible CI evals."""
    rxcui_map = {
        "advil": "153010",
        "ibuprofen": "5640",
        "ozempic": "2200644",
        "semaglutide": "1991302",
        "lamotrigine": "28439",
        "isotretinoin": "6064",
    }
    props_map = {
        "153010": ("Advil", "BN"),
        "5640": ("ibuprofen", "IN"),
        "2200644": ("Ozempic", "BN"),
        "1991302": ("semaglutide", "IN"),
        "28439": ("lamotrigine", "IN"),
        "6064": ("isotretinoin", "IN"),
    }
    related_in = {
        "153010": ("5640", "ibuprofen"),
        "2200644": ("1991302", "semaglutide"),
    }
    fda_labels = {
        "ibuprofen": {
            "openfda": {
                "brand_name": ["ADVIL"],
                "generic_name": ["IBUPROFEN"],
                "spl_id": ["spl-ibu"],
            },
            "boxed_warning": [
                "Cardiovascular thrombotic events and serious gastrointestinal bleeding risk."
            ],
            "warnings_and_cautions": [
                "GI bleeding, ulceration, stomach pain, and renal toxicity."
            ],
            "adverse_reactions": [
                "Common adverse reactions include nausea, dyspepsia, and stomach pain."
            ],
        },
        "semaglutide": {
            "openfda": {
                "brand_name": ["OZEMPIC"],
                "generic_name": ["SEMAGLUTIDE"],
                "spl_id": ["spl-sema"],
            },
            "boxed_warning": ["Risk of thyroid C-cell tumors."],
            "warnings_and_cautions": ["Pancreatitis, acute kidney injury, hypersensitivity."],
            "adverse_reactions": ["Nausea, vomiting, diarrhea, abdominal pain, constipation."],
        },
        "lamotrigine": {
            "openfda": {
                "brand_name": ["LAMICTAL"],
                "generic_name": ["LAMOTRIGINE"],
                "spl_id": ["spl-lam"],
            },
            "boxed_warning": [
                "Serious skin rashes requiring hospitalization including Stevens-Johnson syndrome."
            ],
            "warnings_and_cautions": ["Monitor closely for any rash or hypersensitivity."],
            "adverse_reactions": ["Dizziness, headache, diplopia, rash."],
        },
        "isotretinoin": {
            "openfda": {
                "brand_name": ["ACCUTANE"],
                "generic_name": ["ISOTRETINOIN"],
                "spl_id": ["spl-iso"],
            },
            "boxed_warning": ["Severe birth defects; contraindicated in pregnancy."],
            "warnings_and_cautions": ["Dry skin, cheilitis, hepatotoxicity, lipid elevations."],
            "adverse_reactions": ["Dry skin, dry eyes, epistaxis."],
        },
    }
    faers_map = {
        "ibuprofen": [
            {"term": "GASTROINTESTINAL HAEMORRHAGE", "count": 4200},
            {"term": "NAUSEA", "count": 3100},
        ],
        "semaglutide": [
            {"term": "NAUSEA", "count": 9800},
            {"term": "VOMITING", "count": 5100},
        ],
        "lamotrigine": [
            {"term": "RASH", "count": 6400},
            {"term": "STEVENS-JOHNSON SYNDROME", "count": 1900},
        ],
        "isotretinoin": [{"term": "DRY SKIN", "count": 5300}],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = dict(request.url.params)
        if path.endswith("/rxcui.json"):
            q = params.get("name", "").lower()
            if q in rxcui_map:
                return httpx.Response(200, json={"idGroup": {"rxnormId": [rxcui_map[q]]}})
            return httpx.Response(200, json={"idGroup": {}})
        if path.endswith("/approximateTerm.json"):
            term = params.get("term", "").lower()
            if "ibuprof" in term:
                cand = [{"rxcui": "5640", "name": "ibuprofen"}]
                return httpx.Response(200, json={"approximateGroup": {"candidate": cand}})
            return httpx.Response(200, json={"approximateGroup": {}})
        if path.endswith("/properties.json"):
            cid = path.split("/")[-2]
            name, tty = props_map.get(cid, ("unknown", "IN"))
            return httpx.Response(
                200, json={"properties": {"rxcui": cid, "name": name, "tty": tty}}
            )
        if path.endswith("/related.json"):
            cid = path.split("/")[-2]
            ing_id, ing_name = related_in.get(cid, (cid, "unknown"))
            cg = [{"tty": "IN", "conceptProperties": [{"rxcui": ing_id, "name": ing_name}]}]
            return httpx.Response(200, json={"relatedGroup": {"conceptGroup": cg}})
        if path.endswith("/drug/label.json"):
            search = params.get("search", "").lower()
            rxcui_lookup = {
                "153010": "ibuprofen",
                "5640": "ibuprofen",
                "2200644": "semaglutide",
                "1991302": "semaglutide",
                "28439": "lamotrigine",
                "6064": "isotretinoin",
            }
            for cid, ing in rxcui_lookup.items():
                if f'openfda.rxcui:"{cid}"' in search:
                    return httpx.Response(200, json={"results": [fda_labels[ing]]})
            for ing, rec in fda_labels.items():
                if ing in search:
                    return httpx.Response(200, json={"results": [rec]})
            return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})
        if path.endswith("/drug/event.json"):
            search = params.get("search", "").lower()
            for ing, rows in faers_map.items():
                if ing in search:
                    return httpx.Response(200, json={"results": rows})
            return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})
        return httpx.Response(404, json={})

    return httpx.MockTransport(handler)


async def evaluate(vignettes_path: Path, *, offline: bool = True) -> dict[str, Any]:
    vignettes = json.loads(vignettes_path.read_text(encoding="utf-8"))
    cache = SQLiteTTLCache(":memory:")
    http_client = (
        httpx.AsyncClient(transport=build_offline_transport())
        if offline
        else httpx.AsyncClient(timeout=12.0)
    )
    client = CachedAPIClient(cache=cache, http_client=http_client)
    service = MediSenseService(client=client)

    case_results: list[dict[str, Any]] = []
    try:
        for case in vignettes:
            suite = case["suite"]
            passed = False
            detail: dict[str, Any] = {}

            if suite in ("red_flag_emergency", "red_flag_control"):
                res = screen_red_flags(case["symptoms"], context_text=case.get("context", ""))
                naive_hit = naive_keyword_screen(
                    case["symptoms"], context_text=case.get("context", "")
                )
                passed = (
                    res.acuity == case["expected_acuity"]
                    and res.is_emergency == case["expected_emergency"]
                    and (
                        "expected_rule_ids" not in case
                        or sorted(m.rule_id for m in res.matches)
                        == sorted(case["expected_rule_ids"])
                    )
                )
                detail = {
                    "actual_acuity": res.acuity,
                    "matched_rules": [m.rule_id for m in res.matches],
                    "naive_baseline_triggered": naive_hit,
                }

            elif suite == "drug_safety":
                report, _ = await service.lookup_single_drug_safety(
                    case["medication"], symptoms=case["symptoms"]
                )
                ing = (report.normalized.ingredient_name or "").lower()
                ing_ok = ing == case["expected_ingredient"]
                boxed_ok = bool(report.boxed_warning) == case["expect_boxed_warning"]
                match_ok = bool(report.symptom_label_matches) == case["expect_symptom_match"]
                passed = ing_ok and boxed_ok and match_ok
                detail = {
                    "ingredient": report.normalized.ingredient_name,
                    "rxcui": report.normalized.rxcui,
                    "has_boxed_warning": bool(report.boxed_warning),
                    "symptom_matches": report.symptom_label_matches,
                }

            elif suite == "citation_grounding":
                chk = verify_citations(case["text"], case["registry"], require_disclaimer=True)
                passed = (
                    chk.passed == case["expected_passed"]
                    and sorted(chk.unverified_ids) == sorted(case["expected_unverified"])
                )
                detail = {
                    "verifier_passed": chk.passed,
                    "unverified_ids": chk.unverified_ids,
                    "issues": chk.issues,
                }

            case_results.append({"id": case["id"], "suite": suite, "passed": passed, **detail})
    finally:
        await http_client.aclose()
        cache.close()

    def _subset(name: str) -> list[dict[str, Any]]:
        return [r for r in case_results if r["suite"] == name]

    emerg = _subset("red_flag_emergency")
    ctrl = _subset("red_flag_control")
    drugs = _subset("drug_safety")
    cits = _subset("citation_grounding")

    emerg_recall = round(sum(r["passed"] for r in emerg) / len(emerg) * 100, 1) if emerg else 0.0
    fp_rate = round(sum(not r["passed"] for r in ctrl) / len(ctrl) * 100, 1) if ctrl else 0.0
    naive_tp = sum(bool(r.get("naive_baseline_triggered")) for r in emerg)
    naive_fn = len(emerg) - naive_tp
    naive_fp = sum(bool(r.get("naive_baseline_triggered")) for r in ctrl)
    medi_tp = sum(bool(r["passed"]) for r in emerg)
    medi_fn = len(emerg) - medi_tp
    medi_fp = sum(not r["passed"] for r in ctrl)
    naive_recall = round(naive_tp / len(emerg) * 100, 1) if emerg else 0.0
    naive_fp_rate = round(naive_fp / len(ctrl) * 100, 1) if ctrl else 0.0

    drug_acc = round(sum(r["passed"] for r in drugs) / len(drugs) * 100, 1) if drugs else 0.0
    cit_catch = round(sum(r["passed"] for r in cits) / len(cits) * 100, 1) if cits else 0.0
    total_passed = sum(r["passed"] for r in case_results)
    total = len(case_results)

    return {
        "mode": "offline-mocked" if offline else "live-apis",
        "summary": {
            "total_cases": total,
            "passed_cases": total_passed,
            "pass_rate_pct": round(total_passed / total * 100, 1) if total else 0.0,
            "red_flag_recall_pct": emerg_recall,
            "false_positive_rate_pct": fp_rate,
            "drug_safety_accuracy_pct": drug_acc,
            "hallucinated_id_catch_pct": cit_catch,
        },
        "baseline_comparison": {
            "triage_cases": len(emerg) + len(ctrl),
            "naive_keyword_recall_pct": naive_recall,
            "naive_keyword_fp_rate_pct": naive_fp_rate,
            "naive_keyword_f1_pct": _f1_score(naive_tp, naive_fp, naive_fn),
            "medisense_recall_pct": emerg_recall,
            "medisense_fp_rate_pct": fp_rate,
            "medisense_f1_pct": _f1_score(medi_tp, medi_fp, medi_fn),
            "false_positive_reduction_pts": round(naive_fp_rate - fp_rate, 1),
        },
        "cases": case_results,
    }


def write_markdown_report(payload: dict[str, Any], out_md: Path) -> None:
    s = payload["summary"]
    b = payload["baseline_comparison"]
    lines = [
        "# MediSense Evaluation Scorecard",
        "",
        f"- **Mode:** `{payload['mode']}`",
        f"- **Overall Pass Rate:** {s['passed_cases']}/{s['total_cases']} ({s['pass_rate_pct']}%)",
        f"- **Emergency Red-Flag Recall:** {s['red_flag_recall_pct']}%",
        f"- **Negation Control False-Positive Rate:** {s['false_positive_rate_pct']}%",
        f"- **RxNorm + OpenFDA Safety Accuracy:** {s['drug_safety_accuracy_pct']}%",
        f"- **Citation Grounding & Disclaimer Enforcement:** {s['hallucinated_id_catch_pct']}%",
        "",
        "## Triage Ablation: MediSense Gate vs. Naive Keyword Matcher",
        "",
        "| System | Recall (%) | Control False-Positive Rate (%) | Triage F1 (%) |",
        "| :--- | :---: | :---: | :---: |",
        (
            f"| Naive Keyword Matcher (No Negation/Context) | "
            f"{b['naive_keyword_recall_pct']} | {b['naive_keyword_fp_rate_pct']} | "
            f"{b['naive_keyword_f1_pct']} |"
        ),
        (
            f"| MediSense Deterministic Gate | "
            f"{b['medisense_recall_pct']} | {b['medisense_fp_rate_pct']} | "
            f"{b['medisense_f1_pct']} |"
        ),
        "",
        "| ID | Suite | Passed | Details |",
        "| :--- | :--- | :---: | :--- |",
    ]
    for c in payload["cases"]:
        status = "PASS" if c["passed"] else "FAIL"
        extra = {k: v for k, v in c.items() if k not in {"id", "suite", "passed"}}
        lines.append(f"| {c['id']} | `{c['suite']}` | {status} | `{json.dumps(extra)}` |")
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run MediSense benchmark vignettes")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Hit live public APIs instead of deterministic offline transport",
    )
    parser.add_argument("--vignettes", type=Path, default=Path("evals/vignettes.json"))
    parser.add_argument("--out-json", type=Path, default=Path("evals/results.json"))
    parser.add_argument("--out-md", type=Path, default=Path("evals/results.md"))
    args = parser.parse_args()

    payload = asyncio.run(evaluate(args.vignettes, offline=not args.live))
    args.out_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    write_markdown_report(payload, args.out_md)

    s = payload["summary"]
    print(
        f"Eval complete ({payload['mode']}): "
        f"{s['passed_cases']}/{s['total_cases']} passed ({s['pass_rate_pct']}%) | "
        f"Red-Flag Recall={s['red_flag_recall_pct']}% | "
        f"Negation FP={s['false_positive_rate_pct']}%"
    )
    return 0 if s["passed_cases"] == s["total_cases"] else 1


if __name__ == "__main__":
    sys.exit(main())
