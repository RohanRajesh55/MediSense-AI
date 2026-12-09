import { useState } from "react";

interface ExpandableTextProps {
  text: string;
  previewChars?: number;
  className?: string;
  buttonClassName?: string;
  moreLabel?: string;
  lessLabel?: string;
  preserveLineBreaks?: boolean;
}

/** Word-boundary collapsible prose with an accessible Read more / Show less toggle. */
export function ExpandableText({
  text,
  previewChars = 180,
  className,
  buttonClassName = "ml-1.5 inline font-semibold text-[#0F766E] underline decoration-[#0F766E]/40 underline-offset-2 hover:text-[#115E59] hover:decoration-[#115E59] focus:outline-none",
  moreLabel = "Read more",
  lessLabel = "Show less",
  preserveLineBreaks = false,
}: ExpandableTextProps) {
  const [expanded, setExpanded] = useState(false);
  const textClass = [preserveLineBreaks ? "whitespace-pre-line" : "", className ?? ""]
    .filter(Boolean)
    .join(" ");

  if (!text || text.length <= previewChars) {
    return textClass ? <span className={textClass}>{text}</span> : <>{text}</>;
  }

  let preview = text;
  if (!expanded) {
    const rawSlice = text.slice(0, previewChars);
    const cut = rawSlice.lastIndexOf(" ");
    const safeCut = cut >= Math.floor(previewChars * 0.55) ? cut : previewChars;
    preview = `${rawSlice.slice(0, safeCut).replace(/[,;:\s]+$/, "")}…`;
  }

  return (
    <span className={textClass || undefined}>
      {expanded ? text : preview}{" "}
      <button
        type="button"
        aria-expanded={expanded}
        onClick={() => setExpanded((prev) => !prev)}
        className={buttonClassName}
      >
        {expanded ? lessLabel : moreLabel}
      </button>
    </span>
  );
}
