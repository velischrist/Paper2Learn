import { useEffect, useRef, useState } from "react";
import { Preferences, PreferencesUpdate } from "../api";
import { THEMES, themeFor } from "../themes";
import { CATALOG } from "../tools/catalog";

type Props = {
  preferences: Preferences;
  /** Saves at once. Rejects with a message the dialog shows. */
  onChange: (update: PreferencesUpdate) => Promise<void>;
  onClose: () => void;
  /** Why the dialog opened, if not from a button, such as a hidden tool's card. */
  note?: string;
};

/** Choose which learning tools appear, and the color. Changes save immediately. */
export default function CustomizeDialog({ preferences, onChange, onClose, note }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [error, setError] = useState<string | null>(null);
  // Show each change at once, and send them one after another in order, so that quick
  // clicks never overwrite each other. The server's answer takes over when all are done.
  const [view, setView] = useState(preferences);
  const latest = useRef(preferences);
  latest.current = preferences;
  const pending = useRef(0);
  const queue = useRef(Promise.resolve());

  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);

  useEffect(() => {
    if (pending.current === 0) setView(preferences);
  }, [preferences]);

  const save = (next: Preferences, update: PreferencesUpdate) => {
    setView(next);
    setError(null);
    pending.current += 1;
    queue.current = queue.current
      .then(() => onChange(update))
      .catch((failure: Error) => {
        setError(failure.message);
        setView(latest.current);
      })
      .finally(() => {
        pending.current -= 1;
      });
  };

  const toggle = (id: string, shown: boolean) => {
    const tools = shown ? [...view.tools, id] : view.tools.filter((tool) => tool !== id);
    save({ ...view, tools }, { tools });
  };

  return (
    <dialog
      ref={dialog}
      className="customize"
      aria-labelledby="customize-title"
      onClose={onClose}
      onClick={(event) => event.target === dialog.current && dialog.current.close()}
    >
      <div className="customize-body">
        <h2 id="customize-title">Your learning tools</h2>
        <p className="muted">
          Choose which tools the teacher offers and the panel shows. Only you can add a tool.
          Hiding one keeps everything you made with it.
        </p>
        {note && <p className="customize-note" role="status">{note}</p>}
        <fieldset className="tool-options">
          <legend className="visually-hidden">Learning tools</legend>
          {CATALOG.map((entry) => {
            const shown = view.tools.includes(entry.id);
            const reason = view.reasons[entry.id];
            const picked = view.initial_tools.includes(entry.id) && view.initial_tools.length < CATALOG.length;
            return (
              <label key={entry.id} className="tool-option">
                <input
                  type="checkbox"
                  checked={shown}
                  onChange={(event) => toggle(entry.id, event.target.checked)}
                />
                <span>
                  <strong>{entry.label}</strong>
                  {picked && <span className="tag">Picked for you</span>}
                  <span className="tool-blurb">{entry.blurb}</span>
                  {reason && <span className="tool-reason">{reason}</span>}
                </span>
              </label>
            );
          })}
        </fieldset>

        <fieldset className="theme-options">
          <legend>Color</legend>
          <div className="swatches">
            {THEMES.map((theme) => (
              <label key={theme.id} className="swatch-option">
                <input
                  type="radio"
                  name="theme"
                  value={theme.id}
                  checked={view.theme === theme.id}
                  onChange={() => save({ ...view, theme: theme.id }, { theme: theme.id })}
                />
                <span className="swatch" style={{ background: theme.accent }} aria-hidden="true" />
                <span>{theme.label}</span>
              </label>
            ))}
          </div>
          {view.initial_theme !== "blue" && (
            <p className="theme-note">
              {themeFor(view.initial_theme).label} was chosen for you
              {view.theme_reason ? `: ${view.theme_reason.replace(/\.$/, "")}.` : "."}
            </p>
          )}
        </fieldset>

        {error && <p className="error" role="alert">{error}</p>}
        <div className="customize-actions">
          <button className="primary" onClick={() => dialog.current?.close()}>
            Done
          </button>
        </div>
      </div>
    </dialog>
  );
}
