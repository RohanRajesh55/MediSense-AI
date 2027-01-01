"""Core orchestrator combining red-flag triage and fault-isolated biomedical lookups."""

import asyncio

from medisense.connectors.base import CachedAPIClient
from medisense.connectors.citation_audit import CitationAuditor
from medisense.connectors.clinical_trials import ClinicalTrialsConnector
from medisense.connectors.openfda import OpenFDAConnector
from medisense.connectors.pharmacogenomics import CPICConnector, RxClassConnector
from medisense.connectors.pubmed import PubMedConnector
from medisense.connectors.rxnorm import RxNormConnector
from medisense.connectors.text_utils import interleave_unique, split_ingredients
from medisense.safety.co_medications import find_co_medication_mentions
from medisense.safety.ddi_rules import evaluate_structured_ddis
from medisense.safety.red_flags import screen_red_flags
from medisense.schemas import (
    CitationAuditResult,
    ClinicalTrialSummary,
    EvidenceBrief,
    FDADrugSafetyReport,
    PubMedArticle,
    SourceStatus,
    StructuredInteractionWarning,
    ToolTraceEntry,
)

DEFAULT_CONNECTOR_TIMEOUT_S = 10.0
# Cap on distinct medications/ingredients queried against ClinicalTrials.gov and PubMed.
MAX_EVIDENCE_QUERY_TERMS = 4


def _build_clinician_questions(
    symptoms: list[str],
    drug_reports: list[FDADrugSafetyReport],
    is_emergency: bool,
    structured_interactions: list[StructuredInteractionWarning] = (),  # type: ignore[assignment]
) -> list[str]:
    """Generate focused appointment-preparation questions grounded in findings."""
    questions: list[str] = []
    if is_emergency:
        questions.append(
            "Emergency red flags were detected: seek immediate emergency care rather than waiting "
            "for a routine appointment."
        )
        return questions

    for ddi in structured_interactions:
        if ddi.severity in {"CONTRAINDICATED", "MAJOR"}:
            pair = " + ".join(ddi.drugs)
            questions.append(
                f"Structured interaction alert ({ddi.severity}): {pair} — {ddi.clinical_risk} "
                f"{ddi.management}"
            )
    for report in drug_reports:
        drug_label = report.normalized.ingredient_name or report.query
        if report.boxed_warning:
            questions.append(
                f"Does my current dose or clinical history interact with the FDA boxed warning "
                f"listed for {drug_label}?"
            )
        for mention in report.co_medication_mentions:
            section = (
                "Drug Interactions"
                if mention.section == "drug_interactions"
                else "Contraindications"
            )
            if mention.match_type == "class":
                questions.append(
                    f"The FDA label for {mention.label_drug} warns about the drug class "
                    f"'{mention.matched_term}' (which includes {mention.mentioned_drug}) in its "
                    f"{section} section. Is any dose adjustment or monitoring needed? "
                    f"(Please check with my pharmacist too.)"
                )
            elif mention.match_type == "enzyme":
                questions.append(
                    f"The FDA label for {mention.label_drug} warns about CYP450 metabolic "
                    f"enzyme role '{mention.matched_term}' (which applies to "
                    f"{mention.mentioned_drug}) in its {section} section. Is any dose "
                    f"adjustment or monitoring needed? (Please check with my pharmacist too.)"
                )
            else:
                questions.append(
                    f"The FDA label for {mention.label_drug} mentions {mention.mentioned_drug} "
                    f"in its {section} section. Is it appropriate for me to take them together, "
                    f"and is any monitoring or dose change needed? "
                    f"(Please check with my pharmacist too.)"
                )
        if report.pgx_guidance:
            genes = ", ".join(dict.fromkeys(g.gene for g in report.pgx_guidance))
            questions.append(
                f"CPIC pharmacogenomic guidelines cover {drug_label} ({genes}). Would any "
                f"prior genetic testing or dosing guidance apply to me?"
            )
        if any((r.status or "").lower() == "ongoing" for r in report.recalls):
            questions.append(
                f"OpenFDA lists an ongoing Class I/II recall notice associated with {drug_label}. "
                f"Should I verify my lot number with my pharmacist?"
            )
        if any(
            any(
                tok in f"{s.status or ''} {s.availability or ''}".lower()
                for tok in ("current", "limited", "unavailable", "discontinued")
            )
            for s in report.shortages
        ):
            questions.append(
                f"OpenFDA shows an active/recent supply disruption for {drug_label}. "
                f"If my pharmacy cannot fill it, what alternative or dose bridge do you recommend?"
            )
        if report.symptom_label_matches:
            matched = ", ".join(report.symptom_label_matches[:3])
            questions.append(
                f"Could my reported symptom(s) ({matched}) be an adverse effect or interaction "
                f"related to {drug_label}, and should I continue it as prescribed until evaluated?"
            )

    if symptoms:
        questions.append(
            "Given symptom onset, severity, and duration, what differential possibilities or "
            "diagnostic tests would you recommend next?"
        )
    questions.append(
        "Which warning signs should prompt urgent or emergency re-evaluation while monitoring?"
    )
    return questions


