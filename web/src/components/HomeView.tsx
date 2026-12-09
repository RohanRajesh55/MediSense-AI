interface HomeViewProps {
  onStartLookup: (preset?: "ozempic" | "advil" | "emergency") => void;
  onNavigate: (view: "workbench" | "emergency" | "verifier" | "guide") => void;
}

const DATA_SOURCES = [
  {
    name: "NLM RxNorm",
    role: "Medication Normalization",
    detail:
      "Maps brand names and common misspellings (e.g., Advil or Ozempic) to standardized active ingredients and RxCUI codes.",
  },
  {
    name: "OpenFDA Labels & FAERS",
    role: "Boxed Warnings & Adverse Events",
    detail:
      "Retrieves official Structured Product Labeling precautions alongside voluntary post-market adverse reaction reports.",
  },
  {
    name: "ClinicalTrials.gov v2",
    role: "Recruiting Studies",
    detail:
      "Searches active clinical trials by condition and normalized drug intervention, including phase and site locations.",
  },
  {
    name: "NCBI PubMed",
    role: "Peer-Reviewed Research",
    detail:
      "Pulls verified journal articles, publication dates, and DOI links straight from the National Library of Medicine.",
  },
];

const FAQS = [
  {
    q: "Does MediSense use AI to guess diagnoses or invent answers?",
    a: "No. This web workbench does not run a generative text model. Every safety warning, adverse-event chart, trial record, and study citation comes directly from deterministic rules and official FDA/NIH APIs.",
  },
  {
    q: "Are my symptoms or medications stored on a server?",
    a: "No. User-entered symptoms, medications, and clinical notes are never persisted in any server database. Only public FDA and NIH reference responses are cached transiently for speed, while optional recent searches stay strictly in your own browser.",
  },
  {
    q: "Why do FAERS report counts look high for common medications?",
    a: "FAERS collects voluntary post-market reports from patients, clinicians, and manufacturers. Widely prescribed medications naturally accumulate higher report counts. These numbers show reporting frequency and association signals—not incidence rates or proven causation.",
  },
  {
    q: "How should I use these results before a medical appointment?",
    a: "Review any red-flag guidance first, note symptom overlaps or boxed warnings, and bring the generated clinician questions and verified PMID/NCT links to your doctor or pharmacist. Never stop or alter a prescribed medication without consulting them.",
  },
];

