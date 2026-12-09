# MediSense Developer Integration Guide

MediSense can be integrated cleanly into AI coding agents, backend services, or frontend apps without modifying the web UI.

---

## 1. Model Context Protocol (MCP) — Claude Code, Cursor, Codex, Antigravity

Install the package from PyPI (or from source via `pip install -e .`):

```bash
pip install medisense-ai
```

Add `medisense` to your MCP client configuration (`~/.claude.json`, `.cursor/mcp.json`, or equivalent):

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

### Exposed MCP Tools

| Tool | Purpose | Key Arguments |
| :--- | :--- | :--- |
| `screen_red_flags` | Deterministic negation-aware emergency triage | `symptoms: list[str]`, `context_text: str` |
| `normalize_medication` | Brand/typo normalization via NLM RxNorm | `drug_name: str` |
| `lookup_drug_safety` | RxNorm + OpenFDA SPL warnings & FAERS counts | `medication: str`, `symptoms?: list[str]` |
| `find_clinical_trials` | Recruiting studies on ClinicalTrials.gov v2 (falls back to active-not-recruiting / completed when none are recruiting) | `condition?`, `intervention?`, `recruiting_only`, `limit` |
| `search_pubmed_evidence` | Verified PMIDs, journal metadata, and DOIs | `query: str`, `limit: int` |
| `verify_citations` | Blocks unverified `PMID`/`NCT`/`RxCUI` IDs & missing disclaimers | `text: str`, `verified_registry: list[str]` |
| `build_evidence_brief` | End-to-end concurrent orchestration + registry | `symptoms?`, `medications?`, `condition?`, `context_text?` |

> **Recommended Agent Loop:** Always call `screen_red_flags` (or `build_evidence_brief`) before drafting any clinical response, and pass your drafted answer through `verify_citations` against `verified_citation_registry` before returning it to the user.

---

## 2. JSON REST API (Cloudflare Worker or Python FastAPI)

Both `web/worker/index.ts` and `src/medisense/api.py` expose identical JSON routes.

### Endpoints

- `GET /healthz` — Liveness probe (`{"status": "ok", "version": "2.1.0"}`)
- `GET /readyz` — Readiness probe (verifies storage/cache availability)
- `POST /api/v1/red-flags` — Deterministic red-flag screening
- `POST /api/v1/evidence-brief` — Full evidence brief with `source_statuses` fault isolation
- `POST /api/v1/verify-citations` — Draft citation & disclaimer verifier
- `GET /api/v1/evals` — Offline regression scorecard JSON

### Example Request (`POST /api/v1/evidence-brief`)

```bash
curl -X POST http://127.0.0.1:8000/api/v1/evidence-brief \
  -H "Content-Type: application/json" \
  -d '{
    "medications": ["Ozempic"],
    "condition": "type 2 diabetes",
    "symptoms": ["nausea"],
    "context_text": "Started 2 weeks ago; no chest pain."
  }'
```

### Partial-Failure & Validation Guarantees

