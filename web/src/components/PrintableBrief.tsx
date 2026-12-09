import type { EvidenceBrief } from "../types";
import { buildBriefExportModel } from "../utils/briefExport";

/**
 * Print-only appointment summary. Hidden on screen (`.print-only`) and shown instead of the
 * interactive workbench when printing (`@media print` in index.css). Text only, no HTML sinks.
 */
export function PrintableBrief({ brief, generatedAt }: { brief: EvidenceBrief; generatedAt?: Date }) {
  const model = buildBriefExportModel(brief, generatedAt);
  return (
    <article className="print-only print-brief" aria-hidden="true">
      <h1>{model.title}</h1>
      <p className="print-disclaimer">
        <strong>Disclaimer:</strong> {model.disclaimer}
      </p>
      <p>
        <strong>Generated:</strong> {model.generatedAt} · <strong>Query:</strong> {model.querySummary}
      </p>
      {model.sections.map((section) => (
        <section key={section.title}>
          <h2>{section.title}</h2>
          {section.paragraphs.map((p) => (
            <p key={p}>{p}</p>
          ))}
          {section.items.length > 0 && (
            <ul>
              {section.items.map((item, i) => (
                <li key={`${i}-${item}`}>{item}</li>
              ))}
            </ul>
          )}
        </section>
      ))}
      <p className="print-disclaimer">{model.disclaimer}</p>
    </article>
  );
}
