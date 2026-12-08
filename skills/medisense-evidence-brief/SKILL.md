---
name: medisense-evidence-brief
description: Run deterministic clinical red-flag screening, normalize medications via NLM RxNorm, inspect OpenFDA drug labels and FAERS post-market reaction signals, search recruiting ClinicalTrials.gov v2 studies and PubMed citations, and format an appointment-prep brief with plain-language explanations and verified IDs. Use when a user asks about medication side effects, drug warnings, clinical trials, medical literature, or preparing symptom/medication questions for a doctor visit.
license: MIT
compatibility: Requires Python 3.10+ (standard library only; zero external pip packages or API keys required). Outbound HTTPS is only needed for standalone CLI fallback when Agensi hosted tools or medisense-mcp are not attached.
metadata:
  author: RohanRajesh55
  version: "2.0.0"
---

# MediSense Clinical & Medication Evidence Brief

Produce a **strictly non-diagnostic, educational, and citation-verified** medication-safety and clinical-evidence brief for appointment preparation and literature review. Follow the four-step workflow below strictly in order.

## Requirements & Intended Use
- **Local Runtime Requirements:** Requires **Python 3.10+ standard library only** (`scripts/medisense_lite.py`); **no `pip` packages, ML runtimes, or user API keys required**.
- **Educational Only (Non-Diagnostic):** Strictly for **education, biomedical research lookup, and doctor-visit preparation**. Never diagnose conditions, prescribe treatments, or advise starting/stopping prescription medications without clinician or pharmacist guidance.
- **Safety & Grounding Rules:**
  - Read [clinical_guardrails.md](references/clinical_guardrails.md) before interpreting FAERS counts or FDA boxed warnings.
  - Every cited `PMID:...`, `NCT...`, and `RxCUI:...` identifier **must** appear verbatim in session tool output.

## Step 1: Deterministic Red-Flag Screening (Mandatory First)

Whenever symptoms or clinical notes are present, run the deterministic negation-aware red-flag screen **before** any other lookup:

```bash
python3 scripts/medisense_lite.py red-flags \
  --symptoms "symptom1,symptom2" \
  --context "optional patient context"
```

- If `medisense-mcp` is connected, you may call `screen_red_flags` instead.
- If `acuity == "EMERGENCY"`, **lead immediately** at the very top of your response with the emergency warning and local emergency-escalation instructions before presenting background medication or trial details.

## Step 2: Gather Live Grounded Evidence

Choose the cleanest available execution path in the user's environment:

1. **Prefer connected hosted biomedical tools (Agensi / `medisense-mcp`):**
   - **Agensi hosted tools:** If OpenFDA (drug labels / FAERS adverse events), NLM RxNorm, ClinicalTrials.gov, or PubMed tools are attached in the session, query those hosted tools directly so no local outbound requests are needed, while still running Step 1 (`red-flags`) and Step 4 (`verify-citations`) locally.
   - **`medisense-mcp` server:** If `medisense-mcp` is attached, call `build_evidence_brief` (or `normalize_medication`, `lookup_drug_safety`, `find_clinical_trials`, `search_pubmed_evidence`).
2. **Zero-dependency Python fallback (when no hosted tools are attached):**

```bash
python3 scripts/medisense_lite.py brief \
  --medications "Ozempic,metformin" \
  --symptoms "nausea,fatigue" \
  --condition "type 2 diabetes" \
  --context "started 2 weeks ago"
```

The standalone script uses Python 3.10+ standard library only to normalize drugs via NLM RxNorm, query OpenFDA labels & FAERS reaction counts, fetch recruiting ClinicalTrials.gov v2 studies and PubMed PMIDs, cache public responses locally in SQLite, and emit a `verified_citation_registry`.

## Step 3: Format the Brief

Structure your final response following [evidence_brief.md](templates/evidence_brief.md), keeping language clear and accessible (plain-language summary plus concise clinician/pharmacist questions). Always include the FAERS association-vs-causation caveat whenever citing post-market reaction counts.

## Step 4: Verify Citations & Disclaimer Before Sending

Before replying to the user, check your drafted response against the session's `verified_citation_registry` JSON array:

```bash
python3 scripts/medisense_lite.py verify-citations \
  --registry-json '["PMID:12345678","NCT05551234","RxCUI:2200644"]' \
  --text-file /tmp/draft_brief.md
```

- Piping a draft? Use `--text-file -` to read it from stdin, or `--text "..."` for an inline string.
- If `medisense-mcp` is attached, you may call `verify_citations` instead.
- If `passed` is `false`, remove any unverified IDs and include the mandatory non-diagnostic disclaimer before delivering the response.
