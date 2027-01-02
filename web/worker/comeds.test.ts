import assert from "node:assert/strict";
import {
  cleanLabelText,
  cypStrengthSatisfied,
  expandClassTerms,
  extractCypRoles,
  findCoMedicationMentions,
  labelStrengthQualifiers,
  type LabelSections,
} from "./connectors.ts";
import type { FDADrugSafetyReport } from "./types.ts";

function report(name: string, brands: string[] = [], ingredient = name): FDADrugSafetyReport {
  return {
    query: name,
    normalized: {
      query: name,
      rxcui: "1",
      canonical_name: name,
      ingredient_name: ingredient,
      term_type: "IN",
      synonyms: [],
      match_type: "exact",
    },
    brand_names: brands,
    generic_names: [],
    spl_id: null,
    boxed_warning: null,
    warnings: [],
    adverse_reactions_summary: null,
    drug_interactions_summary: null,
    contraindications_summary: null,
    faers_top_reactions: [],
    symptom_label_matches: [],
    faers_caveat: "",
    source_urls: [],
    notes: null,
  };
}

const filler = "Monitor INR closely when starting or stopping any medicine. ".repeat(12);
const sections: LabelSections[] = [
  {
    drug_interactions: cleanLabelText([
      `<p>7 DRUG INTERACTIONS ${filler}</p><p>Concomitant use of NSAIDs such as <b>ibuprofen</b>&nbsp;increases the risk of serious bleeding.</p>`,
    ]),
    contraindications: cleanLabelText(["Pregnancy, except in women with mechanical heart valves."]),
  },
  {
    drug_interactions: cleanLabelText(["Anticoagulants (e.g., warfarin): increased bleeding risk."]),
    contraindications: cleanLabelText(["Known hypersensitivity to ibuprofen."]),
  },
];

// 1. Warfarin + ibuprofen: both directions, mention found beyond the 550-char display clip.
const [warf, ibu] = findCoMedicationMentions([report("warfarin", ["COUMADIN"]), report("ibuprofen", ["ADVIL"])], sections);
assert.equal(warf.length, 1);
assert.deepEqual(
  { ...warf[0] },
  {
    label_drug: "warfarin",
    mentioned_drug: "ibuprofen",
    matched_term: "ibuprofen",
    section: "drug_interactions",
    excerpt: "Concomitant use of NSAIDs such as ibuprofen increases the risk of serious bleeding.",
    match_type: "direct",
  },
);
assert.ok(sections[0].drug_interactions.indexOf("ibuprofen") > 550);
assert.deepEqual(
  ibu.map((m) => [m.mentioned_drug, m.section]),
  [["warfarin", "drug_interactions"]],
);

// 1b. Class-level co-medication match via FDA drug_classes expansion.
const warfWithClass = report("warfarin", ["COUMADIN"]);
const ibuWithClass = { ...report("ibuprofen", ["ADVIL"]), drug_classes: ["Nonsteroidal Anti-inflammatory Drug [EPC]"] };
const [warfClass] = findCoMedicationMentions(
  [warfWithClass, ibuWithClass],
  [
    { drug_interactions: "NSAIDs increase the risk of serious gastrointestinal bleeding.", contraindications: "" },
    { drug_interactions: "", contraindications: "" },
  ],
);
assert.equal(warfClass.length, 1);
assert.equal(warfClass[0].match_type, "class");
assert.equal(warfClass[0].mentioned_drug, "ibuprofen");

// 2. Fluoxetine + tramadol: only the label that names the other drug produces a mention.
const [flu, tram] = findCoMedicationMentions(
  [report("fluoxetine"), report("tramadol")],
  [
    { drug_interactions: "Serotonergic drugs increase the risk of serotonin syndrome.", contraindications: "" },
    {
      drug_interactions: "Serotonergic drugs (e.g., SSRIs such as fluoxetine) may cause serotonin syndrome.",
      contraindications: "",
    },
  ],
);
assert.equal(flu.length, 0);
assert.deepEqual(tram.map((m) => m.mentioned_drug), ["fluoxetine"]);

