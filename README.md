<p align="left">
  <img src="web/public/medisense-logo.png" width="190" alt="MediSense" />
</p>

# MediSense-AI

[![Live Web App](https://img.shields.io/badge/Web_App-medisense--ai.pages.dev-0F766E?style=flat-square)](https://medisense-ai.pages.dev)
[![Agensi Skill](https://img.shields.io/badge/Agensi_Skill-MediSense_Evidence_Brief-1f6feb?style=flat-square)](https://www.agensi.io/skills/medisense-evidence-brief)
[![PyPI](https://img.shields.io/pypi/v/medisense-ai?style=flat-square&color=0F766E)](https://pypi.org/project/medisense-ai/)
[![Glama MCP](https://glama.ai/mcp/servers/RohanRajesh55/MediSense-AI/badges/score.svg)](https://glama.ai/mcp/servers/RohanRajesh55/MediSense-AI)
[![MCPRush](https://img.shields.io/badge/MCPRush-MCP_Directory-0F766E?style=flat-square)](https://mcprush.com/to/medisense-clinical-medication-evidence-mcp?ref=badge)
[![License: MIT](https://img.shields.io/badge/License-MIT-0F766E?style=flat-square)](LICENSE)
[![Release](https://img.shields.io/github/v/release/RohanRajesh55/MediSense-AI?style=flat-square&color=0F766E)](https://github.com/RohanRajesh55/MediSense-AI/releases/tag/v2.1.1)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24993317.svg)](https://doi.org/10.5281/zenodo.24993317)
[![CI](https://img.shields.io/github/actions/workflow/status/RohanRajesh55/MediSense-AI/ci.yml?branch=main&style=flat-square)](https://github.com/RohanRajesh55/MediSense-AI/actions)
[![Good First Issues](https://img.shields.io/github/issues/RohanRajesh55/MediSense-AI/good%20first%20issue?style=flat-square&label=good%20first%20issues&color=0F766E)](https://github.com/RohanRajesh55/MediSense-AI/issues?q=is%3Aopen+label%3A%22good+first+issue%22)

- **Live Web Workbench:** [https://medisense-ai.pages.dev](https://medisense-ai.pages.dev)
- **PyPI Package:** [https://pypi.org/project/medisense-ai/](https://pypi.org/project/medisense-ai/) (`pip install medisense-ai`)
- **Official MCP Registry:** `io.github.RohanRajesh55/medisense-ai` ([server.json](server.json))
- **Agensi Skill Marketplace:** [MediSense Evidence Brief on Agensi](https://www.agensi.io/skills/medisense-evidence-brief)
- **Glama MCP Listing:** [https://glama.ai/mcp/servers/RohanRajesh55/MediSense-AI](https://glama.ai/mcp/servers/RohanRajesh55/MediSense-AI)
- **MCPRush MCP Listing:** [https://mcprush.com/rohanrajesh55/medisense-clinical-medication-evidence-mcp](https://mcprush.com/rohanrajesh55/medisense-clinical-medication-evidence-mcp)
- **Skill ZIP Release (`v2.1.1`):** [medisense-evidence-brief.zip](https://github.com/RohanRajesh55/MediSense-AI/releases/tag/v2.1.1)
- **Zenodo Archive (`v2.1.0` DOI):** [10.5281/zenodo.24993317](https://doi.org/10.5281/zenodo.24993317) (All versions: [10.5281/zenodo.24993316](https://doi.org/10.5281/zenodo.24993316))

<p align="center">
  <img src="docs/social-preview.png" alt="MediSense-AI overview card" width="760" />
</p>

**Evidence-grounded medication safety, clinical trial discovery, and deterministic red-flag triage** built from a shared safety and retrieval specification across three targets:

1. **Clinical Web Workbench (`web/`):** Light-mode **React 19 + TypeScript + Vite + Tailwind CSS v4** app hosted on **Cloudflare Pages + Edge Worker (`_worker.js`)**, backed by **Cloudflare D1** strictly for public FDA/NIH API caching (`api_cache`, zero server-side PHI/query storage).
2. **Cross-IDE MCP Server (`medisense-mcp`) & FastAPI (`render.yaml`):** Python `mcp` (`MCPServer` / `FastMCP` compatible) server for Claude Code, Cursor, Codex, and Antigravity, plus a production-hardened FastAPI backend.
3. **Zero-Dependency `SKILL.md` Bundle (`skills/medisense-evidence-brief/`):** Pure Python 3.10+ standard-library CLI + rubric/template package validated for Agensi.io and sandboxed agent environments.

> [!WARNING]
> **Medical Disclaimer:** MediSense-AI is strictly for **educational, research, and appointment-preparation purposes**. It is not a medical device and does not provide medical advice, diagnosis, or treatment. Always consult a qualified healthcare professional or pharmacist before changing medications or care.

---

## What Makes MediSense Different (Novelty & Design)

Most AI health demos wrap an LLM around a static Kaggle symptom CSV—hallucinating conditions, inventing citations, and offering zero verification. MediSense solves four real-world problems instead:

1. **Zero-Hallucination Live Evidence (No LLM Required on the Web):** Every FDA boxed warning, FAERS reaction chart, recruiting study, and PubMed article on the web workbench comes directly from official **NLM RxNorm**, **OpenFDA**, **ClinicalTrials.gov v2**, and **NCBI PubMed** APIs—formatted into scannable bullet points and SVG visualizations without generative guesswork.
2. **Bidirectional Safety Guardrails (Pre-Gate + Post-Audit):**
   - *Pre-lookup:* Deterministic clause-level negation-aware triage (`"no chest pain"` suppressed vs `"no fever, though my chest feels tight"` flagged, plus indirect stroke/ACS phrasing, family-history suppression, and Spanish / French / Hindi-English negation such as `"sin dolor de pecho"`, `"pas de douleur thoracique"`, and `"chest pain nahi hai"`).
   - *Post-generation:* `verify_citations` audits drafted text against the session's verified `PMID`/`NCT`/`RxCUI` registry and blocks fabricated IDs or missing disclaimers.
3. **Cross-Runtime Parity Engineering:** Identical safety rules and connector contracts run across **Edge TypeScript (Cloudflare Worker)**, **Python (`FastAPI` + `MCPServer`)**, and a **zero-dependency stdlib CLI** (`<200ms` startup, no `torch`/`faiss`), verified by automated cross-language parity tests.
4. **Privacy-First Caching:** Public reference responses are cached in D1 (`api_cache`), while user symptoms/medications stay exclusively in browser `localStorage` with a one-click clear control.

---

## Architecture

```mermaid
flowchart TB
    WebUI["React 19 + Tailwind CSS v4 (web/src/)"] -->|"POST /api/v1/*"| EdgeWorker["Cloudflare Worker (web/worker/)"]
    EdgeWorker --> D1["Cloudflare D1 (Public API Cache Only)"]
    EdgeWorker --> APIs["NLM RxNorm · OpenFDA Labels & FAERS · ClinicalTrials.gov v2 · PubMed"]

    PyService["Python Core (src/medisense/)"] --> APIs
    PyService --> MCP["medisense-mcp (8 MCP Tools)"]
    PyService --> FastAPI["FastAPI Backend (render.yaml optional)"]
    Skill["SKILL.md + stdlib medisense_lite.py"] -->|"Zero pip deps"| APIs
```

### Web Workbench Pages
- **Home:** Overview, 3-step verification flow, official FDA/NIH data sources summary, FAQ accordion, and 3 one-click clinical examples (`Ozempic + type 2 diabetes`, `Advil + stomach pain`, `Emergency red-flag test`).
- **Evidence Lookup:** Guided medication/condition/symptom form with `Cmd/Ctrl + Enter` submit, `AbortController` cancellation, triage banner, bulleted FDA label breakdowns, FAERS horizontal reaction charts, ClinicalTrials responsive table/cards, expandable PubMed citations, collapsed `Technical Source Log`, and a client-side doctor-visit export (`Download summary (.md)` + `Print / save as PDF` print view) that keeps the non-diagnostic disclaimer and never uploads or stores the brief.
- **Emergency Guide:** Reference table/cards of the 12 red-flag rules plus an interactive phrasing/negation tester using international emergency wording (`112 / 911 / 999`).
- **Citation Checker:** Deterministic verifier for checking drafted summaries against verified `PMID`/`NCT`/`RxCUI` IDs.
- **Guide & Legal Policies:** Plain-English user guide, unobtrusive developer integration snippets (MCP, REST API, CLI), collapsible engineering regression summary, and footer-linked **Disclaimer**, **Privacy Policy**, and **Terms of Use**.

---

## Quick Start

### 1. Web App (React + Tailwind + Cloudflare Workers + D1)

```bash
cd web
npm install

# Apply schema locally (public api_cache only) and start dev server
npx wrangler d1 migrations apply medisense-db --local
npm run dev
```

Deploy updates to **Cloudflare Pages** (`https://medisense-ai.pages.dev`) or **Cloudflare Workers**:

```bash
cd web
npx wrangler login
npm run deploy:pages   # builds client + _worker.js + _routes.json and deploys to Pages
# or `npm run deploy` to deploy as a Worker with custom domain routing
```

### 2. Python Package, MCP Server & FastAPI

```bash
pip install medisense-ai   # or `pip install -e ".[dev]"` for local development
medisense-api              # http://127.0.0.1:8000 (serves built web UI + /docs + /healthz + /readyz)
medisense-mcp              # stdio MCP server for Claude Code, Cursor, Codex, Antigravity
```

Connect `medisense-mcp` in Claude Code, Cursor, or any MCP client (`~/.claude.json` or `.cursor/mcp.json`) via PyPI `uvx` or local install:

```json
{
  "mcpServers": {
    "medisense": {
      "command": "uvx",
      "args": ["--from", "medisense-ai", "medisense-mcp"]
    }
  }
}
```

#### Inspect on Glama & MCPRush
Explore the MediSense MCP server listing on **[Glama](https://glama.ai/mcp/servers/RohanRajesh55/MediSense-AI)** and **[MCPRush](https://mcprush.com/to/medisense-clinical-medication-evidence-mcp?ref=badge)** before installing to:
- Browse all 8 exposed MCP tools (`screen_red_flags`, `normalize_medication`, `lookup_drug_safety`, `find_clinical_trials`, `search_pubmed_evidence`, `verify_citations`, `audit_external_citations`, `build_evidence_brief`) and check the server's quality & security score.
- Test tool calls interactively in your browser using **[MCP Inspector](https://glama.ai/mcp/inspector)**.

<p align="left">
  <a href="https://mcprush.com/rohanrajesh55/medisense-clinical-medication-evidence-mcp">
    <img width="380" height="200" src="https://mcprush.com/badge/medisense-clinical-medication-evidence-mcp/card.svg" alt="MediSense Clinical &amp; Medication Evidence MCP server" loading="lazy" />
  </a>
</p>

### 3. Documentation, Research & Contributing

- **Integration Manual (MCP, REST API, `SKILL.md` CLI, Custom Domains & Render):** [docs/INTEGRATION.md](docs/INTEGRATION.md)
- **Research & Academic Roadmap (FAERS PRR/ROR, CPIC PGx, MedHallu / CARE-Bench & JOSS):** [docs/RESEARCH_ROADMAP.md](docs/RESEARCH_ROADMAP.md)
- **Contributor Guide & Cross-Runtime Parity Rules:** [CONTRIBUTING.md](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Security Policy](SECURITY.md)
- **Open Tasks (Bio, Pharmacology & CS/ML):** [Browse GitHub Issues](https://github.com/RohanRajesh55/MediSense-AI/issues?q=is%3Aopen) · [Starter `good first issue` list](https://github.com/RohanRajesh55/MediSense-AI/issues?q=is%3Aopen+label%3A%22good+first+issue%22)
- **Questions, Co-Authorship & Ideas:** [GitHub Discussions](https://github.com/RohanRajesh55/MediSense-AI/discussions)

If MediSense-AI helps your research, coursework, or clinical engineering workflow, please **star the repo** and cite it via GitHub's **"Cite this repository"** button ([CITATION.cff](CITATION.cff)).

---

## Offline Regression & Safety Suite

> [!NOTE]
> The 146-vignette suite ([evals/results.md](evals/results.md)) is an **offline mocked regression & safety check** for engineers and contributors—verifying rule triggers, negation handling, mocked RxNorm/OpenFDA mapping, and fake-ID blocking—not a clinical accuracy study. The multilingual regression set distinguishes Moroccan Darija-targeted, Modern Standard Arabic, shared Arabic, and mixed Arabic-register code-switch cues; it is not a full Arabic symptom-recognition benchmark.

```bash
ruff check src tests evals scripts skills
pytest -v
python3 evals/run_evals.py
python3 scripts/validate_skill.py --skill-dir skills/medisense-evidence-brief --build-zip dist/medisense-evidence-brief.zip
cd web && npm test && npm run build
```

| Suite | Result | Coverage |
| :--- | :---: | :--- |
| **Offline Regression Total** | **146/146 (100.0%)** | Deterministic mocked API + rule vignettes |
| **Emergency Red-Flag Recall** | **100.0%** | 83/83 expected emergency fixtures (ACS, stroke, SJS/TEN, airway, sepsis, GI bleed, crisis, serotonin syndrome, anticoagulant bleeding, multilingual) |
| **Negation & Family History Controls** | **0.0% FP** | 0/49 unexpected emergency flags across negated & relative-history phrases |
| **Medication Mapping (Mocked)** | **100.0%** | 8/8 brand/typo normalization, `openfda.rxcui` lookup & overlap checks |
| **Citation & Disclaimer Gate** | **100.0%** | 6/6 fabricated `PMID`/`NCT`/`RxCUI` IDs & missing disclaimers blocked |

---

## Project Structure

```text
MediSense-AI/
├── LICENSE                        # MIT License
├── CITATION.cff                   # Academic software citation metadata
├── CODE_OF_CONDUCT.md             # Contributor Covenant v2.1
├── SECURITY.md                    # Vulnerability reporting & non-PHI guarantees
├── pyproject.toml                 # Python package & tool config
├── glama.json                     # Glama MCP maintainer verification
├── server.json                    # Official MCP Registry manifest
├── CONTRIBUTING.md                # Contributor & cross-runtime parity guide
├── render.yaml                    # Optional Render deployment for Python FastAPI
├── docs/                          # Integration manual, research roadmap & social preview
├── .github/                       # CI workflows, Dependabot, CODEOWNERS, templates
├── web/                           # React 19 + Tailwind CSS v4 + Cloudflare Worker + D1
│   ├── wrangler.jsonc             # Workers Static Assets + D1 binding + observability
│   ├── vite.config.ts             # Vite + @cloudflare/vite-plugin + @tailwindcss/vite
│   ├── migrations/                # Cloudflare D1 schema (public api_cache only)
│   ├── worker/                    # Edge TypeScript API, connectors, safety & parity tests
│   └── src/                       # Clinical paper React UI + SVG FAERS charts
├── src/medisense/                 # Python library, FastAPI & MCP server (medisense-mcp)
├── skills/medisense-evidence-brief/  # Portable zero-dep SKILL.md bundle
├── scripts/validate_skill.py      # Frontmatter/link/security validator & ZIP packager
├── evals/                         # 146-vignette regression, ablation & safety suite
├── paper/                         # JOSS manuscript & BibTeX references
└── tests/                         # Python unit, mocked HTTP, FastAPI, MCP & parity tests
```

<!-- mcp-name: io.github.RohanRajesh55/medisense-ai -->
