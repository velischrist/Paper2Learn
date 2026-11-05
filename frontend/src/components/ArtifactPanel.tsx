import { KeyboardEvent, ReactNode, useEffect, useRef } from "react";

export type ArtifactTab = { id: string; title: string; content: ReactNode };

type Props = {
  tabs: ArtifactTab[];
  active: string;
  onSelect: (id: string) => void;
  onClose: () => void;
};

export default function ArtifactPanel({ tabs, active, onSelect, onClose }: Props) {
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
    (event.currentTarget.children[target] as HTMLElement).focus();
  };

  return (
    <aside className="artifact-panel" aria-label="Artifacts">
      <div className="artifact-bar">
        <div
          className="artifact-tabs"
          role="tablist"
          aria-label="Artifacts"
          onKeyDown={onKeyDown}
          ref={list}
        >
          {tabs.map((tab) => (
            <button
              key={tab.id}
              id={`tab-${tab.id}`}
              className="artifact-tab"
              role="tab"
              title={tab.title}
              aria-selected={tab.id === active}
              aria-controls={opened.current.has(tab.id) ? `pane-${tab.id}` : undefined}
              tabIndex={tab.id === active ? 0 : -1}
              onClick={() => onSelect(tab.id)}
            >
              {tab.title}
            </button>
          ))}
        </div>
        <button className="icon-button panel-close" aria-label="Close artifacts" onClick={onClose}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </div>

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
