import { useCallback, useEffect, useState } from "react";
import { getSession, NotFoundError, retrySession, Session } from "./api";
import GlossaryPopover from "./components/GlossaryPopover";
import GuideView from "./components/GuideView";
import SourceViewer from "./components/SourceViewer";
import UploadForm from "./components/UploadForm";

const POLL_MS = 1000;

function sessionIdFromUrl() {
  return new URLSearchParams(window.location.search).get("session");
}

export default function App() {
  const [sessionId, setSessionId] = useState(sessionIdFromUrl);
  const [session, setSession] = useState<Session | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [openSource, setOpenSource] = useState<string | null>(null);

  const showSession = useCallback((next: Session) => {
    window.history.pushState(null, "", `?session=${next.id}`);
    setSessionId(next.id);
    setSession(next);
  }, []);

  const startOver = () => {
    window.history.pushState(null, "", window.location.pathname);
    setSessionId(null);
    setSession(null);
    setLoadError(null);
  };

  useEffect(() => {
    const onPopState = () => {
      setSession(null);
      setLoadError(null);
      setSessionId(sessionIdFromUrl());
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  // Load the session, and keep polling while the guide or a reply is being prepared.
  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;
    let timer: number | undefined;

    const load = async () => {
      try {
        const next = await getSession(sessionId);
        if (cancelled) return;
        setSession(next);
        setLoadError(null);
        if (next.status === "preparing" || next.chat_status === "thinking") {
          timer = window.setTimeout(load, POLL_MS);
        }
      } catch (error) {
        if (cancelled) return;
        if (error instanceof NotFoundError) {
          setLoadError("This session no longer exists.");
        } else {
          setLoadError("Lost contact with the server. Trying again…");
          timer = window.setTimeout(load, POLL_MS);
        }
      }
    };

    load();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [sessionId, session?.status, session?.chat_status]);

  const retry = async () => {
    if (!session) return;
    try {
      setSession(await retrySession(session.id));
    } catch (error) {
      setSession({ ...session, error: (error as Error).message });
    }
  };

  const guide = session?.guide ?? null;

  return (
    <div className="app">
      <header className="app-header">
        <button className="brand" onClick={startOver}>
          Paper2Learn
        </button>
        {guide && session && (
          <GlossaryPopover terms={guide.glossary} onOpenSource={setOpenSource} />
        )}
      </header>

      {session?.mock && (
        <p className="mock-banner" role="status">
          Mock mode: this content is fake and no model read the paper.
        </p>
      )}

      {!sessionId && <UploadForm onCreated={showSession} />}

      {sessionId && !session && (
        <main className="notice" role={loadError ? "alert" : "status"}>
          <p>{loadError ?? "Loading…"}</p>
          {loadError && <button onClick={startOver}>Upload a paper</button>}
        </main>
      )}

      {session?.status === "preparing" && (
        <main className="notice" role="status">
          <div className="spinner" aria-hidden="true" />
          <h1>Reading {session.filename}</h1>
          <p>Writing your guide. This usually takes a minute or two.</p>
          {loadError && <p className="muted">{loadError}</p>}
        </main>
      )}

      {(session?.status === "failed" || session?.status === "interrupted") && (
        <main className="notice" role="alert">
          <h1>The guide wasn’t finished</h1>
          <p>{session.error}</p>
          <div className="actions">
            <button className="primary" onClick={retry}>
              Try again
            </button>
            <button onClick={startOver}>Upload a different paper</button>
          </div>
        </main>
      )}

      {session?.status === "ready" && guide && (
        <GuideView
          guide={guide}
          session={session}
          onSessionChange={setSession}
          onOpenSource={setOpenSource}
        />
      )}

      {session && openSource && (
        <SourceViewer
          sessionId={session.id}
          passageId={openSource}
          onClose={() => setOpenSource(null)}
        />
      )}
    </div>
  );
}
