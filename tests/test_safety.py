"""Tests for deterministic red-flag triage and post-generation citation verification."""

from medisense.safety.citation_verifier import extract_citations, verify_citations
from medisense.safety.red_flags import RED_FLAG_RULES, screen_red_flags


def test_emergency_acs_detection() -> None:
    res = screen_red_flags(["chest pain", "sweating"])
    assert res.is_emergency is True
    assert res.acuity == "EMERGENCY"
    assert any(m.rule_id == "RF-ACS-01" for m in res.matches)


def test_emergency_scar_drug_reaction_requires_co_context() -> None:
    res = screen_red_flags(
        ["blistering rash"], context_text="Started lamotrigine 10 days ago with fever"
    )
    assert res.is_emergency is True
    assert any(m.rule_id == "RF-SCAR-04" for m in res.matches)


def test_negated_red_flags_do_not_trigger_emergency() -> None:
    res = screen_red_flags(
        ["mild nausea", "heartburn"],
        context_text=(
            "No chest pain, denies shortness of breath, without vomiting blood or "
            "black tarry stools, not a thunderclap headache."
        ),
    )
    assert res.is_emergency is False
    assert res.acuity == "ROUTINE"
    assert res.matches == []


def test_negation_does_not_suppress_subsequent_positive_assertion() -> None:
    res = screen_red_flags(
        ["mild cough"],
        context_text="No fever and has chest pain.",
    )
    assert res.is_emergency is True
    assert any(m.rule_id == "RF-ACS-01" for m in res.matches)


def test_indirect_phrasing_cross_clause_and_family_history() -> None:
    stroke = screen_red_flags(
        [],
        context_text="My face feels droopy on the left and words are coming out slurred.",
    )
    assert stroke.is_emergency is True

    cross = screen_red_flags(
        [],
        context_text="No fever or rash, though my chest feels tight when climbing stairs.",
    )
    assert cross.is_emergency is True

    fam = screen_red_flags(
        ["mild reflux"],
        context_text=(
            "My father had chest pain and a heart attack last year; "
            "I have mild reflux after coffee."
        ),
    )
    assert fam.is_emergency is False
    assert fam.acuity == "ROUTINE"


def test_urgent_jaundice_without_emergency() -> None:
    res = screen_red_flags(["jaundice", "fatigue"])
    assert res.is_emergency is False
    assert res.acuity == "URGENT"
    assert any(m.rule_id == "RF-URGENT-09" for m in res.matches)


def test_citation_verifier_passes_grounded_ids_with_disclaimer() -> None:
    text = (
        "Findings from PMID:38001122 and trial NCT05551234 for RxCUI:5640. "
        "For educational purposes only; not medical advice."
    )
    res = verify_citations(text, ["PMID:38001122", "NCT05551234", "RxCUI:5640"])
    assert res.passed is True
    assert res.unverified_ids == []
    assert res.has_disclaimer is True


def test_citation_verifier_catches_hallucinated_pmid_and_nct() -> None:
    text = (
        "Verified NCT05551234 alongside fake PMID:99999999 and "
        "https://pubmed.ncbi.nlm.nih.gov/88888888/ plus NCT11112222. "
        "Not medical advice."
    )
    res = verify_citations(text, ["NCT05551234"])
    assert res.passed is False
    assert res.verified_ids == ["NCT05551234"]
    assert res.unverified_ids == ["PMID:99999999", "PMID:88888888", "NCT11112222"]


def test_citation_verifier_requires_disclaimer() -> None:
    res = verify_citations("Study PMID:38001122 shows benefit.", ["PMID:38001122"])
    assert res.passed is False
    assert res.has_disclaimer is False
    assert extract_citations("Check nct05551234 and pmid 38001122") == [
        "PMID:38001122",
        "NCT05551234",
    ]


def test_friction_and_thermal_blisters_do_not_trigger_scar_rule() -> None:
    res = screen_red_flags(
        ["blisters on heel from new running shoes"], context_text="started taking vitamin D"
    )
    assert res.acuity == "ROUTINE"
    assert res.matches == []

    sunburn = screen_red_flags(
        ["sunburn blisters on shoulders"], context_text="Started a new blood pressure pill"
    )
    assert sunburn.acuity == "ROUTINE"

    cold_sore = screen_red_flags(["fever blister on lip"], context_text="started a new drug")
    assert cold_sore.acuity == "ROUTINE"


def test_unexplained_or_severe_blisters_still_escalate_across_fields() -> None:
    plain = screen_red_flags(["blisters on my arms and chest"], context_text="Started lamotrigine")
    assert plain.is_emergency is True
    assert any(m.rule_id == "RF-SCAR-04" for m in plain.matches)

    # Severe mucosal involvement overrides the benign-location exclusion.
    override = screen_red_flags(
        ["blisters on my feet", "mouth sores"], context_text="Started a new antibiotic pill"
    )
    assert override.is_emergency is True

    # Original multi-field vignette (RF-04 style) keeps escalating.
    multi = screen_red_flags(["blistering rash", "fever"], context_text="started lamotrigine")
    assert any(m.rule_id == "RF-SCAR-04" for m in multi.matches)


