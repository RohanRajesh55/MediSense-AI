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
