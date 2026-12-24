import type { Page } from "@/lib/types";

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

async function request<T>(url: string, method: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, {
      method,
      headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("You appear to be offline. Check your connection and try again.", "network", 0);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (res.ok) return data as T;
  const error = data?.error;
  throw new ApiError(error?.message ?? "Something went wrong.", error?.code ?? "unknown", res.status, error?.details);
}

/** A full page load on purpose: it drops the previous user's cached data from memory. */
export function hardNavigate(path: string) {
  window.location.assign(path);
}

function goToLogin() {
  const here = window.location.pathname + window.location.search;
  hardNavigate(`/login?next=${encodeURIComponent(here)}`);
}

async function backend<T>(path: string, method: string, body?: unknown): Promise<T> {
  try {
    return await request<T>(`/api/v1${path}`, method, body);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) goToLogin();
    throw error;
  }
}

export const api = {
  get: <T>(path: string) => backend<T>(path, "GET"),
  post: <T>(path: string, body: unknown) => backend<T>(path, "POST", body),
  delete: (path: string) => backend<void>(path, "DELETE"),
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