// 3. Shared ingredients never count as a "mention" of the other product.
const [a, b] = findCoMedicationMentions(
  [report("Vicodin", [], "acetaminophen, hydrocodone"), report("Tylenol", [], "acetaminophen")],
  [
    { drug_interactions: "Do not use with other acetaminophen-containing products.", contraindications: "" },
    { drug_interactions: "Avoid other products containing acetaminophen.", contraindications: "" },
  ],
);
assert.equal(a.length + b.length, 0);

// 4. CYP450 metabolic enzyme matching (dynamic RxClass FDASPL MOA + curated FDA roles).
const [clopEnz, omepEnz] = findCoMedicationMentions(
  [
    report("clopidogrel"),
    {
      ...report("omeprazole"),
      drug_classes: ["Proton Pump Inhibitor", "Cytochrome P450 2C19 Inhibitors"],
    },
  ],
  [
    {
      drug_interactions:
        "Avoid concomitant use of clopidogrel with strong or moderate CYP2C19 inhibitors.",
      contraindications: "",
    },
    { drug_interactions: "", contraindications: "" },
  ],
);
assert.equal(clopEnz.length, 1);
assert.equal(clopEnz[0].match_type, "enzyme");
assert.equal(clopEnz[0].matched_term, "CYP2C19 inhibitor");
assert.equal(omepEnz.length, 0);

const [tramEnz, fluEnz] = findCoMedicationMentions(
  [report("tramadol"), { ...report("fluoxetine"), drug_classes: ["Serotonin Reuptake Inhibitor"] }],
  [
    {
      drug_interactions:
        "The concomitant use of tramadol and CYP2D6 inhibitors may reduce analgesic efficacy.",
      contraindications: "",
    },
    {
      drug_interactions: "Drugs metabolized by CYP2D6: Fluoxetine is a potent inhibitor of CYP2D6.",
      contraindications: "",
    },
  ],
);
assert.equal(tramEnz[0]?.match_type, "enzyme");
assert.equal(tramEnz[0]?.matched_term, "CYP2D6 inhibitor");
assert.equal(fluEnz[0]?.match_type, "enzyme");
assert.equal(fluEnz[0]?.matched_term, "CYP2D6 substrate");

// 5. Same enzyme role never false-triggers on self-descriptions.
const [simvSelf, atorvSelf] = findCoMedicationMentions(
  [report("simvastatin"), report("atorvastatin")],
  [
    { drug_interactions: "Simvastatin is a substrate of CYP3A4.", contraindications: "" },
    { drug_interactions: "Atorvastatin is a CYP3A4 substrate.", contraindications: "" },
  ],
);
assert.equal(simvSelf.length + atorvSelf.length, 0);

// 6. Cyclosporine is a CYP3A4 inhibitor + substrate; nirmatrelvir is not an inhibitor.
const cycRoles = extractCypRoles(["cyclosporine"]);
assert.ok(cycRoles.some(([e, r]) => e === "CYP3A4" && r === "inhibitor"));
assert.ok(cycRoles.some(([e, r]) => e === "CYP3A4" && r === "substrate"));
assert.ok(!extractCypRoles(["nirmatrelvir"]).some(([e, r]) => e === "CYP3A4" && r === "inhibitor"));
assert.ok(extractCypRoles(["ritonavir"]).some(([e, r]) => e === "CYP3A4" && r === "inhibitor"));
const [simvCyc] = findCoMedicationMentions(
  [report("simvastatin"), report("cyclosporine")],
  [
    {
      drug_interactions: "Simvastatin is a substrate of CYP3A4. Avoid strong CYP3A4 inhibitors.",
      contraindications: "",
    },
    { drug_interactions: "", contraindications: "" },
  ],
);
assert.equal(simvCyc.length, 1);
assert.equal(simvCyc[0]?.match_type, "enzyme");
assert.equal(simvCyc[0]?.matched_term, "CYP3A4 inhibitor");