class MediSenseService:
    """High-level async orchestrator for MediSense safety, drug, trial, and literature tools."""

    def __init__(
        self,
        client: CachedAPIClient | None = None,
        connector_timeout_seconds: float = DEFAULT_CONNECTOR_TIMEOUT_S,
    ) -> None:
        self.client = client if client is not None else CachedAPIClient()
        self.connector_timeout = connector_timeout_seconds
        self.rxnorm = RxNormConnector(self.client)
        self.openfda = OpenFDAConnector(self.client)
        self.rxclass = RxClassConnector(self.client)
        self.cpic = CPICConnector(self.client)
        self.trials = ClinicalTrialsConnector(self.client)
        self.pubmed = PubMedConnector(self.client)
        self.auditor = CitationAuditor(self.client)

    async def close(self) -> None:
        await self.client.close()

    async def audit_citations(
        self, text: str
    ) -> tuple[CitationAuditResult, list[ToolTraceEntry]]:
        """Audit PMIDs, NCT IDs, and DOIs in *text* against live registries."""
        return await self.auditor.audit_text(text)

    async def lookup_single_drug_safety(
        self,
        medication: str,
        symptoms: list[str] | None = None,
    ) -> tuple[FDADrugSafetyReport, list[ToolTraceEntry]]:
        """Normalize a medication via RxNorm and retrieve OpenFDA, RxClass & CPIC PGx data."""
        norm, rx_traces = await self.rxnorm.normalize_drug(medication)
        fda_out, rxclass_out, atc_out, cpic_out = await asyncio.gather(
            self.openfda.lookup_drug_safety(norm, symptoms=symptoms),
            self.rxclass.get_drug_classes(norm.rxcui),
            self.rxclass.get_atc_codes(norm.rxcui),
            self.cpic.get_pgx_guidance(norm.rxcui),
            return_exceptions=True,
        )
        if isinstance(fda_out, BaseException):
            raise fda_out
        report, fda_traces = fda_out
        traces: list[ToolTraceEntry] = [*rx_traces, *fda_traces]
        if not isinstance(rxclass_out, BaseException):
            classes, cls_trace = rxclass_out
            report.drug_classes = classes
            if cls_trace is not None and cls_trace.status != "error":
                traces.append(cls_trace)
        if not isinstance(atc_out, BaseException):
            atc_codes, atc_trace = atc_out
            report.atc_codes = atc_codes
            if atc_trace is not None and atc_trace.status != "error":
                traces.append(atc_trace)
        if not isinstance(cpic_out, BaseException):
            pgx, pgx_trace = cpic_out
            report.pgx_guidance = pgx
            if pgx_trace is not None and pgx_trace.status != "error":
                traces.append(pgx_trace)
        return report, traces

    async def build_evidence_brief(
        self,
        *,
        symptoms: list[str] | None = None,
        medications: list[str] | None = None,
        condition: str | None = None,
        context_text: str = "",
        max_trials: int = 4,
        max_pubmed: int = 4,
    ) -> EvidenceBrief:
        """Execute deterministic red-flag screening + fault-isolated live biomedical lookups."""
        clean_symptoms = [s.strip() for s in (symptoms or []) if s and s.strip()]
        clean_meds = [m.strip() for m in (medications or []) if m and m.strip()]
        clean_condition = condition.strip() if condition and condition.strip() else None

        # 1. Deterministic red-flag gate runs unconditionally first.
        red_flags = screen_red_flags(clean_symptoms, context_text=context_text)

        traces: list[ToolTraceEntry] = []
        source_statuses: list[SourceStatus] = []

        # 2. Fault-isolated RxNorm + OpenFDA safety lookups so one failure does not abort others.
        reports: list[FDADrugSafetyReport] = []
        if clean_meds:
            raw_drug_results = await asyncio.gather(
                *(
                    asyncio.wait_for(
                        self.lookup_single_drug_safety(med, symptoms=clean_symptoms),
                        timeout=self.connector_timeout,
                    )
                    for med in clean_meds
                ),
                return_exceptions=True,
            )
            drug_errors: list[str] = []
            for med, item in zip(clean_meds, raw_drug_results):
                if isinstance(item, BaseException):
                    msg = f"{med}: {type(item).__name__}"
                    drug_errors.append(msg)
                    traces.append(
                        ToolTraceEntry(
                            tool="rxnorm_openfda",
                            endpoint="https://api.fda.gov/drug/label.json",
                            status="error",
                            detail=msg,
                        )
                    )
                else:
                    report, d_traces = item
                    reports.append(report)
                    traces.extend(d_traces)

            if drug_errors and not reports:
                source_statuses.append(
                    SourceStatus(
                        source="rxnorm_openfda",
                        status="error",
                        message=f"Drug safety lookup unavailable ({'; '.join(drug_errors)}).",
                    )
                )
            elif drug_errors:
                source_statuses.append(
                    SourceStatus(
                        source="rxnorm_openfda",
                        status="partial",
                        message=f"Partial drug lookup error ({'; '.join(drug_errors)}).",
                    )
                )
            else:
                has_upstream_err = any(
                    (t.tool.startswith("rxnorm") or t.tool in {"openfda_label", "openfda_faers"})
                    and t.status == "error"
                    for t in traces
                )
                source_statuses.append(
                    SourceStatus(
                        source="rxnorm_openfda",
                        status="partial" if has_upstream_err else "ok",
                        message=(
                            "One or more FDA/RxNorm endpoints returned an error."
                            if has_upstream_err
                            else None
                        ),
                    )
                )
        else:
            source_statuses.append(SourceStatus(source="rxnorm_openfda", status="skipped"))

        # Cross-check co-entered medications against each other's full FDA interaction and
        # contraindication sections (before the ~550-char clipping used for display).
        if len(reports) > 1:
            for report, mentions in zip(reports, find_co_medication_mentions(reports)):
                report.co_medication_mentions = mentions
        structured_ddis = evaluate_structured_ddis(reports)

        # Every entered medication (and every ingredient of combination products) feeds the
        # trial and literature lookups, not just the first one.
        normalized_meds = list(
            dict.fromkeys(
                ing
                for r in reports
                for ing in split_ingredients(r.normalized.ingredient_name or r.query)
            )
        ) or clean_meds
        query_meds = normalized_meds[:MAX_EVIDENCE_QUERY_TERMS]

        trial_cond = clean_condition or (", ".join(clean_symptoms[:3]) if clean_symptoms else None)
        trial_intr = query_meds[0] if query_meds else None

        pubmed_queries: list[tuple[str, str]] = []
        for med in query_meds or [None]:
            terms = [p for p in [clean_condition, med, *clean_symptoms[:1]] if p]
            if terms:
                query = " AND ".join(f'"{t}"' for t in terms[:2])
                if query not in {q for q, _ in pubmed_queries}:
                    pubmed_queries.append((query, terms[0]))
        pubmed_query = pubmed_queries[0][0] if pubmed_queries else ""

        async def _run_trials() -> tuple[list[ClinicalTrialSummary], list[ToolTraceEntry]]:
            if not (trial_cond or trial_intr):
                return [], [
                    ToolTraceEntry(
                        tool="clinical_trials",
                        endpoint="https://clinicaltrials.gov/api/v2/studies",
                        status="empty",
                        detail="Skipped: no condition or medication provided",
                    )
                ]
            interventions: list[str | None] = list(query_meds) or [None]
            results = await asyncio.wait_for(
                asyncio.gather(
                    *(
                        self.trials.search_trials(
                            condition=trial_cond, intervention=intr, limit=max_trials
                        )
                        for intr in interventions
                    )
                ),
                timeout=self.connector_timeout,
            )
            merged = interleave_unique([r[0] for r in results], lambda t: t.nct_id, max_trials)
            return merged, [r[1] for r in results]

        async def _run_pubmed() -> tuple[list[PubMedArticle], list[ToolTraceEntry]]:
            if not pubmed_queries:
                return [], []

            async def _search() -> tuple[list[PubMedArticle], list[ToolTraceEntry]]:
                groups: list[list[PubMedArticle]] = []
                all_traces: list[ToolTraceEntry] = []
                # Sequential so NCBI pacing applies between queries.
                for query, _ in pubmed_queries:
                    found, q_traces = await self.pubmed.search_articles(
                        query, limit=max_pubmed, include_abstracts=True
                    )
                    groups.append(found)
                    all_traces.extend(q_traces)
                if not any(groups):
                    fallback = f'"{pubmed_queries[0][1]}"'
                    if fallback not in {q for q, _ in pubmed_queries}:
                        fb, fb_traces = await self.pubmed.search_articles(
                            fallback, limit=max_pubmed, include_abstracts=True
                        )
                        groups.append(fb)
                        all_traces.extend(fb_traces)
                return interleave_unique(groups, lambda a: a.pmid, max_pubmed), all_traces

            return await asyncio.wait_for(_search(), timeout=self.connector_timeout)

        trials_outcome, pubmed_outcome = await asyncio.gather(
            _run_trials(),
            _run_pubmed(),
            return_exceptions=True,
        )

        # 3. Collect ClinicalTrials outcome safely
        trial_list: list[ClinicalTrialSummary] = []
        if isinstance(trials_outcome, BaseException):
            msg = f"ClinicalTrials.gov lookup failed ({type(trials_outcome).__name__})."
            traces.append(
                ToolTraceEntry(
                    tool="clinical_trials",
                    endpoint="https://clinicaltrials.gov/api/v2/studies",
                    status="error",
                    detail=msg,
                )
            )
            source_statuses.append(
                SourceStatus(source="clinical_trials", status="error", message=msg)
            )
        else:
            trial_list, trial_traces = trials_outcome
            traces.extend(trial_traces)
            trial_errors = [t for t in trial_traces if t.status == "error"]
            if not (trial_cond or trial_intr):
                source_statuses.append(SourceStatus(source="clinical_trials", status="skipped"))
            elif trial_errors and len(trial_errors) == len(trial_traces):
                source_statuses.append(
                    SourceStatus(
                        source="clinical_trials",
                        status="error",
                        message=f"ClinicalTrials.gov error ({trial_errors[0].detail}).",
                    )
                )
            else:
                source_statuses.append(
                    SourceStatus(
                        source="clinical_trials",
                        status="ok" if trial_list else "empty",
                    )
                )

        # 4. Collect PubMed outcome safely
        article_list: list[PubMedArticle] = []
        if isinstance(pubmed_outcome, BaseException):
            msg = f"PubMed lookup failed ({type(pubmed_outcome).__name__})."
            traces.append(
                ToolTraceEntry(
                    tool="pubmed",
                    endpoint="https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
                    status="error",
                    detail=msg,
                )
            )
            source_statuses.append(SourceStatus(source="pubmed", status="error", message=msg))
        else:
            article_list, pubmed_traces = pubmed_outcome
            traces.extend(pubmed_traces)
            if not pubmed_query:
                source_statuses.append(SourceStatus(source="pubmed", status="skipped"))
            elif any(t.status == "error" for t in pubmed_traces) and not article_list:
                err_detail = next(
                    (t.detail for t in pubmed_traces if t.status == "error" and t.detail),
                    "Upstream error",
                )
                source_statuses.append(
                    SourceStatus(
                        source="pubmed",
                        status="error",
                        message=f"PubMed lookup error ({err_detail}).",
                    )
                )
            else:
                source_statuses.append(
                    SourceStatus(
                        source="pubmed",
                        status="ok" if article_list else "empty",
                    )
                )

        # 5. Construct verified citation registry for downstream grounding checks.
        registry: list[str] = []
        for r in reports:
            if r.normalized.rxcui:
                registry.append(f"RxCUI:{r.normalized.rxcui}")
            for pgx in r.pgx_guidance:
                for pmid in pgx.citations:
                    if pmid.isdigit():
                        registry.append(f"PMID:{pmid}")
        for t in trial_list:
            registry.append(t.nct_id)
        for a in article_list:
            registry.append(f"PMID:{a.pmid}")
        registry = list(dict.fromkeys(registry))

        summary_parts: list[str] = []
        if clean_condition:
            summary_parts.append(f"Condition: {clean_condition}")
        if clean_meds:
            summary_parts.append(f"Medications: {', '.join(clean_meds)}")
        if clean_symptoms:
            summary_parts.append(f"Symptoms: {', '.join(clean_symptoms)}")

        return EvidenceBrief(
            query_summary=" | ".join(summary_parts) or "Empty query",
            symptoms=clean_symptoms,
            medications=clean_meds,
            condition=clean_condition,
            red_flag_screening=red_flags,
            drug_safety_reports=reports,
            structured_interactions=structured_ddis,
            clinical_trials=trial_list,
            pubmed_articles=article_list,
            source_statuses=source_statuses,
            verified_citation_registry=registry,
            clinician_questions=_build_clinician_questions(
                clean_symptoms, reports, red_flags.is_emergency, structured_ddis
            ),
            tool_trace=traces,
        )
