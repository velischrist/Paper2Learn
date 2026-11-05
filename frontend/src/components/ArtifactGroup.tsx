import { ReactNode, useRef } from "react";

export type GroupItem = { id: string; title: string; content: ReactNode };

type Props = {
  label: string;
  empty: string;
  items: GroupItem[];
  selected: string | undefined;
  onSelect: (id: string) => void;
};

/** One tab's worth of artifacts, shown one at a time, newest first in the picker. */
export default function ArtifactGroup({ label, empty, items, selected, onSelect }: Props) {
  // An item mounts when first shown and then stays, so that switching away doesn't
  // reset a running visual or a quiz in progress.
  const opened = useRef(new Set<string>());
  if (selected) opened.current.add(selected);

  if (items.length === 0) return <p className="group-empty">{empty}</p>;

  return (
    <div className="artifact-group">
      {items.length > 1 && (
        <div className="group-picker">
          <select
            aria-label={label}
            value={selected}
            onChange={(event) => onSelect(event.target.value)}
          >
            {items.map((item) => (
              <option key={item.id} value={item.id}>
                {item.title}
              </option>
            ))}
          </select>
        </div>
      )}
      <div className="group-items">
        {items
          .filter((item) => opened.current.has(item.id))
          .map((item) => (
            <div
              key={item.id}
              className={item.id === selected ? "group-item active" : "group-item"}
            >
              {item.content}
            </div>
          ))}
      </div>
    </div>
  );
}