- **Bounds:** `medications` max 10 items, `symptoms` max 25 items, `condition` max 200 chars, `context_text` max 2000 chars. Invalid requests return HTTP `422` with `{"error": {"code": "VALIDATION_ERROR", ...}}`.
- **Rate Limiting (FastAPI):** Defaults to 30 requests/min per IP on live-query routes (`MEDISENSE_RATE_LIMIT_PER_MIN`). Returns `429` with `Retry-After`.
- **Client identity behind proxies:** By default the limiter keys on the TCP peer address and ignores `X-Forwarded-For` / `CF-Connecting-IP`, which callers can forge. Set `MEDISENSE_TRUST_PROXY_HEADERS=1` (or `create_app(trust_proxy_headers=True)`) when running behind a reverse proxy that appends to `X-Forwarded-For` (Render, nginx); the right-most hop is used. Use `MEDISENSE_TRUST_PROXY_HEADERS=cloudflare` only when all traffic arrives through Cloudflare, to also honor `CF-Connecting-IP`. Idle client buckets are evicted automatically and expired SQLite cache rows are purged at startup.
- **Multi-medication evidence:** Evidence briefs query ClinicalTrials.gov and PubMed for every entered medication (up to 4 distinct ingredients, including each ingredient of combination products such as `acetaminophen, hydrocodone`) and merge results round-robin, de-duplicated by `nct_id` / `pmid`. RxNorm `approximateTerm` hits are accepted only when the candidate name is ≥75% similar to the input, so unrelated strings stay `unmapped`.
- **Co-medication label cross-check:** When several medications are entered, each drug's *full* OpenFDA `drug_interactions` and `contraindications` text is scanned (word boundaries) for the other drugs' ingredient, query and brand names. Hits appear as `co_medication_mentions` (`label_drug`, `mentioned_drug`, `matched_term`, `section`, `excerpt`) on each `FDADrugSafetyReport` and as a pharmacist/clinician question. This is a keyword pointer, not an interaction checker—labels often name drug classes—so absence of a match never guarantees absence of an interaction.
- **NCBI E-utilities pacing:** PubMed calls are spaced to 3 req/s (10 req/s when `PUBMED_API_KEY` is set) in the Python core (also when a custom `httpx` client is injected), the Worker (`wrangler secret put PUBMED_API_KEY` / `PUBMED_EMAIL`), and `medisense_lite.py`. `429`/`5xx` responses are retried with `Retry-After` honored, and the API key is redacted from `tool_trace` endpoints and cache keys.
- **Fault Isolation:** Each upstream API has an explicit timeout (`9.5s` Worker / `10s` Python). If one source fails, the remaining sources still return `200` with per-source status in `source_statuses`.

---

## 3. Portable Zero-Dependency `SKILL.md` CLI

Install directly from **[Agensi (`medisense-evidence-brief`)](https://www.agensi.io/skills/medisense-evidence-brief)** or download the standalone archive from the **[v2.1.0 Release](https://github.com/RohanRajesh55/MediSense-AI/releases/tag/v2.1.0)**.

For restricted sandboxes or Agensi.io uploads where `pip install` is unavailable, `skills/medisense-evidence-brief/scripts/medisense_lite.py` uses Python 3.10+ standard library only (`urllib`, `sqlite3`, `json`, `re`):

```bash
# 1. Triage check
python3 skills/medisense-evidence-brief/scripts/medisense_lite.py red-flags \
  --symptoms "chest pain" --context "sweating"

# 2. Combined live lookup
python3 skills/medisense-evidence-brief/scripts/medisense_lite.py brief \
  --medications "Advil" --symptoms "stomach pain" --condition "osteoarthritis"

# 3. Verify drafted text
python3 skills/medisense-evidence-brief/scripts/medisense_lite.py verify-citations \
  --registry-json '["RxCUI:153010","NCT05761015","PMID:24672232"]' \
  --text-file /tmp/draft.md
```

Build a validated Agensi `.zip` archive:

```bash
python3 scripts/validate_skill.py \
  --skill-dir skills/medisense-evidence-brief \
  --build-zip dist/medisense-evidence-brief.zip
```

---

## 4. Custom Domain & Free Hosting Options

1. **Cloudflare Pages + Edge Worker (`https://medisense-ai.pages.dev` — Zero Cold Starts):**
   - Uses `web/dist/client` static assets with `_headers` CSP rules, `_routes.json` API routing (`/api/*`, `/healthz`, `/readyz`), `_worker.js` edge TypeScript backend, and Cloudflare D1 (`medisense-db`) for public FDA/NIH API caching.
   - Deploy updates from `web/`: `npx wrangler login && npm run deploy:pages`.
2. **Cloudflare Workers + Custom Domain (`npm run deploy`):**
   - Deploy from `web/` using `web/wrangler.jsonc`, and attach any custom domain in **Cloudflare Dashboard → Workers & Pages → medisense-ai → Settings → Domains & Routes → Add Custom Domain**.
3. **Render Free Python Host (`render.yaml`):**
   - Deploy the Python FastAPI backend directly on Render using `render.yaml`, and optionally set `VITE_API_BASE_URL` when building `web/`.
