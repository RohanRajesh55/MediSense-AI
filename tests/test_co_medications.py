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


def _rep(name: str, classes: list[str] | None = None, atc: list[str] | None = None):
    from medisense.schemas import FDADrugSafetyReport, NormalizedDrug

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


def test_cyp450_enzyme_matching_and_self_role_suppression() -> None:
    from medisense.safety.co_medications import find_co_medication_mentions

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


# Label wording below is quoted from the FDA labels the PR reviewer ran against
# (openFDA SPL for simvastatin, clarithromycin, sertraline and mirabegron).
SIMVA_CONTRA = (
    "4 CONTRAINDICATIONS Simvastatin is contraindicated in the following conditions: "
    "Concomitant use of strong CYP3A4 inhibitors (select azole anti-fungals, macrolide "
    "antibiotics, anti-viral medications, and nefazodone)."
)
CLARITHRO_CONTRA = (
    "Concomitant administration of clarithromycin tablets with HMG-CoA reductase inhibitors "
    "(statins) that are extensively metabolized by CYP3A4 (lovastatin or simvastatin) is "
    "contraindicated, due to the increased risk of myopathy, including rhabdomyolysis."
)
SERTRALINE_DDI = (
    "Drugs Metabolized by P450 3A4 - In three separate in vivo interaction studies, sertraline "
    "was co-administered with cytochrome P450 3A4 substrates, terfenadine, carbamazepine, or "
    "cisapride under steady-state conditions. The results of these studies indicated that "
    "sertraline did not increase plasma concentrations of terfenadine, carbamazepine, or "
    "cisapride. These data indicate that sertraline's extent of inhibition of P450 3A4 "
    "activity is not likely to be of clinical significance."
)
MIRABEGRON_CLASSES = [
    "Cytochrome P450 2D6 Inhibitors",
    "beta3-Adrenergic Agonist",
    "Cytochrome P450 3A Inhibitors",
]
MIRABEGRON_ATC = ["G04BD (Drugs for urinary frequency and incontinence)"]


