"""Reproduce the synthetic Arabic/English code-switch regression audit.

Run against this tree or a separate checkout of the baseline. These are
software-rule assertions, not clinician-adjudicated clinical outcomes.
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "evals" / "vignettes.json")
    args = parser.parse_args()
    sys.path.insert(0, str(args.source_root.resolve() / "src"))
    from medisense.safety.red_flags import screen_red_flags

    rows = []
    for case in json.loads(args.fixtures.read_text(encoding="utf-8")):
        if not case["id"].startswith("RF-AR-"):
            continue
        result = screen_red_flags(case["symptoms"], case["context"])
        actual_rules = sorted(match.rule_id for match in result.matches)
        expected_rules = sorted(case["expected_rule_ids"])
        rows.append({
            "id": case["id"],
            "linguistic_register": case.get("linguistic_register", "unlabeled_original"),
            "expected": case["expected_acuity"],
            "actual": result.acuity,
            "expected_rules": expected_rules,
            "actual_rules": actual_rules,
            "missed_expected_emergency": case["expected_emergency"] and not result.is_emergency,
            "unexpected_emergency": not case["expected_emergency"] and result.is_emergency,
        })
    if not rows:
        raise SystemExit("No RF-AR fixture cases found")
    def summarize(group: list[dict]) -> dict:
        return {
            "cases": len(group),
            "exact_acuity": sum(r["expected"] == r["actual"] for r in group),
            "exact_rule_set": sum(r["expected_rules"] == r["actual_rules"] for r in group),
            "missed_expected_emergencies": sum(r["missed_expected_emergency"] for r in group),
            "unexpected_emergencies": sum(r["unexpected_emergency"] for r in group),
            "expected_emergencies": sum(r["expected"] == "EMERGENCY" for r in group),
            "expected_non_emergencies": sum(r["expected"] != "EMERGENCY" for r in group),
        }

    grouped = defaultdict(list)
    for row in rows:
        grouped[row["linguistic_register"]].append(row)
    print(json.dumps({
        "summary": summarize(rows),
        "by_register": {name: summarize(group) for name, group in sorted(grouped.items())},
        "cases": rows,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
