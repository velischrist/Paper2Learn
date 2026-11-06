import {
  KeyboardEvent, PointerEvent as ReactPointerEvent, RefObject, useCallback,
  useEffect, useLayoutEffect, useRef, useState,
} from "react";

const STORAGE_KEY = "paper2learn.glossary.corner";
const MARGIN = 8;
// Leave a scrollbar lane plus the normal gap, including for overlay scrollbars.
const RIGHT_MARGIN = MARGIN + 16;
const GAP = 8;
const DRAG_THRESHOLD = 6;
const CORNERS = ["top-left", "top-right", "bottom-left", "bottom-right"] as const;
type Corner = typeof CORNERS[number];
type Point = { x: number; y: number };
type Gesture = {
  id: number;
  client: Point;
  latest: Point;
  initial: Point;
  current: Point;
  previous: Corner;
  active: boolean;
  handle: HTMLButtonElement;
  root: HTMLElement;
};

function readCorner(): Corner {
  try {
    const value = localStorage.getItem(STORAGE_KEY);
    if (CORNERS.includes(value as Corner)) return value as Corner;
  } catch { /* Storage is optional. */ }
  return "top-right";
}
function saveCorner(corner: Corner) {
  try { localStorage.setItem(STORAGE_KEY, corner); }
  catch { /* Moving still works with storage disabled. */ }
}
const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(value, max));