export function HomeView({ onStartLookup, onNavigate }: HomeViewProps) {
  return (
    <div className="space-y-8">
      {/* Calm Clinical Hero */}
      <section className="rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5 sm:p-8">
        <div className="grid items-center gap-7 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-7">
            <div className="inline-flex items-center rounded-md border border-[#E5E7EB] bg-[#F8F9FA] px-2.5 py-1 text-xs font-medium text-[#0F766E]">
              Two Focused Tools · Live Official FDA, NIH &amp; Crossref Data
            </div>

            <h1 className="text-2xl font-semibold tracking-tight text-[#111827] sm:text-3xl">
              Compare medication safety &amp; recalls—or audit biomedical citations live.
            </h1>

            <p className="max-w-[65ch] text-sm leading-relaxed text-[#4B5563] sm:text-[15px]">
              Choose plain-English safety checks (side-by-side DDI severity, FDA recalls,
              shortages, and visit questions) or switch to Research Mode for PRR/ROR signals,
              CPIC pharmacogenomics, PubMed abstracts, and live `.bib`/draft reference auditing.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button
                type="button"
                onClick={() => onStartLookup()}
                className="rounded-md bg-[#0F766E] px-4 py-2.5 text-sm font-medium text-[#FFFFFF] transition-colors hover:bg-[#0D645D]"
              >
                Medication Safety Lookup
              </button>
              <button
                type="button"
                onClick={() => onNavigate("verifier")}
                className="rounded-md border border-[#0F766E] bg-[#F0FDFA] px-4 py-2.5 text-sm font-medium text-[#0F766E] transition-colors hover:bg-[#CCFBF1]"
              >
                Audit Citations / .bib Live
              </button>
              <button
                type="button"
                onClick={() => onNavigate("emergency")}
                className="rounded-md border border-[#E5E7EB] bg-[#FFFFFF] px-4 py-2.5 text-sm font-medium text-[#374151] transition-colors hover:bg-[#F3F4F6]"
              >
                Emergency Guide
              </button>
            </div>
          </div>

          {/* Responsive HTML 3-Step Verification Card (zero text clipping at any viewport) */}
          <div className="rounded-lg border border-[#E5E7EB] bg-[#F8F9FA] p-4 sm:p-5 lg:col-span-5">
            <div className="mb-3.5 flex items-center gap-2.5 border-b border-[#E5E7EB] pb-3">
              <img
                src="/logo-mark.png"
                alt="MediSense emblem"
                className="h-7 w-7 shrink-0 object-contain"
              />
              <div>
                <div className="text-xs font-semibold uppercase tracking-wide text-[#111827]">
                  How MediSense Verifies Data
                </div>
                <div className="text-xs text-[#6B7280]">Official sources, zero guesswork</div>
              </div>
            </div>

            <ol className="space-y-2.5">
              <li className="flex items-start gap-3 rounded-md border border-[#E5E7EB] bg-[#FFFFFF] p-3">
                <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[#FECACA] bg-[#FEF2F2] text-xs font-bold text-[#B91C1C]">
                  1
                </span>
                <div>
                  <div className="text-xs font-semibold text-[#111827]">
                    Deterministic Red-Flag Screen
                  </div>
                  <p className="mt-0.5 text-xs leading-snug text-[#4B5563]">
                    Checks urgent symptom combinations with clause-level negation awareness.
                  </p>
                </div>
              </li>

              <li className="flex items-start gap-3 rounded-md border border-[#E5E7EB] bg-[#FFFFFF] p-3">
                <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[#99F6E4] bg-[#F0FDFA] text-xs font-bold text-[#0F766E]">
                  2
                </span>
                <div>
                  <div className="text-xs font-semibold text-[#111827]">
                    Live Official FDA &amp; NIH Records
                  </div>
                  <p className="mt-0.5 text-xs leading-snug text-[#4B5563]">
                    Normalizes drugs via RxNorm and pulls OpenFDA, Trials &amp; PubMed data.
                  </p>
                </div>
              </li>

              <li className="flex items-start gap-3 rounded-md border border-[#E5E7EB] bg-[#FFFFFF] p-3">
                <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[#D1D5DB] bg-[#F3F4F6] text-xs font-bold text-[#374151]">
                  3
                </span>
                <div>
                  <div className="text-xs font-semibold text-[#111827]">
                    Citation Audit &amp; Visit Prep
                  </div>
                  <p className="mt-0.5 text-xs leading-snug text-[#4B5563]">
                    Generates verified PMID/NCT links and structured questions for your doctor.
                  </p>
                </div>
              </li>
            </ol>
          </div>
        </div>
      </section>

      {/* 3 Practical Use Cases (One-Click Entry) */}
      <section aria-labelledby="use-cases-heading" className="space-y-3">
        <div>
          <h2 id="use-cases-heading" className="text-base font-semibold text-[#111827]">
            Try a Real Clinical Lookup
          </h2>
          <p className="text-xs text-[#4B5563]">
            Select any scenario below to open the workbench and inspect live official records.
          </p>
        </div>

        <div className="grid gap-4 md:grid-cols-3">
          <div className="flex flex-col justify-between rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5">
            <div>
              <span className="inline-block rounded bg-[#F0FDFA] px-2 py-0.5 text-xs font-medium text-[#0F766E]">
                Medication Side Effects
              </span>
              <h3 className="mt-2.5 text-sm font-semibold text-[#111827]">
                Ozempic + Nausea &amp; Fatigue
              </h3>
              <p className="mt-1.5 text-xs leading-relaxed text-[#4B5563]">
                Normalizes Ozempic to semaglutide, summarizes FDA boxed warnings, checks symptom
                overlap, and graphs top reported reactions.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onStartLookup("ozempic")}
              className="mt-4 self-start text-xs font-semibold text-[#0F766E] hover:underline"
            >
              Run Ozempic example →
            </button>
          </div>

          <div className="flex flex-col justify-between rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5">
            <div>
              <span className="inline-block rounded bg-[#F3F4F6] px-2 py-0.5 text-xs font-medium text-[#374151]">
                Drug Safety &amp; Trials
              </span>
              <h3 className="mt-2.5 text-sm font-semibold text-[#111827]">
                Advil + Stomach Pain
              </h3>
              <p className="mt-1.5 text-xs leading-relaxed text-[#4B5563]">
                Maps Advil to ibuprofen, flags GI bleeding label precautions, and lists recruiting
                osteoarthritis studies and PubMed articles.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onStartLookup("advil")}
              className="mt-4 self-start text-xs font-semibold text-[#0F766E] hover:underline"
            >
              Run Advil example →
            </button>
          </div>

          <div className="flex flex-col justify-between rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5">
            <div>
              <span className="inline-block rounded bg-[#FEF2F2] px-2 py-0.5 text-xs font-medium text-[#B91C1C]">
                Urgent Triage Screen
              </span>
              <h3 className="mt-2.5 text-sm font-semibold text-[#111827]">
                Lamotrigine + Blistering Rash
              </h3>
              <p className="mt-1.5 text-xs leading-relaxed text-[#4B5563]">
                Demonstrates deterministic SJS/TEN red-flag detection paired with FDA boxed
                warnings for serious drug rashes.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onStartLookup("emergency")}
              className="mt-4 self-start text-xs font-semibold text-[#B91C1C] hover:underline"
            >
              Run Red-Flag example →
            </button>
          </div>
        </div>

        {/* Dedicated Researcher / Student Entry Banner */}
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-[#99F6E4] bg-[#F0FDFA] p-4 sm:p-5">
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-[#0F766E]">
              For Medical Students, Researchers &amp; Reviewers
            </div>
            <p className="mt-1 max-w-[68ch] text-xs leading-relaxed text-[#1F2937]">
              Audit AI drafts or <code className="rounded bg-[#FFFFFF] px-1 py-0.5">.bib</code>{" "}
              reference lists (up to 40 citations) against live PubMed, ClinicalTrials.gov,
              Crossref, and OpenAlex—catching missing IDs, retractions, and wrong-paper
              (&ldquo;Frankenstein&rdquo;) mismatches.
            </p>
          </div>
          <button
            type="button"
            onClick={() => onNavigate("verifier")}
            className="shrink-0 rounded-md bg-[#0F766E] px-3.5 py-2 text-xs font-semibold text-[#FFFFFF] hover:bg-[#0D645D]"
          >
            Open Live Citation Auditor →
          </button>
        </div>
      </section>

      {/* Official Sources Explained */}
      <section className="rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5 sm:p-6">
        <h2 className="text-base font-semibold text-[#111827]">
          Official Data Sources Behind Every Lookup
        </h2>
        <p className="mt-1 max-w-[68ch] text-xs text-[#4B5563]">
          Understanding where each piece of evidence comes from helps you review it clearly with a
          healthcare professional.
        </p>

        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {DATA_SOURCES.map((src) => (
            <div key={src.name} className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-4">
              <div className="text-xs font-semibold text-[#0F766E]">{src.name}</div>
              <div className="mt-0.5 text-xs font-semibold text-[#111827]">{src.role}</div>
              <p className="mt-1.5 text-xs leading-relaxed text-[#4B5563]">{src.detail}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Frequently Asked Questions */}
      <section className="rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5 sm:p-6">
        <h2 className="text-base font-semibold text-[#111827]">Frequently Asked Questions</h2>
        <div className="mt-3 divide-y divide-[#E5E7EB]">
          {FAQS.map((item) => (
            <details key={item.q} className="py-3 first:pt-1 last:pb-0">
              <summary className="cursor-pointer text-sm font-medium text-[#111827] hover:text-[#0F766E]">
                {item.q}
              </summary>
              <p className="mt-2 max-w-[68ch] text-xs leading-relaxed text-[#4B5563]">{item.a}</p>
            </details>
          ))}
        </div>
      </section>
    </div>
  );
}
