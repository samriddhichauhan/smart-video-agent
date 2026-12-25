import { NextResponse, type NextRequest } from "next/server";
import { ACCESS_COOKIE, REFRESH_COOKIE } from "@/lib/cookies";
import {
  backendFetch, backendUnavailable, clearSessionCookies, crossOriginRejected, errorResponse, isSameOrigin,
  refreshSession, setSessionCookies, userAgent,
} from "@/lib/server/session";
import type { TokenResponse } from "@/lib/types";

// auth/login and auth/refresh are left out on purpose: their responses contain tokens.
const ALLOWED = /^(auth\/me|videos|transcriptions|translations|summaries|quizzes|study-guides|(jobs|library|chat)(\/[\w-]+)*)$/;

/** Forwards to FastAPI with the access token from the cookie, refreshing it when it expires. */
async function forward(request: NextRequest, ctx: RouteContext<"/api/v1/[...path]">) {
  const path = (await ctx.params).path.join("/");
  if (!ALLOWED.test(path)) return errorResponse(404, "not_found", "Not found.");
  const hasBody = request.method === "POST";
  if (request.method !== "GET" && !isSameOrigin(request)) return crossOriginRejected();

  const body = hasBody ? await request.text() : undefined;
  let access = request.cookies.get(ACCESS_COOKIE)?.value;
  const refresh = request.cookies.get(REFRESH_COOKIE)?.value;
  let renewed: TokenResponse | null = null;

  const signedOut = () => {
    const response = errorResponse(401, "not_authenticated", "Your session has ended. Log in again.");
    clearSessionCookies(response);
    return response;
  };
  const send = () =>
    backendFetch(`/api/v1/${path}${request.nextUrl.search}`, {
      method: request.method,
      headers: {
        authorization: `Bearer ${access}`,
        ...(hasBody ? { "content-type": "application/json" } : {}),
      },
      body,
      signal: request.signal, // stop the backend when the reader leaves
    });
  const renew = async () => {
    renewed = refresh ? await refreshSession(refresh, userAgent(request)) : null;
    access = renewed?.access_token;
  };

  try {
    if (!access) await renew();
    if (!access) return signedOut();
    let res = await send();
    if (res.status === 401 && !renewed) {
      await renew();
      if (!access) return signedOut();
      res = await send();
    }
    if (res.status === 401) return signedOut();

    // Chat answers are passed on as they are written; everything else is sent whole.
    const streaming = res.headers.get("content-type")?.startsWith("text/event-stream");
    const response = new NextResponse(res.status === 204 ? null : streaming ? res.body : await res.arrayBuffer(), {
      status: res.status,
      headers: {
        // no-transform keeps compression from holding back a stream.
        "cache-control": streaming ? "no-store, no-transform" : "no-store",
        ...(res.status === 204 ? {} : { "content-type": res.headers.get("content-type") ?? "application/json" }),
      },
    });
    if (renewed) setSessionCookies(response, renewed);
    return response;
  } catch {
    const response = backendUnavailable();
    if (renewed) setSessionCookies(response, renewed); // the old token is already spent
    return response;
  }
}

export { forward as GET, forward as POST, forward as DELETE };
