import { ReactNode, useId, useRef } from "react";
import { useGlossary } from "./GlossaryContext";

const escapePattern = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

function InlineTerm({ term, text }: { term: string; text: string }) {
  const glossary = useGlossary();
  const button = useRef<HTMLButtonElement>(null);
  const tooltipId = `term-definition-${useId()}`;
  if (!glossary) return <>{text}</>;
  const describedBy = glossary.definition?.anchor === button.current ? tooltipId : undefined;

  return (
    <button
      ref={button}
      type="button"
      className="inline-term"
      aria-label={`Define ${term}`}
      aria-describedby={describedBy}
      onPointerEnter={(event) => {
        if (event.pointerType === "mouse") {
          glossary.showDefinition(term, event.currentTarget, tooltipId);
        }
      }}
      onPointerLeave={(event) => glossary.hideDefinition(event.currentTarget)}
      onFocus={(event) => glossary.showDefinition(term, event.currentTarget, tooltipId, true)}
      onBlur={(event) => glossary.hideDefinition(event.currentTarget)}
      onClick={(event) => glossary.openTerm(term, event.currentTarget)}
    >
      {text}
    </button>
  );
}

/** Mark each term's first occurrence in a text block without changing render state.
 * Matching stays in text nodes: generated content never becomes HTML. The formatter
 * may call this more than once (including StrictMode), so each call stays independent.
 */
export function useTermText() {
  const glossary = useGlossary();
  const terms = [...(glossary?.terms ?? [])]
    .filter((term) => term.term.trim())
    .sort((a, b) => b.term.length - a.term.length);
  const byName = new Map(terms.map((term) => [term.term.toLowerCase(), term.term]));
  const pattern = terms.length
    ? new RegExp(
        `(?<![\\p{L}\\p{N}_])(${terms.map((term) => escapePattern(term.term)).join("|")})(?![\\p{L}\\p{N}_])`,
        "giu",
      )
    : null;
  return (text: string): ReactNode => {
    if (!pattern || !glossary) return text;
    const seen = new Set<string>();
    const parts: ReactNode[] = [];
    let cursor = 0;
    for (const match of text.matchAll(pattern)) {
      const start = match.index!;
      const key = match[0].toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      const term = byName.get(key)!;
      parts.push(text.slice(cursor, start));
      parts.push(
        <InlineTerm
          key={`${start}:${key}`}
          term={term}
          text={match[0]}
        />,
      );
      cursor = start + match[0].length;
    }
    parts.push(text.slice(cursor));
    return parts;
  };
}

export default function TermText({ text }: { text: string }) {
  const renderText = useTermText();
  return <>{renderText(text)}</>;
}
