export type Sourced = { source_ids: string[] };
export type SummaryPoint = Sourced & { text: string };
export type GlossaryTerm = Sourced & {
  term: string;
  definition: string;
  origin: "paper" | "background";
};
export type ArgumentNode = Sourced & { id: string; label: string; detail: string };
export type ArgumentEdge = { source: string; target: string; label: string };

export type Guide = {
  paper_title: string;
  summary: SummaryPoint[];
  glossary: GlossaryTerm[];
  argument_nodes: ArgumentNode[];
  argument_edges: ArgumentEdge[];
  learning_objectives: string[];
  limitations: (Sourced & { text: string })[];
};

export type Visual = Sourced & {
  id: string;
  message_id: number | null;
  title: string;
  caption: string;
};

export type QuizQuestion = Sourced & {
  id: string;
  prompt: string;
  options: string[];
  attempts: { selected: number; correct: boolean }[];
  finished: boolean;
  correct_option: number | null;
  explanation: string | null;
};
export type Quiz = {
  id: string;
  title: string;
  message_id: number | null;
  questions: QuizQuestion[];
};

export type Feedback = {
  clarity: number | null;
  enjoyment: number | null;
  comment: string;
};

/** An artifact from a plug-in tool (backend/app/tools, src/tools). `data` is the tool's own. */
export type Artifact = {
  kind: string;
  id: string;
  title: string;
  message_id: number | null;
  data: Record<string, unknown>;
};

/** "visual", "quiz", "argument", or a plug-in tool's kind. */
export type MessageContextRef = { kind: string; id: string };
export type MessageContext = MessageContextRef & { label: string };
export type Message = {
  id: number;
  role: "user" | "teacher";
  content: string;
  context?: MessageContext | null;
};

export type Session = {
  id: string;
  status: "preparing" | "ready" | "failed" | "interrupted";
  error: string | null;
  mock: boolean;
  filename: string;
  page_count: number;
  background: string;
  guide: Guide | null;
  messages: Message[];
  chat_status: "idle" | "thinking" | "failed" | "interrupted";
  chat_error: string | null;
  visuals: Visual[];
  quizzes: Quiz[];
  artifacts: Artifact[];
  feedback: Feedback | null;
  preferences: Preferences;
};

/** The learner's tools and color, first picked from their background (backend/app/personalize.py). */
export type Preferences = {
  /** Shown tools, best fit first. */
  tools: string[];
  /** Why each tool suits this learner. */
  reasons: Record<string, string>;
  theme: string;
  theme_reason: string;
  initial_tools: string[];
  initial_theme: string;
  changes: number;
};

export type PreferencesUpdate = { tools?: string[]; theme?: string };

// Sessions from before personalizing, and saved test fixtures, show every tool.
const ALL_TOOLS = ["visual", "quiz", "equation", "picture", "primer", "linkup"];
const DEFAULT_PREFERENCES: Preferences = {
  tools: ALL_TOOLS,
  reasons: {},
  theme: "blue",
  theme_reason: "",
  initial_tools: ALL_TOOLS,
  initial_theme: "blue",
  changes: 0,
};

export type Passage = { id: string; page: number; text: string };

export type Budget = {
  limit_usd: number | null;
  spent_usd: number;
  reserved_usd: number;
  remaining_usd: number | null;
  blocked: boolean;
  call_count: number;
  uncertain_calls: number;
  mock: boolean;
  session_id: string | null;
  session_spent_usd: number | null;
  session_reserved_usd: number | null;
  unassigned_spent_usd: number;
};

export class NotFoundError extends Error {}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init);
  if (response.ok) return response.json();

  const body = await response.json().catch(() => null);
  const detail = typeof body?.detail === "string" ? body.detail : null;
  if (response.status === 404) throw new NotFoundError(detail ?? "Not found.");
  throw new Error(detail ?? "The server could not be reached. Is the backend running?");
}

// A session saved or served before plug-in tools has no artifacts list.
async function requestSession(path: string, init?: RequestInit): Promise<Session> {
  const session = await request<Session>(path, init);
  return {
    ...session,
    artifacts: session.artifacts ?? [],
    preferences: session.preferences ?? DEFAULT_PREFERENCES,
  };
}

export function updatePreferences(sessionId: string, update: PreferencesUpdate) {
  return requestSession(`/sessions/${sessionId}/preferences`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(update),
  });
}

export function createSession(file: File, background: string) {
  const form = new FormData();
  form.append("file", file);
  form.append("background", background);
  return requestSession("/sessions", { method: "POST", body: form });
}

export const paperUrl = (sessionId: string) => `/api/sessions/${sessionId}/paper`;

export const visualFrameUrl = (sessionId: string, visualId: string) =>
  `/api/sessions/${sessionId}/visuals/${visualId}/frame`;

/** A plug-in artifact's file, such as a big picture's painting. */
export const artifactFileUrl = (sessionId: string, artifactId: string) =>
  `/api/sessions/${sessionId}/artifacts/${artifactId}/file`;

export const getSession = (id: string) => requestSession(`/sessions/${id}`);

export const getBudget = (sessionId?: string | null, signal?: AbortSignal) =>
  request<Budget>(
    `/budget${sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ""}`,
    { signal },
  );

export const retrySession = (id: string) =>
  requestSession(`/sessions/${id}/retry`, { method: "POST" });

export const sendMessage = (
  id: string,
  content: string,
  requestId: string,
  context: MessageContextRef | null = null,
) =>
  requestSession(`/sessions/${id}/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      content,
      request_id: requestId,
      // Labels are display-only. The server resolves all content in this session.
      context: context ? { kind: context.kind, id: context.id } : null,
    }),
  });

export const retryMessage = (id: string) =>
  requestSession(`/sessions/${id}/messages/retry`, { method: "POST" });

export const answerQuiz = (
  sessionId: string,
  quizId: string,
  questionId: string,
  selected: number,
  requestId: string,
) =>
  request<Quiz>(`/sessions/${sessionId}/quizzes/${quizId}/answers`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question_id: questionId, selected, request_id: requestId }),
  });

export const sendFeedback = (sessionId: string, feedback: Feedback) =>
  requestSession(`/sessions/${sessionId}/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(feedback),
  });

export const getSource = (sessionId: string, passageId: string) =>
  request<Passage>(`/sessions/${sessionId}/sources/${passageId}`);
