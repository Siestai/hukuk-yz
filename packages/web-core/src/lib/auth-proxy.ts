import { type NextRequest, NextResponse } from "next/server";

import { contentSecurityPolicy } from "./security-headers";
import { SESSION_COOKIE } from "./upstream";

function redirect(request: NextRequest, location: string, csp: string): NextResponse {
    // Next needs an absolute URL here; resolving against the request's keeps the public host.
    const response = NextResponse.redirect(new URL(location, request.url));
    response.headers.set("Content-Security-Policy", csp);
    return response;
}

/** A `publicPaths` entry ending in `/` is a prefix (`/davet/` opens `/davet/<token>`), any other is exact. */
function isPublic(pathname: string, publicPaths: readonly string[]): boolean {
    return publicPaths.some((path) =>
        path.endsWith("/") ? pathname.startsWith(path) : pathname === path,
    );
}

/**
 * The page proxy of both apps (each app's proxy.ts owns the `config` matcher, which Next reads
 * statically). Cookie presence only: the real check is the API's (the app layout sends a stale
 * session to /giris). `publicPaths` are pages anyone may open, signed in or not. `signedOutHome`
 * is where `/` sends a visitor without a session (the landing page of the chat app) instead of
 * /giris; an app that gives none (the dashboard) keeps sending `/` to /giris.
 */
export function authProxy(
    request: NextRequest,
    publicPaths: readonly string[] = [],
    { signedOutHome }: { signedOutHome?: string } = {},
): NextResponse {
    const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
    const csp = contentSecurityPolicy(nonce);
    const { pathname, search } = request.nextUrl;
    const signedIn = request.cookies.has(SESSION_COOKIE);

    if (pathname === "/giris" && signedIn) return redirect(request, "/", csp);
    if (pathname === "/" && !signedIn && signedOutHome) {
        return redirect(request, signedOutHome, csp);
    }
    if (
        pathname !== "/giris" &&
        pathname !== "/oturum-sonu" &&
        !isPublic(pathname, publicPaths) &&
        !signedIn
    ) {
        const next =
            pathname === "/" && !search ? "" : `?next=${encodeURIComponent(pathname + search)}`;
        return redirect(request, `/giris${next}`, csp);
    }

    const requestHeaders = new Headers(request.headers);
    requestHeaders.set("x-nonce", nonce);
    requestHeaders.set("Content-Security-Policy", csp);
    const response = NextResponse.next({ request: { headers: requestHeaders } });
    response.headers.set("Content-Security-Policy", csp);
    return response;
}
