import {
  KeyboardEvent, PointerEvent as ReactPointerEvent, RefObject, useCallback,
  useEffect, useLayoutEffect, useRef, useState,
} from "react";
import { createPortal } from "react-dom";
import "./workspace-splitter.css";

const DESKTOP = "(min-width: 861px)";
const STORAGE_KEY = "paper2learn.workspace.panelRatio";
const MIN_CHAT = 320;
const MIN_ARTIFACT = 360;

function readPreference(): number | null {
  try {
    const value = Number(window.localStorage.getItem(STORAGE_KEY));
    return Number.isFinite(value) && value > 0 && value < 1 ? value : null;
  } catch {
    return null;
  }
}

function savePreference(ratio: number | null) {
  try {
    if (ratio === null) window.localStorage.removeItem(STORAGE_KEY);
    else window.localStorage.setItem(STORAGE_KEY, String(ratio));
  } catch {
    // Resizing still works when browser storage is unavailable.
  }
}

function bounds(width: number) {
  const scale = Math.min(1, width / (MIN_CHAT + MIN_ARTIFACT));
  return { min: MIN_ARTIFACT * scale, max: width - MIN_CHAT * scale };
}

function clamp(value: number, minimum: number, maximum: number) {
  return Math.max(minimum, Math.min(value, maximum));
}

type Metrics = { width: number; panel: number; min: number; max: number };
type Drag = {
  pointerId: number;
  initialRatio: number | null;
  handle: HTMLDivElement;
  workspace: HTMLElement;
};

type Props = { workspaceRef: RefObject<HTMLElement>; enabled: boolean };

