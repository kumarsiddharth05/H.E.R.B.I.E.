export type ChatStatus =
  | "supported" | "partial" | "insufficient" | "ambiguous" | "conflicting"
  | "speculative" | "out_of_domain" | "clarification_needed" | "conversation";

export interface Continuity {
  media: string[];
  universes: string[];
  status: string;
  explicit_filter: string | null;
}

export interface EditorialImage {
  rights_status?: "licensed" | "unknown";
  width?: number | null;
  height?: number | null;
  entity?: string | null;
  url: string;
  source_url: string;
  caption: string;
  attribution: string;
  license: string;
  license_url: string;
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
  excerpt?: string | null;
  source_type?: string | null;
}

export type Provider = "groq" | "cloudflare" | "sambanova" | "inferbase" | "ovhcloud" | "gemini" | "openrouter" | "nvidia";
export interface ModelOption {
  id: string;
  label?: string | null;
  available: boolean;
  availability_state: string;
  reason: string;
  cooldown_seconds?: number;
  application_qualified?: boolean;
  standalone_verified?: boolean;
  experimental?: boolean;
}

export interface Capabilities {
  engine: "v1" | "v2";
  providers: {
    id: Provider; available: boolean; label?: string; reason?: string; model?: string;
    availability_state?: string;
    models?: ModelOption[];
    qualification: "primary" | "manual_preview" | "qualified" | "blocked" | "rejected";
    cooldown_seconds: number;
  }[];
}
export const providerNames: Record<Provider, string> = {
  groq: "Groq", cloudflare: "Cloudflare", sambanova: "SambaNova", inferbase: "Inferbase", ovhcloud: "OVHcloud",
  gemini: "Google Gemini", openrouter: "OpenRouter", nvidia: "NVIDIA NIM",
};
export function isProvider(value: string | null): value is Provider {
  return value !== null && Object.hasOwn(providerNames, value);
}
export interface Segment {
  text: string;
  basis: "sourced" | "general" | "speculation" | "conversation";
  refs: string[];
  continuity: string | null;
}

export interface AssistantResponse {
  status: ChatStatus;
  continuity: Continuity | null;
  clarification: string | null;
  abstained: boolean;
  claims: { text: string; kind: "fact" | "inference"; refs: string[] }[];
  citations: Citation[];
  unanswered: string[];
  v2?: {
    segments: Segment[];
    followups: string[];
    retrieval_unavailable: boolean;
    provider: Provider;
    clarification_choices?: string[];
    incomplete?: boolean;
    illustration?: EditorialImage | null;
    illustrations?: EditorialImage[];
  } | null;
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
  constructor(public readonly status: number, public readonly code: string, message: string, public readonly retryAfter: number | null = null) {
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
    throw new ApiError(result.status, body?.error?.code ?? "request_failed", body?.error?.message ?? "The request could not be completed.", Number(result.headers.get("Retry-After")) || null);
  }
  return result.json();
}

export type TurnPhase = "starting" | "decide" | "retrieval" | "compose" | "validation" | "cancelling";

export const api = {
  list: (offset = 0, query = "") => request<Page & { conversations: Conversation[] }>(`/conversations?limit=24&offset=${offset}&q=${encodeURIComponent(query)}`),
  read: (id: string, offset = 0) => request<Page & { conversation: Conversation; messages: Message[] }>(`/conversations/${encodeURIComponent(id)}?limit=50&offset=${offset}`),
  create: () => request<Conversation>("/conversations", "POST"),
  rename: (id: string, title: string) => request<Conversation>(`/conversations/${encodeURIComponent(id)}`, "PATCH", { title }),
  remove: (id: string) => request<void>(`/conversations/${encodeURIComponent(id)}`, "DELETE"),
  capabilities: () => request<Capabilities>("/capabilities"),
  progress: (id: string) => request<{ phase: TurnPhase; preview?: string }>(`/chat/progress/${id}`),
  cancelTurn: (id: string) => request<void>(`/chat/progress/${id}`, "DELETE"),
  chat: (id: string, message: string, continuity: string | null, provider?: Provider, model?: string, regenerate?: string, progressId?: string) =>
    request<ChatResponse>("/chat", "POST", { conversation_id: id, message, continuity, ...(provider ? { provider } : {}), ...(model ? { model } : {}), ...(regenerate ? { regenerate_message_id: regenerate } : {}), ...(progressId ? { progress_id: progressId } : {}) }),
};

export function describeError(error: unknown) {
  if (!(error instanceof ApiError)) return "Couldn’t connect to H.E.R.B.I.E. Check the local API and try again.";
  if (error.code === "request_cancelled") return "Reply cancelled. Your message is kept for retry.";
  if (error.code === "provider_timeout") return error.message;
  switch (error.status) {
    case 409: return "This conversation changed in another request. Review the latest messages before retrying.";
    case 429: return error.retryAfter ? `The selected provider is limited. Try again in ${error.retryAfter} seconds or select another available provider. Your message is kept for retry.` : "The answer provider has reached its quota or rate limit. Your message is kept for retry.";
    case 503: return error.code.startsWith("provider_") ? error.message : "A required service is temporarily unavailable. Try again shortly.";
    case 504: return "The request timed out. Review the saved transcript before retrying.";
    default: return error.message;
  }
}
