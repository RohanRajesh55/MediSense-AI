import { useState } from "react";
import type { RedFlagResult } from "../types";

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

const RED_FLAG_GUIDE = [
  {
    code: "RF-ACS-01",
    group: "Chest & Heart",
    examples: "Chest pain, chest pressure, chest tightness, pain radiating to left arm or jaw",
    level: "EMERGENCY",
    action:
      "Call your local emergency number (e.g., 112 / 911 / 999) immediately; do not drive yourself.",
  },
  {
    code: "RF-AIRWAY-02",
    group: "Breathing & Anaphylaxis",
    examples: "Throat or tongue swelling, facial swelling, stridor, severe difficulty breathing",
    level: "EMERGENCY",
    action: "Seek immediate emergency care; follow prescribed epinephrine plan if applicable.",
  },
  {
    code: "RF-NEURO-03",
    group: "Brain & Stroke (FAST)",
    examples:
      "Facial droop, slurred speech, one-sided weakness, sudden confusion, seizure, thunderclap headache",
    level: "EMERGENCY",
    action: "Call local emergency services immediately and record the exact time symptoms started.",
  },
  {
    code: "RF-SCAR-04",
    group: "Severe Drug Skin Reaction",
    examples:
      "Blistering or peeling skin, painful rash with fever or mouth sores after starting a drug",
    level: "EMERGENCY",
    action: "Go to the nearest emergency department immediately and bring all recent medications.",
  },
  {
    code: "RF-SEPSIS-05 / 06",
    group: "Severe Infection / Sepsis",
    examples: "High fever with stiff neck, non-blanching purple spots, confusion, or rigors",
    level: "EMERGENCY",
    action: "Seek immediate emergency department evaluation.",
  },
  {
    code: "RF-BLEED-07",
    group: "Acute Bleeding",
    examples: "Vomiting blood, coughing up blood, black or dark tarry stools, uncontrolled bleeding",
    level: "EMERGENCY",
    action: "Seek immediate emergency stabilization.",
  },
  {
    code: "RF-CRISIS-08",
    group: "Mental Health Crisis",
    examples: "Suicidal thoughts or self-harm ideation",
    level: "EMERGENCY",
    action:
      "Contact your local emergency number (e.g., 112 / 911 / 999) or local crisis helpline immediately (e.g., 988 in US/Canada).",
  },
  {
    code: "RF-SEROTONIN-11",
    group: "Serotonin Syndrome",
    examples:
      "Clonus, muscle jerking, overactive reflexes, or rigidity while taking SSRIs/SNRIs, tramadol, triptans, linezolid, or other serotonergic medicines",
    level: "EMERGENCY",
    action: "Seek immediate emergency care and bring a list of all medicines and supplements.",
  },
  {
    code: "RF-ANTICOAG-12",
    group: "Bleeding on Blood Thinners",
    examples:
      "Nosebleed that won't stop, black or dark stools, blood in urine, or any head injury while on warfarin, apixaban, rivaroxaban, or similar",
    level: "EMERGENCY",
    action: "Seek immediate emergency care and tell staff which blood thinner you take.",
  },
  {
    code: "RF-URGENT-09 / 10",
    group: "Same-Day Urgent Signs",
    examples:
      "New jaundice (yellow skin/eyes), fainting, inability to keep fluids down, severe abdominal pain",
    level: "URGENT",
    action: "Arrange same-day urgent clinical evaluation and medication review.",
  },
];