// 7. Split SSRI alias: bare FDASPL SRI maps to serotonergic only; ATC N06AB maps to SSRIs.
const sriTerms = expandClassTerms(["Serotonin Reuptake Inhibitor"]);
assert.ok(sriTerms.includes("serotonergic"));
assert.ok(!sriTerms.includes("ssri") && !sriTerms.includes("ssris"));
const ssriTerms = expandClassTerms(
  ["Serotonin Reuptake Inhibitor"],
  ["N06AB (Selective serotonin reuptake inhibitors)"],
);
assert.ok(ssriTerms.includes("ssri") && ssriTerms.includes("ssris"));

// Label wording below is quoted from the FDA labels the PR reviewer ran against
// (openFDA SPL for simvastatin, clarithromycin, sertraline and mirabegron).
const SIMVA_CONTRA =
  "4 CONTRAINDICATIONS Simvastatin is contraindicated in the following conditions: Concomitant use of strong CYP3A4 inhibitors (select azole anti-fungals, macrolide antibiotics, anti-viral medications, and nefazodone).";
const CLARITHRO_CONTRA =
  "Concomitant administration of clarithromycin tablets with HMG-CoA reductase inhibitors (statins) that are extensively metabolized by CYP3A4 (lovastatin or simvastatin) is contraindicated, due to the increased risk of myopathy, including rhabdomyolysis.";
const SERTRALINE_DDI =
  "Drugs Metabolized by P450 3A4 - In three separate in vivo interaction studies, sertraline was co-administered with cytochrome P450 3A4 substrates, terfenadine, carbamazepine, or cisapride under steady-state conditions. The results of these studies indicated that sertraline did not increase plasma concentrations of terfenadine, carbamazepine, or cisapride. These data indicate that sertraline's extent of inhibition of P450 3A4 activity is not likely to be of clinical significance.";
const MIRABEGRON_CLASSES = [
  "Cytochrome P450 2D6 Inhibitors",
  "beta3-Adrenergic Agonist",
  "Cytochrome P450 3A Inhibitors",
];
const MIRABEGRON_ATC = ["G04BD (Drugs for urinary frequency and incontinence)"];
const EMPTY: LabelSections = { drug_interactions: "", contraindications: "" };
const classed = (name: string, drug_classes: string[], atc_codes?: string[]) => ({
  ...report(name),
  drug_classes,
  ...(atc_codes ? { atc_codes } : {}),
});

// 8. Review defect 1: "strong CYP3A4 inhibitors" must not match a weak CYP3A inhibitor.
const contraSections: LabelSections[] = [{ drug_interactions: "", contraindications: SIMVA_CONTRA }, EMPTY];
const [simvaWeak] = findCoMedicationMentions(
  [report("simvastatin"), classed("mirabegron", MIRABEGRON_CLASSES, MIRABEGRON_ATC)],
  contraSections,
);
assert.equal(simvaWeak.length, 0, "weak CYP3A inhibitor is not a strong-qualified contraindication");
const [simvaStrong] = findCoMedicationMentions(
  [report("simvastatin"), report("clarithromycin")],
  contraSections,
);
assert.deepEqual(
  simvaStrong.map((m) => [m.section, m.match_type, m.matched_term]),
  [["contraindications", "enzyme", "CYP3A4 inhibitor"]],
);
const [simvaDdi] = findCoMedicationMentions(
  [report("simvastatin"), classed("mirabegron", MIRABEGRON_CLASSES, MIRABEGRON_ATC)],
  [{ drug_interactions: SIMVA_CONTRA, contraindications: "" }, EMPTY],
);
assert.deepEqual(
  simvaDdi.map((m) => [m.section, m.matched_term]),
  [["drug_interactions", "CYP3A4 inhibitor"]],
);
const [repaglinide] = findCoMedicationMentions(
  [report("repaglinide"), report("clopidogrel")],
  [
    {
      drug_interactions: "",
      contraindications: "Concomitant use with strong or moderate CYP2C8 inhibitors is contraindicated.",
    },
    EMPTY,
  ],
);
assert.deepEqual(
  repaglinide.map((m) => [m.match_type, m.matched_term]),
  [["enzyme", "CYP2C8 inhibitor"]],
  "strong or moderate accepts a moderate inhibitor",
);

