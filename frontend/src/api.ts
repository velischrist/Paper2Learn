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

export type Session = {
  id: string;
  status: "preparing" | "ready" | "failed" | "interrupted";
  error: string | null;
  mock: boolean;
  filename: string;
  page_count: number;
  background: string;
  guide: Guide | null;
};

export type Passage = { id: string; page: number; text: string };

export class NotFoundError extends Error {}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init);
  if (response.ok) return response.json();

  const body = await response.json().catch(() => null);
  const detail = typeof body?.detail === "string" ? body.detail : null;
  if (response.status === 404) throw new NotFoundError(detail ?? "Not found.");
  throw new Error(detail ?? "The server could not be reached. Is the backend running?");
}

export function createSession(file: File, background: string) {
  const form = new FormData();
  form.append("file", file);
  form.append("background", background);
  return request<Session>("/sessions", { method: "POST", body: form });
}

export const getSession = (id: string) => request<Session>(`/sessions/${id}`);

export const retrySession = (id: string) =>
  request<Session>(`/sessions/${id}/retry`, { method: "POST" });

export const getSource = (sessionId: string, passageId: string) =>
  request<Passage>(`/sessions/${sessionId}/sources/${passageId}`);
