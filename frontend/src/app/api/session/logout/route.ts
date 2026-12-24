import { NextResponse, type NextRequest } from "next/server";
import { ACCESS_COOKIE, REFRESH_COOKIE } from "@/lib/cookies";
import {
  backendUnavailable, clearSessionCookies, crossOriginRejected, isSameOrigin, postJson, refreshSession, userAgent,
} from "@/lib/server/session";

export async function POST(request: NextRequest) {
  if (!isSameOrigin(request)) return crossOriginRejected();
  const { everywhere = false } = await request.json().catch(() => ({}));
  let access = request.cookies.get(ACCESS_COOKIE)?.value;
  let refresh = request.cookies.get(REFRESH_COOKIE)?.value;

  const done = () => {
    const response = NextResponse.json({ ok: true });
    clearSessionCookies(response);
    return response;
  };
  const renew = async () => {
    const tokens = refresh ? await refreshSession(refresh, userAgent(request)) : null;
    access = tokens?.access_token;
    refresh = tokens?.refresh_token;
  };
  const revoke = () =>
    postJson(
      everywhere ? "/api/v1/auth/logout-all" : "/api/v1/auth/logout",
      everywhere ? {} : { refresh_token: refresh ?? null },
      { authorization: `Bearer ${access}` },
    );

  try {
    if (!access) await renew();
    if (!access) return done(); // the session had already ended
    let res = await revoke();
    if (res.status === 401) {
      await renew();
      if (!access) return done();
      res = await revoke();
    }
    if (!res.ok) throw new Error(`Logout failed with status ${res.status}`);
    return done();
  } catch {
    // Never claim other devices were signed out when they weren't.
    return everywhere ? backendUnavailable() : done();
  }
}
