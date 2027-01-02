import { useEffect, useRef, useState } from "react";
import { auditLiveCitations, fetchEvals, runEvidenceBrief, verifyDraftCitations } from "./api";
import { DrugSafetyPanel } from "./components/DrugSafetyPanel";
import { ExpandableText } from "./components/ExpandableText";
import { PrintableBrief } from "./components/PrintableBrief";
import { EmergencyGuideView } from "./components/EmergencyGuideView";
import { GuideView } from "./components/GuideView";
import { HomeView } from "./components/HomeView";
import { LegalViews } from "./components/LegalViews";
import { downloadBriefJson, downloadBriefMarkdown } from "./utils/briefExport";
import { splitEligibilityCriteria } from "./utils/formatFda";
import type {
  CitationAuditResult,
  CitationCheckResult,
  EvalSummary,
  EvidenceBrief,
  SourceStatus,
} from "./types";

type TopView =
  | "home"
  | "workbench"
  | "emergency"
  | "verifier"
  | "guide"
  | "disclaimer"
  | "privacy"
  | "terms";
type EvidenceTab = "safety" | "trials" | "pubmed";
type PresetKey = "ozempic" | "advil" | "emergency";

const PAGE_TITLES: Record<TopView, string> = {
  home: "MediSense — Evidence-Grounded Medication Safety & Clinical Research",
  workbench: "Evidence Lookup — MediSense",
  emergency: "Emergency & Urgent Symptom Guide — MediSense",
  verifier: "Citation Grounding Checker — MediSense",
  guide: "User & Integration Guide — MediSense",
  disclaimer: "Medical & Data Disclaimer — MediSense",
  privacy: "Privacy Policy — MediSense",
  terms: "Terms of Use — MediSense",
};

const PRESETS: Record<
  PresetKey,
  { label: string; meds: string; condition: string; notes: string }
> = {
  ozempic: {
    label: "Ozempic + type 2 diabetes",
    meds: "Ozempic",
    condition: "type 2 diabetes",
    notes: "nausea, mild fatigue; started 2 weeks ago",
  },
  advil: {
    label: "Advil + stomach pain",
    meds: "Advil",
    condition: "osteoarthritis",
    notes: "stomach pain, heartburn; no vomiting blood",
  },
  emergency: {
    label: "Emergency red-flag test",
    meds: "lamotrigine",
    condition: "",
    notes: "blistering rash, fever; started medication 12 days ago and developed mouth sores with rash",
  },
};

const HISTORY_STORAGE_KEY = "medisense_recent_briefs_v1";

interface LocalBriefEntry {
  id: string;
  label: string;
  meds: string;
  condition: string;
  notes: string;
  brief: EvidenceBrief;
}

function loadLocalHistory(): LocalBriefEntry[] {
  try {
    const raw = window.localStorage.getItem(HISTORY_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as LocalBriefEntry[]) : [];
  } catch {
    return [];
  }
}

function saveLocalHistory(items: LocalBriefEntry[]): void {
  try {
    window.localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(items.slice(0, 5)));
  } catch {
    // Ignore storage quota or private-mode restrictions.
  }
}

const SOURCE_LABELS: Record<SourceStatus["source"], string> = {
  rxnorm_openfda: "RxNorm & OpenFDA Drug Safety",
  clinical_trials: "ClinicalTrials.gov",
  pubmed: "PubMed Literature",
};

function parseSymptomsAndContext(rawNotes: string): { symptoms: string[]; contextText: string } {
  const cleaned = rawNotes.trim();
  if (!cleaned) return { symptoms: [], contextText: "" };
  const primarySegment = cleaned.split(";")[0] ?? "";
  const symptoms = primarySegment
    .split(",")
    .map((s) => s.trim())
    .filter((s) => s.length > 0 && s.length <= 60);
  return { symptoms, contextText: cleaned };
}

function IconCheck({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      className={className}
      aria-hidden="true"
    >
      <path strokeLinecap="round" strokeLinejoin="round" d="M3.5 8.5L6.5 11.5L12.5 4.5" />
    </svg>
  );
}

function IconAlert({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      className={className}
      aria-hidden="true"
    >
      <path strokeLinecap="round" strokeLinejoin="round" d="M8 2.25L14 13H2L8 2.25Z" />
      <path strokeLinecap="round" d="M8 6.25V9.25" />
      <circle cx="8" cy="11.25" r="0.5" fill="currentColor" stroke="none" />
    </svg>
  );
}

function IconExternal({ className = "h-3.5 w-3.5" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      className={className}
      aria-hidden="true"
    >
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        d="M6.5 3.5H3.5V12.5H12.5V9.5M9.5 3.5H12.5V6.5M12.5 3.5L7 9"
      />
    </svg>
  );
}

function IconMenu({ open }: { open: boolean }) {
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      className="h-5 w-5"
      aria-hidden="true"
    >
      {open ? (
        <path strokeLinecap="round" d="M5 5L15 15M15 5L5 15" />
      ) : (
        <path strokeLinecap="round" d="M3 6H17M3 10H17M3 14H17" />
      )}
    </svg>
  );
}

const PRIMARY_NAV: ReadonlyArray<{ id: TopView; label: string }> = [
  { id: "home", label: "Home" },
  { id: "workbench", label: "Evidence Lookup" },
  { id: "emergency", label: "Emergency Guide" },
  { id: "verifier", label: "Citation Checker" },
  { id: "guide", label: "Guide" },
];

