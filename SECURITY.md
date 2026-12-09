# Security & Privacy Policy

## Supported Versions

Security fixes are applied to the latest commit on `main` and released packages on PyPI (`medisense-ai`).

| Component | Supported |
| :--- | :--- |
| `main` branch (`src/medisense/`, `web/`, `skills/`) | Yes |
| Latest PyPI release (`medisense-ai`) | Yes |

## Architectural Security & Privacy Commitments

MediSense-AI maintains four strict engineering boundaries tested in CI:

1. **Zero Server Storage of User Health Queries:** User-entered symptoms, medications, conditions, and notes are never written to Cloudflare D1 or server databases. D1 (`api_cache`) stores public reference responses from NLM RxNorm, OpenFDA, ClinicalTrials.gov, and NCBI PubMed only.
2. **Zero Unsafe DOM/HTML Sinks & Strict CSP:** No `innerHTML` or `dangerouslySetInnerHTML` in React UI components (`web/src/`). Responses enforce `default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'`.
3. **Secret Redaction:** Optional `PUBMED_API_KEY` credentials are never written to SQLite/D1 cache keys or `tool_trace.endpoint` logs.
4. **Proxy-Aware Rate Limiting:** FastAPI (`src/medisense/api.py`) ignores forwarding headers (`X-Forwarded-For`, `CF-Connecting-IP`) unless explicitly opted in via `MEDISENSE_TRUST_PROXY_HEADERS`.

## Reporting a Vulnerability

Please do **not** open public GitHub issues for exploitable security vulnerabilities or secret exposure.

Instead, report vulnerabilities privately through GitHub's **"Report a vulnerability"** button under the repository **Security** tab (Private Vulnerability Reporting) with:

- Affected file(s), runtime (`FastAPI`, `Cloudflare Worker`, `React UI`, or `medisense_lite.py`), and steps to reproduce
- Potential impact and any suggested remediation

We aim to acknowledge reports promptly, validate fixes against regression tests, and credit researchers unless anonymity is requested.
