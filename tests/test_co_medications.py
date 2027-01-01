"""Co-entered medication cross-checks against full FDA interaction/contraindication text."""

import httpx

from medisense.cache import SQLiteTTLCache
from medisense.connectors.base import CachedAPIClient, HostRateLimiter
from medisense.service import MediSenseService

FILLER = "Monitor INR closely when starting or stopping any medicine. " * 12  # > 550 chars

LABELS = {
    "11289": {  # warfarin
        "openfda": {"brand_name": ["COUMADIN"], "generic_name": ["WARFARIN SODIUM"]},
        "drug_interactions": [
            f"<p>7 DRUG INTERACTIONS {FILLER}</p><p>Concomitant use of NSAIDs such as "
            "<b>ibuprofen</b>&nbsp;increases the risk of serious bleeding.</p>"
        ],
        "contraindications": ["Pregnancy, except in women with mechanical heart valves."],
    },
    "5640": {  # ibuprofen
        "openfda": {"brand_name": ["ADVIL"], "generic_name": ["IBUPROFEN"]},
        "drug_interactions": ["Anticoagulants (e.g., warfarin): increased bleeding risk."],
        "contraindications": ["Known hypersensitivity to ibuprofen."],
    },
    "4493": {  # fluoxetine
        "openfda": {"brand_name": ["PROZAC"], "generic_name": ["FLUOXETINE"]},
        "drug_interactions": ["Serotonergic drugs increase the risk of serotonin syndrome."],
        "contraindications": ["Use with MAOIs, pimozide or thioridazine is contraindicated."],
    },
    "10689": {  # tramadol
        "openfda": {"brand_name": ["ULTRAM"], "generic_name": ["TRAMADOL"]},
        "drug_interactions": [
            "Serotonergic drugs (e.g., SSRIs such as fluoxetine) may cause serotonin syndrome."
        ],
        "contraindications": ["Significant respiratory depression."],
    },
}
RXCUI = {"warfarin": "11289", "ibuprofen": "5640", "fluoxetine": "4493", "tramadol": "10689"}


def _handler(request: httpx.Request) -> httpx.Response:
    path, params = request.url.path, request.url.params
    if path.endswith("/rxcui.json"):
        rid = RXCUI.get(params.get("name", "").lower())
        return httpx.Response(200, json={"idGroup": {"rxnormId": [rid] if rid else []}})
    if path.endswith("/properties.json"):
        cid = path.split("/")[-2]
        name = next(k for k, v in RXCUI.items() if v == cid)
        return httpx.Response(200, json={"properties": {"rxcui": cid, "name": name, "tty": "IN"}})
    if path.endswith("/drug/label.json"):
        search = params.get("search", "")
        for cid, label in LABELS.items():
            if f'openfda.rxcui:"{cid}"' == search:
                return httpx.Response(200, json={"results": [label]})
        return httpx.Response(404, json={})
    if path.endswith("/esearch.fcgi"):
        return httpx.Response(200, json={"esearchresult": {"idlist": []}})
    if path.endswith("/api/v2/studies"):
        return httpx.Response(200, json={"studies": []})
    return httpx.Response(404, json={})


async def _brief(meds: list[str]):
    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as hc:
        svc = MediSenseService(
            CachedAPIClient(
                cache=SQLiteTTLCache(":memory:"), http_client=hc, rate_limiter=HostRateLimiter()
            )
        )
        return await svc.build_evidence_brief(medications=meds)


async def test_mentions_found_beyond_display_clip_in_both_directions() -> None:
    brief = await _brief(["warfarin", "ibuprofen"])
    warfarin, ibuprofen = brief.drug_safety_reports

    # The ibuprofen mention sits after the ~550-char display summary.
    assert "ibuprofen" not in (warfarin.drug_interactions_summary or "").lower()
    [m] = warfarin.co_medication_mentions
    assert (m.label_drug, m.mentioned_drug) == ("warfarin", "ibuprofen")
    assert m.section == "drug_interactions"
    assert m.excerpt == (
        "Concomitant use of NSAIDs such as ibuprofen increases the risk of serious bleeding."
    )

    [back] = ibuprofen.co_medication_mentions
    assert (back.mentioned_drug, back.matched_term) == ("warfarin", "warfarin")
    assert any(
        "FDA label for warfarin mentions ibuprofen" in q and "pharmacist" in q
        for q in brief.clinician_questions
    )
    # Never serialized: the private full-text sections stay out of the API payload.
    assert "_label_sections" not in warfarin.model_dump()


