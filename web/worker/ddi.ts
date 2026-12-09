import { splitIngredients } from "./connectors";
import type { FDADrugSafetyReport, StructuredInteractionWarning } from "./types";

const GROUPS: Record<string, Set<string>> = {
  anticoagulant: new Set(["warfarin", "apixaban", "rivaroxaban", "dabigatran", "edoxaban", "heparin"]),
  warfarin: new Set(["warfarin"]),
  nsaid: new Set([
    "ibuprofen",
    "naproxen",
    "diclofenac",
    "celecoxib",
    "meloxicam",
    "ketorolac",
    "indomethacin",
    "piroxicam",
    "aspirin",
  ]),
  ssri_snri: new Set([
    "fluoxetine",
    "sertraline",
    "citalopram",
    "escitalopram",
    "paroxetine",
    "fluvoxamine",
    "venlafaxine",
    "desvenlafaxine",
    "duloxetine",
  ]),
  maoi: new Set([
    "phenelzine",
    "tranylcypromine",
    "isocarboxazid",
    "selegiline",
    "rasagiline",
    "linezolid",
    "methylene blue",
  ]),
  serotonergic_adjunct: new Set([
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
  ]),
  nitrate: new Set(["nitroglycerin", "isosorbide mononitrate", "isosorbide dinitrate"]),
  pde5: new Set(["sildenafil", "tadalafil", "vardenafil", "avanafil"]),
  opioid: new Set([
    "oxycodone",
    "hydrocodone",
    "morphine",
    "fentanyl",
    "codeine",
    "tramadol",
    "hydromorphone",
    "methadone",
    "oxymorphone",
  ]),
  benzo_cns: new Set([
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
  ]),
  raas: new Set([
    "lisinopril",
    "enalapril",
    "ramipril",
    "benazepril",
    "losartan",
    "valsartan",
    "irbesartan",
    "olmesartan",
    "sacubitril",
  ]),
  diuretic: new Set(["furosemide", "torsemide", "bumetanide", "hydrochlorothiazide", "chlorthalidone"]),
  potassium_sparing: new Set(["spironolactone", "eplerenone", "amiloride", "triamterene"]),
  statin_3a4: new Set(["simvastatin", "lovastatin", "atorvastatin"]),
  strong_3a4: new Set([
    "clarithromycin",
    "erythromycin",
    "itraconazole",
    "ketoconazole",
    "posaconazole",
    "voriconazole",
    "ritonavir",
    "nirmatrelvir",
    "cobicistat",
  ]),
  clopidogrel: new Set(["clopidogrel"]),
  cyp2c19_ppi: new Set(["omeprazole", "esomeprazole"]),
  lithium: new Set(["lithium"]),
  digoxin: new Set(["digoxin"]),
  amiodarone_pgp: new Set(["amiodarone", "verapamil", "diltiazem", "clarithromycin", "dronedarone"]),
  beta_blocker: new Set(["metoprolol", "atenolol", "propranolol", "carvedilol", "bisoprolol"]),
  nondhp_ccb: new Set(["verapamil", "diltiazem"]),
  warfarin_elev: new Set([
    "amiodarone",
    "fluconazole",
    "metronidazole",
    "sulfamethoxazole",
    "trimethoprim",
    "ciprofloxacin",
    "voriconazole",
  ]),
  metformin: new Set(["metformin"]),
};

const CLASS_HINTS: Array<[string, string]> = [
  ["nonsteroidal anti-inflammatory", "nsaid"],
  ["serotonin reuptake inhibitor", "ssri_snri"],
  ["norepinephrine reuptake inhibitor", "ssri_snri"],
  ["monoamine oxidase inhibitor", "maoi"],
  ["phosphodiesterase 5", "pde5"],
  ["opioid agonist", "opioid"],
  ["benzodiazepine", "benzo_cns"],
  ["angiotensin converting enzyme", "raas"],
  ["angiotensin 2 receptor", "raas"],
  ["angiotensin ii receptor", "raas"],
  ["beta-adrenergic blocker", "beta_blocker"],
];

