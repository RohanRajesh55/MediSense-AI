/**
 * Deterministically transform dense FDA SPL label paragraphs into short,
 * readable bullet points without altering clinical facts.
 */

const SECTION_PREFIX =
  /^(?:\d+(?:\.\d+)?\s+)?(?:WARNING|WARNINGS AND PRECAUTIONS|BOXED WARNING|ADVERSE REACTIONS|DRUG INTERACTIONS|CONTRAINDICATIONS)\s*:?\s*/i;
const BRACKET_REF = /\[(?:see|See)\s+[^\]]+\]/g;

function cleanSentenceCase(text: string): string {
  const cleaned = text.replace(SECTION_PREFIX, "").replace(BRACKET_REF, "").replace(/\s+/g, " ").trim();
  if (!cleaned) return "";
  // Convert SHOUTING ALL-CAPS lead words (>3 words in caps) into normal sentence case.
  const letters = cleaned.replace(/[^a-zA-Z]/g, "");
  const upperCount = (cleaned.match(/[A-Z]/g) ?? []).length;
  if (letters.length > 12 && upperCount / letters.length > 0.65) {
    const lower = cleaned.toLowerCase();
    return lower.charAt(0).toUpperCase() + lower.slice(1);
  }
  return cleaned;
}

/** Extract clean, untruncated sentences/clauses from an FDA label section. */
export function extractAllFdaSentences(raw: string | null | undefined): string[] {
  if (!raw) return [];
  const cleaned = cleanSentenceCase(raw);
  if (!cleaned) return [];

  const parts = cleaned
    .split(/(?<=[.!?])\s+(?=[A-Z0-9])|(?:\s*[•;]\s+)/)
    .map((p) => p.replace(/\s+/g, " ").trim())
    .filter((p) => p.length > 18);

  if (parts.length === 0) {
    return [cleaned.endsWith(".") ? cleaned : `${cleaned}.`];
  }

  return parts.map((part) => (/[.!?…]$/.test(part) ? part : `${part}.`));
}

export function extractFdaBullets(raw: string | null | undefined, maxBullets = 3): string[] {
  const sentences = extractAllFdaSentences(raw);
  if (sentences.length === 0) return [];

  return sentences.slice(0, maxBullets).map((part) => {
    const clipped =
      part.length > 180 ? `${part.slice(0, 177).replace(/\s+\S*$/, "")}...` : part;
    return clipped.endsWith(".") || clipped.endsWith("...") ? clipped : `${clipped}.`;
  });
}
