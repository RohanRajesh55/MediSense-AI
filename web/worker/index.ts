import evalScorecard from "../../evals/results.json";
import {
  auditCitationsLive,
  findCoMedicationMentions,
  interleaveUnique,
  lookupDrugSafety,
  normalizeDrug,
  searchClinicalTrials,
  searchPubMed,
  splitIngredients,
  type LabelSections,
} from "./connectors";
import { evaluateStructuredDdis } from "./ddi";
import { MANDATORY_DISCLAIMER, screenRedFlags, verifyCitations } from "./safety";
import type {
  ClinicalTrialSummary,
  EvidenceBrief,
  FDADrugSafetyReport,
  PubMedArticle,
  SourceStatus,
  StructuredInteractionWarning,
  ToolTraceEntry,
} from "./types";

// Cap on distinct medications/ingredients queried against ClinicalTrials.gov and PubMed.
const MAX_EVIDENCE_QUERY_TERMS = 4;

const CSP_POLICY =
  "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'";

function responseHeaders(requestId?: string): Record<string, string> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": CSP_POLICY,
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,DELETE,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
  };
  if (requestId) headers["X-Request-ID"] = requestId;
  return headers;
}

function json(data: unknown, status = 200, requestId?: string): Response {
  return new Response(JSON.stringify(data), { status, headers: responseHeaders(requestId) });
}

function errorJson(
  code: string,
  message: string,
  status: number,
  requestId: string,
): Response {
  return json({ error: { code, message } }, status, requestId);
}

class RequestBodyError extends Error {}

/**
 * Parse a JSON request body and require a plain (non-array) object.
 * Throws RequestBodyError for empty bodies, malformed JSON, or non-object payloads so
 * routes can answer 400 VALIDATION_ERROR instead of falling through to the 500 handler.
 */
async function readJsonObject(request: Request): Promise<Record<string, unknown>> {
  let raw: string;
  try {
    raw = await request.text();
  } catch {
    throw new RequestBodyError("Request body could not be read.");
  }
  if (!raw.trim()) {
    throw new RequestBodyError("Request body must be a JSON object.");
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    throw new RequestBodyError("Request body is not valid JSON.");
  }
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
    throw new RequestBodyError("Request body must be a JSON object.");
  }
  return parsed as Record<string, unknown>;
}

function validateStringList(
  value: unknown,
  field: string,
  maxItems: number,
  maxLen: number,
): string[] {
  if (value === undefined || value === null) return [];
  if (!Array.isArray(value)) {
    throw new Error(`${field} must be a list of strings.`);
  }
  if (value.length > maxItems) {
    throw new Error(`${field} exceeds maximum of ${maxItems} items.`);
  }
  const clean: string[] = [];
  for (const item of value) {
    if (typeof item !== "string") {
      throw new Error(`${field} entries must be strings.`);
    }
    const trimmed = item.trim();
    if (trimmed.length > maxLen) {
      throw new Error(`${field} entries cannot exceed ${maxLen} characters.`);
    }
    if (trimmed) clean.push(trimmed);
  }
  return clean;
}