interface PairRule {
  rule_id: string;
  severity: StructuredInteractionWarning["severity"];
  group_a: string;
  group_b: string;
  mechanism: string;
  clinical_risk: string;
  management: string;
  source_basis: string;
}

const PAIR_RULES: PairRule[] = [
  {
    rule_id: "DDI-NITRATE-PDE5",
    severity: "CONTRAINDICATED",
    group_a: "nitrate",
    group_b: "pde5",
    mechanism: "Additive nitric-oxide / cGMP-mediated systemic vasodilation.",
    clinical_risk: "Severe, potentially fatal hypotension, syncope, or myocardial ischemia.",
    management: "Concurrent use is contraindicated; confirm safe timing with cardiology.",
    source_basis: "FDA Boxed / Contraindications; ONC High-Priority DDI",
  },
  {
    rule_id: "DDI-SEROTONIN-MAOI",
    severity: "CONTRAINDICATED",
    group_a: "maoi",
    group_b: "ssri_snri",
    mechanism: "MAOI-mediated blockade of serotonin breakdown plus reuptake inhibition.",
    clinical_risk: "Life-threatening serotonin syndrome (fever, clonus, agitation).",
    management: "Avoid concurrent use and observe standard washout intervals.",
    source_basis: "FDA Boxed / Contraindications; ONC High-Priority DDI",
  },
  {
    rule_id: "DDI-MAOI-ADJUNCT",
    severity: "CONTRAINDICATED",
    group_a: "maoi",
    group_b: "serotonergic_adjunct",
    mechanism: "Excess synaptic serotonin accumulation with MAO inhibition.",
    clinical_risk: "Acute serotonin toxicity, hyperreflexia, or hypertensive crisis.",
    management: "Avoid combining linezolid or MAOIs with tramadol, meperidine, or triptans.",
    source_basis: "FDA Safety Communications; ONC High-Priority DDI",
  },
  {
    rule_id: "DDI-STATIN-3A4",
    severity: "CONTRAINDICATED",
    group_a: "statin_3a4",
    group_b: "strong_3a4",
    mechanism: "Potent CYP3A4 inhibition sharply elevates systemic statin exposure.",
    clinical_risk: "Severe myopathy, elevated CK, and rhabdomyolysis.",
    management: "Contraindicated with simvastatin/lovastatin; hold statin or switch per clinician.",
    source_basis: "FDA Labels (Paxlovid / Macrolides / Azoles)",
  },
  {
    rule_id: "DDI-OPIOID-BENZO",
    severity: "MAJOR",
    group_a: "opioid",
    group_b: "benzo_cns",
    mechanism: "Synergistic central nervous system and respiratory drive depression.",
    clinical_risk: "Profound sedation, respiratory depression, coma, or fatal overdose.",
    management: "Reserve combination when alternatives lack efficacy; use lowest effective doses.",
    source_basis: "FDA Boxed Warning (Opioids & CNS Depressants)",
  },
  {
    rule_id: "DDI-COAG-NSAID",
    severity: "MAJOR",
    group_a: "anticoagulant",
    group_b: "nsaid",
    mechanism: "Antiplatelet and mucosal injury superimposed on systemic anticoagulation.",
    clinical_risk: "Markedly elevated risk of major gastrointestinal or intracranial bleeding.",
    management: "Avoid unmonitored OTC/Rx NSAIDs; ask clinician about alternatives.",
    source_basis: "FDA Labels; ONC High-Priority DDI",
  },
  {
    rule_id: "DDI-WARF-ELEV",
    severity: "MAJOR",
    group_a: "warfarin",
    group_b: "warfarin_elev",
    mechanism: "CYP2C9/CYP3A4 inhibition or vitamin-K disruption raising (S)-warfarin levels.",
    clinical_risk: "Rapid INR elevation and serious hemorrhage.",
    management: "Arrange early INR monitoring and empiric warfarin dose adjustment.",
    source_basis: "FDA Labels; ONC High-Priority DDI",
  },
  {
    rule_id: "DDI-COAG-SSRI",
    severity: "MAJOR",
    group_a: "anticoagulant",
    group_b: "ssri_snri",
    mechanism: "Platelet serotonin depletion impairs aggregation alongside anticoagulation.",
    clinical_risk: "Increased gastrointestinal and mucocutaneous bleeding risk.",
    management: "Monitor for bruising/bleeding and confirm INR checks after dose changes.",
    source_basis: "FDA Labels & Observational Pharmacovigilance Cohorts",
  },
  {
    rule_id: "DDI-SEROTONIN-DUAL",
    severity: "MAJOR",
    group_a: "ssri_snri",
    group_b: "serotonergic_adjunct",
    mechanism: "Additive serotonergic receptor stimulation across multiple pathways.",
    clinical_risk: "Increased risk of serotonin syndrome (sweating, tremor, agitation).",
    management: "Review overlapping serotonergic drugs and watch for early symptoms.",
    source_basis: "FDA Safety Notices",
  },
  {
    rule_id: "DDI-LITHIUM-NSAID",
    severity: "MAJOR",
    group_a: "lithium",
    group_b: "nsaid",
    mechanism: "Prostaglandin inhibition reduces renal blood flow and lithium clearance.",
    clinical_risk: "Elevated serum lithium levels and neurotoxicity or nephrotoxicity.",
    management: "Prefer non-NSAID analgesia or monitor serum lithium levels closely.",
    source_basis: "FDA Labels; ONC High-Priority DDI",
  },
  {
    rule_id: "DDI-DIGOXIN-PGP",
    severity: "MAJOR",
    group_a: "digoxin",
    group_b: "amiodarone_pgp",
    mechanism: "P-glycoprotein inhibition increases systemic digoxin exposure.",
    clinical_risk: "Digoxin toxicity (nausea, visual halos, bradycardia, arrhythmias).",
    management: "Check digoxin serum levels and ask clinician about dose reduction.",
    source_basis: "FDA Labels; ONC High-Priority DDI",
  },
  {
    rule_id: "DDI-RAAS-KSPARING",
    severity: "MAJOR",
    group_a: "raas",
    group_b: "potassium_sparing",
    mechanism: "Additive suppression of aldosterone-mediated renal potassium excretion.",
    clinical_risk: "Clinically significant hyperkalemia and arrhythmia risk.",
    management: "Monitor serum potassium and renal function closely after dose changes.",
    source_basis: "FDA Labels; ONC High-Priority DDI",
  },
  {
    rule_id: "DDI-CLOPIDOGREL-PPI",
    severity: "MODERATE",
    group_a: "clopidogrel",
    group_b: "cyp2c19_ppi",
    mechanism: "CYP2C19 inhibition impairs activation of clopidogrel's active metabolite.",
    clinical_risk: "Reduced antiplatelet effect and potential loss of cardiovascular benefit.",
    management: "Ask clinician about pantoprazole or H2 blocker alternatives.",
    source_basis: "FDA Boxed / Drug Interactions Labeling",
  },
  {
    rule_id: "DDI-BB-CCB",
    severity: "MODERATE",
    group_a: "beta_blocker",
    group_b: "nondhp_ccb",
    mechanism: "Additive negative chronotropic and dromotropic effects on cardiac nodes.",
    clinical_risk: "Bradycardia, heart block, or hypotension.",
    management: "Monitor heart rate, blood pressure, and dizziness symptoms.",
    source_basis: "FDA Cardiovascular Labeling",
  },
  {
    rule_id: "DDI-METFORMIN-NEPHRO",
    severity: "MODERATE",
    group_a: "metformin",
    group_b: "nsaid",
    mechanism: "NSAID-associated renal hypoperfusion can slow renal metformin clearance.",
    clinical_risk: "Higher risk of metformin accumulation during acute illness or CKD.",
    management: "Monitor eGFR/hydration and ask clinician about short-term NSAID options.",
    source_basis: "FDA Renal Precaution Labeling",
  },
];

