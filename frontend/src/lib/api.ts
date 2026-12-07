import type {
  Conversation, ConversationDetail, ConversationSummary, DocumentRecord, Message, Page, SearchResponse, SourceCategory, Version,
} from "./types";

const CSRF_COOKIE = "aerosage_csrf";
const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

// Sessions live in an HttpOnly cookie the page cannot read. Changes also send the CSRF cookie's value
// in a header, which another site cannot do.
function csrfToken(): string | null {
  const match = document.cookie.split("; ").find((c) => c.startsWith(`${CSRF_COOKIE}=`));
  return match ? decodeURIComponent(match.slice(CSRF_COOKIE.length + 1)) : null;
}

// Tokens from older versions were kept in sessionStorage; remove them.
sessionStorage.removeItem("aerosage.token");

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public requestId?: string) {
    super(message);
  }
}

let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const csrf = csrfToken();
  if (csrf && UNSAFE.has((init.method ?? "GET").toUpperCase())) headers.set("X-CSRF-Token", csrf);

  let res: Response;
  try {
    res = await fetch(path, { ...init, headers, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "network", "The AEROSAGE server could not be reached. Check that the API is running.");
  }
  if (res.status === 401 && !path.startsWith("/api/auth/")) onUnauthorized();
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const err = body?.error;
    throw new ApiError(res.status, err?.code ?? "http_error", err?.message ?? `Request failed (${res.status}).`, err?.request_id);
  }
  if (res.status === 204) return undefined as T;
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("application/json") ? res.json() : res.blob()) as Promise<T>;
}

export const api = {
  register: (email: string, password: string) =>
    request<{ id: string; email: string }>("/api/auth/register", { method: "POST", body: JSON.stringify({ email, password }) }),
  login: (email: string, password: string) =>
    request<{ id: string; email: string }>("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  logout: () => request<void>("/api/auth/logout", { method: "POST" }),
  me: () => request<{ id: string; email: string }>("/api/auth/me"),
  session: () => request<{ id: string; email: string } | null>("/api/auth/session"),
  health: () => request<{ status: string; database: string }>("/api/health/ready"),
  ingestion: () => request<{ ingestion: Record<string, number>; embedding_backlog?: number }>("/api/health/ingestion"),

  documents: () => request<DocumentRecord[]>("/api/documents"),
  document: (id: string) => request<DocumentRecord>(`/api/documents/${id}`),
  upload: (file: File, opts: { category?: SourceCategory; title?: string; documentId?: string; sourceUrl?: string }) => {
    const form = new FormData();
    form.append("file", file);
    if (opts.category) form.append("category", opts.category);
    if (opts.title) form.append("title", opts.title);
    if (opts.documentId) form.append("document_id", opts.documentId);
    if (opts.sourceUrl) form.append("source_url", opts.sourceUrl);
    return request<Version>("/api/documents", { method: "POST", body: form });
  },
  retry: (docId: string, versionId: string) =>
    request<Version>(`/api/documents/${docId}/versions/${versionId}/retry`, { method: "POST" }),
  deleteDocument: (docId: string) => request<void>(`/api/documents/${docId}`, { method: "DELETE" }),
  pages: (docId: string, start: number, limit: number, versionId?: string) => {
    const q = new URLSearchParams({ start: String(start), limit: String(limit) });
    if (versionId) q.set("version_id", versionId);
    return request<Page[]>(`/api/documents/${docId}/pages?${q}`);
  },
  file: (docId: string, versionId?: string) =>
    request<Blob>(`/api/documents/${docId}/file${versionId ? `?version_id=${versionId}` : ""}`),
  search: (q: string, opts: { documentIds?: string[]; k?: number } = {}) => {
    const params = new URLSearchParams({ q, k: String(opts.k ?? 10) });
    opts.documentIds?.forEach((id) => params.append("document_id", id));
    return request<SearchResponse>(`/api/documents/search?${params}`);
  },

  conversations: () => request<ConversationSummary[]>("/api/conversations"),
  conversation: (id: string) => request<ConversationDetail>(`/api/conversations/${id}`),
  createConversation: () => request<Conversation>("/api/conversations", { method: "POST" }),
  deleteConversation: (id: string) => request<void>(`/api/conversations/${id}`, { method: "DELETE" }),
  ask: (id: string, content: string, documentIds?: string[]) =>
    request<Message>(`/api/conversations/${id}/messages`, {
      method: "POST",
      body: JSON.stringify({ content, document_ids: documentIds?.length ? documentIds : undefined }),
    }),
};
