import { NextResponse, type NextRequest } from "next/server";
import {
  backendUnavailable, crossOriginRejected, isSameOrigin, postJson, setSessionCookies, userAgent,
} from "@/lib/server/session";

export async function POST(request: NextRequest) {
  if (!isSameOrigin(request)) return crossOriginRejected();
  const body = await request.json().catch(() => ({}));
  try {
    const res = await postJson("/api/v1/auth/login", body, userAgent(request));
    const data = await res.json();
    if (!res.ok) return NextResponse.json(data, { status: res.status });
    // Tokens stay in httpOnly cookies; page scripts never see them.
    const response = NextResponse.json({ ok: true });
    setSessionCookies(response, data);
    return response;
  } catch {
    return backendUnavailable();
  }
}
