import { readEvents } from "@/lib/sse";
import type { ChatMessage, Page } from "@/lib/types";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly status: number,
    readonly details: { field: string; message: string }[] = [],
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** The response if it succeeded; otherwise throws an ApiError. */
async function send(url: string, method: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(url, {
      method,
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch {
    if (signal?.aborted) throw new ApiError("Stopped.", "stopped", 0);
    throw new ApiError("You appear to be offline. Check your connection and try again.", "network", 0);
  }
  if (res.ok) return res;
  const error = (await res.json().catch(() => null))?.error;
  throw new ApiError(error?.message ?? "Something went wrong.", error?.code ?? "unknown", res.status, error?.details);
}

async function request<T>(url: string, method: string, body?: unknown): Promise<T> {
  const res = await send(url, method, body);
  return (res.status === 204 ? undefined : await res.json().catch(() => null)) as T;
}

/** A full page load on purpose: it drops the previous user's cached data from memory. */
export function hardNavigate(path: string) {
  window.location.assign(path);
}

function goToLogin() {
  const here = window.location.pathname + window.location.search;
  hardNavigate(`/login?next=${encodeURIComponent(here)}`);
}

function loginIfSignedOut(error: unknown): never {
  if (error instanceof ApiError && error.status === 401) goToLogin();
  throw error;
}

function backend<T>(path: string, method: string, body?: unknown): Promise<T> {
  return request<T>(`/api/v1${path}`, method, body).catch(loginIfSignedOut);
}

export interface Exchange { question: ChatMessage; answer: ChatMessage }

/** Ask about a video. `onText` gets the answer so far; the returned messages are final. */
export async function askVideo(
  sessionId: string,
  body: { question: string; transcript_id?: string },
  onText: (text: string) => void,
  signal: AbortSignal,
): Promise<Exchange> {
  const res = await send(`/api/v1/chat/sessions/${sessionId}/ask`, "POST", body, signal).catch(loginIfSignedOut);
  let text = "";
  try {
    for await (const { event, data } of readEvents(res.body!)) {
      if (event === "token") onText((text += (data as { text: string }).text));
      else if (event === "done") return data as Exchange;
      else if (event === "error") {
        const { error } = data as { error: { code: string; message: string } };
        throw new ApiError(error.message, error.code, res.status);
      }
    }
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (signal.aborted) throw new ApiError("Stopped.", "stopped", 0);
  }
  throw new ApiError("The connection dropped before the answer was finished. Try again.", "interrupted", 0);
}

export const api = {
  get: <T>(path: string) => backend<T>(path, "GET"),
  post: <T>(path: string, body: unknown) => backend<T>(path, "POST", body),
  delete: (path: string) => backend<void>(path, "DELETE"),
  file: async (path: string) => (await send(`/api/v1${path}`, "GET").catch(loginIfSignedOut)).blob(),
  /** Every item of a paginated list, newest first. */
  async all<T>(path: string): Promise<T[]> {
    const items: T[] = [];
    for (;;) {
      const page = await backend<Page<T>>(`${path}?limit=100&offset=${items.length}`, "GET");
      items.push(...page.items);
      if (page.items.length === 0 || items.length >= page.total) return items;
    }
  },
};

export const session = {
  login: (body: { email: string; password: string }) => request<void>("/api/session/login", "POST", body),
  register: (body: { email: string; password: string; display_name: string | null }) =>
    request<{ signedIn: boolean }>("/api/session/register", "POST", body),
  logout: (everywhere = false) => request<void>("/api/session/logout", "POST", { everywhere }),
};
