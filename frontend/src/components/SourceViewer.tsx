import { useEffect, useRef, useState } from "react";
import { getSource, Passage } from "../api";

type Props = {
  sessionId: string;
  passageId: string;
  onClose: () => void;
  onOpenPage: (page: number) => void;
};

export default function SourceViewer({ sessionId, passageId, onClose, onOpenPage }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [passage, setPassage] = useState<Passage | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);

  useEffect(() => {
    let cancelled = false;
    setPassage(null);
    setError(null);
    getSource(sessionId, passageId)
      .then((next) => !cancelled && setPassage(next))
      .catch((failure: Error) => !cancelled && setError(failure.message));
    return () => {
      cancelled = true;
    };
  }, [sessionId, passageId]);

  return (
    <dialog
      ref={dialog}
      className="source-viewer"
      aria-labelledby="source-title"
      onClose={onClose}
      onClick={(event) => event.target === dialog.current && dialog.current.close()}
    >
      <div className="source-body">
        <h2 id="source-title">{passage ? `From PDF page ${passage.page}` : "Source passage"}</h2>
        {error && <p className="error">{error}</p>}
        {!error && !passage && <p className="muted">Loading…</p>}
        {passage && <blockquote>{passage.text}</blockquote>}
        <div className="source-actions">
          {passage && (
            <button
              className="primary"
              onClick={() => {
                dialog.current?.close();
                onOpenPage(passage.page);
              }}
            >
              Open page {passage.page} in Paper
            </button>
          )}
          <button onClick={() => dialog.current?.close()}>Close</button>
        </div>
      </div>
    </dialog>
  );
}