export function App() {
  const [view, setView] = useState<TopView>("home");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [evidenceTab, setEvidenceTab] = useState<EvidenceTab>("safety");

  const [medsInput, setMedsInput] = useState(PRESETS.ozempic.meds);
  const [conditionInput, setConditionInput] = useState(PRESETS.ozempic.condition);
  const [notesInput, setNotesInput] = useState(PRESETS.ozempic.notes);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [brief, setBrief] = useState<EvidenceBrief | null>(null);
  const [evals, setEvals] = useState<EvalSummary | null>(null);

  const [draftText, setDraftText] = useState(
    "Once-weekly semaglutide weight trial (Wilding et al., 2021, 10.1056/NEJMoa2032183, NCT03548935) and GLP-1 emergency clinicians review (PMID:38241775). For educational purposes only; not medical advice.",
  );
  const [registryInput, setRegistryInput] = useState("RxCUI:1991307, PMID:38241775");
  const [auditMode, setAuditMode] = useState<"live" | "session">("live");
  const [auditOut, setAuditOut] = useState<CitationAuditResult | null>(null);
  const [verifyOut, setVerifyOut] = useState<CitationCheckResult | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [safetyViewMode, setSafetyViewMode] = useState<"patient" | "research">("patient");
  const [recentHistory, setRecentHistory] = useState<LocalBriefEntry[]>(() => loadLocalHistory());
  const [trialFilter, setTrialFilter] = useState<"all" | "recruiting" | "adults">("all");
  const [pubmedHighEvidenceOnly, setPubmedHighEvidenceOnly] = useState(false);

  const activeAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    document.title = PAGE_TITLES[view];
  }, [view]);

  useEffect(() => {
    const controller = new AbortController();
    void fetchEvals(controller.signal).then(setEvals).catch(() => undefined);
    return () => {
      controller.abort();
      activeAbortRef.current?.abort();
    };
  }, []);

  function navigateTo(next: TopView) {
    setView(next);
    setMobileMenuOpen(false);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function applyPreset(key: PresetKey, autoRun = false) {
    const p = PRESETS[key];
    setMedsInput(p.meds);
    setConditionInput(p.condition);
    setNotesInput(p.notes);
    setError(null);
    if (autoRun) {
      void executeQueryWithValues(p.meds, p.condition, p.notes);
    }
  }

  function handleStartFromHome(preset?: PresetKey) {
    setView("workbench");
    setMobileMenuOpen(false);
    if (preset) {
      applyPreset(preset, true);
    }
  }

  function handleCancelQuery() {
    activeAbortRef.current?.abort();
    activeAbortRef.current = null;
    setLoading(false);
  }

  async function executeQueryWithValues(rawMeds: string, rawCondition: string, rawNotes: string) {
    activeAbortRef.current?.abort();
    const controller = new AbortController();
    activeAbortRef.current = controller;

    setLoading(true);
    setError(null);

    const medications = rawMeds
      .split(",")
      .map((m) => m.trim())
      .filter(Boolean);
    const condition = rawCondition.trim() || null;
    const { symptoms, contextText } = parseSymptomsAndContext(rawNotes);

    if (medications.length === 0 && !condition && symptoms.length === 0 && !contextText) {
      setLoading(false);
      setError("Enter at least a medication, condition, or symptom/note to check.");
      return;
    }

    try {
      const data = await runEvidenceBrief(
        {
          medications,
          condition,
          symptoms,
          context_text: contextText,
        },
        controller.signal,
      );
      if (controller.signal.aborted) return;

      setBrief(data);
      const nextEntry: LocalBriefEntry = {
        id: `${Date.now()}`,
        label: data.query_summary,
        meds: rawMeds,
        condition: rawCondition,
        notes: rawNotes,
        brief: data,
      };
      setRecentHistory((prev) => {
        const deduped = [
          nextEntry,
          ...prev.filter((item) => item.label !== data.query_summary),
        ].slice(0, 5);
        saveLocalHistory(deduped);
        return deduped;
      });
      const sampleIds = data.verified_citation_registry.slice(0, 2).join(" and ");
      setRegistryInput(data.verified_citation_registry.join(", "));
      setDraftText(
        sampleIds
          ? `Summary citing verified references (${sampleIds}) from the current lookup. For educational purposes only; not medical advice.`
          : "No external citations required. For educational purposes only; not medical advice.",
      );
      setVerifyOut(null);

      if (data.drug_safety_reports.length > 0) {
        setEvidenceTab("safety");
      } else if (data.clinical_trials.length > 0) {
        setEvidenceTab("trials");
      } else {
        setEvidenceTab("pubmed");
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      setError(err instanceof Error ? err.message : "Unable to complete request.");
    } finally {
      if (activeAbortRef.current === controller) {
        activeAbortRef.current = null;
        setLoading(false);
      }
    }
  }

  function handleFormKeyDown(e: React.KeyboardEvent<HTMLFormElement>) {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && !loading) {
      e.preventDefault();
      void executeQueryWithValues(medsInput, conditionInput, notesInput);
    }
  }

  function handleLoadRecent(entry: LocalBriefEntry) {
    setMedsInput(entry.meds);
    setConditionInput(entry.condition);
    setNotesInput(entry.notes);
    setBrief(entry.brief);
    setRegistryInput(entry.brief.verified_citation_registry.join(", "));
    setVerifyOut(null);
    setError(null);
  }

  function handleClearHistory() {
    setRecentHistory([]);
    try {
      window.localStorage.removeItem(HISTORY_STORAGE_KEY);
    } catch {
      // Ignore private-mode restrictions.
    }
  }

  async function handleVerifyDraft(e: React.FormEvent) {
    e.preventDefault();
    setVerifying(true);
    setError(null);
    try {
      if (auditMode === "live") {
        const res = await auditLiveCitations({ text: draftText });
        setAuditOut(res);
      } else {
        const parsedRegistry = registryInput
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean);
        const result = await verifyDraftCitations({
          text: draftText,
          verified_registry: parsedRegistry,
          require_disclaimer: true,
        });
        setVerifyOut(result);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed.");
    } finally {
      setVerifying(false);
    }
  }

  async function handleAuditFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const content = (await file.text()).slice(0, 60000);
      setDraftText(content);
      setAuditOut(null);
      setError(null);
    } catch {
      setError("Could not read selected file in browser.");
    } finally {
      e.target.value = "";
    }
  }

  const failedSources = (brief?.source_statuses ?? []).filter(
    (s) => s.status === "error" || s.status === "partial",
  );

  // Only the Evidence Lookup page swaps in the print summary; other pages print normally.
  const printableBrief = view === "workbench" && !loading ? brief : null;

  return (
    <div
      className={`${printableBrief ? "print-root " : ""}flex min-h-screen flex-col bg-[#F8F9FA] text-[#111827]`}
    >
      {/* Responsive Clinical Header (clean single row on mobile & desktop, zero version clutter) */}
      <header className="sticky top-0 z-20 border-b border-[#E5E7EB] bg-[#FFFFFF]">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-8">
          <button
            type="button"
            onClick={() => navigateTo("home")}
            className="flex min-w-0 items-center gap-3 text-left"
          >
            <img
              src="/logo-mark.png"
              alt="MediSense logo"
              className="h-9 w-9 shrink-0 object-contain"
            />
            <div className="min-w-0">
              <div className="truncate text-base font-semibold tracking-tight text-[#111827]">
                MediSense
              </div>
              <p className="truncate text-xs text-[#6B7280]">
                Clinical Evidence &amp; Medication Safety
              </p>
            </div>
          </button>

          {/* Desktop / Tablet Navigation */}
          <nav aria-label="Primary pages" className="hidden items-center gap-1 md:flex">
            {PRIMARY_NAV.map(({ id, label }) => {
              const active = view === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => navigateTo(id)}
                  aria-current={active ? "page" : undefined}
                  className={`whitespace-nowrap rounded-md px-3 py-2 text-[13px] font-medium transition-colors ${
                    active
                      ? "bg-[#F0FDFA] text-[#0F766E] ring-1 ring-[#0F766E]/30"
                      : "text-[#4B5563] hover:bg-[#F3F4F6] hover:text-[#111827]"
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </nav>

          {/* Mobile Menu Toggle */}
          <button
            type="button"
            onClick={() => setMobileMenuOpen((prev) => !prev)}
            aria-expanded={mobileMenuOpen}
            aria-label="Toggle navigation menu"
            className="inline-flex items-center gap-1.5 rounded-md border border-[#E5E7EB] bg-[#FFFFFF] px-2.5 py-1.5 text-xs font-medium text-[#374151] hover:bg-[#F3F4F6] md:hidden"
          >
            <IconMenu open={mobileMenuOpen} />
            <span>Menu</span>
          </button>
        </div>

        {/* Mobile Drawer */}
        {mobileMenuOpen && (
          <nav
            aria-label="Mobile navigation"
            className="border-t border-[#E5E7EB] bg-[#FFFFFF] px-4 py-2.5 md:hidden"
          >
            <div className="flex flex-col gap-1">
              {PRIMARY_NAV.map(({ id, label }) => {
                const active = view === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => navigateTo(id)}
                    aria-current={active ? "page" : undefined}
                    className={`rounded-md px-3 py-2 text-left text-sm font-medium transition-colors ${
                      active
                        ? "bg-[#F0FDFA] text-[#0F766E]"
                        : "text-[#374151] hover:bg-[#F3F4F6]"
                    }`}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          </nav>
        )}
      </header>

      {/* Main Content */}
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
        {view === "home" && (
          <HomeView onStartLookup={handleStartFromHome} onNavigate={navigateTo} />
        )}

        {view === "workbench" && (
          <div className="space-y-6">
            {/* Guided Query Form */}
            <section
              aria-labelledby="query-heading"
              className="rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-4 sm:p-6"
            >
              <div className="mb-4 flex flex-col gap-3 border-b border-[#E5E7EB] pb-4 lg:flex-row lg:items-start lg:justify-between">
                <div>
                  <h1 id="query-heading" className="text-base font-semibold text-[#111827]">
                    Medication &amp; Clinical Evidence Lookup
                  </h1>
                  <p className="mt-0.5 max-w-[65ch] text-xs leading-relaxed text-[#4B5563]">
                    Enter a medication name, a health condition, or symptoms below. All results are
                    pulled live from official FDA and NIH databases.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-1.5" aria-label="Example queries">
                  <span className="mr-1 text-xs font-medium text-[#6B7280]">Examples:</span>
                  {(Object.keys(PRESETS) as PresetKey[]).map((key) => (
                    <button
                      key={key}
                      type="button"
                      onClick={() => applyPreset(key, true)}
                      className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] px-2.5 py-1 text-xs font-medium text-[#374151] transition-colors hover:border-[#0F766E] hover:text-[#0F766E]"
                    >
                      {PRESETS[key].label}
                    </button>
                  ))}
                </div>
              </div>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void executeQueryWithValues(medsInput, conditionInput, notesInput);
                }}
                onKeyDown={handleFormKeyDown}
                className="space-y-4"
              >
                <div className="grid gap-4 md:grid-cols-2">
                  <div>
                    <label
                      htmlFor="medications-input"
                      className="mb-1 block text-xs font-semibold text-[#374151]"
                    >
                      1. Medication(s) — optional
                    </label>
                    <input
                      id="medications-input"
                      type="text"
                      value={medsInput}
                      onChange={(e) => setMedsInput(e.target.value)}
                      placeholder="Brand or generic, e.g. Ozempic, ibuprofen"
                      maxLength={300}
                      className="w-full rounded-md border border-[#E5E7EB] bg-[#FFFFFF] px-3 py-2 text-sm text-[#111827] placeholder-[#9CA3AF] focus:border-[#0F766E] focus:outline-none focus:ring-1 focus:ring-[#0F766E]"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="condition-input"
                      className="mb-1 block text-xs font-semibold text-[#374151]"
                    >
                      2. Condition or Topic — optional
                    </label>
                    <input
                      id="condition-input"
                      type="text"
                      value={conditionInput}
                      onChange={(e) => setConditionInput(e.target.value)}
                      placeholder="e.g. type 2 diabetes, asthma"
                      maxLength={200}
                      className="w-full rounded-md border border-[#E5E7EB] bg-[#FFFFFF] px-3 py-2 text-sm text-[#111827] placeholder-[#9CA3AF] focus:border-[#0F766E] focus:outline-none focus:ring-1 focus:ring-[#0F766E]"
                    />
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="notes-input"
                    className="mb-1 block text-xs font-semibold text-[#374151]"
                  >
                    3. Symptoms &amp; Notes — optional
                  </label>
                  <textarea
                    id="notes-input"
                    rows={2}
                    value={notesInput}
                    onChange={(e) => setNotesInput(e.target.value)}
                    placeholder="Comma-separated symptoms or context (e.g. nausea, fatigue; started 2 weeks ago)"
                    maxLength={2000}
                    className="w-full rounded-md border border-[#E5E7EB] bg-[#FFFFFF] px-3 py-2 text-sm text-[#111827] placeholder-[#9CA3AF] focus:border-[#0F766E] focus:outline-none focus:ring-1 focus:ring-[#0F766E]"
                  />
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                  <span className="text-xs text-[#6B7280]">
                    Shortcut:{" "}
                    <kbd className="rounded border border-[#E5E7EB] bg-[#F8F9FA] px-1.5 py-0.5 font-mono-id text-[11px]">
                      Cmd/Ctrl + Enter
                    </kbd>
                  </span>

                  <div className="flex items-center gap-2">
                    {loading && (
                      <button
                        type="button"
                        onClick={handleCancelQuery}
                        className="rounded-md border border-[#E5E7EB] bg-[#FFFFFF] px-3.5 py-2 text-xs font-medium text-[#4B5563] hover:bg-[#F3F4F6]"
                      >
                        Cancel
                      </button>
                    )}
                    <button
                      type="submit"
                      disabled={loading}
                      className="rounded-md bg-[#0F766E] px-4 py-2 text-sm font-medium text-[#FFFFFF] transition-colors hover:bg-[#0D645D] disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {loading ? "Checking Official Sources..." : "Search Evidence"}
                    </button>
                  </div>
                </div>
              </form>

              {error && (
                <div
                  role="alert"
                  className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-sm text-[#B91C1C]"
                >
                  <span>{error}</span>
                  <button
                    type="button"
                    onClick={() =>
                      void executeQueryWithValues(medsInput, conditionInput, notesInput)
                    }
                    className="rounded border border-[#FECACA] bg-[#FFFFFF] px-2.5 py-1 text-xs font-medium text-[#B91C1C] hover:bg-[#FEF2F2]"
                  >
                    Retry
                  </button>
                </div>
              )}

              {recentHistory.length > 0 && (
                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#E5E7EB] pt-3 text-xs">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-medium text-[#6B7280]">
                      Recent (saved on this device only):
                    </span>
                    {recentHistory.map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => handleLoadRecent(item)}
                        className="max-w-[220px] truncate rounded border border-[#E5E7EB] bg-[#F8F9FA] px-2 py-0.5 text-[#374151] hover:border-[#0F766E] hover:text-[#0F766E]"
                        title={item.label}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={handleClearHistory}
                    className="text-[#6B7280] underline hover:text-[#111827]"
                  >
                    Clear history
                  </button>
                </div>
              )}
            </section>

            {/* Skeleton Loading State */}
            {loading && (
              <section
                aria-busy="true"
                aria-label="Loading evidence"
                className="space-y-4 rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5"
              >
                <div className="h-5 w-48 animate-pulse rounded bg-[#E5E7EB]" />
                <div className="h-4 w-full max-w-[68ch] animate-pulse rounded bg-[#F3F4F6]" />
                <div className="h-4 w-5/6 max-w-[60ch] animate-pulse rounded bg-[#F3F4F6]" />
                <div className="grid gap-4 pt-2 sm:grid-cols-2">
                  <div className="h-28 animate-pulse rounded bg-[#F3F4F6]" />
                  <div className="h-28 animate-pulse rounded bg-[#F3F4F6]" />
                </div>
              </section>
            )}

            {/* Empty Initial State Before First Search */}
            {!loading && !brief && (
              <section className="rounded-lg border border-dashed border-[#D1D5DB] bg-[#FFFFFF] p-6 text-center">
                <p className="text-sm font-medium text-[#374151]">
                  Click one of the example pills above or submit your own lookup to view FDA safety
                  summaries, FAERS reaction charts, recruiting trials, and PubMed studies.
                </p>
              </section>
            )}

            {/* Results Hierarchy */}
            {!loading && brief && (
              <div aria-live="polite" className="space-y-5">
                {/* Client-side appointment-prep export (nothing is uploaded or stored) */}
                <div className="flex flex-wrap items-center justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => downloadBriefMarkdown(brief)}
                    className="rounded-md border border-[#E5E7EB] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F766E] hover:bg-[#F0FDFA]"
                  >
                    Download summary (.md)
                  </button>
                  <button
                    type="button"
                    onClick={() => downloadBriefJson(brief)}
                    className="rounded-md border border-[#E5E7EB] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#374151] hover:bg-[#F3F4F6]"
                  >
                    Export JSON (.json)
                  </button>
                  <button
                    type="button"
                    onClick={() => window.print()}
                    className="rounded-md border border-[#E5E7EB] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F766E] hover:bg-[#F0FDFA]"
                  >
                    Print / save as PDF
                  </button>
                </div>
                {failedSources.length > 0 && (
                  <div
                    role="status"
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#FDE68A] bg-[#FFFBEB] px-4 py-3 text-xs text-[#B45309]"
                  >
                    <div className="flex items-start gap-2">
                      <IconAlert className="mt-0.5 h-4 w-4 shrink-0" />
                      <div>
                        <span className="font-semibold">Partial source notice: </span>
                        {failedSources
                          .map((s) => `${SOURCE_LABELS[s.source]} (${s.message ?? "unavailable"})`)
                          .join(" · ")}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        void executeQueryWithValues(medsInput, conditionInput, notesInput)
                      }
                      className="rounded border border-[#FDE68A] bg-[#FFFFFF] px-2.5 py-1 font-medium text-[#B45309] hover:bg-[#FFFBEB]"
                    >
                      Retry Query
                    </button>
                  </div>
                )}

                {/* Triage Strip */}
                {brief.red_flag_screening.is_emergency ? (
                  <section
                    aria-live="assertive"
                    role="alert"
                    className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] p-4 text-[#B91C1C]"
                  >
                    <div className="flex items-start gap-2.5">
                      <IconAlert className="mt-0.5 h-4 w-4 shrink-0" />
                      <div className="space-y-2">
                        <div className="text-sm font-semibold">
                          Emergency Red Flags Triggered:{" "}
                          {brief.red_flag_screening.immediate_guidance}
                        </div>
                        <ul className="space-y-1.5 text-xs text-[#991B1B]">
                          {brief.red_flag_screening.matches.map((m) => (
                            <li key={m.rule_id} className="max-w-[68ch]">
                              <span className="font-mono-id font-semibold">{m.rule_id}</span>{" "}
                              <span className="font-semibold">({m.category}):</span> matched{" "}
                              {m.matched_terms.join(", ")} — {m.recommended_action}
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  </section>
                ) : brief.red_flag_screening.acuity === "URGENT" ? (
                  <section
                    aria-live="polite"
                    className="rounded-lg border border-[#FDE68A] bg-[#FFFBEB] p-4 text-[#B45309]"
                  >
                    <div className="flex items-start gap-2.5">
                      <IconAlert className="mt-0.5 h-4 w-4 shrink-0" />
                      <div className="space-y-1 text-xs">
                        <p className="text-sm font-semibold">
                          Urgent Notice: {brief.red_flag_screening.immediate_guidance}
                        </p>
                        {brief.red_flag_screening.matches.map((m) => (
                          <p key={m.rule_id} className="max-w-[68ch]">
                            <span className="font-mono-id font-semibold">{m.rule_id}</span> (
                            {m.category}): {m.recommended_action}
                          </p>
                        ))}
                      </div>
                    </div>
                  </section>
                ) : (
                  <div className="flex items-center gap-2 rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] px-4 py-2.5 text-xs text-[#4B5563]">
                    <IconCheck className="h-4 w-4 shrink-0 text-[#0F766E]" />
                    <span>No deterministic red flags triggered for the provided input.</span>
                  </div>
                )}

                {/* Primary Evidence Card */}
                <section className="rounded-lg border border-[#E5E7EB] bg-[#FFFFFF]">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E5E7EB] px-4 py-1.5">
                    <div
                      role="tablist"
                      aria-label="Evidence sections"
                      className="flex flex-wrap"
                    >
                      {(
                        [
                          {
                            id: "safety",
                            label: `Drug Safety (${brief.drug_safety_reports.length})`,
                          },
                          {
                            id: "trials",
                            label: `Clinical Trials (${brief.clinical_trials.length})`,
                          },
                          {
                            id: "pubmed",
                            label: `PubMed Literature (${brief.pubmed_articles.length})`,
                          },
                        ] as const
                      ).map(({ id, label }) => {
                        const active = evidenceTab === id;
                        return (
                          <button
                            key={id}
                            role="tab"
                            type="button"
                            aria-selected={active}
                            onClick={() => setEvidenceTab(id)}
                            className={`-mb-px border-b-2 px-3 py-2.5 text-sm font-medium transition-colors ${
                              active
                                ? "border-[#0F766E] text-[#0F766E]"
                                : "border-transparent text-[#4B5563] hover:text-[#111827]"
                            }`}
                          >
                            {label}
                          </button>
                        );
                      })}
                    </div>

                    {evidenceTab === "safety" && (
                      <div
                        className="inline-flex items-center rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-0.5 text-xs"
                        role="group"
                        aria-label="Reading view mode"
                      >
                        <button
                          type="button"
                          onClick={() => setSafetyViewMode("patient")}
                          className={`rounded px-2.5 py-1 font-medium transition-colors ${
                            safetyViewMode === "patient"
                              ? "bg-[#FFFFFF] text-[#0F766E] shadow-xs"
                              : "text-[#4B5563] hover:text-[#111827]"
                          }`}
                        >
                          Plain-English Summary
                        </button>
                        <button
                          type="button"
                          onClick={() => setSafetyViewMode("research")}
                          className={`rounded px-2.5 py-1 font-medium transition-colors ${
                            safetyViewMode === "research"
                              ? "bg-[#FFFFFF] text-[#0F766E] shadow-xs"
                              : "text-[#4B5563] hover:text-[#111827]"
                          }`}
                        >
                          Research &amp; Clinician Stats
                        </button>
                      </div>
                    )}
                  </div>

                  <div className="p-4 sm:p-5">
                    {evidenceTab === "safety" && (
                      <DrugSafetyPanel
                        reports={brief.drug_safety_reports}
                        structuredInteractions={brief.structured_interactions}
                        viewMode={safetyViewMode}
                      />
                    )}

                    {evidenceTab === "trials" && (() => {
                      const filteredTrials = brief.clinical_trials.filter((t) => {
                        if (trialFilter === "recruiting") return t.status === "RECRUITING";
                        if (trialFilter === "adults") {
                          return !t.min_age || /\b(18|19|2\d|3\d|4\d|5\d|6\d)\b/.test(t.min_age);
                        }
                        return true;
                      });
                      return (
                      <div>
                        {brief.clinical_trials.length === 0 ? (
                          <p className="text-sm text-[#4B5563]">
                            No recruiting, active, or completed trials matched this query.
                          </p>
                        ) : (
                          <>
                            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                              {brief.clinical_trials.every((t) => t.status !== "RECRUITING") ? (
                                <p className="text-xs text-[#4B5563]">
                                  No recruiting studies were found, so active (not recruiting) and
                                  completed studies are shown instead.
                                </p>
                              ) : (
                                <span className="text-xs text-[#6B7280]">
                                  Showing {filteredTrials.length} of {brief.clinical_trials.length} studies
                                </span>
                              )}
                              <div className="flex flex-wrap gap-1.5 text-xs">
                                {(
                                  [
                                    ["all", "All"],
                                    ["recruiting", "Recruiting only"],
                                    ["adults", "Adults (18+)"],
                                  ] as const
                                ).map(([fid, label]) => (
                                  <button
                                    key={fid}
                                    type="button"
                                    onClick={() => setTrialFilter(fid)}
                                    className={`rounded border px-2 py-0.5 font-medium ${
                                      trialFilter === fid
                                        ? "border-[#0F766E] bg-[#F0FDFA] text-[#0F766E]"
                                        : "border-[#E5E7EB] bg-[#FFFFFF] text-[#4B5563] hover:text-[#111827]"
                                    }`}
                                  >
                                    {label}
                                  </button>
                                ))}
                              </div>
                            </div>
                            {filteredTrials.length === 0 && (
                              <p className="text-xs text-[#4B5563]">
                                No studies matched the selected eligibility filter.
                              </p>
                            )}
                            {/* Mobile stacked trial cards */}
                            <div className="space-y-3 md:hidden">
                              {filteredTrials.map((trial) => (
                                <div
                                  key={trial.nct_id}
                                  className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-3.5 text-xs"
                                >
                                  <div className="flex flex-wrap items-center justify-between gap-2">
                                    <a
                                      href={trial.url}
                                      target="_blank"
                                      rel="noopener noreferrer"
                                      className="inline-flex items-center gap-1 font-mono-id font-semibold text-[#0F766E] hover:underline"
                                    >
                                      {trial.nct_id}
                                      <IconExternal />
                                    </a>
                                    <span className="rounded bg-[#FFFFFF] px-2 py-0.5 font-medium text-[#374151] ring-1 ring-[#E5E7EB]">
                                      {trial.status}
                                      {trial.phases.length > 0
                                        ? ` · ${trial.phases.join(", ")}`
                                        : ""}
                                    </span>
                                  </div>
                                  <div className="mt-2 text-sm font-medium text-[#111827]">
                                    {trial.title}
                                  </div>
                                  {(trial.sex || trial.min_age || trial.study_type) && (
                                    <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-[#374151]">
                                      {trial.study_type && (
                                        <span className="rounded bg-[#FFFFFF] px-1.5 py-0.5 ring-1 ring-[#E5E7EB]">
                                          {trial.study_type}
                                        </span>
                                      )}
                                      {trial.sex && (
                                        <span className="rounded bg-[#FFFFFF] px-1.5 py-0.5 ring-1 ring-[#E5E7EB]">
                                          Sex: {trial.sex}
                                        </span>
                                      )}
                                      {(trial.min_age || trial.max_age) && (
                                        <span className="rounded bg-[#FFFFFF] px-1.5 py-0.5 ring-1 ring-[#E5E7EB]">
                                          Ages: {trial.min_age ?? "Any"}–{trial.max_age ?? "Any"}
                                        </span>
                                      )}
                                    </div>
                                  )}
                                  {(() => {
                                    const { inclusion, exclusion } = splitEligibilityCriteria(
                                      trial.eligibility_excerpt,
                                    );
                                    if (!inclusion && !exclusion) return null;
                                    return (
                                      <div className="mt-2 space-y-1.5 text-[13.5px] leading-[1.65] text-[#374151]">
                                        {inclusion && (
                                          <div>
                                            <span className="font-semibold text-[#065F46]">
                                              Inclusion Criteria:{" "}
                                            </span>
                                            <ExpandableText
                                              text={inclusion}
                                              previewChars={190}
                                              preserveLineBreaks
                                            />
                                          </div>
                                        )}
                                        {exclusion && (
                                          <div>
                                            <span className="font-semibold text-[#92400E]">
                                              Exclusion Criteria:{" "}
                                            </span>
                                            <ExpandableText
                                              text={exclusion}
                                              previewChars={190}
                                              preserveLineBreaks
                                            />
                                          </div>
                                        )}
                                      </div>
                                    );
                                  })()}
                                  {trial.locations.length > 0 && (
                                    <p className="mt-1 text-[#6B7280]">
                                      Sites: {trial.locations.join(" · ")}
                                    </p>
                                  )}
                                </div>
                              ))}
                            </div>

                            {/* Tablet/Desktop clinical trials table */}
                            <div className="hidden overflow-x-auto md:block">
                              <table className="w-full border-collapse text-left text-sm">
                                <thead>
                                  <tr className="border-b border-[#E5E7EB] text-xs font-semibold uppercase tracking-wide text-[#6B7280]">
                                    <th className="py-2 pr-4">Study ID</th>
                                    <th className="py-2 pr-4">Title &amp; Eligibility</th>
                                    <th className="py-2 pr-4">Phase</th>
                                    <th className="py-2">Status</th>
                                  </tr>
                                </thead>
                                <tbody className="divide-y divide-[#E5E7EB]">
                                  {filteredTrials.map((trial) => (
                                    <tr key={trial.nct_id} className="align-top">
                                      <td className="py-3 pr-4 whitespace-nowrap">
                                        <a
                                          href={trial.url}
                                          target="_blank"
                                          rel="noopener noreferrer"
                                          className="inline-flex items-center gap-1 font-mono-id text-xs font-semibold text-[#0F766E] hover:underline"
                                        >
                                          {trial.nct_id}
                                          <IconExternal />
                                        </a>
                                      </td>
                                      <td className="py-3 pr-4">
                                        <div className="max-w-[65ch] font-medium text-[#111827]">
                                          {trial.title}
                                        </div>
                                        {(trial.sex || trial.min_age || trial.study_type) && (
                                          <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-[#374151]">
                                            {trial.study_type && (
                                              <span className="rounded bg-[#F3F4F6] px-1.5 py-0.5">
                                                {trial.study_type}
                                              </span>
                                            )}
                                            {trial.sex && (
                                              <span className="rounded bg-[#F3F4F6] px-1.5 py-0.5">
                                                Sex: {trial.sex}
                                              </span>
                                            )}
                                            {(trial.min_age || trial.max_age) && (
                                              <span className="rounded bg-[#F3F4F6] px-1.5 py-0.5">
                                                Ages: {trial.min_age ?? "Any"}–{trial.max_age ?? "Any"}
                                              </span>
                                            )}
                                          </div>
                                        )}
                                        {(() => {
                                          const { inclusion, exclusion } = splitEligibilityCriteria(
                                            trial.eligibility_excerpt,
                                          );
                                          if (!inclusion && !exclusion) return null;
                                          return (
                                            <div className="mt-1.5 max-w-[65ch] space-y-1 text-[13.5px] leading-[1.65] text-[#374151]">
                                              {inclusion && (
                                                <div>
                                                  <span className="font-semibold text-[#065F46]">
                                                    Inclusion Criteria:{" "}
                                                  </span>
                                                  <ExpandableText
                                                    text={inclusion}
                                                    previewChars={190}
                                                    preserveLineBreaks
                                                  />
                                                </div>
                                              )}
                                              {exclusion && (
                                                <div>
                                                  <span className="font-semibold text-[#92400E]">
                                                    Exclusion Criteria:{" "}
                                                  </span>
                                                  <ExpandableText
                                                    text={exclusion}
                                                    previewChars={190}
                                                    preserveLineBreaks
                                                  />
                                                </div>
                                              )}
                                            </div>
                                          );
                                        })()}
                                        {trial.locations.length > 0 && (
                                          <p className="mt-1 text-xs text-[#6B7280]">
                                            Sites: {trial.locations.join(" · ")}
                                          </p>
                                        )}
                                      </td>
                                      <td className="py-3 pr-4 whitespace-nowrap text-xs text-[#4B5563]">
                                        {trial.phases.length > 0 ? trial.phases.join(", ") : "N/A"}
                                      </td>
                                      <td className="py-3 whitespace-nowrap">
                                        <span className="rounded bg-[#F3F4F6] px-2 py-0.5 text-xs font-medium text-[#374151]">
                                          {trial.status}
                                        </span>
                                      </td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </>
                        )}
                      </div>
                      );
                    })()}

                    {evidenceTab === "pubmed" && (() => {
                      const highLevels = new Set([
                        "Meta-Analysis / Systematic Review",
                        "Randomized Controlled Trial",
                        "Clinical Trial",
                      ]);
                      const visibleArticles = pubmedHighEvidenceOnly
                        ? brief.pubmed_articles.filter((a) => highLevels.has(a.evidence_level ?? ""))
                        : brief.pubmed_articles;
                      return (
                      <div>
                        {brief.pubmed_articles.length === 0 ? (
                          <p className="text-sm text-[#4B5563]">
                            No PubMed articles matched this query.
                          </p>
                        ) : (
                          <>
                            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                              <span className="text-[#6B7280]">
                                Showing {visibleArticles.length} of {brief.pubmed_articles.length} citations
                              </span>
                              <button
                                type="button"
                                onClick={() => setPubmedHighEvidenceOnly((v) => !v)}
                                className={`rounded border px-2 py-0.5 font-medium ${
                                  pubmedHighEvidenceOnly
                                    ? "border-[#0F766E] bg-[#F0FDFA] text-[#0F766E]"
                                    : "border-[#E5E7EB] bg-[#FFFFFF] text-[#4B5563] hover:text-[#111827]"
                                }`}
                              >
                                {pubmedHighEvidenceOnly
                                  ? "Showing Reviews & Trials only"
                                  : "Filter: Reviews & Trials only"}
                              </button>
                            </div>
                            {visibleArticles.length === 0 ? (
                              <p className="text-xs text-[#4B5563]">
                                No systematic reviews or clinical trials matched in this set.
                              </p>
                            ) : (
                            <ul className="divide-y divide-[#E5E7EB]">
                              {visibleArticles.map((article) => (
                                <li key={article.pmid} className="py-3.5 first:pt-0 last:pb-0">
                                  <div className="flex flex-wrap items-center gap-2 text-xs">
                                    <a
                                      href={article.url}
                                      target="_blank"
                                      rel="noopener noreferrer"
                                      className="inline-flex items-center gap-1 rounded bg-[#F3F4F6] px-2 py-0.5 font-mono-id font-semibold text-[#0F766E] hover:underline"
                                    >
                                      PMID:{article.pmid}
                                      <IconExternal />
                                    </a>
                                    {article.is_retracted && (
                                      <span className="rounded border border-[#FECACA] bg-[#FEF2F2] px-2 py-0.5 font-semibold text-[#B91C1C]">
                                        RETRACTED
                                      </span>
                                    )}
                                    {article.evidence_level && (
                                      <span className="rounded border border-[#E5E7EB] bg-[#F8F9FA] px-2 py-0.5 font-medium text-[#374151]">
                                        {article.evidence_level}
                                      </span>
                                    )}
                                    <span className="font-medium text-[#4B5563]">
                                      {article.journal}
                                    </span>
                                    <span className="text-[#6B7280]">· {article.pub_date}</span>
                                  </div>
                                <h3 className="mt-1.5 max-w-[68ch] text-sm font-medium text-[#111827]">
                                  {article.title}
                                </h3>
                                <details className="mt-1.5 text-xs text-[#4B5563]">
                                  <summary className="cursor-pointer font-medium text-[#0F766E] hover:underline">
                                    Citation details{article.abstract ? " & abstract" : ""}
                                  </summary>
                                  <div className="mt-2 space-y-1.5 border-l-2 border-[#E5E7EB] pl-3">
                                    {article.authors.length > 0 && (
                                      <p>
                                        <span className="font-medium text-[#374151]">Authors:</span>{" "}
                                        {article.authors.join(", ")}
                                      </p>
                                    )}
                                    {article.pub_types.length > 0 && (
                                      <p>
                                        <span className="font-medium text-[#374151]">Type:</span>{" "}
                                        {article.pub_types.join(", ")}
                                      </p>
                                    )}
                                    {article.doi && (
                                      <p className="break-all font-mono-id">
                                        DOI:{" "}
                                        <a
                                          href={`https://doi.org/${article.doi}`}
                                          target="_blank"
                                          rel="noopener noreferrer"
                                          className="text-[#0F766E] hover:underline"
                                        >
                                          {article.doi}
                                        </a>
                                      </p>
                                    )}
                                    {article.abstract && (
                                      <p className="max-w-[68ch] text-[14px] leading-[1.7] text-[#1F2937]">
                                        <ExpandableText
                                          text={article.abstract}
                                          previewChars={320}
                                          preserveLineBreaks
                                        />
                                      </p>
                                    )}
                                  </div>
                                </details>
                                  </li>
                                ))}
                              </ul>
                            )}
                          </>
                        )}
                      </div>
                      );
                    })()}
                  </div>
                </section>

                {/* Appointment Preparation Questions */}
                <section className="rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5 sm:p-6">
                  <h2 className="text-sm font-bold text-[#111827]">
                    Questions to Discuss with Your Clinician or Pharmacist
                  </h2>
                  <ul className="mt-3 max-w-[68ch] list-disc space-y-2.5 pl-5 text-[15px] leading-[1.65] text-[#1F2937]">
                    {brief.clinician_questions.map((q) => (
                      <li key={q}>{q}</li>
                    ))}
                  </ul>
                </section>

                {/* Collapsible Technical Source Log (collapsed by default) */}
                <details className="rounded-lg border border-[#E5E7EB] bg-[#FFFFFF]">
                  <summary className="cursor-pointer px-4 py-3 text-xs font-medium text-[#4B5563] hover:text-[#111827]">
                    Technical Source Log ({brief.tool_trace.length} lookups)
                  </summary>
                  <div className="border-t border-[#E5E7EB] p-4">
                    <div className="overflow-x-auto">
                      <table className="w-full border-collapse text-left text-xs">
                        <thead>
                          <tr className="border-b border-[#E5E7EB] text-[#6B7280]">
                            <th className="py-1.5 pr-4 font-medium">Connector</th>
                            <th className="py-1.5 pr-4 font-medium">Source</th>
                            <th className="py-1.5 pr-4 font-medium">Latency</th>
                            <th className="py-1.5 pr-4 font-medium">Status</th>
                            <th className="py-1.5 font-medium">Detail</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#E5E7EB]">
                          {brief.tool_trace.map((t, idx) => (
                            <tr key={`${t.tool}-${idx}`}>
                              <td className="py-1.5 pr-4 font-mono-id text-[#111827]">{t.tool}</td>
                              <td className="py-1.5 pr-4 text-[#4B5563]">
                                {t.cache_hit ? "Stored" : "Live"}
                              </td>
                              <td className="py-1.5 pr-4 font-mono-id tabular-nums text-[#4B5563]">
                                {t.latency_ms} ms
                              </td>
                              <td className="py-1.5 pr-4 font-mono-id text-[#374151]">
                                {t.status}
                              </td>
                              <td className="max-w-xs truncate py-1.5 font-mono-id text-[#6B7280]">
                                {t.detail ?? t.endpoint}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </details>
              </div>
            )}
          </div>
        )}

        {view === "emergency" && <EmergencyGuideView />}

        {view === "verifier" && (
          <section
            aria-labelledby="verifier-heading"
            className="mx-auto max-w-[72ch] rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5 sm:p-6"
          >
            <h1 id="verifier-heading" className="text-base font-semibold text-[#111827]">
              Live Citation Auditor &amp; Grounding Checker
            </h1>
            <p className="mt-1 max-w-[70ch] text-sm leading-relaxed text-[#4B5563]">
              Verify AI-generated literature drafts or student manuscripts against live{" "}
              <strong className="font-medium text-[#111827]">PubMed</strong> ({" "}
              <code className="rounded bg-[#F3F4F6] px-1 py-0.5 text-xs">PMID</code>),{" "}
              <strong className="font-medium text-[#111827]">ClinicalTrials.gov v2</strong> ({" "}
              <code className="rounded bg-[#F3F4F6] px-1 py-0.5 text-xs">NCT</code>), and{" "}
              <strong className="font-medium text-[#111827]">Crossref</strong> ({" "}
              <code className="rounded bg-[#F3F4F6] px-1 py-0.5 text-xs">DOI</code> + retraction checks),
              or check session outputs against verified{" "}
              <code className="rounded bg-[#F3F4F6] px-1 py-0.5 text-xs">RxCUI</code> IDs.
            </p>

            <div className="mt-4 flex flex-wrap gap-2 border-b border-[#E5E7EB] pb-3">
              <button
                type="button"
                onClick={() => {
                  setAuditMode("live");
                  setError(null);
                }}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold ${
                  auditMode === "live"
                    ? "bg-[#0F766E] text-[#FFFFFF]"
                    : "border border-[#E5E7EB] bg-[#F8F9FA] text-[#4B5563] hover:text-[#111827]"
                }`}
              >
                Live Registry Audit (PubMed · ClinicalTrials · Crossref)
              </button>
              <button
                type="button"
                onClick={() => {
                  setAuditMode("session");
                  setError(null);
                }}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold ${
                  auditMode === "session"
                    ? "bg-[#0F766E] text-[#FFFFFF]"
                    : "border border-[#E5E7EB] bg-[#F8F9FA] text-[#4B5563] hover:text-[#111827]"
                }`}
              >
                Session Output Allowlist Check
              </button>
            </div>

            <form onSubmit={(e) => void handleVerifyDraft(e)} className="mt-4 space-y-4">
              {auditMode === "session" && (
                <div>
                  <label
                    htmlFor="registry-input"
                    className="mb-1 block text-xs font-medium text-[#374151]"
                  >
                    Verified Reference IDs (comma-separated)
                  </label>
                  <input
                    id="registry-input"
                    type="text"
                    value={registryInput}
                    onChange={(e) => setRegistryInput(e.target.value)}
                    placeholder="e.g., RxCUI:153010, NCT05761015, PMID:24672232"
                    className="w-full rounded-md border border-[#E5E7EB] bg-[#FFFFFF] px-3 py-2 font-mono-id text-xs text-[#111827] placeholder-[#9CA3AF] focus:border-[#0F766E] focus:outline-none focus:ring-1 focus:ring-[#0F766E]"
                  />
                </div>
              )}

              <div>
                <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
                  <label
                    htmlFor="draft-input"
                    className="block text-xs font-medium text-[#374151]"
                  >
                    {auditMode === "live"
                      ? "Manuscript, AI Draft, or BibTeX (.bib) Bibliography (up to 40 citations · checks retractions & Frankenstein author/topic mismatches)"
                      : "Summary Draft to Audit"}
                  </label>
                  {auditMode === "live" && (
                    <label className="cursor-pointer rounded border border-[#E5E7EB] bg-[#F8F9FA] px-2.5 py-1 text-xs font-medium text-[#0F766E] hover:bg-[#F0FDFA]">
                      Upload .bib / .txt
                      <input
                        type="file"
                        accept=".bib,.txt,.md"
                        onChange={(e) => void handleAuditFileUpload(e)}
                        className="sr-only"
                      />
                    </label>
                  )}
                </div>
                <textarea
                  id="draft-input"
                  rows={6}
                  value={draftText}
                  onChange={(e) => setDraftText(e.target.value)}
                  placeholder="Paste AI-generated text or BibTeX @article{...} with PMIDs, NCT IDs, or DOIs (10.xxxx/...) to audit live..."
                  className="w-full rounded-md border border-[#E5E7EB] bg-[#FFFFFF] p-3 text-sm leading-relaxed text-[#111827] placeholder-[#9CA3AF] focus:border-[#0F766E] focus:outline-none focus:ring-1 focus:ring-[#0F766E]"
                />
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="submit"
                  disabled={verifying}
                  className="rounded-md bg-[#0F766E] px-4 py-2 text-sm font-medium text-[#FFFFFF] hover:bg-[#0D645D] disabled:opacity-60"
                >
                  {verifying
                    ? auditMode === "live"
                      ? "Auditing live registries..."
                      : "Verifying..."
                    : auditMode === "live"
                      ? "Audit Citations Live"
                      : "Verify Draft"}
                </button>
                {auditMode === "live" ? (
                  <>
                    <button
                      type="button"
                      onClick={() => {
                        setDraftText(
                          "Once-weekly semaglutide weight trial (Wilding et al., 2021, 10.1056/NEJMoa2032183, NCT03548935) and GLP-1 emergency clinicians review (PMID:38241775). For educational purposes only; not medical advice.",
                        );
                        setAuditOut(null);
                      }}
                      className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] px-3 py-2 text-xs font-medium text-[#4B5563] hover:text-[#111827]"
                    >
                      Load valid PMID + DOI + NCT
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setDraftText(
                          "Semaglutide obesity weight reduction was claimed in NCT04375241 (actually an atrial fibrillation screening trial), and metformin lactic acidosis by Smith et al. (2015) using DOI 10.1056/NEJMoa2032183. For educational purposes only; not medical advice.",
                        );
                        setAuditOut(null);
                      }}
                      className="rounded-md border border-[#FDE68A] bg-[#FFFBEB] px-3 py-2 text-xs font-medium text-[#92400E] hover:bg-[#FEF3C7]"
                    >
                      Test Frankenstein mismatch catch
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setDraftText(
                          "Semaglutide was evaluated in PMID:38241775, alongside fabricated citations PMID:99999999, NCT00000000, and 10.9999/fake.hallucinated.2026.",
                        );
                        setAuditOut(null);
                      }}
                      className="rounded-md border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs font-medium text-[#B91C1C] hover:bg-[#FEE2E2]"
                    >
                      Test hallucinated IDs catch
                    </button>
                  </>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => {
                        setRegistryInput("PMID:38241775, RxCUI:1991307");
                        setDraftText(
                          "Semaglutide (RxCUI:1991307) was evaluated in PMID:38241775. For educational purposes only; not medical advice.",
                        );
                        setVerifyOut(null);
                      }}
                      className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] px-3 py-2 text-xs font-medium text-[#4B5563] hover:text-[#111827]"
                    >
                      Try passing example
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setRegistryInput("PMID:38241775, RxCUI:1991307");
                        setDraftText(
                          "Semaglutide (RxCUI:1991307) was evaluated in PMID:99999999. For educational purposes only; not medical advice.",
                        );
                        setVerifyOut(null);
                      }}
                      className="rounded-md border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs font-medium text-[#B91C1C] hover:bg-[#FEE2E2]"
                    >
                      Test fake-ID catch
                    </button>
                  </>
                )}
              </div>
            </form>

            {auditMode === "live" && auditOut && (
              <div
                role="status"
                aria-live="polite"
                className="mt-5 space-y-4"
                data-testid="live-citation-audit-results"
              >
                <div
                  className={`rounded-md border p-4 text-sm ${
                    auditOut.passed
                      ? "border-[#A7F3D0] bg-[#ECFDF5] text-[#065F46]"
                      : auditOut.retracted_count > 0 || auditOut.not_found_count > 0
                        ? "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]"
                        : "border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
                    <span>
                      {auditOut.total_found === 0
                        ? "No PMID, NCT, or DOI identifiers detected in text"
                        : auditOut.passed
                          ? `VERIFIED — ${auditOut.verified_count}/${auditOut.total_found} citations aligned & verified`
                          : `FLAGGED — ${auditOut.not_found_count} not found · ${auditOut.retracted_count} retracted · ${auditOut.mismatch_count ?? 0} mismatch suspected · ${auditOut.entries.filter((e) => e.status === "ERROR").length} could not be checked · ${auditOut.verified_count} verified`}
                    </span>
                    <span className="text-xs font-medium">
                      Disclaimer present: {auditOut.has_disclaimer ? "Yes" : "No"}
                    </span>
                  </div>
                </div>

                {auditOut.entries.length > 0 && (
                  <div className="overflow-x-auto rounded-md border border-[#E5E7EB]">
                    <table className="w-full border-collapse text-left text-xs">
                      <thead>
                        <tr className="border-b border-[#E5E7EB] bg-[#F8F9FA] text-[#6B7280]">
                          <th className="py-2 px-3 font-semibold uppercase">Identifier</th>
                          <th className="py-2 px-3 font-semibold uppercase">Status</th>
                          <th className="py-2 px-3 font-semibold uppercase">Source</th>
                          <th className="py-2 px-3 font-semibold uppercase">Resolved Record &amp; Attribution</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#E5E7EB] bg-[#FFFFFF]">
                        {auditOut.entries.map((entry) => {
                          const badge =
                            entry.status === "VERIFIED"
                              ? "border-[#A7F3D0] bg-[#ECFDF5] text-[#065F46]"
                              : entry.status === "MISMATCH_SUSPECTED"
                                ? "border-[#FDBA74] bg-[#FFF7ED] text-[#C2410C]"
                                : entry.status === "ERROR"
                                  ? "border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]"
                                  : "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]";
                          const sourceLabel =
                            entry.kind === "PMID"
                              ? "PubMed"
                              : entry.kind === "NCT"
                                ? "ClinicalTrials.gov"
                                : "Crossref";
                          return (
                            <tr key={`${entry.kind}-${entry.id}`} className="align-top">
                              <td className="py-2.5 px-3 font-mono-id font-semibold text-[#111827] whitespace-nowrap">
                                {entry.url ? (
                                  <a
                                    href={entry.url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="text-[#0F766E] hover:underline"
                                  >
                                    {entry.id}
                                  </a>
                                ) : (
                                  entry.id
                                )}
                              </td>
                              <td className="py-2.5 px-3 whitespace-nowrap">
                                <span
                                  className={`inline-block rounded border px-1.5 py-0.5 font-semibold ${badge}`}
                                >
                                  {entry.status === "MISMATCH_SUSPECTED" ? "MISMATCH" : entry.status}
                                </span>
                              </td>
                              <td className="py-2.5 px-3 text-[#4B5563] whitespace-nowrap">
                                <div>{sourceLabel}</div>
                                {typeof entry.citation_count === "number" && (
                                  <div className="text-[10.5px] text-[#6B7280]">
                                    Cited by {entry.citation_count.toLocaleString()}
                                  </div>
                                )}
                              </td>
                              <td className="py-2.5 px-3 text-[#1F2937]">
                                {entry.title && <div className="font-medium">{entry.title}</div>}
                                {(entry.detail || (entry.authors?.length ?? 0) > 0) && (
                                  <div className="mt-0.5 text-[11px] text-[#6B7280]">
                                    {entry.authors && entry.authors.length > 0
                                      ? `${entry.authors.join(", ")} · `
                                      : ""}
                                    {entry.detail}
                                  </div>
                                )}
                                {entry.mismatch_reason && (
                                  <div className="mt-1 rounded border border-[#FDBA74] bg-[#FFF7ED] px-2 py-1 text-[11px] font-medium text-[#C2410C]">
                                    Frankenstein mismatch: {entry.mismatch_reason}
                                  </div>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}

            {auditMode === "session" && verifyOut && (
              <div
                role="status"
                aria-live="polite"
                className={`mt-4 rounded-md border p-4 text-sm ${
                  verifyOut.passed
                    ? "border-[#A7F3D0] bg-[#ECFDF5] text-[#065F46]"
                    : "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]"
                }`}
              >
                <div className="font-semibold">
                  {verifyOut.passed
                    ? "PASSED — All citations verified"
                    : "BLOCKED — Unverified citation or missing disclaimer"}
                </div>
                <div className="mt-1.5 space-y-1 text-xs">
                  <p>
                    Verified IDs:{" "}
                    <span className="font-mono-id">
                      {verifyOut.verified_ids.join(", ") || "None"}
                    </span>
                  </p>
                  <p>
                    Unverified IDs:{" "}
                    <span className="font-mono-id">
                      {verifyOut.unverified_ids.join(", ") || "None"}
                    </span>
                  </p>
                  <p>Disclaimer present: {verifyOut.has_disclaimer ? "Yes" : "No"}</p>
                  {verifyOut.issues.map((issue) => (
                    <p key={issue} className="font-medium">
                      • {issue}
                    </p>
                  ))}
                </div>
              </div>
            )}
          </section>
        )}

        {view === "guide" && (
          <GuideView evals={evals} onGoToLookup={() => navigateTo("workbench")} />
        )}

        {(view === "disclaimer" || view === "privacy" || view === "terms") && (
          <LegalViews page={view} />
        )}
      </main>

      {/* Substantial 4-Column Clinical Footer with Legal & Policies */}
      <footer className="border-t border-[#E5E7EB] bg-[#FFFFFF]">
        <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6 lg:px-8">
          <div className="grid gap-8 sm:grid-cols-2 lg:grid-cols-12">
            <div className="space-y-2.5 lg:col-span-4">
              <img
                src="/medisense-logo.png"
                alt="MediSense"
                className="h-11 w-auto object-contain"
              />
              <p className="max-w-[42ch] text-xs leading-relaxed text-[#4B5563]">
                Evidence-grounded medication safety checks, recruiting clinical trials, and
                peer-reviewed citations—built for clear appointment preparation without storing your
                personal queries on our servers.
              </p>
            </div>

            <div className="lg:col-span-2">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-[#111827]">
                Pages
              </h2>
              <ul className="mt-2.5 space-y-1.5 text-xs text-[#4B5563]">
                {PRIMARY_NAV.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => navigateTo(item.id)}
                      className="hover:text-[#0F766E] hover:underline"
                    >
                      {item.label}
                    </button>
                  </li>
                ))}
              </ul>
            </div>

            <div className="lg:col-span-3">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-[#111827]">
                Official Reference Sources
              </h2>
              <ul className="mt-2.5 space-y-1.5 text-xs text-[#4B5563]">
                <li>
                  <a
                    href="https://lhncbc.nlm.nih.gov/RxNav/APIs/RxNormAPIs.html"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="hover:text-[#0F766E] hover:underline"
                  >
                    NLM RxNorm Drug Nomenclature
                  </a>
                </li>
                <li>
                  <a
                    href="https://open.fda.gov/apis/drug/"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="hover:text-[#0F766E] hover:underline"
                  >
                    OpenFDA Drug Labels &amp; FAERS
                  </a>
                </li>
                <li>
                  <a
                    href="https://clinicaltrials.gov/"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="hover:text-[#0F766E] hover:underline"
                  >
                    ClinicalTrials.gov Registry
                  </a>
                </li>
                <li>
                  <a
                    href="https://pubmed.ncbi.nlm.nih.gov/"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="hover:text-[#0F766E] hover:underline"
                  >
                    NCBI PubMed Literature
                  </a>
                </li>
              </ul>
            </div>

            <div className="lg:col-span-3">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-[#111827]">
                Legal &amp; Policies
              </h2>
              <ul className="mt-2.5 space-y-1.5 text-xs text-[#4B5563]">
                <li>
                  <button
                    type="button"
                    onClick={() => navigateTo("disclaimer")}
                    className="hover:text-[#0F766E] hover:underline"
                  >
                    Medical &amp; Data Disclaimer
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => navigateTo("privacy")}
                    className="hover:text-[#0F766E] hover:underline"
                  >
                    Privacy Policy
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => navigateTo("terms")}
                    className="hover:text-[#0F766E] hover:underline"
                  >
                    Terms of Use
                  </button>
                </li>
              </ul>
            </div>
          </div>

          <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-[#E5E7EB] pt-4 text-xs text-[#6B7280]">
            <p className="max-w-[68ch]">
              Educational and appointment-preparation use only. Not medical advice, diagnosis, or
              treatment. Always consult a qualified healthcare professional or pharmacist.
            </p>
            <p className="font-medium text-[#4B5563]">
              Emergency? Contact your local emergency number (e.g., 112 / 911 / 999) or crisis
              helpline.
            </p>
          </div>
        </div>
      </footer>
      {printableBrief && <PrintableBrief brief={printableBrief} />}
    </div>
  );
}

export default App;