// 9. Review defect 2: ATC "J04AB (Antibiotics)" must not match "macrolide antibiotics".
const rifampinAtc = ["J04AB (Antibiotics)"];
const rifampinTerms = expandClassTerms(["Rifamycin Antibacterial"], rifampinAtc);
assert.ok(!rifampinTerms.includes("antibiotics") && !rifampinTerms.includes("antibiotic"));
assert.ok(rifampinTerms.includes("rifamycin antibacterial"), "FDA EPC/MOA names still scan labels");
for (const section of ["contraindications", "drug_interactions"] as const) {
  const [simvaRif] = findCoMedicationMentions(
    [report("simvastatin"), classed("rifampin", ["Rifamycin Antibacterial"], rifampinAtc)],
    [{ ...EMPTY, [section]: SIMVA_CONTRA }, EMPTY],
  );
  assert.equal(simvaRif.length, 0, `broad ATC name matched in ${section}`);
}

// 10. Review defect 3: "statins ... metabolized by CYP3A4" is not a warfarin warning.
const clarithroClasses = ["Macrolide Antimicrobial", "Cytochrome P450 3A4 Inhibitors"];
const clarithroSections: LabelSections[] = [
  { drug_interactions: "", contraindications: CLARITHRO_CONTRA },
  EMPTY,
];
for (const [other, classes] of [
  ["warfarin", ["Vitamin K Antagonist"]],
  ["tramadol", ["Full Opioid Agonists", "Opioid Agonist"]],
] as Array<[string, string[]]>) {
  const [clarithroOther] = findCoMedicationMentions(
    [classed("clarithromycin", clarithroClasses), classed(other, classes)],
    clarithroSections,
  );
  assert.equal(clarithroOther.length, 0, `statin-scoped sentence matched ${other}`);
}
// A statin is inside the scope the sentence names, so the contraindication still fires
// (the class term "statins" in that same sentence is the earlier match type).
const [clarithroStatin] = findCoMedicationMentions(
  [classed("clarithromycin", clarithroClasses), classed("atorvastatin", ["HMG-CoA Reductase Inhibitor"])],
  clarithroSections,
);
assert.deepEqual(
  clarithroStatin.map((m) => [m.section, m.match_type, m.mentioned_drug]),
  [["contraindications", "class", "atorvastatin"]],
);
const [clarithroGeneric] = findCoMedicationMentions(
  [classed("clarithromycin", clarithroClasses), classed("warfarin", ["Vitamin K Antagonist"])],
  [{ drug_interactions: "", contraindications: "Drugs metabolized by CYP3A4 are contraindicated." }, EMPTY],
);
assert.deepEqual(
  clarithroGeneric.map((m) => [m.match_type, m.matched_term]),
  [["enzyme", "CYP3A4 substrate"]],
  "an unscoped sentence still matches any substrate",
);

// 11. Review defect 4: "not likely to be of clinical significance" is not a warning.
const [sertraline] = findCoMedicationMentions(
  [
    classed("sertraline", ["Serotonin Reuptake Inhibitor", "Cytochrome P450 2D6 Inhibitors"]),
    report("simvastatin"),
  ],
  [{ drug_interactions: SERTRALINE_DDI, contraindications: "" }, EMPTY],
);
assert.equal(sertraline.length, 0, "reassuring CYP3A4 passage reported as a warning");
for (const reassuring of [
  "Fluoxetine is not an inhibitor of CYP3A4.",
  "Drugs Metabolized by CYP3A4 - no increase in plasma terfenadine concentrations occurred with concomitant fluoxetine.",
  "The effect on CYP3A4 substrates is not likely to be of clinical significance.",
  "Coadministration with CYP3A4 substrates produced no clinically significant change.",
]) {
  const [flu] = findCoMedicationMentions(
    [report("fluoxetine"), report("simvastatin")],
    [{ drug_interactions: reassuring, contraindications: "" }, EMPTY],
  );
  assert.equal(flu.length, 0, reassuring);
}
const [fluWarn] = findCoMedicationMentions(
  [report("fluoxetine"), report("simvastatin")],
  [
    { drug_interactions: "Monitor patients taking CYP3A4 substrates for toxicity.", contraindications: "" },
    EMPTY,
  ],
);
assert.deepEqual(
  fluWarn.map((m) => [m.match_type, m.matched_term]),
  [["enzyme", "CYP3A4 substrate"]],
  "a real warning in the same wording family is still reported",
);

