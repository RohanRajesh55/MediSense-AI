"""Pydantic v2 data contracts for MediSense clinical evidence workflows."""

from typing import Literal

from pydantic import BaseModel, Field, PrivateAttr

MANDATORY_DISCLAIMER = (
    "For educational, research, and appointment-preparation purposes only. "
    "Not medical advice, diagnosis, or treatment. Always consult a qualified "
    "healthcare professional or pharmacist before changing medications or care."
)

FAERS_CAVEAT = (
    "FDA Adverse Event Reporting System (FAERS) counts reflect voluntary post-market "
    "reports and indicate association signals, not proven causation or incidence rates."
)

AcuityLevel = Literal["EMERGENCY", "URGENT", "ROUTINE"]


class RedFlagMatch(BaseModel):
    """A single matched deterministic clinical red-flag rule."""

    rule_id: str
    category: str
    severity: AcuityLevel
    matched_terms: list[str]
    rationale: str
    recommended_action: str


class RedFlagResult(BaseModel):
    """Aggregate result of deterministic emergency/urgency screening."""

    acuity: AcuityLevel
    is_emergency: bool
    matches: list[RedFlagMatch] = Field(default_factory=list)
    immediate_guidance: str
    disclaimer: str = MANDATORY_DISCLAIMER


class NormalizedDrug(BaseModel):
    """Drug name normalized to NLM RxNorm canonical ingredient/concept."""

    query: str
    rxcui: str | None = None
    canonical_name: str
    ingredient_name: str | None = None
    term_type: str | None = None
    synonyms: list[str] = Field(default_factory=list)
    match_type: Literal["exact", "approximate", "unmapped"] = "unmapped"


class AdverseReactionSignal(BaseModel):
    """Aggregated MedDRA reaction term, count, and disproportionality stats from FAERS."""

    term: str
    report_count: int
    prr: float | None = None
    chi2: float | None = None
    ror: float | None = None
    ror_ci_low: float | None = None
    ror_ci_high: float | None = None
    ic_025: float | None = None
    is_disproportionality_signal: bool = False


class PharmacogenomicGuidance(BaseModel):
    """Peer-reviewed CPIC pharmacogenomic gene-drug annotation."""

    gene: str
    cpic_level: str
    guideline_name: str | None = None
    guideline_url: str | None = None
    citations: list[str] = Field(default_factory=list)


class SpecialPopulations(BaseModel):
    """Structured OpenFDA special-population label guidance bullet lists."""

    pregnancy: list[str] = Field(default_factory=list)
    lactation: list[str] = Field(default_factory=list)
    pediatric: list[str] = Field(default_factory=list)
    geriatric: list[str] = Field(default_factory=list)


class CoMedicationMention(BaseModel):
    """A co-entered medication or class named in another drug's FDA label section."""

    label_drug: str
    mentioned_drug: str
    matched_term: str
    section: Literal["drug_interactions", "contraindications"]
    excerpt: str
    match_type: Literal["direct", "class", "enzyme"] = "direct"


class FDARecallNotice(BaseModel):
    """OpenFDA drug enforcement recall notice summary."""

    recall_number: str | None = None
    classification: str | None = None
    status: str | None = None
    recall_initiation_date: str | None = None
    reason_for_recall: str | None = None


class FDAShortageNotice(BaseModel):
    """OpenFDA drug supply shortage record summary."""

    generic_name: str | None = None
    status: str | None = None
    availability: str | None = None
    update_type: str | None = None
    initial_posting_date: str | None = None
    related_info: str | None = None


class StructuredInteractionWarning(BaseModel):
    """Structured clinical DDI severity record across co-entered medications."""

    rule_id: str
    severity: Literal["CONTRAINDICATED", "MAJOR", "MODERATE"]
    drugs: list[str] = Field(default_factory=list)
    mechanism: str
    clinical_risk: str
    management: str
    source_basis: str


class OrganImpairmentGuidance(BaseModel):
    """Renal and hepatic impairment label sentences extracted from FDA SPL prose."""

    renal: list[str] = Field(default_factory=list)
    hepatic: list[str] = Field(default_factory=list)


