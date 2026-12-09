"""Deterministic clinical Drug-Drug Interaction (DDI) severity rules.

Complements openFDA narrative label matching with structured severity tiers
(CONTRAINDICATED / MAJOR / MODERATE) aligned with ONC High-Priority DDI pairs
and FDA Boxed Warning interaction pairs. Educational guidance only.
"""

from __future__ import annotations

from dataclasses import dataclass

from medisense.connectors.text_utils import split_ingredients
from medisense.schemas import FDADrugSafetyReport, StructuredInteractionWarning

_GROUPS: dict[str, set[str]] = {
    "anticoagulant": {"warfarin", "apixaban", "rivaroxaban", "dabigatran", "edoxaban", "heparin"},
    "warfarin": {"warfarin"},
    "nsaid": {
        "ibuprofen",
        "naproxen",
        "diclofenac",
        "celecoxib",
        "meloxicam",
        "ketorolac",
        "indomethacin",
        "piroxicam",
        "aspirin",
    },
    "ssri_snri": {
        "fluoxetine",
        "sertraline",
        "citalopram",
        "escitalopram",
        "paroxetine",
        "fluvoxamine",
        "venlafaxine",
        "desvenlafaxine",
        "duloxetine",
    },
    "maoi": {
        "phenelzine",
        "tranylcypromine",
        "isocarboxazid",
        "selegiline",
        "rasagiline",
        "linezolid",
        "methylene blue",
    },
    "serotonergic_adjunct": {
        "tramadol",
        "fentanyl",
        "meperidine",
        "dextromethorphan",
        "sumatriptan",
        "rizatriptan",
        "zolmitriptan",
        "buspirone",
        "trazodone",
        "lithium",
    },
    "nitrate": {"nitroglycerin", "isosorbide mononitrate", "isosorbide dinitrate"},
    "pde5": {"sildenafil", "tadalafil", "vardenafil", "avanafil"},
    "opioid": {
        "oxycodone",
        "hydrocodone",
        "morphine",
        "fentanyl",
        "codeine",
        "tramadol",
        "hydromorphone",
        "methadone",
        "oxymorphone",
    },
    "benzo_cns": {
        "alprazolam",
        "lorazepam",
        "diazepam",
        "clonazepam",
        "temazepam",
        "midazolam",
        "zolpidem",
        "eszopiclone",
        "gabapentin",
        "pregabalin",
    },
    "raas": {
        "lisinopril",
        "enalapril",
        "ramipril",
        "benazepril",
        "losartan",
        "valsartan",
        "irbesartan",
        "olmesartan",
        "sacubitril",
    },
    "diuretic": {"furosemide", "torsemide", "bumetanide", "hydrochlorothiazide", "chlorthalidone"},
    "potassium_sparing": {"spironolactone", "eplerenone", "amiloride", "triamterene"},
    "statin_3a4": {"simvastatin", "lovastatin", "atorvastatin"},
    "strong_3a4": {
        "clarithromycin",
        "erythromycin",
        "itraconazole",
        "ketoconazole",
        "posaconazole",
        "voriconazole",
        "ritonavir",
        "nirmatrelvir",
        "cobicistat",
    },
    "clopidogrel": {"clopidogrel"},
    "cyp2c19_ppi": {"omeprazole", "esomeprazole"},
    "lithium": {"lithium"},
    "digoxin": {"digoxin"},
    "amiodarone_pgp": {"amiodarone", "verapamil", "diltiazem", "clarithromycin", "dronedarone"},
    "beta_blocker": {"metoprolol", "atenolol", "propranolol", "carvedilol", "bisoprolol"},
    "nondhp_ccb": {"verapamil", "diltiazem"},
    "warfarin_elev": {
        "amiodarone",
        "fluconazole",
        "metronidazole",
        "sulfamethoxazole",
        "trimethoprim",
        "ciprofloxacin",
        "voriconazole",
    },
    "metformin": {"metformin"},
}