// 12. Review defect 5: a shared /g CYP_CLASS_RE left lastIndex set after expandClassTerms,
// so matchAll in extractCypRoles skipped RxClass roles. Nefazodone is not in the curated
// CYP role table and has no ATC codes, so the MOA tag is its only CYP3A4 inhibitor evidence.
const nefazodoneClasses = ["Serotonin Reuptake Inhibitor", "Cytochrome P450 3A4 Inhibitors"];
assert.equal(extractCypRoles(["nefazodone"]).length, 0, "nefazodone is outside the curated table");
assert.ok(
  extractCypRoles(["nefazodone"], nefazodoneClasses).some(
    ([e, r]) => e === "CYP3A4" && r === "inhibitor",
  ),
);
const [simvaNefa] = findCoMedicationMentions(
  [report("simvastatin"), classed("nefazodone", nefazodoneClasses)],
  [{ drug_interactions: "Avoid concomitant use with CYP3A4 inhibitors.", contraindications: "" }, EMPTY],
);
assert.deepEqual(
  simvaNefa.map((m) => [m.match_type, m.matched_term, m.mentioned_drug]),
  [["enzyme", "CYP3A4 inhibitor", "nefazodone"]],
  "RxClass-derived CYP role dropped after expandClassTerms left lastIndex set",
);

// Second review round: wording quoted from the live openFDA labels for ivabradine,
// itraconazole, ranolazine, tizanidine, ramelteon, mavacamten, lurasidone and lomitapide.
const IVABRADINE_CONTRA =
  "4 CONTRAINDICATIONS Ivabradine tablets are contraindicated in patients with: Pacemaker dependence (heart rate maintained exclusively by the pacemaker) [see Drug Interactions (7.3) ] Concomitant use of strong cytochrome P450 3A4 (CYP3A4) inhibitors [see Drug Interactions (7.1) ] Heart rate maintained exclusively by the pacemaker ( 4 ) In combination with strong cytochrome CYP3A4 inhibitors ( 4 )";
const ITRACONAZOLE_CONTRA =
  "Drug Interactions: Coadministration of a number of CYP3A4 substrates are contraindicated with itraconazole. Some examples of drugs for which plasma concentrations increase are: methadone, disopyramide, dofetilide, dronedarone, quinidine, isavuconazole, ergot alkaloids (such as dihydroergotamine, ergometrine (ergonovine), ergotamine, methylergometrine (methylergonovine), irinotecan, lurasidone, oral midazolam, pimozide, triazolam, felodipine, nisoldipine, ivabradine, ranolazine, eplerenone, cisapride,naloxegol, lomitapide, lovastatin, simvastatin, avanafil, ticagrelor, finerenone, voclosporin. In addition, coadministration with colchicine, fesoterodine, and solifenacin is contraindicated in subjects with varying degrees of renal or hepatic impairment, and coadministration with eliglustat is contraindicated in subjects that are poor or intermediate metabolizers of CYP2D6 and in subjects taking strong or moderate CYP2D6 inhibitors. (See PRECAUTIONS: Drug Interactions Section for specific examples.)";
const TIZANIDINE_CONTRA =
  "4 CONTRAINDICATIONS Tizanidine is contraindicated in patients: • taking strong CYP1A2 inhibitors [see Drug Interactions ( 7.1 )].";
const TIZANIDINE_DDI =
  "7.1 Strong CYP1A2 Inhibitors Concomitant use of tizanidine with strong cytochrome P450 1A2 (CYP1A2) inhibitors (e.g., fluvoxamine, ciprofloxacin) is contraindicated. 7.2 Moderate or Weak CYP1A2 Inhibitors Concomitant use of tizanidine with moderate or weak CYP1A2 inhibitors (e.g., zileuton, cimetidine, famotidine) should be avoided.";
const LURASIDONE_CONTRA =
  "• Strong CYP3A4 inducers (e.g., rifampin, avasimibe, St. John’s wort, phenytoin, carbamazepine, etc.) [see Drug Interactions ( 7.1 )].";
