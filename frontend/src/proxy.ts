import { NextResponse, type NextRequest } from "next/server";

/**
 * Optimistic routing only: checks for the *presence* of the session cookie to
 * avoid flashing protected screens. Real authentication and authorisation are
 * enforced by the API on every request (this cookie is opaque and HttpOnly).
 */
const SESSION_COOKIE = "finora_session";
const PROTECTED = ["/dashboard", "/settings", "/security", "/onboarding", "/transactions", "/wallets", "/analytics", "/copilot", "/budgets", "/goals", "/subscriptions", "/debts", "/calendar", "/voice", "/receipts", "/twin", "/money-map", "/insights", "/agents", "/reports", "/vault", "/shared", "/notifications", "/help"];
const AUTH_PAGES = ["/login", "/register"];

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const hasSession = request.cookies.has(SESSION_COOKIE);

  if (!hasSession && PROTECTED.some((p) => pathname === p || pathname.startsWith(`${p}/`))) {
    const url = new URL("/login", request.url);
    url.searchParams.set("next", pathname + search);
    return NextResponse.redirect(url);
  }
  if (hasSession && AUTH_PAGES.includes(pathname)) {
    return NextResponse.redirect(new URL("/dashboard", request.url));
  }
  return NextResponse.next();
}

export const config = {
  matcher: [
    "/dashboard/:path*", "/settings/:path*", "/security/:path*", "/onboarding/:path*", "/transactions/:path*", "/wallets/:path*", "/analytics/:path*", "/copilot/:path*", "/budgets/:path*", "/goals/:path*", "/subscriptions/:path*", "/debts/:path*", "/calendar/:path*", "/voice/:path*", "/receipts/:path*", "/twin/:path*", "/money-map/:path*", "/insights/:path*", "/agents/:path*", "/reports/:path*", "/vault/:path*", "/shared/:path*", "/notifications/:path*", "/help/:path*",
    "/login", "/register",
  ],
};
