import { useCallback, useEffect, useLayoutEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { GlossaryTerm } from "../api";
import { useGlossary } from "./GlossaryContext";
import SourceLinks from "./SourceLinks";
import SafeMarkdown from "./SafeMarkdown";
import useGlossaryPosition from "./useGlossaryPosition";
import "./glossary-position.css";

type Props = { terms: GlossaryTerm[]; onOpenSource: (passageId: string) => void };

export default function GlossaryPopover({ terms, onOpenSource }: Props) {
  const glossary = useGlossary();
  const root = useRef<HTMLDivElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const showTimer = useRef<number>();
  const hideTimer = useRef<number>();
  const open = Boolean(glossary && glossary.state !== "closed");

  const clearTimers = useCallback(() => {
    window.clearTimeout(showTimer.current);
    window.clearTimeout(hideTimer.current);
  }, []);
  const position = useGlossaryPosition(root, panel, open, clearTimers);

  useEffect(() => clearTimers, []);

  useEffect(() => {
    if (!glossary || !open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      // An opened source passage owns Escape until its modal closes.
      if (event.key === "Escape" && !document.querySelector("dialog[open]")) {
        clearTimers();
        glossary.close(glossary.state === "pinned");
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [glossary, open]);

  useLayoutEffect(() => {
    if (!glossary?.selectedTerm || !open) return;
    const container = panel.current;
    const entry = container?.querySelector<HTMLElement>(".glossary-entry[data-selected='true']");
    if (!container || !entry) return;
    const revealEntry = () => {
      const bounds = container.getBoundingClientRect();
      const entryBounds = entry.getBoundingClientRect();
      const style = getComputedStyle(container);
      const top = bounds.top + container.clientTop + (parseFloat(style.paddingTop) || 0);
      const bottom = bounds.top + container.clientTop + container.clientHeight
        - (parseFloat(style.paddingBottom) || 0);
      let delta = 0;
      if (entryBounds.height > bottom - top || entryBounds.top < top) {
        delta = entryBounds.top - top;
      } else if (entryBounds.bottom > bottom) {
        delta = entryBounds.bottom - bottom;
      }
      // Scroll this panel only. scrollIntoView can also move the surrounding guide/chat.
      container.scrollTop = Math.max(0, Math.min(
        container.scrollTop + delta, container.scrollHeight - container.clientHeight,
      ));
    };
    revealEntry();
    entry.querySelector<HTMLElement>("dt")?.focus({ preventScroll: true });
    const observer = new ResizeObserver(revealEntry);
    observer.observe(entry);
    observer.observe(container);
    return () => observer.disconnect();
  }, [glossary?.selectedTerm, glossary?.selectionVersion, open]);

  if (!glossary) return null;

  const enter = (pointerType: string) => {
    if (pointerType !== "mouse" || position.isDragging() || position.suppressesHover()) return;
    clearTimers();
    showTimer.current = window.setTimeout(glossary.preview, 180);
  };

  const leave = () => {
    clearTimers();
    if (glossary.state !== "preview" || position.isDragging()) return;
    hideTimer.current = window.setTimeout(() => {
      // A keyboard user can continue reading even after moving their mouse away.
      if (!position.isDragging() && !panel.current?.contains(document.activeElement)) glossary.closePreview();
    }, 240);
  };

  return (
    <>
      <div
        className="glossary glossary-floating"
        data-state={glossary.state}
        ref={root}
        onPointerLeave={leave}
        onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget) && glossary.state === "preview") {
            leave();
          }
        }}
      >
        <div className="glossary-control">
          <button
            ref={toggle}
            type="button"
            className="glossary-toggle"
            aria-expanded={open}
            aria-pressed={glossary.state === "pinned"}
            aria-controls="glossary-panel"
            aria-describedby="glossary-move-help"
            title="Drag to move"
            onPointerEnter={(event) => enter(event.pointerType)}
            onPointerDown={position.start}
            onLostPointerCapture={position.cancel}
            onKeyDown={position.keyboard}
            onClick={() => {
              if (position.consumeClick()) return;
              clearTimers();
              if (glossary.state === "pinned") glossary.close(true);
              else glossary.pin(toggle.current);
            }}
          >
            Glossary
          </button>
        </div>
        <span id="glossary-move-help" className="visually-hidden">
          Click to keep the glossary open. Drag it anywhere in the learning panel.
          Arrow keys move it, Shift with an arrow moves it further, and Home returns it to the top right.
        </span>
        {open && (
          <div
            id="glossary-panel"
            ref={panel}
            className="glossary-panel"
            role="dialog"
            aria-label="Glossary"
            onPointerEnter={clearTimers}
          >
            <div className="glossary-heading">
              <h2>Glossary</h2>
              <div className="glossary-actions">
                {glossary.state === "preview" ? (
                  <button onClick={() => glossary.pin(toggle.current)}>Pin glossary</button>
                ) : (
                  <span className="glossary-status">Pinned</span>
                )}
                <button
                  className="icon-button"
                  aria-label="Close glossary"
                  onClick={() => {
                    clearTimers();
                    glossary.close(true);
                  }}
                >
                  <span aria-hidden="true">×</span>
                </button>
              </div>
            </div>
            <p className="glossary-hint">
              {glossary.state === "preview"
                ? "Click Glossary to keep this reference open."
                : "Keep reading — your terms stay here."}
            </p>
            <dl>
              {terms.map((term) => (
                <div
                  key={term.term}
                  className="glossary-entry"
                  data-selected={glossary.selectedTerm === term.term}
                >
                  <dt tabIndex={-1}>
                    {term.term}
                    {term.origin === "background" && <span className="tag">Background</span>}
                  </dt>
                  <dd>
                    <SafeMarkdown text={term.definition} inline />{" "}
                    <SourceLinks ids={term.source_ids} onOpen={onOpenSource} />
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        )}
      </div>
      {position.dragging && createPortal(
        <div className="glossary-move-shield" aria-hidden="true" />,
        document.body,
      )}
    </>
  );
}
