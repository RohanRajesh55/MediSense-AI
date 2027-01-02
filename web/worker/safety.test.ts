import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { screenRedFlags, verifyCitations } from "./safety.ts";

interface Vignette {
  id: string;
  suite: string;
  symptoms?: string[];
  context?: string;
  expected_acuity?: string;
  expected_emergency?: boolean;
  expected_rule_ids?: string[];
  text?: string;
  registry?: string[];
  expected_passed?: boolean;
  expected_unverified?: string[];
}

const vignettesPath = path.resolve(import.meta.dirname, "../../evals/vignettes.json");
const vignettes = JSON.parse(fs.readFileSync(vignettesPath, "utf8")) as Vignette[];

let checked = 0;
for (const c of vignettes) {
  if (c.suite === "red_flag_emergency" || c.suite === "red_flag_control") {
    const res = screenRedFlags(c.symptoms ?? [], c.context ?? "");
    assert.equal(res.acuity, c.expected_acuity, c.id);
    assert.equal(res.is_emergency, c.expected_emergency, c.id);
    if (c.expected_rule_ids) {
      assert.deepEqual(res.matches.map(m => m.rule_id).sort(), [...c.expected_rule_ids].sort(), c.id);
    }
    checked++;
  } else if (c.suite === "citation_grounding") {
    const chk = verifyCitations(c.text ?? "", c.registry ?? [], true);
    assert.equal(chk.passed, c.expected_passed, c.id);
    assert.deepEqual(
      [...chk.unverified_ids].sort(),
      [...(c.expected_unverified ?? [])].sort(),
      c.id,
    );
    checked++;
  }
}

console.log(`TS Worker safety parity passed: ${checked}/${checked} vignettes`);
