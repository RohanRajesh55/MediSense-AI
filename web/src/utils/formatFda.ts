/**
 * Deterministically format dense FDA SPL label text into clean, readable
 * sentences and grouped paragraphs without altering clinical meaning.
 */

const SECTION_PREFIX =
  /^(?:\d+(?:\.\d+)?\s+)?(?:WARNING|WARNINGS AND PRECAUTIONS|WARNINGS|BOXED WARNING|ADVERSE REACTIONS|DRUG INTERACTIONS|CONTRAINDICATIONS|PREGNANCY|LACTATION|NURSING MOTHERS|PEDIATRIC USE|GERIATRIC USE)\s*:?\s*/i;
const LEADING_SECTION_NUM = /^\d+(?:\.\d+)?\s+(?=[A-Z])/;
const BRACKET_REF = /\[(?:see|See)\s+[^\]]+\]/g;

export function cleanFdaLabelProse(text: string): string {
  const cleaned = text
    .replace(SECTION_PREFIX, "")
    .replace(LEADING_SECTION_NUM, "")
    .replace(BRACKET_REF, "")
    .replace(/\s+([.,;:])/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
  if (!cleaned) return "";
  // Convert SHOUTING ALL-CAPS passages (>3 words in caps) into normal sentence case.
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
  const cleaned = cleanFdaLabelProse(raw);
  if (!cleaned) return [];

  const parts = cleaned
    .split(/(?<=[.!?])\s+(?=[A-Z0-9])|(?:\s*[•;]\s+)/)
    .map((p) => p.replace(LEADING_SECTION_NUM, "").replace(/\s+/g, " ").trim())
    .filter((p) => p.length > 18);

  if (parts.length === 0) {
    return [/[.!?…]$/.test(cleaned) ? cleaned : `${cleaned}.`];
  }

  return parts.map((part) => (/[.!?…]$/.test(part) ? part : `${part}.`));
}

/** Group long unformatted FDA SPL runs into calm 2-3 sentence paragraphs for easy reading. */
export function formatFdaParagraphs(raw: string | null | undefined, maxCharsPerPara = 420): string[] {
  if (!raw) return [];
  const explicit = raw
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean);
  if (explicit.length > 1) {
    return explicit.map((p) => cleanFdaLabelProse(p)).filter(Boolean);
  }

  const sentences = extractAllFdaSentences(raw);
  if (sentences.length <= 1) return sentences;

  const paragraphs: string[] = [];
  let buf: string[] = [];
  let len = 0;
  for (const s of sentences) {
    if (buf.length > 0 && (buf.length >= 3 || len + s.length > maxCharsPerPara)) {
      paragraphs.push(buf.join(" "));
      buf = [s];
      len = s.length;
    } else {
      buf.push(s);
      len += s.length + 1;
    }
  }
  if (buf.length > 0) paragraphs.push(buf.join(" "));
  return paragraphs;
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

/** Split ClinicalTrials.gov eligibility prose into Inclusion vs. Exclusion blocks when labeled. */
export function splitEligibilityCriteria(raw: string | null | undefined): {
  inclusion: string | null;
  exclusion: string | null;
} {
  if (!raw || !raw.trim()) return { inclusion: null, exclusion: null };
  const match = raw.match(/\bExclusion\s+Criteria\s*:?\s*/i);
  if (!match || match.index === undefined) {
    const clean = raw.replace(/^\s*Inclusion\s+Criteria\s*:?\s*/i, "").trim();
    return { inclusion: clean || null, exclusion: null };
  }
  const incRaw = raw.slice(0, match.index).replace(/^\s*Inclusion\s+Criteria\s*:?\s*/i, "").trim();
  const excRaw = raw.slice(match.index + match[0].length).trim();
  return { inclusion: incRaw || null, exclusion: excRaw || null };
}