/** [match_type, matched_term, excerpt] of *other* in the contraindications of *label*. */
const contra = (label: string, text: string, other: string, classes: string[] = [], ddi = "") =>
  findCoMedicationMentions(
    [report(label), classed(other, classes)],
    [{ drug_interactions: ddi, contraindications: text }, EMPTY],
  )[0]
    .filter((m) => m.section === "contraindications")
    .map((m) => [m.match_type, m.matched_term, m.excerpt]);
const contraTerms = (...args: Parameters<typeof contra>) => contra(...args).map((m) => m.slice(0, 2));

// 13. Round 2, item 1: "strong cytochrome CYP3A4 inhibitors" is strength-qualified.
for (const prefix of [
  "In combination with strong cytochrome ",
  "Concomitant use of strong cytochrome P450 3A4 (",
  "Concomitant use of strong ",
]) {
  assert.deepEqual([...labelStrengthQualifiers(prefix)], ["strong"], prefix);
}
for (const prefix of ["with strong or moderate ", "Moderate to strong cytochrome P450 "]) {
  assert.deepEqual([...labelStrengthQualifiers(prefix)].sort(), ["moderate", "strong"], prefix);
}
for (const other of ["amiodarone", "diltiazem", "ranolazine", "mirabegron"]) {
  assert.deepEqual(
    contra("ivabradine", IVABRADINE_CONTRA, other, ["Cytochrome P450 3A4 Inhibitors"]),
    [],
    `ivabradine + ${other}`,
  );
}
assert.deepEqual(contraTerms("ivabradine", IVABRADINE_CONTRA, "clarithromycin"), [
  ["enzyme", "CYP3A4 inhibitor"],
]);
// Another phrase's strength word does not carry over: ranolazine contraindicates all CYP3A
// inducers, so the moderate inducer efavirenz is still reported.
assert.deepEqual(
  contraTerms(
    "ranolazine",
    "Strong CYP3A inhibitors (e.g., ketoconazole, clarithromycin, nelfinavir) ( 4 , 7.1 ) CYP3A inducers (e.g., rifampin, phenobarbital, St. John's wort) ( 4 , 7.1 )",
    "efavirenz",
  ),
  [["enzyme", "CYP3A4 inducer"]],
);

// 14. Round 2, item 2: itraconazole + eliglustat "in subjects taking" CYP2D6 inhibitors.
for (const other of ["fluoxetine", "paroxetine", "mirabegron"]) {
  assert.deepEqual(contra("itraconazole", ITRACONAZOLE_CONTRA, other), [], `itraconazole + ${other}`);
}
assert.deepEqual(
  contraTerms("itraconazole", ITRACONAZOLE_CONTRA, "eliglustat"),
  [["direct", "eliglustat"]],
  "the third drug itself is the pair the sentence is about",
);
assert.deepEqual(
  contraTerms(
    "eliglustat",
    "Coadministration with eliglustat is contraindicated in subjects taking strong or moderate CYP2D6 inhibitors.",
    "fluoxetine",
  ),
  [["enzyme", "CYP2D6 inhibitor"]],
  "the same condition about the label's own drug (constructed wording) applies to the pair",
);

// 15. Round 2, item 3: "Some examples ... lovastatin, simvastatin" is not every substrate.
for (const other of ["warfarin", "tramadol", "apixaban", "atorvastatin"]) {
  assert.deepEqual(contra("itraconazole", ITRACONAZOLE_CONTRA, other), [], `itraconazole + ${other}`);
}
assert.deepEqual(contraTerms("itraconazole", ITRACONAZOLE_CONTRA, "simvastatin"), [
  ["direct", "simvastatin"],
]);
assert.deepEqual(
  contra(
    "posaconazole",
    "CYP3A4 substrates (pimozide, quinidine): can result in QTc interval prolongation and cases of torsades de pointes (TdP) ( 4.3 , 5.2 , 7.2 )",
    "warfarin",
  ),
  [],
  "the list may sit in the matched sentence",
);
assert.deepEqual(
  contraTerms(
    "ketoconazole",
    "Coadministration of a number of CYP3A4 substrates is contraindicated with ketoconazole tablets. Coadministration with ketoconazole can cause elevated plasma concentrations of these drugs and may increase or prolong both therapeutic and adverse effects.",
    "warfarin",
  ),
  [["enzyme", "CYP3A4 substrate"]],
  "a statement that names no substrate still covers them all",
);

