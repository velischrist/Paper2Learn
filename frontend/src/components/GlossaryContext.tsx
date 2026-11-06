import {
  createContext, ReactNode, useCallback, useContext, useEffect, useLayoutEffect,
  useRef, useState,
} from "react";
import { createPortal } from "react-dom";
import { GlossaryTerm } from "../api";
import SafeMarkdown from "./SafeMarkdown";
import "./glossary-interactions.css";

type GlossaryState = "closed" | "preview" | "pinned";
type Definition = { term: GlossaryTerm; anchor: HTMLElement; id: string };

type GlossaryContextValue = {
  terms: GlossaryTerm[];
  state: GlossaryState;
  selectedTerm: string | null;
  selectionVersion: number;
  definition: Definition | null;
  showDefinition: (term: string, anchor: HTMLElement, id: string, immediate?: boolean) => void;
  hideDefinition: (anchor: HTMLElement) => void;
  preview: () => void;
  closePreview: () => void;
  pin: (opener?: HTMLElement | null) => void;
  close: (restoreFocus?: boolean) => void;
  openTerm: (term: string, opener: HTMLElement) => void;
};

const GlossaryContext = createContext<GlossaryContextValue | null>(null);

function DefinitionBubble({
  definition, dismiss, keepOpen, leave,
}: {
  definition: Definition;
  dismiss: () => void;
  keepOpen: () => void;
  leave: () => void;
}) {
  const bubble = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState<{
    left: number; top: number; side: "above" | "below";
  } | null>(null);

  useLayoutEffect(() => {
    const place = () => {
      const anchor = definition.anchor;
      const content = bubble.current;
      if (!content) return;
      const rect = anchor.getBoundingClientRect();
      if (!anchor.isConnected || anchor.getClientRects().length === 0
          || getComputedStyle(anchor).visibility === "hidden"
          || rect.bottom <= 0 || rect.top >= window.innerHeight) {
        dismiss();
        return;
      }
      const margin = 8;
      const gap = 9;
      const width = content.offsetWidth;
      const height = content.offsetHeight;
      const above = rect.top - gap - height;
      const side = above >= margin ? "above" : "below";
      const wantedTop = side === "above" ? above : rect.bottom + gap;
      const top = Math.max(margin, Math.min(wantedTop, window.innerHeight - height - margin));
      const left = Math.max(margin, Math.min(
        rect.left + rect.width / 2 - width / 2, window.innerWidth - width - margin,
      ));
      setPosition((current) => current?.left === left && current.top === top && current.side === side
        ? current : { left, top, side });
    };
    place();
    const observer = new ResizeObserver(place);
    if (bubble.current) observer.observe(bubble.current);
    return () => observer.disconnect();
  }, [definition, dismiss]);

  useEffect(() => {
    const onScroll = (event: Event) => {
      // The bubble itself may scroll for an unusually long definition.
      if (!bubble.current?.contains(event.target as Node)) dismiss();
    };
    const onOutside = (event: PointerEvent) => {
      const target = event.target as Node;
      if (!definition.anchor.contains(target) && !bubble.current?.contains(target)) dismiss();
    };
    const onEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || document.querySelector("dialog[open]")) return;
      event.preventDefault();
      event.stopPropagation();
      dismiss();
    };
    const checkAnchor = () => {
      if (document.querySelector("dialog[open]") || !definition.anchor.isConnected
          || definition.anchor.getClientRects().length === 0
          || getComputedStyle(definition.anchor).visibility === "hidden") dismiss();
    };
    const observer = new MutationObserver(checkAnchor);
    observer.observe(document.body, {
      childList: true, subtree: true, attributes: true,
      attributeFilter: ["class", "style", "hidden", "open"],
    });
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", dismiss);
    document.addEventListener("pointerdown", onOutside, true);
    document.addEventListener("keydown", onEscape, true);
    return () => {
      observer.disconnect();
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", dismiss);
      document.removeEventListener("pointerdown", onOutside, true);
      document.removeEventListener("keydown", onEscape, true);
    };
  }, [definition, dismiss]);

  return createPortal(
    <div
      ref={bubble}
      id={definition.id}
      className="term-definition-bubble"
      role="tooltip"
      data-placement={position?.side}
      style={{ left: position?.left ?? 0, top: position?.top ?? 0, visibility: position ? "visible" : "hidden" }}
      onPointerEnter={keepOpen}
      onPointerLeave={leave}
    >
      <strong className="term-definition-title">{definition.term.term}</strong>
      <div className="term-definition-text">
        <SafeMarkdown text={definition.term.definition} inline interactive={false} />
      </div>
      <span className="term-definition-hint">Click the term to keep its definition open.</span>
    </div>,
    document.body,
  );
}

