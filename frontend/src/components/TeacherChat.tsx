import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { MessageContext, retryMessage, sendMessage, Session } from "../api";
import { CATALOG, CatalogEntry } from "../tools/catalog";
import { toolFor } from "../tools/registry";
import ArtifactCard from "./ArtifactCard";
import MessageText from "./MessageText";

const SLOW_REPLY_MS = 10_000;
const INTRO_MESSAGE = "Walk me through the main idea of this paper.";

type PendingMessage = {
  requestId: string;
  content: string;
  context: MessageContext | null;
  fromDraft: boolean;
};

/**
 * The start of the guide's summary, so the welcome teases it rather than repeating it:
 * the first sentence, plus the second when the first is short and both still fit.
 */
const SHORT_LEAD = 110;
const MAX_LEAD = 230;

function lead(text: string) {
  const sentences = text.match(/.{40,}?[.!?](?=\s|$)/g)?.map((sentence) => sentence.trim()) ?? [];
  if (sentences.length === 0) return excerpt(text);
  const [first, second] = sentences;
  const both = second && `${first} ${second}`;
  return excerpt(both && first.length < SHORT_LEAD && both.length <= MAX_LEAD ? both : first);
}

function excerpt(text: string) {
  if (text.length <= 280) return text;
  const end = text.lastIndexOf(" ", 280);
  return `${text.slice(0, end > 140 ? end : 280).trimEnd()}…`;
}

type Props = {
  session: Session;
  onSessionChange: (session: Session) => void;
  onOpenSource: (passageId: string) => void;
  onOpenArtifact: (id: string) => void;
  /** The artifact showing in the panel, if any. */
  shownArtifact: string | null;
  context: MessageContext | null;
  onClearContext: () => void;
  /** The learner's tools, best fit first (src/tools/catalog.ts). */
  tools: CatalogEntry[];
  onCustomize: () => void;
};