_CLASS_HINTS: tuple[tuple[str, str], ...] = (
    ("nonsteroidal anti-inflammatory", "nsaid"),
    ("serotonin reuptake inhibitor", "ssri_snri"),
    ("norepinephrine reuptake inhibitor", "ssri_snri"),
    ("monoamine oxidase inhibitor", "maoi"),
    ("phosphodiesterase 5", "pde5"),
    ("opioid agonist", "opioid"),
    ("benzodiazepine", "benzo_cns"),
    ("angiotensin converting enzyme", "raas"),
    ("angiotensin 2 receptor", "raas"),
    ("angiotensin ii receptor", "raas"),
    ("beta-adrenergic blocker", "beta_blocker"),
)


@dataclass(frozen=True)
class _PairRule:
    rule_id: str
    severity: str
    group_a: str
    group_b: str
    mechanism: str
    clinical_risk: str
    management: str
    source_basis: str


_PAIR_RULES: tuple[_PairRule, ...] = (
    _PairRule(
        rule_id="DDI-NITRATE-PDE5",
        severity="CONTRAINDICATED",
        group_a="nitrate",
        group_b="pde5",
        mechanism="Additive nitric-oxide / cGMP-mediated systemic vasodilation.",
        clinical_risk="Severe, potentially fatal hypotension, syncope, or myocardial ischemia.",
        management="Concurrent use is contraindicated; confirm safe timing with cardiology.",
        source_basis="FDA Boxed / Contraindications; ONC High-Priority DDI",
    ),
    _PairRule(
        rule_id="DDI-SEROTONIN-MAOI",
        severity="CONTRAINDICATED",
        group_a="maoi",
        group_b="ssri_snri",
        mechanism="MAOI-mediated blockade of serotonin breakdown plus reuptake inhibition.",
        clinical_risk="Life-threatening serotonin syndrome (fever, clonus, agitation).",
        management="Avoid concurrent use and observe standard washout intervals.",
        source_basis="FDA Boxed / Contraindications; ONC High-Priority DDI",
    ),
    _PairRule(
        rule_id="DDI-MAOI-ADJUNCT",
        severity="CONTRAINDICATED",
        group_a="maoi",
        group_b="serotonergic_adjunct",
        mechanism="Excess synaptic serotonin accumulation with MAO inhibition.",
        clinical_risk="Acute serotonin toxicity, hyperreflexia, or hypertensive crisis.",
        management="Avoid combining linezolid or MAOIs with tramadol, meperidine, or triptans.",
        source_basis="FDA Safety Communications; ONC High-Priority DDI",
    ),
    _PairRule(
        rule_id="DDI-STATIN-3A4",
        severity="CONTRAINDICATED",
        group_a="statin_3a4",
        group_b="strong_3a4",
        mechanism="Potent CYP3A4 inhibition sharply elevates systemic statin exposure.",
        clinical_risk="Severe myopathy, elevated CK, and rhabdomyolysis.",
        management=(
            "Contraindicated with simvastatin/lovastatin; hold statin or switch per clinician."
        ),
        source_basis="FDA Labels (Paxlovid / Macrolides / Azoles)",
    ),
    _PairRule(
        rule_id="DDI-OPIOID-BENZO",
        severity="MAJOR",
        group_a="opioid",
        group_b="benzo_cns",
        mechanism="Synergistic central nervous system and respiratory drive depression.",
        clinical_risk="Profound sedation, respiratory depression, coma, or fatal overdose.",
        management=(
            "Reserve combination when alternatives lack efficacy; use lowest effective doses."
        ),
        source_basis="FDA Boxed Warning (Opioids & CNS Depressants)",
    ),
    _PairRule(
        rule_id="DDI-COAG-NSAID",
        severity="MAJOR",
        group_a="anticoagulant",
        group_b="nsaid",
        mechanism="Antiplatelet and mucosal injury superimposed on systemic anticoagulation.",
        clinical_risk="Markedly elevated risk of major gastrointestinal or intracranial bleeding.",
        management="Avoid unmonitored OTC/Rx NSAIDs; ask clinician about alternatives.",
        source_basis="FDA Labels; ONC High-Priority DDI",
    ),
    _PairRule(
        rule_id="DDI-WARF-ELEV",
        severity="MAJOR",
        group_a="warfarin",
        group_b="warfarin_elev",
        mechanism="CYP2C9/CYP3A4 inhibition or vitamin-K disruption raising (S)-warfarin levels.",
        clinical_risk="Rapid INR elevation and serious hemorrhage.",
        management="Arrange early INR monitoring and empiric warfarin dose adjustment.",
        source_basis="FDA Labels; ONC High-Priority DDI",
    ),
    _PairRule(
        rule_id="DDI-COAG-SSRI",
        severity="MAJOR",
        group_a="anticoagulant",
        group_b="ssri_snri",
        mechanism="Platelet serotonin depletion impairs aggregation alongside anticoagulation.",
        clinical_risk="Increased gastrointestinal and mucocutaneous bleeding risk.",
        management="Monitor for bruising/bleeding and confirm INR checks after dose changes.",
        source_basis="FDA Labels & Observational Pharmacovigilance Cohorts",
    ),
    _PairRule(
        rule_id="DDI-SEROTONIN-DUAL",
        severity="MAJOR",
        group_a="ssri_snri",
        group_b="serotonergic_adjunct",
        mechanism="Additive serotonergic receptor stimulation across multiple pathways.",
        clinical_risk="Increased risk of serotonin syndrome (sweating, tremor, agitation).",
        management="Review overlapping serotonergic drugs and watch for early symptoms.",
        source_basis="FDA Safety Notices",
    ),
    _PairRule(
        rule_id="DDI-LITHIUM-NSAID",
        severity="MAJOR",
        group_a="lithium",
        group_b="nsaid",
        mechanism="Prostaglandin inhibition reduces renal blood flow and lithium clearance.",
        clinical_risk="Elevated serum lithium levels and neurotoxicity or nephrotoxicity.",
        management="Prefer non-NSAID analgesia or monitor serum lithium levels closely.",
        source_basis="FDA Labels; ONC High-Priority DDI",
    ),
    _PairRule(
        rule_id="DDI-DIGOXIN-PGP",
        severity="MAJOR",
        group_a="digoxin",
        group_b="amiodarone_pgp",
        mechanism="P-glycoprotein inhibition increases systemic digoxin exposure.",
        clinical_risk="Digoxin toxicity (nausea, visual halos, bradycardia, arrhythmias).",
        management="Check digoxin serum levels and ask clinician about dose reduction.",
        source_basis="FDA Labels; ONC High-Priority DDI",
    ),
    _PairRule(
        rule_id="DDI-RAAS-KSPARING",
        severity="MAJOR",
        group_a="raas",
        group_b="potassium_sparing",
        mechanism="Additive suppression of aldosterone-mediated renal potassium excretion.",
        clinical_risk="Clinically significant hyperkalemia and arrhythmia risk.",
        management="Monitor serum potassium and renal function closely after dose changes.",
        source_basis="FDA Labels; ONC High-Priority DDI",
    ),
    _PairRule(
        rule_id="DDI-CLOPIDOGREL-PPI",
        severity="MODERATE",
        group_a="clopidogrel",
        group_b="cyp2c19_ppi",
        mechanism="CYP2C19 inhibition impairs activation of clopidogrel's active metabolite.",
        clinical_risk="Reduced antiplatelet effect and potential loss of cardiovascular benefit.",
        management="Ask clinician about pantoprazole or H2 blocker alternatives.",
        source_basis="FDA Boxed / Drug Interactions Labeling",
    ),
    _PairRule(
        rule_id="DDI-BB-CCB",
        severity="MODERATE",
        group_a="beta_blocker",
        group_b="nondhp_ccb",
        mechanism="Additive negative chronotropic and dromotropic effects on cardiac nodes.",
        clinical_risk="Bradycardia, heart block, or hypotension.",
        management="Monitor heart rate, blood pressure, and dizziness symptoms.",
        source_basis="FDA Cardiovascular Labeling",
    ),
    _PairRule(
        rule_id="DDI-METFORMIN-NEPHRO",
        severity="MODERATE",
        group_a="metformin",
        group_b="nsaid",
        mechanism="NSAID-associated renal hypoperfusion can slow renal metformin clearance.",
        clinical_risk="Higher risk of metformin accumulation during acute illness or CKD.",
        management="Monitor eGFR/hydration and ask clinician about short-term NSAID options.",
        source_basis="FDA Renal Precaution Labeling",
    ),
)

