export type AcuityLevel = "EMERGENCY" | "URGENT" | "ROUTINE";

export interface RedFlagMatch {
  rule_id: string;
  category: string;
  severity: AcuityLevel;
  matched_terms: string[];
  rationale: string;
  recommended_action: string;
}

export interface RedFlagResult {
  acuity: AcuityLevel;
  is_emergency: boolean;
  matches: RedFlagMatch[];
  immediate_guidance: string;
  disclaimer: string;
}

export interface NormalizedDrug {
  query: string;
  rxcui: string | null;
  canonical_name: string;
  ingredient_name: string | null;
  term_type: string | null;
  synonyms: string[];
  match_type: "exact" | "approximate" | "unmapped";
}

export interface AdverseReactionSignal {
  term: string;
  report_count: number;
  prr?: number | null;
  chi2?: number | null;
  ror?: number | null;
  ror_ci_low?: number | null;
  ror_ci_high?: number | null;
  ic_025?: number | null;
  is_disproportionality_signal?: boolean;
}

export interface PharmacogenomicGuidance {
  gene: string;
  cpic_level: string;
  guideline_name?: string | null;
  guideline_url?: string | null;
  citations: string[];
}

export interface SpecialPopulations {
  pregnancy: string[];
  lactation: string[];
  pediatric: string[];
  geriatric: string[];
}

export interface FDARecallNotice {
  recall_number?: string | null;
  classification?: string | null;
  status?: string | null;
  recall_initiation_date?: string | null;
  reason_for_recall?: string | null;
}

export interface FDAShortageNotice {
  generic_name?: string | null;
  status?: string | null;
  availability?: string | null;
  update_type?: string | null;
  initial_posting_date?: string | null;
  related_info?: string | null;
}

export interface StructuredInteractionWarning {
  rule_id: string;
  severity: "CONTRAINDICATED" | "MAJOR" | "MODERATE";
  drugs: string[];
  mechanism: string;
  clinical_risk: string;
  management: string;
  source_basis: string;
}

export interface OrganImpairmentGuidance {
  renal: string[];
  hepatic: string[];
}

export interface CoMedicationMention {
  label_drug: string;
  mentioned_drug: string;
  matched_term: string;
  section: "drug_interactions" | "contraindications";
  excerpt: string;
  match_type?: "direct" | "class" | "enzyme";
}

export interface FDADrugSafetyReport {
  query: string;
  normalized: NormalizedDrug;
  brand_names: string[];
  generic_names: string[];
  spl_id: string | null;
  boxed_warning: string | null;
  warnings: string[];
  adverse_reactions_summary: string | null;
  drug_interactions_summary: string | null;
  contraindications_summary: string | null;
  full_label_sections?: Record<string, string>;
  special_populations?: SpecialPopulations;
  faers_top_reactions: AdverseReactionSignal[];
  symptom_label_matches: string[];
  faers_caveat: string;
  source_urls: string[];
  notes: string | null;
  co_medication_mentions?: CoMedicationMention[];
  drug_classes?: string[];
  atc_codes?: string[];
  pgx_guidance?: PharmacogenomicGuidance[];
  recalls?: FDARecallNotice[];
  shortages?: FDAShortageNotice[];
  organ_impairment?: OrganImpairmentGuidance;
}

export interface ClinicalTrialSummary {
  nct_id: string;
  title: string;
  status: string;
  phases: string[];
  conditions: string[];
  interventions: string[];
  study_type?: string | null;
  sex?: string | null;
  min_age?: string | null;
  max_age?: string | null;
  healthy_volunteers?: boolean | null;
  eligibility_excerpt: string | null;
  locations: string[];
  url: string;
}

export interface PubMedArticle {
  pmid: string;
  title: string;
  journal: string;
  pub_date: string;
  pub_types: string[];
  evidence_level?: string | null;
  is_retracted?: boolean;
  authors: string[];
  doi: string | null;
  abstract?: string | null;
  url: string;
}

export interface ToolTraceEntry {
  tool: string;
  endpoint: string;
  cache_hit: boolean;
  latency_ms: number;
  status: "ok" | "empty" | "error";
  detail?: string | null;
}

export interface SourceStatus {
  source: "rxnorm_openfda" | "clinical_trials" | "pubmed";
  status: "ok" | "empty" | "partial" | "error" | "skipped";
  message?: string | null;
}

export interface CitationCheckResult {
  passed: boolean;
  verified_ids: string[];
  unverified_ids: string[];
  has_disclaimer: boolean;
  issues: string[];
}

export interface CitationAuditEntry {
  id: string;
  kind: "PMID" | "NCT" | "DOI";
  status: "VERIFIED" | "RETRACTED" | "MISMATCH_SUSPECTED" | "NOT_FOUND" | "ERROR";
  title?: string | null;
  detail?: string | null;
  url?: string | null;
  authors?: string[];
  year?: string | null;
  claim_excerpt?: string | null;
  mismatch_reason?: string | null;
  citation_count?: number | null;
}

export interface CitationAuditResult {
  total_found: number;
  verified_count: number;
  retracted_count: number;
  mismatch_count?: number;
  not_found_count: number;
  has_disclaimer: boolean;
  passed: boolean;
  entries: CitationAuditEntry[];
}

export interface EvidenceBrief {
  query_summary: string;
  symptoms: string[];
  medications: string[];
  condition: string | null;
  red_flag_screening: RedFlagResult;
  drug_safety_reports: FDADrugSafetyReport[];
  structured_interactions?: StructuredInteractionWarning[];
  clinical_trials: ClinicalTrialSummary[];
  pubmed_articles: PubMedArticle[];
  source_statuses: SourceStatus[];
  verified_citation_registry: string[];
  clinician_questions: string[];
  tool_trace: ToolTraceEntry[];
  disclaimer: string;
}