async def test_serotonergic_pair_and_no_false_mentions_for_unrelated_drugs() -> None:
    brief = await _brief(["fluoxetine", "tramadol"])
    fluoxetine, tramadol = brief.drug_safety_reports
    assert fluoxetine.co_medication_mentions == []  # label names the class, not tramadol
    assert [m.mentioned_drug for m in tramadol.co_medication_mentions] == ["fluoxetine"]

    single = await _brief(["warfarin"])
    assert single.drug_safety_reports[0].co_medication_mentions == []


def test_cyp450_enzyme_matching_and_self_role_suppression() -> None:
    from medisense.safety.co_medications import find_co_medication_mentions
    from medisense.schemas import FDADrugSafetyReport, NormalizedDrug

    def _rep(
        name: str, classes: list[str] | None = None, atc: list[str] | None = None
    ) -> FDADrugSafetyReport:
        kwargs = {
            "query": name,
            "normalized": NormalizedDrug(
                query=name, rxcui="1", canonical_name=name, ingredient_name=name, match_type="exact"
            ),
            "drug_classes": classes or [],
        }
        if atc is not None:
            kwargs["atc_codes"] = atc
        return FDADrugSafetyReport(**kwargs)

    # 1. Dynamic RxClass FDASPL CYP2C19 MOA tag matches clopidogrel's label warning
    [clop_m, omep_m] = find_co_medication_mentions(
        [
            _rep("clopidogrel"),
            _rep("omeprazole", ["Proton Pump Inhibitor", "Cytochrome P450 2C19 Inhibitors"]),
        ],
        [
            {
                "drug_interactions": (
                    "Avoid concomitant use of clopidogrel with strong or moderate "
                    "CYP2C19 inhibitors."
                ),
                "contraindications": "",
            },
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    assert len(clop_m) == 1
    assert clop_m[0].match_type == "enzyme"
    assert clop_m[0].matched_term == "CYP2C19 inhibitor"
    assert clop_m[0].mentioned_drug == "omeprazole"
    assert omep_m == []

    # 2. Bidirectional CYP2D6 inhibitor <-> substrate (tramadol + fluoxetine)
    [tram_m, flu_m] = find_co_medication_mentions(
        [_rep("tramadol"), _rep("fluoxetine", ["Serotonin Reuptake Inhibitor"])],
        [
            {
                "drug_interactions": (
                    "The concomitant use of tramadol and CYP2D6 inhibitors may reduce "
                    "analgesic efficacy."
                ),
                "contraindications": "",
            },
            {
                "drug_interactions": (
                    "Drugs metabolized by CYP2D6: Fluoxetine is a potent inhibitor of CYP2D6."
                ),
                "contraindications": "",
            },
        ],
    )
    assert [(m.match_type, m.matched_term, m.mentioned_drug) for m in tram_m] == [
        ("enzyme", "CYP2D6 inhibitor", "fluoxetine")
    ]
    assert [(m.match_type, m.matched_term, m.mentioned_drug) for m in flu_m] == [
        ("enzyme", "CYP2D6 substrate", "tramadol")
    ]

    # 3. Inducer matching: warfarin + rifampin ("inhibitors and inducers of CYP2C9")
    [warf_m, _] = find_co_medication_mentions(
        [_rep("warfarin"), _rep("rifampin")],
        [
            {
                "drug_interactions": (
                    "Concomitant use of inhibitors and inducers of CYP2C9, 1A2, or 3A4 "
                    "can alter warfarin exposure."
                ),
                "contraindications": "",
            },
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    assert [(m.match_type, m.matched_term) for m in warf_m] == [("enzyme", "CYP2C9 inducer")]

    # 4. Self-role suppression: two CYP3A4 substrates or two CYP2D6 inhibitors do not false-trigger
    [simv_m, atorv_m] = find_co_medication_mentions(
        [_rep("simvastatin"), _rep("atorvastatin")],
        [
            {"drug_interactions": "Simvastatin is a substrate of CYP3A4.", "contraindications": ""},
            {"drug_interactions": "Atorvastatin is a CYP3A4 substrate.", "contraindications": ""},
        ],
    )
    assert simv_m == [] and atorv_m == []

    [flu2_m, parox_m] = find_co_medication_mentions(
        [_rep("fluoxetine"), _rep("paroxetine")],
        [
            {
                "drug_interactions": "Fluoxetine is a potent inhibitor of CYP2D6.",
                "contraindications": "",
            },
            {
                "drug_interactions": "Paroxetine is a strong CYP2D6 inhibitor.",
                "contraindications": "",
            },
        ],
    )
    assert flu2_m == [] and parox_m == []

    # 5. Split SSRI alias: ATC N06AB matches SSRI warnings; bare FDASPL SRI (e.g., trazodone)
    # matches serotonergic warnings without mislabeling SARIs as SSRIs.
    [ibu_flu_m, _] = find_co_medication_mentions(
        [
            _rep("ibuprofen"),
            _rep(
                "fluoxetine",
                ["Serotonin Reuptake Inhibitor"],
                ["N06AB (Selective serotonin reuptake inhibitors)"],
            ),
        ],
        [
            {
                "drug_interactions": "Concomitant use of SSRIs increases GI bleeding risk.",
                "contraindications": "",
            },
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    assert [(m.match_type, m.matched_term) for m in ibu_flu_m] == [("class", "ssris")]

    [ibu_traz_m, _] = find_co_medication_mentions(
        [
            _rep("ibuprofen"),
            _rep(
                "trazodone",
                ["Serotonin Reuptake Inhibitor"],
                ["N06AX (Other antidepressants)"],
            ),
        ],
        [
            {
                "drug_interactions": "Concomitant use of SSRIs increases GI bleeding risk.",
                "contraindications": "",
            },
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    assert ibu_traz_m == []

    [tram_traz_m, _] = find_co_medication_mentions(
        [
            _rep("tramadol"),
            _rep(
                "trazodone",
                ["Serotonin Reuptake Inhibitor"],
                ["N06AX (Other antidepressants)"],
            ),
        ],
        [
            {
                "drug_interactions": "Serotonergic drugs increase the risk of serotonin syndrome.",
                "contraindications": "",
            },
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    assert [(m.match_type, m.matched_term) for m in tram_traz_m] == [("class", "serotonergic")]

    # 6. Cyclosporine is a CYP3A4 inhibitor (weak) and substrate; nirmatrelvir is not an inhibitor.
    from medisense.connectors.text_utils import extract_cyp_roles

    assert ("CYP3A4", "inhibitor") in extract_cyp_roles(["cyclosporine"])
    assert ("CYP3A4", "substrate") in extract_cyp_roles(["cyclosporine"])
    assert ("CYP3A4", "inhibitor") not in extract_cyp_roles(["nirmatrelvir"])
    assert ("CYP3A4", "inhibitor") in extract_cyp_roles(["ritonavir"])

    [simv_cyc_m, _] = find_co_medication_mentions(
        [_rep("simvastatin"), _rep("cyclosporine")],
        [
            {
                "drug_interactions": (
                    "Simvastatin is a substrate of CYP3A4. Avoid strong CYP3A4 inhibitors."
                ),
                "contraindications": "",
            },
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    assert [(m.match_type, m.matched_term, m.mentioned_drug) for m in simv_cyc_m] == [
        ("enzyme", "CYP3A4 inhibitor", "cyclosporine")
    ]

    # 7. Enzyme clinician question formatting in MediSenseService
    from medisense.service import _build_clinician_questions

    tram_report = _rep("tramadol")
    tram_report.co_medication_mentions = tram_m
    questions = _build_clinician_questions([], [tram_report], is_emergency=False)
    assert any(
        "CYP450 metabolic enzyme role 'CYP2D6 inhibitor'" in q and "fluoxetine" in q
        for q in questions
    )
