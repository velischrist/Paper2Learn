import { ReactNode, useRef } from "react";
import SafeMarkdown from "./SafeMarkdown";

export type GroupItem = { id: string; title: string; description?: string; content: ReactNode };

type Props = {
  label: string;
  empty: string;
  items: GroupItem[];
  selected: string | undefined;
  onSelect: (id: string) => void;
  renderNavigation?: (current: GroupItem) => ReactNode;
};

/** One tab's worth of artifacts, shown one at a time, newest first in the picker. */
export default function ArtifactGroup({ label, empty, items, selected, onSelect, renderNavigation }: Props) {
  // An item mounts when first shown and then stays, so that switching away doesn't
  // reset a running visual or a quiz in progress.
  const opened = useRef(new Set<string>());
  if (items.length === 0) return <p className="group-empty">{empty}</p>;
  const current = items.find((item) => item.id === selected) ?? items[0];
  opened.current.add(current.id);
  const hasNavigation = items.length > 1 && Boolean(renderNavigation);

  return (
    <div className="artifact-group">
      <div className={`artifact-heading${hasNavigation ? " has-navigation" : ""}`}>
        <div className="artifact-title-row">
          {items.length > 1 && !renderNavigation ? (
            <select
              aria-label={label}
              value={current.id}
              onChange={(event) => onSelect(event.target.value)}
            >
              {items.map((item) => (
                <option key={item.id} value={item.id}>{item.title}</option>
              ))}
            </select>
          ) : <h2>{current.title}</h2>}
          {items.length > 1 && !renderNavigation && <span className="artifact-count">{items.length} saved</span>}
        </div>
        {hasNavigation && renderNavigation?.(current)}
        {current.description && (
          <p className="artifact-description"><SafeMarkdown text={current.description} inline /></p>
        )}
      </div>
      <div className="group-items">
        {items
          .filter((item) => opened.current.has(item.id))
          .map((item) => (
            <div
              key={item.id}
              className={item.id === current.id ? "group-item active" : "group-item"}
            >
              {item.content}
            </div>
          ))}
      </div>
    </div>
  );
}