export default function TeacherChat({
  session,
  onSessionChange,
  onOpenSource,
  onOpenArtifact,
  shownArtifact,
  context,
  onClearContext,
  tools,
  onCustomize,
}: Props) {
  // One button per tool the learner has; the text is sent to the teacher.
  const suggestions = tools.map((tool) => tool.suggestion);
  const { preferences } = session;
  const picked = preferences.initial_tools.length < CATALOG.length
    && [...preferences.tools].sort().join() === [...preferences.initial_tools].sort().join();
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  const [toolsOpen, setToolsOpen] = useState(false);
  const learningTools = useRef<HTMLDivElement>(null);
  const toolsToggle = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  // Freeze the entire request until confirmation. Selecting another artifact must
  // not change a resend after the server accepted a request but its response was lost.
  const pending = useRef<PendingMessage | null>(null);

  const thinking = session.chat_status === "thinking";
  const [slow, setSlow] = useState(false);
  const failed = session.chat_status === "failed" || session.chat_status === "interrupted";
  const started = session.messages.length > 0;
  const lastUserMessage = [...session.messages]
    .reverse()
    .find((message) => message.role === "user");
  const walkthroughFinished = lastUserMessage?.content === INTRO_MESSAGE
    && session.messages.at(-1)?.role === "teacher";
  const retrying = sendError ? pending.current : null;
  const inFlight = sending || sendError ? pending.current : null;
  const displayedContext = inFlight ? inFlight.context : context;

  // Show the start of the newest message, so that long replies read from the top.
  useEffect(() => {
    const messages = log.current?.querySelectorAll<HTMLElement>(".message");
    const newest = messages?.item(messages.length - 1);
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

  useEffect(() => {
    if (!toolsOpen) return;
    const onPointerDown = (event: PointerEvent) => {
      if (!learningTools.current?.contains(event.target as Node)) setToolsOpen(false);
    };
    const onEscape = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape" && !document.querySelector("dialog[open]")) {
        setToolsOpen(false);
        toolsToggle.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onEscape);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onEscape);
    };
  }, [toolsOpen]);

  const send = async (
    content: string,
    fromDraft: boolean,
    selectedContext: MessageContext | null = displayedContext,
  ) => {
    if (!content || thinking || sending) return;

    const sameRequest = pending.current?.content === content
      && pending.current.fromDraft === fromDraft;
    const attempt = sameRequest && pending.current
      ? pending.current
      : { requestId: crypto.randomUUID(), content, context: selectedContext, fromDraft };
    pending.current = attempt;
    setSending(true);
    setSendError(null);
    try {
      onSessionChange(await sendMessage(
        session.id, attempt.content, attempt.requestId, attempt.context,
      ));
      if (pending.current === attempt) pending.current = null;
      if (attempt.fromDraft) {
        setDraft((current) => current.trim() === attempt.content ? "" : current);
      }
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

  const clearContext = () => {
    // This explicit reset starts a new general question, rather than resending an
    // uncertain earlier request with a different payload under the same ID.
    pending.current = null;
    setSendError(null);
    onClearContext();
    input.current?.focus();
  };

  const suggestionButton = (suggestion: string) => (
    <button
      key={suggestion}
      type="button"
      disabled={thinking || sending || Boolean(retrying)}
      onClick={() => {
        setToolsOpen(false);
        input.current?.focus();
        send(suggestion, false);
      }}
    >
      {suggestion}
    </button>
  );

  return (
    <section id="teacher-chat" className="teacher" aria-label="Teacher chat">
      <div className="chat-log" ref={log} role="log" aria-live="polite">
        <div className="chat-thread">
          {session.messages.length === 0 && (
            <div className="chat-empty">
              <p className="eyebrow">Your paper, explained</p>
              <h2>{session.guide?.paper_title ?? session.filename}</h2>
              <p className="welcome-summary">
                {lead(session.guide?.summary[0]?.text
                  ?? session.guide?.learning_objectives[0]
                  ?? "Start with the big picture, then explore the details together.")}
              </p>
              <div className="welcome-actions">
                <button
                  type="button"
                  className="primary"
                  disabled={thinking || sending || Boolean(retrying)}
                  onClick={() => {
                    onClearContext();
                    input.current?.focus();
                    send(INTRO_MESSAGE, false, null);
                  }}
                >
                  Walk me through the main idea
                </button>
                {suggestions.length > 0 && (
                  <div className="welcome-secondary" role="group" aria-label="Other starting points">
                    {suggestions.map(suggestionButton)}
                  </div>
                )}
              </div>
              <p className="picked-tools">
                {picked ? "Picked for you" : "Your tools"}
                {" · "}
                <button type="button" className="link-button" onClick={onCustomize}>
                  Change
                </button>
              </p>
            </div>
          )}
          {session.messages.map((message) =>
            message.role === "user" ? (
              <div key={message.id} className="message user">
                {message.context && (
                  <div className="message-context">About: {message.context.label}</div>
                )}
                <MessageText text={message.content} onOpenSource={onOpenSource} />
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
                {session.artifacts
                  .filter((artifact) => artifact.message_id === message.id)
                  .map((artifact) => {
                    const tool = toolFor(artifact.kind);
                    return tool && (
                      <ArtifactCard
                        key={artifact.id}
                        kind={tool.cardLabel}
                        icon={tool.icon}
                        title={artifact.title}
                        shown={artifact.id === shownArtifact}
                        onOpen={() => onOpenArtifact(artifact.id)}
                      />
                    );
                  })}
              </div>
            ),
          )}
          {walkthroughFinished && !thinking && !toolsOpen && suggestions.length > 0 && (
            <div className="next-actions" role="group" aria-label="Explore the main idea">
              <p className="muted">Make the idea concrete, or check your understanding.</p>
              <div className="suggestions">{suggestions.map(suggestionButton)}</div>
            </div>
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
        {started && (
          <div className="learning-tools" ref={learningTools}>
            <button
              type="button"
              ref={toolsToggle}
              className="learning-tools-toggle"
              aria-expanded={toolsOpen}
              aria-controls="learning-tools-panel"
              onClick={() => setToolsOpen((current) => !current)}
            >
              <span aria-hidden="true">＋</span> Learning tools
            </button>
            {toolsOpen && (
              <div
                id="learning-tools-panel"
                className="learning-tools-panel"
                role="group"
                aria-label="Learning tools"
              >
                {suggestions.map(suggestionButton)}
                <button
                  type="button"
                  className="customize-tools"
                  onClick={() => {
                    setToolsOpen(false);
                    onCustomize();
                  }}
                >
                  Choose tools and color…
                </button>
              </div>
            )}
          </div>
        )}
        {(displayedContext || retrying) && (
          <div className="chat-context" aria-label="Message context">
            <span>Asking about: <strong>{displayedContext?.label ?? "Whole paper"}</strong></span>
            <button
              type="button"
              aria-label="Ask about the whole paper"
              title="Start a new question about the whole paper"
              disabled={sending}
              onClick={clearContext}
            >
              <span aria-hidden="true">×</span>
            </button>
          </div>
        )}
        {retrying && (
          <p className="context-hint">
            Retry keeps the original selection. Edit your message or clear its selection to start a new question.
          </p>
        )}
        <label className="visually-hidden" htmlFor="chat-input">
          Message the teacher
        </label>
        <div className="composer">
          <textarea
            ref={input}
            id="chat-input"
            rows={2}
            maxLength={4000}
            placeholder="Ask about this paper…"
            value={draft}
            readOnly={sending}
            onChange={(event) => {
              pending.current = null; // Edited text and current scope form a new request.
              setSendError(null);
              setDraft(event.target.value);
            }}
            onKeyDown={onKeyDown}
          />
          <button className="primary" type="submit" disabled={!draft.trim() || thinking || sending}>
            Send
          </button>
        </div>
        {sendError && (
          <div className="send-error" role="alert">
            <p className="error">{sendError}</p>
            {retrying && (
              <button
                type="button"
                disabled={thinking || sending}
                onClick={() => send(retrying.content, retrying.fromDraft, retrying.context)}
              >
                Retry sending
              </button>
            )}
          </div>
        )}
      </form>
    </section>
  );
}
