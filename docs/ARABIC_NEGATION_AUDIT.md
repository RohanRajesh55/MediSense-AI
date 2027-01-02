# Arabic–English code-switch safety regression audit

This is a candidate research contribution to #46 (Arabic portion only).
It tests existing English symptom terms with explicit Arabic first-person
negation in native script or Latin transliteration; it does not introduce
medical rules, medical terminology translations, or treatment recommendations.

## Method

The 49 original synthetic cases in `evals/vignettes.json` (RF-AR-01–49)
include 12 affirmative/negated pairs, plus 25 mixed-field, reversal,
contrast, punctuation, casing, whitespace, and uncertain-scope controls.
The expected rule identifiers and acuity categories are drawn from
the existing gate's rule inventory, not independent clinical labels.
For example, a mixed statement denying one symptom and affirming another
must match the second rule, not merely return the same acuity.

The new cue recognizes only an explicit first-person denial occupying an
entire single-term clause. It intentionally does not suppress coordinated
terms, questions, or uncertain free text. Arabic contrast markers and
punctuation reset the existing clause-level scope; explicit positive
first-person assertions terminate existing prefix negation scope.
Python, TypeScript and the standalone zero-dependency script implement
the same behavior. The fixtures test expected rule identifiers as well
as overall acuity.

## Reproduction

Baseline: `595b5db5f884414ae879ede1e5f7f248af1848d3`.

From the candidate checkout:

```bash
python -m pip install -e '.[dev]'
git worktree add --detach ../medisense-baseline 595b5db5f884414ae879ede1e5f7f248af1848d3
python evals/audit_arabic_negation.py --source-root ../medisense-baseline
python evals/audit_arabic_negation.py
python evals/run_evals.py
pytest -q
cd web && npm ci && npm test && npm run build
```

| Synthetic fixture metric | Baseline | Candidate |
| --- | ---: | ---: |
| Exact acuity | 30/49 | 49/49 |
| Exact matched rule set | 25/49 | 49/49 |
| Missed expected emergency | 4/33 | 0/33 |
| Unexpected emergency | 14/16 | 0/16 |

The existing 60 offline-mocked cases still pass; the expanded suite passes
109/109. The TypeScript Worker verifies all 101 applicable safety and citation
fixtures, and the portable script is tested against the Python gate.

## Limits and review

These are deliberately constructed unit/regression cases, not a random sample
of patient language or clinician-adjudicated cases. Neither apparent recall nor
false-positive rates should be generalized to clinical performance.
The rule handles only a small set of first-person expressions and existing
English symptom terms. Fully Arabic text, Urdu, German and Portuguese,
negation of historical symptoms, uncertainty following punctuation,
clause attachment, and unlisted spelling variants are out of scope.
The conservative behavior can produce false positives for unclear text.
Linguistic review by Arabic speakers and independent clinical review are
required before clinical deployment or inclusion as clinically validated
vignettes in a paper. No patient data, clinical decisions, live model or paid
API were used; these were software tests and synthetic examples only.