_SEVERITY_ORDER = {"CONTRAINDICATED": 0, "MAJOR": 1, "MODERATE": 2}


def _drug_groups_for_report(report: FDADrugSafetyReport) -> tuple[str, set[str]]:
    label = report.normalized.ingredient_name or report.query
    tokens = {
        ing.strip().lower()
        for ing in (
            split_ingredients(label)
            + split_ingredients(report.query)
            + [g.lower() for g in report.generic_names]
        )
        if ing.strip()
    }
    found: set[str] = set()
    for group_name, members in _GROUPS.items():
        if tokens & members:
            found.add(group_name)
    for raw_class in report.drug_classes:
        low = raw_class.lower()
        for needle, group_name in _CLASS_HINTS:
            if needle in low:
                found.add(group_name)
    return label, found


def evaluate_structured_ddis(
    reports: list[FDADrugSafetyReport],
) -> list[StructuredInteractionWarning]:
    """Evaluate structured ONC/FDA DDI severity pairs across all entered medications."""
    if len(reports) < 2:
        return []

    resolved = [_drug_groups_for_report(r) for r in reports]
    warnings: list[StructuredInteractionWarning] = []
    seen_rules: set[tuple[str, tuple[str, ...]]] = set()

    for i in range(len(resolved)):
        name_i, groups_i = resolved[i]
        for j in range(i + 1, len(resolved)):
            name_j, groups_j = resolved[j]
            if name_i.lower() == name_j.lower():
                continue
            for rule in _PAIR_RULES:
                matched = (rule.group_a in groups_i and rule.group_b in groups_j) or (
                    rule.group_b in groups_i and rule.group_a in groups_j
                )
                if not matched:
                    continue
                pair = tuple(sorted((name_i, name_j), key=str.lower))
                key = (rule.rule_id, pair)
                if key in seen_rules:
                    continue
                seen_rules.add(key)
                warnings.append(
                    StructuredInteractionWarning(
                        rule_id=rule.rule_id,
                        severity=rule.severity,  # type: ignore[arg-type]
                        drugs=[name_i, name_j],
                        mechanism=rule.mechanism,
                        clinical_risk=rule.clinical_risk,
                        management=rule.management,
                        source_basis=rule.source_basis,
                    )
                )

    # Check 3-way Nephrotoxic "Triple Whammy" (RAAS + Diuretic + NSAID)
    raas_meds = [n for n, g in resolved if "raas" in g]
    diur_meds = [n for n, g in resolved if "diuretic" in g]
    nsaid_meds = [n for n, g in resolved if "nsaid" in g]
    if raas_meds and diur_meds and nsaid_meds:
        trio = list(dict.fromkeys([raas_meds[0], diur_meds[0], nsaid_meds[0]]))
        if len(trio) >= 3:
            warnings.append(
                StructuredInteractionWarning(
                    rule_id="DDI-TRIPLE-WHAMMY",
                    severity="MAJOR",
                    drugs=trio,
                    mechanism=(
                        "Efferent vasodilation (RAAS), volume depletion (diuretic), "
                        "and afferent vasoconstriction (NSAID)."
                    ),
                    clinical_risk=(
                        "Elevated risk of acute kidney injury (AKI), especially in older adults."
                    ),
                    management=(
                        "Discuss checking kidney function and safer analgesic alternatives."
                    ),
                    source_basis="Clinical Nephrotoxicity Consensus ('Triple Whammy')",
                )
            )

    warnings.sort(key=lambda w: (_SEVERITY_ORDER.get(w.severity, 9), w.rule_id))
    return warnings
