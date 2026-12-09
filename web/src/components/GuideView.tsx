import type { EvalSummary } from "../types";

interface GuideViewProps {
  evals: EvalSummary | null;
  onGoToLookup: () => void;
}

export function GuideView({ evals, onGoToLookup }: GuideViewProps) {
  return (
    <div className="space-y-6">
      {/* Section 1: Plain-English User Guide */}
      <section className="rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#E5E7EB] pb-4">
          <div>
            <h1 className="text-base font-semibold text-[#111827]">
              How to Use MediSense
            </h1>
            <p className="mt-1 max-w-[68ch] text-sm text-[#4B5563]">
              A quick walkthrough for patients, students, clinicians, and developers—plus
              non-intrusive integration snippets if you want to embed MediSense in your own agent or
              app.
            </p>
          </div>
          <button
            type="button"
            onClick={onGoToLookup}
            className="rounded-md bg-[#0F766E] px-3.5 py-2 text-xs font-medium text-[#FFFFFF] hover:bg-[#0D645D]"
          >
            Open Evidence Lookup
          </button>
        </div>

        <div className="mt-5 grid gap-5 md:grid-cols-2">
          <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-4">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-[#0F766E]">
              1. Checking Medication Side Effects
            </h2>
            <p className="mt-1.5 text-xs leading-relaxed text-[#4B5563]">
              Type a brand or generic medication (for example <span className="font-medium text-[#111827]">Ozempic</span> or{" "}
              <span className="font-medium text-[#111827]">Advil</span>) and add symptoms you are
              experiencing. MediSense resolves brand names to active ingredients, highlights any FDA
              boxed warnings, matches your symptoms against label warnings, and graphs post-market
              reaction reports.
            </p>
          </div>

          <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-4">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-[#0F766E]">
              2. Finding Trials &amp; Published Studies
            </h2>
            <p className="mt-1.5 text-xs leading-relaxed text-[#4B5563]">
              Add a condition (for example <span className="font-medium text-[#111827]">type 2 diabetes</span> or{" "}
              <span className="font-medium text-[#111827]">asthma</span>) to pull recruiting studies
              from ClinicalTrials.gov alongside peer-reviewed PubMed citations and DOIs.
            </p>
          </div>

          <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-4">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-[#0F766E]">
              3. Understanding Red-Flag Alerts
            </h2>
            <p className="mt-1.5 text-xs leading-relaxed text-[#4B5563]">
              High-risk symptom patterns (such as chest tightness, facial droop, or blistering drug
              rashes) always trigger a clear banner at the top before other data. Negated statements
              like <span className="italic">&ldquo;no chest pain&rdquo;</span> are ignored to prevent
              false alarms.
            </p>
          </div>

          <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-4">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-[#0F766E]">
              4. Auditing AI Summaries (Citation Checker)
            </h2>
            <p className="mt-1.5 text-xs leading-relaxed text-[#4B5563]">
              AI assistants sometimes invent plausible-looking PubMed or trial IDs. Paste any
              summary into <span className="font-medium text-[#111827]">Citation Checker</span> to
              verify every <code className="rounded bg-[#E5E7EB] px-1">PMID</code>,{" "}
              <code className="rounded bg-[#E5E7EB] px-1">NCT</code>, and{" "}
              <code className="rounded bg-[#E5E7EB] px-1">RxCUI</code> against verified outputs.
            </p>
          </div>
        </div>
      </section>

      {/* Section 2: Developer Integration Guide (Tucked cleanly on Guide page) */}
      <section className="rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5 sm:p-6">
        <h2 className="text-base font-semibold text-[#111827]">
          Developer Integration Guide
        </h2>
        <p className="mt-1 max-w-[68ch] text-xs leading-relaxed text-[#4B5563]">
          Integrate MediSense into AI coding agents, custom apps, or backend workflows without
          modifying the web interface.
        </p>

        <div className="mt-4 space-y-4">
          <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[#374151]">
              A. Connect via MCP (Claude Code, Cursor, Codex)
            </h3>
            <p className="mt-1 text-xs text-[#4B5563]">
              Install the Python package (<code className="rounded bg-[#E5E7EB] px-1">pip install -e .</code>)
              and register <code className="rounded bg-[#E5E7EB] px-1">medisense-mcp</code> in your
              MCP configuration:
            </p>
            <pre className="mt-2 overflow-x-auto rounded border border-[#E5E7EB] bg-[#FFFFFF] p-3 font-mono-id text-xs text-[#111827]">
{`{
  "mcpServers": {
    "medisense": {
      "command": "medisense-mcp"
    }
  }
}`}
            </pre>
          </div>

          <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[#374151]">
              B. Call the JSON REST API
            </h3>
            <p className="mt-1 text-xs text-[#4B5563]">
              Send structured POST requests to{" "}
              <code className="rounded bg-[#E5E7EB] px-1">/api/v1/evidence-brief</code>,{" "}
              <code className="rounded bg-[#E5E7EB] px-1">/api/v1/red-flags</code>, or{" "}
              <code className="rounded bg-[#E5E7EB] px-1">/api/v1/verify-citations</code>:
            </p>
            <pre className="mt-2 overflow-x-auto rounded border border-[#E5E7EB] bg-[#FFFFFF] p-3 font-mono-id text-xs text-[#111827]">
{`curl -X POST http://127.0.0.1:8000/api/v1/evidence-brief \\
  -H "Content-Type: application/json" \\
  -d '{"medications":["Ozempic"],"condition":"type 2 diabetes","symptoms":["nausea"]}'`}
            </pre>
          </div>

          <div className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[#374151]">
              C. Standalone Zero-Dependency Skill CLI
            </h3>
            <p className="mt-1 text-xs text-[#4B5563]">
              Run the portable Python 3.10+ standard-library script inside any sandbox with zero
              third-party dependencies:
            </p>
            <pre className="mt-2 overflow-x-auto rounded border border-[#E5E7EB] bg-[#FFFFFF] p-3 font-mono-id text-xs text-[#111827]">
{`python3 skills/medisense-evidence-brief/scripts/medisense_lite.py brief \\
  --medications "Advil" --symptoms "stomach pain" --condition "osteoarthritis"`}
            </pre>
          </div>
        </div>
      </section>

      {/* Section 3: How Data & Safety Verification Work (Collapsible Engineering Benchmarks) */}
      <section className="rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5 sm:p-6">
        <h2 className="text-base font-semibold text-[#111827]">
          Data Integrity &amp; Engineering Verification
        </h2>
        <p className="mt-1 max-w-[68ch] text-xs leading-relaxed text-[#4B5563]">
          The web app does not use a generative language model to invent prose—every drug warning,
          FAERS chart, trial, and PubMed link comes directly from official NLM and FDA APIs.
        </p>

        <details className="mt-4 rounded-md border border-[#E5E7EB] bg-[#F8F9FA]">
          <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-[#374151] hover:text-[#0F766E]">
            View Automated Engineering Safety &amp; Regression Suite
            {evals?.summary
              ? ` (${evals.summary.passed_cases}/${evals.summary.total_cases} checks passing)`
              : ""}
          </summary>
          <div className="border-t border-[#E5E7EB] bg-[#FFFFFF] p-4">
            <p className="mb-3 max-w-[68ch] text-xs text-[#4B5563]">
              These automated offline tests exist for engineers and contributors to verify that code
              edits do not break emergency red-flag rules, negation detection, drug mapping, or
              fake-ID blocking. They are software regression checks, not a clinical diagnostic trial.
            </p>
            {evals?.summary ? (
              <div className="space-y-4">
                <div className="grid gap-2.5 sm:grid-cols-2">
                  {[
                    { label: "Overall Suite Pass", pct: evals.summary.pass_rate_pct },
                    { label: "Emergency Red-Flag Recall", pct: evals.summary.red_flag_recall_pct },
                    {
                      label: "Negation Specificity",
                      pct: Math.max(0, 100 - evals.summary.false_positive_rate_pct),
                    },
                    { label: "Citation ID Blocker", pct: evals.summary.hallucinated_id_catch_pct },
                  ].map((m) => (
                    <div key={m.label} className="rounded border border-[#E5E7EB] bg-[#F8F9FA] p-2.5">
                      <div className="flex items-baseline justify-between text-xs">
                        <span className="font-medium text-[#374151]">{m.label}</span>
                        <span className="font-mono-id font-semibold text-[#0F766E]">{m.pct}%</span>
                      </div>
                      <svg
                        viewBox="0 0 200 6"
                        preserveAspectRatio="none"
                        className="mt-1.5 block h-1.5 w-full overflow-hidden rounded-full bg-[#E5E7EB]"
                        aria-hidden="true"
                      >
                        <rect
                          x="0"
                          y="0"
                          width={Math.max(4, Math.round((m.pct / 100) * 200))}
                          height="6"
                          rx="3"
                          fill="#0F766E"
                        />
                      </svg>
                    </div>
                  ))}
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-[#E5E7EB] font-semibold uppercase tracking-wide text-[#6B7280]">
                      <th className="py-2 pr-4">Regression Check</th>
                      <th className="py-2 pr-4">Result</th>
                      <th className="py-2">Purpose</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E5E7EB]">
                    <tr>
                      <td className="py-2.5 pr-4 font-medium text-[#111827]">Overall Suite</td>
                      <td className="py-2.5 pr-4 font-mono-id font-semibold text-[#0F766E]">
                        {evals.summary.passed_cases}/{evals.summary.total_cases} (
                        {evals.summary.pass_rate_pct}%)
                      </td>
                      <td className="py-2.5 text-[#4B5563]">
                        Deterministic safety &amp; API contract coverage
                      </td>
                    </tr>
                    <tr>
                      <td className="py-2.5 pr-4 font-medium text-[#111827]">
                        Emergency Red-Flag Recall
                      </td>
                      <td className="py-2.5 pr-4 font-mono-id font-semibold text-[#0F766E]">
                        {evals.summary.red_flag_recall_pct}%
                      </td>
                      <td className="py-2.5 text-[#4B5563]">
                        Catches ACS, stroke, SJS/TEN, airway, sepsis, GI bleed &amp; crisis
                      </td>
                    </tr>
                    <tr>
                      <td className="py-2.5 pr-4 font-medium text-[#111827]">
                        Negation &amp; Family History Controls
                      </td>
                      <td className="py-2.5 pr-4 font-mono-id font-semibold text-[#0F766E]">
                        {evals.summary.false_positive_rate_pct}% false positives
                      </td>
                      <td className="py-2.5 text-[#4B5563]">
                        Suppresses negated phrases &amp; relative history mentions
                      </td>
                    </tr>
                    <tr>
                      <td className="py-2.5 pr-4 font-medium text-[#111827]">
                        Drug Normalization (Mocked)
                      </td>
                      <td className="py-2.5 pr-4 font-mono-id font-semibold text-[#0F766E]">
                        {evals.summary.drug_safety_accuracy_pct}%
                      </td>
                      <td className="py-2.5 text-[#4B5563]">
                        Brand-to-generic resolution &amp; boxed-warning parsing
                      </td>
                    </tr>
                    <tr>
                      <td className="py-2.5 pr-4 font-medium text-[#111827]">
                        Fake Citation Blocker
                      </td>
                      <td className="py-2.5 pr-4 font-mono-id font-semibold text-[#0F766E]">
                        {evals.summary.hallucinated_id_catch_pct}% blocked
                      </td>
                      <td className="py-2.5 text-[#4B5563]">
                        Blocks unverified PMID/NCT/RxCUI IDs &amp; missing disclaimers
                      </td>
                    </tr>
                  </tbody>
                </table>
                </div>
              </div>
            ) : (
              <p className="text-xs text-[#4B5563]">Scorecard unavailable.</p>
            )}
          </div>
        </details>
      </section>
    </div>
  );
}
