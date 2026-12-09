# Research & Academic Roadmap

MediSense-AI is built not only as an educational medication-reference tool, but as a **reproducible engineering testbed** for peer-reviewed research in **pharmacovigilance signal detection**, **clinical RAG citation fidelity**, **mechanistic drug-drug interaction (DDI) reasoning**, and **patient-facing safety guardrails**.

Contributions from pharmacology, biomedical informatics, bioengineering, and ML/systems researchers are warmly welcome (co-authorship on benchmark/software manuscripts and JOSS `paper.md` is open to substantial contributors).

---

## Literature-Backed Research Directions

### 1. Statistical Pharmacovigilance Signal Detection (Beyond Raw FAERS Counts)
- **Research Gap:** Raw FAERS adverse-event counts reflect reporting volume and prescription prevalence rather than true risk signals. Recent open-source toolkits (such as *OpenVigil 2*, `ct-safety`, and R/Bioconductor `faers` workflows) combine frequentist and Bayesian disproportionality metrics to filter noisy voluntary reports.
- **Planned Implementation:** Compute $2 \times 2$ contingency **Proportional Reporting Ratio (PRR + $\chi^2$)**, **Reporting Odds Ratio ($\text{ROR}$ with 95% CI, $\text{ROR}_{025} > 1$)**, and **Bayesian Information Component ($\text{IC}_{025}$)** directly via OpenFDA aggregation queries, alongside Evans criteria flags and SVG forest plots in the web workbench.
- **Tracking Issue:** Open in [GitHub Issues](https://github.com/RohanRajesh55/MediSense-AI/issues).

### 2. Mechanistic Pharmacogenomics (PGx) & CYP450 Class Interactions
- **Research Gap:** Recent 2024–2026 DDI and clinical decision support papers (e.g., *arXiv PGx-Knowledge Graph DDI* studies, FDA *M12 Drug Interaction* guidance, and *CPIC RAG-CDS* frameworks) show that exact string/keyword matching on labels hits an information ceiling because labels routinely cite **metabolic enzymes (`CYP2D6`, `CYP2C19`, `CYP3A4`)** and **ATC therapeutic classes** rather than individual drug names.
- **Planned Implementation:** Integrate public **CPIC** (`cpicpgx.org`) gene-drug guidance and **NLM RxClass** ATC/mechanism tagging so co-entered drugs surface class-level and CYP-mediated warnings alongside literal FDA label quotes.

### 3. Clinical-AI Safety Benchmarking (*MedHallu*, *CARE-Bench*, & Adversarial Negation)
- **Research Gap:** Recent safety benchmarks—including **MedHallu** (systematic medical hallucination detection over PubMedQA, 2025), **CARE-Bench** (sequential patient-facing triage calibration and clarifying-question preservation, 2025/2026), and **JAMIA / npj Digital Medicine** clinical negation audits—demonstrate that general-purpose LLMs still hallucinate citations, invert clinical negations under distractor clauses, or prematurely jump to disposition without clarifying ambiguity.
- **Planned Implementation:** Expand `evals/` into a comparative ablation harness measuring **Unguarded LLM** vs. **LLM + MediSense Safety Gates (`screen_red_flags` + `verify_citations`)** across:
  - Controlled paired negation perturbations (affirmative vs. negated vs. family-history vs. multilingual)
  - Asymmetric *Under-Triage Penalty* vs. *Over-Triage Rate* (*CARE-Bench*-style)
  - *Unsupported Sentence Ratio (USR)* and fabricated `PMID`/`NCT`/`RxCUI` rejection (*MedHallu*-style)
  - Calibration on *"Not stated on label"* / abstention scenarios

### 4. Ontology Normalization (SNOMED CT / MedDRA / US–UK Variant Mapping) & Evidence Grading
- **Research Gap:** Consumer phrasing (`"shortness of breath"`, `"heartburn"`, `"diarrhoea"`) often diverges from structured FDA MedDRA preferred terms (`"DYSPNOEA"`, `"DYSPEPSIA"`, `"DIARRHOEA"`). Likewise, PubMed search relevance mixes case reports alongside systematic reviews and retracted articles.
- **Planned Implementation:** Crosswalk consumer symptom phrases to MedDRA/SNOMED synonyms and grade `PubMedArticle` entries using NCBI `pub_types` hierarchy (Meta-Analysis / Systematic Review -> RCT -> Observational Study -> Case Report) with explicit retraction alerts.

---

## Target Publication Venues & Packaging Path
1. **Journal of Open Source Software (JOSS):** `paper/paper.md` + `paper/paper.bib` highlighting MediSense-AI's cross-runtime safety architecture, offline 58+ vignette benchmark, `CITATION.cff`, and Zenodo archive DOI.
2. **Biomedical Informatics & Clinical Safety Venues:** Comparative empirical benchmark manuscript (*JAMIA Open*, *npj Digital Medicine*, *PLOS Digital Health*, or *ACL BioNLP* shared evaluation) quantifying deterministic pre-gate triage + post-generation citation verification vs. baseline LLMs.
