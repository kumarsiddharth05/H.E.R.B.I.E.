export type ChatStatus =
  | "supported" | "partial" | "insufficient" | "ambiguous" | "conflicting"
  | "speculative" | "out_of_domain" | "clarification_needed";

export interface Continuity {
  media: string[];
  universes: string[];
  status: string;
  explicit_filter: string | null;
}

export interface Citation {
  id: string;
  title: string | null;
  source_url: string;
  revision_id: number | null;
  continuity: string;
  section: string | null;
  license: string | null;
  license_url: string | null;
  attribution: string | null;
  attribution_url: string | null;
}

export interface AssistantResponse {
  status: ChatStatus;
  continuity: Continuity | null;
  clarification: string | null;
  abstained: boolean;
  claims: { text: string; kind: "fact" | "inference"; refs: string[] }[];
  citations: Citation[];
  unanswered: string[];
}

export interface Conversation {
  id: string;
  title: string | null;
  created_at: string;
  revision: number;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  text: string;
  position: number;
  created_at: string;
  status: string | null;
  response?: AssistantResponse | null;
}

interface Page {
  pagination: { total: number; limit: number; offset: number; next_offset: number | null };
}

interface ChatResponse extends AssistantResponse {
  answer: string;
  user_message_id: string | null;
  assistant_message_id: string | null;
}

const base = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export class ApiError extends Error {
  constructor(public readonly status: number, public readonly code: string, message: string) {
    super(message);
  }
}

async function request<T>(path: string, method = "GET", payload?: object): Promise<T> {
  const result = await fetch(`${base}/api/v1${path}`, {
    method,
    ...(payload ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) } : {}),
  });
  if (result.status === 204) return undefined as T;
  if (!result.ok) {
    const body = await result.json().catch(() => null);
    throw new ApiError(result.status, body?.error?.code ?? "request_failed", body?.error?.message ?? "The request could not be completed.");
  }
  return result.json();
}

export const api = {
  list: (offset = 0) => request<Page & { conversations: Conversation[] }>(`/conversations?limit=24&offset=${offset}`),
  read: (id: string, offset = 0) => request<Page & { conversation: Conversation; messages: Message[] }>(`/conversations/${encodeURIComponent(id)}?limit=50&offset=${offset}`),
  create: () => request<Conversation>("/conversations", "POST"),
  rename: (id: string, title: string) => request<Conversation>(`/conversations/${encodeURIComponent(id)}`, "PATCH", { title }),
  remove: (id: string) => request<void>(`/conversations/${encodeURIComponent(id)}`, "DELETE"),
  chat: (id: string, message: string, continuity: string | null) =>
    request<ChatResponse>("/chat", "POST", { conversation_id: id, message, continuity }),
};

export function describeError(error: unknown) {
  if (!(error instanceof ApiError)) return "Couldn’t connect to H.E.R.B.I.E. Check the local API and try again.";
  switch (error.status) {
    case 409: return "This conversation changed in another request. Review the latest messages before retrying.";
    case 429: return "The answer provider has reached its quota or rate limit. Your draft is kept for later.";
    case 503: return "A required service is temporarily unavailable. Try again shortly.";
    case 504: return "The request timed out. Review the saved transcript before retrying.";
    default: return error.message;
  }
}
