import katex, { type TrustContext } from "katex";
import "katex/dist/katex.min.css";
import { MouseEvent, useEffect, useMemo, useRef, useState } from "react";
import SafeMarkdown from "../../components/SafeMarkdown";
import SourceLinks from "../../components/SourceLinks";
import type { ToolCardProps } from "../types";
import "./equation.css";

export type EquationPart = { id: string; name: string; meaning: string; effect: string };
export type EquationData = {
  caption: string;
  latex: string;
  parts: EquationPart[];
  source_ids: string[];
};

// The equation is model-written, so only \htmlData{part=…} may add HTML. KaTeX passes
// it as a "data-part" attribute; links and every other HTML command stay disabled.
const trust = (context: TrustContext) =>
  context.command === "\\htmlData" &&
  Object.keys(context.attributes).every((name) => name === "data-part");

const partAt = (target: EventTarget | null) =>
  target instanceof Element
    ? target.closest("[data-part]")?.getAttribute("data-part") ?? null
    : null;

/** The parts an element sits inside, outermost first. */
function enclosingParts(element: Element | null | undefined): string[] {
  const ids: string[] = [];
  let parent = element?.parentElement?.closest("[data-part]");
  while (parent) {
    ids.unshift(parent.getAttribute("data-part") ?? "");
    parent = parent.parentElement?.closest("[data-part]");
  }
  return ids;
}

export default function EquationCard({ artifact, onOpenSource }: ToolCardProps) {
  const data = artifact.data as EquationData;
  const [active, setActive] = useState<string | null>(null);
  const math = useRef<HTMLDivElement>(null);
  const html = useMemo(
    () =>
      katex.renderToString(data.latex, {
        displayMode: true,
        throwOnError: false,
        strict: "ignore",
        trust,
      }),
    [data.latex],
  );
  const byId = new Map(data.parts.map((part) => [part.id, part]));
  const part = active ? byId.get(active) : undefined;
  const activeElement = active
    ? math.current?.querySelector(`[data-part="${CSS.escape(active)}"]`)
    : null;
  const path = enclosingParts(activeElement)
    .map((id) => byId.get(id)?.name)
    .filter(Boolean);

  // Set when a part is chosen from the list below, which can leave the equation out
  // of view: scrolled up in the panel, or sideways in a wide equation.
  const reveal = useRef(false);

  // Highlight the chosen part inside the rendered equation.
  useEffect(() => {
    let chosen: HTMLElement | null = null;
    math.current?.querySelectorAll<HTMLElement>("[data-part]").forEach((element) => {
      const on = element.dataset.part === active;
      element.classList.toggle("is-active", on);
      if (on && !chosen) chosen = element;
    });
    if (reveal.current && chosen) {
      (chosen as HTMLElement).scrollIntoView({ block: "nearest", inline: "center" });
    }
    reveal.current = false;
  }, [active, html]);

  const chooseFromList = (id: string) => {
    if (id === active) {
      // Already highlighted (say, by hovering this button): just bring it into view.
      math.current
        ?.querySelector(`[data-part="${CSS.escape(id)}"]`)
        ?.scrollIntoView({ block: "nearest", inline: "center" });
      return;
    }
    reveal.current = true;
    setActive(id);
  };

  // Hover picks the innermost part under the pointer; a tap does the same on phones.
  const choose = (event: MouseEvent) => {
    const id = partAt(event.target);
    if (id && byId.has(id)) setActive(id);
  };

  return (
    <div className="equation">
      <div
        ref={math}
        className="equation-math"
        onMouseOver={choose}
        onClick={choose}
        dangerouslySetInnerHTML={{ __html: html }}
      />

      <div className="equation-detail" aria-live="polite">
        {part ? (
          <>
            {path.length > 0 && (
              <p className="equation-path">
                Inside: <SafeMarkdown text={path.join(" › ")} inline />
              </p>
            )}
            <h3><SafeMarkdown text={part.name} inline /></h3>
            <SafeMarkdown text={part.meaning} />
            {part.effect && (
              <p className="equation-effect">
                <strong>Effect on the result:</strong> <SafeMarkdown text={part.effect} inline />
              </p>
            )}
          </>
        ) : (
          <p className="muted">Hover over or tap part of the equation to see what it does.</p>
        )}
      </div>

      <ul className="equation-parts" aria-label="Parts of the equation">
        {data.parts.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              aria-pressed={item.id === active}
              onFocus={() => chooseFromList(item.id)}
              onMouseEnter={() => setActive(item.id)}
              onClick={() => chooseFromList(item.id)}
            >
              <SafeMarkdown text={item.name} inline interactive={false} />
            </button>
          </li>
        ))}
      </ul>

      {data.source_ids.length > 0 && (
        <p className="equation-sources">
          Check it against the paper: <SourceLinks ids={data.source_ids} onOpen={onOpenSource} />
        </p>
      )}
    </div>
  );
}
