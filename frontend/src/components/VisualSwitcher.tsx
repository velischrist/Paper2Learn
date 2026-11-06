import { KeyboardEvent, useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import SafeMarkdown from "./SafeMarkdown";
import "./visual-switcher.css";

type Props = {
  items: Array<{ id: string; title: string; description?: string }>;
  selected: string;
  onSelect: (id: string) => void;
  enabled: boolean;
};

const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(value, max));

export default function VisualSwitcher({ items, selected, onSelect, enabled }: Props) {
  const [open, setOpen] = useState(false);
  const [focused, setFocused] = useState(selected);
  const navigation = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const shield = useRef<HTMLButtonElement>(null);
  const tabCloseFrame = useRef<number | null>(null);
  const previousSelection = useRef(selected);
  const menuId = `visual-browser-${useId()}`;
  const index = Math.max(0, items.findIndex((item) => item.id === selected));
  const visible = open && enabled && items.length > 1;

  const close = useCallback((restoreFocus = false) => {
    setOpen(false);
    if (restoreFocus) trigger.current?.focus({ preventScroll: true });
  }, []);

  useEffect(() => () => {
    if (tabCloseFrame.current !== null) cancelAnimationFrame(tabCloseFrame.current);
  }, []);

  useEffect(() => {
    if (!enabled || items.length < 2) close();
  }, [enabled, items.length, close]);
  useEffect(() => {
    if (previousSelection.current !== selected) close();
    previousSelection.current = selected;
  }, [selected, close]);

  const place = useCallback(() => {
    const nav = navigation.current;
    const list = menu.current;
    const button = trigger.current;
    const group = nav?.closest<HTMLElement>(".artifact-group");
    const pane = nav?.closest<HTMLElement>(".artifact-pane");
    if (!nav || !list || !button || !group || !pane) return;
    const groupBounds = group.getBoundingClientRect();
    const paneBounds = pane.getBoundingClientRect();
    const bounds = {
      left: Math.max(0, groupBounds.left, paneBounds.left + pane.clientLeft) + 8,
      right: Math.min(window.innerWidth, groupBounds.right, paneBounds.left + pane.clientLeft + pane.clientWidth) - 8,
      top: Math.max(0, groupBounds.top, paneBounds.top + pane.clientTop) + 8,
      bottom: Math.min(window.innerHeight, groupBounds.bottom, paneBounds.top + pane.clientTop + pane.clientHeight) - 8,
    };
    const anchor = button.getBoundingClientRect();
    if (bounds.right <= bounds.left || bounds.bottom <= bounds.top
      || anchor.bottom < bounds.top || anchor.top > bounds.bottom) { close(); return; }
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
    const width = Math.min(26 * rem, bounds.right - bounds.left);
    const below = bounds.bottom - anchor.bottom - 6;
    const above = anchor.top - bounds.top - 6;
    const side = below >= Math.min(10 * rem, above) ? "below" : "above";
    list.style.width = `${width}px`;
    list.style.maxHeight = `${Math.max(0, Math.min(26 * rem, side === "below" ? below : above))}px`;
    const origin = nav.getBoundingClientRect();
    const left = clamp(anchor.left, bounds.left, bounds.right - width);
    const top = side === "below" ? anchor.bottom + 6 : anchor.top - 6 - list.offsetHeight;
    Object.assign(list.style, { left: `${left - origin.left}px`, top: `${top - origin.top}px` });
    list.dataset.placement = side;
  }, [close]);

  const focusRow = useCallback((id: string) => {
    const list = menu.current;
    const row = [...(list?.querySelectorAll<HTMLButtonElement>("[data-visual-id]") ?? [])]
      .find((button) => button.dataset.visualId === id);
    if (!row || !list) return;
    setFocused(id);
    row.focus({ preventScroll: true });
    const bounds = list.getBoundingClientRect();
    const target = row.getBoundingClientRect();
    const top = bounds.top + list.clientTop + 4;
    const bottom = bounds.top + list.clientTop + list.clientHeight - 4;
    const delta = target.height > bottom - top || target.top < top ? target.top - top
      : target.bottom > bottom ? target.bottom - bottom : 0;
    if (delta) list.scrollTop += delta;
  }, []);

  // Opening is the only time we initialize row focus. Polling creates fresh item
  // objects, so array identity must never restart this effect or steal focus.
  const initialFocus = useRef(selected);
  useLayoutEffect(() => {
    if (!visible) return;
    place();
    focusRow(initialFocus.current);
    const nav = navigation.current;
    const group = nav?.closest<HTMLElement>(".artifact-group");
    const pane = nav?.closest<HTMLElement>(".artifact-pane");
    const observer = new ResizeObserver(place);
    if (group) observer.observe(group);
    if (pane) observer.observe(pane);
    if (nav) observer.observe(nav);
    if (menu.current) observer.observe(menu.current);
    const outside = (event: PointerEvent) => {
      const target = event.target as Node;
      if (!nav?.contains(target) && !shield.current?.contains(target)) close();
    };
    const scroll = (event: Event) => {
      if (!menu.current?.contains(event.target as Node)) place();
    };
    document.addEventListener("pointerdown", outside, true);
    pane?.addEventListener("scroll", scroll, true);
    window.addEventListener("resize", place);
    return () => {
      observer.disconnect();
      document.removeEventListener("pointerdown", outside, true);
      pane?.removeEventListener("scroll", scroll, true);
      window.removeEventListener("resize", place);
    };
  }, [visible, place, focusRow, close]);

  const keyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const current = items.findIndex((item) => item.id === focused);
    const destinations: Record<string, number> = {
      ArrowDown: Math.min(items.length - 1, current + 1),
      ArrowUp: Math.max(0, current - 1),
      Home: 0,
      End: items.length - 1,
    };
    if (event.key === "Tab") {
      // Let the browser place focus before removing its currently focused row.
      if (tabCloseFrame.current !== null) cancelAnimationFrame(tabCloseFrame.current);
      tabCloseFrame.current = requestAnimationFrame(() => {
        tabCloseFrame.current = null;
        close();
      });
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      close(true);
    } else if (destinations[event.key] !== undefined) {
      event.preventDefault();
      event.stopPropagation();
      focusRow(items[destinations[event.key]].id);
    }
  };

  if (items.length < 2) return null;
  const adjacent = (nextIndex: number) => {
    close();
    onSelect(items[nextIndex].id);
  };

  return (
    <>
      <div className="visual-switcher" ref={navigation}>
        <div className="visual-navigation" role="group" aria-label="Visual navigation">
          <button type="button" className="visual-step" aria-label="Previous visual" title="Previous visual"
            disabled={!enabled || index === items.length - 1} onClick={() => adjacent(index + 1)}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14 6-6 6 6 6" /></svg>
          </button>
          <span className="visual-position" aria-live="polite" aria-atomic="true">
            Visual {items.length - index} of {items.length}
          </span>
          <button type="button" className="visual-step" aria-label="Next visual" title="Next visual"
            disabled={!enabled || index === 0} onClick={() => adjacent(index - 1)}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m10 6 6 6-6 6" /></svg>
          </button>
          <button type="button" className="visual-browse" ref={trigger} disabled={!enabled}
            aria-haspopup="menu" aria-expanded={visible} aria-controls={visible ? menuId : undefined}
            onClick={() => {
              if (visible) close();
              else { initialFocus.current = items[index].id; setFocused(items[index].id); setOpen(true); }
            }}>
            Browse visuals
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
          </button>
        </div>
        {visible && (
          <div className="visual-browser" id={menuId} ref={menu} role="menu" aria-label="Browse visuals"
            onKeyDown={keyDown}
            onBlur={(event) => {
              // Pointer focus reaches the trigger before its click toggles open.
              if (event.relatedTarget !== trigger.current
                && !event.currentTarget.contains(event.relatedTarget)) close();
            }}>
            {items.map((item, itemIndex) => (
              <button type="button" key={item.id} className="visual-option" role="menuitemradio"
                aria-checked={item.id === selected} aria-label={`Visual ${items.length - itemIndex}: ${item.title}`}
                data-visual-id={item.id} tabIndex={item.id === focused ? 0 : -1}
                onFocus={() => setFocused(item.id)}
                onClick={() => { close(true); onSelect(item.id); }}>
                <span className="visual-option-number" aria-hidden="true">{items.length - itemIndex}</span>
                <span className="visual-option-body">
                  <span className="visual-option-title">{item.title}</span>
                  {itemIndex === 0 && <span className="visual-newest">Newest</span>}
                  {item.description && (
                    <span className="visual-option-description">
                      <SafeMarkdown text={item.description} inline interactive={false} />
                    </span>
                  )}
                </span>
                <span className="visual-option-check" aria-hidden="true">
                  {item.id === selected && <svg viewBox="0 0 24 24"><path d="m5 12 4 4L19 6" /></svg>}
                </span>
              </button>
            ))}
          </div>
        )}
      </div>
      {visible && (
        <button type="button" ref={shield} className="visual-browser-dismiss" tabIndex={-1}
          aria-label="Close visual browser" onPointerDown={(event) => event.preventDefault()}
          onClick={() => close()} />
      )}
    </>
  );
}