export default function WorkspaceSplitter({ workspaceRef, enabled }: Props) {
  const [initialRatio] = useState(readPreference);
  const preferredRatio = useRef(initialRatio);
  const [desktop, setDesktop] = useState(() => window.matchMedia(DESKTOP).matches);
  const [metrics, setMetrics] = useState<Metrics>({ width: 0, panel: 0, min: 0, max: 0 });
  const [dragging, setDragging] = useState(false);
  const drag = useRef<Drag | null>(null);
  const handle = useRef<HTMLDivElement>(null);

  const applyWidth = useCallback(() => {
    const workspace = workspaceRef.current;
    if (!workspace) return;
    const width = workspace.getBoundingClientRect().width;
    if (width <= 0) return;
    const { min, max } = bounds(width);
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
    // Match the original clamp(26rem, 46%, 56rem) until the learner chooses a split.
    const defaultWidth = clamp(width * 0.46, 26 * rem, 56 * rem);
    const panel = clamp(preferredRatio.current === null
      ? defaultWidth : width * preferredRatio.current, min, max);
    workspace.style.setProperty("--panel-width", `${panel}px`);
    setMetrics((current) => current.width === width && current.panel === panel
      && current.min === min && current.max === max ? current : { width, panel, min, max });
  }, [workspaceRef]);

  const finishDrag = useCallback((commit: boolean, updateView = true) => {
    const current = drag.current;
    if (!current) return;
    drag.current = null;
    if (!commit) preferredRatio.current = current.initialRatio;
    else savePreference(preferredRatio.current);
    current.workspace.classList.remove("is-resizing");
    document.body.classList.remove("workspace-resizing");
    try {
      if (current.handle.hasPointerCapture(current.pointerId)) {
        current.handle.releasePointerCapture(current.pointerId);
      }
    } catch {
      // A cancelled pointer or an unmounted handle may already have lost capture.
    }
    if (updateView) {
      applyWidth();
      setDragging(false);
    }
  }, [applyWidth]);

  const moveTo = useCallback((clientX: number) => {
    const workspace = workspaceRef.current;
    if (!workspace) return;
    const rect = workspace.getBoundingClientRect();
    if (rect.width <= 0) return;
    const { min, max } = bounds(rect.width);
    preferredRatio.current = clamp(rect.right - clientX, min, max) / rect.width;
    applyWidth();
  }, [applyWidth, workspaceRef]);

  useLayoutEffect(() => {
    const workspace = workspaceRef.current;
    if (!workspace) return;
    let previousWidth = workspace.getBoundingClientRect().width;
    applyWidth();
    const observer = new ResizeObserver(() => {
      const width = workspace.getBoundingClientRect().width;
      if (width !== previousWidth) finishDrag(false);
      previousWidth = width;
      applyWidth();
    });
    observer.observe(workspace);
    const media = window.matchMedia(DESKTOP);
    const onBreakpoint = () => {
      if (!media.matches) finishDrag(false);
      setDesktop(media.matches);
    };
    media.addEventListener("change", onBreakpoint);
    return () => {
      observer.disconnect();
      media.removeEventListener("change", onBreakpoint);
    };
  }, [applyWidth, finishDrag, workspaceRef]);

  useLayoutEffect(() => {
    if (!enabled || !desktop) finishDrag(false);
  }, [enabled, desktop, finishDrag]);

  useEffect(() => {
    const move = (event: PointerEvent) => {
      if (drag.current?.pointerId === event.pointerId) moveTo(event.clientX);
    };
    const up = (event: PointerEvent) => {
      if (drag.current?.pointerId !== event.pointerId) return;
      moveTo(event.clientX);
      finishDrag(true);
    };
    const cancel = (event: PointerEvent) => {
      if (drag.current?.pointerId === event.pointerId) finishDrag(false);
    };
    const blur = () => finishDrag(false);
    const escape = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape" && drag.current) {
        event.preventDefault();
        finishDrag(false);
        handle.current?.focus({ preventScroll: true });
      }
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
    window.addEventListener("blur", blur);
    window.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("blur", blur);
      window.removeEventListener("keydown", escape);
      finishDrag(false, false);
    };
  }, [finishDrag, moveTo]);

  const available = enabled && desktop && metrics.width > 0;

  const startDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    const workspace = workspaceRef.current;
    if (!available || !workspace || event.button !== 0 || !event.isPrimary || drag.current) return;
    event.preventDefault();
    event.currentTarget.focus({ preventScroll: true });
    drag.current = {
      pointerId: event.pointerId, initialRatio: preferredRatio.current,
      handle: event.currentTarget, workspace,
    };
    workspace.classList.add("is-resizing");
    document.body.classList.add("workspace-resizing");
    setDragging(true);
    try {
      event.currentTarget.setPointerCapture(event.pointerId);
    } catch {
      // Window listeners and the drag shield also cover browsers losing capture.
    }
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!available || drag.current) return;
    const step = event.shiftKey ? 64 : 24;
    let panel: number;
    if (event.key === "ArrowLeft") panel = metrics.panel + step;
    else if (event.key === "ArrowRight") panel = metrics.panel - step;
    else if (event.key === "Home") panel = metrics.max;
    else if (event.key === "End") panel = metrics.min;
    else return;
    event.preventDefault();
    preferredRatio.current = clamp(panel, metrics.min, metrics.max) / metrics.width;
    applyWidth();
    savePreference(preferredRatio.current);
  };

  const reset = () => {
    if (!available) return;
    finishDrag(false);
    preferredRatio.current = null;
    savePreference(null);
    applyWidth();
  };

  const chatPercent = metrics.width ? Math.round((metrics.width - metrics.panel) / metrics.width * 100) : 0;
  return (
    <>
      <div
        ref={handle}
        className="workspace-splitter"
        role="separator"
        aria-label="Resize chat and learning panel"
        aria-orientation="vertical"
        aria-controls="teacher-chat artifact-panel"
        aria-valuenow={chatPercent}
        aria-valuemin={metrics.width ? Math.round((metrics.width - metrics.max) / metrics.width * 100) : 0}
        aria-valuemax={metrics.width ? Math.round((metrics.width - metrics.min) / metrics.width * 100) : 100}
        aria-valuetext={`Chat ${chatPercent}%, learning panel ${100 - chatPercent}%`}
        aria-describedby="workspace-splitter-help"
        tabIndex={available ? 0 : -1}
        hidden={!available}
        title="Drag to resize. Double-click to reset."
        onPointerDown={startDrag}
        onLostPointerCapture={() => finishDrag(false)}
        onKeyDown={onKeyDown}
        onDoubleClick={reset}
      >
        <span id="workspace-splitter-help" className="visually-hidden">
          Use Left and Right arrows to resize. Home and End move to the limits.
          Double-click to restore the default width.
        </span>
      </div>
      {dragging && createPortal(
        <div className="workspace-resize-shield" aria-hidden="true" />,
        document.body,
      )}
    </>
  );
}
