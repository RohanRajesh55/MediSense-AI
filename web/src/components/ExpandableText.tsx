import { useState } from "react";

interface ExpandableTextProps {
  text: string;
  previewChars?: number;
  className?: string;
  buttonClassName?: string;
  moreLabel?: string;
  lessLabel?: string;
}

/** Word-boundary collapsible prose with an accessible Read more / Show less toggle. */
export function ExpandableText({
  text,
  previewChars = 180,
  className,
  buttonClassName = "ml-1 inline font-medium text-[#0F766E] hover:underline focus:outline-none",
  moreLabel = "Read more",
  lessLabel = "Show less",
}: ExpandableTextProps) {
  const [expanded, setExpanded] = useState(false);

  if (!text || text.length <= previewChars) {
    return className ? <span className={className}>{text}</span> : <>{text}</>;
  }

  let preview = text;
  if (!expanded) {
    const rawSlice = text.slice(0, previewChars);
    const cut = rawSlice.lastIndexOf(" ");
    const safeCut = cut >= Math.floor(previewChars * 0.55) ? cut : previewChars;
    preview = `${rawSlice.slice(0, safeCut).replace(/[,;:\s]+$/, "")}…`;
  }

  return (
    <span className={className}>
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
