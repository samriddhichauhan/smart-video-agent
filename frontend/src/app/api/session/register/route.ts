import { NextResponse, type NextRequest } from "next/server";
import {
  backendUnavailable, crossOriginRejected, isSameOrigin, postJson, setSessionCookies, userAgent,
} from "@/lib/server/session";

export async function POST(request: NextRequest) {
  if (!isSameOrigin(request)) return crossOriginRejected();
  const body = await request.json().catch(() => ({}));
  try {
    const created = await postJson("/api/v1/auth/register", body);
    if (!created.ok) return NextResponse.json(await created.json(), { status: created.status });

    const login = await postJson(
      "/api/v1/auth/login",
      { email: body.email, password: body.password },
      userAgent(request),
    );
    // The account exists either way; without tokens the page sends the user to log in.
    const response = NextResponse.json({ ok: true, signedIn: login.ok }, { status: 201 });
    if (login.ok) setSessionCookies(response, await login.json());
    return response;
  } catch {
    return backendUnavailable();
  }
}
