# Arabic–English and Moroccan Darija–English code-switch safety regression audit

This candidate research contribution addresses the Arabic code-switching portion of #46. It distinguishes **Moroccan Darija-targeted** lexical forms from **Modern Standard Arabic (MSA)** and shared Arabic forms rather than treating them as a single dialect. It tests existing English symptom terms with selected first-person cues written in Arabic script or Latin/Arabizi transliteration. It does not translate medical terminology or introduce medical rules or treatment recommendations.

## Method

The original 49 synthetic cases (RF-AR-01–49) are preserved without changing the original contexts or expected rule sets. The revision adds 21 cases (RF-AR-50–70), for 70 in total:

- 37 Darija-targeted cases: the circumfix forms `ما عنديش`, `ماعنديش`, `ma 3andich`, `ma 3indich` and related spelling variants. These forms are intended to represent Moroccan usage, not exclusive evidence of a Moroccan speaker.
- 15 MSA cases: `لدي`, `ليس لدي`, `ليس عندي`, `أعاني من`, `لا أعاني من` and selected transliterations. These are deliberately code-switched with the English symptom lexicon, not necessarily natural fully Arabic sentences.
- 17 shared Arabic cases, including suffixless `ما عندي` / `ma 3andi` and shared positive possessive forms. They are not counted as specifically Moroccan Darija. The human-reviewed spelling `ma 3indi` is tested in the separate generated scope matrix.
- One mixed Arabic-register case.

The new cue recognizers require an explicit first-person denial occupying the entire single-term clause; neither Darija nor MSA scope is extended to coordinated symptoms, questions, uncertainty, or trailing modifiers. Arabic contrast markers and punctuation reset existing clause scope. Existing later/emergent symptom handling from #66 is retained. Python, TypeScript and the standalone zero-dependency script implement the same behavior. The fixtures check exact rule identifiers as well as acuity. The [linguistic review sheet](ARABIC_DARIJA_REVIEW.md) lists each input and register.

## Reproduction

Historical baseline (before #65): `595b5db5f884414ae879ede1e5f7f248af1848d3`. Latest upstream main after #66: `92d1abfd6dc28c1eb8ef73fb035269d7d374cd2d`.

From the candidate checkout:

```bash
python -m pip install -e '.[dev]'
git worktree add --detach ../medisense-main 92d1abfd6dc28c1eb8ef73fb035269d7d374cd2d
python evals/audit_arabic_negation.py --source-root ../medisense-main
python evals/audit_arabic_negation.py
python evals/run_evals.py
python evals/audit_arabic_scope_matrix.py
pytest -q
cd web && npm ci && npm test && npm run build
```

The historical 49-case audit on the original inputs reproduced the previously reported baseline: 30/49 exact acuity, 25/49 exact rule set, 4/33 expected emergency flags missed, 14/16 unexpected emergency flags. That earlier result is not the baseline for the expanded 70-case comparison.

| Register (70-case audit) | #66 main: exact acuity | #66 main: exact rule set | Revised: exact acuity and rule set |
| --- | ---: | ---: | ---: |
| Darija-targeted | 24/37 | 18/37 | 37/37 |
| Modern Standard Arabic | 11/15 | 10/15 | 15/15 |
| Shared Arabic | 14/17 | 14/17 | 17/17 |
| Mixed Arabic registers | 1/1 | 1/1 | 1/1 |
| **Total** | **50/70** | **43/70** | **70/70** |

On the expanded audit, #66 main and the revised candidate both flag all 49 expected emergencies. The candidate additionally removes all 19 unexpected emergency flags in 21 non-emergency cases on #66 main. The full offline suite is 146/146, including 76 upstream cases, 49 original #65 cases and 21 new cases. An additional generated matrix of 1,008 scope checks passed in all three runtimes: single-term denials, questions, uncertainty, coordination, and later or earlier affirmative clauses.

## Limits and review

These are deliberately constructed unit/regression cases, not a random sample of patient language or clinician-adjudicated cases. Apparent recall and false-positive rates apply only to these software fixtures, not clinical performance. The register labels are intended categories for the specified examples, not a language identifier; spelling and usage vary across Arabic varieties. Fully Arabic symptom recognition, Urdu, German and Portuguese, comprehensive dialect variation and complex negation attachment remain outside scope. For uncertainty, the gate retains possible alerts rather than assuming that a symptom was denied.

Anas Bedraoui confirmed a human linguistic review of the 70 exact examples on 2 January 2027 and clarified the suffixless Arabic `ma 3indi` versus the Moroccan Darija `ma 3indich`. The corrected Arabic spelling is covered separately by the generated scope checks. Clinical review is separate and has not been performed. Neither apparent performance nor the synthetic fixtures establishes fitness for clinical use. No patient data, clinical decisions, live model or paid API was used. The code and fixture drafts were AI-assisted.
