import type {
  CitationAuditResult,
  CitationCheckResult,
  EvalSummary,
  EvidenceBrief,
  HealthInfo,
} from "./types";

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

async function requestJson<T>(
  path: string,
  init?: RequestInit & { signal?: AbortSignal },
): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw err;
    }
    throw new Error(
      "Could not reach the clinical evidence service. Ensure the local or deployed server is running and try again.",
    );
  }

  const text = await res.text();
  if (!res.ok) {
    try {
      const parsed = JSON.parse(text) as { error?: { message?: string } };
      if (parsed?.error?.message) {
        throw new Error(parsed.error.message);
      }
    } catch (inner) {
      if (inner instanceof Error && inner.message && !inner.message.startsWith("Unexpected")) {
        throw inner;
      }
    }
    throw new Error(`Request failed with status ${res.status}.`);
  }
  return JSON.parse(text) as T;
}

export function fetchHealth(signal?: AbortSignal): Promise<HealthInfo> {
  return requestJson<HealthInfo>("/api/v1/health", { signal });
}

export function fetchEvals(signal?: AbortSignal): Promise<EvalSummary> {
  return requestJson<EvalSummary>("/api/v1/evals", { signal });
}

export function runEvidenceBrief(
  payload: {
    symptoms: string[];
    medications: string[];
    condition: string | null;
    context_text: string;
  },
  signal?: AbortSignal,
): Promise<EvidenceBrief> {
  return requestJson<EvidenceBrief>("/api/v1/evidence-brief", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export function verifyDraftCitations(
  payload: {
    text: string;
    verified_registry: string[];
    require_disclaimer: boolean;
  },
  signal?: AbortSignal,
): Promise<CitationCheckResult> {
  return requestJson<CitationCheckResult>("/api/v1/verify-citations", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export function auditLiveCitations(
  payload: { text: string },
  signal?: AbortSignal,
): Promise<CitationAuditResult> {
  return requestJson<CitationAuditResult>("/api/v1/audit-citations", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}