export default function useGlossaryPosition(
  rootRef: RefObject<HTMLDivElement>,
  panelRef: RefObject<HTMLDivElement>,
  open: boolean,
  onStart: () => void,
) {
  const [saved] = useState(readCorner);
  const corner = useRef<Corner>(saved);
  const point = useRef<Point>({ x: 0, y: 0 });
  const gesture = useRef<Gesture | null>(null);
  const suppressClick = useRef(false);
  const suppressHover = useRef(false);
  const [dragging, setDragging] = useState(false);

  const geometry = useCallback(() => {
    const root = rootRef.current;
    const workspace = root?.closest<HTMLElement>(".workspace");
    if (!root || !workspace) return null;
    const origin = workspace.getBoundingClientRect();
    const panes = workspace.querySelector<HTMLElement>(".artifact-panel .artifact-panes");
    const paneBounds = panes?.getBoundingClientRect();
    const usePanel = workspace.classList.contains("panel-open") && panes && paneBounds
      && paneBounds.width > 0 && paneBounds.height > 0
      && getComputedStyle(panes).visibility !== "hidden";
    const bounds = usePanel ? paneBounds : origin;
    const width = root.offsetWidth;
    const height = root.offsetHeight;
    const left = bounds.left - origin.left;
    const top = bounds.top - origin.top;
    return {
      root, workspace, panes, bounds, width, height, left, top,
      minX: left + MARGIN,
      minY: top + MARGIN,
      maxX: left + Math.max(MARGIN, bounds.width - width - RIGHT_MARGIN),
      maxY: top + Math.max(MARGIN, bounds.height - height - MARGIN),
    };
  }, [rootRef]);

  const nearestCorner = useCallback((position: Point): Corner => {
    const g = geometry();
    if (!g) return corner.current;
    const vertical = position.y + g.height / 2 < g.top + g.bounds.height / 2 ? "top" : "bottom";
    const horizontal = position.x < (g.minX + g.maxX) / 2 ? "left" : "right";
    return `${vertical}-${horizontal}`;
  }, [geometry]);

  const layout = useCallback(() => {
    const g = geometry();
    if (!g) return;
    const active = gesture.current?.active ? gesture.current : null;
    const desired = active?.current ?? {
      x: corner.current.endsWith("left") ? g.minX : g.maxX,
      y: corner.current.startsWith("top") ? g.minY : g.maxY,
    };
    const x = clamp(desired.x, g.minX, g.maxX);
    const y = clamp(desired.y, g.minY, g.maxY);
    point.current = { x, y };
    Object.assign(g.root.style, { left: `${x}px`, top: `${y}px`, right: "auto" });
    g.root.dataset.corner = corner.current;

    const panel = panelRef.current;
    if (!panel) return;
    const scrollTop = panel.scrollTop;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
    // Every corner has the same reading space. Keep that size while dragging,
    // avoiding temporary expansion that would clamp an existing scroll position.
    panel.style.width = `${Math.max(0, Math.min(25 * rem, g.bounds.width - MARGIN - RIGHT_MARGIN))}px`;
    panel.style.maxHeight = `${Math.max(0, Math.min(
      34 * rem, g.bounds.height - 2 * MARGIN - g.height - GAP,
    ))}px`;
    const anchor = active ? nearestCorner(point.current) : corner.current;
    const below = anchor.startsWith("top");
    const leftAligned = anchor.endsWith("left");
    const left = clamp(leftAligned ? x : x + g.width - panel.offsetWidth,
      g.left + MARGIN, g.left + g.bounds.width - panel.offsetWidth - RIGHT_MARGIN);
    const top = clamp(below ? y + g.height + GAP : y - GAP - panel.offsetHeight,
      g.top + MARGIN, g.top + g.bounds.height - panel.offsetHeight - MARGIN);
    Object.assign(panel.style, { left: `${left - x}px`, top: `${top - y}px`, right: "auto" });
    panel.dataset.placement = below ? "below" : "above";
    panel.scrollTop = Math.max(0, Math.min(scrollTop, panel.scrollHeight - panel.clientHeight));
  }, [geometry, nearestCorner, panelRef]);

  const finish = useCallback((commit: boolean, update = true) => {
    const current = gesture.current;
    if (!current) return;
    gesture.current = null;
    if (current.active) {
      corner.current = commit ? nearestCorner(point.current) : current.previous;
      if (commit) saveCorner(corner.current);
      suppressHover.current = true;
    }
    if (current.active || !commit) suppressClick.current = true;
    current.root.removeAttribute("data-dragging");
    document.body.classList.remove("glossary-moving");
    try {
      if (current.handle.hasPointerCapture(current.id)) current.handle.releasePointerCapture(current.id);
    } catch { /* Capture may already be released by the browser. */ }
    if (update) {
      layout();
      if (current.active) {
        const button = current.handle.getBoundingClientRect();
        // Snapping away from the pointer already counts as leaving the toggle.
        // Only block the synthetic re-entry caused by removing a shield above it.
        suppressHover.current = current.latest.x >= button.left && current.latest.x <= button.right
          && current.latest.y >= button.top && current.latest.y <= button.bottom;
        setDragging(false);
      }
    }
  }, [layout, nearestCorner]);

  useLayoutEffect(() => { layout(); });
  useLayoutEffect(() => {
    const g = geometry();
    if (!g) return;
    const dimensions = () => {
      const current = geometry();
      return current && [current.left, current.top, current.bounds.width, current.bounds.height].join(",");
    };
    let previous = dimensions();
    const reflow = () => {
      const next = dimensions();
      if (previous !== next) finish(false);
      previous = next;
      layout();
    };
    const observer = new ResizeObserver(reflow);
    observer.observe(g.workspace);
    observer.observe(g.root);
    if (g.panes) observer.observe(g.panes);
    if (panelRef.current) observer.observe(panelRef.current);
    // Visibility changes preserve pane dimensions, so also observe view switches.
    const views = new MutationObserver(reflow);
    views.observe(g.workspace, { attributes: true, attributeFilter: ["class"] });
    return () => { observer.disconnect(); views.disconnect(); };
  }, [geometry, layout, finish, open, panelRef]);

  useEffect(() => {
    const move = (event: PointerEvent) => {
      const current = gesture.current;
      if (!current) {
        if (suppressHover.current) {
          const button = rootRef.current?.querySelector("button")?.getBoundingClientRect();
          if (!button || event.clientX < button.left || event.clientX > button.right
            || event.clientY < button.top || event.clientY > button.bottom) suppressHover.current = false;
        }
        return;
      }
      if (current.id !== event.pointerId) return;
      current.latest = { x: event.clientX, y: event.clientY };
      const dx = event.clientX - current.client.x;
      const dy = event.clientY - current.client.y;
      if (!current.active && Math.hypot(dx, dy) < DRAG_THRESHOLD) return;
      if (!current.active) {
        current.active = true;
        current.root.dataset.dragging = "true";
        document.body.classList.add("glossary-moving");
        setDragging(true);
      }
      event.preventDefault();
      current.current = { x: current.initial.x + dx, y: current.initial.y + dy };
      layout();
    };
    const up = (event: PointerEvent) => {
      if (gesture.current?.id !== event.pointerId) return;
      move(event);
      finish(true);
    };
    const cancel = (event: PointerEvent) => {
      if (gesture.current?.id === event.pointerId) finish(false);
    };
    const blur = () => finish(false);
    const escape = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape" || !gesture.current) return;
      if (gesture.current.active) {
        event.preventDefault();
        event.stopPropagation();
      }
      finish(false);
    };
    window.addEventListener("pointermove", move, { passive: false });
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
    window.addEventListener("blur", blur);
    window.addEventListener("keydown", escape, true);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("blur", blur);
      window.removeEventListener("keydown", escape, true);
      finish(false, false);
    };
  }, [finish, layout, rootRef]);

  const reset = () => {
    finish(false);
    onStart();
    corner.current = "top-right";
    saveCorner(corner.current);
    layout();
  };
  const start = (event: ReactPointerEvent<HTMLButtonElement>) => {
    if (event.button !== 0 || !event.isPrimary || gesture.current || !rootRef.current) return;
    suppressClick.current = false;
    suppressHover.current = false;
    onStart();
    gesture.current = {
      id: event.pointerId, client: { x: event.clientX, y: event.clientY },
      latest: { x: event.clientX, y: event.clientY },
      initial: { ...point.current }, current: { ...point.current }, previous: corner.current,
      active: false, handle: event.currentTarget, root: rootRef.current,
    };
    try { event.currentTarget.setPointerCapture(event.pointerId); }
    catch { /* Window listeners and the active drag shield provide a fallback. */ }
  };
  const keyboard = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key === "Enter" || event.key === " ") suppressClick.current = false;
    if (gesture.current) return;
    if (event.key === "Home") { event.preventDefault(); reset(); return; }
    const [vertical, horizontal] = corner.current.split("-");
    const next: Record<string, Corner> = {
      ArrowLeft: `${vertical}-left` as Corner,
      ArrowRight: `${vertical}-right` as Corner,
      ArrowUp: `top-${horizontal}` as Corner,
      ArrowDown: `bottom-${horizontal}` as Corner,
    };
    if (!next[event.key]) return;
    event.preventDefault();
    onStart();
    corner.current = next[event.key];
    saveCorner(corner.current);
    layout();
  };
  return {
    dragging,
    isDragging: () => gesture.current !== null,
    suppressesHover: () => suppressHover.current,
    start, keyboard, reset,
    cancel: () => finish(false),
    consumeClick: () => {
      const suppressed = suppressClick.current;
      suppressClick.current = false;
      return suppressed;
    },
  };
}
