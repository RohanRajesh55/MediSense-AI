"""Check explicit denial and conservative scope controls across all three runtimes.

Generated synthetic checks of the existing English rule inventory, not clinical
labels. Run with the project dev environment and Node.js 22+.
"""

import importlib.util
import itertools
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medisense.safety.red_flags import screen_red_flags  # noqa: E402

CUES = (
    "ماعنديش", "ma 3indich", "ma3indish", "ليس عندي", "لا أعاني من", "ليس لدي", "ma 3indi",
)
TERMS = (
    ("chest pain", "RF-ACS-01"),
    ("difficulty breathing", "RF-AIRWAY-02"),
    ("slurred speech", "RF-NEURO-03"),
    ("vomiting blood", "RF-BLEED-07"),
)


def generated_cases():
    for cue, ((first, first_rule), (second, second_rule)) in itertools.product(
        CUES, itertools.permutations(TERMS, 2)
    ):
        denial = f"{cue} {first}"
        both = sorted([first_rule, second_rule])
        yield from (
            (denial, []),
            (denial + ".", []),
            (denial + "?", [first_rule]),
            (denial + "؟", [first_rule]),
            ("maybe " + denial, [first_rule]),
            (denial + " right now", [first_rule]),
            (f"{denial} and {second}", both),
            (f"{denial} أو {second}", both),
            (f"{denial}، لدي {second}", [second_rule]),
            (f"{denial} walakin 3andi {second}", [second_rule]),
            (f"{denial}; {first}", [first_rule]),
            (f"{first}; {denial}", [first_rule]),
        )


def main():
    cases = list(generated_cases())
    spec = importlib.util.spec_from_file_location(
        "medisense_lite",
        ROOT / "skills/medisense-evidence-brief/scripts/medisense_lite.py",
    )
    assert spec and spec.loader
    lite = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lite)
    for context, expected in cases:
        result = screen_red_flags([], context)
        compact = lite.run_red_flags([], context)
        assert sorted(m.rule_id for m in result.matches) == expected, context
        assert sorted(m["rule_id"] for m in compact["matches"]) == expected, context
        expected_acuity = "EMERGENCY" if expected else "ROUTINE"
        assert result.acuity == compact["acuity"] == expected_acuity, context

    module = (ROOT / "web/worker/safety.ts").as_uri()
    script = f"""
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {{ screenRedFlags }} from {json.dumps(module)};
for (const [context, expected] of JSON.parse(fs.readFileSync(0, 'utf8'))) {{
  const result = screenRedFlags([], context);
  assert.deepEqual(result.matches.map(m => m.rule_id).sort(), expected, context);
  assert.equal(result.acuity, expected.length ? 'EMERGENCY' : 'ROUTINE', context);
}}
"""
    subprocess.run(
        ["node", "--input-type=module", "-e", script],
        input=json.dumps(cases, ensure_ascii=False), text=True, check=True,
    )
    print(f"Passed {len(cases)} generated scope cases in all three runtimes.")


if __name__ == "__main__":
    main()