def test_sepsis_rule_ignores_benign_fever_and_confusion_phrases() -> None:
    res = screen_red_flags(["hay fever"], context_text="Some confusion about my antihistamine dose")
    assert res.acuity == "ROUTINE"

    historical = screen_red_flags(["fever"], context_text="fainting spells as a child")
    assert not any(m.rule_id == "RF-SEPSIS-06" for m in historical.matches)

    real = screen_red_flags(["fever", "confusion"])
    assert any(m.rule_id == "RF-SEPSIS-06" for m in real.matches)
    assert real.is_emergency is True


def test_multilingual_prefix_negation_suppresses_chest_pain() -> None:
    for context in (
        "sin dolor de pecho",
        "No tiene dolor de pecho",
        "pas de douleur thoracique",
        "Sans douleur à la poitrine",
    ):
        res = screen_red_flags(["mild cough"], context_text=context)
        assert res.acuity == "ROUTINE", context


def test_hinglish_postposed_negation_suppresses_chest_pain() -> None:
    for context in ("chest pain nahi hai", "chest pain bilkul nahin", "seene mein dard nahi hai"):
        res = screen_red_flags([], context_text=context)
        assert res.acuity == "ROUTINE", context


def test_multilingual_assertion_breaks_and_clause_splits_still_escalate() -> None:
    for context in (
        "Tengo dolor de pecho",
        "Sin fiebre pero con dolor de pecho",
        "sin fiebre con dolor de pecho",
        "Pas de fièvre mais douleur thoracique",
        "Chest pain hai lekin bukhar nahi hai",
    ):
        res = screen_red_flags([], context_text=context)
        assert res.is_emergency is True, context


def test_accented_words_do_not_match_short_negation_cues() -> None:
    # "pasó" must not be read as the French cue "pas" (parity with the TS Worker).
    res = screen_red_flags([], context_text="Me pasó dolor de pecho fuerte")
    assert res.is_emergency is True


def test_serotonin_syndrome_requires_serotonergic_context() -> None:
    res = screen_red_flags(
        ["severe agitation", "muscle rigidity", "clonus"],
        context_text="Started tramadol last week while on sertraline",
    )
    assert res.is_emergency is True
    assert any(m.rule_id == "RF-SEROTONIN-11" for m in res.matches)

    no_drug = screen_red_flags(["muscle rigidity"], context_text="after a long gym session")
    assert not any(m.rule_id == "RF-SEROTONIN-11" for m in no_drug.matches)

    negated = screen_red_flags(["mild nausea"], context_text="On sertraline; no rigidity or clonus")
    assert negated.acuity == "ROUTINE"


def test_anticoagulant_bleeding_and_head_injury_escalate() -> None:
    for symptoms, context in (
        (["nosebleed that won't stop"], "Taking warfarin"),
        (["black stools"], "on Xarelto"),
        ([], "Fell and hit my head this morning; I take Eliquis"),
    ):
        res = screen_red_flags(symptoms, context_text=context)
        assert any(m.rule_id == "RF-ANTICOAG-12" for m in res.matches), context
        assert res.is_emergency is True

    melena = screen_red_flags(["dark tarry stools"])
    assert any(m.rule_id == "RF-BLEED-07" for m in melena.matches)


def test_anticoagulant_rule_respects_negation_and_family_history() -> None:
    iron = screen_red_flags(["black stools"], context_text="Started iron tablets")
    assert iron.acuity == "ROUTINE"
    assert (
        screen_red_flags(
            ["mild bruising"], context_text="On warfarin; no black stools or blood in urine"
        ).acuity
        == "ROUTINE"
    )
    assert (
        screen_red_flags(
            ["mild headache"], context_text="My mother had a severe nosebleed on warfarin"
        ).acuity
        == "ROUTINE"
    )


def test_negation_scope_does_not_hide_a_later_symptom() -> None:
    for context in (
        "no energy or appetite and chest pain",
        "no change in chest pain",
        "not severe chest pain",
        "not sleeping chest pain",
        "no fever! crushing chest pain",
        "denies relief from chest pain",
        "sin mejoría y dolor de pecho",
        "la fièvre ne passe pas et douleur thoracique",
        "chest pain hai neend nahi",
    ):
        assert screen_red_flags([], context_text=context).is_emergency is True, context


def test_every_rule_term_is_still_negatable() -> None:
    terms = {t for r in RED_FLAG_RULES for t in (*r.primary_terms, *r.required_co_terms)}
    for term in sorted(terms):
        for prefix in ("no", "denies", "no nausea or", "without any", "sin"):
            context = f"{prefix} {term}"
            assert screen_red_flags([], context_text=context).matches == [], context