class FDADrugSafetyReport(BaseModel):
    """Combined OpenFDA drug label safety excerpts and FAERS signal counts."""

    query: str
    normalized: NormalizedDrug
    brand_names: list[str] = Field(default_factory=list)
    generic_names: list[str] = Field(default_factory=list)
    spl_id: str | None = None
    boxed_warning: str | None = None
    warnings: list[str] = Field(default_factory=list)
    adverse_reactions_summary: str | None = None
    drug_interactions_summary: str | None = None
    contraindications_summary: str | None = None
    full_label_sections: dict[str, str] = Field(default_factory=dict)
    special_populations: SpecialPopulations = Field(default_factory=SpecialPopulations)
    faers_top_reactions: list[AdverseReactionSignal] = Field(default_factory=list)
    symptom_label_matches: list[str] = Field(default_factory=list)
    faers_caveat: str = FAERS_CAVEAT
    source_urls: list[str] = Field(default_factory=list)
    notes: str | None = None
    co_medication_mentions: list[CoMedicationMention] = Field(default_factory=list)
    drug_classes: list[str] = Field(default_factory=list)
    atc_codes: list[str] = Field(default_factory=list)
    pgx_guidance: list[PharmacogenomicGuidance] = Field(default_factory=list)
    recalls: list[FDARecallNotice] = Field(default_factory=list)
    shortages: list[FDAShortageNotice] = Field(default_factory=list)
    organ_impairment: OrganImpairmentGuidance = Field(default_factory=OrganImpairmentGuidance)
    # Full (unclipped) label sections used for co-medication cross-checks; not serialized.
    _label_sections: dict[str, str] = PrivateAttr(default_factory=dict)


class ClinicalTrialSummary(BaseModel):
    """Structured ClinicalTrials.gov v2 study record."""

    nct_id: str
    title: str
    status: str
    phases: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    interventions: list[str] = Field(default_factory=list)
    study_type: str | None = None
    sex: str | None = None
    min_age: str | None = None
    max_age: str | None = None
    healthy_volunteers: bool | None = None
    eligibility_excerpt: str | None = None
    locations: list[str] = Field(default_factory=list)
    url: str


class PubMedArticle(BaseModel):
    """Verified PubMed article metadata from NCBI E-utilities."""

    pmid: str
    title: str
    journal: str
    pub_date: str
    pub_types: list[str] = Field(default_factory=list)
    evidence_level: str | None = None
    is_retracted: bool = False
    authors: list[str] = Field(default_factory=list)
    doi: str | None = None
    abstract: str | None = None
    url: str


class ToolTraceEntry(BaseModel):
    """Observability record for an external connector or safety step."""

    tool: str
    endpoint: str
    cache_hit: bool = False
    latency_ms: float = 0.0
    status: Literal["ok", "empty", "error"] = "ok"
    detail: str | None = None


class SourceStatus(BaseModel):
    """Per-source availability summary so partial upstream failures degrade cleanly."""

    source: Literal["rxnorm_openfda", "clinical_trials", "pubmed"]
    status: Literal["ok", "empty", "partial", "error", "skipped"]
    message: str | None = None


class CitationCheckResult(BaseModel):
    """Result of verifying generated IDs and mandatory disclaimers."""

    passed: bool
    verified_ids: list[str] = Field(default_factory=list)
    unverified_ids: list[str] = Field(default_factory=list)
    has_disclaimer: bool = False
    issues: list[str] = Field(default_factory=list)


class CitationAuditEntry(BaseModel):
    """Live primary-source verification status for a single PMID, NCT ID, or DOI."""

    id: str
    kind: Literal["PMID", "NCT", "DOI"]
    status: Literal["VERIFIED", "RETRACTED", "MISMATCH_SUSPECTED", "NOT_FOUND", "ERROR"]
    title: str | None = None
    detail: str | None = None
    url: str | None = None
    authors: list[str] = Field(default_factory=list)
    year: str | None = None
    claim_excerpt: str | None = None
    mismatch_reason: str | None = None
    citation_count: int | None = None


class CitationAuditResult(BaseModel):
    """Result of checking draft citations against live PubMed, ClinicalTrials, and Crossref."""

    total_found: int = 0
    verified_count: int = 0
    retracted_count: int = 0
    mismatch_count: int = 0
    not_found_count: int = 0
    has_disclaimer: bool = False
    passed: bool = False
    entries: list[CitationAuditEntry] = Field(default_factory=list)


class EvidenceBrief(BaseModel):
    """Complete evidence-grounded clinical & medication-safety brief."""

    query_summary: str
    symptoms: list[str] = Field(default_factory=list)
    medications: list[str] = Field(default_factory=list)
    condition: str | None = None
    red_flag_screening: RedFlagResult
    drug_safety_reports: list[FDADrugSafetyReport] = Field(default_factory=list)
    structured_interactions: list[StructuredInteractionWarning] = Field(default_factory=list)
    clinical_trials: list[ClinicalTrialSummary] = Field(default_factory=list)
    pubmed_articles: list[PubMedArticle] = Field(default_factory=list)
    source_statuses: list[SourceStatus] = Field(default_factory=list)
    verified_citation_registry: list[str] = Field(default_factory=list)
    clinician_questions: list[str] = Field(default_factory=list)
    tool_trace: list[ToolTraceEntry] = Field(default_factory=list)
    disclaimer: str = MANDATORY_DISCLAIMER
