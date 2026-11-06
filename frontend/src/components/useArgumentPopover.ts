import { useCallback, useLayoutEffect, useRef, useState } from "react";

const MARGIN = 12;
const GAP = 12;
const OVERLAYS = ".glossary-floating, .term-tooltip, .term-definition-bubble, dialog[open]";
type Selection = { id: string; anchor: SVGGElement };
type Bounds = { left: number; right: number; top: number; bottom: number };

const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(value, max));
function nearestDelta(start: number, end: number, min: number, max: number) {
  if (end - start > max - min || start < min) return start - min;
  return end > max ? end - max : 0;
}
function intersects(a: Bounds, b: Bounds) {
  return a.right > b.left && a.left < b.right && a.bottom > b.top && a.top < b.bottom;
}
function scrollVertical(pane: HTMLElement, delta: number) {
  if (delta) pane.scrollTop = clamp(pane.scrollTop + delta, 0, pane.scrollHeight - pane.clientHeight);
}
function viewportOf(element: HTMLElement): Bounds {
  const rect = element.getBoundingClientRect();
  const left = rect.left + element.clientLeft;
  const top = rect.top + element.clientTop;
  return {
    left: Math.max(0, left), right: Math.min(window.innerWidth, left + element.clientWidth),
    top: Math.max(0, top), bottom: Math.min(window.innerHeight, top + element.clientHeight),
  };
}

