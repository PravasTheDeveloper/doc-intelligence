import type {
  AuthUser,
  CrossVerificationResult,
  DocumentDetail,
  DocumentStatus,
  DocumentSummary,
  ExtractedFieldsUpdate,
} from "./types";

/**
 * Client for the FastAPI backend. Base URL is configurable with NEXT_PUBLIC_API_URL.
 * The auth token lives in localStorage ("remember me") or sessionStorage (this tab only).
 */
export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000"
).replace(/\/+$/, "");

const SESSION_KEY = "doc-intelligence-session-v3";

interface StoredSession {
  token: string;
  user: AuthUser;
}

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function readSession(): StoredSession | null {
  if (typeof window === "undefined") return null;
  try {
    const raw =
      window.sessionStorage.getItem(SESSION_KEY) ??
      window.localStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StoredSession;
    return parsed?.token && parsed?.user ? parsed : null;
  } catch {
    return null;
  }
}

function writeSession(session: StoredSession, rememberMe: boolean): void {
  if (typeof window === "undefined") return;
  const serialized = JSON.stringify(session);
  try {
    if (rememberMe) {
      window.localStorage.setItem(SESSION_KEY, serialized);
      window.sessionStorage.removeItem(SESSION_KEY);
    } else {
      window.sessionStorage.setItem(SESSION_KEY, serialized);
      window.localStorage.removeItem(SESSION_KEY);
    }
  } catch {
    // Storage can be blocked (private mode); the session then lasts for this page only.
  }
}

export function clearSession(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(SESSION_KEY);
    window.sessionStorage.removeItem(SESSION_KEY);
  } catch {
    // Ignore storage errors.
  }
}

export function getCurrentUser(): AuthUser | null {
  return readSession()?.user ?? null;
}

function handleUnauthorized(): void {
  clearSession();
  if (typeof window !== "undefined" && window.location.pathname !== "/login") {
    // Called from plain request helpers outside React, where useRouter is unavailable.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.assign("/login");
  }
}

async function errorFromResponse(res: Response): Promise<ApiError> {
  let message = `Request failed (${res.status}).`;
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === "string") {
      message = body.detail;
    } else if (Array.isArray(body.detail) && body.detail.length > 0) {
      // FastAPI validation errors: [{ loc, msg, ... }]
      message = body.detail
        .map((d: { msg?: string }) => d.msg?.replace(/^Value error, /, ""))
        .filter(Boolean)
        .join(" ");
    }
  } catch {
    // Non-JSON error body; keep the generic message.
  }
  return new ApiError(message, res.status);
}

async function request<T>(
  path: string,
  init: RequestInit & { auth?: boolean } = {}
): Promise<T> {
  const { auth = true, headers, ...rest } = init;
  const finalHeaders = new Headers(headers);
  if (auth) {
    const token = readSession()?.token;
    if (!token) {
      handleUnauthorized();
      throw new ApiError("Your session has ended. Please log in again.", 401);
    }
    finalHeaders.set("Authorization", `Bearer ${token}`);
  }
  if (rest.body && !(rest.body instanceof FormData)) {
    finalHeaders.set("Content-Type", "application/json");
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, { ...rest, headers: finalHeaders });
  } catch {
    throw new ApiError(
      `Cannot reach the API at ${API_BASE_URL}. Is the backend running?`,
      0
    );
  }

  if (res.status === 401 && auth) {
    handleUnauthorized();
    throw await errorFromResponse(res);
  }
  if (!res.ok) {
    throw await errorFromResponse(res);
  }
  return (await res.json()) as T;
}

// ---------- Auth ----------

interface AuthResponse {
  token: string;
  user: AuthUser;
}

export async function login(input: {
  email: string;
  password: string;
  rememberMe: boolean;
}): Promise<AuthUser> {
  const data = await request<AuthResponse>("/api/auth/login", {
    method: "POST",
    auth: false,
    body: JSON.stringify({ email: input.email, password: input.password }),
  });
  writeSession(data, input.rememberMe);
  return data.user;
}

export async function signup(input: {
  name: string;
  email: string;
  password: string;
}): Promise<AuthUser> {
  const data = await request<AuthResponse>("/api/auth/signup", {
    method: "POST",
    auth: false,
    body: JSON.stringify(input),
  });
  writeSession(data, true);
  return data.user;
}

export function logout(): void {
  clearSession();
}

// ---------- Documents ----------

export function listDocuments(): Promise<DocumentSummary[]> {
  return request<DocumentSummary[]>("/api/documents");
}

export function searchDocuments(
  query: string,
  semantic: boolean
): Promise<DocumentSummary[]> {
  const params = new URLSearchParams({ q: query, semantic: String(semantic) });
  return request<DocumentSummary[]>(`/api/documents/search?${params}`);
}

export async function getDocumentById(id: string): Promise<DocumentDetail | null> {
  try {
    return await request<DocumentDetail>(`/api/documents/${encodeURIComponent(id)}`);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null;
    throw err;
  }
}

export function getDocumentStatus(
  id: string
): Promise<{ status: DocumentStatus; progress: number }> {
  return request(`/api/documents/${encodeURIComponent(id)}/status`);
}

export function updateDocumentFields(
  id: string,
  changes: ExtractedFieldsUpdate
): Promise<DocumentDetail> {
  return request<DocumentDetail>(`/api/documents/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(changes),
  });
}

export function reprocessDocument(id: string): Promise<{ status: DocumentStatus }> {
  return request(`/api/documents/${encodeURIComponent(id)}/reprocess`, {
    method: "POST",
  });
}

export function crossVerifyDocument(
  id: string,
  againstId?: string
): Promise<CrossVerificationResult[]> {
  const query = againstId ? `?against=${encodeURIComponent(againstId)}` : "";
  return request<CrossVerificationResult[]>(
    `/api/documents/${encodeURIComponent(id)}/cross-verify${query}`
  );
}

/**
 * Upload one file with real upload progress (fetch cannot report upload progress, XHR can).
 * Resolves with the queued document's id.
 */
export function uploadDocument(
  file: File,
  onProgress: (percent: number) => void
): Promise<{ id: string; status: DocumentStatus }> {
  return new Promise((resolve, reject) => {
    const token = readSession()?.token;
    if (!token) {
      handleUnauthorized();
      reject(new ApiError("Your session has ended. Please log in again.", 401));
      return;
    }

    const form = new FormData();
    form.append("files", file, file.name);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE_URL}/api/documents/upload`);
    xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };
    xhr.onerror = () =>
      reject(
        new ApiError(`Cannot reach the API at ${API_BASE_URL}. Is the backend running?`, 0)
      );
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        // Leave body null.
      }
      if (xhr.status === 401) handleUnauthorized();
      if (xhr.status >= 200 && xhr.status < 300 && Array.isArray(body) && body[0]) {
        resolve(body[0] as { id: string; status: DocumentStatus });
        return;
      }
      const detail = (body as { detail?: unknown } | null)?.detail;
      reject(
        new ApiError(
          typeof detail === "string" ? detail : `Upload failed (${xhr.status}).`,
          xhr.status
        )
      );
    };
    xhr.send(form);
  });
}
