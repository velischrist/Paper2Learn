import { useEffect, useRef, useState } from "react";
import { GlossaryTerm } from "../api";
import SourceLinks from "./SourceLinks";

type Props = { terms: GlossaryTerm[]; onOpenSource: (passageId: string) => void };

export default function GlossaryPopover({ terms, onOpenSource }: Props) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  const close = () => {
    setOpen(false);
    toggle.current?.focus();
  };

  useEffect(() => {
    if (!open) return;
    panel.current?.focus();

    const onPointerDown = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      // A source passage opened from here handles its own Escape.
      if (event.key === "Escape" && !document.querySelector("dialog[open]")) close();
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div className="glossary" ref={root}>
      <button
        ref={toggle}
        aria-expanded={open}
        aria-controls="glossary-panel"
        onClick={() => setOpen(!open)}
      >
        Terms to know
      </button>
      {open && (
        <div
          id="glossary-panel"
          ref={panel}
          className="glossary-panel"
          role="dialog"
          aria-label="Terms to know"
          tabIndex={-1}
        >
          <div className="glossary-heading">
            <h2>Terms to know</h2>
            <button onClick={close}>Close</button>
          </div>
          <dl>
            {terms.map((term) => (
              <div key={term.term}>
                <dt>
                  {term.term}
                  {term.origin === "background" && <span className="tag">Background</span>}
                </dt>
                <dd>
                  {term.definition} <SourceLinks ids={term.source_ids} onOpen={onOpenSource} />
                </dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </div>
  );
}
