---
title: 'MediSense-AI: Deterministic Safety Screening, Pharmacovigilance Signal Detection, and Grounded Biomedical Evidence Retrieval'
tags:
  - Python
  - TypeScript
  - pharmacovigilance
  - clinical-ai
  - pharmacogenomics
  - medication-safety
  - model-context-protocol
authors:
  - name: Rohan Rajesh
    affiliation: 1
affiliations:
  - name: Independent Researcher
    index: 1
date: 09 December 2026
bibliography: paper.bib
---

# Summary

Large language models (LLMs) frequently hallucinate biomedical identifiers (`PMID`, `NCT`, `RxCUI`), misclassify negated symptoms during patient history screening, and cite raw post-market adverse event counts without baseline disproportionality statistics or causal caveats. **MediSense-AI** is an open-source, MIT-licensed biomedical evidence and clinical-AI safety platform designed for researchers, pharmacology students, and patients preparing for clinical appointments. Rather than replacing clinical judgment or generating unverified medical prose, MediSense-AI enforces a deterministic pre- and post-generation safety layer across three synchronized runtimes:

1. **Python Core, FastAPI REST API, and Model Context Protocol (MCP) Server** (`medisense-ai` on PyPI; `io.github.RohanRajesh55/medisense-ai` in the official MCP Registry).
2. **React 19 + Cloudflare Edge Worker Web Workbench** deployed live at `https://medisense-ai.pages.dev` with strict Content Security Policy (`script-src 'self'`, `style-src 'self'`), zero `innerHTML`/`dangerouslySetInnerHTML` sinks, and zero user-query or Protected Health Information (PHI) database persistence.
3. **Zero-Dependency Portable Agent Skill CLI** (`skills/medisense-evidence-brief/scripts/medisense_lite.py`), implemented strictly using Python 3.10+ standard library modules for sandboxed AI agents.

All three runtimes share verified parity over deterministic clinical red-flag rules, live multi-source evidence retrieval, pharmacovigilance disproportionality statistics, pharmacogenomic annotations, and post-generation citation verification.

# Statement of Need

Clinical-AI prototypes often rely on naive vector retrieval or uncalibrated LLM generation over drug monographs. This leaves three recurring failure modes in educational and decision-support tools:

- **Negation blindness and false escalation:** Naive keyword matching flags benign or negated notes (*"no chest pain"*, *"sin dolor de pecho"*, *"family history of bleeding"*) as emergencies, producing false-positive alerts that induce alarm fatigue.
- **Unnormalized adverse event reporting:** Presenting raw FDA Adverse Event Reporting System (FAERS) counts alone obscures background event prevalence across all marketed drugs and misleads students and patients about disproportionate risk signals.
- **Citation hallucination and siloed data sources:** Standalone wrappers rarely bridge NLM RxNorm drug normalization with FDA Established Pharmacologic Classes (RxClass), actionable gene-drug dosing guidelines (CPIC), MedDRA-aware lay symptom matching, ClinicalTrials.gov v2 eligibility criteria, and NCBI PubMed evidence-hierarchy classification with retraction detection.

MediSense-AI addresses these gaps with a reproducible, deterministic architecture where external identifiers (`PMID`, `NCT`, `RxCUI`) can be cryptographically/programmatically verified against the session evidence registry before any generated summary reaches an end user.

# Architecture and Core Capabilities

## 1. Multilingual Negation-Aware Red-Flag Screening

Inspired by NegEx [@chapman2001negex], MediSense-AI evaluates clinical inputs against curated red-flag rules (covering acute coronary syndrome, airway compromise, stroke, severe cutaneous adverse reactions, sepsis, hemorrhage, serotonin syndrome, and anticoagulant bleeding) across sentence and clause boundaries. Prefix negation cues in English, Spanish, and French, post-posed Hinglish negation cues (`nahi`, `nahin`), assertion breaks (`has`, `with`, `presents with`), family-history exclusions, and benign mask phrases (*"hay fever"*, *"fever blister"*) prevent false escalation while preserving full emergency recall.

