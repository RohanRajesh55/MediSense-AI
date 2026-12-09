export type {
  AcuityLevel,
  AdverseReactionSignal,
  CitationAuditEntry,
  CitationAuditResult,
  CitationCheckResult,
  ClinicalTrialSummary,
  EvidenceBrief,
  FDADrugSafetyReport,
  FDARecallNotice,
  FDAShortageNotice,
  NormalizedDrug,
  OrganImpairmentGuidance,
  PubMedArticle,
  RedFlagMatch,
  RedFlagResult,
  SourceStatus,
  SpecialPopulations,
  StructuredInteractionWarning,
  ToolTraceEntry,
} from "../worker/types";

export interface HealthInfo {
  status: string;
  version: string;
}

export interface EvalSummary {
  mode: string;
  summary: {
    total_cases: number;
    passed_cases: number;
    pass_rate_pct: number;
    red_flag_recall_pct: number;
    false_positive_rate_pct: number;
    drug_safety_accuracy_pct: number;
    hallucinated_id_catch_pct: number;
  };
}