def test_contraindication_strength_qualifier_gates_weak_cyp_inhibitors() -> None:
    """Review defect 1: "strong CYP3A4 inhibitors" must not match a weak CYP3A inhibitor."""
    from medisense.safety.co_medications import find_co_medication_mentions

    sections = [
        {"drug_interactions": "", "contraindications": SIMVA_CONTRA},
        {"drug_interactions": "", "contraindications": ""},
    ]
    # Mirabegron is only a weak CYP3A inhibitor (RxClass tags it "Cytochrome P450 3A
    # Inhibitors"), so the strength-qualified contraindication does not apply to it.
    [simva_m, _] = find_co_medication_mentions(
        [_rep("simvastatin"), _rep("mirabegron", MIRABEGRON_CLASSES, MIRABEGRON_ATC)], sections
    )
    assert simva_m == []

    # Clarithromycin is an FDA strong CYP3A4 inhibitor: the contraindication still fires.
    [simva_strong, _] = find_co_medication_mentions(
        [_rep("simvastatin"), _rep("clarithromycin")], sections
    )
    assert [(m.section, m.match_type, m.matched_term) for m in simva_strong] == [
        ("contraindications", "enzyme", "CYP3A4 inhibitor")
    ]

    # Same wording under Drug Interactions stays a pointer regardless of strength.
    [simva_ddi, _] = find_co_medication_mentions(
        [_rep("simvastatin"), _rep("mirabegron", MIRABEGRON_CLASSES, MIRABEGRON_ATC)],
        [
            {"drug_interactions": SIMVA_CONTRA, "contraindications": ""},
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    assert [(m.section, m.matched_term) for m in simva_ddi] == [
        ("drug_interactions", "CYP3A4 inhibitor")
    ]

    # "strong or moderate" accepts either strength (clopidogrel is a moderate CYP2C8 inhibitor).
    [repa_m, _] = find_co_medication_mentions(
        [_rep("repaglinide"), _rep("clopidogrel")],
        [
            {
                "drug_interactions": "",
                "contraindications": (
                    "Concomitant use with strong or moderate CYP2C8 inhibitors is "
                    "contraindicated."
                ),
            },
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    assert [(m.match_type, m.matched_term) for m in repa_m] == [("enzyme", "CYP2C8 inhibitor")]


def test_broad_atc_class_names_never_scan_label_text() -> None:
    """Review defect 2: ATC "J04AB (Antibiotics)" must not match "macrolide antibiotics"."""
    from medisense.connectors.text_utils import expand_class_terms
    from medisense.safety.co_medications import find_co_medication_mentions

    rifampin_atc = ["J04AB (Antibiotics)"]
    terms = expand_class_terms(["Rifamycin Antibacterial"], rifampin_atc)
    assert "antibiotics" not in terms and "antibiotic" not in terms
    assert "rifamycin antibacterial" in terms  # FDA EPC/MOA names still scan labels

    for section in ("contraindications", "drug_interactions"):
        [simva_m, _] = find_co_medication_mentions(
            [_rep("simvastatin"), _rep("rifampin", ["Rifamycin Antibacterial"], rifampin_atc)],
            [
                {"drug_interactions": "", "contraindications": "", section: SIMVA_CONTRA},
                {"drug_interactions": "", "contraindications": ""},
            ],
        )
        assert simva_m == [], section


def test_substrate_match_respects_the_class_the_sentence_scopes_it_to() -> None:
    """Review defect 3: "statins ... metabolized by CYP3A4" is not a warfarin warning."""
    from medisense.safety.co_medications import find_co_medication_mentions

    sections = [
        {"drug_interactions": "", "contraindications": CLARITHRO_CONTRA},
        {"drug_interactions": "", "contraindications": ""},
    ]
    clarithro_classes = ["Macrolide Antimicrobial", "Cytochrome P450 3A4 Inhibitors"]
    for other, classes in (
        ("warfarin", ["Vitamin K Antagonist"]),
        ("tramadol", ["Full Opioid Agonists", "Opioid Agonist"]),
    ):
        [clarithro_m, _] = find_co_medication_mentions(
            [_rep("clarithromycin", clarithro_classes), _rep(other, classes)], sections
        )
        assert clarithro_m == [], other

    # A statin is inside the scope the sentence names, so the contraindication still fires
    # (atorvastatin is a statin the sentence does not name, so this is not a direct hit).
    [clarithro_statin, _] = find_co_medication_mentions(
        [
            _rep("clarithromycin", clarithro_classes),
            _rep("atorvastatin", ["HMG-CoA Reductase Inhibitor"]),
        ],
        sections,
    )
    # The class term "statins" in that same sentence is the earlier match type.
    assert [(m.section, m.match_type, m.mentioned_drug) for m in clarithro_statin] == [
        ("contraindications", "class", "atorvastatin")
    ]

    # An unscoped sentence ("Drugs metabolized by ...") still matches any substrate.
    [generic_m, _] = find_co_medication_mentions(
        [_rep("clarithromycin", clarithro_classes), _rep("warfarin", ["Vitamin K Antagonist"])],
        [
            {
                "drug_interactions": "",
                "contraindications": "Drugs metabolized by CYP3A4 are contraindicated.",
            },
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    assert [(m.match_type, m.matched_term) for m in generic_m] == [("enzyme", "CYP3A4 substrate")]


def test_reassuring_and_negated_label_passages_are_not_reported() -> None:
    """Review defect 4: "not likely to be of clinical significance" is not a warning."""
    from medisense.safety.co_medications import find_co_medication_mentions

    sertraline_classes = ["Serotonin Reuptake Inhibitor", "Cytochrome P450 2D6 Inhibitors"]
    [sert_m, _] = find_co_medication_mentions(
        [_rep("sertraline", sertraline_classes), _rep("simvastatin")],
        [
            {"drug_interactions": SERTRALINE_DDI, "contraindications": ""},
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    assert sert_m == []

    for reassuring in (
        "Fluoxetine is not an inhibitor of CYP3A4.",
        "Drugs Metabolized by CYP3A4 - no increase in plasma terfenadine concentrations "
        "occurred with concomitant fluoxetine.",
        "The effect on CYP3A4 substrates is not likely to be of clinical significance.",
        "Coadministration with CYP3A4 substrates produced no clinically significant change.",
    ):
        [flu_m, _] = find_co_medication_mentions(
            [_rep("fluoxetine"), _rep("simvastatin")],
            [
                {"drug_interactions": reassuring, "contraindications": ""},
                {"drug_interactions": "", "contraindications": ""},
            ],
        )
        assert flu_m == [], reassuring

    # A real warning in the same wording family is still reported.
    [flu_warn, _] = find_co_medication_mentions(
        [_rep("fluoxetine"), _rep("simvastatin")],
        [
            {
                "drug_interactions": "Monitor patients taking CYP3A4 substrates for toxicity.",
                "contraindications": "",
            },
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    assert [(m.match_type, m.matched_term) for m in flu_warn] == [("enzyme", "CYP3A4 substrate")]


# Second review round: wording quoted from the live openFDA labels for ivabradine,
# itraconazole, ranolazine, tizanidine, ramelteon, mavacamten, lurasidone and lomitapide.
IVABRADINE_CONTRA = (
    "4 CONTRAINDICATIONS Ivabradine tablets are contraindicated in patients with: Pacemaker "
    "dependence (heart rate maintained exclusively by the pacemaker) [see Drug Interactions "
    "(7.3) ] Concomitant use of strong cytochrome P450 3A4 (CYP3A4) inhibitors [see Drug "
    "Interactions (7.1) ] Heart rate maintained exclusively by the pacemaker ( 4 ) In "
    "combination with strong cytochrome CYP3A4 inhibitors ( 4 )"
)
ITRACONAZOLE_CONTRA = (
    "Drug Interactions: Coadministration of a number of CYP3A4 substrates are contraindicated "
    "with itraconazole. Some examples of drugs for which plasma concentrations increase are: "
    "methadone, disopyramide, dofetilide, dronedarone, quinidine, isavuconazole, ergot "
    "alkaloids (such as dihydroergotamine, ergometrine (ergonovine), ergotamine, "
    "methylergometrine (methylergonovine), irinotecan, lurasidone, oral midazolam, pimozide, "
    "triazolam, felodipine, nisoldipine, ivabradine, ranolazine, eplerenone, "
    "cisapride,naloxegol, lomitapide, lovastatin, simvastatin, avanafil, ticagrelor, "
    "finerenone, voclosporin. In addition, coadministration with colchicine, fesoterodine, and "
    "solifenacin is contraindicated in subjects with varying degrees of renal or hepatic "
    "impairment, and coadministration with eliglustat is contraindicated in subjects that are "
    "poor or intermediate metabolizers of CYP2D6 and in subjects taking strong or moderate "
    "CYP2D6 inhibitors. (See PRECAUTIONS: Drug Interactions Section for specific examples.)"
)
TIZANIDINE_CONTRA = (
    "4 CONTRAINDICATIONS Tizanidine is contraindicated in patients: • taking strong CYP1A2 "
    "inhibitors [see Drug Interactions ( 7.1 )]."
)
TIZANIDINE_DDI = (
    "7.1 Strong CYP1A2 Inhibitors Concomitant use of tizanidine with strong cytochrome P450 "
    "1A2 (CYP1A2) inhibitors (e.g., fluvoxamine, ciprofloxacin) is contraindicated. 7.2 "
    "Moderate or Weak CYP1A2 Inhibitors Concomitant use of tizanidine with moderate or weak "
    "CYP1A2 inhibitors (e.g., zileuton, cimetidine, famotidine) should be avoided."
)
LURASIDONE_CONTRA = (
    "• Strong CYP3A4 inducers (e.g., rifampin, avasimibe, St. John’s wort, phenytoin, "
    "carbamazepine, etc.) [see Drug Interactions ( 7.1 )]."
)


def _contra(label: str, text: str, other: str, classes: list[str] | None = None, ddi: str = ""):
    """(match_type, matched_term, excerpt) of *other* in the contraindications of *label*."""
    from medisense.safety.co_medications import find_co_medication_mentions

    [found, _] = find_co_medication_mentions(
        [_rep(label), _rep(other, classes)],
        [
            {"drug_interactions": ddi, "contraindications": text},
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    return [
        (m.match_type, m.matched_term, m.excerpt)
        for m in found
        if m.section == "contraindications"
    ]


def test_strength_word_counts_across_the_enzyme_name() -> None:
    """Round 2, item 1: "strong cytochrome CYP3A4 inhibitors" is strength-qualified."""
    from medisense.connectors.text_utils import label_strength_qualifiers

    for prefix in (
        "In combination with strong cytochrome ",
        "Concomitant use of strong cytochrome P450 3A4 (",
        "Concomitant use of strong ",
    ):
        assert label_strength_qualifiers(prefix) == {"strong"}, prefix
    for prefix in ("with strong or moderate ", "Moderate to strong cytochrome P450 "):
        assert label_strength_qualifiers(prefix) == {"strong", "moderate"}, prefix

    cyp3a = ["Cytochrome P450 3A4 Inhibitors"]
    for other in ("amiodarone", "diltiazem", "ranolazine", "mirabegron"):
        assert _contra("ivabradine", IVABRADINE_CONTRA, other, cyp3a) == [], other
    assert [m[:2] for m in _contra("ivabradine", IVABRADINE_CONTRA, "clarithromycin")] == [
        ("enzyme", "CYP3A4 inhibitor")
    ]

    # Another phrase's strength word does not carry over: ranolazine contraindicates all
    # CYP3A inducers, so the moderate inducer efavirenz is still reported.
    ranolazine = (
        "Strong CYP3A inhibitors (e.g., ketoconazole, clarithromycin, nelfinavir) ( 4 , 7.1 ) "
        "CYP3A inducers (e.g., rifampin, phenobarbital, St. John's wort) ( 4 , 7.1 )"
    )
    assert [m[:2] for m in _contra("ranolazine", ranolazine, "efavirenz")] == [
        ("enzyme", "CYP3A4 inducer")
    ]


def test_contraindication_conditional_on_a_third_drug_is_not_reported_for_the_pair() -> None:
    """Round 2, item 2: itraconazole + eliglustat "in subjects taking" CYP2D6 inhibitors."""
    for other in ("fluoxetine", "paroxetine", "mirabegron"):
        assert _contra("itraconazole", ITRACONAZOLE_CONTRA, other) == [], other

    # The third drug itself is the pair the sentence is about.
    assert [m[:2] for m in _contra("itraconazole", ITRACONAZOLE_CONTRA, "eliglustat")] == [
        ("direct", "eliglustat")
    ]
    # The same condition about the label's own drug (constructed wording) applies to the pair.
    own = (
        "Coadministration with eliglustat is contraindicated in subjects taking strong or "
        "moderate CYP2D6 inhibitors."
    )
    assert [m[:2] for m in _contra("eliglustat", own, "fluoxetine")] == [
        ("enzyme", "CYP2D6 inhibitor")
    ]


def test_enumerated_substrate_list_requires_the_drug_to_be_named() -> None:
    """Round 2, item 3: "Some examples ... lovastatin, simvastatin" is not every substrate."""
    for other in ("warfarin", "tramadol", "apixaban", "atorvastatin"):
        assert _contra("itraconazole", ITRACONAZOLE_CONTRA, other) == [], other
    assert [m[:2] for m in _contra("itraconazole", ITRACONAZOLE_CONTRA, "simvastatin")] == [
        ("direct", "simvastatin")
    ]

    # The list may sit in the matched sentence (posaconazole); a statement that names no
    # substrate (ketoconazole) still covers them all.
    posaconazole = (
        "CYP3A4 substrates (pimozide, quinidine): can result in QTc interval prolongation and "
        "cases of torsades de pointes (TdP) ( 4.3 , 5.2 , 7.2 )"
    )
    assert _contra("posaconazole", posaconazole, "warfarin") == []
    ketoconazole = (
        "Coadministration of a number of CYP3A4 substrates is contraindicated with ketoconazole "
        "tablets. Coadministration with ketoconazole can cause elevated plasma concentrations "
        "of these drugs and may increase or prolong both therapeutic and adverse effects."
    )
    assert [m[:2] for m in _contra("ketoconazole", ketoconazole, "warfarin")] == [
        ("enzyme", "CYP3A4 substrate")
    ]


def test_strength_table_matches_the_fda_table() -> None:
    """Round 2, item 4: entries realigned with FDA's table (content current 05/29/2026)."""
    from medisense.connectors.text_utils import cyp_strength_satisfied

    for drug, enzyme, role, strength in (
        ("phenobarbital", "CYP3A4", "inducer", "moderate"),
        ("ciprofloxacin", "CYP1A2", "inhibitor", "moderate"),
        ("fluoxetine", "CYP2C19", "inhibitor", "strong"),
        ("omeprazole", "CYP2C19", "inhibitor", None),  # weak
        ("esomeprazole", "CYP2C19", "inhibitor", None),  # not listed
        ("saquinavir", "CYP3A4", "inhibitor", None),  # only "saquinavir and ritonavir"
        ("carbamazepine", "CYP2C9", "inducer", None),  # weak
        ("st john's wort", "CYP2C19", "inducer", None),  # listed for CYP3A only
    ):
        for s in ("strong", "moderate"):
            assert cyp_strength_satisfied([drug], enzyme, role, [s]) == (s == strength), drug

    assert _contra("lurasidone", LURASIDONE_CONTRA, "phenobarbital") == []
    mavacamten = (
        "• Moderate to strong CYP2C19 inducers or moderate to strong CYP3A4 inducers [see "
        "Warnings and Precautions (5.2) , Drug Interactions (7.1) ]"
    )
    assert [m[:2] for m in _contra("mavacamten", mavacamten, "phenobarbital")] == [
        ("enzyme", "CYP3A4 inducer")
    ]

    # The tizanidine label itself names ciprofloxacin as a contraindicated strong inhibitor...
    assert [
        m[:2] for m in _contra("tizanidine", TIZANIDINE_CONTRA, "ciprofloxacin", ddi=TIZANIDINE_DDI)
    ] == [("enzyme", "CYP1A2 inhibitor")]
    # ...but other labels' "strong CYP1A2 inhibitor" wording does not extend to it, nor does a
    # sentence that names the drug at another strength (constructed wording).
    ramelteon = (
        "Fluvoxamine (strong CYP1A2 inhibitor): Increases AUC for ramelteon and should not be "
        "used in combination. ( 7.1 )"
    )
    assert _contra("ramelteon", ramelteon, "ciprofloxacin") == []
    mixed = (
        "Strong CYP1A2 inhibitors: contraindicated ( 7.1 ) Moderate CYP1A2 inhibitors (e.g., "
        "ciprofloxacin): reduce dose ( 7.2 )"
    )
    assert _contra("tizanidine", TIZANIDINE_CONTRA, "ciprofloxacin", ddi=mixed) == []


def test_excerpt_is_not_cut_at_a_capitalized_abbreviation() -> None:
    """Round 2, item 5: "St. John's wort" stays inside its sentence."""
    from medisense.safety.co_medications import _SENTENCE_RE

    assert _contra("lurasidone", LURASIDONE_CONTRA, "enzalutamide") == [
        ("enzyme", "CYP3A4 inducer", LURASIDONE_CONTRA)
    ]
    assert _contra("lurasidone", LURASIDONE_CONTRA, "rifampin") == [
        ("direct", "rifampin", LURASIDONE_CONTRA)
    ]
    assert _SENTENCE_RE.split("Contains FD&C Yellow No. 5. Ask Dr. Smith. Stop use.") == [
        "Contains FD&C Yellow No. 5.",
        "Ask Dr. Smith.",
        "Stop use.",
    ]


def test_cyclosporine_is_a_weak_cyp3a_inhibitor() -> None:
    """Round 2, item 6: FDA lists cyclosporine as weak, so "moderate or strong" excludes it."""
    lomitapide = (
        "Concomitant administration of JUXTAPID with moderate or strong CYP3A4 inhibitors, as "
        "this can increase JUXTAPID exposure [see Warnings and Precautions (5.6) ]."
    )
    assert _contra("lomitapide", lomitapide, "cyclosporine") == []
    assert [m[:2] for m in _contra("lomitapide", lomitapide, "diltiazem")] == [
        ("enzyme", "CYP3A4 inhibitor")
    ]


def test_rxclass_cyp_role_survives_for_a_drug_outside_the_curated_table() -> None:
    """Review defect 5 parity: RxClass-only roles (no ATC codes, no curated entry)."""
    from medisense.connectors.text_utils import extract_cyp_roles
    from medisense.safety.co_medications import find_co_medication_mentions

    # Nefazodone is not in the curated CYP role table, so its only CYP3A4 inhibitor evidence
    # is the RxClass MOA tag, and the ATC lookup contributed nothing.
    nefazodone_classes = ["Serotonin Reuptake Inhibitor", "Cytochrome P450 3A4 Inhibitors"]
    assert ("CYP3A4", "inhibitor") in extract_cyp_roles(["nefazodone"], nefazodone_classes)
    assert extract_cyp_roles(["nefazodone"]) == []

    [simva_m, _] = find_co_medication_mentions(
        [_rep("simvastatin"), _rep("nefazodone", nefazodone_classes)],
        [
            {
                "drug_interactions": "Avoid concomitant use with CYP3A4 inhibitors.",
                "contraindications": "",
            },
            {"drug_interactions": "", "contraindications": ""},
        ],
    )
    assert [(m.match_type, m.matched_term, m.mentioned_drug) for m in simva_m] == [
        ("enzyme", "CYP3A4 inhibitor", "nefazodone")
    ]