function buildQuestions(
  symptoms: string[],
  reports: FDADrugSafetyReport[],
  isEmergency: boolean,
  structuredDdis: StructuredInteractionWarning[] = [],
): string[] {
  if (isEmergency) {
    return [
      "Emergency red flags were detected: seek immediate emergency care rather than waiting for a routine appointment.",
    ];
  }
  const questions: string[] = [];
  for (const ddi of structuredDdis) {
    if (ddi.severity === "CONTRAINDICATED" || ddi.severity === "MAJOR") {
      questions.push(
        `Structured interaction alert (${ddi.severity}): ${ddi.drugs.join(" + ")} — ${ddi.clinical_risk} ${ddi.management}`,
      );
    }
  }
  for (const r of reports) {
    const label = r.normalized.ingredient_name ?? r.query;
    if (r.boxed_warning) {
      questions.push(
        `Does my current dose or clinical history interact with the FDA boxed warning listed for ${label}?`,
      );
    }
    for (const m of r.co_medication_mentions ?? []) {
      const section = m.section === "drug_interactions" ? "Drug Interactions" : "Contraindications";
      if (m.match_type === "class") {
        questions.push(
          `The FDA label for ${m.label_drug} warns about the drug class '${m.matched_term}' (which includes ${m.mentioned_drug}) in its ${section} section. Is any dose adjustment or monitoring needed? (Please check with my pharmacist too.)`,
        );
      } else if (m.match_type === "enzyme") {
        questions.push(
          `The FDA label for ${m.label_drug} mentions CYP450 metabolic enzyme role '${m.matched_term}' (which applies to ${m.mentioned_drug}) in its ${section} section. Is any dose adjustment or monitoring needed? (Please check with my pharmacist too.)`,
        );
      } else {
        questions.push(
          `The FDA label for ${m.label_drug} mentions ${m.mentioned_drug} in its ${section} section. Is it appropriate for me to take them together, and is any monitoring or dose change needed? (Please check with my pharmacist too.)`,
        );
      }
    }
    if ((r.pgx_guidance ?? []).length > 0) {
      const genes = [...new Set((r.pgx_guidance ?? []).map((g) => g.gene))].join(", ");
      questions.push(
        `CPIC pharmacogenomic guidelines cover ${label} (${genes}). Would any prior genetic testing or dosing guidance apply to me?`,
      );
    }
    if ((r.recalls ?? []).some((rec) => (rec.status ?? "").toLowerCase() === "ongoing")) {
      questions.push(
        `OpenFDA lists an ongoing Class I/II recall notice associated with ${label}. Should I verify my lot number with my pharmacist?`,
      );
    }
    if (
      (r.shortages ?? []).some((s) =>
        /(current|limited|unavailable|discontinued)/i.test(`${s.status ?? ""} ${s.availability ?? ""}`),
      )
    ) {
      questions.push(
        `OpenFDA lists a supply disruption or discontinuation notice for ${label}. What alternative or dose bridge do you recommend if pharmacies are out of stock?`,
      );
    }
    if (r.symptom_label_matches.length > 0) {
      questions.push(
        `Could my reported symptom(s) (${r.symptom_label_matches.slice(0, 3).join(", ")}) be an adverse effect related to ${label}, and should I continue it until evaluated?`,
      );
    }
  }
  if (symptoms.length > 0) {
    questions.push(
      "Given symptom onset, severity, and duration, what differential possibilities or diagnostic tests would you recommend next?",
    );
  }
  questions.push(
    "Which warning signs should prompt urgent or emergency re-evaluation while monitoring?",
  );
  return questions;
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const requestId = request.headers.get("X-Request-ID") ?? crypto.randomUUID();
    const url = new URL(request.url);
    const { pathname } = url;

    if (request.method === "OPTIONS") {
      // A 204 must have a null body; Response throws if given a serialized one.
      return new Response(null, { status: 204, headers: responseHeaders(requestId) });
    }

    if (!pathname.startsWith("/api/") && pathname !== "/healthz" && pathname !== "/readyz") {
      return env.ASSETS.fetch(request);
    }

    console.log(
      JSON.stringify({ message: "api request", requestId, method: request.method, path: pathname }),
    );

    try {
      if (request.method === "GET" && pathname === "/healthz") {
        return json({ status: "ok", version: "2.1.1" }, 200, requestId);
      }

      if (request.method === "GET" && (pathname === "/readyz" || pathname === "/api/v1/health")) {
        try {
          const cacheCount = await env.DB.prepare("SELECT COUNT(*) AS cnt FROM api_cache").first<{
            cnt: number;
          }>();
          return json(
            {
              status: "ok",
              version: "2.1.1",
              cache: { active_entries: Number(cacheCount?.cnt ?? 0) },
            },
            200,
            requestId,
          );
        } catch {
          return json({ status: "ok", version: "2.1.1", cache: { active_entries: 0 } }, 200, requestId);
        }
      }

      if (request.method === "GET" && pathname === "/api/v1/evals") {
        return json(evalScorecard, 200, requestId);
      }

      if (request.method === "POST" && pathname === "/api/v1/red-flags") {
        const body = await readJsonObject(request);
        let symptoms: string[];
        let contextText = "";
        try {
          symptoms = validateStringList(body.symptoms, "symptoms", 25, 120);
          if (body.context_text !== undefined && body.context_text !== null) {
            if (typeof body.context_text !== "string" || body.context_text.length > 2000) {
              throw new Error("context_text must be a string <= 2000 characters.");
            }
            contextText = body.context_text;
          }
        } catch (err) {
          return errorJson(
            "VALIDATION_ERROR",
            err instanceof Error ? err.message : "Invalid input",
            422,
            requestId,
          );
        }
        return json(screenRedFlags(symptoms, contextText), 200, requestId);
      }

      if (request.method === "POST" && pathname === "/api/v1/verify-citations") {
        const body = await readJsonObject(request);
        let text = "";
        let registry: string[] = [];
        try {
          if (typeof body.text !== "string" || body.text.length > 25000) {
            throw new Error("text must be a string <= 25000 characters.");
          }
          text = body.text;
          registry = validateStringList(body.verified_registry, "verified_registry", 200, 120);
        } catch (err) {
          return errorJson(
            "VALIDATION_ERROR",
            err instanceof Error ? err.message : "Invalid input",
            422,
            requestId,
          );
        }
        return json(
          verifyCitations(text, registry, body.require_disclaimer !== false),
          200,
          requestId,
        );
      }

      if (request.method === "POST" && pathname === "/api/v1/audit-citations") {
        const body = await readJsonObject(request);
        let text = "";
        try {
          if (typeof body.text !== "string" || body.text.trim().length === 0 || body.text.length > 60000) {
            throw new Error("text must be a non-empty string <= 60000 characters.");
          }
          text = body.text;
        } catch (err) {
          return errorJson(
            "VALIDATION_ERROR",
            err instanceof Error ? err.message : "Invalid input",
            422,
            requestId,
          );
        }
        const audited = await auditCitationsLive(env.DB, text, {
          apiKey: env.PUBMED_API_KEY,
          email: env.PUBMED_EMAIL,
        });
        return json({ ...audited.result, tool_trace: audited.traces }, 200, requestId);
      }

      if (request.method === "POST" && pathname === "/api/v1/evidence-brief") {
        const body = await readJsonObject(request);

        let symptoms: string[] = [];
        let medications: string[] = [];
        let condition: string | null = null;
        let contextText = "";
        try {
          symptoms = validateStringList(body.symptoms, "symptoms", 25, 120);
          medications = validateStringList(body.medications, "medications", 10, 120);
          if (body.condition !== undefined && body.condition !== null) {
            if (typeof body.condition !== "string" || body.condition.trim().length > 200) {
              throw new Error("condition must be a string <= 200 characters.");
            }
            condition = body.condition.trim() || null;
          }
          if (body.context_text !== undefined && body.context_text !== null) {
            if (typeof body.context_text !== "string" || body.context_text.length > 2000) {
              throw new Error("context_text must be a string <= 2000 characters.");
            }
            contextText = body.context_text;
          }
        } catch (err) {
          return errorJson(
            "VALIDATION_ERROR",
            err instanceof Error ? err.message : "Invalid input",
            422,
            requestId,
          );
        }

        const redFlags = screenRedFlags(symptoms, contextText);
        const traces: ToolTraceEntry[] = [];
        const sourceStatuses: SourceStatus[] = [];
        const reports: FDADrugSafetyReport[] = [];
        const labelSections: LabelSections[] = [];

        if (medications.length > 0) {
          const settledDrugs = await Promise.allSettled(
            medications.map(async (med) => {
              const norm = await normalizeDrug(env.DB, med);
              const safety = await lookupDrugSafety(env.DB, norm.normalized, symptoms);
              return {
                report: safety.report,
                labelSections: safety.labelSections,
                traces: [...norm.traces, ...safety.traces],
              };
            }),
          );

          const failedMeds: string[] = [];
          settledDrugs.forEach((outcome, idx) => {
            if (outcome.status === "fulfilled") {
              reports.push(outcome.value.report);
              labelSections.push(outcome.value.labelSections);
              traces.push(...outcome.value.traces);
            } else {
              const medName = medications[idx];
              failedMeds.push(medName);
              traces.push({
                tool: "rxnorm_openfda",
                endpoint: "https://api.fda.gov/drug/label.json",
                cache_hit: false,
                latency_ms: 0,
                status: "error",
                detail: `${medName}: ${String(outcome.reason)}`,
              });
            }
          });

          const upstreamError = traces.some(
            (t) =>
              (t.tool.startsWith("rxnorm") || t.tool === "openfda_label" || t.tool === "openfda_faers") &&
              t.status === "error",
          );
          if (failedMeds.length > 0 && reports.length === 0) {
            sourceStatuses.push({
              source: "rxnorm_openfda",
              status: "error",
              message: `Drug safety lookup unavailable for ${failedMeds.join(", ")}.`,
            });
          } else if (failedMeds.length > 0 || upstreamError) {
            sourceStatuses.push({
              source: "rxnorm_openfda",
              status: "partial",
              message: "Some FDA or RxNorm lookups returned an error.",
            });
          } else {
            sourceStatuses.push({ source: "rxnorm_openfda", status: "ok" });
          }
        } else {
          sourceStatuses.push({ source: "rxnorm_openfda", status: "skipped" });
        }

        // Cross-check co-entered medications against each other's full FDA interaction and
        // contraindication sections (before the ~550-char clipping used for display).
        if (reports.length > 1) {
          findCoMedicationMentions(reports, labelSections).forEach((mentions, i) => {
            reports[i].co_medication_mentions = mentions;
          });
        }
        const structuredDdis = evaluateStructuredDdis(reports);

        // Every entered medication (and every ingredient of combination products) feeds the
        // trial and literature lookups, not just the first one.
        const ingredientList = [
          ...new Set(
            reports.flatMap((r) => splitIngredients(r.normalized.ingredient_name ?? r.query)),
          ),
        ];
        const normalizedMeds = ingredientList.length > 0 ? ingredientList : medications;
        const queryMeds = normalizedMeds.slice(0, MAX_EVIDENCE_QUERY_TERMS);
        const trialCond = condition ?? (symptoms.length > 0 ? symptoms.slice(0, 3).join(", ") : null);
        const trialIntr = queryMeds[0] ?? null;

        const pubmedQueries: Array<{ query: string; first: string }> = [];
        for (const med of queryMeds.length > 0 ? queryMeds : [null]) {
          const terms = [condition, med, symptoms[0]].filter((x): x is string => Boolean(x));
          if (terms.length === 0) continue;
          const query = terms.slice(0, 2).map((t) => `"${t}"`).join(" AND ");
          if (!pubmedQueries.some((q) => q.query === query)) {
            pubmedQueries.push({ query, first: terms[0] });
          }
        }
        const pubmedPrimary = pubmedQueries[0]?.query ?? "";

        const pubmedOpts = {
          apiKey: env.PUBMED_API_KEY,
          email: env.PUBMED_EMAIL,
          includeAbstracts: true,
        };
        const [trialsSettled, pubmedSettled] = await Promise.allSettled([
          (async () => {
            const interventions: Array<string | null> = queryMeds.length > 0 ? queryMeds : [null];
            const results = await Promise.all(
              interventions.map((intr) => searchClinicalTrials(env.DB, trialCond, intr, 4)),
            );
            return {
              trials: interleaveUnique(
                results.map((r) => r.trials),
                (t) => t.nct_id,
                4,
              ),
              traces: results.map((r) => r.trace),
            };
          })(),
          (async () => {
            if (pubmedQueries.length === 0) {
              return { articles: [] as PubMedArticle[], traces: [] as ToolTraceEntry[] };
            }
            const groups: PubMedArticle[][] = [];
            const allTraces: ToolTraceEntry[] = [];
            // Sequential so NCBI pacing applies between queries.
            for (const q of pubmedQueries) {
              const res = await searchPubMed(env.DB, q.query, 4, pubmedOpts);
              groups.push(res.articles);
              allTraces.push(...res.traces);
            }
            if (groups.every((g) => g.length === 0)) {
              const fallback = `"${pubmedQueries[0].first}"`;
              if (!pubmedQueries.some((q) => q.query === fallback)) {
                const fb = await searchPubMed(env.DB, fallback, 4, pubmedOpts);
                groups.push(fb.articles);
                allTraces.push(...fb.traces);
              }
            }
            return { articles: interleaveUnique(groups, (a) => a.pmid, 4), traces: allTraces };
          })(),
        ]);

        let trialList: ClinicalTrialSummary[] = [];
        if (trialsSettled.status === "fulfilled") {
          trialList = trialsSettled.value.trials;
          const trialTraces = trialsSettled.value.traces;
          traces.push(...trialTraces);
          const trialErrors = trialTraces.filter((t) => t.status === "error");
          if (!trialCond && !trialIntr) {
            sourceStatuses.push({ source: "clinical_trials", status: "skipped" });
          } else if (trialErrors.length > 0 && trialErrors.length === trialTraces.length) {
            sourceStatuses.push({
              source: "clinical_trials",
              status: "error",
              message: `ClinicalTrials.gov error (${trialErrors[0].detail ?? "timeout"}).`,
            });
          } else {
            sourceStatuses.push({
              source: "clinical_trials",
              status: trialList.length > 0 ? "ok" : "empty",
            });
          }
        } else {
          traces.push({
            tool: "clinical_trials",
            endpoint: "https://clinicaltrials.gov/api/v2/studies",
            cache_hit: false,
            latency_ms: 0,
            status: "error",
            detail: String(trialsSettled.reason),
          });
          sourceStatuses.push({
            source: "clinical_trials",
            status: "error",
            message: "ClinicalTrials.gov request failed.",
          });
        }

        let articleList: PubMedArticle[] = [];
        if (pubmedSettled.status === "fulfilled") {
          articleList = pubmedSettled.value.articles;
          traces.push(...pubmedSettled.value.traces);
          if (!pubmedPrimary) {
            sourceStatuses.push({ source: "pubmed", status: "skipped" });
          } else if (
            articleList.length === 0 &&
            pubmedSettled.value.traces.some((t) => t.status === "error")
          ) {
            const errTrace = pubmedSettled.value.traces.find((t) => t.status === "error");
            sourceStatuses.push({
              source: "pubmed",
              status: "error",
              message: `PubMed lookup error (${errTrace?.detail ?? "upstream timeout"}).`,
            });
          } else {
            sourceStatuses.push({
              source: "pubmed",
              status: articleList.length > 0 ? "ok" : "empty",
            });
          }
        } else {
          traces.push({
            tool: "pubmed",
            endpoint: "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
            cache_hit: false,
            latency_ms: 0,
            status: "error",
            detail: String(pubmedSettled.reason),
          });
          sourceStatuses.push({
            source: "pubmed",
            status: "error",
            message: "PubMed request failed.",
          });
        }

        const registry = [
          ...new Set([
            ...reports
              .map((r) => (r.normalized.rxcui ? `RxCUI:${r.normalized.rxcui}` : null))
              .filter((x): x is string => Boolean(x)),
            ...reports.flatMap((r) =>
              (r.pgx_guidance ?? []).flatMap((g) =>
                g.citations.filter((c) => /^\d+$/.test(c)).map((c) => `PMID:${c}`),
              ),
            ),
            ...trialsSettled.status === "fulfilled"
              ? trialList.map((t) => t.nct_id)
              : [],
            ...articleList.map((a) => `PMID:${a.pmid}`),
          ]),
        ];

        const summaryParts: string[] = [];
        if (condition) summaryParts.push(`Condition: ${condition}`);
        if (medications.length > 0) summaryParts.push(`Medications: ${medications.join(", ")}`);
        if (symptoms.length > 0) summaryParts.push(`Symptoms: ${symptoms.join(", ")}`);

        const brief: EvidenceBrief = {
          query_summary: summaryParts.join(" | ") || "Empty query",
          symptoms,
          medications,
          condition,
          red_flag_screening: redFlags,
          drug_safety_reports: reports,
          structured_interactions: structuredDdis,
          clinical_trials: trialList,
          pubmed_articles: articleList,
          source_statuses: sourceStatuses,
          verified_citation_registry: registry,
          clinician_questions: buildQuestions(symptoms, reports, redFlags.is_emergency, structuredDdis),
          tool_trace: traces,
          disclaimer: MANDATORY_DISCLAIMER,
        };

        return json(brief, 200, requestId);
      }

      return errorJson("NOT_FOUND", "Endpoint not found.", 404, requestId);
    } catch (err) {
      if (err instanceof RequestBodyError) {
        return errorJson("VALIDATION_ERROR", err.message, 400, requestId);
      }
      console.error(
        JSON.stringify({
          message: "api unhandled error",
          requestId,
          path: pathname,
          error: err instanceof Error ? err.message : String(err),
        }),
      );
      return errorJson("INTERNAL_ERROR", "An unexpected server error occurred.", 500, requestId);
    }
  },
} satisfies ExportedHandler<Env>;
