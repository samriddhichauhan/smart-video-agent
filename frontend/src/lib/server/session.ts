import "server-only";
import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";
import type { TokenResponse } from "@/lib/types";
import { ACCESS_COOKIE, REFRESH_COOKIE } from "@/lib/cookies";
import { createRefresher } from "@/lib/server/refresher";

const BACKEND_URL = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
const SECURE_COOKIES = process.env.COOKIE_SECURE
  ? process.env.COOKIE_SECURE === "true"
  : process.env.NODE_ENV === "production";

export function errorResponse(status: number, code: string, message: string) {
  return NextResponse.json({ error: { code, message } }, { status });
}

export const backendUnavailable = () =>
  errorResponse(502, "backend_unavailable", "The server can't be reached right now. Try again in a moment.");

export function backendFetch(path: string, init: RequestInit = {}) {
  return fetch(`${BACKEND_URL}${path}`, { ...init, cache: "no-store", redirect: "manual" });
}

export function postJson(path: string, body: unknown, headers: Record<string, string> = {}) {
  return backendFetch(path, {
    method: "POST",
    headers: { "content-type": "application/json", ...headers },
    body: JSON.stringify(body),
  });
}

export function setSessionCookies(response: NextResponse, tokens: TokenResponse) {
  const base = { httpOnly: true, sameSite: "lax", secure: SECURE_COOKIES, path: "/" } as const;
  response.cookies.set(ACCESS_COOKIE, tokens.access_token, { ...base, maxAge: tokens.expires_in });
  response.cookies.set(REFRESH_COOKIE, tokens.refresh_token, {
    ...base,
    expires: new Date(tokens.refresh_expires_at),
  });
}

export function clearSessionCookies(response: NextResponse) {
  response.cookies.delete(ACCESS_COOKIE);
  response.cookies.delete(REFRESH_COOKIE);
}

/** Cookies are sent automatically, so state-changing requests must come from our own pages. */
export function isSameOrigin(request: NextRequest): boolean {
  const origin = request.headers.get("origin");
  if (!origin) return false;
  try {
    return new URL(origin).host === (request.headers.get("x-forwarded-host") ?? request.headers.get("host"));
  } catch {
    return false;
  }
}

export const crossOriginRejected = () => errorResponse(403, "forbidden", "Cross-origin request rejected.");

export function userAgent(request: NextRequest): Record<string, string> {
  const value = request.headers.get("user-agent");
  return value ? { "user-agent": value } : {};
}

// On globalThis because each route bundle (and each dev reload) gets its own module instance.
const store = globalThis as typeof globalThis & { __refresher?: ReturnType<typeof createRefresher> };

/** New tokens, or null if the session is over. Throws if the backend can't answer. */
export function refreshSession(refreshToken: string, headers: Record<string, string>) {
  store.__refresher ??= createRefresher();
  return store.__refresher(refreshToken, async () => {
    const res = await postJson("/api/v1/auth/refresh", { refresh_token: refreshToken }, headers);
    if (res.ok) return (await res.json()) as TokenResponse;
    if (res.status === 401 || res.status === 422) return null;
    throw new Error(`Token refresh failed with status ${res.status}`);
  });
}