export function EmergencyGuideView() {
  const [testInput, setTestInput] = useState(
    "No fever or rash, though my chest feels tight when climbing stairs.",
  );
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<RedFlagResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function runQuickScreen(e: React.FormEvent) {
    e.preventDefault();
    setTesting(true);
    setError(null);
    try {
      const res = await fetch(`${BASE}/api/v1/red-flags`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symptoms: [], context_text: testInput }),
      });
      if (!res.ok) throw new Error(`Request failed (${res.status}).`);
      setResult((await res.json()) as RedFlagResult);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Screen failed.");
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5">
        <h1 className="text-base font-semibold text-[#111827]">
          Emergency &amp; Urgent Symptom Guide
        </h1>
        <p className="mt-1 max-w-[68ch] text-sm text-[#4B5563]">
          Before querying drug databases, MediSense evaluates inputs against deterministic safety
          rules with negation awareness (for example, ignoring{" "}
          <span className="italic">&ldquo;no chest pain&rdquo;</span> while catching{" "}
          <span className="italic">&ldquo;no fever, though my chest feels tight&rdquo;</span>).
        </p>

        {/* Mobile stacked cards (zero horizontal scroll at 375px-412px) */}
        <div className="mt-4 space-y-3 md:hidden">
          {RED_FLAG_GUIDE.map((row) => (
            <div
              key={row.code}
              className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] p-3.5 text-xs"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-[#111827]">{row.group}</span>
                <span
                  className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                    row.level === "EMERGENCY"
                      ? "bg-[#FEF2F2] text-[#B91C1C]"
                      : "bg-[#FFFBEB] text-[#B45309]"
                  }`}
                >
                  {row.level}
                </span>
              </div>
              <div className="mt-1 font-mono-id text-[11px] text-[#6B7280]">{row.code}</div>
              <p className="mt-2 leading-relaxed text-[#4B5563]">
                <span className="font-medium text-[#374151]">Signs:</span> {row.examples}
              </p>
              <p className="mt-1 leading-relaxed text-[#374151]">
                <span className="font-medium">Action:</span> {row.action}
              </p>
            </div>
          ))}
        </div>

        {/* Tablet/Desktop structured table */}
        <div className="mt-4 hidden overflow-x-auto md:block">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-[#E5E7EB] text-xs font-semibold uppercase tracking-wide text-[#6B7280]">
                <th className="py-2 pr-4">Rule</th>
                <th className="py-2 pr-4">Category</th>
                <th className="py-2 pr-4">Trigger Patterns</th>
                <th className="py-2">Recommended Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E5E7EB]">
              {RED_FLAG_GUIDE.map((row) => (
                <tr key={row.code} className="align-top">
                  <td className="py-3 pr-4 whitespace-nowrap font-mono-id text-xs font-semibold text-[#374151]">
                    {row.code}
                  </td>
                  <td className="py-3 pr-4 whitespace-nowrap">
                    <div className="font-medium text-[#111827]">{row.group}</div>
                    <span
                      className={`mt-1 inline-block rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                        row.level === "EMERGENCY"
                          ? "bg-[#FEF2F2] text-[#B91C1C]"
                          : "bg-[#FFFBEB] text-[#B45309]"
                      }`}
                    >
                      {row.level}
                    </span>
                  </td>
                  <td className="py-3 pr-4 max-w-[34ch] text-xs leading-relaxed text-[#4B5563]">
                    {row.examples}
                  </td>
                  <td className="py-3 max-w-[34ch] text-xs leading-relaxed text-[#374151]">
                    {row.action}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="rounded-lg border border-[#E5E7EB] bg-[#FFFFFF] p-5">
        <h2 className="text-sm font-semibold text-[#111827]">Test Red-Flag Detection Directly</h2>
        <p className="mt-1 text-xs text-[#4B5563]">
          Try negated phrases, family history statements, or urgent symptom descriptions.
        </p>

        <form onSubmit={(e) => void runQuickScreen(e)} className="mt-3 space-y-3">
          <textarea
            rows={2}
            value={testInput}
            onChange={(e) => setTestInput(e.target.value)}
            aria-label="Test symptom phrasing"
            className="w-full rounded-md border border-[#E5E7EB] bg-[#FFFFFF] p-3 text-sm text-[#111827] focus:border-[#0F766E] focus:outline-none focus:ring-1 focus:ring-[#0F766E]"
          />
          <div className="flex flex-wrap gap-2">
            <button
              type="submit"
              disabled={testing}
              className="rounded-md bg-[#0F766E] px-4 py-2 text-xs font-medium text-[#FFFFFF] hover:bg-[#0D645D] disabled:opacity-60"
            >
              {testing ? "Screening..." : "Run Safety Screen"}
            </button>
            <button
              type="button"
              onClick={() =>
                setTestInput(
                  "My father had chest pain last year; I have mild reflux after coffee.",
                )
              }
              className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] px-3 py-2 text-xs text-[#4B5563] hover:text-[#111827]"
            >
              Example: Family history
            </button>
            <button
              type="button"
              onClick={() =>
                setTestInput(
                  "My face feels droopy on the left and words are coming out slurred.",
                )
              }
              className="rounded-md border border-[#E5E7EB] bg-[#F8F9FA] px-3 py-2 text-xs text-[#4B5563] hover:text-[#111827]"
            >
              Example: Stroke phrasing
            </button>
          </div>
        </form>

        {error && <p className="mt-3 text-xs text-[#B91C1C]">{error}</p>}

        {result && (
          <div
            className={`mt-4 rounded-md border p-3.5 text-xs ${
              result.is_emergency
                ? "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]"
                : result.acuity === "URGENT"
                  ? "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]"
                  : "border-[#E5E7EB] bg-[#F8F9FA] text-[#374151]"
            }`}
          >
            <div className="font-semibold">
              Result: {result.acuity} — {result.immediate_guidance}
            </div>
            {result.matches.map((m) => (
              <div key={m.rule_id} className="mt-1">
                <span className="font-mono-id font-semibold">{m.rule_id}</span> ({m.category}):
                matched {m.matched_terms.join(", ")}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
