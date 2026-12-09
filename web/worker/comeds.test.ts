import assert from "node:assert/strict";
import { cleanLabelText, findCoMedicationMentions, type LabelSections } from "./connectors.ts";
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

console.log("TS Worker co-medication label cross-check passed");
