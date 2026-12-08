import { useCallback, useEffect, useState } from "react";
import { getSession, NotFoundError, Quiz, retrySession, Session } from "./api";
import AppHeader from "./components/AppHeader";
import UploadForm from "./components/UploadForm";
import Workspace from "./components/Workspace";
import StudyTimer from "./components/StudyTimer";
import useStudyAccess from "./useStudyAccess";

const POLL_MS = 1000;

function sessionIdFromUrl() {
  return new URLSearchParams(window.location.search).get("session");
}

export default function App() {
  const [sessionId, setSessionId] = useState(sessionIdFromUrl);
  const [session, setSession] = useState<Session | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const access = useStudyAccess(sessionId);

  useEffect(() => {
    if (!access.status?.bound || !["expired", "finished"].includes(access.status.reason) || !access.returnUrl) return;
    // The workspace is already unmounted before returning to the postquiz.
    window.location.replace(access.returnUrl);
  }, [access.status?.reason, access.status?.bound, access.returnUrl]);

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
    if (!sessionId || !access.allowed) return;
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
  }, [sessionId, session?.status, session?.chat_status, access.allowed]);

  const retry = async () => {
    if (!session) return;
    try {
      setSession(await retrySession(session.id));
    } catch (error) {
      setSession({ ...session, error: (error as Error).message });
    }
  };

  // Based on the latest session, since a reply can arrive while an answer is in flight.
  const updateQuiz = useCallback((quiz: Quiz) => {
    setSession(
      (current) =>
        current && {
          ...current,
          quizzes: current.quizzes.map((other) => (other.id === quiz.id ? quiz : other)),
        },
    );
  }, []);

  if (sessionId && !access.allowed) {
    const reason = access.status?.reason;
    const ended = reason === "expired" || reason === "finished";
    return <main className="notice study-locked" role="status">
      <h1>{ended ? "Your learning time has ended." : reason === "not_started" ? "Start this session from the study." : "Checking your learning session…"}</h1>
      <p>{ended ? "The paper and learning tools are now closed. Returning to your questions…" : access.unavailable || reason === "unavailable" ? "We can’t confirm your learning time right now. Keep the launcher running; this page will check again automatically." : "Your paper will appear when the study confirms that learning has started."}</p>
      {access.returnUrl && <a href={access.returnUrl}>Return to study</a>}
    </main>;
  }

  const studyMode = Boolean(access.status?.bound);
  const onHome = studyMode && access.returnUrl ? () => window.location.assign(access.returnUrl!) : startOver;
  const content = session?.status === "ready" && session.guide ? (
      <Workspace
        key={session.id}
        guide={session.guide}
        session={session}
        onSessionChange={setSession}
        onQuizChange={updateQuiz}
        onHome={onHome}
        studyMode={studyMode}
      />
    ) : (
    <div className="app">
      <AppHeader mock={session?.mock} sessionId={session?.id} onHome={onHome} />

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
    </div>
  );
  return studyMode ? <div className="study-shell"><StudyTimer remaining={access.remaining} returnUrl={access.returnUrl} />{content}</div> : content;
}