export function GlossaryProvider({
  terms,
  children,
}: {
  terms: GlossaryTerm[];
  children: ReactNode;
}) {
  const [state, setState] = useState<GlossaryState>("closed");
  const [selectedTerm, setSelectedTerm] = useState<string | null>(null);
  const [selectionVersion, setSelectionVersion] = useState(0);
  const [definition, setDefinition] = useState<Definition | null>(null);
  const definitionRef = useRef<Definition | null>(null);
  const previewAnchor = useRef<HTMLElement | null>(null);
  const suppressNextFocus = useRef<HTMLElement | null>(null);
  const showTimer = useRef<number>();
  const focusFrame = useRef<number>();
  const hideTimer = useRef<number>();
  const bubbleHovered = useRef(false);
  const opener = useRef<HTMLElement | null>(null);

  const clearDefinitionTimers = useCallback(() => {
    window.clearTimeout(showTimer.current);
    window.clearTimeout(hideTimer.current);
    if (focusFrame.current !== undefined) window.cancelAnimationFrame(focusFrame.current);
    showTimer.current = undefined;
    hideTimer.current = undefined;
    focusFrame.current = undefined;
  }, []);

  const dismissDefinition = useCallback(() => {
    clearDefinitionTimers();
    definitionRef.current = null;
    previewAnchor.current = null;
    bubbleHovered.current = false;
    setDefinition(null);
  }, [clearDefinitionTimers]);

  useEffect(() => clearDefinitionTimers, [clearDefinitionTimers]);

  useEffect(() => {
    // A dismissal during the short hover delay must also cancel a not-yet-mounted bubble.
    const cancelPending = (event: Event) => {
      if (showTimer.current === undefined && focusFrame.current === undefined) return;
      if (event.type === "keydown" && (event as KeyboardEvent).key !== "Escape") return;
      if (event.type === "pointerdown" && previewAnchor.current?.contains(event.target as Node)) return;
      // Native keyboard focus scrolls an offscreen button before the preview opens.
      if (event.type === "scroll" && focusFrame.current !== undefined
          && document.activeElement === previewAnchor.current) return;
      dismissDefinition();
    };
    document.addEventListener("keydown", cancelPending, true);
    document.addEventListener("pointerdown", cancelPending, true);
    window.addEventListener("scroll", cancelPending, true);
    window.addEventListener("resize", cancelPending);
    return () => {
      document.removeEventListener("keydown", cancelPending, true);
      document.removeEventListener("pointerdown", cancelPending, true);
      window.removeEventListener("scroll", cancelPending, true);
      window.removeEventListener("resize", cancelPending);
    };
  }, [dismissDefinition]);

  const showDefinition = (name: string, anchor: HTMLElement, id: string, immediate = false) => {
    if (immediate && suppressNextFocus.current === anchor) {
      suppressNextFocus.current = null;
      return;
    }
    clearDefinitionTimers();
    if (definitionRef.current?.anchor === anchor) return;
    dismissDefinition();
    const term = terms.find((candidate) => candidate.term === name);
    if (!term) return;
    previewAnchor.current = anchor;
    const show = () => {
      showTimer.current = undefined;
      if (document.querySelector("dialog[open]") || !anchor.isConnected
          || getComputedStyle(anchor).visibility === "hidden") return;
      const next = { term, anchor, id };
      definitionRef.current = next;
      setDefinition(next);
    };
    if (immediate) {
      // Let focus's native scroll and its queued event finish before mounting the
      // bubble's scroll-dismiss listener. A later reading scroll still closes it.
      focusFrame.current = window.requestAnimationFrame(() => {
        focusFrame.current = window.requestAnimationFrame(() => {
          focusFrame.current = undefined;
          if (document.activeElement === anchor) show();
        });
      });
    } else showTimer.current = window.setTimeout(show, 160);
  };

  const hideDefinition = (anchor: HTMLElement) => {
    if (previewAnchor.current !== anchor) return;
    clearDefinitionTimers();
    hideTimer.current = window.setTimeout(() => {
      if (!bubbleHovered.current && document.activeElement !== anchor && !anchor.matches(":hover")) {
        dismissDefinition();
      }
    }, 220);
  };

  const close = (restoreFocus = false) => {
    dismissDefinition();
    setState("closed");
    setSelectedTerm(null);
    if (restoreFocus && opener.current?.isConnected) {
      // Returning keyboard focus after closing the full glossary must not reopen a bubble.
      suppressNextFocus.current = opener.current;
      opener.current.focus({ preventScroll: true });
    }
  };

  return (
    <GlossaryContext.Provider
      value={{
        terms,
        state,
        selectedTerm,
        selectionVersion,
        definition,
        showDefinition,
        hideDefinition,
        preview: () => {
          dismissDefinition();
          setState((current) => (current === "closed" ? "preview" : current));
        },
        closePreview: () => setState((current) => (current === "preview" ? "closed" : current)),
        pin: (target) => {
          dismissDefinition();
          opener.current = target ?? (document.activeElement as HTMLElement | null);
          setState("pinned");
        },
        close,
        openTerm: (term, target) => {
          dismissDefinition();
          opener.current = target;
          setSelectedTerm(term);
          setSelectionVersion((version) => version + 1);
          setState("pinned");
        },
      }}
    >
      {children}
      {definition && (
        <DefinitionBubble
          definition={definition}
          dismiss={dismissDefinition}
          keepOpen={() => {
            bubbleHovered.current = true;
            clearDefinitionTimers();
          }}
          leave={() => {
            bubbleHovered.current = false;
            hideDefinition(definition.anchor);
          }}
        />
      )}
    </GlossaryContext.Provider>
  );
}

export function useGlossary() {
  return useContext(GlossaryContext);
}
