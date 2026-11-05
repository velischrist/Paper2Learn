import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { retryMessage, sendMessage, Session } from "../api";
import ArtifactCard from "./ArtifactCard";
import MessageText from "./MessageText";

const SLOW_REPLY_MS = 10_000;
const SUGGESTIONS = ["Show me visually", "Quiz me", "Explain more simply"];

type Props = {
  session: Session;
  onSessionChange: (session: Session) => void;
  onOpenSource: (passageId: string) => void;
  onOpenArtifact: (id: string) => void;
  /** The artifact showing in the panel, if any. */
  shownArtifact: string | null;
};

export default function TeacherChat({
  session,
  onSessionChange,
  onOpenSource,
  onOpenArtifact,
  shownArtifact,
}: Props) {
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  const log = useRef<HTMLDivElement>(null);
  // Kept until the server confirms, so resending after a lost response is harmless.
  const requestId = useRef<string | null>(null);

  const thinking = session.chat_status === "thinking";
  const [slow, setSlow] = useState(false);
  const failed = session.chat_status === "failed" || session.chat_status === "interrupted";

  // Show the start of the newest message, so that long replies read from the top.
  useEffect(() => {
    const newest = log.current?.querySelector<HTMLElement>(".message:last-of-type");
    const bottom = log.current?.scrollHeight ?? 0;
    const lastIsTeacher = session.messages.at(-1)?.role === "teacher";
    log.current?.scrollTo({ top: lastIsTeacher && newest ? newest.offsetTop : bottom });
  }, [session.messages.length, session.chat_status]);

  useEffect(() => {
    setSlow(false);
    if (!thinking) return;
    const timer = window.setTimeout(() => setSlow(true), SLOW_REPLY_MS);
    return () => window.clearTimeout(timer);
  }, [thinking]);

  const send = async (content: string, fromDraft: boolean) => {
    if (!content || thinking || sending) return;

    requestId.current ??= crypto.randomUUID();
    setSending(true);
    setSendError(null);
    try {
      onSessionChange(await sendMessage(session.id, content, requestId.current));
      requestId.current = null;
      if (fromDraft) setDraft("");
    } catch (error) {
      setSendError((error as Error).message);
    } finally {
      setSending(false);
    }
  };

  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    send(draft.trim(), true);
  };

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
  };

  const retry = async () => {
    setSendError(null);
    try {
      onSessionChange(await retryMessage(session.id));
    } catch (error) {
      setSendError((error as Error).message);
    }
  };

  return (
    <section className="teacher" aria-label="Teacher chat">
      <div className="chat-log" ref={log} role="log" aria-live="polite">
        <div className="chat-thread">
          {session.messages.length === 0 && (
            <div className="chat-empty">
              <h2>What would you like to understand?</h2>
              <p className="muted">
                Ask anything about this paper. Answers link to their sources, and the teacher can
                make visuals and quizzes for you.
              </p>
            </div>
          )}
          {session.messages.map((message) =>
            message.role === "user" ? (
              <div key={message.id} className="message user">
                {message.content}
              </div>
            ) : (
              <div key={message.id} className="message teacher-message">
                <MessageText text={message.content} onOpenSource={onOpenSource} />
                {session.visuals
                  .filter((visual) => visual.message_id === message.id)
                  .map((visual) => (
                    <ArtifactCard
                      key={visual.id}
                      kind="Visual"
                      title={visual.title}
                      shown={visual.id === shownArtifact}
                      onOpen={() => onOpenArtifact(visual.id)}
                    />
                  ))}
                {session.quizzes
                  .filter((quiz) => quiz.message_id === message.id)
                  .map((quiz) => (
                    <ArtifactCard
                      key={quiz.id}
                      kind="Quiz"
                      title={quiz.title}
                      shown={quiz.id === shownArtifact}
                      onOpen={() => onOpenArtifact(quiz.id)}
                    />
                  ))}
              </div>
            ),
          )}
          {thinking && (
          <p className="muted">
            {slow ? "Still working. A new visual can take up to a minute." : "Working on it…"}
          </p>
        )}
          {failed && (
            <div className="chat-error" role="alert">
              <p className="error">{session.chat_error}</p>
              <button onClick={retry}>Try again</button>
            </div>
          )}
        </div>
      </div>

      <form className="chat-form" onSubmit={submit}>
        <div className="suggestions">
          {SUGGESTIONS.map((suggestion) => (
            <button
              key={suggestion}
              type="button"
              disabled={thinking || sending}
              onClick={() => {
                requestId.current = null;
                send(suggestion, false);
              }}
            >
              {suggestion}
            </button>
          ))}
        </div>
        <label className="visually-hidden" htmlFor="chat-input">
          Message the teacher
        </label>
        <div className="composer">
          <textarea
            id="chat-input"
            rows={2}
            maxLength={4000}
            placeholder="Ask about this paper…"
            value={draft}
            onChange={(event) => {
              requestId.current = null; // Edited text is a new message.
              setDraft(event.target.value);
            }}
            onKeyDown={onKeyDown}
          />
          <button className="primary" type="submit" disabled={!draft.trim() || thinking || sending}>
            Send
          </button>
        </div>
        {sendError && (
          <p className="error" role="alert">
            {sendError}
          </p>
        )}
      </form>
    </section>
  );
}