const SEVERITY_ORDER: Record<string, number> = { CONTRAINDICATED: 0, MAJOR: 1, MODERATE: 2 };

function groupsForReport(report: FDADrugSafetyReport): [string, Set<string>] {
  const label = report.normalized.ingredient_name ?? report.query;
  const rawTokens = [
    ...splitIngredients(label),
    ...splitIngredients(report.query),
    ...report.generic_names.map((g) => g.toLowerCase()),
  ];
  const tokens = new Set(rawTokens.map((x) => x.trim().toLowerCase()).filter(Boolean));
  const found = new Set<string>();
  for (const [groupName, members] of Object.entries(GROUPS)) {
    for (const tok of tokens) {
      if (members.has(tok)) {
        found.add(groupName);
        break;
      }
    }
  }
  for (const rawCls of report.drug_classes ?? []) {
    const low = rawCls.toLowerCase();
    for (const [needle, groupName] of CLASS_HINTS) {
      if (low.includes(needle)) found.add(groupName);
    }
  }
  return [label, found];
}

export function evaluateStructuredDdis(reports: FDADrugSafetyReport[]): StructuredInteractionWarning[] {
  if (reports.length < 2) return [];
  const resolved = reports.map(groupsForReport);
  const warnings: StructuredInteractionWarning[] = [];
  const seen = new Set<string>();

  for (let i = 0; i < resolved.length; i++) {
    const [nameI, groupsI] = resolved[i];
    for (let j = i + 1; j < resolved.length; j++) {
      const [nameJ, groupsJ] = resolved[j];
      if (nameI.toLowerCase() === nameJ.toLowerCase()) continue;
      for (const rule of PAIR_RULES) {
        const matched =
          (groupsI.has(rule.group_a) && groupsJ.has(rule.group_b)) ||
          (groupsI.has(rule.group_b) && groupsJ.has(rule.group_a));
        if (!matched) continue;
        const pairKey = [nameI.toLowerCase(), nameJ.toLowerCase()].sort().join("|");
        const key = `${rule.rule_id}|${pairKey}`;
        if (seen.has(key)) continue;
        seen.add(key);
        warnings.push({
          rule_id: rule.rule_id,
          severity: rule.severity,
          drugs: [nameI, nameJ],
          mechanism: rule.mechanism,
          clinical_risk: rule.clinical_risk,
          management: rule.management,
          source_basis: rule.source_basis,
        });
      }
    }
  }

  const raasMeds = resolved.filter(([, g]) => g.has("raas")).map(([n]) => n);
  const diurMeds = resolved.filter(([, g]) => g.has("diuretic")).map(([n]) => n);
  const nsaidMeds = resolved.filter(([, g]) => g.has("nsaid")).map(([n]) => n);
  if (raasMeds.length > 0 && diurMeds.length > 0 && nsaidMeds.length > 0) {
    const trio = [...new Set([raasMeds[0], diurMeds[0], nsaidMeds[0]])];
    if (trio.length >= 3) {
      warnings.push({
        rule_id: "DDI-TRIPLE-WHAMMY",
        severity: "MAJOR",
        drugs: trio,
        mechanism:
          "Efferent vasodilation (RAAS), volume depletion (diuretic), and afferent vasoconstriction (NSAID).",
        clinical_risk: "Elevated risk of acute kidney injury (AKI), especially in older adults.",
        management: "Discuss checking kidney function and safer analgesic alternatives.",
        source_basis: "Clinical Nephrotoxicity Consensus ('Triple Whammy')",
      });
    }
  }

  return warnings.sort(
    (a, b) => (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9) || a.rule_id.localeCompare(b.rule_id),
  );
}
