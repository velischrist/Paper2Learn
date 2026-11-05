import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { retryMessage, sendMessage, Session } from "../api";
import MessageText from "./MessageText";
import QuizCard from "./QuizCard";

const SUGGESTIONS = ["Show me visually", "Quiz me", "Explain more simply"];

type Props = {
  session: Session;
  onSessionChange: (session: Session) => void;
  onOpenSource: (passageId: string) => void;
};

export default function TeacherChat({ session, onSessionChange, onOpenSource }: Props) {
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  const log = useRef<HTMLDivElement>(null);
  // Kept until the server confirms, so resending after a lost response is harmless.
  const requestId = useRef<string | null>(null);

  const thinking = session.chat_status === "thinking";
  const failed = session.chat_status === "failed" || session.chat_status === "interrupted";

  // Show the start of the newest message, so that long replies read from the top.
  useEffect(() => {
    const newest = log.current?.querySelector<HTMLElement>(".message:last-of-type");
    const bottom = log.current?.scrollHeight ?? 0;
    const lastIsTeacher = session.messages.at(-1)?.role === "teacher";
    log.current?.scrollTo({ top: lastIsTeacher && newest ? newest.offsetTop : bottom });
  }, [session.messages.length, session.chat_status]);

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
    <aside className="teacher" aria-label="Teacher chat">
      <h2>Teacher</h2>

      <div className="chat-log" ref={log} role="log" aria-live="polite">
        {session.messages.length === 0 && (
          <p className="muted">Ask anything about this paper. Answers link to their sources.</p>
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
                  <button
                    key={visual.id}
                    className="visual-link"
                    onClick={() => document.getElementById(visual.id)?.scrollIntoView()}
                  >
                    View visual: {visual.title}
                  </button>
                ))}
              {session.quizzes
                .filter((quiz) => quiz.message_id === message.id)
                .map((quiz) => (
                  <QuizCard
                    key={quiz.id}
                    sessionId={session.id}
                    quiz={quiz}
                    onChange={(next) =>
                      onSessionChange({
                        ...session,
                        quizzes: session.quizzes.map((q) => (q.id === next.id ? next : q)),
                      })
                    }
                    onOpenSource={onOpenSource}
                  />
                ))}
            </div>
          ),
        )}
        {thinking && <p className="muted">Working on it…</p>}
        {failed && (
          <div className="chat-error" role="alert">
            <p className="error">{session.chat_error}</p>
            <button onClick={retry}>Try again</button>
          </div>
        )}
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
        {sendError && (
          <p className="error" role="alert">
            {sendError}
          </p>
        )}
        <button className="primary" type="submit" disabled={!draft.trim() || thinking || sending}>
          Send
        </button>
      </form>
    </aside>
  );
}