// 16. Round 2, item 4: entries realigned with FDA's table (content current 05/29/2026).
for (const [drug, enzyme, role, strength] of [
  ["phenobarbital", "CYP3A4", "inducer", "moderate"],
  ["ciprofloxacin", "CYP1A2", "inhibitor", "moderate"],
  ["fluoxetine", "CYP2C19", "inhibitor", "strong"],
  ["omeprazole", "CYP2C19", "inhibitor", null], // weak
  ["esomeprazole", "CYP2C19", "inhibitor", null], // not listed
  ["saquinavir", "CYP3A4", "inhibitor", null], // only "saquinavir and ritonavir"
  ["carbamazepine", "CYP2C9", "inducer", null], // weak
  ["st john's wort", "CYP2C19", "inducer", null], // listed for CYP3A only
] as Array<[string, string, string, string | null]>) {
  assert.deepEqual(
    ["strong", "moderate"].filter((s) => cypStrengthSatisfied([drug], enzyme, role, new Set([s]))),
    strength ? [strength] : [],
    `${drug} ${enzyme}`,
  );
}
assert.deepEqual(contra("lurasidone", LURASIDONE_CONTRA, "phenobarbital"), []);
assert.deepEqual(
  contraTerms(
    "mavacamten",
    "• Moderate to strong CYP2C19 inducers or moderate to strong CYP3A4 inducers [see Warnings and Precautions (5.2) , Drug Interactions (7.1) ]",
    "phenobarbital",
  ),
  [["enzyme", "CYP3A4 inducer"]],
);
assert.deepEqual(
  contraTerms("tizanidine", TIZANIDINE_CONTRA, "ciprofloxacin", [], TIZANIDINE_DDI),
  [["enzyme", "CYP1A2 inhibitor"]],
  "the tizanidine label itself names ciprofloxacin as a contraindicated strong inhibitor",
);
assert.deepEqual(
  contra(
    "ramelteon",
    "Fluvoxamine (strong CYP1A2 inhibitor): Increases AUC for ramelteon and should not be used in combination. ( 7.1 )",
    "ciprofloxacin",
  ),
  [],
  "another label's strong CYP1A2 wording does not extend to ciprofloxacin",
);
assert.deepEqual(
  contra(
    "tizanidine",
    TIZANIDINE_CONTRA,
    "ciprofloxacin",
    [],
    "Strong CYP1A2 inhibitors: contraindicated ( 7.1 ) Moderate CYP1A2 inhibitors (e.g., ciprofloxacin): reduce dose ( 7.2 )",
  ),
  [],
  "a sentence naming the drug at another strength (constructed wording) does not count",
);

// 17. Round 2, item 5: "St. John's wort" stays inside its sentence.
assert.deepEqual(contra("lurasidone", LURASIDONE_CONTRA, "enzalutamide"), [
  ["enzyme", "CYP3A4 inducer", LURASIDONE_CONTRA],
]);
assert.deepEqual(contra("lurasidone", LURASIDONE_CONTRA, "rifampin"), [
  ["direct", "rifampin", LURASIDONE_CONTRA],
]);

// 18. Round 2, item 6: FDA lists cyclosporine as weak, so "moderate or strong" excludes it.
const LOMITAPIDE_CONTRA =
  "Concomitant administration of JUXTAPID with moderate or strong CYP3A4 inhibitors, as this can increase JUXTAPID exposure [see Warnings and Precautions (5.6) ].";
assert.deepEqual(contra("lomitapide", LOMITAPIDE_CONTRA, "cyclosporine"), []);
assert.deepEqual(contraTerms("lomitapide", LOMITAPIDE_CONTRA, "diltiazem"), [
  ["enzyme", "CYP3A4 inhibitor"],
]);

console.log("TS Worker co-medication label cross-check passed");
