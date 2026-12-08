import { KeyboardEvent, ReactNode, useEffect, useRef } from "react";

export type ArtifactTab = {
  id: string;
  title: string;
  content: ReactNode;
  /** A learning tool's tab, which Delete hides. Its contents are kept. */
  closable?: boolean;
};

type Props = {
  tabs: ArtifactTab[];
  active: string;
  onSelect: (id: string) => void;
  onClose: () => void;
  focused: boolean;
  onToggleFocus: () => void;
  onHideTab?: (id: string) => void;
  /** A short message under the tabs, such as the Undo after hiding one. */
  notice?: ReactNode;
};

export default function ArtifactPanel({
  tabs,
  active,
  onSelect,
  onClose,
  focused,
  onToggleFocus,
  onHideTab,
  notice,
}: Props) {
  // A tab mounts when first opened and then stays, so that switching away doesn't
  // reset a running visual, the PDF, or a scroll position.
  const opened = useRef(new Set<string>());
  opened.current.add(active);

  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    list.current
      ?.querySelector('[aria-selected="true"]')
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [active, tabs.length]);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const index = tabs.findIndex((tab) => tab.id === active);
    if (event.key === "Delete" && tabs[index]?.closable && onHideTab) {
      event.preventDefault();
      onHideTab(tabs[index].id);
      return;
    }
    const targets: Record<string, number> = {
      ArrowRight: (index + 1) % tabs.length,
      ArrowLeft: (index - 1 + tabs.length) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    };
    const target = targets[event.key];
    if (target === undefined) return;
    event.preventDefault();
    onSelect(tabs[target].id);
    event.currentTarget.querySelectorAll<HTMLElement>('[role="tab"]')[target]?.focus();
  };

  return (
    <aside id="artifact-panel" className="artifact-panel" aria-label="Learning panel">
      <div className="artifact-bar">
        <div
          className="artifact-tabs"
          role="tablist"
          aria-label="Learning panel"
          onKeyDown={onKeyDown}
          ref={list}
        >
          {tabs.map((tab) => (
            <button
              key={tab.id}
              id={`tab-${tab.id}`}
              className="artifact-tab"
              role="tab"
              title={tab.closable && onHideTab ? `${tab.title} (Delete hides this tab)` : tab.title}
              aria-selected={tab.id === active}
              aria-controls={opened.current.has(tab.id) ? `pane-${tab.id}` : undefined}
              tabIndex={tab.id === active ? 0 : -1}
              onClick={() => onSelect(tab.id)}
            >
              {tab.title}
            </button>
          ))}
        </div>
        <button
          className="icon-button panel-focus"
          aria-label={focused ? "Exit focus" : "Focus learning panel"}
          aria-pressed={focused}
          title={focused ? "Return to chat and learning panel" : "Give the learning panel more room"}
          onClick={onToggleFocus}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d={focused ? "M4 9h5V4M20 9h-5V4M4 15h5v5M20 15h-5v5" : "M9 4H4v5M15 4h5v5M4 15v5h5M20 15v5h-5"} />
          </svg>
        </button>
        <button className="icon-button panel-close" aria-label="Close learning panel" onClick={onClose}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </div>

      {notice}
      <div className="artifact-panes">
        {tabs
          .filter((tab) => opened.current.has(tab.id))
          .map((tab) => (
            <div
              key={tab.id}
              id={`pane-${tab.id}`}
              className={tab.id === active ? "artifact-pane active" : "artifact-pane"}
              role="tabpanel"
              aria-labelledby={`tab-${tab.id}`}
            >
              {tab.content}
            </div>
          ))}
      </div>
    </aside>
  );
}