## 2. Pharmacovigilance Disproportionality & Pharmacogenomics

Drug queries normalize brand names and misspellings via NLM RxNorm [@bodenreider2004rxnorm] (with a 0.75 normalized Levenshtein candidate gate) and concurrently query:

- **OpenFDA Structured Labels & FAERS Totals:** Extracts boxed warnings, special-population subsections (pregnancy, lactation, pediatric, geriatric), MedDRA synonym-bridged symptom matches (e.g., *heartburn* $\leftrightarrow$ *dyspepsia*, *emesis* $\leftrightarrow$ *vomiting*), and computes four standard $2\times 2$ pharmacovigilance disproportionality measures for top reactions: Proportional Reporting Ratio (**PRR**) with Yates-corrected $\chi^2$ [@evans2001prr], Reporting Odds Ratio (**ROR**) with 95% Wald confidence intervals [@rothman2004ror], and the Bayesian Confidence Propagation Neural Network lower bound ($\text{IC}_{025}$) [@bate1998bcpnn].
- **NLM RxClass (`FDASPL`) & CPIC Guidelines:** Retrieves FDA Established Pharmacologic Classes and Mechanism-of-Action tags, enabling class-level co-medication interaction cross-checks (e.g., matching a drug class label mention of *NSAIDs* to co-entered *ibuprofen*), alongside peer-reviewed CPIC Level A/B pharmacogenomic gene-drug pairs [@relling2011cpic] whose supporting PMIDs feed directly into the verified citation registry.

## 3. Clinical Trials, Literature Evidence Hierarchy & Citation Verification

MediSense-AI searches recruiting (or active/completed fallback) ClinicalTrials.gov v2 records with extracted study type, age, sex, and healthy-volunteer eligibility metadata, and queries NCBI PubMed with explicit E-utilities rate pacing (3 req/s unauthenticated, 10 req/s with `PUBMED_API_KEY`). Publication types are mapped deterministically to study evidence levels [@sackett1996ebm] and screened for `Retracted Publication` flags. Every draft response can then be verified via `/api/v1/verify-citations` or `verify_citations` to confirm that every cited `PMID`, `NCT`, and `RxCUI` appears verbatim in retrieved session outputs alongside the educational disclaimer.

# Evaluation and Reproducibility

An offline deterministic benchmark (`evals/run_evals.py`) executes 146 synthetic software regression vignettes across four suites (`red_flag_emergency`, `red_flag_control`, `drug_safety`, `citation_grounding`) using mocked HTTP transports, achieving **146/146 (100.0%)** fixture pass rate:

| Evaluation Metric | MediSense-AI | Naive Keyword Baseline |
| :--- | :---: | :---: |
| Overall Benchmark Pass Rate (146 vignettes) | **100.0%** (146/146) | -- |
| Emergency Red-Flag Recall (83 cases) | **100.0%** | 100.0% |
| Negation & Context Control False-Positive Rate (49 cases) | **0.0%** | 100.0% |
| Triage F1 Score (132 triage vignettes) | **100.0%** | 77.2% |
| RxNorm + OpenFDA Label/Synonym Accuracy (8 cases) | **100.0%** | -- |
| Hallucinated Citation & Disclaimer Catch Rate (6 cases) | **100.0%** | -- |

The Arabic–English code-switch regression cases distinguish Moroccan Darija-targeted forms from Modern Standard Arabic, shared Arabic forms and mixed-register cues. All expected labels are deterministic software-rule assertions on synthetic text; these pass rates do not establish clinical sensitivity, specificity, or general Arabic symptom recognition.

Unit, integration, security (zero `innerHTML`, zero D1 PHI persistence, trusted proxy rate limiting), and cross-runtime parity tests run continuously via GitHub Actions across Python (`pytest`, `ruff`, standalone ZIP skill smoke tests) and Node/TypeScript (`npm test`, Vite production build). Released source archives are preserved on Zenodo (`10.5281/zenodo.24993317`; all-versions concept DOI `10.5281/zenodo.24993316`).

# References
