import { NextResponse, type NextRequest } from "next/server";
import { REFRESH_COOKIE } from "@/lib/cookies";

/**
 * Quick redirect based on whether a session cookie exists. This is convenience, not
 * security: FastAPI checks the token on every data request.
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const signedIn = request.cookies.has(REFRESH_COOKIE);
  const isAuthPage = pathname === "/login" || pathname === "/register";

  if (isAuthPage) {
    return signedIn ? NextResponse.redirect(new URL("/dashboard", request.url)) : NextResponse.next();
  }
  if (!signedIn) {
    const login = new URL("/login", request.url);
    login.searchParams.set("next", pathname + search);
    return NextResponse.redirect(login);
  }
  return NextResponse.next();
}

export const config = {
  matcher: [
    "/login", "/register", "/dashboard/:path*", "/submit/:path*", "/library/:path*",
    "/quizzes/:path*", "/quiz/:path*", "/videos/:path*", "/settings/:path*",
  ],
};