export function useArgumentPopover() {
  const explorerRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLElement>(null);
  const selection = useRef<Selection | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const frame = useRef<number | null>(null);
  const initialPosition = useRef(false);

  const close = useCallback((restoreFocus = true) => {
    const previous = selection.current;
    selection.current = null;
    initialPosition.current = false;
    if (frame.current !== null) cancelAnimationFrame(frame.current);
    frame.current = null;
    if (cardRef.current) cardRef.current.style.visibility = "hidden";
    setActiveId(null);
    if (restoreFocus && previous?.anchor.isConnected) previous.anchor.focus({ preventScroll: true });
  }, []);

  const place = useCallback(() => {
    const current = selection.current;
    const explorer = explorerRef.current;
    const card = cardRef.current;
    const pane = explorer?.closest<HTMLElement>(".artifact-pane");
    const chart = explorer?.querySelector<HTMLElement>(".flowchart");
    if (!current || !explorer || !card || !pane || !chart) return;
    if (!current.anchor.isConnected || getComputedStyle(explorer).visibility === "hidden"
      || explorer.getClientRects().length === 0 || pane.clientHeight <= 0 || pane.clientWidth <= 0) {
      close(false);
      return;
    }
    const paneViewport = viewportOf(pane);
    const bounds = {
      left: paneViewport.left + MARGIN, right: paneViewport.right - MARGIN,
      top: paneViewport.top + MARGIN, bottom: paneViewport.bottom - MARGIN,
    };
    if (bounds.right <= bounds.left || bounds.bottom <= bounds.top) { close(false); return; }
    const anchorBox = () => (current.anchor.querySelector("rect.node") ?? current.anchor).getBoundingClientRect();
    let anchor = anchorBox();
    const allowScroll = initialPosition.current;
    initialPosition.current = false;
    if (allowScroll) {
      const chartViewport = viewportOf(chart);
      const dx = nearestDelta(anchor.left, anchor.right, chartViewport.left + MARGIN, chartViewport.right - MARGIN);
      if (dx) chart.scrollLeft = clamp(chart.scrollLeft + dx, 0, chart.scrollWidth - chart.clientWidth);
      scrollVertical(pane, nearestDelta(anchor.top, anchor.bottom, bounds.top, bounds.bottom));
      anchor = anchorBox();
    }
    // Horizontal chart scrolling and guide scrolling both invalidate the anchor.
    if (!intersects(anchor, paneViewport) || !intersects(anchor, viewportOf(chart))) {
      close(false);
      return;
    }

    const scrollTop = card.scrollTop;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
    const paneWidth = bounds.right - bounds.left;
    const paneHeight = bounds.bottom - bounds.top;
    const rightSpace = bounds.right - anchor.right - GAP;
    const rightFits = rightSpace >= Math.min(14 * rem, paneWidth);
    const width = Math.min(18 * rem, paneWidth, rightFits ? rightSpace : paneWidth);
    card.style.width = `${width}px`;
    card.style.maxHeight = `${paneHeight}px`;
    const style = getComputedStyle(card);
    const borders = (parseFloat(style.borderTopWidth) || 0) + (parseFloat(style.borderBottomWidth) || 0);
    const naturalHeight = Math.max(card.offsetHeight, card.scrollHeight + borders);
    let below = bounds.bottom - anchor.bottom - GAP;
    let above = anchor.top - bounds.top - GAP;
    let side: "right" | "below" | "above" = rightFits ? "right"
      : naturalHeight <= below ? "below" : naturalHeight <= above ? "above"
        : below >= above ? "below" : "above";

    // A first opening may move the guide just enough to fit an ordinary card
    // together with its node. Later scrolling only repositions; it never chases.
    if (allowScroll && side !== "right" && naturalHeight > Math.max(below, above)
      && naturalHeight + anchor.height + GAP <= paneHeight) {
      const belowDelta = nearestDelta(anchor.top, anchor.bottom + GAP + naturalHeight, bounds.top, bounds.bottom);
      const aboveDelta = nearestDelta(anchor.top - GAP - naturalHeight, anchor.bottom, bounds.top, bounds.bottom);
      side = Math.abs(belowDelta) <= Math.abs(aboveDelta) ? "below" : "above";
      scrollVertical(pane, side === "below" ? belowDelta : aboveDelta);
      anchor = anchorBox();
      below = bounds.bottom - anchor.bottom - GAP;
      above = anchor.top - bounds.top - GAP;
      // The guide may already be at its scroll limit.
      if (side === "below" && below < naturalHeight && above > below) side = "above";
      if (side === "above" && above < naturalHeight && below > above) side = "below";
    }
    const availableHeight = side === "right" ? paneHeight : Math.max(0, side === "below" ? below : above);
    card.style.maxHeight = `${availableHeight}px`;
    card.style.overflowY = naturalHeight > availableHeight + 1 ? "auto" : "visible";
    const height = card.offsetHeight;
    const left = side === "right" ? anchor.right + GAP
      : clamp(anchor.left, bounds.left, bounds.right - width);
    const wantedTop = side === "right" ? anchor.top
      : side === "below" ? anchor.bottom + GAP : anchor.top - GAP - height;
    const top = clamp(wantedTop, bounds.top, bounds.bottom - height);
    const origin = explorer.getBoundingClientRect();
    Object.assign(card.style, {
      left: `${left - origin.left - explorer.clientLeft + explorer.scrollLeft}px`,
      top: `${top - origin.top - explorer.clientTop + explorer.scrollTop}px`,
      visibility: "visible",
    });
    card.dataset.placement = side;
    card.dataset.positioned = "true";
    card.scrollTop = clamp(scrollTop, 0, Math.max(0, card.scrollHeight - card.clientHeight));
  }, [close]);

  const schedule = useCallback(() => {
    if (frame.current !== null) return;
    frame.current = requestAnimationFrame(() => { frame.current = null; place(); });
  }, [place]);

  useLayoutEffect(() => {
    const explorer = explorerRef.current;
    const card = cardRef.current;
    const current = selection.current;
    const pane = explorer?.closest<HTMLElement>(".artifact-pane");
    if (!activeId || !explorer || !card || !current || !pane) return;
    place();
    const observer = new ResizeObserver(schedule);
    observer.observe(pane);
    observer.observe(explorer);
    observer.observe(card);
    const chart = explorer.querySelector<HTMLElement>(".flowchart");
    if (chart) observer.observe(chart);
    const views = new MutationObserver(schedule);
    // Pane and workspace visibility change without unmounting their contents.
    let ancestor: HTMLElement | null = explorer;
    while (ancestor && ancestor !== document.body) {
      views.observe(ancestor, { attributes: true, attributeFilter: ["class", "hidden", "style"] });
      ancestor = ancestor.parentElement;
    }
    const onScroll = (event: Event) => {
      if (!card.contains(event.target as Node)) schedule();
    };
    const onOutside = (event: PointerEvent) => {
      const target = event.target instanceof Element ? event.target : null;
      if (!target || card.contains(target) || current.anchor.contains(target)
        || target.closest(OVERLAYS) || target.closest(".argument-node")
        || document.querySelector("dialog[open]")) return;
      const focused = document.activeElement;
      if (focused instanceof Element && focused.closest(OVERLAYS)) return;
      close(false);
    };
    const onEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || document.querySelector("dialog[open], .glossary-floating [role='dialog'], .term-definition-bubble, .term-tooltip")) return;
      event.preventDefault();
      event.stopPropagation();
      close(true);
    };
    pane.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", schedule);
    document.addEventListener("pointerdown", onOutside, true);
    document.addEventListener("keydown", onEscape, true);
    return () => {
      observer.disconnect();
      views.disconnect();
      pane.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", schedule);
      document.removeEventListener("pointerdown", onOutside, true);
      document.removeEventListener("keydown", onEscape, true);
      if (frame.current !== null) cancelAnimationFrame(frame.current);
      frame.current = null;
    };
  }, [activeId, close, place, schedule]);

  const open = useCallback((id: string, anchor: SVGGElement) => {
    if (selection.current?.id === id) { close(false); return; }
    selection.current = { id, anchor };
    initialPosition.current = true;
    setActiveId(id);
  }, [close]);
  return { explorerRef, cardRef, activeId, open, close };
}
